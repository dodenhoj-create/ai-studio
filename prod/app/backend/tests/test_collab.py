# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Multi-User-Kollaboration via WebSocket (Konzept §13).

Testet den /ws/collab/{projekt_id}-Endpoint: Verbindung, Sync, Broadcast,
Presence (join/leave), Persistenz nach collab.yjs und Fehlerbehandlung.

Der FastAPI-TestClient kann keine zwei WebSocket-Verbindungen nebeneinander
halten (Starlette-Limit). Deshalb starten die Tests einen echten uvicorn-
Server in einem Thread und verbinden sich über `websockets` — das deckt auch
das Zusammenspiel der Coroutinen (Broadcast an andere Clients) realistisch ab.
"""
import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import storage  # noqa: E402
from backend.main import app  # noqa: E402

WS_PORT = 18901
WS_BASE = f"ws://127.0.0.1:{WS_PORT}"


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Storage auf Temp-Verzeichnis umbiegen (wie test_storage.py)."""
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture(scope="module")
def server():
    """uvicorn in einem Thread — hält für das ganze Modul."""
    config = uvicorn.Config(app, host="127.0.0.1", port=WS_PORT,
                            log_level="error")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(50):
        if srv.started:
            break
        time.sleep(0.1)
    assert srv.started, "uvicorn ist nicht gestartet"
    yield srv
    srv.should_exit = True
    thread.join(timeout=5)


async def _recv_json(ws, timeout: float = 5.0):
    roh = await asyncio.wait_for(ws.recv(), timeout=timeout)
    return json.loads(roh)


async def _connect(projekt_id: str, user: str):
    """WS öffnen, presence-join + sync konsumieren. Rückgabe: (ws, presence, sync)."""
    ws = await websockets.connect(
        f"{WS_BASE}/ws/collab/{projekt_id}?user={user}")
    presence = await _recv_json(ws)
    sync = await _recv_json(ws)
    return ws, presence, sync


def _test_projekt() -> dict:
    """Test-Projekt (Idee) anlegen."""
    return storage.neues_objekt("idee", "Collab-Test")


def test_collab_websocket_verbindung(temp_dir, server):
    """WS verbindet, bekommt Presence + Sync und ping/pong."""
    projekt = _test_projekt()

    async def run():
        ws, presence, sync = await _connect(projekt["id"], "Tester")
        assert presence["type"] == "presence"
        assert presence["action"] == "join"
        # §19.4: clients sind jetzt Dicts {user_id, name, farbe}
        namen = [c["name"] if isinstance(c, dict) else c
                 for c in presence["clients"]]
        assert "Tester" in namen
        assert sync["type"] == "sync"
        assert sync["anzahl"] >= 1
        await ws.send(json.dumps({"type": "ping"}))
        pong = await _recv_json(ws)
        assert pong["type"] == "pong"
        await ws.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_websocket_op_create_und_persistenz(temp_dir, server):
    """Create-Op wird angewendet, persistiert und an andere Clients broadcastet."""
    projekt = _test_projekt()

    async def run():
        ws1, _, _ = await _connect(projekt["id"], "Sender")
        ws2, presence2, _ = await _connect(projekt["id"], "Empfänger")
        # ws1 sieht den join von ws2
        join = await _recv_json(ws1)
        assert join["type"] == "presence" and join["action"] == "join"

        neues = {
            "type": "op", "op": "create",
            "objekt": {
                "id": "attribut-test1",
                "type": "attribut", "title": "Test-Attribut",
                "parent": projekt["id"],
                "beschreibung": "Vom Sender",
                "data": {},
            },
            "user": "Sender",
        }
        await ws1.send(json.dumps(neues))

        msg = await _recv_json(ws2)
        assert msg["type"] == "op"
        assert msg["op"]["op"] == "create"
        assert msg["objekt"]["title"] == "Test-Attribut"
        assert msg["user"] == "Sender"

        obj = storage.lade_objekt("attribut-test1")
        assert obj["title"] == "Test-Attribut"
        assert obj["parent"] == projekt["id"]

        # collab.yjs wurde angelegt und enthält die Op
        p = storage.OBJEKTE_DIR / projekt["id"] / "collab.yjs"
        assert p.is_file()
        zeilen = [json.loads(z) for z in
                  p.read_text(encoding="utf-8").strip().splitlines()]
        assert len(zeilen) == 1
        assert zeilen[0]["op"] == "create"
        assert zeilen[0]["user"] == "Sender"

        await ws1.close()
        await ws2.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_websocket_op_update(temp_dir, server):
    """Update-Op patcht Felder per Last-Writer-Wins."""
    projekt = _test_projekt()
    attribut = storage.neues_objekt("attribut", "Alt", parent=projekt["id"])

    async def run():
        ws1, _, _ = await _connect(projekt["id"], "Editor")
        # Zweiter Client, damit die broadcast-Antwort geprüft wird
        ws2, _, _ = await _connect(projekt["id"], "Zuschauer")
        await _recv_json(ws1)  # join Broadcast für ws2

        op = {
            "type": "op", "op": "update",
            "oid": attribut["id"],
            "felder": {"title": "Neu", "status": "verfeinert"},
            "user": "Editor",
        }
        await ws1.send(json.dumps(op))
        msg = await _recv_json(ws2)
        assert msg["type"] == "op"
        assert msg["op"]["op"] == "update"
        assert msg["objekt"]["title"] == "Neu"
        assert msg["objekt"]["status"] == "verfeinert"

        frisch = storage.lade_objekt(attribut["id"])
        assert frisch["title"] == "Neu"
        assert frisch["status"] == "verfeinert"

        await ws1.close()
        await ws2.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_websocket_op_delete_und_move(temp_dir, server):
    """Delete-Op löscht, Move-Op verschiebt ein Objekt."""
    projekt = _test_projekt()
    kind = storage.neues_objekt("modul", "Kind", parent=projekt["id"])
    zweites = storage.neues_objekt("modul", "Zweites", parent=projekt["id"])

    async def run():
        ws1, _, _ = await _connect(projekt["id"], "Mover")
        ws2, _, _ = await _connect(projekt["id"], "Zuschauer")
        await _recv_json(ws1)  # join

        # Move: kind unter zweites hängen
        op = {"type": "op", "op": "move", "oid": kind["id"],
              "parent": zweites["id"], "user": "Mover"}
        await ws1.send(json.dumps(op))
        msg = await _recv_json(ws2)
        assert msg["type"] == "op"
        assert msg["objekt"]["parent"] == zweites["id"]

        # Delete
        op = {"type": "op", "op": "delete", "oid": kind["id"], "user": "Mover"}
        await ws1.send(json.dumps(op))
        msg = await _recv_json(ws2)
        assert msg["type"] == "op"
        assert msg["objekt"]["id"] == kind["id"]

        with pytest.raises(storage.ObjektNichtGefunden):
            storage.lade_objekt(kind["id"])

        await ws1.close()
        await ws2.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_websocket_fehlerhafte_ops(temp_dir, server):
    """Unbekannte Ops und fehlende IDs liefern error-Nachrichten."""
    projekt = _test_projekt()

    async def run():
        ws, _, _ = await _connect(projekt["id"], "")

        await ws.send(json.dumps({"type": "op", "op": "unbekannt"}))
        msg = await _recv_json(ws)
        assert msg["type"] == "error"
        assert "Unbekannte Operation" in msg["nachricht"]

        await ws.send(json.dumps({"type": "op", "op": "update"}))
        msg = await _recv_json(ws)
        assert msg["type"] == "error"
        assert "oid" in msg["nachricht"]

        await ws.send(json.dumps({"type": "op", "op": "update",
                                  "oid": "gibts-nicht"}))
        msg = await _recv_json(ws)
        assert msg["type"] == "error"
        assert "nicht gefunden" in msg["nachricht"]

        await ws.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_websocket_presence_join_leave(temp_dir, server):
    """Zwei Clients sehen join/leave des jeweils anderen."""
    projekt = _test_projekt()

    async def run():
        ws1, presence1, _ = await _connect(projekt["id"], "Adam")
        assert presence1["action"] == "join"
        # §19.4: clients sind jetzt Dicts {user_id, name, farbe}
        namen1 = [c["name"] if isinstance(c, dict) else c
                  for c in presence1["clients"]]
        assert "Adam" in namen1

        ws2, presence2, _ = await _connect(projekt["id"], "Eva")
        # ws1 sieht Evas join
        msg = await _recv_json(ws1)
        assert msg["type"] == "presence"
        assert msg["action"] == "join"
        namen2 = [c["name"] if isinstance(c, dict) else c
                  for c in msg["clients"]]
        assert "Eva" in namen2

        # ws2 schließen → ws1 sieht leave
        await ws2.close()
        msg = await _recv_json(ws1)
        assert msg["type"] == "presence"
        assert msg["action"] == "leave"
        assert msg["user"] == "Eva"

        await ws1.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_websocket_late_joiner_sync(temp_dir, server):
    """Late-Joiner bekommt den aktuellen Baum beim Connect."""
    projekt = _test_projekt()
    storage.neues_objekt("konzept", "Kind", parent=projekt["id"])

    async def run():
        ws, _, sync = await _connect(projekt["id"], "Late")
        assert sync["type"] == "sync"
        ids = {w["id"] for w in sync["wurzeln"]}
        assert projekt["id"] in ids
        # Baum hat 2 Objekte
        assert sync["anzahl"] == 2
        await ws.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_websocket_ungueltiges_json(temp_dir, server):
    """Nicht-JSON führt zu einer error-Nachricht (kein Absturz)."""
    projekt = _test_projekt()

    async def run():
        ws, _, _ = await _connect(projekt["id"], "")
        await ws.send("kein json")
        msg = await _recv_json(ws)
        assert msg["type"] == "error"
        assert "JSON" in msg["nachricht"]
        await ws.close()

    asyncio.new_event_loop().run_until_complete(run())
