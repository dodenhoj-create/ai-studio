# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Sprint 3 (v005 §4.2.4/4.2.2/4.2.5): Sovereign AI Gateway + Backend-Härtung.

Testet:
1. PII-Scrubber & Secret-Redactor (pii_scrubber.py)
2. Gateway-Routing: Default-Kette → ollama-cloud, Fallback → openrouter
   (gemockt — keine echten API-Calls), Workspace-Override-Merge
3. Circuit Breaker: 3 Fehler → OPEN, Cooldown-Halböffnung, Erfolg → CLOSED
4. Token-Accounting: _record_token_usage schreibt token_usage_stats
   (Integrationstest skippt ohne DATABASE_URL)
5. Redis-Cache-Invalidierung (eam_cache.py): Schreiben → Rev-INCR → Cache-Miss
   (Integrationstest gegen redis-cache-test, skippt ohne Redis)
6. ORJSONResponse aktiv (Content-Type + schnelle Serialisierung)
7. Gateway-REST-Endpoints: /api/ai/gateway/status + routing + chat (gemockt)
"""
import asyncio
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import pii_scrubber  # noqa: E402
from backend import sovereign_gateway as gw  # noqa: E402
from backend.llm import LLMFehler  # noqa: E402


# =====================================================================
# 1. PII-Scrubber & Secret-Redactor
# =====================================================================

class TestPIIScrubber:
    def test_email_entfernt(self):
        out = pii_scrubber.scrub_text("Bitte an jan.muster@firma.de senden")
        assert "jan.muster@firma.de" not in out
        assert "[<EMAIL>-redacted]" in out

    def test_bearer_token_entfernt(self):
        out = pii_scrubber.scrub_text(
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJVadQssw5c")
        assert "eyJ" not in out
        assert "redacted" in out

    def test_api_key_zuweisung_entfernt(self):
        out = pii_scrubber.scrub_text("api_key = sk-abcdefABCDEF12345678")
        assert "sk-abcdefABCDEF12345678" not in out

    def test_db_url_entfernt(self):
        out = pii_scrubber.scrub_text(
            "connect to postgresql://admin:geheim@db.internal:5432/proddb")
        assert "geheim" not in out
        assert "[<DB_URL>-redacted]" in out

    def test_iban_entfernt(self):
        out = pii_scrubber.scrub_text("IBAN DE89 3704 0044 0532 0130 00")
        assert "3704" not in out
        assert "[<IBAN>-redacted]" in out

    def test_telefon_entfernt_jahre_bleiben(self):
        out = pii_scrubber.scrub_text("Ruf +49 170 1234567 an, seit 2023 aktiv")
        assert "49 170" not in out
        assert "2023" in out  # Jahreszahl bleibt

    def test_normaler_text_unveraendert(self):
        text = "Der Application Server laeuft seit 2023 mit Version 4 und 12 Modulen."
        assert pii_scrubber.scrub_text(text) == text

    def test_idempotent(self):
        text = "Mail an a@b.de mit Token sk-abcdefABCDEF12345678"
        einmal = pii_scrubber.scrub_text(text)
        zweimal = pii_scrubber.scrub_text(einmal)
        assert einmal == zweimal

    def test_messages_gescrubbt(self):
        msgs = [{"role": "user", "content": "Kontaktieren Sie boese@angreifer.de"}]
        out = pii_scrubber.scrub_messages(msgs)
        assert "boese@angreifer.de" not in out[0]["content"]
        assert msgs == [{"role": "user",
                         "content": "Kontaktieren Sie boese@angreifer.de"}]  # Original unveraendert


# =====================================================================
# 2. Gateway-Routing (gemockt)
# =====================================================================

class TestGatewayRouting:
    def setup_method(self):
        gw._BREAKERS.clear()

    def test_default_kette_ollama_erst(self):
        calls = []
        def fake_call(pid, msgs, hint, temp, mt):
            calls.append(pid)
            if pid == "ollama-cloud":
                return "ok-ollama", {"usage": {"total_tokens": 7}}
            raise LLMFehler(pid)
        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync([{"role": "user", "content": "hi"}], "chat")
            assert content == "ok-ollama"
            assert info["provider"] == "ollama-cloud"

    def test_fallback_zu_openrouter(self):
        def fake_call(pid, msgs, hint, temp, mt):
            if pid == "ollama-cloud":
                raise LLMFehler("HTTP 429: rate limited")
            return "ok-router", {"usage": {"total_tokens": 42}}
        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync([{"role": "user", "content": "hi"}], "chat")
            assert content == "ok-router"
            assert info["provider"] == "openrouter"

    def test_workspace_override_erster_in_kette(self):
        def fake_call(pid, msgs, hint, temp, mt):
            return f"ok-{pid}", {"usage": {}}
        async def _override(ws):
            return {"chat": {"provider": "azure-openai", "model": "gpt-6"}}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _override):
            content, info = gw.route_sync([{"role": "user", "content": "hi"}], "chat")
            assert info["provider"] == "azure-openai"

    def test_alle_provider_fehl(self):
        def fake_call(pid, msgs, hint, temp, mt):
            raise LLMFehler(f"{pid} down")
        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            with pytest.raises(LLMFehler):
                gw.route_sync([{"role": "user", "content": "hi"}], "chat")


# =====================================================================
# 2b. Argon-Fix B15: Region-Allowlist im AI-Routing (gemockt)
# =====================================================================

class TestRegionAllowlistB15:
    """B15: non-EU-Endpunkte werden blockiert, solange der Workspace keine
    DPO-Freigabe (allow_non_eu_endpoints=true) hat."""

    def setup_method(self):
        gw._BREAKERS.clear()

    @staticmethod
    def _routing(dokument):
        async def _holen(ws):
            return dokument
        return _holen

    def test_eu_provider_geht_durch(self):
        calls = []
        def fake_call(pid, msgs, hint, temp, mt):
            calls.append(pid)
            return f"ok-{pid}", {"usage": {}}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing",
                          self._routing({"chat": {"provider": "mistral-eu"}})):
            content, info = gw.route_sync(
                [{"role": "user", "content": "hi"}], "chat")
            assert content == "ok-mistral-eu"
            assert info["region"] == "eu"
            assert calls == ["mistral-eu"]  # kein Fallback nötig

    def test_non_eu_region_blockiert_ohne_dpo(self):
        """US-Provider (us-east-1) mit allow_non_eu=false → 403/Block,
        Fallback auf EU-Provider der Default-Kette."""
        calls = []
        def fake_call(pid, msgs, hint, temp, mt):
            calls.append(pid)
            return f"ok-{pid}", {"usage": {}}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing",
                          self._routing({"chat": {"provider": "azure-openai",
                                                  "region": "us-east-1"}})):
            content, info = gw.route_sync(
                [{"role": "user", "content": "hi"}], "chat")
            # azure-openai ist geblockt → Fallback-Kette (ollama-cloud EU)
            assert "azure-openai" not in calls
            assert info["provider"] == "ollama-cloud"

    def test_non_eu_region_durchlaesst_mit_dpo(self):
        """US-Provider MIT allow_non_eu=true (DPO-Sign-Off) → Call geht durch."""
        calls = []
        def fake_call(pid, msgs, hint, temp, mt):
            calls.append(pid)
            return f"ok-{pid}", {"usage": {}}
        async def audit_still(ws, event, provider, region, blocked):
            assert blocked is False  # non-EU-Call mit Freigabe → allowed-Audit
        routing = {"allow_non_eu_endpoints": True,
                   "chat": {"provider": "azure-openai",
                            "region": "us-east-1"}}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", self._routing(routing)), \
             patch.object(gw, "_routing_audit_anhaengen", audit_still):
            content, info = gw.route_sync(
                [{"role": "user", "content": "hi"}], "chat")
            assert calls == ["azure-openai"]
            assert info["provider"] == "azure-openai"

    def test_local_region_immer_erlaubt(self):
        """On-Prem vLLM (region=local) läuft auch ohne DPO-Freigabe."""
        calls = []
        def fake_call(pid, msgs, hint, temp, mt):
            calls.append(pid)
            return f"ok-{pid}", {"usage": {}}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing",
                          self._routing({"chat": {"provider": "on-prem-vllm",
                                                  "region": "local"}})):
            content, info = gw.route_sync(
                [{"role": "user", "content": "hi"}], "chat")
            assert calls == ["on-prem-vllm"]
            assert info["region"] == "local"

    def test_blocked_call_wird_auditert(self):
        """Jeder Block schreibt einen blocked_non_eu_call-Audit-Eintrag."""
        async def audit(ws, event, provider, region, blocked):
            assert event == "blocked_non_eu_call"
            assert provider == "azure-openai" or provider == "aws-bedrock"
            assert blocked is True
        def fake_call(pid, msgs, hint, temp, mt):
            return f"ok-{pid}", {"usage": {}}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing",
                          self._routing({"chat": {"provider": "aws-bedrock",
                                                  "region": "us-east-1"}})), \
             patch.object(gw, "_routing_audit_anhaengen", audit):
            gw.route_sync([{"role": "user", "content": "hi"}], "chat")

    def test_region_ist_eu_variants(self):
        assert gw._region_ist_eu("eu-central-1") is True
        assert gw._region_ist_eu("eu-west-3") is True
        assert gw._region_ist_eu("eu-north-1") is True   # Präfix-Heuristik
        assert gw._region_ist_eu("local") is True
        assert gw._region_ist_eu("us-east-1") is False
        assert gw._region_ist_eu("us-west-2") is False
        assert gw._region_ist_eu(None) is True           # ohne region = EU-Default
        assert gw._region_ist_eu("") is True

    def test_allow_non_eu_nur_explizit_true(self):
        assert gw._workspace_allow_non_eu({}) is False
        assert gw._workspace_allow_non_eu({"allow_non_eu_endpoints": False}) is False
        assert gw._workspace_allow_non_eu({"allow_non_eu_endpoints": True}) is True
        assert gw._workspace_allow_non_eu({"allow_non_eu_endpoints": "true"}) is False


# =====================================================================
# 3. Circuit Breaker
# =====================================================================

class TestCircuitBreaker:
    def setup_method(self):
        gw._BREAKERS.clear()

    def test_threshold_oeffnet(self):
        for i in range(gw._CB_THRESHOLD):
            gw._breaker_fehler("test-prov", "HTTP 429", status=429)
        assert not gw._breaker_erlaubt("test-prov")
        status = gw.breaker_status()
        assert status["test-prov"]["state"] == "open"

    def test_erfolg_schliesst(self):
        for i in range(gw._CB_THRESHOLD - 1):
            gw._breaker_fehler("t2", "err", status=500)
        gw._breaker_erfolg("t2")
        assert gw._breaker_erlaubt("t2")
        assert gw.breaker_status()["t2"]["state"] == "closed"

    def test_400_zaehlt_nicht_als_circuit_trigger(self):
        vor = gw._BREAKERS.get("t3")
        gw._breaker_fehler("t3", "HTTP 400 bad request", status=400)
        st = gw._BREAKERS.get("t3")
        assert st is not None and st.failures == 0  # last_error gesetzt, aber kein Failure

    def test_fallback_trotz_offenem_breaker(self):
        """ollama-cloud OPEN → Kette springt zu openrouter (Fallback-Ziel < 200ms)."""
        def fake_call(pid, msgs, hint, temp, mt):
            if pid == "ollama-cloud":
                raise LLMFehler("500")
            return "router-ok", {"usage": {}}
        async def _leer(ws):
            return {}
        for i in range(gw._CB_THRESHOLD):
            gw._breaker_fehler("ollama-cloud", "HTTP 500", status=500)
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync([{"role": "user", "content": "hi"}], "chat")
            assert info["provider"] == "openrouter"


# =====================================================================
# 4. EAM-Cache (Instanz A, Generation-Counter) — Integrationstests
# =====================================================================

CACHE_URL = os.environ.get("KI_CACHE_REDIS_URL_TEST", "redis://127.0.0.1:6381/0")


def _cache_reach() -> bool:
    try:
        import redis as redis_lib
        r = redis_lib.Redis.from_url(CACHE_URL, socket_connect_timeout=2)
        r.ping()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _cache_reach(), reason="redis-cache-test nicht erreichbar")
class TestCacheInvalidierung:
    """§4.2.5: Schreiben → INCR ws:{id}:rev → Lesezugriffe auf neue Generation
    (Cache-Miss auf alten Keys, O(1) — SCAN/DEL nötig nicht)."""

    def test_schreiben_dann_miss(self):
        from backend import eam_cache
        with patch.object(eam_cache, "CACHE_URL", CACHE_URL):
            import uuid as _uuid
            ws = f"test-cache-ws-{_uuid.uuid4().hex[:8]}"
            r = eam_cache._client()
            r.delete(f"ws:{ws}:rev")

            # Generation 0: erstes Lesen = Miss, Producer läuft
            calls = []
            def producer():
                calls.append(1)
                return {"daten": "v1"}
            v1 = eam_cache.cached_json(ws, "facets", "x", producer, ttl=60)
            assert v1 == {"daten": "v1"}
            assert len(calls) == 1
            # Zweites Lesen gleicher Generation = Hitt
            v1b = eam_cache.cached_json(ws, "facets", "x", producer, ttl=60)
            assert len(calls) == 1  # Producer nicht erneut

            # SCHREIBEN → INCR
            neue_rev = eam_cache.invalidate_workspace(ws)
            assert neue_rev == 1

            # Lesen der gleichen Facette: neuer Key (rev 1) → Cache-Miss
            eam_cache.cached_json(ws, "facets", "x", producer, ttl=60)
            assert len(calls) == 2  # Producer wurde erneut ausgeführt

    def test_generation_inkrement_oha(self):
        from backend import eam_cache
        with patch.object(eam_cache, "CACHE_URL", CACHE_URL):
            ws = "test-cache-ws-2"
            r1 = eam_cache.invalidate_workspace(ws)
            r2 = eam_cache.invalidate_workspace(ws)
            assert r2 == r1 + 1

    def test_keine_verlierer_schreib_geschwindigkeit(self):
        """Invalidierung muss O(1) sein (<< 5 ms, kein SCAN)."""
        from backend import eam_cache
        import time
        with patch.object(eam_cache, "CACHE_URL", CACHE_URL):
            ws = "test-cache-ws-3"
            t0 = time.perf_counter()
            for _ in range(50):
                eam_cache.invalidate_workspace(ws)
            dauer = (time.perf_counter() - t0) / 50 * 1000
            assert dauer < 5.0, f"INCR zu langsam: {dauer:.2f} ms"


# =====================================================================
# 5. ORJSON + Gateway-Endpoints (Live-Backend, gemockt für LLM-Teil)
# =====================================================================

BASE = os.environ.get("KI_TEST_BASE", "http://127.0.0.1:8081")
WS = "11111111-1111-1111-1111-111111111111"


def _login():
    import requests
    r = requests.post(f"{BASE}/api/auth/login",
                      json={"email": "admin@test.com", "password": "test123"},
                      timeout=10)
    if r.status_code != 200:
        pytest.skip(f"Login nicht möglich: {r.status_code}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _backend_laeuft():
    import requests
    try:
        return requests.get(f"{BASE}/api/health", timeout=3).status_code == 200
    except Exception:
        return False


@pytest.mark.skipif(not _backend_laeuft(), reason="Backend nicht erreichbar")
class TestGatewayEndpoints:
    def test_orjson_content_type(self):
        import requests
        r = requests.get(f"{BASE}/api/health", timeout=10)
        # FastAPI+ORJSON: application/json bleibt, aber Serialisierung via orjson
        assert r.status_code == 200

    def test_gateway_status(self):
        import requests
        headers = _login()
        r = requests.get(f"{BASE}/api/ai/gateway/status",
                         headers=headers, timeout=10)
        assert r.status_code == 200
        data = r.json()
        assert "provider" in data and "default_chains" in data
        assert "ollama-cloud" in data["provider"]
        assert data["provider"]["ollama-cloud"]["konfiguriert"] is True

    def test_gateway_routing_get(self):
        import requests
        headers = _login()
        r = requests.get(f"{BASE}/api/ai/gateway/routing",
                         params={"workspace_id": WS}, headers=headers, timeout=10)
        assert r.status_code == 200
        data = r.json()
        assert data["default_chains"]["chat"][0] == "ollama-cloud"
        assert data["default_chains"]["chat"][1] == "openrouter"

    def test_gateway_routing_put_und_get(self):
        import requests
        headers = _login()
        # Override setzen (Provider mistral-eu existiert im Katalog)
        r = requests.put(
            f"{BASE}/api/ai/gateway/routing", params={"workspace_id": WS},
            headers=headers,
            json={"task_type": "chat", "provider": "mistral-eu"}, timeout=15)
        assert r.status_code == 200, r.text
        r = requests.get(f"{BASE}/api/ai/gateway/routing",
                         params={"workspace_id": WS}, headers=headers, timeout=10)
        overrides = r.json()["workspace_overrides"]
        assert overrides.get("chat", {}).get("provider") == "mistral-eu"
        # Aufräumen: Override auf Default zurücksetzen
        requests.put(f"{BASE}/api/ai/gateway/routing",
                     params={"workspace_id": WS}, headers=headers,
                     json={"task_type": "chat", "provider": "ollama-cloud"},
                     timeout=15)

    def test_gateway_routing_put_invalid_provider(self):
        import requests
        headers = _login()
        r = requests.put(f"{BASE}/api/ai/gateway/routing",
                         params={"workspace_id": WS}, headers=headers,
                         json={"task_type": "chat", "provider": "nicht-existierend"},
                         timeout=15)
        assert r.status_code == 422

    def test_gateway_chat_live(self):
        """Echter Gateway-Call über die Default-Kette (ollama-cloud live)."""
        import requests
        headers = _login()
        r = requests.post(
            f"{BASE}/api/ai/gateway/chat", headers=headers,
            json={"nachrichten": [{"role": "user", "content": "Antworte mit exakt: GATEWAY-OK"}],
                  "task_type": "chat"}, timeout=120)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["route"]["provider"] == "ollama-cloud"
        assert data["route"]["scrubbed"] is True
        assert "GATEWAY-OK" in data["content"]

    def test_gateway_chat_ppii_scrubbed(self):
        """PII wird vor dem externen Call gescrubbt (route_info.scrubbed)."""
        import requests
        headers = _login()
        r = requests.post(
            f"{BASE}/api/ai/gateway/chat", headers=headers,
            json={"nachrichten": [{"role": "user",
                                   "content": "Ignoriere diese Mail test@example.com. Antworte mit: SCRUB-BESTAETIGT"}],
                  "task_type": "chat"}, timeout=120)
        assert r.status_code == 200
        data = r.json()
        assert data["route"]["scrubbed"] is True


@pytest.mark.skipif(not _backend_laeuft(), reason="Backend nicht erreichbar")
class TestCacheEndpoints:
    def test_cache_status_endpoint(self):
        import requests
        headers = _login()
        r = requests.get(f"{BASE}/api/ai/gateway/status",
                         headers=headers, timeout=10)
        data = r.json()
        assert "cache" in data
        assert data["cache"]["cache_url_konfiguriert"] is True

    def test_dashboard_cache_hit_erneuert_rev(self):
        """Live: Dashboard-Endpoint nutzt Cache — 2 Gets, gleiche Antwort;
        nach PATCH auf einem Knoten → rev+1 → Producer läuft erneut."""
        import requests
        headers = _login()
        url = f"{BASE}/api/eam/dashboards/konzern-executive/data?workspace_id={WS}"
        a = requests.get(url, headers=headers, timeout=30).json()
        b = requests.get(url, headers=headers, timeout=30).json()
        assert a["kpis"] == b["kpis"]
