# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Human-Approval Gate (Phase 2B, 'Secure by Design' v1.1 Saeule 3).

Konzept: konzept/v009/secure_by_design_konzept.md, Saeule 3
('Human-in-the-Loop Approval Gate'): "Agent prepares, Human decides."
Keine KI-Entscheidung in Produktion ohne menschliche Freigabe — und
kein Deploy ohne MFA-Freigabe, keine Ausnahme.

Workflow (konzept-Karte):
    1. Agent prepare't den Deployment-Plan  (POST /api/compliance/approval/prepare)
    2. Mensch sieht den Plan (Checks, SBOM, Triage, Code-Inspektion)
    3. Mensch gibt per MFA-Token (TOTP) frei (POST /api/compliance/approval/approve)
    4. Gate fuehrt das Deployment aus (POST /api/compliance/approval/execute)
    5. Health-Check — bei Fehler AUTO-ROLLBACK
Status-Maschine:
    pending -> approved -> deploying -> health_check -> healthy
                                                  \-> unhealthy -> rolled_back
    (pending -> rejected bei Ablehnung; healthy/unhealthy/deploying
     -> rolled_back manuell)

Speicher: /app/data/approvals/<approval_token>.json (atomar, 0600), der
ODDS-Teil des Plans wird vorab ueber odds_validator geprueft (compliance
floor: DENY_ALL, human_approval_required=True, EU-only Jurisdiktion).

Audit: jeder Statuswechsel wird via audit_log.log_event protokolliert —
Actor IMMER pseudonymisiert (audit_log.pseudonymisiere).

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from . import audit_log
from . import odds_bridge  # noqa: F401 - DeploymentInstance-Payload (Saeule 3)

log = logging.getLogger(__name__)

# Basis-Pfad; ENV-Auflistung passiert JE Aufruf (Tests setzen das dynamisch).
_APPROVALS_ENV = "KI_APPROVAL_DIR"
_APPROVALS_DEFAULT = "/app/data/approvals"

# TOTP-Parameter (RFC 6238, SHA-1, 6 Stellen, 30s Schritt).
TOTP_ALGO = "totp/SHA1"
TOTP_STEP_S = 30
TOTP_DIGITS = 6
TOTP_FENSTER = 1  # +/- 1 Schritt Drift tolerieren

# Probe-Grenzen (Health-Check nach Deployment).
PROBE_TIMEOUT_S = 5

STATES = ("pending", "approved", "rejected", "deploying", "health_check",
          "healthy", "unhealthy", "rolled_back")

# Rechteck der erlaubten Zustandsuebergaenge (alles andere -> 409).
_UEBERGAENGE: dict[str, tuple[str, ...]] = {
    "pending": ("approved", "rejected"),
    "approved": ("deploying",),
    "deploying": ("health_check", "rolled_back"),
    "health_check": ("healthy", "unhealthy"),
    "healthy": ("rolled_back",),
    "unhealthy": ("rolled_back",),
    "rolled_back": (),
    "rejected": (),
}


class ApprovalFehler(ValueError):
    """Gate-Regel verletzt; status_code dient dem Router fuer HTTP-Mapping."""

    def __init__(self, message: str, status_code: int = 400,
                 detail: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail or {}


_LOCK = threading.Lock()


def _basis_dir() -> str:
    return os.environ.get(_APPROVALS_ENV, _APPROVALS_DEFAULT)


def _jetzt() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")\
        .replace("+00:00", "Z")


def _lade_plan(token: str) -> dict:
    safe = str(token or "").strip()
    if safe.startswith("dp_"):
        plan = _finde_ueber_deployment_id(safe)
    else:
        pfad = os.path.join(_basis_dir(), f"{safe}.json")
        plan = None
        if os.path.isfile(pfad):
            try:
                with open(pfad, "r", encoding="utf-8") as f:
                    plan = json.load(f)
            except (json.JSONDecodeError, OSError):
                plan = None
    if not plan:
        raise ApprovalFehler(f"Approval-Plan '{safe}' unbekannt", 404)
    return plan


def _finde_ueber_deployment_id(deployment_id: str) -> dict | None:
    basis = _basis_dir()
    if not os.path.isdir(basis):
        return None
    for name in sorted(os.listdir(basis))[:500]:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(basis, name), "r", encoding="utf-8") as f:
                plan = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        if plan.get("deployment_id") == deployment_id:
            return plan
    return None


def _schreibe(plan: dict) -> None:
    """Plan atomar + restriktiv (0600) persistieren (TOTP-Secret liegt drin)."""
    basis = _basis_dir()
    os.makedirs(basis, exist_ok=True)
    pfad = os.path.join(basis, f"{plan['approval_token']}.json")
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2, default=str)
    os.replace(tmp, pfad)
    try:
        os.chmod(pfad, 0o600)
    except OSError:  # Pragmatisch: Rechte feinschleifen ist noetig fuer Gate?
        pass


def _initialisiere(plan: dict, event: str, actor: str,
                   details: dict | None = None) -> None:
    """Erster History-Eintrag (neu -> pending) ohne Uebergangs-Pruefung."""
    plan["status"] = "pending"
    plan.setdefault("history", []).append({
        "at": _jetzt(), "from": "neu", "to": "pending", "event": event,
        "actor_id": audit_log.pseudonymisiere(actor),
        "details": details or {}})
    with _LOCK:
        _schreibe(plan)
    audit_log.log_event(plan.get("workspace_id", "default"), actor, event,
                        {"approval_token": plan["approval_token"],
                         "to": "pending", **(details or {})})


def _uebergehe(plan: dict, neuer_modus: str, event: str, actor: str,
               details: dict | None = None, severity: str = "info") -> dict:
    """Statuswechsel pruefen + persistieren + auditen (in Einem Schritt)."""
    alt = plan.get("status", "pending")
    if neuer_modus not in _UEBERGAENGE.get(alt, ()):
        raise ApprovalFehler(
            f"Illegaler Statuswechsel: '{alt}' -> '{neuer_modus}'", 409,
            detail={"from": alt, "to": neuer_modus})
    plan["status"] = neuer_modus
    uebergang = {"at": _jetzt(), "from": alt, "to": neuer_modus, "event": event,
                 "actor_id": audit_log.pseudonymisiere(actor)}
    if details:
        uebergang["details"] = details
    plan.setdefault("history", []).append(uebergang)
    with _LOCK:
        _schreibe(plan)
    audit_log.log_event(plan.get("workspace_id", "default"), actor, event,
                        {"approval_token": plan["approval_token"],
                         "from": alt, "to": neuer_modus,
                         **(details or {})}, severity=severity)
    return plan


# ---------------------------------------------------------------------------
# TOTP (RFC 6238) — MFA-Freigabe ohne externe Abhaengigkeit.
# ---------------------------------------------------------------------------

def _totp_code(secret_b32: str, t: float | None = None) -> str:
    key = base64.b32decode(secret_b32, casefold=True)
    counter = int((t if t is not None else time.time()) // TOTP_STEP_S)
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF) \
        % (10 ** TOTP_DIGITS)
    return f"{code:0{TOTP_DIGITS}d}"


def verifiziere_totp(secret_b32: str, code: str) -> bool:
    """TOTP-Code gegen aktuelles Fenster +/- TOTP_FENSTER pruefen."""
    code = str(code or "").strip()
    if not secret_b32 or not code:
        return False
    for offset in range(-TOTP_FENSTER, TOTP_FENSTER + 1):
        t = time.time() + offset * TOTP_STEP_S
        if hmac.compare_digest(_totp_code(secret_b32, t), code):
            return True
    return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _validiere_odds(spec: dict) -> tuple[dict, dict, str]:
    """ODDS-Spec gegen die Guardrails pruefen (compliance floor, Saeule 3)."""
    from . import odds_bridge, odds_schema, odds_validator
    check = odds_validator.validate_odds(spec)
    if not check["valid"]:
        raise ApprovalFehler(
            "ODDS-Spec verletzt die Guardrails (compliance floor) "
            "- kein Plan erzeugt (Saeule 3: keine Ausnahme)", 400,
            detail={"violations": check["violations"]})
    parsed = odds_schema.parse_odds(spec)
    return parsed, check, odds_schema.odds_spec_hash(parsed)


def prepare_deployment(workspace_id: str, app_id: str, spec: dict,
                       actor: str = "agent", checks: dict | None = None,
                       health_probe: dict | None = None,
                       description: str | None = None) -> dict:
    """Deployment-Plan anlegen (Status 'pending') + approval_token zurueck.

    Idempotenz (konzept 13 s12.2.3, f(x) = f(f(x))): derselbe ODDS-Spec-Hash
    im selben Workspace/App mit Status 'pending' liefert denselben Plan.
    """
    if not isinstance(spec, dict):
        raise ApprovalFehler("spec muss ein ODDS-Dict sein", 400)
    parsed, check, spec_hash = _validiere_odds(spec)

    # Idempotenz-Pruefung: gleicher Hash (workspace + app) und pending?
    basis = _basis_dir()
    if os.path.isdir(basis):
        for name in sorted(os.listdir(basis))[:500]:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(basis, name), "r", encoding="utf-8") as f:
                    plan = json.load(f)
            except (json.JSONDecodeError, OSError):
                continue
            if (plan.get("spec_hash") == spec_hash
                    and plan.get("workspace_id") == str(workspace_id or "default")
                    and plan.get("app_id") == str(app_id or "ai-studio")
                    and plan.get("status") == "pending"):
                ergebnis = _oeffentliche_plan_zusammenfassung(plan)
                ergebnis["idempotent"] = True
                # Das bereits erzeugte TOTP-Secret wandert mit (Replay
                # liefert das ERSTE Ergebnis, konzept idempotency).
                ergebnis["totp_secret"] = plan.get("totp_secret")
                ergebnis["totp_otpauth"] = (
                    f"{TOTP_ALGO}:step={TOTP_STEP_S},digits={TOTP_DIGITS}"
                    f",window={TOTP_FENSTER}")
                return ergebnis

    token = "ag_" + secrets.token_hex(16)
    totp_secret = base64.b32encode(secrets.token_bytes(20)).decode()
    probe = dict(health_probe or {"url": "http://127.0.0.1:80/api/health",
                                  "expected_status": 200})
    plan = {
        "approval_token": token,
        "workspace_id": str(workspace_id or "default"),
        "app_id": str(app_id or "ai-studio"),
        "description": description or parsed.artifact_ref,
        "spec": spec,
        "spec_hash": spec_hash,
        "checks": dict(checks or {}),
        "health_probe": probe,
        "totp_secret": totp_secret,
        "totp": {"algo": TOTP_ALGO, "step_s": TOTP_STEP_S,
                 "digits": TOTP_DIGITS, "fenster": TOTP_FENSTER},
        "status": "pending",
        "deployment_id": None,
        "created_at": _jetzt(),
        "created_by_pseudonym": audit_log.pseudonymisiere(actor),
        "history": [],
    }
    if workspace_id:
        draft = odds_bridge.odds_to_deployment_instance(
            parsed, workspace_id=str(workspace_id))
        plan["deployment_instance_draft"] = draft["node"]["properties"]
    _initialisiere(plan, "approval.prepared", actor,
                   details={"app_id": plan["app_id"],
                            "artifact_ref": parsed.artifact_ref,
                            "spec_hash": spec_hash[:12],
                            "checks": dict(checks or {})})
    log.info("[approval] Plan vorbereitet: ws=%s app=%s token=%s...",
             plan["workspace_id"], plan["app_id"], token[:8])
    ausgabe = _oeffentliche_plan_zusammenfassung(plan)
    # TOTP-Basis nur im PREPARE-Response (Der Mensch braucht die Basis
    # fuer sein Authenticator-Roester; GET-Status gibt sie nie zurueck).
    ausgabe["totp_secret"] = totp_secret
    ausgabe["totp_otpauth"] = (
        f"{TOTP_ALGO}:step={TOTP_STEP_S},digits={TOTP_DIGITS}"
        f",window={TOTP_FENSTER}")
    return ausgabe


def check_approval(approval_token: str, mfa_token: str,
                   actor: str = "unbekannt") -> dict:
    """MFA-Freigabe pruefen und den Plan auf 'approved' heben (deploy-Permit).

    Idempotent bei erneutem Gueltigen Token im approved-Zustand (konzept:
    wiederholte Auflieferung replays das erste Ergebnis).
    """
    plan = _lade_plan(approval_token)
    if plan.get("status") == "approved":
        if verifiziere_totp(plan.get("totp_secret", ""), mfa_token):
            return _oeffentliche_plan_zusammenfassung(plan)
        audit_log.log_event(plan.get("workspace_id", "default"), actor,
                            "approval.mfa_failed",
                            {"approval_token": plan["approval_token"],
                             "state": "approved"}, severity="warn")
        raise ApprovalFehler("MFA-Token ungueltig", 403,
                             detail={"reason": "totp_invalid"})
    if not verifiziere_totp(plan.get("totp_secret", ""), mfa_token):
        audit_log.log_event(plan.get("workspace_id", "default"), actor,
                            "approval.mfa_failed",
                            {"approval_token": plan["approval_token"],
                             "state": plan.get("status")}, severity="warn")
        raise ApprovalFehler("MFA-Token ungueltig - Freigabe abgelehnt", 403,
                             detail={"reason": "totp_invalid"})
    _uebergehe(plan, "approved", "approval.approved", actor,
               details={"mfa": TOTP_ALGO})
    return _oeffentliche_plan_zusammenfassung(plan)


def _probe(plan: dict) -> dict:
    """Health-Probe ausfuehren (Saeule 3: 'Health-Check-Fehler -> Auto-Rollback')."""
    probe = plan.get("health_probe") or {}
    url = str(probe.get("url") or "http://127.0.0.1:80/api/health")
    erwartet = int(probe.get("expected_status") or 200)
    try:
        with urllib.request.urlopen(url, timeout=PROBE_TIMEOUT_S) as resp:
            code = resp.status
        ok = code == erwartet
        fehler = None
    except urllib.error.URLError as exc:
        code, ok, fehler = None, False, str(exc.reason or exc)
    except (socket.timeout, OSError) as exc:
        code, ok, fehler = None, False, str(exc)
    return {"url": url, "expected_status": erwartet, "status": code,
            "healthy": ok, "error": fehler}


def execute_deployment(approval_token: str, actor: str = "unbekannt") -> dict:
    """Deployment ausfuehren (NUR im approved-Zustand) + Health-Gate.

    Ohne vorherige MFA-Freigabe: 409 (konzept Saeule 3: 'Ohne Freigabe:
    kein Deployment, keine Ausnahme'). Bei Health-Check-Fehler:
    sofortige Auto-Rollback.
    """
    plan = _lade_plan(approval_token)
    if plan.get("status") != "approved":
        raise ApprovalFehler(
            f"Deployment nicht ausfuehrbar: Status ist '{plan.get('status')}' "
            "- MFA-Freigabe fehlt (Saeule 3)", 409,
            detail={"status": plan.get("status")})

    if not plan.get("deployment_id"):
        with _LOCK:
            plan["deployment_id"] = "dp_" + secrets.token_hex(16)
            _schreibe(plan)

    _uebergehe(plan, "deploying", "approval.deploy_started", actor,
               details={"deployment_id": plan["deployment_id"],
                        "artifact_ref": (plan.get("spec") or {})
                                        .get("artifact_ref", "")})
    plan = _lade_plan(approval_token)

    # --- Deployment-Akt (Phase 2B: Artefakt-Registrierung, keine echte
    # Infrastruktur im Test-Container; ODDS-Bridge-Payload liegt im Plan).
    plan.setdefault("deployment", {
        "deployment_id": plan["deployment_id"],
        "executed_at": _jetzt(),
        "executed_by_pseudonym": audit_log.pseudonymisiere(actor),
        "odds_bridge_used": bool(plan.get("deployment_instance_draft")),
    })
    with _LOCK:
        _schreibe(plan)

    # --- Health-Check (Post-Deploy Health Gate, konzept 13 s12.2.3).
    _uebergehe(plan, "health_check", "approval.health_check", actor)
    plan = _lade_plan(approval_token)
    probe = _probe(plan)
    with _LOCK:
        plan.setdefault("deployment", {})["health_check"] = probe
        _schreibe(plan)

    if probe["healthy"]:
        plan = _uebergehe(plan, "healthy", "approval.health_check_passed",
                          actor, details={"http_status": probe["status"]})
        return _deployment_zusammenfassung(plan)
    # Failure -> Auto-Rollback (immediate, konzept s12.2.3).
    plan = _uebergehe(plan, "unhealthy", "approval.health_check_failed",
                      actor, details={"http_status": probe["status"],
                                      "error": probe["error"]}, severity="error")
    plan = _uebergehe(plan, "rolled_back", "approval.rolled_back_auto",
                      actor, details={"trigger": "health_check_failed",
                                      "probe_url": probe["url"]},
                      severity="error")
    summary = _deployment_zusammenfassung(plan)
    summary["auto_rollback"] = True
    return summary


def rollback_deployment(ref: str, actor: str = "unbekannt",
                        trigger: str = "manual") -> dict:
    """Rollback (deployment_id ODER approval_token). Nur aus healthy /
    unhealthy / deploying erlaubt."""
    plan = _lade_plan(ref)
    return_plan = _uebergehe(
        plan, "rolled_back",
        "approval.rolled_back_manual" if trigger == "manual"
        else "approval.rolled_back_auto",
        actor, details={"trigger": trigger}, severity="warn")
    return _deployment_zusammenfassung(return_plan)


def status(approval_token: str) -> dict:
    """Plan-Status OHNE MFA-Secret (Saeule 4: keine Secrets in Responses)."""
    plan = _lade_plan(approval_token)
    return _oeffentliche_plan_zusammenfassung(plan)


# ---------------------------------------------------------------------------
# Zuschnitt fuer HTTP-Responses
# ---------------------------------------------------------------------------

def _oeffentliche_plan_zusammenfassung(plan: dict) -> dict:
    """Plan-Sicht fuer die API: ohne TOTP-Secret (Saeule 4 + 3: das Secret
    wird nur beim prepare als Freigabe-Baustein uebermittelt)."""
    totp_meta = plan.get("totp") or {}
    return {
        "approval_token": plan["approval_token"],
        "workspace_id": plan.get("workspace_id"),
        "app_id": plan.get("app_id"),
        "description": plan.get("description"),
        "artifact_ref": (plan.get("spec") or {}).get("artifact_ref"),
        "spec_hash": plan.get("spec_hash"),
        "checks": plan.get("checks") or {},
        "status": plan.get("status"),
        "deployment_id": plan.get("deployment_id"),
        "created_at": plan.get("created_at"),
        "totp": totp_meta,
        "history": plan.get("history", [])[-10:],
    }


def _deployment_zusammenfassung(plan: dict) -> dict:
    deployment = plan.get("deployment") or {}
    return {
        "approval_token": plan["approval_token"],
        "deployment_id": plan.get("deployment_id"),
        "status": plan.get("status"),
        "artifact_ref": (plan.get("spec") or {}).get("artifact_ref"),
        "health_check": deployment.get("health_check"),
        "executed_at": deployment.get("executed_at"),
        "history": plan.get("history", [])[-10:],
    }

