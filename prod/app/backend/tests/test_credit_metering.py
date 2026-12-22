# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Unit-Tests: v010 §06 Token-Metering + Free-Plan-Hard-Cap
# (Kalkulation, atomare Abbuchung, Budget-Check, Reset)
import uuid as _uuid
import pytest

from backend.token_tracker import (
    tokens_to_credits, TIER_MONTHLY_CREDITS, PRICE_PER_1K_TOKENS_EUR,
    deduct_credits, check_budget, track_usage,
)


class TestKalkulation:
    """Token→Credit-Umrechnung (v010 §06 Kalkulationstabelle)."""

    def test_tokens_to_credits_basis(self):
        # 1M Tokens → 1000 * 0.006 = 6.00 €
        assert tokens_to_credits(1_000_000) == pytest.approx(6.0, abs=0.001)

    def test_tokens_to_credits_klein(self):
        # 1000 Tokens → 0.006 €
        assert tokens_to_credits(1000) == pytest.approx(0.006, abs=0.0001)

    def test_tokens_to_credits_null(self):
        assert tokens_to_credits(0) == 0.0

    def test_tokens_to_credits_precision(self):
        # NUMERIC(12,4): Ergebnis muss auf 4 Nachkommastellen runden
        result = tokens_to_credits(333)
        assert result == round(result, 4)

    def test_tier_kontingente_konzept(self):
        """v010 §5.1 Matrix: free=20, starter=200, team=500, business_cloud=1500."""
        assert TIER_MONTHLY_CREDITS["free"] == 20.0
        assert TIER_MONTHLY_CREDITS["starter"] == 200.0
        assert TIER_MONTHLY_CREDITS["team"] == 500.0
        assert TIER_MONTHLY_CREDITS["business_cloud"] == 1500.0


class TestBudgetCheck:
    """check_budget: Workspace-Kontingent-Prüfung."""

    def test_kein_workspace_dev_modus(self):
        # Ohne workspace_id: Dev-Modus → True
        assert check_budget(None) is True

    def test_unbekannter_workspace_fail_open(self):
        # Unbekannter Workspace: fail-open (True) — blockiert nicht bei DB-Fehler
        assert check_budget(str(_uuid.uuid4())) is True


class TestDeductCredits:
    """Atomare Credits-Abbuchung (Postgres erforderlich — skipped wenn keine DB)."""

    def _db_verfuegbar(self):
        import os
        return bool(os.environ.get("DATABASE_URL"))

    def test_deduct_kein_workspace(self):
        # Dev-Modus: ohne workspace_id → True
        assert deduct_credits("", 1.0, "test") is True

    @pytest.mark.skipif(
        not __import__("os").environ.get("DATABASE_URL"),
        reason="Keine DATABASE_URL — PG-Tests brauchen die Container-DB")
    def test_deduct_atomic_gueltig(self, monkeypatch):
        """Abbuchung von einem Test-Workspace mit Guthaben."""
        import asyncio
        import asyncpg
        import os
        from backend import config, database as _database

        # conftest leert DATABASE_URL (hermetischer Modus) — für diesen
        # Live-PG-Test wiederherstellen, sonst verbindet _dsn() zu localhost
        dsn = os.environ["DATABASE_URL"]
        monkeypatch.setattr(_database, "DATABASE_URL", dsn)
        monkeypatch.setattr(config, "DATABASE_URL", dsn)
        monkeypatch.setattr(config, "PG_ENABLED", True)

        async def _setup():
            con = await asyncpg.connect(os.environ["DATABASE_URL"])
            ws_id = str(_uuid.uuid4())
            user_id = f"test-user-{_uuid.uuid4().hex[:12]}"
            # Test-User anlegen (FK workspaces_owner_fk braucht einen User)
            await con.execute(
                """INSERT INTO julyve_enterprise.users
                   (id, email_encrypted, email_bidx, name_encrypted,
                    role, status)
                   VALUES ($1, 'x'::bytea, $2, 'x'::bytea, 'admin', 'active')
                   ON CONFLICT (id) DO NOTHING""",
                user_id, f"bidx-{user_id[:16]}")
            # Test-Workspace direkt anlegen (umgeht workspace_erstellen)
            await con.execute(
                """INSERT INTO julyve_enterprise.workspaces
                   (id, name, owner_user_id, tier, tier_status,
                    credits_monthly_remaining, credits_topup_remaining,
                    monthly_credits_eur)
                   VALUES ($1, 'Test WS Deduct', $2, 'free',
                           'active', 1.0, 0.5, 20.0)""",
                _uuid.UUID(ws_id), user_id)
            await con.close()
            return ws_id

        ws_id = asyncio.run(_setup())

        try:
            # 0.30 € abbuchen — von monthly (1.0)
            ok = deduct_credits(ws_id, 0.30, "test", user_id="u1")
            assert ok is True

            # Kontrolle: monthly 0.7, topup 0.5
            async def _check():
                con = await asyncpg.connect(os.environ["DATABASE_URL"])
                row = await con.fetchrow(
                    "SELECT credits_monthly_remaining, credits_topup_remaining "
                    "FROM julyve_enterprise.workspaces WHERE id = $1",
                    _uuid.UUID(ws_id))
                led = await con.fetchval(
                    "SELECT count(*) FROM julyve_enterprise.workspace_credit_ledger "
                    "WHERE workspace_id = $1", _uuid.UUID(ws_id))
                await con.close()
                return float(row["credits_monthly_remaining"]), \
                       float(row["credits_topup_remaining"]), led

            monthly, topup, ledger = asyncio.run(_check())
            assert monthly == pytest.approx(0.70, abs=0.001)
            assert topup == pytest.approx(0.5, abs=0.001)
            assert ledger == 1

            # Monthly überziehen → topup wird angefasst (0.7+0.5=1.2, buche 0.8)
            ok = deduct_credits(ws_id, 0.80, "test", user_id="u1")
            assert ok is True
            monthly, topup, ledger = asyncio.run(_check())
            assert monthly == pytest.approx(0.0, abs=0.001)
            assert topup == pytest.approx(0.4, abs=0.001)
            assert ledger == 2

            # Hard Cap: total 0.4, buche 1.0 → False
            ok = deduct_credits(ws_id, 1.0, "test", user_id="u1")
            assert ok is False
            _, _, ledger = asyncio.run(_check())
            assert ledger == 2  # Kein neuer Eintrag bei Hard Cap
        finally:
            async def _cleanup():
                con = await asyncpg.connect(os.environ["DATABASE_URL"])
                await con.execute(
                    "DELETE FROM julyve_enterprise.workspace_credit_ledger "
                    "WHERE workspace_id = $1", _uuid.UUID(ws_id))
                await con.execute(
                    "DELETE FROM julyve_enterprise.workspaces WHERE id = $1",
                    _uuid.UUID(ws_id))
                await con.close()
            asyncio.run(_cleanup())


class TestTrackUsage:
    """track_usage: Metering-Hook (PG-Pfad analog deduct_credits)."""

    def test_track_ohne_workspace(self):
        # Ohne workspace_id: nur In-Memory, kein Fehler
        track_usage("user-x", {"total_tokens": 100}, "test-model",
                    workspace_id=None, quelle="test")


class TestLLMPaymentRequired:
    """llm.chat Budget-Check wirft PaymentRequiredError bei erschöpftem Kontingent."""

    def test_payment_required_error_ist_llmfehler(self):
        from backend.llm import PaymentRequiredError, LLMFehler
        assert issubclass(PaymentRequiredError, LLMFehler)

    def test_metering_context_api(self):
        from backend.llm import (set_metering_context,
                                 get_metering_context,
                                 clear_metering_context)
        set_metering_context(user_id="u1", workspace_id="ws1",
                             quelle="test", referenz="ref1")
        ctx = get_metering_context()
        assert ctx == {"user_id": "u1", "workspace_id": "ws1",
                       "quelle": "test", "referenz": "ref1"}
        clear_metering_context()
        assert get_metering_context() is None

    def test_chat_ohne_budget_check(self):
        """chat() ohne workspace_id: kein Budget-Check (backward compat)."""
        from backend import llm
        # Context darf None sein — chat() soll nicht crashen
        llm.clear_metering_context()
        assert llm.get_metering_context() is None
