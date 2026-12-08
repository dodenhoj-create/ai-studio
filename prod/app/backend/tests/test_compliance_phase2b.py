# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Phase 2B 'Secure by Design' — Approval Gate, /_agent/self, SBOM, Triage.

Konzept: konzept/v009/secure_by_design_konzept.md (v1.1) Saeulen 3 + 4.
Laeuft aus /app/backend/tests (pytest-Konvention dieses Repos). Alle
Datei-Abhaengigkeiten sind hermetisch (tmp_path + ENV), kein DB-Zugriff.

Hinweis: die Tests laufen im aistudio-test-Container — der Default-Health-
Probe des Approval-Gates (http://127.0.0.1:80/api/health) trifft dort die
lokale App-Instanz.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend import agent_self, ai_act_triage, approval_gate  # noqa: E402
from backend import mtls_terminator, sbom_generator  # noqa: E402

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def sbom_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("KI_SBOM_DIR", str(tmp_path / "sboms"))
    monkeypatch.setenv("KI_GENERIERT_DIR", str(tmp_path / "generiert"))


@pytest.fixture()
def gate_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("KI_APPROVAL_DIR", str(tmp_path / "approvals"))
    return tmp_path / "approvals"


@pytest.fixture()
def mtls_dir(tmp_path, monkeypatch):
    verz = tmp_path / "mtls"
    verz.mkdir()
    # Hex-Datei (64 ASCII-Zeichen) — assertion_secret() liest die Datei
    # BYTES-für-BYTE als ASCII → alle Tests muessen mit demselben
    # ASCII-Byte-String signieren, NICHT mit bytes.fromhex().
    secret_hex = "ab" * 32
    (verz / "assertion.key").write_text(secret_hex, encoding="ascii")
    monkeypatch.setenv("KI_MTLS_DIR", str(verz))
    monkeypatch.setenv("KI_MTLS_TERMINATOR", "0")
    monkeypatch.setenv("KI_MTLS_TEST", "1")
    return verz, secret_hex.encode("ascii")


@pytest.fixture()
def mtls_client(mtls_dir, monkeypatch):
    """FastAPI-TestClient mit NUR dem agent_self-Router (kein main-Import)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    verz, secret_bytes = mtls_dir
    app = FastAPI()
    app.include_router(agent_self.router)
    with TestClient(app) as client:  # context manager triggert kein on_event-Startup hier
        yield client, verz, secret_bytes


# ---------------------------------------------------------------------------
# Gueltige ODDS-Beispiel-Spec (konzept 13 s12.2.3, guardrail-ok)
# ---------------------------------------------------------------------------

def _gueltige_spec(artifact_ref="urn:julyve:eam:artifact:lager-app:v1.2.0") -> dict:
    return {
        "schema_version": "julyve.odds/v1",
        "artifact_ref": artifact_ref,
        "compute": {
            "execution_model": "stateless_service",
            "instances": {"min": 1, "max": 2,
                          "scaling_metric": "cpu_utilization_75_pct"},
            "resources_per_instance": {"cpu_cores": 1.0, "memory_mb": 2048,
                                       "ephemeral_storage_mb": 512},
        },
        "networking": {
            "ingress": {"expose_internal": True, "expose_public": False,
                        "protocol": "HTTPS_TLS13_STRICT", "port": 8443},
            "egress_allowlist": [
                {"target": "urn:julyve:eam:resource:central-audit-sink",
                 "port": 443, "protocol": "HTTPS"}],
            "default_egress_policy": "DENY_ALL",
        },
        "compliance_assertions": {
            "required_jurisdiction": ["EU-CENTRAL-1", "DE-FRA"],
            "encryption_at_rest_kms_required": True,
            "soc2_logging_level": "FULL_AUDIT",
            "iso27001_network_zone": "CONFIDENTIAL_TIER_1",
        },
        "lifecycle_gates": {
            "human_approval_required": True,
            "approver_pillar_role": "TECHNICAL_OWNER",
            "post_deploy_health_gate": {
                "endpoint": "GET /_agent/state",
                "expected_status": "HEALTHY",
                "verify_compliance_flags": True,
                "timeout_seconds": 30,
                "on_failure": "IMMEDIATE_AUTO_ROLLBACK"},
        },
    }


# ---------------------------------------------------------------------------
# 1. EU-AI-Act-Triage (Saeule 3/5, konzept Abschn. 'EU AI Act Triage')
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("beschreibung,kategorie", [
    ("App filtert Bewerber-Lebenslaeufe automatisch", "hr_bewertung"),
    ("Kreditscoring fuer Neukunden", "finanzen"),
    ("Diagnose-Assistent fuer Patienten in der Klinik", "gesundheit"),
    ("Gesichtserkennung am Eingang", "biometrie"),
    ("Ueberwachung der Wasserversorgung", "infrastruktur"),
    ("Bewertet Rueckfallgefahr anhand von Strafregistereintraegen", "strafrecht"),
])
def test_triage_high_risk_kategorien(beschreibung, kategorie):
    erg = ai_act_triage.triage_use_case(beschreibung)
    assert erg["risk_category"] == "high_risk"
    assert erg["risk_class"] == "high_risk"  # Frontend-Kompatibilitaet
    assert erg["category"] == kategorie
    assert erg["measures"], "High Risk braucht Massnahmen"
    assert any("Art. 43" in m for m in erg["measures"])
    assert erg["hint"]


def test_triage_stufen_und_verbot():
    chat = ai_act_triage.triage_use_case("KI-chatbot fuer Kundenservice")
    assert chat["risk_category"] == "limited_risk"
    assert any("Art. 50" in m for m in chat["measures"])

    minimal = ai_act_triage.triage_use_case("Lagerbestand-Zaehler")
    assert minimal["risk_category"] == "minimal_risk"

    # Art. 5: Social Scoring ist verboten — Deployment blockiert.
    sozial = ai_act_triage.triage_use_case(
        "Social Scoring von Nutzern mit Punkten")
    assert sozial["risk_category"] == "unacceptable"

    # Art. 5 lit. f: Emotionserkennung NUR am Arbeitsplatz verboten.
    emo_arbeit = ai_act_triage.triage_use_case(
        "Emotionserkennung der Mitarbeiter im Betrieb")
    assert emo_arbeit["risk_category"] == "unacceptable"
    emo_privat = ai_act_triage.triage_use_case(
        "Emotionserkennung fuer ein Spiel")
    assert emo_privat["risk_category"] == "high_risk"


# ---------------------------------------------------------------------------
# 2. CycloneDX-SBOM (Saeule 4)
# ---------------------------------------------------------------------------

def test_sbom_python_und_npm(sbom_paths, tmp_path):
    app_dir = tmp_path / "generiert" / "test-app"
    app_dir.mkdir(parents=True)
    (app_dir / "requirements.txt").write_text(
        "# Kommentar\nfastapi>=0.115\npytest==8.3.4\n-r other.txt\n",
        encoding="utf-8")
    (app_dir / "package.json").write_text(json.dumps({
        "name": "test-app", "dependencies": {"express": "4.19.2"},
        "devDependencies": {"jest": "29.7.0"},
    }), encoding="utf-8")

    erg = sbom_generator.generate_sbom("test-app")
    bom = erg["bom"]
    assert bom["bomFormat"] == "CycloneDX"
    assert bom["specVersion"] == "1.5"
    assert bom["serialNumber"].startswith("urn:uuid:")
    purls = {c["purl"] for c in bom["components"]}
    assert "pkg:pypi/pytest@8.3.4" in purls            # gepinnte Version
    assert "pkg:pypi/fastapi" in purls                  # ungepinnt erfasst
    assert any("pkg:npm/express@4.19.2" == p and "pkg:npm" in p for p in purls)
    optional = {c["name"]: c["scope"] for c in bom["components"]}
    assert optional["jest"] == "optional"
    assert "pkg:npm/jest@29.7.0" in purls
    # Persistiert + zuruecklesbar.
    datei = erg["pfad"]
    assert datei.endswith("test-app.json"), datei
    assert sbom_generator.lade_sbom("test-app")["specVersion"] == "1.5"
    info = sbom_generator.sbom_info("test-app")
    assert info["serial_number"] == bom["serialNumber"]


def test_sbom_app_anwendungskomponente(sbom_paths, tmp_path):
    app_dir = tmp_path / "generiert" / "nur-app"
    app_dir.mkdir(parents=True)
    erg = sbom_generator.generate_sbom("nur-app", version="v1.0")
    app_comp = erg["bom"]["metadata"]["component"]
    assert app_comp["name"] == "nur-app"
    assert app_comp["version"] == "v1.0"
    assert app_comp["type"] == "application"
    assert erg["component_count"] == 0


# ---------------------------------------------------------------------------
# 3. Human Approval Gate (Saeule 3)
# ---------------------------------------------------------------------------

def test_gate_voller_zyklus_healthy_rollback(gate_dir):
    plan = approval_gate.prepare_deployment(
        "ws_g", "lager-app", _gueltige_spec(), actor="agent:t",
        checks={"pytests": "47/47"})
    assert plan["status"] == "pending"
    assert plan["approval_token"].startswith("ag_")
    assert plan["totp_secret"]  # Freigabe-Basis im Prepare

    # Idempotenz (konzept f(x) = f(f(x))): gleicher Spec -> gleicher Token.
    replay = approval_gate.prepare_deployment(
        "ws_g", "lager-app", _gueltige_spec(), actor="agent:t")
    assert replay["approval_token"] == plan["approval_token"]
    assert replay["idempotent"] is True

    # Ohne Freigabe: kein Deploy (409).
    with pytest.raises(approval_gate.ApprovalFehler) as fe:
        approval_gate.execute_deployment(plan["approval_token"], actor="m")
    assert fe.value.status_code == 409

    # Falsche MFA -> 403, Status bleibt pending.
    with pytest.raises(approval_gate.ApprovalFehler) as fe:
        approval_gate.check_approval(plan["approval_token"], "000000",
                                     actor="human")
    assert fe.value.status_code == 403
    assert approval_gate.status(plan["approval_token"])["status"] == "pending"

    # Gueltige TOTP-Freigabe -> approved.
    code = approval_gate._totp_code(plan["totp_secret"])
    ok = approval_gate.check_approval(plan["approval_token"], code,
                                      actor="human")
    assert ok["status"] == "approved"

    # Deploy + Health-Gate (Plattform-Health ist im Container 200).
    deploy = approval_gate.execute_deployment(plan["approval_token"],
                                              actor="human")
    assert deploy["status"] == "healthy"
    assert deploy["health_check"]["healthy"] is True
    assert deploy["deployment_id"].startswith("dp_")

    # Status gibt das MFA-Secret NIE zurueck (Saeule 4).
    s = approval_gate.status(plan["approval_token"])
    assert "totp_secret" not in s

    # Manueller Rollback aus healthy.
    rb = approval_gate.rollback_deployment(deploy["deployment_id"],
                                           actor="human")
    assert rb["status"] == "rolled_back"

    # Terminalzustand: keine weiteren Uebergaege (409).
    with pytest.raises(approval_gate.ApprovalFehler) as fe:
        approval_gate.rollback_deployment(deploy["deployment_id"], actor="h")
    assert fe.value.status_code == 409


def test_gate_auto_rollback_bei_health_fail(gate_dir):
    plan = approval_gate.prepare_deployment(
        "ws_g", "lager-app", _gueltige_spec(), actor="agent:t",
        health_probe={"url": "http://127.0.0.1:9/api/health",
                      "expected_status": 200})
    code = approval_gate._totp_code(plan["totp_secret"])
    approval_gate.check_approval(plan["approval_token"], code, actor="human")
    erg = approval_gate.execute_deployment(plan["approval_token"], actor="h")
    assert erg["auto_rollback"] is True
    assert erg["status"] == "rolled_back"


def test_gate_odds_guardrail_veto(gate_dir):
    spec = _gueltige_spec()
    spec["lifecycle_gates"] = {**spec["lifecycle_gates"],
                               "human_approval_required": False}
    with pytest.raises(approval_gate.ApprovalFehler) as fe:
        approval_gate.prepare_deployment("ws_g", "app", spec)
    assert fe.value.status_code == 400
    assert fe.value.detail["violations"], "Guardrail-Verletzungen muessen sichtbar sein"


def test_gate_totp_frische(gate_dir):
    assert approval_gate.verifiziere_totp(
        "JBSWY3DPEHPK3PXP", approval_gate._totp_code("JBSWY3DPEHPK3PXP"))
    assert not approval_gate.verifiziere_totp("JBSWY3DPEHPK3PXP", "000000")
    assert not approval_gate.verifiziere_totp("", "123456")


# ---------------------------------------------------------------------------
# 4. /_agent/self — mTLS-Gate + Compliance-Status (Saeule 4)
# ---------------------------------------------------------------------------

def test_agent_self_ohne_mtls_403(mtls_client):
    client, _, _ = mtls_client
    r = client.get("/_agent/self")            # Klartext-HTTP
    assert r.status_code == 403
    r = client.get("/_agent/self", headers={"X-Forwarded-Proto": "https"})
    assert r.status_code == 403               # TLS-Ja aber Zertifikat nein

def test_agent_self_gefaelschte_signatur_403(mtls_client):
    client, verz, secret_bytes = mtls_client
    # Korrekt signierte Assertion mit fingerprint, der NICHT in der
    # Allowlist steht -> 403 (Allowlist-Zweig, Saeule 4).
    fp = "aa" * 32
    assertion = mtls_terminator.signiere_assertion(
        fp, "/_agent/self", secret=bytes(secret_bytes))
    r = client.get("/_agent/self", headers={
        "X-Forwarded-Proto": "https", "X-MTLS-Assertion": assertion})
    assert r.status_code == 403


def test_agent_self_mit_mtls_200(mtls_client):
    client, verz, secret_bytes = mtls_client
    fp = "ab" * 32
    (verz / "allowed_fingerprints.json").write_text(
        json.dumps({"sha256": [fp]}), encoding="ascii")
    assertion = mtls_terminator.signiere_assertion(
        fp, "/_agent/self", secret=bytes(secret_bytes))
    r = client.get("/_agent/self", headers={
        "X-Forwarded-Proto": "https", "X-MTLS-Assertion": assertion})
    assert r.status_code == 200
    antwort = r.json()
    assert antwort["app"] == "ai-studio"
    assert antwort["version"]
    compliance = antwort["compliance"]
    for schluessel in ("pii_fields", "encrypted", "blind_index",
                       "consent_checks", "ai_act_category", "sbom"):
        assert schluessel in compliance
    assert isinstance(compliance["pii_fields"], list)
    assert "email" in compliance["pii_fields"]
    assert antwort["validated"] is True
    assert antwort["layers"]["layer0"] == "ACTIVE"
    assert antwort["layers"]["layer1"] == "/_agent/self"
    # Keine Secrets im Response (Saeule 4).
    roh = r.text.lower()
    for verboten in ("totp_secret", "api_key:", "password"):
        assert verboten not in roh


def test_agent_self_dry_run_ohne_dateizugriff(mtls_client, monkeypatch,
                                              sbom_paths):
    from backend import sbom_generator

    client, verz, secret_bytes = mtls_client
    fp = "cd" * 32
    (verz / "allowed_fingerprints.json").write_text(
        json.dumps({"sha256": [fp]}), encoding="ascii")
    # SBOM fuer die Plattform wuerde existieren — Dry-Run MUSS sie ignorieren.
    os.makedirs(sbom_generator._sbom_dir(), exist_ok=True)
    with open(os.path.join(sbom_generator._sbom_dir(), "ai-studio.json"),
              "w", encoding="utf-8") as f:
        json.dump({"bomFormat": "CycloneDX", "specVersion": "1.5",
                   "metadata": {"component": {"name": "ai-studio"}}}, f)
    assertion = mtls_terminator.signiere_assertion(
        fp, "/_agent/self", secret=bytes(secret_bytes))
    r = client.get("/_agent/self", params={"dry_run": "true"}, headers={
        "X-Forwarded-Proto": "https", "X-MTLS-Assertion": assertion})
    assert r.status_code == 200
    antwort = r.json()
    assert antwort["dry_run"] is True
    assert antwort["db_access"] is False
    assert antwort["file_access"] is False
    assert antwort["compliance"]["sbom"] is None, \
        "Dry-Run darf keine Datei-/DB-Zugriffe tun"
    assert antwort["simulated_changes"], "Dry-Run zeigt geplante Aenderungen"


def test_agent_self_app_verzweigung(mtls_client, monkeypatch, tmp_path):
    client, verz, secret_bytes = mtls_client
    monkeypatch.setenv("KI_GENERIERT_DIR", str(tmp_path / "generiert"))
    fp = "ef" * 32
    (verz / "allowed_fingerprints.json").write_text(
        json.dumps({"sha256": [fp]}), encoding="ascii")
    assertion = mtls_terminator.signiere_assertion(
        fp, "/_agent/self", secret=bytes(secret_bytes))
    r = client.get("/_agent/self", params={"app_id": "avs_neo_v009"},
                   headers={"X-Forwarded-Proto": "https",
                            "X-MTLS-Assertion": assertion})
    assert r.status_code == 200
    assert r.json()["app"] == "avs_neo_v009"


# ---------------------------------------------------------------------------
# 5. mTLS-Terminator-Assertion (Signatur/Frische/Pfad-Bindung)
# ---------------------------------------------------------------------------

def test_terminator_assertion_verifizierung(mtls_dir):
    verz, secret_bytes = mtls_dir
    secret = bytes(secret_bytes)
    fp = "12" * 32
    a = mtls_terminator.signiere_assertion(fp, "/_agent/self", secret=secret)
    ok, fp2 = mtls_terminator.verifiziere_assertion(
        a, "/_agent/self", secret=secret)
    assert ok and fp2 == fp
    # Pfad-Bindung: andere Pfad -> ablehnen.
    ok, _ = mtls_terminator.verifiziere_assertion(a, "/_agent/self2",
                                                  secret=secret)
    assert not ok
    # Frische: abgelaufener Zeitstempel -> ablehnen.
    parts = base64.urlsafe_b64decode(a.encode()).decode().split("|")
    alt = base64.urlsafe_b64encode(
        "|".join([parts[0], "0", parts[2], parts[3]]).encode()).decode()
    ok, grund = mtls_terminator.verifiziere_assertion(alt, "/_agent/self",
                                                      secret=secret)
    assert not ok and grund == "assertion_frisch"
    # Geschmaengerte Signatur -> ablehnen.
    fett = "|".join([parts[0], parts[1], parts[2],
                     "0" * len(parts[3])])
    ok, grund = mtls_terminator.verifiziere_assertion(
        base64.urlsafe_b64encode(fett.encode()).decode(),
        "/_agent/self", secret=secret)
    assert not ok
