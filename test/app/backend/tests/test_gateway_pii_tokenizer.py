# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Sovereign Gateway x pii_tokenizer (Argon-Fix #4, t_b7e7542c).

Deckt die route()-Integration: reversible Pseudonymisierung vor dem LLM-Call,
Rehydrate der Antwort danach, 3-Ebenen-Fallback (Rust → Python → Legacy),
Gateway-Status-Feld pii_pseudonymisierung, Map-RAM-only-Vertrag.
"""
import asyncio
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import pii_tokenizer as pt  # noqa: E402
from backend import sovereign_gateway as gw  # noqa: E402
from backend.llm import LLMFehler  # noqa: E402


class TestRouteRehydrate:
    def setup_method(self):
        gw._BREAKERS.clear()

    def _fake_call(self, capture):
        def fake_call(pid, msgs, hint, temp, mt):
            capture.append([dict(m) for m in msgs])
            # LLM "beantwortet" mit dem Token (typisches Echo-Verhalten):
            return ("Der Owner <PERSON_01> wird von <EMAIL_01> kontaktiert.",
                    {"usage": {}})
        return fake_call

    def test_scrub_und_rehydrate_kreislauf(self):
        """Live-Frage 21.12.: Test machte einen ECHTEN ollama-Cloud-Call und
        fiel bei Session-Limit (HTTP 429) als FAIL durch. Deterministisch
        umgebaut: Fake-Call captured die Messages, geprüft wird, dass die
        E-Mail vor dem LLM-Call pseudonymisiert wurde (kein Live-Provider
        mehr nötig)."""
        capture = []

        def fake_call(pid, msgs, hint, temp, mt):
            capture.append([dict(m) for m in msgs])
            return ("Kontakt: <EMAIL_01>", {"usage": {}})

        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync(
                [{"role": "user", "content":
                  "Max Müller hat die Mail max@firma.de geschrieben."}],
                "chat")
        # Ohne workspace keine Namen (known_names=None), aber E-Mail wird
        # reversibel getokenisiert:
        assert "max@firma.de" not in capture[0][0]["content"]
        assert "<EMAIL_" in capture[0][0]["content"]

    def test_rehydrate_llm_echo(self):
        """LLM wiederholt Tokens → Antwort enthält Originale wieder."""
        capture = []

        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module",
                          self._fake_call(capture)), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync(
                [{"role": "user", "content": "Kontakt: max@firma.de"}],
                "chat")
        # Der Call erhielt pseudonymisierte Messages:
        assert "max@firma.de" not in capture[0][0]["content"]
        assert "<EMAIL_" in capture[0][0]["content"]
        # Die Antwort wurde rehydriert:
        assert "max@firma.de" in content
        assert info["scrubbed"] is True

    def test_secrets_kommen_nicht_zurueck(self):
        def fake_call(pid, msgs, hint, temp, mt):
            return ("Der Key war [<SECRET>-redacted] und bleibt maskiert.",
                    {"usage": {}})
        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync(
                [{"role": "user", "content": "api_key = abcdef12345"}],
                "chat")
        assert "[<SECRET>-redacted]" in content  # irreversibel

    def test_pseudonymisiert_flag_in_route_info(self):
        def fake_call(pid, msgs, hint, temp, mt):
            return ("ok", {"usage": {}})
        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync(
                [{"role": "user", "content": "Mail a@b.de und Jahr 2023"}],
                "chat")
        assert info["pseudonymisiert"] is True

    def test_rein_text_leere_map_ok(self):
        def fake_call(pid, msgs, hint, temp, mt):
            return ("Alles klar, seit 2023.", {"usage": {}})
        async def _leer(ws):
            return {}
        with patch.object(gw, "_available", return_value=True), \
             patch.object(gw, "_call_via_llm_module", fake_call), \
             patch.object(gw, "_workspace_routing", _leer):
            content, info = gw.route_sync(
                [{"role": "user", "content": "Server seit 2023 aktiv"}],
                "chat")
        assert info["pseudonymisiert"] is False
        assert content == "Alles klar, seit 2023."


class TestKnownNamesQuery:
    def test_kein_workspace_keine_namen(self):
        m = asyncio.run(gw._build_pii_tokenizer_map(None))
        assert len(m) == 0

    def test_pg_aus_fallback(self):
        from backend import config
        with patch.object(config, "PG_ENABLED", False):
            m = asyncio.run(gw._build_pii_tokenizer_map("ws-123"))
            assert len(m) == 0

    def test_namen_query_fehler_tolerant(self):
        async def boom():
            raise RuntimeError("db down")
        with patch.object(gw.database, "get_pool", side_effect=boom):
            # DB-Fehler → Map trotzdem erzeugt (ohne Namen):
            m = asyncio.run(gw._build_pii_tokenizer_map("ws-err"))
            assert hasattr(m, "scrub")


class TestGatewayStatus:
    def test_katalog_enthaelt_pseudonymisierung(self):
        k = gw.gateway_katalog()
        assert "pii_pseudonymisierung" in k
        status = k["pii_pseudonymisierung"]
        assert status["pseudonymisierung"] in ("rust", "python")
        assert status["rehydration"] == "aktiv"
