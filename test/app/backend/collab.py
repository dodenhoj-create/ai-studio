# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Multi-User-Kollaboration via WebSocket (Konzept §13, §19.4).

Ein leichtgewichtiges JSON-CRDT-Protokoll (Operation Log + Last-Writer-Wins
pro Feld) — y-py ist auf Windows nicht verfügbar, deshalb ein eigenes
Protokoll, das dieselben Semantiken bietet:

- create/update/delete/move von Objekten
- presence (join/leave mit echtem User aus JWT §19.4)
- cursor/selection (§19.4): Cursor-Position + ausgewähltes Objekt broadcasten
- Persistenz nach data/objekte/<wurzel>/collab.yjs (JSONL)

Nachrichten-Format (Client → Server und Server → Client):

    {"type": "op", "op": "create", "objekt": {...}, "user": "..."}
    {"type": "op", "op": "update", "oid": "...", "felder": {...}, "user": "..."}
    {"type": "op", "op": "delete", "oid": "...", "user": "..."}
    {"type": "op", "op": "move", "oid": "...", "parent": "...", "user": "..."}
    {"type": "presence", "action": "join"|"leave", "user": "...", "clients": [...]}
    {"type": "cursor", "user": "...", "x": 0, "y": 0}                 (§19.4)
    {"type": "selection", "user": "...", "node_id": "..."|None}      (§19.4)
    {"type": "sync", "objekte": [...], "user": "..."}   # initialer Doc-Sync

§19.4 Auth: der User kommt aus dem JWT, nicht mehr aus dem Query-Parameter
`?user=`. Der Token steht entweder im sec-websocket-protocol-Header
(Subprotocol 'bearer.<jwt>') oder als Query-Param `?token=`.
Dev-Modus (keine User registriert): Fallback auf `?user=` (anonym).
"""
import asyncio
import hashlib
import json
import time
import uuid
from pathlib import Path

from fastapi import WebSocket, WebSocketDisconnect

from . import auth, storage

# ------------------------------------------------------------------ Protokoll

# Op-Typen (Konzept §13.2: create/update/delete/move)
OP_CREATE = "create"
OP_UPDATE = "update"
OP_DELETE = "delete"
OP_MOVE = "move"

# §19.4: Ephemere Broadcasts (kein Op-Log-Eintrag, keine Persistenz)
MSG_CURSOR = "cursor"
MSG_SELECTION = "selection"

# Felder, die bei update per Last-Writer-Wins gemerged werden
LWW_FELDER = ("title", "beschreibung", "status", "data", "links")


class CollabFehler(Exception):
    pass


# ------------------------------------------------------------------ User-Farbe (§19.4)

def user_farbe(user_id: str) -> str:
    """Deterministische HSL-Farbe aus der User-ID (hash → hue)."""
    h = int(hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:8], 16)
    return f"hsl({h % 360}, 65%, 55%)"


# ------------------------------------------------------------------ Manager

class CollabManager:
    """Verwaltet alle verbundenen Clients pro Projekt (Wurzel-ID).

    Jede Projekt-ID bekommt einen eigenen Raum mit eigener Client-Liste
    und eigenem Operation-Log (für Persistenz und Late-Joiner-Sync).
    """

    def __init__(self):
        # projekt_id -> {clients: [WebSocket], ops: [dict], users: {ws_id: name}}
        self._raeume: dict[str, dict] = {}
        self._lock = asyncio.Lock()

    def _raum(self, projekt_id: str) -> dict:
        if projekt_id not in self._raeume:
            self._raeume[projekt_id] = {
                "clients": [],       # list of WebSocket
                "users": {},         # ws_id -> {id, name, farbe} (§19.4)
                "ops": [],           # operation log
                "cursor": {},        # user_id -> {"x": ..., "y": ...} (§19.4)
                "selection": {},     # user_id -> node_id | None (§19.4)
            }
        return self._raeume[projekt_id]

    async def verbinden(self, ws: WebSocket, projekt_id: str, user: dict):
        """Client beitreten — Raum anlegen falls nötig, Presence broadcasten.

        §19.4: user ist ein dict {id, name, farbe} aus dem JWT — der
        query-param 'user' dient nur noch als Dev-Modus-Fallback.
        """
        await ws.accept()
        raum = self._raum(projekt_id)
        async with self._lock:
            raum["clients"].append(ws)
            raum["users"][id(ws)] = user
        await self._broadcast_presence(projekt_id, user, "join")

    async def trennen(self, ws: WebSocket, projekt_id: str):
        """Client entfernen — Presence broadcasten, Raum ggf. aufräumen."""
        raum = self._raum(projekt_id)
        user = raum["users"].pop(
            id(ws), {"id": "?", "name": "unbekannt", "farbe": user_farbe("?")})
        async with self._lock:
            if ws in raum["clients"]:
                raum["clients"].remove(ws)
            # §19.4: Cursor/Selection des Users wegräumen (id kann im Dev-Modus
            # None sein — pop(None, None) ist dann ein No-Op, ungefährlich).
            raum["cursor"].pop(user.get("id"), None)
            raum["selection"].pop(user.get("id"), None)
            # Persistenz bei letztem Client: Ops in Datei schreiben
            if not raum["clients"] and raum["ops"]:
                self._persistieren(projekt_id, raum["ops"])
                raum["ops"] = []
        await self._broadcast_presence(projekt_id, user, "leave")

    def _persistieren(self, projekt_id: str, ops: list[dict]) -> None:
        """Operation-Log als JSONL nach data/objekte/<wurzel>/collab.yjs schreiben."""
        try:
            wurzel = storage.finde_wurzel(projekt_id)
            ziel = storage.OBJEKTE_DIR / wurzel["id"] / "collab.yjs"
            ziel.parent.mkdir(parents=True, exist_ok=True)
            with ziel.open("a", encoding="utf-8") as f:
                for op in ops:
                    f.write(json.dumps(op, ensure_ascii=False) + "\n")
        except Exception:
            pass  # Persistenz darf nie die Laufzeit sprengen

    def _persistiere_sofort(self, projekt_id: str, op: dict) -> None:
        """Ein einzelnes Op sofort anhängen (für Tests einfacher prüfbar)."""
        try:
            wurzel = storage.finde_wurzel(projekt_id)
            ziel = storage.OBJEKTE_DIR / wurzel["id"] / "collab.yjs"
            ziel.parent.mkdir(parents=True, exist_ok=True)
            with ziel.open("a", encoding="utf-8") as f:
                f.write(json.dumps(op, ensure_ascii=False) + "\n")
        except Exception:
            pass

    async def broadcast(self, projekt_id: str, nachricht: dict,
                        exclude: WebSocket | None = None):
        """Nachricht an alle Clients eines Raums (außer exclude) senden."""
        raum = self._raum(projekt_id)
        async with self._lock:
            clients = list(raum["clients"])
        for client in clients:
            if client is exclude:
                continue
            try:
                await client.send_json(nachricht)
            except Exception:
                pass

    async def _broadcast_presence(self, projekt_id: str, user: dict,
                                  action: str):
        """§19.4: Presence mit echten User-Daten (id, name, farbe)."""
        raum = self._raum(projekt_id)
        clients = [
            {"user_id": u["id"], "name": u["name"], "farbe": u["farbe"]}
            for u in raum["users"].values()
        ]
        await self.broadcast(projekt_id, {
            "type": "presence",
            "action": action,
            "user": user["name"],
            "user_id": user["id"],
            "farbe": user["farbe"],
            "clients": clients,
        })

    # ------------------------------------------------- Cursor / Selection (§19.4)

    async def behandle_cursor(self, ws: WebSocket, projekt_id: str,
                              roh: dict) -> None:
        """Cursor-Broadcast: Position merken + an andere Clients weiterreichen.

        Ephemer — kein Op-Log, keine Persistenz. Late-Joiner bekommen Cursor
        absichtlich NICHT mit dem sync (zu flüchtig).
        """
        raum = self._raum(projekt_id)
        user = raum["users"].get(id(ws))
        if user is None:
            return
        x, y = roh.get("x"), roh.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            return
        raum["cursor"][user["id"]] = {"x": x, "y": y}
        await self.broadcast(projekt_id, {
            "type": MSG_CURSOR,
            "user": user["name"],
            "user_id": user["id"],
            "farbe": user["farbe"],
            "x": x,
            "y": y,
        }, exclude=ws)

    async def behandle_selection(self, ws: WebSocket, projekt_id: str,
                                 roh: dict) -> None:
        """Selection-Broadcast: User hat Objekt X selektiert (oder None).

        Basis für die Locking-Anzeige im Frontend (§19.4: "Julian bearbeitet
        K03_S05").
        """
        raum = self._raum(projekt_id)
        user = raum["users"].get(id(ws))
        if user is None:
            return
        node_id = roh.get("node_id")
        if node_id is not None and not isinstance(node_id, str):
            return
        raum["selection"][user["id"]] = node_id
        await self.broadcast(projekt_id, {
            "type": MSG_SELECTION,
            "user": user["name"],
            "user_id": user["id"],
            "farbe": user["farbe"],
            "node_id": node_id,
        }, exclude=ws)

    # ------------------------------------------------------------- Operationen

    def _wende_op_an(self, projekt_id: str, op: dict) -> dict | None:
        """Operation auf den lokalen Storage anwenden (Last-Writer-Wins).

        Rückgabe: das resultierende Objekt (für Broadcast an andere Clients)
        oder None bei Fehler — der Fehler wird an den Sender zurückgemeldet.
        """
        typ = op.get("op")
        user = op.get("user", "unknown")
        if typ == OP_CREATE:
            obj = op.get("objekt")
            if not obj or not obj.get("id"):
                raise CollabFehler("create braucht 'objekt' mit id")
            oid = obj["id"]
            # Id aus dem Op übernehmen: der Client hat das Objekt lokal schon
            # unter dieser Id angelegt, andere Clients referenzieren sie. Ein
            # serverseitiges neues_objekt() würde eine frische Id erzeugen und
            # den CRDT-Gedanken (eine Id, ein Objekt, überall) brechen.
            jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
            neues = {
                "id": oid,
                "type": obj["type"],
                "title": obj["title"],
                "status": obj.get("status", "entwurf"),
                "parent": obj.get("parent"),
                "children": list(obj.get("children") or []),
                "links": list(obj.get("links") or []),
                "created": obj.get("created", jetzt),
                "modified": jetzt,
                "beschreibung": obj.get("beschreibung", ""),
                "data": dict(obj.get("data") or {}),
            }
            if neues["parent"]:
                p = storage.lade_objekt(neues["parent"])
                p.setdefault("children", [])
                if oid not in p["children"]:
                    p["children"].append(oid)
                storage._schreibe_json(
                    storage.OBJEKTE_DIR / neues["parent"] / "objekt.json", p)
                storage._aktualisiere_index(p)
            storage._schreibe_json(storage.OBJEKTE_DIR / oid / "objekt.json", neues)
            storage._schreibe_renderung(neues)
            storage._aktualisiere_index(neues)
            storage.mit_historie(oid, {
                "ts": int(time.time()), "user": user,
                "action": "collab_create", "field": "*",
                "old": None, "new": neues})
            return neues
        if typ == OP_UPDATE:
            oid = op.get("oid")
            felder = op.get("felder") or {}
            if not oid:
                raise CollabFehler("update braucht 'oid'")
            obj = storage.lade_objekt(oid)
            # Last-Writer-Wins pro Feld: nur die erlaubten Felder werden gemerged
            for f in LWW_FELDER:
                if f in felder:
                    obj[f] = felder[f]
            obj["modified"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
            storage._schreibe_json(
                storage.OBJEKTE_DIR / oid / "objekt.json", obj)
            storage._schreibe_renderung(obj)
            storage._aktualisiere_index(obj)
            storage.mit_historie(oid, {
                "ts": int(time.time()), "user": user,
                "action": "collab_update", "field": ",".join(felder.keys()),
                "old": None, "new": felder})
            return obj
        if typ == OP_DELETE:
            oid = op.get("oid")
            if not oid:
                raise CollabFehler("delete braucht 'oid'")
            storage.loesche_objekt(oid)
            return {"id": oid}
        if typ == OP_MOVE:
            oid = op.get("oid")
            parent = op.get("parent")
            if not oid:
                raise CollabFehler("move braucht 'oid'")
            return storage.verschiebe_objekt(oid, parent, user=user)
        raise CollabFehler(f"Unbekannte Operation: {typ}")

    async def behandle_op(self, ws: WebSocket, projekt_id: str, roh: dict) -> None:
        """Eingehende Operation verarbeiten: anwenden + broadcasten + persistieren."""
        op = dict(roh)
        op.setdefault("ts", int(time.time()))
        op.setdefault("op_id", uuid.uuid4().hex[:8])
        raum = self._raum(projekt_id)
        try:
            ergebnis = self._wende_op_an(projekt_id, op)
        except CollabFehler as e:
            await ws.send_json({"type": "error", "nachricht": str(e)})
            return
        except storage.ObjektNichtGefunden as e:
            await ws.send_json({
                "type": "error",
                "nachricht": f"Objekt nicht gefunden: {e}"})
            return
        # Op ins Log und sofort persistieren (JSONL, append-only)
        raum["ops"].append(op)
        self._persistiere_sofort(projekt_id, op)
        # Broadcast an alle anderen Clients
        if ergebnis is not None:
            await self.broadcast(projekt_id, {
                "type": "op",
                "op": op,
                "objekt": ergebnis,
                "user": op.get("user"),
            }, exclude=ws)


# Globale Manager-Instanz (eine für die ganze App)
manager = CollabManager()


# ------------------------------------------------------------------ WebSocket

def _extrahiere_token(ws: WebSocket) -> str | None:
    """JWT aus dem WS-Handshake extrahieren (§19.4).

    Reihenfolge:
    1. sec-websocket-protocol-Header (Subprotocol 'bearer.<jwt>') — Browser
       können keine beliebigen Header setzen, aber wohl Subprotocols.
    2. Query-Parameter ?token=...  (Fallback, Standard in diesem Projekt)

    Rückgabe: der rohe Token-String oder None.
    """
    # 1. Subprotocol
    proto = ws.headers.get("sec-websocket-protocol") or ""
    for eintrag in proto.split(","):
        eintrag = eintrag.strip()
        if eintrag.startswith("bearer."):
            return eintrag[len("bearer."):]
    # 2. Query
    return ws.query_params.get("token")


async def _user_aus_request(ws: WebSocket) -> dict | None:
    """User aus dem Request ableiten (§19.4).

    - Gibt es registrierte User, muss ein gültiger JWT vorliegen (sonst None
      → close(4401) im Handler).
    - Dev-Modus (keine User): Fallback auf ?user=<name> als anonymer User.
    """
    # Dev-Modus: keine User registriert → Query-Param-Fallback wie bisher.
    # id=None signalisiert collab_websocket, den Sync UNGEFILTERT zu laden —
    # ein 'dev-<name>' User hat keinerlei Projekte und würde sonst eine
    # leere wurzeln-Liste bekommen (test_collab.py läuft im Dev-Modus).
    if auth.dev_modus_aktiv():
        name = ws.query_params.get("user") or f"anonym-{uuid.uuid4().hex[:4]}"
        return {"id": None, "name": name, "farbe": user_farbe(name)}

    token = _extrahiere_token(ws)
    if not token:
        return None
    try:
        user = await auth.get_user(token)
    except auth.AuthFehler:
        return None
    return {"id": user["id"], "name": user["name"],
            "farbe": user_farbe(user["id"])}


async def collab_websocket(ws: WebSocket, projekt_id: str):
    """WebSocket-Handler für /ws/collab/{projekt_id} (Konzept §13.1 + §19.4).

    Ablauf:
    1. Auth: JWT prüfen (User aus Token), sonst close(4401) ohne accept
    2. accept + join-Presence (mit echter User-ID/-Name/-Farbe)
    3. initialer Sync: aktueller Baum als 'sync'-Nachricht
    4. Loop: Ops/Cursor/Selection empfangen → anwenden, persistieren, broadcasten
    5. bei Disconnect: leave-Presence
    """
    user = await _user_aus_request(ws)
    if user is None:
        # §19.4: kein oder ungültiger Token bei registrierten Usern → ablehnen.
        # close() VOR accept() — der Client sieht einen Abbruch (kein 401
        # direkt möglich bei WS; 4401 ist die gängige App-Code-Konvention).
        await ws.close(code=4401)
        return
    # §19.4: Server-Ops tragen den User-NAMEN aus dem Token — nicht das, was
    # der Client mitschickt (sonst könnte ein Client einen fremden Namen
    # unterschreiben). 'user' im Op bleibt kompatibel zum bisherigen Format.
    await manager.verbinden(ws, projekt_id, user)
    try:
        # Initialer Sync: kompletter Baum (damit Late-Joiner den Stand haben).
        # user_id=None (Dev-Modus) = ungefiltert; echte User sehen nur ihre
        # eigenen Projekte (§19.3: Zugriffskontrolle greift auch im WS-Sync).
        baum = storage.baum(user_id=user["id"])
        await ws.send_json({
            "type": "sync",
            "objekte": [o for w in baum["wurzeln"] for o in w],  # flach? Nein:
            # Baum ist verschachtelt — wir senden die Wurzeln, Client baut Baum
            "wurzeln": baum["wurzeln"],
            "anzahl": baum["anzahl"],
        })
        while True:
            data = await ws.receive_text()
            try:
                nachricht = json.loads(data)
            except json.JSONDecodeError:
                await ws.send_json({"type": "error", "nachricht": "Ungültiges JSON"})
                continue
            typ = nachricht.get("type")
            if typ == "op":
                # §19.4: Server überschreibt user mit dem Token-Namen
                nachricht["user"] = user["name"]
                await manager.behandle_op(ws, projekt_id, nachricht)
            elif typ == MSG_CURSOR:
                await manager.behandle_cursor(ws, projekt_id, nachricht)
            elif typ == MSG_SELECTION:
                await manager.behandle_selection(ws, projekt_id, nachricht)
            elif typ == "ping":
                await ws.send_json({"type": "pong", "ts": int(time.time())})
            else:
                await ws.send_json({
                    "type": "error",
                    "nachricht": f"Unbekannter Nachrichtentyp: {typ}"})
    except WebSocketDisconnect:
        pass
    finally:
        await manager.trennen(ws, projekt_id)
