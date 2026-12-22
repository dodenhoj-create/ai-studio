# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Phase 3.2: Tier-Priorisierung + Import-Routing (Konzept §19.9).

Netzwerkfrei: queue.* wird auf TestDoubles gemonkeypatcht, Storage läuft auf
Temp-Verzeichnissen. Geprüft werden:

1. tier_prio() — Paid/Free/Dev-Fallback-Logik (subscription.tier)
2. /verfeinern: Queue-Pfad reicht wunsch + prio (paid) an die Queue durch
3. /generieren: Queue-Pfad reicht prio (free) an die Queue durch
4. /verfeinern + /generieren ohne Queue (QUEUE_ENABLED=False): alter
   Direktpfad, Ergebnis sofort (Fallback-Vertrag)
5. Chat-Endpoints (/api/objekte/{id}/chat, /api/projekte/{id}/chat) rufen
   _niemals_ die Queue — Direktpfad mit/ohne Redis (Phase-3.2-Hauptgebot)
6. import_handler.queue_import_laufen: prio-Weiterleitung
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import (auth_middleware, chat as _chat_mod,  # noqa: E402
                     generator, import_handler, llm, queue, storage)
from backend.main import app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """TestClient mit temporärem DATA_DIR + Queue-Modus wählbar per Test."""
    import backend.storage as storage_mod
    monkeypatch.setattr(storage_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage_mod, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage_mod, "INDEX_DB",
                        tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage_mod, "KANBAN_DB",
                        tmp_path / ".ki-dev" / "kanban.db")
    return TestClient(app)


# ------------------------------------------------------------------ tier_prio

def test_tier_prio_paid_tier():
    assert queue.tier_prio({"id": "u1", "subscription": {"tier": "business"}}) \
        == "paid"


def test_tier_prio_free_tier():
    assert queue.tier_prio({"id": "u2", "subscription": {"tier": "free"}}) \
        == "free"
    assert queue.tier_prio({"id": "u3", "subscription": {"tier": "starter"}}) \
        == "free"


def test_tier_prio_dev_fallback():
    """Dev-Modus-User (dict ohne subscription) und rohe user_id -> free."""
    assert queue.tier_prio({"id": "user", "rolle": "admin"}) == "free"
    assert queue.tier_prio("user") == "free"
    assert queue.tier_prio(None) == "free"


# ------------------------------------------------- Verfeinerung über Queue

def test_verfeinern_queue_reicht_prio_und_wunsch_durch(client, monkeypatch):
    """Paid-User + wunsch: beide landen im enqueue-Aufruf (§19.9)."""
    # §19.3-IDOR: Override-User ist Owner (eigene projekt.json), Tier paid
    obj = storage.neues_objekt("idee", "Rechnungs-Idee", user="paid-user")
    aufgerufen = {}

    async def fake_queue_verfeinerung(objekt_id, user_id, modell=None,
                                      wunsch="", prio=None):
        aufgerufen.update(objekt_id=objekt_id, user_id=user_id,
                          wunsch=wunsch, prio=prio)
        return {"queued": True, "job_id": "job-verf-1", "prioritaet": "paid"}

    monkeypatch.setattr(queue, "QUEUE_ENABLED", True)
    monkeypatch.setattr(queue, "queue_verfeinerung", fake_queue_verfeinerung)
    app.dependency_overrides[auth_middleware.get_current_user] = (
        lambda: {"id": "paid-user",
                 "subscription": {"tier": "professional"}})
    try:
        r = client.post(f"/api/objekte/{obj['id']}/verfeinern?wunsch=fokus+api")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    body = r.json()
    assert body["queued"] is True
    assert body["job"]["job_id"] == "job-verf-1"
    assert aufgerufen["wunsch"] == "fokus api"
    assert aufgerufen["prio"] == "paid"
    assert aufgerufen["user_id"] == "paid-user"


def test_verfeinern_ohne_queue_direktpfad(client, monkeypatch):
    """Fallback (REDIS_URL leer): direkt, Ergebnis sofort (Gradual Migration)."""
    obj = storage.neues_objekt("idee", "Direkt-Idee")
    monkeypatch.setattr(queue, "QUEUE_ENABLED", False)
    ergebnis = {"objekt": obj["id"], "erzeugt": [], "modell": "test",
                "status": "ok"}
    monkeypatch.setattr(generator, "verfeinere_objekt", lambda *a, **k: ergebnis)
    r = client.post(f"/api/objekte/{obj['id']}/verfeinern")
    assert r.status_code == 200
    assert r.json() == ergebnis


# ------------------------------------------------- Code-Gen über Queue

def test_generieren_queue_reicht_prio_durch(client, monkeypatch):
    """Free-User: enqueue mit prio='free', kein direkter Generator-Call."""
    # §19.3-IDOR: Projekt des Override-Users, damit der editor-Check greift
    idee = storage.neues_objekt("idee", "Code-Projekt", user="free-user")
    obj = storage.neues_objekt("konzept", "Code-Objekt-QuelL", parent=idee["id"])
    aufgerufen = {}

    async def fake_queue_codegen(objekt_id, user_id, modell=None, prio=None):
        aufgerufen.update(objekt_id=objekt_id, user_id=user_id, prio=prio)
        return {"queued": True, "job_id": "job-code-1", "prioritaet": "free"}

    monkeypatch.setattr(queue, "QUEUE_ENABLED", True)
    monkeypatch.setattr(queue, "queue_codegen", fake_queue_codegen)
    app.dependency_overrides[auth_middleware.get_current_user] = (
        lambda: {"id": "free-user"})  # kein Tier -> free

    try:
        r = client.post(f"/api/objekte/{obj['id']}/generieren")
    finally:
        app.dependency_overrides.clear()

    assert r.status_code == 200
    body = r.json()
    assert body["queued"] is True
    assert aufgerufen["prio"] == "free"
    assert aufgerufen["user_id"] == "free-user"


def test_generieren_ohne_queue_direktpfad(client, monkeypatch):
    """Fallback: generiere_code_allgemein + validiere direkt."""
    obj = storage.neues_objekt("konzept", "Direkt-Code")
    monkeypatch.setattr(queue, "QUEUE_ENABLED", False)
    monkeypatch.setattr(generator, "generiere_code_allgemein",
                        lambda oid: {"objekt": oid, "pfad": "x.py",
                                     "code": "print()", "modus": "llm",
                                     "modell": "m1"})
    monkeypatch.setattr(generator, "validiere_code_objekt", lambda oid: None)
    r = client.post(f"/api/objekte/{obj['id']}/generieren")
    assert r.status_code == 200
    body = r.json()
    assert body["pfad"] == "x.py"
    assert "queued" not in body


# ------------------------------------------------- Chat bleibt DIREKT

def test_chat_laeuft_niemals_ueber_queue(client, monkeypatch):
    """Hauptgebot: Chat-Endpoints queue-frei — mit UND ohne Redis."""
    obj = storage.neues_objekt("idee", "Chat-Objekt")
    for queue_an in (True, False):
        monkeypatch.setattr(queue, "QUEUE_ENABLED", queue_an)
        aufgerufen = {}

        def fake_objekt_chat(oid, text):
            aufgerufen["oid"] = oid
            return {"objekt": oid, "antwort": "direkt beantwortet"}

        monkeypatch.setattr(generator, "objekt_chat", fake_objekt_chat)
        # Falls Chat doch auf Queue gehen würde → enqueuer patzt laut:
        def boese_enqueue(*a, **k):
            raise AssertionError("Chat darf NICHT enqueue aufrufen (§19.9)")
        monkeypatch.setattr(queue, "enqueue", boese_enqueue)

        r = client.post(f"/api/objekte/{obj['id']}/chat",
                        json={"text": "Hallo"})
        assert r.status_code == 200, f"queue_an={queue_an}"
        assert r.json()["antwort"] == "direkt beantwortet"
        assert aufgerufen["oid"] == obj["id"]


def test_projekt_chat_laeuft_niemals_ueber_queue(client, monkeypatch, temp_dirs):
    """Projekt-Chat ebenfalls immer Direktruf (§19.9)."""
    idee = storage.neues_objekt("idee", "Projekt")
    for queue_an in (True, False):
        monkeypatch.setattr(queue, "QUEUE_ENABLED", queue_an)
        def fake_projekt_chat(pid, nachricht, verlauf=None):
            return {"projekt": pid, "antwort": "direkt",
                    "vorgeschlagene_tasks": [], "aktionen": [],
                    "quelle": "ollama-cloud"}
        monkeypatch.setattr(_chat_mod, "projekt_chat", fake_projekt_chat)
        def boese_enqueue(*a, **k):
            raise AssertionError("Projekt-Chat darf NICHT enqueue (§19.9)")
        monkeypatch.setattr(queue, "enqueue", boese_enqueue)
        r = client.post(f"/api/projekte/{idee['id']}/chat",
                        json={"nachricht": "Hallo"})
        assert r.status_code == 200, f"queue_an={queue_an}"
        assert r.json()["antwort"] == "direkt"


# ------------------------------------------------- Import über Queue

@pytest.fixture()
def temp_dirs(tmp_path, monkeypatch):
    import backend.import_handler as ih
    monkeypatch.setattr(ih, "DATA_DIR", tmp_path)
    monkeypatch.setattr(ih, "UPLOADS_DIR", tmp_path / "uploads")
    return tmp_path


def test_queue_import_laufen_reicht_prio_durch(monkeypatch):
    """Upload-Helfer: prio (free/paid) landet im enqueue."""
    aufgerufen = {}

    async def fake_enqueue(func, *args, prio="free", **kwargs):
        aufgerufen.update(func=func, args=args, prio=prio)
        return {"queued": True, "job_id": "job-imp-1", "prioritaet": prio}

    monkeypatch.setattr(queue, "enqueue", fake_enqueue)
    import asyncio
    ergebnis = asyncio.run(queue.queue_import_laufen("wurzel-1", "/p/x.accdb",
                                                     "u1", prio="paid"))
    assert aufgerufen["func"] == "task_import_laufen"
    assert aufgerufen["args"] == ("wurzel-1", "/p/x.accdb", "u1")
    assert aufgerufen["prio"] == "paid"
    assert ergebnis["queued"] is True


def test_import_endpoint_queue_pfad(tmp_path, monkeypatch):
    """POST /api/import: Access-Upload → Wurzel sofort, Analyse gequeued."""
    from backend.main import app as _app
    import backend.import_handler as ih
    import backend.queue as qmod
    import backend.storage as storage_mod
    gequeued = {}

    async def fake_laufen(wurzel_id, pfad, user_id, prio=None):
        gequeued.update(wurzel_id=wurzel_id, pfad=pfad, prio=prio)
        return {"queued": True, "job_id": "j1", "prioritaet": prio}

    # Phase 3.2: main.py ruft import_handler.queue_import_laufen (nicht
    # queue.queue_import_laufen) — deshalb auf dem ih-Modul patchen.
    monkeypatch.setattr(ih, "queue_import_laufen", fake_laufen)
    monkeypatch.setattr(qmod, "QUEUE_ENABLED", True)
    # Keine echte Redis-Queue noetig: enqueue wird hier nie gerufen, weil
    # queue_import_laufen gemonkeypatcht ist.

    client2 = TestClient(_app)
    fake_access = b"fake accdb content for test"
    r = client2.post("/api/import",
                     files={"files": ("datenbank.accdb", fake_access,
                                      "application/octet-stream")})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["wurzel_id"]
    assert body["strategie"].startswith("phasiert")
    assert gequeued["wurzel_id"] == body["wurzel_id"]
    assert gequeued["pfad"] == body["pfad"]
    assert gequeued["pfad"] and gequeued["pfad"].endswith(".accdb")


# ------------------------------------- Vollständige Verfeinerung über Queue
# (Befund 22.12.: SYNCHRON starb der Lauf am Cloudflare-Tunnel mit 524 und
# ohne Ergebnis — §10.1a läuft jetzt über denselben Queue-Pfad wie
# /verfeinern, mit Status-Stempel am Objekt für den Fehlerpfad.)

def test_verfeinern_vollstaendig_queue_gibt_job_handle(client, monkeypatch):
    """§10.1a über Queue: sofortige 200 + job_id (Tunnel-Kontrakt 22.12.)."""
    # §19.3-IDOR: Override-User ist Owner (eigene projekt.json), Tier paid
    obj = storage.neues_objekt("idee", "Voll-Idee", user="paid-user")
    aufgerufen = {}

    async def fake_queue_voll(objekt_id, user_id, prio=None):
        aufgerufen.update(objekt_id=objekt_id, user_id=user_id, prio=prio)
        return {"queued": True, "job_id": "job-voll-1", "prioritaet": "paid"}

    monkeypatch.setattr(queue, "QUEUE_ENABLED", True)
    monkeypatch.setattr(queue, "queue_verfeinerung_vollstaendig", fake_queue_voll)
    app.dependency_overrides[auth_middleware.get_current_user] = (
        lambda: {"id": "paid-user",
                 "subscription": {"tier": "professional"}})
    try:
        r = client.post(f"/api/objekte/{obj['id']}/verfeinern_vollstaendig")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["queued"] is True
    assert body["job"]["job_id"] == "job-voll-1"
    assert aufgerufen["objekt_id"] == obj["id"]
    assert aufgerufen["user_id"] == "paid-user"
    assert aufgerufen["prio"] == "paid"


def test_verfeinern_vollstaendig_ohne_queue_direktpfad(client, monkeypatch):
    """Gradual Migration (REDIS_URL leer): wie /verfeinern direkt + sofort."""
    obj = storage.neues_objekt("idee", "Direkt-Voll-Idee")
    monkeypatch.setattr(queue, "QUEUE_ENABLED", False)
    ergebnis = {"objekt": obj["id"], "anzahl_erzeugt": 3,
                "max_tiefe": 2, "garantie": True, "organisch_beendet": True,
                "schritte": [], "uebersprungen": [], "erzeugte_typen": [],
                "modell": "test"}
    monkeypatch.setattr(generator, "verfeinern_vollstaendig",
                        lambda *a, **k: ergebnis)
    r = client.post(f"/api/objekte/{obj['id']}/verfeinern_vollstaendig")
    assert r.status_code == 200
    assert r.json() == ergebnis


def test_task_vollstaendig_body_stempelt_fertig_am_objekt(client, monkeypatch):
    """Job-Body: erfolgreich gelaufene Hierarchie macht sich am Objekt sichtbar."""
    obj = storage.neues_objekt("idee", "Stempel-Ja")
    monkeypatch.setattr(
        generator, "verfeinern_vollstaendig",
        lambda oid, *a, **k: {"objekt": oid, "anzahl_erzeugt": 7,
                              "anzahl_objekte": 8, "max_tiefe": 3,
                              "garantie": True, "organisch_beendet": True})
    erg = queue._verfeinerung_vollstaendig_body(
        {"job_id": "job-stempel-1"}, obj["id"], "u1")
    assert erg["objekt"] == obj["id"]
    assert erg["anzahl_erzeugt"] == 7
    assert erg["roh"]["anzahl_objekte"] == 8
    stempel = storage.lade_objekt(obj["id"])["data"]["verfeinern_voll_status"]
    assert stempel["status"] == "fertig"
    assert stempel["anzahl_erzeugt"] == 7
    assert stempel["job_id"] == "job-stempel-1"
    assert "fehler" not in stempel


def test_task_vollstaendig_body_fehlerpfad_stempelt_und_reicht_weiter(client,
                                                                      monkeypatch):
    """Job-Body: interner Fehler wird AM OBJEKT sichtbar (Befund 22.12., Punkt 2)."""
    obj = storage.neues_objekt("idee", "Stempel-Fehler")
    storage.update_objekt(obj["id"], {"data": {"fachinhalt": "wichtig"}},
                          user="user")

    def explodiert(oid, *a, **k):
        raise llm.LLMFehler("Modell ollama-cloud offline (429)")

    monkeypatch.setattr(generator, "verfeinern_vollstaendig", explodiert)
    with pytest.raises(llm.LLMFehler):
        queue._verfeinerung_vollstaendig_body(
            {"job_id": "job-stempel-2"}, obj["id"], "u1")
    # Status am Objekt: fehlgeschlagen + fehler-Text; bestehende data-Schlüssel
    # (fachinhalt) müssen das Stempeln überleben (update_objekt ersetzt data).
    stempel = storage.lade_objekt(obj["id"])["data"]["verfeinern_voll_status"]
    assert stempel["status"] == "fehlgeschlagen"
    assert "Modell ollama-cloud offline" in stempel["fehler"]
    assert stempel["job_id"] == "job-stempel-2"
    assert storage.lade_objekt(obj["id"])["data"]["fachinhalt"] == "wichtig"


# ------------------------------------- Status-Aggregat: arq-0.28-Layout
# (Befund t_1a13195e: 'arq:q_free'/'arq:in-progress:q_free' existieren nie —
# Queue-Zsets liegen NACKT unter q_free/q_paid, laufende Jobs sind Einzel-Keys
# arq:in-progress:<job_id>. Netzwerkfrei ueber einen Redis-Stub.)


class _FakeQueueRedis:
    """Redis-Stub im arq-0.28-Layout: nackte Queue-Zsets + Einzel-Keys."""

    def __init__(self, zsets=None, in_progress=(), payloads=(), blobs=None):
        self._zsets = zsets or {}
        self._keys = {f"arq:in-progress:{j}" for j in in_progress}
        self._keys |= {f"arq:job:{j}" for j in payloads}
        self._blobs = blobs or {}

    def pipeline(self, transaction=False):
        return _FakePipe(self)

    def zcard(self, name):
        return len(self._zsets.get(name, {}))

    def zscore(self, name, member):
        return self._zsets.get(name, {}).get(member)

    def scan_iter(self, match=None, count=None):
        import fnmatch
        for k in sorted(self._keys):
            if match is None or fnmatch.fnmatch(k, match):
                yield k.encode()

    def exists(self, *names):
        return sum(1 for n in names if n in self._keys)

    def get(self, name):
        return self._blobs.get(name)


class _FakePipe:
    def __init__(self, fake):
        self._fake = fake
        self._ops = []

    def zcard(self, name):
        self._ops.append(name)

    def execute(self):
        return [self._fake.zcard(n) for n in self._ops]


def _patche_redis(monkeypatch, fake):
    """queue_status/job_status auf den Stub lenken (from_url + QUEUE_ENABLED)."""
    import redis as redis_lib
    monkeypatch.setattr(queue, "QUEUE_ENABLED", True)
    monkeypatch.setattr(redis_lib, "from_url", lambda *a, **k: fake)


def test_queue_status_zaehlt_wartende_und_laufende(monkeypatch):
    """Laufender Job bleibt im Queue-Zset + hat Einzel-Key: running=1,
    queued=Zset minus laufende — die alte Phantom-Key-Zaehlung war immer 0."""
    fake = _FakeQueueRedis(
        zsets={"q_free": {"j-wartet-a": 1.0, "j-laeuft": 2.0},
               "q_paid": {"j-wartet-paid": 3.0}},
        in_progress=("j-laeuft",))
    _patche_redis(monkeypatch, fake)
    s = queue.queue_status()
    assert s["enabled"] is True
    assert s["running"] == 1
    assert s["queued"] == 2
    assert s["queues"] == {"free": 1, "paid": 1}
    assert s["in_progress"] == {"free": 1, "paid": 0}
    assert s["jobs"] == [{"job_id": "j-laeuft"}]


def test_queue_status_ohne_redis_direktpfad(monkeypatch):
    monkeypatch.setattr(queue, "QUEUE_ENABLED", False)
    assert queue.queue_status() == {
        "enabled": False, "queued": 0, "running": 0,
        "note": "REDIS_URL nicht gesetzt — Direktpfad aktiv"}


def test_job_status_wartet_im_enqueue_pick_fenster(monkeypatch):
    """Der tote 'arq:q_free'-Key machte 'wartet' unerreichbar und lieferte im
    Enqueue→Pick-Fenster 'unbekannt' (Befund 22.12.) — Fix: nacktes Zset."""
    fake = _FakeQueueRedis(zsets={"q_free": {"job-frisch": 1.0}})
    _patche_redis(monkeypatch, fake)
    assert queue.job_status("job-frisch") == {"job_id": "job-frisch",
                                              "status": "wartet"}


def test_job_status_laufend_ueber_einzelkey(monkeypatch):
    fake = _FakeQueueRedis(zsets={"q_free": {"job-run": 1.0}},
                           in_progress=("job-run",))
    _patche_redis(monkeypatch, fake)
    assert queue.job_status("job-run") == {"job_id": "job-run",
                                           "status": "laufend"}


def test_job_status_unbekannt_erst_nach_doppelpruefung(monkeypatch):
    """Unbekannte job_id: 'unbekannt' — erst nach der kurzen Doppelpruefung."""
    fake = _FakeQueueRedis()
    _patche_redis(monkeypatch, fake)
    monkeypatch.setattr("time.sleep", lambda s: None)
    assert queue.job_status("job-gibts-nicht") == {"job_id": "job-gibts-nicht",
                                                  "status": "unbekannt"}


def test_job_status_payload_im_uebergang_gilt_als_wartet(monkeypatch):
    """Payload vorhanden, weder Zset noch in-progress: 'wartet' + Hinweis
    statt 'unbekannt' — das Uebergangsfenster verliert seinen Fehler-Charakter."""
    fake = _FakeQueueRedis(payloads=("job-uebergang",))
    _patche_redis(monkeypatch, fake)
    monkeypatch.setattr("time.sleep", lambda s: None)
    z = queue.job_status("job-uebergang")
    assert z["status"] == "wartet"
    assert z["job_id"] == "job-uebergang"
    assert z.get("note")


def test_job_status_fertig_aus_result_blob(monkeypatch):
    """fertig-Pfad gegen echten arq-Result-Blob (serialize_result)."""
    from arq.jobs import serialize_result
    blob = serialize_result(
        function="task_verfeinerung", args=(), kwargs={}, job_try=1,
        enqueue_time_ms=1700000000000, success=True,
        result={"objekt": "o1", "erzeugt": 2},
        start_ms=1700000000000, finished_ms=1700000000500,
        ref="t", queue_name="q_free", job_id="job-fertig")
    fake = _FakeQueueRedis(blobs={"arq:result:job-fertig": blob})
    _patche_redis(monkeypatch, fake)
    z = queue.job_status("job-fertig")
    assert z["status"] == "fertig"
    assert z["function"] == "task_verfeinerung"
    assert "objekt" in z["ergebnis"]


def test_job_status_fehlgeschlagen_mit_fehlertext(monkeypatch):
    """fehlgeschlagen-Pfad: success=False + Exception-Text (§19.9-Vertrag)."""
    from arq.jobs import serialize_result
    blob = serialize_result(
        function="task_verfeinerung", args=(), kwargs={}, job_try=1,
        enqueue_time_ms=1700000000000, success=False,
        result=RuntimeError("Modell offline (429)"),
        start_ms=1700000000000, finished_ms=1700000000500,
        ref="t", queue_name="q_free", job_id="job-kaputt")
    fake = _FakeQueueRedis(blobs={"arq:result:job-kaputt": blob})
    _patche_redis(monkeypatch, fake)
    z = queue.job_status("job-kaputt")
    assert z["status"] == "fehlgeschlagen"
    assert "Modell offline" in z["fehler"]