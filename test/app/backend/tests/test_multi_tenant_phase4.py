# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""MT Phase 4 (t_e65fd7d6) — Kündigungspipeline (Argon-Fix B13).

Hermetische Unit-Tests (kein PostgreSQL): crypto-Envelope, lifecycle-
Reminder-Logik (mit injizierter Mail-Fn + gefrorener Zeit), Read-Only-Gate-
Cache, Migration-0010-Kernobjekte. Async-Einstiegspunkte via asyncio.run()
(wie test_auth.py — kein pytest-asyncio-Plugin in dieser Suite). PG-
Integration läuft separat als E2E im Test-Container
(tests/e2e_workspace_phase4.py).
"""
import asyncio
import datetime as _dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from backend import crypto as crypto
from backend import lifecycle as lifecycle
from backend import database as database


# =============================================================================
# crypto.py — Envelope-Format + Backend-Gating
# =============================================================================

async def _async_const(v):
    return v


def test_backend_default_ist_none_ohne_env(monkeypatch):
    monkeypatch.delenv("KI_TENANT_ENVELOPE_BACKEND", raising=False)
    monkeypatch.delenv("KI_TENANT_ENVELOPE_SECRET", raising=False)
    assert crypto.backend_aktiv() == "none"


def test_backend_config_erfordert_secret(monkeypatch):
    monkeypatch.setenv("KI_TENANT_ENVELOPE_BACKEND", "config")
    monkeypatch.delenv("KI_TENANT_ENVELOPE_SECRET", raising=False)
    assert crypto.backend_aktiv() == "none"  # degradiert
    monkeypatch.setenv("KI_TENANT_ENVELOPE_SECRET", "test-secret-nicht-real")
    assert crypto.backend_aktiv() == "config"


def test_verpacke_und_entpacke_runde(monkeypatch):
    monkeypatch.setenv("KI_TENANT_ENVELOPE_BACKEND", "config")
    monkeypatch.setenv("KI_TENANT_ENVELOPE_SECRET", "test-secret-nicht-real")
    pytest.importorskip("cryptography")
    ws = "11111111-1111-1111-1111-111111111111"
    klar = {"gdprAndCompliance": {"personalDataProcessing": "yes"}}
    key_id = "00000000-0000-0000-0000-00000000000a"
    envelope = crypto.verpacke_dict(klar, ws, key_id)
    assert envelope[crypto.ENVELOPE_MARKER] == 1
    assert envelope["key_id"] == key_id
    assert envelope["alg"] == "AES-256-GCM"
    assert json.dumps(klar) not in json.dumps(envelope)  # kein Plaintext-Leak
    # Entpacken mit aktivem Key → Klartext zurück
    out = crypto.entpacke_wert(envelope, ws, lambda ws_, kid: crypto._material(ws))
    assert out == klar
    # Entpacken mit geschreddertem Key (resolver → None) → Envelope bleibt
    out2 = crypto.entpacke_wert(envelope, ws, lambda ws_, kid: None)
    assert out2 is envelope  # unverändert (ciphertext sichtbar, unlesbar)


def test_key_fingerprint_ist_sha256_und_nicht_material(monkeypatch):
    monkeypatch.setenv("KI_TENANT_ENVELOPE_BACKEND", "config")
    monkeypatch.setenv("KI_TENANT_ENVELOPE_SECRET", "test-secret-nicht-real")
    fpr = crypto.key_fingerprint("ws-a")
    assert len(fpr) == 64 and all(c in "0123456789abcdef" for c in fpr)
    assert fpr != crypto._material("ws-a")


def test_plaintext_durchlass_ohne_backend(monkeypatch):
    monkeypatch.setenv("KI_TENANT_ENVELOPE_BACKEND", "none")
    klar = {"foo": "bar"}
    assert crypto.verpacke_dict(klar, "ws-x", "kid") is klar
    # entpacke via nicht-Envelope → Wert unverändert
    assert crypto.entpacke_wert(klar, "ws-x", lambda a, b: None) is klar


# =============================================================================
# lifecycle.py — Reminder-Kette + Purging-Koordinierung
# =============================================================================

class _FakePool:
    """Minimaler asyncpg-Pool-Ersatz für lifecycle_scan (Reminder-Pfad)."""

    def __init__(self, rows, gesendete=None):
        self._rows = rows
        self._gesendete = gesendete or []
        self.inserts = []
        self.updates = []

    async def fetch(self, sql, *a):
        if "FROM julyve_enterprise.workspaces" in sql:
            return self._rows
        if "workspace_lifecycle_mails" in sql and "sent_at IS NOT NULL" in sql:
            return [{"etappe": e} for e in self._gesendete]
        raise AssertionError(f"unerwartetes fetch: {sql[:80]}")

    async def execute(self, sql, *a):
        if "INSERT INTO" in sql:
            self.inserts.append(a)
            return "INSERT 0 1"
        self.updates.append(a)
        return "UPDATE 1"

    async def fetchrow(self, sql, *a):
        return None

    async def fetchval(self, sql, *a):
        return None


def _cancel_row(ws_id: str, tage: int) -> dict:
    cancel = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=tage)
    return {"id": ws_id, "name": "AHD", "owner_user_id": "user-1",
            "schema_name": f"julyve_ws_{ws_id[:8]}", "tier_status": "canceled",
            "canceled_at": cancel}


def test_lifecycle_scan_ohne_pool_schlaegt_sauber_fehler(monkeypatch):
    async def _kein_pool():
        return None
    monkeypatch.setattr(database, "get_pool", _kein_pool, raising=True)
    erg = asyncio.run(lifecycle.lifecycle_scan())
    assert erg["gemahnt"] == 0 and erg["gepurged"] == 0
    assert erg["fehler"] == ["kein PostgreSQL-Pool"]


def test_lifecycle_scan_sendet_faellige_etappen(monkeypatch):
    """Tag 32: Etappe 1 + 30 fällig, 60/85 nicht. Purging nicht fällig."""
    gesendet = []

    def _mail(etappe, rest, to, name):
        gesendet.append((etappe, rest, to))

    ws_id = "22222222-2222-2222-2222-222222222222"
    pool = _FakePool([_cancel_row(ws_id, 32)])
    async def _pool():
        return pool
    monkeypatch.setattr(database, "get_pool", _pool, raising=True)
    monkeypatch.setattr(lifecycle, "_mail_empfaenger", lambda ws: _async_const("owner@test.local"))
    erg = asyncio.run(lifecycle.lifecycle_scan(sende_mail_fn=_mail))
    assert sorted(s[0] for s in gesendet) == [1, 30]
    assert len(pool.inserts) == 2
    assert erg["gemahnt"] == 2 and erg["gepurged"] == 0


def test_lifecycle_scan_kein_zweitversand(monkeypatch):
    """Bereits gesendete Etappen (sent_at NOT NULL) werden übersprungen."""
    gesendet = []
    ws_id = "22222222-2222-2222-2222-222222222222"
    pool = _FakePool([_cancel_row(ws_id, 32)], gesendete=[1, 30])
    async def _pool():
        return pool
    monkeypatch.setattr(database, "get_pool", _pool, raising=True)
    monkeypatch.setattr(lifecycle, "_mail_empfaenger", lambda ws: _async_const("owner@test.local"))
    erg = asyncio.run(lifecycle.lifecycle_scan(
        sende_mail_fn=lambda *a: gesendet.append(a)))
    assert gesendet == []  # nichts Neues gesendet
    assert erg["gemahnt"] == 0


def test_lifecycle_scan_purged_nach_90_tagen(monkeypatch):
    gepingt = {"purged": []}

    async def _purge(ws_id, schema_name=None):
        gepingt["purged"].append((ws_id, schema_name))
        return {"status": "gepurged"}

    ws_id = "33333333-3333-3333-3333-333333333333"
    pool = _FakePool([_cancel_row(ws_id, 91)])
    async def _pool():
        return pool
    monkeypatch.setattr(database, "get_pool", _pool, raising=True)
    monkeypatch.setattr(lifecycle, "_mail_empfaenger", lambda ws: _async_const("owner@test.local"))
    monkeypatch.setattr(lifecycle, "purge_workspace", _purge)
    erg = asyncio.run(lifecycle.lifecycle_scan(sende_mail_fn=lambda *a: None))
    assert len(gepingt["purged"]) == 1
    assert gepingt["purged"][0][0] == ws_id
    assert erg["gepurged"] == 1


def test_lifecycle_scan_tag_85_letzte_warnung(monkeypatch):
    """Tag 86: nur noch Etappe 85 fällig (1/30/60 bereits gesendet)."""
    gesendet = []
    ws_id = "55555555-5555-5555-5555-555555555555"
    pool = _FakePool([_cancel_row(ws_id, 86)], gesendete=[1, 30, 60])
    async def _pool():
        return pool
    monkeypatch.setattr(database, "get_pool", _pool, raising=True)
    monkeypatch.setattr(lifecycle, "_mail_empfaenger", lambda ws: _async_const("owner@test.local"))
    erg = asyncio.run(lifecycle.lifecycle_scan(
        sende_mail_fn=lambda *a: gesendet.append(a[0])))
    assert gesendet == [85]
    assert erg["gemahnt"] == 1


# =============================================================================
# database.py — Read-Only-Gate-Cache
# =============================================================================

def test_readonly_cache_ohne_pool_liefert_false(monkeypatch):
    async def _kein_pool():
        return None
    monkeypatch.setattr(database, "get_pool", _kein_pool, raising=True)
    database._ro_cache_leeren()
    assert asyncio.run(database.workspace_readonly_pruefen(
        "44444444-4444-4444-4444-444444444444")) is False


def test_ro_cache_leeren_gezielt():
    database._RO_CACHE.clear()
    database._RO_CACHE["ws-a"] = (0.0, True)
    database._ro_cache_leeren("ws-a")
    assert "ws-a" not in database._RO_CACHE
    database._RO_CACHE["ws-b"] = (0.0, True)
    database._ro_cache_leeren()
    assert not database._RO_CACHE


# =============================================================================
# arq-Queue-Drain (Review-Runde 1 F1) — Fake-Redis mit pickle-Payload
# =============================================================================

class _FakeArqRedis:
    """Fake eines redis-asyncio-Clients im arq 0.28-Datenmodell.

    - Queue = Sorted Set mit Member=job_id, Score=enqueue_ms
    - Payload = pickle-Bytes unter 'arq:job:<id>' (serialize_job-Format:
      {'t','f','a','k','et'})
    - In-Progress = Marker-Key 'arq:in-progress:<id>' (OHNE Queue-Suffix)
    - Abort = Sorted Set 'arq:abort' mit Member=job_id
    """

    def __init__(self):
        self.queues: dict[str, dict[str, float]] = {}
        self.jobs: dict[str, bytes] = {}
        self.inprog: set[str] = set()
        self.aborts: dict[str, float] = {}

    def zadd(self, name, mapping):
        """redis-Semantik: Anzahl NEUER Member; 'arq:abort' → Abort-ZSet."""
        if name == "arq:abort":
            neu = [k for k in mapping if k not in self.aborts]
            self.aborts.update(mapping)
            return len(neu)
        q = self.queues.setdefault(name, {})
        neu = [k for k in mapping if k not in q]
        q.update(mapping)
        return len(neu)

    def zrange(self, queue, start, end):
        items = sorted(self.queues.get(queue, {}).items(), key=lambda kv: kv[1])
        return [jid for jid, _ in items]

    def zrem(self, queue, member):
        q = self.queues.get(queue, {})
        if member in q:
            del q[member]
            return 1
        return 0

    def get(self, key):
        v = self.jobs.get(key)
        return v

    @staticmethod
    def scan_iter(pattern, count=None):  # noqa: ARG004 — Signatur wie redis
        prefix = pattern.rstrip("*")
        return [k for k in list(_FakeArqRedis._scan_keys) if k.startswith(prefix)]


# globale Key-Liste für scan_iter (Fake: Instanz-Attribut via Klassen-Var)
_FakeArqRedis._scan_keys = []

def _fake_scan_keys(self):  # Instanz-View
    return [k for k in sorted(self._scan_keys_global)] if False else []


def test_arq_drain_queue_entfernt_matching_jobs():
    """F1-Beweis: zrange-Member sind Job-IDs — Drain muss Payload nach
    arq:job:<id> laden, args/kwargs matchen und zrem ausfuehren."""
    import pickle
    import uuid as _uuid

    ws = str(_uuid.uuid4())
    fremd = str(_uuid.uuid4())

    def _serialize(fn, args, kwargs):
        # Minimal-Nachbau des arq.serialize_job-Formats
        import base64
        from datetime import datetime, timezone
        et = int(datetime.now(timezone.utc).timestamp() * 1000)
        return pickle.dumps({"t": 1, "f": fn, "a": args, "k": kwargs, "et": et})

    jid_match = "aa" + _uuid.uuid4().hex[:30]
    jid_match_kwargs = "bb" + _uuid.uuid4().hex[:30]
    jid_fremd = "cc" + _uuid.uuid4().hex[:30]
    jid_ghost = "dd" + _uuid.uuid4().hex[:30]  # Member ohne Payload

    r = _FakeArqRedis()
    r.zadd("q_free", {jid_match: 111.0, jid_fremd: 222.0, jid_ghost: 333.0})
    r.jobs["arq:job:" + jid_match] = _serialize("task_codegen", (ws + "_obj1",), {})
    r.jobs["arq:job:" + jid_match_kwargs] = _serialize(
        "task_code", (), {"session": ws})
    # Fremder Job: andere WS-UUID in args — darf NICHT entfernt werden
    r.queues.setdefault("q_free", {})[jid_match_kwargs] = 444.0
    r.jobs["arq:job:" + jid_fremd] = _serialize("task_codegen", (fremd + "_x",), {})

    entfernt = lifecycle._arq_drain_queue(r, "q_free", ws)
    assert entfernt == 2, f"erwartet 2 entfernt, got {entfernt}"
    verbleibend = set(r.zrange("q_free", 0, -1))
    assert verbleibend == {jid_fremd, jid_ghost}


def test_arq_drain_queue_touches_fremde_jobs_nicht():
    import pickle
    import uuid as _uuid

    ws = str(_uuid.uuid4())
    r = _FakeArqRedis()
    other = str(_uuid.uuid4())
    jid = "ee" + _uuid.uuid4().hex[:30]
    r.zadd("q_paid", {jid: 1.0})
    r.jobs["arq:job:" + jid] = pickle.dumps(
        {"t": 1, "f": "task_import", "a": (other,), "k": {}, "et": 0})
    assert lifecycle._arq_drain_queue(r, "q_paid", ws) == 0
    assert r.queues["q_paid"].get(jid) == 1.0


def test_arq_inprogress_scan_findet_laufende_jobs(monkeypatch):
    import pickle
    import uuid as _uuid

    ws = str(_uuid.uuid4())
    jid = "ff" + _uuid.uuid4().hex[:30]
    r = _FakeArqRedis()
    r.jobs["arq:job:" + jid] = pickle.dumps(
        {"t": 1, "f": "task_import_laufen", "a": (ws, "/tmp/x", "u1"),
         "k": {}, "et": 0})
    key = "arq:in-progress:" + jid
    monkeypatch.setattr(_FakeArqRedis, "_scan_keys", [key], raising=False)
    ids = lifecycle._arq_inprogress_scan(r, ws)
    assert ids == [jid]


def test_arq_inprogress_abort_markiert_arq_abort_zset():
    import uuid as _uuid

    r = _FakeArqRedis()
    ids = ["aa" + _uuid.uuid4().hex[:30], "bb" + _uuid.uuid4().hex[:30]]
    n = lifecycle._arq_inprogress_abort(r, ids)
    assert n == 2
    assert set(r.aborts) == set(ids)


def test_arq_inprogress_abort_leer_ist_noop():
    r = _FakeArqRedis()
    assert lifecycle._arq_inprogress_abort(r, []) == 0
    assert r.aborts == {}


def test_arq_scan_iter_liefert_instanz_keys(monkeypatch):
    """Regession: scan_iter muss Instanz-Keys sehen (Fake-Inkonsistenz-Falle)."""
    monkeypatch.setattr(_FakeArqRedis, "_scan_keys", ["arq:in-progress:x1"],
                        raising=False)
    r = _FakeArqRedis()
    assert list(r.scan_iter("arq:in-progress:*")) == ["arq:in-progress:x1"]


def test_purge_workspace_drained_ueber_helper_ohne_queue_env(monkeypatch):
    """purge_workspace ohne QUEUE_ENABLED: drained bleibt 0, kein Crash."""
    import uuid as _uuid

    from backend import queue as _queue_mod
    monkeypatch.setattr(_queue_mod, "QUEUE_ENABLED", False, raising=True)

    class _Pool:
        async def fetchrow(self, sql, *a):
            return {"schema_name": None}  # Guard bestanden, kein Schema

        async def execute(self, sql, *a):
            return "UPDATE 1"

        async def fetch(self, sql, *a):
            return []

    async def _pool():
        return _Pool()

    monkeypatch.setattr(database, "get_pool", _pool, raising=True)
    erg = asyncio.run(lifecycle.purge_workspace(str(_uuid.uuid4()), None))
    assert erg["status"] == "gepurged" and erg["arq_jobs_entfernt"] == 0


# =============================================================================
# Migration + Konzept-Abdeckung
# =============================================================================

def test_migration_0010_enthaelt_kernobjekte():
    p = database._SQL_DIR / "0010_multi_tenant_phase4_lifecycle.sql"
    assert p.is_file()
    sql = p.read_text(encoding="utf-8")
    assert "canceled_at" in sql and "purge_started_at" in sql
    assert "tenant_encryption_keys" in sql and "destroyed_at" in sql
    assert "workspace_lifecycle_mails" in sql
    assert "UNIQUE (workspace_id, etappe)" in sql


def test_reminder_texte_abdecken_konzept_etappen():
    """Konzept v006 §9.3: Tag 1, 30, 60, 85 mit Rest-Tages-Angaben."""
    assert set(lifecycle.REMINDER_ETAPPEN) == {1, 30, 60, 85}
    for etappe, (subject, body) in lifecycle.REMINDER_TEXTE.items():
        assert isinstance(subject, str) and subject
        # {rest}-Platzhalter fuellen sauber (so fuellt sie _reminder_mail_senden)
        assert body.format(rest=90 - etappe) == body.replace("{rest}", str(90 - etappe))
    # Formatierte Bodies (so sendet _reminder_mail_senden): Rest-Tages-Angaben
    b1 = lifecycle.REMINDER_TEXTE[1][1].format(rest=90)
    assert "90 Tage Schonfrist" in b1
    assert "60 Tage" in lifecycle.REMINDER_TEXTE[30][0]
    assert "30 Tage" in lifecycle.REMINDER_TEXTE[60][0]
    assert "5 Tage" in lifecycle.REMINDER_TEXTE[85][0]
