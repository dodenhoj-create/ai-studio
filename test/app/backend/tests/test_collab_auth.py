# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: §19.4 — WS-Auth mit echten Usern (JWT) in der Kollaboration.

Szenarien:
- Mit registriertem User: ohne Token → close(4401); mit Token → verbunden,
  Presence zeigt echten Namen + User-ID + deterministische Farbe.
- Cursor-Broadcast übernimmt User-Name/-Farbe aus dem JWT (nicht vom Client).
- Selection-Broadcast ("Wer bearbeitet gerade was?").

Wie test_collab.py: echter uvicorn-Server in einem Thread, damit zwei
WebSocket-Verbindungen nebeneinander laufen können.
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

from backend import auth, storage  # noqa: E402
from backend.main import app  # noqa: E402

WS_PORT = 18902
WS_BASE = f"ws://127.0.0.1:{WS_PORT}"


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Storage + users.json auf Temp-Verzeichnis umbiegen."""
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    users_file = tmp_path / "users.json"
    monkeypatch.setattr(auth, "USERS_FILE", users_file)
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


def _mach_user(name: str, email: str) -> dict:
    """User registrieren — Rückgabe {token, user}."""
    return asyncio.run(auth.register(name, email, "geheim123"))


def _test_projekt() -> dict:
    """Test-Projekt (Idee) anlegen."""
    return storage.neues_objekt("idee", "CollabAuth-Test")


# ------------------------------------------------------------------ Tests

def test_collab_ws_ohne_token_abgelehnt(temp_dir, server):
    """§19.4: Ohne Token wird die Verbindung sofort geschlossen."""
    _mach_user("Julian", "julian@test.de")
    projekt = _test_projekt()

    async def run():
        with pytest.raises(Exception):
            # Server close(4401) VOR accept → websockets wirft beim Handshake
            await websockets.connect(
                f"{WS_BASE}/ws/collab/{projekt['id']}")

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_ws_mit_token_verbunden(temp_dir, server):
    """§19.4: Mit Token → 101, presence zeigt echten User-Namen + ID + Farbe."""
    regist = _mach_user("Eva Beispiel", "eva@test.de")
    user_id = regist["user"]["id"]
    projekt = _test_projekt()

    async def run():
        ws = await websockets.connect(
            f"{WS_BASE}/ws/collab/{projekt['id']}?token={regist['token']}")
        presence = await _recv_json(ws)
        assert presence["type"] == "presence"
        assert presence["action"] == "join"
        assert presence["user"] == "Eva Beispiel"
        assert presence["user_id"] == user_id
        # Deterministische Farbe: hsl(...) vom sha256(user_id)
        assert presence["farbe"].startswith("hsl(")
        # Clients-Liste: genau 1 Eintrag, der mit dem echten User
        assert len(presence["clients"]) == 1
        c0 = presence["clients"][0]
        assert c0["user_id"] == user_id
        assert c0["name"] == "Eva Beispiel"
        assert c0["farbe"] == presence["farbe"]
        sync = await _recv_json(ws)
        assert sync["type"] == "sync"
        await ws.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_ws_op_ueberschreibt_user_mit_token(temp_dir, server):
    """§19.4: Server überschreibt op.user mit dem Token-Namen (kein Spoofing)."""
    regist = _mach_user("Karl Real", "karl@test.de")
    projekt = _test_projekt()

    async def run():
        ws1 = await websockets.connect(
            f"{WS_BASE}/ws/collab/{projekt['id']}?token={regist['token']}")
        await _recv_json(ws1)  # presence join
        await _recv_json(ws1)  # sync
        # Client versucht, den Namen zu fälschen — Server ersetzt ihn
        neues = {
            "type": "op", "op": "create",
            "objekt": {
                "id": "spoof-test1",
                "type": "attribut", "title": "Spoof-Test",
                "parent": projekt["id"],
                "data": {},
            },
            "user": "GEFÄLSCHTER-NAME",
        }
        await ws1.send(json.dumps(neues))
        # Persistenz: collab.yjs muss den ECHTEN Namen tragen
        await asyncio.sleep(0.2)
        p = storage.OBJEKTE_DIR / projekt["id"] / "collab.yjs"
        assert p.is_file()
        zeilen = [json.loads(z) for z in
                  p.read_text(encoding="utf-8").strip().splitlines()]
        assert zeilen[0]["user"] == "Karl Real"
        # Historie ebenso
        obj = storage.lade_objekt("spoof-test1")
        assert obj["title"] == "Spoof-Test"
        await ws1.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_ws_cursor_und_selection(temp_dir, server):
    """§19.4: Cursor + Selection an andere Clients mit echten User-Daten."""
    reg_a = _mach_user("Adam A", "adam@test.de")
    reg_b = _mach_user("Bea B", "bea@test.de")
    projekt = _test_projekt()

    async def run():
        ws_a = await websockets.connect(
            f"{WS_BASE}/ws/collab/{projekt['id']}?token={reg_a['token']}")
        await _recv_json(ws_a)  # presence join
        await _recv_json(ws_a)  # sync
        ws_b = await websockets.connect(
            f"{WS_BASE}/ws/collab/{projekt['id']}?token={reg_b['token']}")
        await _recv_json(ws_b)  # presence join (Bea)
        await _recv_json(ws_b)  # sync
        await _recv_json(ws_a)  # presence join von Bea bei Adam

        # Bea schickt Cursor → Adam bekommt sie mit echtem Namen + Farbe
        await ws_b.send(json.dumps({"type": "cursor", "x": 120, "y": 45}))
        msg = await _recv_json(ws_a)
        assert msg["type"] == "cursor"
        assert msg["user"] == "Bea B"
        assert msg["user_id"] == reg_b["user"]["id"]
        assert msg["farbe"].startswith("hsl(")
        assert msg["x"] == 120 and msg["y"] == 45

        # Bea schickt Selection → Adam sieht 'Bea B bearbeitet <node>'
        await ws_b.send(json.dumps({"type": "selection", "node_id": "K03_S05"}))
        msg = await _recv_json(ws_a)
        assert msg["type"] == "selection"
        assert msg["user"] == "Bea B"
        assert msg["node_id"] == "K03_S05"

        await ws_a.close()
        await ws_b.close()

    asyncio.new_event_loop().run_until_complete(run())


def test_collab_ws_farb_konsistent(temp_dir, server):
    """§19.4: Gleicher User bekommt auf zwei Verbindungen dieselbe Farbe."""
    regist = _mach_user("Nils", "nils@test.de")
    projekt = _test_projekt()

    async def run():
        ws1 = await websockets.connect(
            f"{WS_BASE}/ws/collab/{projekt['id']}?token={regist['token']}")
        p1 = await _recv_json(ws1)
        await _recv_json(ws1)  # sync
        ws2 = await websockets.connect(
            f"{WS_BASE}/ws/collab/{projekt['id']}?token={regist['token']}")
        p2 = await _recv_json(ws2)
        await _recv_json(ws2)  # sync
        assert p1["farbe"] == p2["farbe"]
        await ws1.close()
        await ws2.close()

    asyncio.new_event_loop().run_until_complete(run())
