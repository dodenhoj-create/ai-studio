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
import os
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