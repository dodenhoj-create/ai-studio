# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Gemeinsame Test-Fixtures: Deploy-ENV hermetisch ausblenden + Auth-Dev-Modus.

Der Anwendungs-Container (A/B-Deployment) setzt `A2A_SIDECAR_ENABLED=true`
und die `KI_LLM_MODEL*`-Routing-Variablen. Im Testlauf leaken diese Werte
sonst in Tests, die nur `chat_json` monkeypatchen:

- `chat.projekt_chat` routet auf den REAL erreichbaren Hermes-Sidecar
  (Container-Netz) statt auf das gefälschte Modell,
- ein frischer config-Reload (`test_modell_routing.py`) liest die
  Deploy-ENV statt der ENV, die der Test selbst gesetzt hat.

Der autouse-Fixture löscht die Deploy-Variablen je Test und setzt das
config-Routing-Flag auf aus: Routing steuern die Tests selbst (a2a_an
in test_a2a.py) bzw. das config-Flag direkt.

Zusätzlich: Auth-Dev-Modus erzwingen. Der Container hat eine echte
`users.json` mit registrierten Usern → die AuthEnforcementMiddleware
erwartet JWT auf jedem /api/ Endpoint. Tests ohne eigene Auth-Fixture
(test_re_endpoints, test_templates, test_code_endpoints, …) bekommen
sonst 401. Wir setzen `auth.USERS_FILE` auf einen nicht-existierenden
Pfad → `_lade_users()` liefert [] → Middleware erkennt Dev-Modus und
lässt Requests ohne Token durch. Tests, die Auth selbst verwalten
(test_auth, test_zugriff, test_collab_auth), überschreiben diesen Pfad
mit ihrer eigenen Fixture.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import auth  # noqa: E402
from backend import config  # noqa: E402

_AB_ENV = (
    "A2A_SIDECAR_ENABLED",
    "A2A_EXEC_ENABLED",
    "KI_LLM_MODEL", "KI_LLM_MODEL_CHAT", "KI_LLM_MODEL_VERFEINERN",
    "KI_LLM_MODEL_VERFEINERN_TECHNISCH", "KI_LLM_MODEL_CODEGEN",
    "KI_LLM_MAX_TOKENS_CHAT", "KI_LLM_MAX_TOKENS_GEN",
    "KI_LLM_PROVIDER", "KI_LLM_BASE_URL", "KI_LLM_TIMEOUT",
    "KI_VALIDATION_DISABLED",
)

# Dev-Modus muss seit dem Sicherheitsfix 20.12.2026 explizit aktiv sein.
os.environ.setdefault("KI_DEV_MODE", "true")
# Nicht-existenter Pfad → auth._lade_users() liefert [] → Dev-Modus.
# Einzigartig pro Test-Session, damit register()-Aufrufe aus test_auth
# nicht hier reinschreiben und den Dev-Modus für andere Tests brechen.
import tempfile as _tempfile
_DEV_USERS_FILE = Path(_tempfile.gettempdir()) / f"__ki_test_nouser_{os.getpid()}.json"


@pytest.fixture(autouse=True)
def _pg_off_fuer_tests(monkeypatch):
    """PostgreSQL für die gesamte Test-Suite ausschalten (Phase 2).

    Der Test-Container hat `DATABASE_URL` gesetzt (Gradual Migration aktiv),
    aber die Tests müssen hermetisch auf tmp_path-SQLite laufen (sonst
    wandern Test-Tasks in die echte PG-Tabelle, und ein PG-Ausfall würde die
    Suite flaky machen — Connect-Timeout je Aufruf). Die Storage-APIs lesen
    `config.PG_ENABLED` zur Laufzeit (live, nicht import-time), daher greift
    das Monkeypatchen des config-Attributs.

    Dedizierte PG-Integrationstest folgen in Phase 2.6 — dort die Fixture
    gezielt mit `monkeypatch.setattr(config, "PG_ENABLED", True)` wieder
    einschalten (oder einen eigenen Fixture-Stack bauen).
    """
    monkeypatch.setattr(config, "PG_ENABLED", False)
    yield


@pytest.fixture(autouse=True)
def _ab_deploy_env_hermetisch(monkeypatch):
    """A/B-Deploy-ENV je Test ausblenden + Auth in Dev-Modus (keine User).

    autouse: greift für jeden Test. Tests mit eigener auth.USERS_FILE-
    Fixture (test_auth, test_zugriff, test_collab_auth) überschreiben
    diesen Pfad via monkeypatch — das ist explizit und funktioniert,
    weil ihre Fixture NACH dieser autouse-Fixture ausgeführt wird
    (pytest wendet autouse-Fixtures zuerst an, dann explizite).
    """
    for name in _AB_ENV:
        monkeypatch.delenv(name, raising=False)
    # llm_config.yaml hermetisch ausblenden (t_7665ef20): Der App-Container
    # mountet /app/llm_config.yaml — ein frischer config-Reload würde sonst
    # die Deploy-Config lesen statt der ENV/Defaults, die der Test setzt.
    # KI_LLM_CONFIG_FILE auf einen nicht existierenden Pfad zeigen lassen.
    monkeypatch.setenv("KI_LLM_CONFIG_FILE",
                       str(Path(__file__).parent / "__keine_llm_config__.yaml"))
    monkeypatch.setattr(config, "A2A_SIDECAR_ENABLED", False)
    # Phase 2.3: Tests dürfen NICHTS an das echte PostgreSQL connecten —
    # der TestClient-Lifespan startet sonst bei jedem Test einen echten
    # asyncpg-Pool (Container-Env hat DATABASE_URL), dessen Shutdown den
    # Test-Portal-Loop blockiert (Timeout im Teardown). database.py importiert
    # DATABASE_URL by-value aus config — deshalb auf dem database-Modul selbst.
    from backend import database as _database
    monkeypatch.setattr(_database, "DATABASE_URL", "")
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "PG_ENABLED", False)
    # Phase 2.3: PG-Spur im Testlauf ausschalten — Tests monkeypatchen
    # auth.USERS_FILE (users.json-Fallback); mit PG aktiv wären die
    # Register-Tests gegen die echte DB gelaufen (Container hat
    # DATABASE_URL gesetzt). auth._pg_aktiv() respektiert das Flag.
    monkeypatch.setattr(auth, "PG_FORCED_OFF", True)
    # Auth in Dev-Modus: keine users.json → keine JWT-Enforcement.
    monkeypatch.setattr(auth, "USERS_FILE", _DEV_USERS_FILE)
    # Phase 3.2: Queue für Tests hermetisch aus. Der App-Container hat
    # REDIS_URL gesetzt — Batch-Endpoints müssten sonst echte arq-Jobs in
    # die Produktions-Redis stellen (Flakiness, echte LLM-Kosten). queue.py
    # liest REDIS_URL/QUEUE_ENABLED import-time; deshalb auf dem Modul selbst.
    from backend import queue as _queue
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(_queue, "QUEUE_ENABLED", False)
    yield


# ---------------------------------------------------------------------------
# Live-DB-Hygiene für objekte_index (Selbst-Cleanup nach Testläufen)
#
# Die pytest-Suite selbst läuft hermetisch (PG aus, siehe oben), aber die
# Live-Testdateien (test_eam_sprint_41, test_eam_v005_sprint4,
# test_pii_classification, …) schicken `requests` gegen den laufenden
# Test-Container und legen dort echte Zeilen in aistudio_test.objekte_index
# an — derselbe Mechanismus, über den Generator-/Closed-Loop-Läufe ihre
# idee/konzept/datenmodell/code-Kinder in der Test-DB zurückließen.
#
# Diese Session-Fixture snapshottet die IDs in objekte_index VOR dem Lauf
# und löscht NACH dem Lauf alle Zeilen, die während der Suite neu entstanden
# sind. Damit ist die Test-DB nach einem grünen Suite-Lauf auf demselben
# Objektstand wie davor (Ziel aus t_514a5c3c).
#
# Absicherung:
# - Läuft nur, wenn DATABASE_URL gesetzt UND erreichbar ist; sonst No-Op.
# - Verweigert sich hart, wenn das DSN/Schema nach Prod aussieht
#   ('prod' im DSN oder Schema-Name) — Prod wird nie angefasst.
# - Deaktivierbar via KI_TEST_DB_HYGIENE=0.
# - Löscht ausschließlich IDs, die es vor dem Lauf noch NICHT gab —
#   fachlich gepflegte Objekte können niemals betroffen sein.
# ---------------------------------------------------------------------------

_HYGIENE_FACH_TYPEN = (
    "prozess", "application", "interface", "data_object", "run_environment",
)


# WICHTIG: Die Queries laufen in einem Subprocess. Direktes `asyncio.run` im
# pytest-Prozess scheitert, weil conftest /app/backend in sys.path legt und
# backend/queue.py damit die stdlib `queue` verschattet (asyncio braucht
# queue.SimpleQueue). Der Subprocess startet mit sauberem sys.path.
_HYGIENE_CODE = r'''
import asyncio, json, os, sys
dsn = os.environ.get("DATABASE_URL", "")
schema = os.environ.get("PG_SCHEMA", "aistudio_test")
aktion = sys.argv[1]
if not dsn or "prod" in dsn.lower() or "prod" in schema.lower():
    sys.exit(3)  # kein DSN oder Prod-Verdacht -> No-Op
import asyncpg

async def main():
    conn = await asyncpg.connect(dsn)
    try:
        if aktion == "ids":
            rows = await conn.fetch(
                f'SELECT id, type FROM "{schema}".objekte_index')
            print(json.dumps([[r["id"], r["type"]] for r in rows]))
        elif aktion == "delete":
            ids = json.loads(sys.argv[2])
            status = await conn.execute(
                f'DELETE FROM "{schema}"."objekte_index" WHERE id = ANY($1::text[])',
                ids)
            print(json.dumps({"geloescht": int(status.split()[-1])}))
    finally:
        await conn.close()

asyncio.run(main())
'''


def _live_db_hygiene(aktion: str, ids=None):
    """Subprocess-Wrapper um _HYGIENE_CODE. None = No-Op (PG/Prod/Timeout)."""
    try:
        r = subprocess.run(
            [sys.executable, "-c", _HYGIENE_CODE, aktion,
             json.dumps(sorted(ids))] if aktion == "delete"
            else [sys.executable, "-c", _HYGIENE_CODE, aktion],
            capture_output=True, text=True, timeout=60,
        )
    except Exception:
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        return json.loads(r.stdout.strip())
    except ValueError:
        return None


def _live_db_ids_und_typen() -> "tuple[set[str], set[str]] | None":
    """(IDs, IDs der fachlichen Typen) aus objekte_index; None = PG nicht nutzbar."""
    rows = _live_db_hygiene("ids")
    if rows is None:
        return None
    return ({r[0] for r in rows},
            {r[0] for r in rows if r[1] in _HYGIENE_FACH_TYPEN})


def _live_db_loeschen(ids: "set[str]") -> int:
    ergebnis = _live_db_hygiene("delete", ids)
    if not ergebnis:
        return 0
    return int(ergebnis.get("geloescht", 0))


# ---------------------------------------------------------------------------
# Live-DB-Hygiene für Workspaces + julyve_ws_*-Schematas (t_39aa1479)
#
# Analog zur objekte_index-Hygiene oben, aber für die Workspace-Registry:
# Live-Tests (test_e2e_ownership_env*, e2e_workspace_phase3, e2e-sprint42.cjs,
# SSO-/Closed-Loop-Läufe) registrieren User gegen den laufenden Test-Container
# — jede Registrierung legt einen Workspace ("Mein Workspace") + ein eigenes
# PG-Schema (julyve_ws_*) an. Ohne Cleanup häufen sich Wegwerf-Workspaces an.
#
# Diese Session-Fixture snapshottet die Workspace-IDs + Schema-Namen VOR dem
# Lauf und entfernt NACH dem Lauf alles, was während der Suite neu entstanden
# ist (Registry-Zeilen + Schema + Throwaway-User + Tenant-Keys/Compliance).
#
# Absicherung:
# - Nur Workspaces, die es vor dem Lauf NICHT gab und die "Mein Workspace"
#   heißen — fachlich gepflegte Workspaces können nie betroffen sein.
# - Verwaiste julyve_ws_*-Schematas (neu seit Snapshot) werden ebenfalls
#   gedroppt; die geschützten Schematas (bbbbbbbb/a1b2c3d4 Public) nie.
# - Verweigert sich hart bei Prod-Verdacht ('prod' im DSN), No-Op ohne DSN.
# - Deaktivierbar via KI_TEST_DB_HYGIENE=0 (gemeinsam mit objekte_index).
# ---------------------------------------------------------------------------

_WS_GESCHUETZT = ("julyve_ws_bbbbbbbb", "julyve_ws_a1b2c3d4")

_WS_HYGIENE_CODE = r'''
import asyncio, json, os, sys
dsn = os.environ.get("DATABASE_URL", "")
aktion = sys.argv[1]
if not dsn or "prod" in dsn.lower():
    sys.exit(3)  # kein DSN oder Prod-Verdacht -> No-Op
import asyncpg

async def main():
    conn = await asyncpg.connect(dsn)
    try:
        if aktion == "snapshot":
            ws = await conn.fetch(
                "SELECT id::text, COALESCE(schema_name,'') AS s "
                "FROM julyve_enterprise.workspaces")
            schemas = await conn.fetch(
                "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'julyve\\_ws%'")
            print(json.dumps({
                "workspaces": [[r["id"], r["s"]] for r in ws],
                "schemas": [r["nspname"] for r in schemas]}))
        elif aktion == "delete":
            ids = sys.argv[2].split(",") if sys.argv[2] else []
            gesperrt = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else set()
            geloescht_ws, geloescht_user, gedroppt = 0, 0, 0
            for wid in ids:
                if not wid or wid in gesperrt:
                    continue
                row = await conn.fetchrow(
                    "SELECT COALESCE(schema_name,'') AS s, name "
                    "FROM julyve_enterprise.workspaces WHERE id=$1::uuid", wid)
                if row is None or row["name"] != "Mein Workspace":
                    continue  # nur Wegwerf-Workspaces
                async with conn.transaction():
                    # Throwaway-User: einzige Membership ist in DIESEM
                    # Workspace (Default-Workspace ODER Membership) und es
                    # gibt keine Membership in einem anderen Workspace.
                    cand_users = await conn.fetch(
                        "SELECT u.id FROM julyve_enterprise.users u "
                        "WHERE (u.default_workspace_id=$1::uuid OR EXISTS ("
                        "  SELECT 1 FROM julyve_enterprise.workspace_memberships m"
                        "  WHERE m.user_id=u.id AND m.workspace_id=$1::uuid)) "
                        "AND NOT EXISTS ("
                        "  SELECT 1 FROM julyve_enterprise.workspace_memberships m2"
                        "  WHERE m2.user_id=u.id AND m2.workspace_id<>$1::uuid)", wid)
                    for t in ("tenant_encryption_keys", "compliance_config",
                              "user_api_keys", "user_dashboard_prefs",
                              "workspace_inventory_views", "workspace_invitations",
                              "workspace_lifecycle_mails", "eam_audit_log",
                              "node_subscriptions", "proposed_node_changes",
                              "node_ownership_assignments", "workspace_memberships"):
                        try:
                            await conn.execute(
                                f"DELETE FROM julyve_enterprise.{t} "
                                f"WHERE workspace_id=$1::uuid", wid)
                        except Exception:
                            pass  # Tabelle fehlt in Altbeständen
                    await conn.execute(
                        "DELETE FROM julyve_enterprise.workspaces WHERE id=$1::uuid",
                        wid)
                    for u in cand_users:
                        await conn.execute(
                            "DELETE FROM julyve_enterprise.users WHERE id=$1", u["id"])
                    geloescht_ws += 1
                    geloescht_user += len(cand_users)
                if row["s"]:
                    await conn.execute(f'DROP SCHEMA IF EXISTS "{row["s"]}" CASCADE')
                    gedroppt += 1
            print(json.dumps({"workspaces": geloescht_ws,
                              "users": geloescht_user, "schemas": gedroppt}))
        elif aktion == "schemas_drop":
            namen = [n for n in sys.argv[2].split(",") if n]
            gesperrt = {"julyve_ws_bbbbbbbb", "julyve_ws_a1b2c3d4"}
            n = 0
            for s in namen:
                if s not in gesperrt and s.startswith("julyve_ws_"):
                    await conn.execute(f'DROP SCHEMA IF EXISTS "{s}" CASCADE')
                    n += 1
            print(json.dumps({"schemas": n}))
    finally:
        await conn.close()

asyncio.run(main())
'''


def _ws_hygiene(aktion: str, arg: str = "", gesperrt: str = ""):
    """Subprocess-Wrapper um _WS_HYGIENE_CODE. None = No-Op."""
    argv = [sys.executable, "-c", _WS_HYGIENE_CODE, aktion]
    if aktion == "delete":
        argv += [arg, gesperrt]
    elif aktion == "schemas_drop":
        argv += [arg]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except Exception:
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        return json.loads(r.stdout.strip())
    except ValueError:
        return None


def _ws_snapshot():
    """{workspaces: {id: schema}, schemas: set} — None, wenn PG nicht nutzbar."""
    daten = _ws_hygiene("snapshot")
    if daten is None:
        return None
    return {"workspaces": {w[0]: w[1] for w in daten["workspaces"]},
            "schemas": set(daten["schemas"])}


@pytest.fixture(scope="session", autouse=True)
def _live_db_workspace_hygiene(request):
    """Workspace-/Schema-Stand nach dem Suite-Lauf zurücksetzen (t_39aa1479)."""

    def _meldung(text: str) -> None:
        tr = request.config.pluginmanager.get_plugin("terminalreporter")
        if tr is not None:
            tr.write_line(text)
        else:
            print(text)

    if os.environ.get("KI_TEST_DB_HYGIENE", "1") == "0":
        yield
        return
    vorher = _ws_snapshot()
    yield
    if vorher is None:
        return
    nachher = _ws_snapshot()
    if nachher is None:
        return
    neue_ws = set(nachher["workspaces"]) - set(vorher["workspaces"])
    neue_schemas = nachher["schemas"] - vorher["schemas"]
    if not neue_ws and not neue_schemas:
        _meldung(f"[Hygiene] Workspaces unverändert "
                 f"({len(vorher['workspaces'])} WS, "
                 f"{len(vorher['schemas'])} Schematas) — kein Cleanup nötig.")
        return
    ergebnis = _ws_hygiene("delete", ",".join(sorted(neue_ws)),
                           ",".join(sorted(set(vorher["workspaces"])))) or {}
    # Verwaiste Schematas (neu, ohne Registry-Zeile) ebenfalls droppen.
    if neue_schemas:
        _ws_hygiene("schemas_drop", ",".join(sorted(neue_schemas)))
    _meldung(f"[Hygiene] {ergebnis.get('workspaces', 0)} neue Wegwerf-Workspaces, "
             f"{ergebnis.get('users', 0)} Throwaway-User entfernt, "
             f"{ergebnis.get('schemas', 0)}+{len(neue_schemas)} Schematas gedroppt "
             f"(Workspaces vorher {len(vorher['workspaces'])}, "
             f"nachher wieder {len(vorher['workspaces'])}).")


@pytest.fixture(scope="session", autouse=True)
def _live_db_objekte_hygiene(request):
    """objekte_index nach dem Suite-Lauf auf den Stand vor dem Lauf zurücksetzen."""

    def _meldung(text: str) -> None:
        # pytest verschluckt print() aus Session-Teardowns im Capture-Manager;
        # Terminal-Reporter schreibt direkt in die Konsole.
        tr = request.config.pluginmanager.get_plugin("terminalreporter")
        if tr is not None:
            tr.write_line(text)
        else:
            print(text)

    if os.environ.get("KI_TEST_DB_HYGIENE", "1") == "0":
        yield
        return
    vorher_daten = _live_db_ids_und_typen()
    yield
    if vorher_daten is None:
        return
    vorher, _ = vorher_daten
    nachher_daten = _live_db_ids_und_typen()
    if nachher_daten is None:
        return
    nachher, nachher_fach = nachher_daten
    # Fachliche Typen (prozess/application/…) bleiben grundsätzlich stehen,
    # auch wenn sie während des Laufs neu entstanden sind (Landscape-Import).
    neu = (nachher - vorher) - nachher_fach
    if not neu:
        _meldung(f"[Hygiene] objekte_index unverändert "
                 f"({len(vorher)} Objekte) — kein Cleanup nötig.")
        return
    geloescht = _live_db_loeschen(neu)
    _meldung(f"[Hygiene] {geloescht} neue Objekte aus dem Suite-Lauf "
             f"aus objekte_index entfernt (vorher {len(vorher)}, "
             f"nachher wieder {len(vorher)}).")
