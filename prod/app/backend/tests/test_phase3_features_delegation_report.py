# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Unit-Tests Phase 3 Feature 5+7 (komplett offline, keine HTTP-Calls).

- database: Delegations-Rollen-Katalog (0021-Menge)
- compliance_report: CSV/PDF-Renderer + Score-Berechnung + PII-Decrypt-Fallback
Lauf: docker exec -w /app/backend/tests aistudio-test python -m pytest
test_phase3_features_delegation_report.py -q
"""
import asyncio

import pytest

from backend import database

WS = "11111111-2222-3333-4444-555555555555"


# ---------------------------------------------------------------- Feature 5

def test_delegations_rollen_katalog():
    """WS_DELEGATION_ROLLEN enthaelt Legacy + neue Delegation-Rollen."""
    assert set(database.WS_DELEGATION_ROLLEN) == {
        "admin", "compliance_officer", "developer", "viewer", "member"}
    # 'owner' ist bewusst NICHT setzbar (gebunden an owner_user_id)
    assert "owner" not in database.WS_DELEGATION_ROLLEN


def test_rolle_setzen_flex_ablehnt_unbekannte_rolle():
    async def laufe():
        pool = await database.get_pool()
        if pool is None:
            pytest.skip("kein PostgreSQL-Pool in Testumgebung")
        with pytest.raises(ValueError):
            await database.workspace_membership_rolle_setzen_flex(
                WS, "99999999-9999", "hacker_rolle")

    asyncio.run(laufe())


# ---------------------------------------------------------------- Feature 7

def _basis_report() -> dict:
    return {
        "report_version": "1.0",
        "workspace_id": WS,
        "workspace_name": "Test WS / mit Sonderzeichen",
        "datum": "2026-11-29T12:00:00Z",
        "apps_count": 2,
        "average_compliance_score": 87.5,
        "apps": [
            {"app_id": "a1", "name": "Lager App", "pii_classification": "personal",
             "ai_act_risk": None, "ai_act_status": None, "ai_act_triage": "limited",
             "status": "ACTIVE", "quality_seal": "APPROVED",
             "compliance_score": 85, "score_gruende": ["keine SBOM (-15)"],
             "sbom": {"verfuegbar": False}, "code_inspection": None},
            {"app_id": "a2", "name": "Finanz App", "pii_classification": "special_category",
             "ai_act_risk": "high", "ai_act_status": "review",
             "ai_act_triage": None, "status": "PLAN", "quality_seal": "DRAFT",
             "compliance_score": 90, "score_gruende": [],
             "sbom": {"verfuegbar": True, "components": 12},
             "code_inspection": {"available": True, "clean": True,
                                 "findings_high": 0,
                                 "findings_mittel_oder_niedrig": 0}},
        ],
        "pii_klassifizierung": {"verteilung_knoten": {"none": 5, "personal": 1},
                                "config_preset": "logistik",
                                "custom_rules_count": 0,
                                "verschlusselung": {"kek_initialisiert": True,
                                                    "methode": "AES-256-GCM"}},
        "kms_status": {"available": True, "kek_initialized": True,
                       "rotation_due": False},
        "ca_status": {"available": True, "ca_initialized": True,
                      "service_count": 1, "services": [
                          {"service_name": "svc", "status": "gueltig"}]},
        "audit_log": {"count_gelesen": 1, "pseudonymisiert": True,
                      "eintraege": [{"timestamp": "t", "actor_id": "pseudo-uuid",
                                     "action": "compliance.scan", "severity": "info",
                                     "details": {}}]},
        "sbom": {"verfuegbar_apps": 1, "generierte_apps_geprueft": 0, "details": []},
        "et_validierung": {"et_gesamt": 0, "geprueft": 0, "mit_problemen": 0,
                           "ohne_daten": 0, "details": []},
        "ai_act_triage": {"apps_gesamt": 2, "klassifiziert": 1,
                          "getriaget_ohne_eintrag": {"geprueft": 1}},
        "code_inspection": {"apps_geprueft": 1,
                            "ergebnisse": [{'app_id': 'a2', 'available': True}]},
    }


def test_csv_enthaelt_kopf_module_und_apps():
    from backend import compliance_report

    csv_bytes = compliance_report.report_zu_csv(_basis_report())
    text = csv_bytes.decode("utf-8-sig")
    assert "Test WS / mit Sonderzeichen" in text  # Workspace-Name
    assert "2026-11-29T12:00:00Z" in text          # Datum
    assert "anzahl_apps,2" in text                 # Anzahl Apps
    normalisiert = text.replace("\r\n", "\n")
    assert normalisiert.count("\napps\n") == 1
    assert "Lager App,pii" not in text            # Header-Spalten korrekt
    zeilen = text.splitlines()
    header_zeile = next(z for z in zeilen if z.startswith("app_id,name"))
    assert "compliance_score" in header_zeile
    assert any("\"85\"" in z or ",85," in z for z in zeilen)   # Score pro App
    assert any("Lager App" in z for z in zeilen)
    assert any("KMS,kek_initialized" in z for z in zeilen)     # KMS-Status
    assert any("CA,ca_initialized" in z for z in zeilen)       # CA-Status
    # BOM vorhanden (Excel-kompatibel)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")


def test_pdf_enthaelt_keine_latin1_fehler():
    from backend import compliance_report

    pytest.importorskip("fpdf", reason="fpdf2 fehlt — PDF-Fallback im Router")
    pdf_bytes = compliance_report.report_zu_pdf(_basis_report())
    assert pdf_bytes[:5] == b"%PDF-"
    assert len(pdf_bytes) > 1000


def test_score_kein_sbom_minus_15():
    from backend import compliance_report

    score, gruende = compliance_report._score_app(
        pii_classification="none", ai_act_risk=None, risk_category="minimal",
        kek_aktiv=True, sbom_verfuegbar=False, scan=None)
    assert score == 85
    assert any("SBOM" in g for g in gruende)


def test_score_gedeckelter_scan_abzug():
    from backend import compliance_report

    score, gruende = compliance_report._score_app(
        pii_classification="none", ai_act_risk="minimal", risk_category=False,
        kek_aktiv=True, sbom_verfuegbar=True,
        scan={"available": True, "findings_high": 99,
              "findings_mittel_oder_niedrig": 99})
    assert score == 70  # -30 gedeckelt
    assert any("Befunde" in g for g in gruende)


def test_score_pii_ohne_kek():
    from backend import compliance_report

    score, gruende = compliance_report._score_app(
        pii_classification="special_category", ai_act_risk=None,
        risk_category=False, kek_aktiv=False, sbom_verfuegbar=True, scan=None)
    assert score == 90
    assert any("KEK" in g for g in gruende)


def test_display_name_fallback_bei_unlesbarer_pii():
    """_entschluessle_pii_wert liefert None statt Crash bei Muell-Envelope."""
    assert database._entschluessle_pii_wert(None) is None
    assert database._entschluessle_pii_wert("") is None
    assert database._entschluessle_pii_wert("muell:kein-b64") is None
