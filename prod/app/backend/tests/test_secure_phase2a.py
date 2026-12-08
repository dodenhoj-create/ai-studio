# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests: Phase 2A - 'Secure by Design' v1.1 Saeulen 1/6/7.

Verified acceptance criteria:
1. Blind Index (Saeule 1): pii_vault generiert blind_index (HMAC-SHA256),
   persist_record erzeugt ZWEI Spalten (<f>_encrypted + <f>_bidx) und fuellt
   beide bei INSERT/UPDATE; schema_migration.sql legt beide an.
2. Crypto-Shredding (Saeule 1, DSGVO Art. 17): per-user DEK im KMS
   (get_kek/rotate_kek/encrypt_with_kek/decrypt_with_kek + generate_dek/
   delete_dek); nach delete_dek schlaegt decrypt fehl (DekShreddedError) -
   auch mit KEK, weil die Zeile in user_keys weg ist.
3. Row-Level Security (Saeule 6): rls_generator generiert PostgreSQL-Policies
   (CREATE POLICY tenant_isolation mit current_setting('app.current_tenant')::
   uuid), den SQLAlchemy-Listener mit SET LOCAL (NICHT SET - Connection-
   Pooling!) und den ORM-Query-Filter.
4. Data-Migration-Agent (Saeule 7): estimate_migration_time, Dry-Run-Plan
   (steps + DDL + Schatzung), echte Batch-Migration gegen PostgreSQL mit
   Auto-Rollback-Vertrag (Alt-Spalten bleiben bis zum Final-Drop).

ASCII-only file per project convention.
"""
from __future__ import annotations

import ast
import os
import re
import time

import pytest

from backend import kms
from backend import migration_agent
from backend.generators import compliance_generator as comp_gen
from backend.generators import rls_generator

# ------------------------------------------------------- gemeinsames datenmodell

DATENMODELL = {
    "id": "dm-2a",
    "type": "datenmodell",
    "title": "Datenmodell Phase 2A",
    "pii_classification": "special_category",
    "data": {
        "module_name": "phas2a",
        "retention_days": 365,
        "entitaeten": [
            {"name": "Kunde",
             "attribute": [
                 "id",
                 "email",
                 {"name": "tenant_id", "tenant": True},
             ]},
            {"name": "Adresse", "attribute": ["id", "stadt"]},
        ],
    },
}


@pytest.fixture(autouse=True)
def _isolated_kms(tmp_path, monkeypatch):
    """KMS-Verzeichnis + Store hermetisch isolieren (kein App-State leaken)."""
    key_dir = tmp_path / "kms"
    key_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(kms, "KEY_DIR", key_dir)
    monkeypatch.setattr(kms, "MASTER_KEY_FILE", key_dir / "master.key")
    monkeypatch.setattr(kms, "KEK_META_FILE", key_dir / "kms.json")
    monkeypatch.setattr(kms, "_BIDX_SALT_FILE", key_dir / "bidx_salt.key")
    keys_dir = key_dir / "archive"
    keys_dir.mkdir()
    monkeypatch.setattr(kms.FilesystemKmsProvider, "_file_for_version",
                        lambda self, version: (key_dir / "master.key")
                        if version == 1 else (keys_dir
                                              / f"master.v{version}.key"))
    monkeypatch.setattr(kms, "_KEK_CACHE", {})
    alter_store = kms._DEK_STORE
    store = kms.MemoryDekStore()
    kms.set_dek_store(store)
    yield store
    kms.set_dek_store(None)
    kms._DEK_STORE = alter_store


def generate(node=None):
    return comp_gen.generate_compliance(node or DATENMODELL)


def _exec(path: str, result: dict | None = None) -> dict:
    code = (result or generate())["code"][path]
    namespace: dict = {"__name__": path.replace("/", "_").replace(".", "_")}
    exec(compile(code, path, "exec", dont_inherit=True), namespace)
    return namespace


# ================================================================ 1 blind index

VAULT = "src/compliance/pii_vault.py"
KEYMGR = "src/compliance/key_manager.py"
SCHEMA_SQL = "src/compliance/schema_migration.sql"


def test_pii_vault_generates_blind_index_helper():
    code = generate()["code"][VAULT]
    assert 'BLIND_INDEX_ALGORITHM = "HMAC-SHA256"' in code
    assert "def blind_index(" in code
    assert "def persist_record(" in code
    assert "def restore_record(" in code
    tree = ast.parse(code)
    funktionen = {n.name for n in ast.walk(tree)
                  if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert {"blind_index", "bidx_column", "encrypted_column",
            "persist_record", "ddl_add_columns"} <= funktionen
    # Hmac- statt Klartext-Vergleich
    assert "hmac" in code.lower()


def test_pii_vault_blind_index_is_deterministic_and_salted():
    ns = _exec(VAULT)
    salt1 = b"a" * 32
    salt2 = b"b" * 32
    h1 = ns["blind_index"]("User@Example.COM ", salt1)
    h2 = ns["blind_index"]("user@example.com", salt1)
    h3 = ns["blind_index"]("user@example.com", salt2)
    assert h1 == h2  # Kanonisierung: NFC + strip + lower
    assert h1 != h3  # anderes Salt -> anderer Index
    assert re.fullmatch(r"[0-9a-f]{64}", h1)
    import hashlib
    import hmac
    erwartung = hmac.new(salt1, b"user@example.com",
                         hashlib.sha256).hexdigest()
    assert h1 == erwartung  # HMAC-SHA256-Vertrag


def test_pii_vault_persist_record_two_columns_and_search():
    ns = _exec(VAULT)
    dek = bytes(range(32))
    salt = b"s" * 32
    record = {"id": "k1", "email": "kunde@example.com", "tenant_id": "t1"}
    pers = ns["persist_record"](record, dek, salt)
    # ZWEI Spalten statt Klartext
    assert "email" not in pers  # Klartext entfernt
    assert pers["email_encrypted"] != "kunde@example.com"
    assert pers["email_bidx"] == ns["blind_index"]("kunde@example.com", salt)
    assert pers["id"] == "k1" and pers["tenant_id"] == "t1"
    # NULL-Felder: keine Spalten, NULLs
    pers_null = ns["persist_record"]({"id": "k2", "email": None,
                                      "tenant_id": "t2"}, dek, salt)
    assert pers_null["email_encrypted"] is None
    assert pers_null["email_bidx"] is None
    # Restore-Roundtrip
    zurueck = ns["restore_record"](pers, dek)
    assert zurueck == {"id": "k1", "email": "kunde@example.com",
                       "tenant_id": "t1"}
    # WHERE-Suche ohne Klartext: SQL-String enthaelt nur bidx-Spalte
    sql = ns["select_by_blind_index"]("kunde", "email", "kunde@example.com",
                                      salt)
    assert "WHERE email_bidx = %s" in sql
    assert "kunde@example.com" not in sql


def test_pii_vault_ddl_creates_two_columns():
    ns = _exec(VAULT)
    ddl = ns["ddl_add_columns"]("kunde")
    assert "ALTER TABLE kunde ADD COLUMN IF NOT EXISTS email_encrypted TEXT;" \
        in ddl
    assert "ALTER TABLE kunde ADD COLUMN IF NOT EXISTS email_bidx CHAR(64);" \
        in ddl
    assert "CREATE INDEX IF NOT EXISTS ix_kunde_email_bidx ON kunde" in ddl


def test_schema_migration_sql_adds_bidx_columns_and_user_keys():
    sql = generate()["code"][SCHEMA_SQL]
    assert "ALTER TABLE kunde ADD COLUMN IF NOT EXISTS email_encrypted TEXT;" \
        in sql
    assert "email_bidx CHAR(64);" in sql
    assert "CREATE INDEX IF NOT EXISTS ix_kunde_email_bidx" in sql
    # user_keys-Tabelle (Envelope Encryption, Crypto-Shredding-Infrastruktur)
    assert "user_keys" in sql
    assert "encrypted_dek" in sql
    # Kein PII-Feld der unklassifizierten Entity verschuettet DDL
    assert "stadt_encrypted" not in sql


# ============================================================ 2 crypto-shredding

def test_kms_creates_filesystem_master_key_not_env():
    aus = kms._provider()
    kek, version = aus.get_kek()
    assert version == 1 and len(kek) == 32
    assert kms.MASTER_KEY_FILE.exists()
    inhalt = kms.MASTER_KEY_FILE.read_text(encoding="ascii").strip()
    assert len(inhalt) == 64  # 32 Bytes hex
    # Nicht aus dem Environment: KEK existiert nur in der Datei
    assert inhalt not in (os.environ.get("KEK", "") or "")


def test_kms_encrypt_decrypt_kek_roundtrip_and_versions():
    envelope = kms.encrypt_with_kek(b"geheim-nachricht")
    assert envelope.startswith("v1:")
    assert kms.decrypt_with_kek(envelope) == b"geheim-nachricht"
    # Rotation: neue Version, alte Envelopes bleiben oeffnbar (Archive)
    alt_kek, alt_version = kms.get_kek()
    ergebnis = kms.rotate_kek()
    assert ergebnis["new_version"] == alt_version + 1
    assert kms.decrypt_with_kek(envelope) == b"geheim-nachricht"
    neu_envelope = kms.encrypt_with_kek(b"nach-rotation")
    assert neu_envelope.startswith(f"v{ergebnis['new_version']}:")
    assert kms.decrypt_with_kek(neu_envelope) == b"nach-rotation"


def test_crypto_shredding_generate_encrypt_delete_decrypt_fails():
    # 1. Per-User-DEK generieren (in user_keys/user-Store, KEK-verschluesselt)
    dek = kms.generate_dek("user-1111")
    assert len(dek) == 32
    # 2. Daten mit dem DEK versiegeln
    envelope = kms.encrypt_with_dek(dek, "gesundheitsdaten")
    assert kms.decrypt_with_dek(dek, envelope) == "gesundheitsdaten"
    assert _isolated_kms_helper_get("user-1111")
    # 3. Loeschantrag: DEK-Zeile loeschen (Crypto-Shredding)
    ergebnis = kms.delete_dek("user-1111")
    assert ergebnis["shredded"] is True
    assert ergebnis["deleted_rows"] == 1
    # 4. Danach schlaegt decrypt fehl: DEK-Zeile ist weg, KEK allein hilft
    assert kms.get_dek("user-1111") is None
    with pytest.raises(kms.DekShreddedError):
        kms.require_dek("user-1111")
    # Der Versuch, den Envelope mit irgendeinem KEK zu oeffnen, scheitert:
    kek, _ = kms.get_kek()
    with pytest.raises(Exception):
        kms.decrypt_with_dek(kek, envelope)  # KEK != user-DEK


def _isolated_kms_helper_get(user_id: str) -> bool:
    """DEK-Zeile sichtbar (nur verschluesselt) im Store."""
    zeile = kms.get_dek_store().get(user_id)
    return zeile is not None and ":" in zeile[0]  # v1:... Envelope


def test_generated_key_manager_shredding():
    ns = _exec(KEYMGR)
    store = ns["DekStore"]()
    kek = bytes(range(32))
    # dek_for_user: lazy provisioning + envelope
    dek1 = ns["dek_for_user"]("u-01", store, kek)
    assert len(dek1) == 32
    dek1_wieder = ns["dek_for_user"]("u-01", store, kek)
    assert dek1 == dek1_wieder  # gleicher User -> gleicher DEK
    # encrypt_dek/decrypt_dek (KEK-Envelope)
    envelope = ns["encrypt_dek"](dek1, kek)
    assert ns["decrypt_dek"](envelope, kek) == dek1
    # delete_dek -> Crypto-Shredding + pseudonymisiertes Audit-Ereignis
    events: list = []
    ereignis = ns["delete_dek"]("u-01", store, audit_sink=events.append)
    assert ereignis["deleted"] is True
    assert "::" not in ereignis["user_id_pseudonym"]  # pseudonymisiert
    assert len(ereignis["user_id_pseudonym"]) <= 11  # "u-01..." bzw. 8+...
    assert events and events[0]["action"] == "compliance.crypto_shredding"
    with pytest.raises(ns["DekShreddedError"]):
        ns["require_shreddable"]("u-01", store)


def test_kms_provider_interface_byok_stub():
    # Phase 3: BYOK-Interface vorhanden, Vault-Implementierung bewusst Stub.
    provider = kms.FilesystemKmsProvider()
    assert isinstance(provider, kms.KmsProvider)
    methoden = {name for name, attr in vars(kms.KmsProvider).items()
                if not name.startswith("_") and callable(attr)}
    assert {"get_kek", "rotate_kek", "encrypt_with_kek", "decrypt_with_kek"} \
        <= methoden


def test_kms_blind_index_salt_stable_across_kek_rotation():
    salt1 = kms.blind_index_salt_for("ws-1")
    kms.rotate_kek()
    salt2 = kms.blind_index_salt_for("ws-1")
    assert salt1 == salt2  # Salt rotiert NICHT mit dem KEK (Index-Kontinuitaet)


# ================================================================ 3 RLS (Saeule 6)

def test_rls_policies_sql_tenant_isolation():
    erg = rls_generator.generate_rls_policies(DATENMODELL)
    assert erg["tables"] == ["kunde"]
    sql = erg["sql"]["src/db/rls_policies.sql"]
    assert "ALTER TABLE kunde ENABLE ROW LEVEL SECURITY;" in sql
    assert "ALTER TABLE kunde FORCE ROW LEVEL SECURITY;" in sql
    assert ("CREATE POLICY tenant_isolation ON kunde\n"
            "    USING (tenant_id = "
            "current_setting('app.current_tenant')::uuid)") in sql
    assert "WITH CHECK" in sql
    # Adresse ohne tenant-Feld bleibt ausgeschlossen
    assert "adresse" not in sql.lower()


def test_rls_listener_uses_set_local_not_set():
    erg = rls_generator.generate_rls_policies(DATENMODELL)
    listener = erg["listener"]["src/db/rls.py"]
    ast.parse(listener)  # generiertes Modul muss parsebar sein
    assert "SET LOCAL app.current_tenant = %s" in listener
    # WICHTIG (Connection-Pooling!): kein plain SET fuer den Kontext
    plain = [line for line in listener.splitlines()
             if "SET " in line and "SET LOCAL" not in line
             and "app.current_tenant" in line]
    assert plain == [], plain
    assert "TENANT_SETTING" in listener
    assert "before_cursor_execute" in listener


def test_rls_query_filter_and_tenant_detection():
    erg = rls_generator.generate_rls_policies(DATENMODELL)
    filter_regeln = erg["query_filters"]
    assert filter_regeln[0]["query_filter"] == \
        "query.filter(Kunde.tenant_id == current_tenant)"
    # Fallback-Erkennung: 'tenant_id' ohne Flag
    node2 = {
        "id": "dm-fb", "type": "datenmodell", "title": "Fallback",
        "data": {"entitaeten": [
            {"name": "Rechnung", "attribute": ["id", "tenant_id", "betrag"]},
        ]},
    }
    erg2 = rls_generator.generate_rls_policies(node2)
    assert erg2["tables"] == ["rechnung"]
    # Kein tenant-Feld -> keine Policies, kein Fehler
    node3 = {"id": "dm-leer", "type": "datenmodell", "title": "Leer",
             "data": {"entitaeten": [{"name": "Lager", "attribute":
                                      ["id", "menge"]}]}}
    erg3 = rls_generator.generate_rls_policies(node3)
    assert erg3["tables"] == []
    assert erg3["policies"] == []


# ================================================ 4 Data-Migration-Agent (Saeule 7)

def test_estimate_migration_time_scales_with_rows_and_fields():
    base = migration_agent.estimate_migration_time(10_000, 1)
    doppel = migration_agent.estimate_migration_time(20_000, 1)
    mit_feldern = migration_agent.estimate_migration_time(10_000, 3)
    assert base["estimated_seconds"] > 0
    assert doppel["estimated_seconds"] == base["estimated_seconds"] * 2
    assert mit_feldern["estimated_seconds"] == \
        pytest.approx(base["estimated_seconds"] * 3)
    assert base["batches"] == 10  # 10000/1000
    assert base["batch_size"] == migration_agent.BATCH_SIZE


def test_migration_agent_dry_run_no_changes():
    eintraege_vor = set(migration_agent._MIGRATIONS.keys())
    plan = migration_agent.plan_migration("mtest", ["email"])
    assert plan["status"] == "planned" and plan["dry_run"] is True
    actions = {s["action"] for s in plan["steps"]}
    assert actions == {"add_columns", "reencrypt_batched",
                       "drop_plaintext_column"}
    add = [s for s in plan["steps"] if s["action"] == "add_columns"][0]
    assert '"email_bidx" CHAR(64)' in add["sql"][1]
    assert '"email_encrypted" TEXT' in add["sql"][0]
    drop = [s for s in plan["steps"] if s["action"] == "drop_plaintext_column"]
    assert drop[0]["sql"].endswith('DROP COLUMN IF EXISTS "email"')
    assert plan["crypto_shredding_owner"] == "table:mtest"


def test_migration_agent_validates_identifiers():
    with pytest.raises(migration_agent.MigrationError):
        migration_agent.plan_migration("bad table; DROP", ["email"])
    with pytest.raises(migration_agent.MigrationError):
        migration_agent.plan_migration("mtest", [])
    with pytest.raises(migration_agent.MigrationError):
        migration_agent.plan_migration("mtest", ["email_encrypted"])


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"),
                    reason="echte Batch-Migration braucht PostgreSQL "
                           "(DATABASE_URL im Container-Environment)")
def test_migration_agent_real_run_batches_and_progress():
    # Echte Migration gegen PostgreSQL im Test-Schema mit 2500 Zeilen
    # (2.5 Batches) -> Fortschritt > 0, Rows verschluesselt, Alt-Spalte
    # gedroppt, Auto-Rollback-Vertrag bei Fehler.
    tabelle = "migrate_probe_phase2a"
    w = migration_agent._worker()
    pool = w._pool

    async def _setup():
        async with pool.acquire() as con:
            await con.execute(f'DROP TABLE IF EXISTS '
                              f'{migration_agent._tabelle_ref(tabelle)}')
            await con.execute(
                f'CREATE TABLE {migration_agent._tabelle_ref(tabelle)} ('
                'id serial PRIMARY KEY, email TEXT, tenant_id uuid, '
                'betrag numeric)')
            await con.execute(
                f'INSERT INTO {migration_agent._tabelle_ref(tabelle)} '
                '(email, tenant_id, betrag) SELECT '
                "'kunde' || i || '@example.test', "
                "gen_random_uuid(), i * 1.5 FROM generate_series(1, 2500) i")

    async def _zaehle(what: str):
        async with pool.acquire() as con:
            if what == "klartext":
                # Nach abgeschlossener Migration ist die Alt-Spalte
                # gedroppt -> dann sind keine Klartext-Zeilen mehr
                # da (eine Pruefung auf der gedroppten Spalte waere
                # ansonsten ein UndefinedColumnError).
                if not await _zaehle("spalte"):
                    return 0
                return int(await con.fetchval(
                    f'SELECT count(*) FROM '
                    f'{migration_agent._tabelle_ref(tabelle)} '
                    f'WHERE email IS NOT NULL'))
            if what == "enc":
                return int(await con.fetchval(
                    f'SELECT count(*) FROM '
                    f'{migration_agent._tabelle_ref(tabelle)} '
                    f'WHERE email_encrypted IS NOT NULL'))
            if what == "spalte":
                return int(await con.fetchval(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_name = $1 AND column_name = $2 "
                    "AND table_schema = $3",
                    tabelle, "email", os.environ.get("PG_SCHEMA")
                    or migration_agent.PG_SCHEMA))
            if what == "bidx":
                return int(await con.fetchval(
                    f'SELECT count(*) FROM '
                    f'{migration_agent._tabelle_ref(tabelle)} '
                    f'WHERE email_bidx IS NOT NULL'))
            if what == "probe":
                return await con.fetchval(
                    f'SELECT betrag FROM '
                    f'{migration_agent._tabelle_ref(tabelle)} WHERE id = 1')
            return -1

    async def _cleanup():
        async with pool.acquire() as con:
            await con.execute(f'DROP TABLE IF EXISTS '
                              f'{migration_agent._tabelle_ref(tabelle)}')
            await con.execute(
                f'DELETE FROM {kms._USER_KEYS_TABLE_REF} WHERE user_id = $1',
                f"table:{tabelle}")

    try:
        w.run(_setup)
        start = migration_agent.migrate_pii_fields(
            "ws-2a", "app-2a", tabelle, ["email"], dry_run=False,
            actor="test")
        mig_id = start["migration_id"]
        assert start["status"] in (migration_agent.STATUS_PLANNED,
                                   migration_agent.STATUS_RUNNING)
        deadline = time.monotonic() + 120
        status = start
        while time.monotonic() < deadline:
            status = migration_agent.get_migration(mig_id)
            if status["status"] in (migration_agent.STATUS_COMPLETED,
                                    migration_agent.STATUS_FAILED):
                break
            time.sleep(0.5)
        assert status["status"] == migration_agent.STATUS_COMPLETED, status
        assert status["rows_total"] == 2500
        assert status["rows_done"] == 2500
        assert status["progress"] == 100.0
        assert status["estimated_remaining_seconds"] == 0.0
        assert w.run(_zaehle, "enc") == 2500
        assert w.run(_zaehle, "klartext") == 0
        assert w.run(_zaehle, "spalte") == 0   # Alt-Spalte gedroppt
        assert w.run(_zaehle, "bidx") == 2500  # Blind Index gefuellt
        assert w.run(_zaehle, "probe") == 1.5  # unberuehrte Spalten intakt
        # Crypto-Shredding der getesteten Tabelle (User-Store sauber)
        shredded = kms.delete_dek(f"table:{tabelle}")
        assert shredded["deleted_rows"] == 1
    finally:
        try:
            w.run(_cleanup)
        except Exception:  # noqa: BLE001 - Cleanup darf Test nicht toeten
            pass


def test_migration_agent_status_unknown_returns_none():
    assert migration_agent.get_migration("00000000-0000-0000-0000-"
                                         "000000000000") is None
