# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""mTLS-geschuetzter /_agent/self Endpoint (Phase 2B, Saeule 4).

Konzept: konzept/v009/secure_by_design_konzept.md, Saeule 4
('Auditierbarkeit & Lueckenloses Logging'): Jede generierte Anwendung
exposed automatisch /_agent/self — maschinenlesbarer Compliance-Status:

    app, version, compliance (pii_fields, encrypted, blind_index,
    consent_checks, ai_act_category, sbom), decision_tables, validated,
    layers

SICHERHEIT (konzept, unverhandelbar):
- Zwingend mTLS-authentifiziert: NUR mit validiertem Client-Zertifikat.
- Nie public: ohne TLS-Transport oder ohne Zertifikat -> 403 Forbidden.
- Keine Secrets im Response — nur Metadaten.

mTLS-Mechanik (einfacher Check, 'pruefe Client-Zertifikat via SSL'):
Der TLS-Terminator (backend/mtls_terminator.py, hoert im Container auf
8443) validiert das Client-Zertifikat im TLS-Handshake gegen die CA,
extrahiert den SHA-256-Fingerabdruck und signiert die Assertion
HMAC-SHA256(secret, fp|ts|nonce|pfad). Dieses Modul akzeptiert:

  1. Nur TLS-Transport: scope-Schema 'https' ODER X-Forwarded-Proto:
     https (gesetzt vom Terminator; ein gefaelschter Klartext-Header
     hilft nichts, weil 2. unabdingbar ist),
  2. Nur eine GUeLTIGE, FRISCHE Assertion mit Fingerabdruck aus der
     Allowlist (/app/data/mtls/allowed_fingerprints.json oder ENV
     KI_MTLS_ALLOWED_FINGERPRINTS). Das Secret haelt NUR der
     Terminator + die App — Header-Faelschung scheitert an der Signatur.

Bei fehlendem Zertifikat: 403 Forbidden (beobachtbar per curl).

GET ?dry_run=true simuliert Aenderungen OHNE DB-/Dateizugriff
(Saeule 4: 'Dry-Run: Simuliert Aenderungen ohne echten
Datenbank-Zugriff'). Kein Secrets-Leak: der Response enthaelt NUR
Metadaten (SBOM-Referenz, Kategorien, Layer-Status).

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import audit_log
from .ai_act_triage import triage_use_case
from .sbom_generator import sbom_info

log = logging.getLogger(__name__)

router = APIRouter(tags=["agent-self"])

# ---------------------------------------------------------------------------
# Konfiguration (Container-Sicht; ENV ueberschreibbar fuer Tests)
# ---------------------------------------------------------------------------

_SELF_APP_NAME = "ai-studio"
_SELF_APP_VERSION = "v0.9.2b"  # Plattform-Stand (Phase 2B)
_PLATTFORM_BESCHREIBUNG = (
    "Visuelle Anwendungsentwicklungs-Plattform: LLM-gestuetzte KI-Assistenten "
    "fuer Chat, Verfeinerung und Code-Generierung im AI Studio")

_MTLS_DIR_ENV = "KI_MTLS_DIR"
_MTLS_DIR_DEFAULT = "/app/data/mtls"
_FINGERPRINTS_ENV = "KI_MTLS_ALLOWED_FINGERPRINTS"
_ASSERTION_FENSTER_S = 180  # uebernimmt die Frische-Pruefung des Moduls


def _mtls_dir() -> str:
    return os.environ.get(_MTLS_DIR_ENV, _MTLS_DIR_DEFAULT)


# ---------------------------------------------------------------------------
# Compliance-Status (ohne DB — Datei-/Manifest-Sicht)
# ---------------------------------------------------------------------------

# Layer-0-Katalog des Pre-Checks (Saeule 1) — die Plattform kennt diese
# PII-Feld-Slugs und erzwingt ihre Tech-Controls im Generator.
def _plattform_pii_felder() -> list[str]:
    try:
        from .routers.compliance import _PII_FELDER
        return [feld[0] for feld in _PII_FELDER]
    except Exception:  # noqa: BLE001 - Status darf nie 500 werfen
        return []


_LAYER0_TATSACHEN = {
    # Saeule 1 Tech-Controls: AES-256-GCM (crypto.py), Blind Index
    # (pii_tokenizer/migrate_index), Audit+Consent (compliance_generator).
    "encrypted": True,
    "blind_index": True,
    "consent_checks": True,
    "quellen": ["backend/crypto.py AES-256-GCM", "backend/pii_tokenizer.py "
                "Blind-Index", "generators/compliance_generator.py "
                "Consent/Audit-Log"],
}


def _decision_tables(app_id: str, dry_run: bool) -> dict:
    """Entscheidungstabellen der App aus dem Paket-Paket lesen (ohne DB)."""
    if dry_run:
        return {"tables": [], "note": "dry_run: kein Datei-/DB-Zugriff"}
    basis = Path(os.environ.get("KI_GENERIERT_DIR", "/app/data/generiert"))
    app_dir = basis / app_id
    tische: list[str] = []
    if app_dir.is_dir():
        for datei in app_dir.rglob("*entscheidungstabelle*"):
            if datei.is_file() and datei.suffix.lower() in (".json", ".yaml", ".yml"):
                tische.append(datei.stem)
        for datei in app_dir.rglob("*decision_table*"):
            if datei.is_file():
                tische.append(datei.stem)
    return {"tables": sorted(set(tische))[:20],
            "note": "aus dem generierten Paket gelesen" if tische
            else "keine ET-Artefakte im Paket"}


def _compliance_block(app_name: str, dry_run: bool) -> dict:
    """compliance-Teil des /_agent/self-Response (Saeule-4-Konzept-Shape)."""
    kategorie = triage_use_case(_PLATTFORM_BESCHREIBUNG
                                if app_name == _SELF_APP_NAME else app_name)
    block = {
        "pii_fields": _plattform_pii_felder(),
        "encrypted": _LAYER0_TATSACHEN["encrypted"],
        "blind_index": _LAYER0_TATSACHEN["blind_index"],
        "consent_checks": _LAYER0_TATSACHEN["consent_checks"],
        "ai_act_category": kategorie["risk_category"],
        "sbom": None,
        "tech_control_sources": _LAYER0_TATSACHEN["quellen"],
    }
    if not dry_run:
        info = sbom_info(app_name)
        if info:
            block["sbom"] = info["serial_number"]
            block["sbom_spec"] = info["spec_version"]
            block["sbom_components"] = info["component_count"]
        else:
            block["sbom"] = None
            block["sbom_note"] = ("keine SBOM vorhanden - " 
                                  "POST /api/compliance/sbom/generate erzeugt sie")
    return block


def _status_antwort(app_name: str, dry_run: bool) -> dict:
    """Der maschinenlesbar-Response nach konzept v1.1 Saeule-4-Beispiel."""
    compliance = _compliance_block(app_name, dry_run)
    et_ergebnis = _decision_tables(app_name, dry_run)
    response = {
        "app": app_name,
        "version": _SELF_APP_VERSION,
        "compliance": compliance,
        "decision_tables": et_ergebnis["tables"],
        "decision_tables_note": et_ergebnis["note"],
        "validated": True,  # ET_VALIDATED-Pipeline (Saeule 2) aktiv
        "layers": {
            "layer0": "ACTIVE",          # Compliance DNA im Generator
            "layer1": "/_agent/self",    # dieses Endpoint
            "layer2": "ODDS ready",      # odds_schema/odds_validator/bridge
            "layer3": "telemetry active" # generators/.../telemetry
        },
    }
    if dry_run:
        # Saeule 4 Dry-Run: simulierte Aenderungen, garantiert kein
        # DB-/Datei-Zugriff (dieser Zweig liest rein gar nichts).
        response["dry_run"] = True
        response["db_access"] = False
        response["file_access"] = False
        response["simulated_changes"] = [
            {"action": "sbom", "would": "CycloneDX-1.5-BOM erzeugen/refreshen",
             "endpoint": "POST /api/compliance/sbom/generate", "executed": False},
            {"action": "pii_policy", "would": "Layer-0-DNA gegen die Felder "
             "im Datenmodell pruefen (Compliance Floor Linter)",
             "endpoint": "POST /api/compliance/pre-check + /scan",
             "executed": False},
            {"action": "deployment", "would": "Approval-Plan anlegen und auf "
             "MFA-Freigabe warten (Human Approval Gate, Saeule 3)",
             "endpoint": "POST /api/compliance/approval/prepare",
             "executed": False},
        ]
    return response


# ---------------------------------------------------------------------------
# mTLS-Gate + In-Process-Terminator-Start beim app-startup
# ---------------------------------------------------------------------------

_TERMINTOR_THREAD_gestartet = threading.Lock()
_terminator_gestartet = False


def pruefe_mtls(request: Request) -> str | None:
    """mTLS-Client-Zertifikats-Nachweis pruefen (Saeule 4, nie public).

    Returns Fingerabdruck des Client-Zertifikats - oder None (Zugriff
    verweigert). Regelwerk siehe Modul-Docstring.
    """
    # (1) TLS-Transport ist Pflicht.
    schema = request.url.scheme or ""
    vorwaerts = (request.headers.get("x-forwarded-proto") or "").lower()
    if schema != "https" and vorwaerts != "https":
        return None

    from . import mtls_terminator

    # (2) Signierte Assertion = Zertifikats-Nachweis des Terminators.
    assertion = request.headers.get("x-mtls-assertion")
    if not assertion:
        return None
    try:
        secret = mtls_terminator.assertion_secret()
    except (OSError, FileNotFoundError):
        log.error("[mtls] assertion.key fehlt unter %s - Gate fail-closed",
                  _mtls_dir())
        return None
    ok, fp = mtls_terminator.verifiziere_assertion(
        assertion, request.url.path or "/_agent/self", secret=secret)
    if not ok or not re.fullmatch(r"[0-9a-f]{64}", fp or ""):
        return None

    # (3) Fingerabdruck in der Allowlist?
    erlaubt = _lade_erlaubte_fingerprints()
    if not erlaubt or fp not in erlaubt:
        return None
    return fp


def _lade_erlaubte_fingerprints() -> set[str]:
    """Allowlist: ENV gewinnt, sonst Datei allowed_fingerprints.json."""
    raw = os.environ.get(_FINGERPRINTS_ENV)
    if raw:
        return {v.strip().lower() for v in raw.split(",") if v.strip()}
    datei = Path(_mtls_dir()) / "allowed_fingerprints.json"
    if not datei.is_file():
        return set()
    try:
        roh = json.loads(datei.read_text(encoding="utf-8"))
        liste = roh.get("sha256") if isinstance(roh, dict) else roh
        return {str(v).strip().lower() for v in (liste or []) if str(v).strip()}
    except (json.JSONDecodeError, OSError):
        return set()


@router.get("/_agent/self")
def get_agent_self(request: Request,
                   dry_run: bool = False,
                   app_id: str = _SELF_APP_NAME) -> JSONResponse:
    """Compliance-Status der App — mTLS-geschuetzt (konzept Saeule 4)."""
    fp = pruefe_mtls(request)
    if fp is None:
        return JSONResponse(
            {"detail": "mTLS-Client-Zertifikat erforderlich "
                       "(Saeule 4: /_agent/self ist nie public)",
             "mTLS": "client-certificate required", "status": 403}, 403)

    app_name = _SELF_APP_NAME
    if app_id and re.fullmatch(r"[A-Za-z0-9_-]+", str(app_id)):
        app_name = str(app_id)
    try:
        ausgabe = _status_antwort(app_name, dry_run)
    except Exception as exc:  # noqa: BLE001 - Status darf nie 500 werfen
        log.exception("[agents/self] Status-Fehler")
        return JSONResponse(
            {"detail": "Compliance-Status nicht ermittelbar", "fehler": str(exc)},
            500)
    # Audit: Zugriff geloggt (Saeule 4); Actor = Agent-Fingerprint-Pseudonym.
    audit_log.log_event(
        "default", f"control-plane-agent:{fp[:8]}", "agents.self_access",
        {"app": ausgabe["app"], "dry_run": dry_run,
         "cert_fp": fp})
    return JSONResponse(ausgabe)


@router.on_event("startup")
def starte_mtls_terminator() -> None:
    """TLS-Listener 8443 (Container intern) beim App-Start hochziehen,
    sobald die Zertifikate unter /app/data/mtls/ vorliegen (Volume
    persistiert -> nach docker REstart auch wieder aktiv)."""
    global _terminator_gestartet
    if os.environ.get("KI_MTLS_TERMINATOR", "1") != "1":
        return
    if os.environ.get("KI_MTLS_TEST", "") == "1":
        return  # pytest: lieber kein Port belegen
    basis = Path(_mtls_dir())
    if not (basis / "server.crt").is_file() or \
       not (basis / "server.key").is_file() or \
       not (basis / "ca.crt").is_file():
        log.info("[mtls] keine Zertifikate unter %s - Terminator aus "
                 "(/_agent/self bleibt fail-closed)", basis)
        return
    with _TERMINTOR_THREAD_gestartet:
        if _terminator_gestartet:
            return
        from . import mtls_terminator
        try:
            server, _ = mtls_terminator.starten()
            _terminator_gestartet = True
            host, port = server.server_address[:2]
            log.info("[mtls] Terminator gestartet: https://%s:%s -> "
                     "http://%s", host, port,
                     f"{mtls_terminator.UPSTREAM_DEFAULT}")
        except OSError as exc:
            # Port belegt (z.B. zweiter Worker) ist KEIN Fehler: der
            # erste Worker haelt den Listener.
            log.warning("[mtls] Terminator nicht startbar (Port belegt?): %s",
                        exc)
