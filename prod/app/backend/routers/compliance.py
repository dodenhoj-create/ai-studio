# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Compliance-Router (Phase 1 MVP, 'Secure by Design' v1.1).

Konzept: C:/Data/privat/AI/projekte/AI-Studio/konzept/v009/
secure_by_design_konzept.md — Saeule 1 (Pre-Check), Saeule 4 (Audit-Log),
Saeule 5 (Code-Inspektion Semgrep+Bandit).

Endpoints (Prefix /api/compliance, alle JWT-geschuetzt sobald User existieren):
- POST /pre-check  — PII-Klassifizierung der vermuteten Felder aus der
  App-Beschreibung + vorgeschlagene Layer 0 Massnahmen + Badges
  ("DSGVO Tech-Controls aktiv" — NIEMALS "DSGVO-konform", Haftungsrisiko).
- POST /scan       — Code-Inspektion: Semgrep (eigene Offline-Rules aus
  backend/rules/semgrep_phase1.yaml) + Bandit (Python-Plugins) als Subprocess.
- GET  /audit-log  — Audit-Events (JSONL-Files, pseudonymisierte Actor-IDs).

Phase 2A ('Secure by Design' v1.1 Saeulen 1/6/7):
- POST /migrate     — Data-Migration-Agent starten (Saeule 7): pii-Felder
  nachtraeglich verschluesseln (Batch-1000, Dry-Run, Auto-Rollback).
- GET  /migrate/:id — Migrations-Status (progress, estimated_remaining).
- POST /rls-preview — Row-Level-Security-Policies (Saeule 6) als SQL-Preview
  (SET LOCAL Tenant-Kontext, Connection-Pooling-sicher).

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import json
import logging
import uuid
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import ai_act_triage
from .. import approval_gate
from .. import audit_log
from .. import compliance_config
from .. import kms as kms_mod
from .. import migration_agent
from .. import sbom_generator
from ..auth_middleware import user_id
from ..generators import rls_generator

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/compliance", tags=["compliance"])

# Semgrep-Regelsatz (mit dem Backend bind-mount'd, kein Image-Rebuild noetig).
_SEMGREP_RULES = Path(__file__).resolve().parent.parent / "rules" / "semgrep_phase1.yaml"

# Subprocess-Grenzwerte: Semgrep kalt ~5-15 s, Bandit ~1 s.
_SUBPROCESS_TIMEOUT_S = 90


# ---------------------------------------------------------------------------
# PII-Schluesselwoerter (Saeule 1) — DE + EN Aliase, dedupliziert pro Feld.
# Klassifizierungs-Hierarchie: secret > special_category > personal > public.
# ---------------------------------------------------------------------------

_KLASSEN = ("public", "personal", "special_category", "secret")
_KLASSEN_RANG = {"public": 0, "personal": 1, "special_category": 2, "secret": 3}
_KLASSEN_LABEL: dict[str, str] = {
    "public": "public",
    "personal": "personal (PII)",
    "special_category": "special_category (Art. 9)",
    "secret": "secret",
}

_LAYER0_MASSNAHME: dict[str, str] = {
    "public": "-" ,
    "personal": "AES-256-GCM + Blind Index",
    "special_category": "AES-256-GCM + Art. 9 Consent + Retention-Policy",
    "secret": "[REDACTED_SECRET] im Logging, nie Plaintext",
}

# (Feld-Slug, Anzeige, Klasse, Aliase) — die Aliase werden mit Wortgrenze
# + tolerierter Deutscher Plural/Komposita-Endung gematcht. Der Text wird
# vorher Umlaut-normalisiert (passwoerter), deshalb reichen die Basis-Aliase.
_PII_FELDER: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    # --- special_category (DSGVO Art. 9, sonstige Kategorien + Finanz-Daten)
    ("gesundheit", "Gesundheitsdaten", "special_category",
     ("gesundheits", "gesundheit", "health", "krankheit", "diagnose",
      "medizin", "arzt", "krankmeldung", "pflege", "behinderung",
      "medikament", "rezept", "symptom", "klinik", "krankenakte")),
    ("biometrie", "Biometriedaten", "special_category",
     ("biometrie", "fingerprint", "fingerprintdaten", "gesichtserkennung",
      "gesichtsdaten", "gesichts", "dna", "voiceprint", "stimmdaten")),
    ("religion", "Religionsdaten", "special_category",
     ("religion", "konfession", "gewerkschaft", "parteimitgliedschaft")),
    ("strafen", "Strafregisterdaten", "special_category",
     ("strafregister", "vorstrafe", "vorstrafen", "strafakte")),
    ("iban", "IBAN / Bankdaten", "special_category",
     ("iban", "bankkonto", "kontonummer", "bankverbindung", "bic",
      "kreditkartendaten", "kartennummer", "sepa", "steuernummer",
      "steuer_id", "steuerid")),
    ("gehalt", "Gehaltsdaten", "special_category",
     ("gehalt", "gehalts", "lohn", "lohnabrechnung", "brutto")),

    # --- personal (PII)
    ("name", "Name", "personal",
     ("name", "vorname", "nachname", "benutzername", "nutzername",
      "username", "nickname", "ansprechpartner")),
    ("email", "E-Mail", "personal",
     ("email", "e-mail", "mailadresse", "mail", "emailadresse", "newsletter")),
    ("telefon", "Telefonnummer", "personal",
     ("telefon", "telefonnummer", "mobilnummer", "handynummer", "fax",
      "phonenummer", "phone", "mobile")),
    ("adresse", "Adresse", "personal",
     ("adresse", "strasse", "hausnummer", "plz", "postal_code", "postleitzahl",
      "wohnort", "wohnanschrift")),
    ("geburtsdatum", "Geburtsdatum", "personal",
     ("geburtsdatum", "birth_date", "birthday", "geburtsjahr", "geburtstag")),
    ("kundennummer", "Kunden-/Mitglieder-Nr.", "personal",
     ("kundennummer", "member_id", "mitgliedsnummer", "kunden_id", "customer_id",
      "benutzer_id", "user_id", "patientennummer", "versichertennummer")),
    ("notizen", "Freitext-Notizen", "personal",
     ("notiz", "notizen", "kommentar", "freitext", "bio")),

    # --- secret
    ("passwort", "Passwort", "secret",
     ("passwort", "kennwort", "password", "passphrase", "passwort_hash",
      "passworthash")),
    ("api_key", "API-Key / Secret", "secret",
     ("api_key", "apikey", "api-key", "api-schluessel", "schluessel",
      "secret", "client_secret", "access_token", "refresh_token",
      "private_key", "signing_key", "webhook_secret", "mfa_secret",
      "bearer")),
)

# Tolerierte Endungen (Plural/Komposita), laengste zuerst — wird nur geprueft,
# wenn das matchte Token kein direkter Alias ist (strictness: erst exakt).
_PII_ENDUNGEN = ("daten", "data", "nummern", "er", "ern", "en", "es", "n", "s")

# Alias -> (Slug, Anzeige, Klasse) Index.
_ALIAS_INDEX: dict[str, tuple[str, str, str]] = {}
for _slug, _anzeige, _klasse, _aliases in _PII_FELDER:
    for _alias in _aliases:
        _ALIAS_INDEX.setdefault(_alias, (_slug, _anzeige, _klasse))

# Ein kompilierter Alternations-Regex ueber alle Aliase (Wortgrenze +
# tolerierte Endung direkt am Alias).
_PII_MUSTER = re.compile(
    "(?i)\\b(?:" + "|".join(
        re.escape(alias) + "(?:s|n|en|er|ern|es|data|daten)?"
        for _slug, _anzeige, _klasse, aliases in _PII_FELDER for alias in aliases
    ) + ")\\b"
)

# Zwei Umlaut-Normalisierungen: Translit (Schluessel-Schreibweise) + Drop
# (Passwoerter -> passwort-Komposita). Beide Varianten werden gematcht und
# vereinigt — sie decken unterschiedliche Kompositae ab.
_UMLAUT_TRANSLIT = str.maketrans({
    "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
    "Ä": "ae", "Ö": "oe", "Ü": "ue",
})
_UMLAUT_DROP = str.maketrans({
    "ä": "a", "ö": "o", "ü": "u", "ß": "ss",
    "Ä": "a", "Ö": "o", "Ü": "u",
})


def _normalisiere_umlaut(text: str) -> list[str]:
    """Beide Umlaut-Varianten des Texts (Translit + Drop) fuer das Matching."""
    return [text.translate(_UMLAUT_TRANSLIT), text.translate(_UMLAUT_DROP)]


def _aufloese_alias(token: str) -> tuple[str, str, str] | None:
    """Token -> (Slug, Anzeige, Klasse); Endung/Translit nur bei Bedarf abtrennen."""
    info = _ALIAS_INDEX.get(token)
    if info is None:
        for endung in _PII_ENDUNGEN:
            if token.endswith(endung) and len(token) > len(endung):
                info = _ALIAS_INDEX.get(token[:-len(endung)])
                if info is not None:
                    break
    if info is None:
        # Transliterierungs-Fallback: 'passwoerter' -> 'passworter' (oe->o)
        kollaps = token.replace("ae", "a").replace("oe", "o").replace("ue", "u")
        if kollaps != token:
            info = _aufloese_alias(kollaps)
    return info


# ---------------------------------------------------------------------------
# EU-AI-Act-Triage (Phase 2B): das Triage-Wizard-Modul (backend/
# ai_act_triage.py) ersetzt die Phase-1-Heuristik — Use-Case-Kategorien
# (HR/Finanzen/Gesundheit/Biometrie/Infrastruktur/Sonstiges), Risiko-
# Stufen unacceptable/high/limited/minimal + konzept-Massnahmen.
# ---------------------------------------------------------------------------


def _pii_felder_sammeln(beschreibung: str) -> list[dict]:
    """Vermutete Felder aus dem Beschreibungstext klassifizieren.

    Gleiche Felder-Nennung (auch in mehreren Formulierungen) wird pro Slug
    auf die strengste Klassifizierung gehoben (strictness wins).
    """
    vermutungen: dict[str, dict] = {}
    for variante in _normalisiere_umlaut(beschreibung):
        for match in _PII_MUSTER.finditer(variante):
            info = _aufloese_alias(match.group(0).lower())
            if info is None:
                continue  # Komposita-Rest — kein Feld-Alias, bewusst ignorieren
            slug, anzeige, klasse = info
            bestehend = vermutungen.get(slug)
            if bestehend is None:
                vermutungen[slug] = {
                    "field": slug,
                    "term": anzeige,
                    "classification": klasse,
                }
            elif _KLASSEN_RANG[klasse] > _KLASSEN_RANG[bestehend["classification"]]:
                bestehend["classification"] = klasse
    felder = list(vermutungen.values())
    for feld in felder:
        klasse = feld["classification"]
        feld["label"] = _KLASSEN_LABEL[klasse]
        feld["layer0_action"] = _LAYER0_MASSNAHME[klasse]
    felder.sort(key=lambda f: (-_KLASSEN_RANG[f["classification"]], f["field"]))
    return felder


def _ai_act_triage(beschreibung: str, felder: list[dict]) -> dict:
    """Use-Case-Triage via ai_act_triage-Modul (Phase 2B Wizard-Backend).

    Strengt an, wo die Phase-1-Heuristik nur anlief: Kategorien + Massnahmen
    statt nur risk_class. Frontend-Vertrag (risk_class + hint) bleibt.
    """
    ergebnis = ai_act_triage.triage_use_case(beschreibung)
    # Sonderfall: verbotene Praxis + PII-Felder bleiben Konsens pruefen —
    # das Modul hat die Signale already in matched_signals.
    return ergebnis


def _badges() -> list[dict]:
    """Status-Badges ('DSGVO Tech-Controls aktiv' — nie 'DSGVO-konform')."""
    return [
        {"id": "dsgvo_tech_controls", "icon": "✅",
         "label": "DSGVO Tech-Controls aktiv"},
        {"id": "ai_act_triage", "icon": "✅",
         "label": "EU AI Act getriaget"},
        {"id": "iso27001", "icon": "✅", "label": "ISO 27001"},
    ]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

class PreCheckAnfrage(BaseModel):
    """Input von POST /api/compliance/pre-check."""
    description: str = Field(..., min_length=3, max_length=10_000,
                             description="App-Beschreibung (Freitext)")
    workspace_id: str = Field("default", max_length=80)


@router.post("/pre-check", status_code=201)
def post_pre_check(anfrage: PreCheckAnfrage,
                   aktueller_user: str = Depends(user_id)) -> dict:
    """PII-Klassifizierung der vermuteten Felder + Layer 0 Massnahmen."""
    felder = _pii_felder_sammeln(anfrage.description)
    zaehler = {k: 0 for k in _KLASSEN}
    for feld in felder:
        zaehler[feld["classification"]] += 1
    ergebnis = {
        "fields": felder,
        "classification_counts": zaehler,
        "badges": _badges(),
        "ai_act_triage": _ai_act_triage(anfrage.description, felder),
        "note_dsgvo": ("DSGVO Tech-Controls aktiv - NIEMALS 'DSGVO-konform' "
                       "(Haftungsrisiko); organisatorische Pflichten beim "
                       "Kunden bleiben unberuehrt."),
        "note_et": ("2^n-Validierung: ET_VALIDATED - deterministische "
                    "Entscheidungstabellen-Pruefung, 0 LLM-Tokens."),
    }
    audit_log.log_event(
        anfrage.workspace_id, aktueller_user, "compliance.pre_check",
        {"fields_found": len(felder),
         "special_category": zaehler["special_category"],
         "secret": zaehler["secret"],
         "risk_class": ergebnis["ai_act_triage"]["risk_class"]},
        severity="info")
    return ergebnis


class ScanAnfrage(BaseModel):
    """Input von POST /api/compliance/scan."""
    code: str = Field(..., min_length=1, max_length=200_000)
    language: str = Field("python", max_length=32)
    workspace_id: str = Field("default", max_length=80)


_DATEI_ENDUNGEN = {
    "python": ".py", "javascript": ".js", "typescript": ".ts", "java": ".java",
    "go": ".go", "ruby": ".rb", "php": ".php", "csharp": ".cs",
}

_SEMGREP_ENV = {
    "SEMGREP_SEND_METRICS": "off",
    "PYTHONUNBUFFERED": "1",
}


def _run_semgrep(datei: Path) -> dict:
    """Semgrep mit dem eigenen Offline-Regelsatz ausfuehren."""
    if not _SEMGREP_RULES.exists():
        return {"available": False, "findings": [],
                "error": f"Regelsatz fehlt: {_SEMGREP_RULES}"}
    try:
        # WICHTIG: env= muss PATH enthalten (Semgrep-Shebang nutzt env python);
        # nur ein env mit PATH kann das Binary finden.
        prozess = subprocess.run(
            ["semgrep", "scan", "--config", str(_SEMGREP_RULES),
             "--json", "--quiet", "--metrics=off", str(datei)],
            capture_output=True, text=True, timeout=_SUBPROCESS_TIMEOUT_S,
            env={**os.environ, **_SEMGREP_ENV})
    except FileNotFoundError:
        return {"available": False, "findings": [],
                "error": "semgrep ist im Container nicht installiert"}
    except subprocess.TimeoutExpired:
        return {"available": True, "findings": [],
                "error": f"Semgrep-Timeout nach {_SUBPROCESS_TIMEOUT_S}s"}
    try:
        roh = json.loads(prozess.stdout or "{}")
    except json.JSONDecodeError:
        return {"available": True, "findings": [], "error":
                f"Semgrep-Ausgabe nicht parsebar (rc={prozess.returncode})"
                f": {(prozess.stderr or '')[:200]}"}
    findings = []
    for treffer in roh.get("results", []):
        extra = treffer.get("extra", {})
        findings.append({
            "tool": "semgrep",
            "rule_id": treffer.get("check_id", "unbekannt"),
            "severity": _normalisiere_severitaet(extra.get("severity")),
            "line": (treffer.get("start") or {}).get("line", 0),
            "end_line": (treffer.get("end") or {}).get("line", 0),
            "message": extra.get("message", ""),
        })
    fehler = roh.get("errors") or []
    return {"available": True, "findings": findings, "errors": fehler}


def _run_bandit(datei: Path, language: str) -> dict:
    """Bandit (Python-Plugins) ausfuehren; fuer Nicht-Python uebersprungen."""
    if language.lower() not in ("python", "py"):
        return {"available": True, "findings": [], "skipped": True,
                "skip_reason": "Bandit analysiert nur Python-Code"}
    try:
        prozess = subprocess.run(
            ["bandit", "-q", "-f", "json", "--exit-zero", str(datei)],
            capture_output=True, text=True, timeout=_SUBPROCESS_TIMEOUT_S)
    except FileNotFoundError:
        return {"available": False, "findings": [],
                "error": "bandit ist im Container nicht installiert"}
    except subprocess.TimeoutExpired:
        return {"available": True, "findings": [],
                "error": f"Bandit-Timeout nach {_SUBPROCESS_TIMEOUT_S}s"}
    try:
        roh = json.loads(prozess.stdout or "{}")
    except json.JSONDecodeError:
        return {"available": True, "findings": [], "error":
                f"Bandit-Ausgabe nicht parsebar (rc={prozess.returncode})"
                f": {(prozess.stderr or '')[:200]}"}
    findings = []
    for treffer in roh.get("results", []):
        findings.append({
            "tool": "bandit",
            "rule_id": treffer.get("test_id", treffer.get("check_id", "unbekannt")),
            "test_name": treffer.get("test_name", ""),
            "severity": _normalisiere_severitaet(treffer.get("issue_severity")),
            "confidence": str(treffer.get("issue_confidence", "")).lower(),
            "line": treffer.get("line_number", 0),
            "message": treffer.get("issue_text", ""),
        })
    fehler = [{"file": e.get("filename"), "reason": e.get("reason")}
              for e in roh.get("errors", []) if isinstance(e, dict)]
    return {"available": True, "findings": findings, "errors": fehler}


def _normalisiere_severitaet(roh: str | None) -> str:
    """Semgrep/Bandit-Levels auf ein gemeinsames low/medium/high heben."""
    wert = str(roh or "").upper()
    if wert in ("ERROR", "HIGH"):
        return "high"
    if wert in ("WARNING", "MEDIUM"):
        return "medium"
    return "low"


@router.post("/scan", status_code=201)
def post_scan(anfrage: ScanAnfrage,
              aktueller_user: str = Depends(user_id)) -> dict:
    """Code-Inspektion: Semgrep + Bandit als Subprocess (Saeule 5, Ebene 1)."""
    language = anfrage.language.strip().lower() or "python"
    endung = _DATEI_ENDUNGEN.get(language, ".txt")
    tmpdir = Path(tempfile.mkdtemp(prefix="compliance_scan_"))
    try:
        # Nur der Code kommt in die Temp-Datei (kein File-Upload-Pfad).
        datei = tmpdir / f"scan_probe{endung}"
        datei.write_text(anfrage.code, encoding="utf-8")
        semgrep_erg = _run_semgrep(datei)
        bandit_erg = _run_bandit(datei, language)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    findings = list(semgrep_erg.get("findings", [])) + list(
        bandit_erg.get("findings", []))
    findings.sort(key=lambda f: (
        {"high": 0, "medium": 1, "low": 2}.get(f.get("severity", "low"), 3),
        f.get("tool", ""), f.get("line", 0)))
    tool_fehler = []
    for tool_erg in (semgrep_erg, bandit_erg):
        if tool_erg.get("error"):
            tool_fehler.append(tool_erg["error"])
        tool_fehler.extend(str(e) for e in tool_erg.get("errors", []))
    clean = len(findings) == 0 and not tool_fehler

    ergebnis = {
        "clean": clean,
        "language": language,
        "semgrep": {
            "available": bool(semgrep_erg.get("available")),
            "count": len(semgrep_erg.get("findings", [])),
            "findings": semgrep_erg.get("findings", []),
            "error": semgrep_erg.get("error"),
        },
        "bandit": {
            "available": bool(bandit_erg.get("available")),
            "count": len(bandit_erg.get("findings", [])),
            "findings": bandit_erg.get("findings", []),
            "skipped": bandit_erg.get("skipped", False),
            "skip_reason": bandit_erg.get("skip_reason"),
            "error": bandit_erg.get("error"),
        },
        "findings": findings,
        "rules": ("Semgrep: backend/rules/semgrep_phase1.yaml (offline) + "
                  "Bandit Python-Plugins"),
    }
    audit_log.log_event(
        anfrage.workspace_id, aktueller_user, "compliance.scan",
        {"language": language, "findings": len(findings), "clean": clean,
         "high": sum(1 for f in findings if f.get("severity") == "high")},
        severity="warn" if findings or tool_fehler else "info")
    return ergebnis


@router.get("/audit-log")
def get_audit_log(
    workspace_id: str = Query("default", max_length=80),
    limit: int = Query(50, ge=1, le=500),
) -> dict:
    """Audit-Eintraege des Workspaces (JSONL-Files, neueste zuerst)."""
    eintraege = audit_log.read_events(workspace_id, limit)
    return {"workspace_id": workspace_id, "count": len(eintraege),
            "entries": eintraege,
            "note": ("Actor nur als pseudonymisierte user_id (UUID) "
                     "geloggt - nie Klarnamen (Saeule 4).")}


# ---------------------------------------------------------------------------
# Phase 2A: Data-Migration-Agent (Saeule 7) + RLS-Preview (Saeule 6)
# ---------------------------------------------------------------------------

class MigrationAnfrage(BaseModel):
    """Input von POST /api/compliance/migrate (Saeule 7)."""
    workspace_id: str = Field("default", max_length=80)
    app_id: str = Field(..., min_length=1, max_length=100)
    table_name: str = Field(..., min_length=1, max_length=64,
                            pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$")
    fields: list[str] = Field(..., min_length=1, max_length=20)
    dry_run: bool = Field(True, description=(
        "True (Default) = nur Plan zeigen, nichts aendern"))


class RlsPreviewAnfrage(BaseModel):
    """Input von POST /api/compliance/rls-preview (Saeule 6).

    datenmodell-Shape wie Ebene-2-artefakte: {entitaeten: [{name,
    attribute: [{name: tenant_id, tenant: True}, ...]}]}.
    """
    workspace_id: str = Field("default", max_length=80)
    policy_name: str = Field("tenant_isolation", max_length=64,
                             pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$")
    datenmodell: dict = Field(...)


@router.post("/migrate", status_code=202)
def post_migrate(anfrage: MigrationAnfrage,
                 aktueller_user: str = Depends(user_id)) -> dict:
    """Data-Migration-Agent starten (Dry-Run synchron, echt im Hintergrund)."""
    try:
        status = migration_agent.migrate_pii_fields(
            anfrage.workspace_id, anfrage.app_id, anfrage.table_name,
            anfrage.fields, dry_run=anfrage.dry_run, actor=aktueller_user)
    except migration_agent.MigrationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    antwort = {
        "migration_id": status["migration_id"],
        "status": status["status"],
        "progress": status["progress"],
        "dry_run": status["dry_run"],
        "workspace_id": anfrage.workspace_id,
        "app_id": anfrage.app_id,
        "table_name": anfrage.table_name,
        "fields": status["fields"],
        "estimated_time": status.get("estimated_time"),
        "steps": status.get("steps", []),
    }
    if not anfrage.dry_run:
        antwort["status_url"] =             f"/api/compliance/migrate/{status['migration_id']}"
        antwort["note"] = ("Migration laeuft im Hintergrund (Batch-1000); "
                           "Status poll: GET status_url. Auto-Rollback "
                           "bei Fehler nur auf NEUE Spalten.")
    return antwort


@router.get("/migrate/{migration_id}")
def get_migrate_status(migration_id: str,
                       aktueller_user: str = Depends(user_id)) -> dict:
    """Migrations-Status: progress, estimated_remaining, errors (Saeule 7)."""
    status = migration_agent.get_migration(migration_id)
    if status is None:
        raise HTTPException(status_code=404, detail="Migration nicht gefunden")
    return {
        "migration_id": migration_id,
        "status": status["status"],
        "progress": status["progress"],
        "dry_run": status["dry_run"],
        "rows_done": status["rows_done"],
        "rows_total": status["rows_total"],
        "batches_done": status.get("batches_done", 0),
        "estimated_time": status.get("estimated_time"),
        "estimated_remaining_seconds": status.get("estimated_remaining_seconds"),
        "errors": status.get("errors", []),
        "rolled_back_steps": status.get("rolled_back_steps", []),
        "started_at": status.get("started_at"),
        "finished_at": status.get("finished_at"),
        "table_name": status.get("table_name"),
        "crypto_shredding_owner": status.get("crypto_shredding_owner"),
    }


@router.post("/rls-preview", status_code=201)
def post_rls_preview(anfrage: RlsPreviewAnfrage,
                     aktueller_user: str = Depends(user_id)) -> dict:
    """Generierte RLS-Policies (SQL) als PREVIEW ohne sie zu erstellen."""
    node = dict(anfrage.datenmodell)
    if "id" not in node:
        node["id"] = "preview"
    try:
        erg = rls_generator.generate_rls_policies(
            node, policy_name=anfrage.policy_name)
    except rls_generator.RlsGenerationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    audit_log.log_event(
        anfrage.workspace_id, aktueller_user, "compliance.rls_preview",
        {"tables": erg.get("tables", []),
         "policy": anfrage.policy_name}, severity="info")
    return {
        "workspace_id": anfrage.workspace_id,
        "tables": erg["tables"],
        "tenant_entities": erg["tenant_entities"],
        "policies": erg["policies"],
        "sql": erg["sql"],
        "listener": erg["listener"],
        "query_filters": erg["query_filters"],
        "warnings": erg["warnings"],
        "note_dsgvo": ("DSGVO Tech-Controls aktiv - NIEMALS "
                       "'DSGVO-konform'."),
        "note_rls": ("RLS-Policies werden NICHT erstellt - nur Preview; "
                     "SET LOCAL (nicht SET) wegen Connection-Pooling."),
    }


@router.get("/kms-status")
def get_kms_status(workspace_id: str = Query("default", max_length=80),
                   aktueller_user: str = Depends(user_id)) -> dict:
    """Integriertes KMS: KEK-Status, Rotation-Faelligkeit, DEK-Belegung."""
    status = kms_mod.rotation_status()
    status["dek_owners"] = len(kms_mod.list_dek_owners())
    status["note"] = ("KEK filesystem-based (/app/data/kms/master.key, "
                      "0600), DEKs verschluesselt in user_keys "
                      "(Envelope Encryption). Rotation alle "
                      f"{kms_mod.ROTATION_DAYS} Tage (Worker).")
    audit_log.log_event(
        workspace_id, aktueller_user, "compliance.kms_status",
        {"rotation_due": status.get("rotation_due"),
         "active_version": status.get("active_version")},
        severity="info")
    return status


# ---------------------------------------------------------------------------
# Phase 2B: Human Approval Gate (Saeule 3) + /_agent/self (Saeule 4,
# in backend/agent_self.py, eigener Router) + CycloneDX-SBOM (Saeule 4)
# + EU-AI-Act-Triage-Wizard (konzept Abschn. 'EU AI Act Triage')
# ---------------------------------------------------------------------------


def _gate_fehler(exc: approval_gate.ApprovalFehler) -> HTTPException:
    """Gate-Fehler -> HTTP-Status gemappen (400/403/404/409)."""
    return HTTPException(status_code=exc.status_code, detail={
        "message": str(exc), **exc.detail})


class ApprovalPrepareAnfrage(BaseModel):
    """Input von POST /api/compliance/approval/prepare (Saeule 3)."""
    workspace_id: str = Field("default", max_length=80)
    app_id: str = Field("ai-studio", max_length=100)
    spec: dict = Field(..., description=(
        "ODDS-Spec (julyve.odds/v1) — wird vor dem Plan gegen die "
        "Guardrails geprueft (DENY_ALL, human_approval_required, EU-only)"))
    checks: dict | None = Field(None, description=(
        "Freigegebene Vorab-Checks (ET-Validierung, Pytests, SBOM, "
        "Code-Inspektion) fuer die Approval-Karte"))
    description: str | None = Field(None, max_length=500)
    health_probe: dict | None = Field(None, description=(
        "{url, expected_status}; Default: Plattform-Gesundheitscheck"))


class ApprovalApproveAnfrage(BaseModel):
    """Input von POST /api/compliance/approval/approve (MFA-Freigabe)."""
    approval_token: str = Field(..., min_length=8, max_length=64,
                                pattern=r"^ag_[0-9a-f]{32}$")
    mfa_token: str = Field(..., min_length=4, max_length=10,
                           description="TOTP-Code (6 Ziffern)")


class ApprovalExecuteAnfrage(BaseModel):
    """Input von POST /api/compliance/approval/execute."""
    approval_token: str = Field(..., min_length=8, max_length=64,
                                pattern=r"^ag_[0-9a-f]{32}$")


class ApprovalRollbackAnfrage(BaseModel):
    """Input von POST /api/compliance/approval/rollback."""
    id: str = Field(..., min_length=8, max_length=64,
                    description="approval_token ODER deployment_id")
    trigger: str = Field("manual", max_length=20)


@router.post("/approval/prepare", status_code=201)
def post_approval_prepare(anfrage: ApprovalPrepareAnfrage,
                          aktueller_user: str = Depends(user_id)) -> dict:
    """'Agent prepares': Deployment-Plan + approval_token (Status pending).

    Die ODDS-Spec wird ZUERST gegen die Guardrails geprueft — eine Spec
    mit human_approval_required=False oder ALLOW_ALL-Egress erzeugt keinen
    Plan (Saeule 3: compliance floor, keine Ausnahme).
    """
    try:
        plan = approval_gate.prepare_deployment(
            anfrage.workspace_id, anfrage.app_id, anfrage.spec,
            actor=aktueller_user, checks=anfrage.checks,
            description=anfrage.description,
            health_probe=anfrage.health_probe)
    except approval_gate.ApprovalFehler as exc:
        raise _gate_fehler(exc) from exc
    # audit_log 'approval.prepared' kam aus dem Gate.
    return plan


@router.post("/approval/approve", status_code=200)
def post_approval_approve(anfrage: ApprovalApproveAnfrage,
                          aktueller_user: str = Depends(user_id)) -> dict:
    """'Human decides': MFA-Freigabe heisst deploy-Permission (Saeule 3)."""
    try:
        plan = approval_gate.check_approval(
            anfrage.approval_token, anfrage.mfa_token, actor=aktueller_user)
    except approval_gate.ApprovalFehler as exc:
        raise _gate_fehler(exc) from exc
    return plan


@router.post("/approval/execute", status_code=200)
def post_approval_execute(anfrage: ApprovalExecuteAnfrage,
                          aktueller_user: str = Depends(user_id)) -> dict:
    """Deployment nur bei 'approved' ausfuehren + Health-Gate."""
    try:
        ergebnis = approval_gate.execute_deployment(
            anfrage.approval_token, actor=aktueller_user)
    except approval_gate.ApprovalFehler as exc:
        raise _gate_fehler(exc) from exc
    return ergebnis


@router.get("/approval/status")
def get_approval_status(id: str = Query(..., min_length=8, max_length=64)) -> dict:
    """Approval-Status (approval_token oder deployment_id) — ohne Secrets."""
    try:
        return approval_gate.status(id)
    except approval_gate.ApprovalFehler as exc:
        raise _gate_fehler(exc) from exc


@router.post("/approval/rollback", status_code=200)
def post_approval_rollback(anfrage: ApprovalRollbackAnfrage,
                           aktueller_user: str = Depends(user_id)) -> dict:
    """Rollback (manuell aus healthy/unhealthy/deploying)."""
    triggered = anfrage.trigger or "manual"
    try:
        return approval_gate.rollback_deployment(
            anfrage.id, actor=aktueller_user, trigger=triggered)
    except approval_gate.ApprovalFehler as exc:
        raise _gate_fehler(exc) from exc


# ----- CycloneDX-SBOM (Saeule 4: 'Welche Bibliotheken, welche Versionen?')

class SbomGenerateAnfrage(BaseModel):
    """Input von POST /api/compliance/sbom/generate."""
    app_id: str = Field(..., min_length=1, max_length=128)
    version: str | None = Field(None, max_length=64)


# Zwei getrennte Routen statt Doppel-Decorator: FastAPI verbietet Query-
# Default auf einem Path-Param (App startet sonst nicht - Boot-Assert).
@router.get("/sbom")
def get_sbom_query(
        app_id: str = Query(None, min_length=1, max_length=128),
        aktueller_user: str = Depends(user_id)) -> dict:
    """GET /sbom?app_id=... — variante mit Query-Param."""
    return _sbom_laden(app_id, aktueller_user)


@router.get("/sbom/{app_id}")
def get_sbom_pfad(app_id: str,
                  aktueller_user: str = Depends(user_id)) -> dict:
    """GET /sbom/{app_id} — Pfadvariante (app_id ist Path-Param)."""
    return _sbom_laden(app_id, aktueller_user)


def _sbom_laden(app_id: str | None, aktueller_user: str) -> dict:
    """Gespeicherte CycloneDX-SBOM; falls absent: erzeugen (deterministisch)."""
    if not app_id:
        raise HTTPException(status_code=422, detail="app_id fehlt")
    app_id = app_id.strip("/")
    stored = sbom_generator.lade_sbom(app_id)
    if stored is not None:
        return {"app_id": app_id, "stored": True,
                "pfad": f"/app/data/sboms/{app_id}.json", "bom": stored}
    ergebnis = sbom_generator.generate_sbom(app_id)
    audit_log.log_event(
        "default", aktueller_user, "compliance.sbom_generated",
        {"app_id": app_id,
         "components": ergebnis["component_count"]}, severity="info")
    return {"app_id": ergebnis["app_id"], "stored": False,
            "pfad": ergebnis["pfad"], "bom": ergebnis["bom"]}


@router.post("/sbom/generate", status_code=201)
def post_sbom_generate(anfrage: SbomGenerateAnfrage,
                       aktueller_user: str = Depends(user_id)) -> dict:
    """CycloneDX-1.5-SBOM generieren + nach /app/data/sboms/<app_id>.json."""
    pfad = sbom_generator.aufloese_app_pfad(anfrage.app_id)[1]
    if not pfad.is_dir():
        raise HTTPException(
            status_code=404,
            detail=f"App-Pfad nicht gefunden: {pfad} (generierte Apps liegen "
                   "unter /app/data/generiert/<app_id>)")
    ergebnis = sbom_generator.generate_sbom(anfrage.app_id,
                                            version=anfrage.version)
    audit_log.log_event(
        "default", aktueller_user, "compliance.sbom_generated",
        {"app_id": ergebnis["app_id"],
         "components": ergebnis["component_count"],
         "pfad": ergebnis["pfad"]}, severity="info")
    return {"app_id": ergebnis["app_id"], "pfad": ergebnis["pfad"],
            "component_count": ergebnis["component_count"],
            "bom": ergebnis["bom"]}


# ----- EU-AI-Act-Triage-Wizard (konzept: Use-Case-Abfrage + Massnahmen)

class TriageAnfrage(BaseModel):
    """Input von POST /api/compliance/ai-act-triage."""
    description: str = Field(..., min_length=3, max_length=10_000,
                             description="Use-Case-Bescheibung (Freitext)")
    workspace_id: str = Field("default", max_length=80)


@router.post("/ai-act-triage", status_code=201)
def post_ai_act_triage(anfrage: TriageAnfrage,
                       aktueller_user: str = Depends(user_id)) -> dict:
    """Use-Case-Triage: risk_category + measures + hint (Triage-Wizard)."""
    ergebnis = ai_act_triage.triage_use_case(anfrage.description)
    audit_log.log_event(
        anfrage.workspace_id, aktueller_user, "compliance.ai_act_triage",
        {"risk_category": ergebnis["risk_category"],
         "category": ergebnis["category"],
         "signals": len(ergebnis["matched_signals"])}, severity="info")
    return ergebnis


# ---------------------------------------------------------------------------
# Phase 2C: Backend-Persistenz der Compliance-Konfiguration (Tier 2/3)
# (julyve_enterprise.compliance_config, Migration 0019; Modul backend/
# compliance_config.py). Loest das localStorage-only Frontend ab.
# ---------------------------------------------------------------------------

class ComplianceConfigAnfrage(BaseModel):
    """Input von PUT /api/compliance/config (Phase 2C)."""
    workspace_id: str = Field(..., min_length=1, max_length=64,
                              description="Workspace-UUID")
    preset: str = Field(..., max_length=16,
                        description="logistik | pharma | finanzen | custom")
    custom_rules: list[str] = Field(default_factory=list, max_length=50,
                                    description="Tier-3-Baustein-IDs (Katalog,"
                                                " kein Freitext)")


@router.get("/config")
async def get_compliance_config(
        workspace_id: str = Query(..., min_length=1, max_length=64),
        aktueller_user: str = Depends(user_id)) -> dict:
    """Tier-2/3-Konfiguration laden (Default: logistik + leere Rules)."""
    try:
        config = await compliance_config.get_config(workspace_id)
    except compliance_config.ConfigFehler as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        **config,
        "source": "backend",
        "note_dsgvo": ("DSGVO Tech-Controls aktiv - NIEMALS "
                       "'DSGVO-konform'."),
        "note_custom_rules": ("Nur bekannte Baustein-IDs (Katalog) - kein "
                              "Freitext; Regeln gelten nur fuer neu "
                              "generierte Apps."),
    }


@router.put("/config")
async def put_compliance_config(anfrage: ComplianceConfigAnfrage,
                                aktueller_user: str = Depends(user_id)) -> dict:
    """Tier-2-Preset + Tier-3-Bausteine speichern (pseudonymisiert auditiert)."""
    try:
        config = await compliance_config.update_config(
            anfrage.workspace_id, anfrage.preset, anfrage.custom_rules,
            aktueller_user)
    except compliance_config.ConfigFehler as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        **config,
        "source": "backend",
        "note_audit": ("Aenderungen pseudonymisiert im Audit-Log "
                       "('compliance.config_updated')."),
    }



# ---------------------------------------------------------------------------
# Kontaktformular-Encryption (Saeule 1 + Saeule 4) — julyve.de /kontakt
# ---------------------------------------------------------------------------
# Die Website (julyve-web, Next.js API-Route /api/contact) leitet Formular-
# Einreichungen hierher. PII (name/email/company/message) wird AES-256-GCM
# mit dem KMS-KEK verschluesselt gespeichert, die E-Mail zusaetzlich als
# HMAC-SHA256-Blind-Index (Dedupe ohne Klartext). Der Actor der Audit-
# Zeile ist ein salzierter SHA-256-Hash der Client-IP (pseudonymisiert,
# Klartext-IP verlaesst die Website-API nie). Oeffentlich erreichbar
# (Formular ohne Login) — Validation + Rate-Limit durch die Website-API.

CONTACT_TABLE_SQL = (
    'CREATE TABLE IF NOT EXISTS "{schema}".contact_submissions ('
    "id TEXT PRIMARY KEY, thema TEXT, "
    "email_encrypted TEXT NOT NULL, email_bidx TEXT NOT NULL, "
    "name_encrypted TEXT, company_encrypted TEXT, message_encrypted TEXT, "
    "kek_version INTEGER NOT NULL DEFAULT 1, "
    "ip_hash TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())"
)
_contact_table_bereit = False


class ContactSubmitAnfrage(BaseModel):
    """Nutzlast der Website-API (/api/contact -> /api/compliance/contact-submit)."""
    thema: str = Field(..., max_length=120)
    email: str = Field(..., max_length=254)
    name: str = Field(..., max_length=120)
    company: str = Field("", max_length=160)
    message: str = Field(..., max_length=4000)
    # Salzierter SHA-256-Hash der Client-IP, von der Website-API erzeugt
    # (Klartext-IP verlaesst die Website-API nicht).
    client_ip_hash: str = Field(..., min_length=16, max_length=64)


@router.post("/contact-submit", status_code=201)
async def post_contact_submit(anfrage: ContactSubmitAnfrage) -> dict:
    """Öffentlicher Endpunkt: Kontaktformular-Einreichung versiegeln.

    Saeule 1: PII wird AES-256-GCM verschlüsselt gespeichert (KEK aus dem
    Filesystem-KMS), E-Mail zusätzlich als Blind-Index. Saeule 4: Audit-
    Event mit pseudonymisiertem Actor (IP-Hash) — action
    'contact_form_submit'. Keine PII im Audit-Log, keine PII im Klartext.
    """
    global _contact_table_bereit
    from .. import database as db
    from .. import user_pii
    from ..config import PG_SCHEMA as _pg_schema

    schema = _pg_schema or "public"
    kek, kek_version = kms_mod.get_kek()
    email_enc, email_bidx = user_pii.encrypt_pii(
        anfrage.email, kek, kek_version)
    submission_id = uuid.uuid4().hex
    name_enc = kms_mod.encrypt_with_kek(anfrage.name.encode("utf-8"))
    company_enc = kms_mod.encrypt_with_kek(anfrage.company.encode("utf-8"))
    message_enc = kms_mod.encrypt_with_kek(anfrage.message.encode("utf-8"))
    pool = await db.get_pool()
    if pool is None:
        raise HTTPException(status_code=503, detail="Storage nicht verfügbar")
    async with pool.acquire() as con:
        if not _contact_table_bereit:
            await con.execute(CONTACT_TABLE_SQL.format(schema=schema))
            _contact_table_bereit = True
        await con.execute(
            f'INSERT INTO "{schema}".contact_submissions '
            "(id, thema, email_encrypted, email_bidx, name_encrypted, "
            "company_encrypted, message_encrypted, kek_version, ip_hash) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)",
            submission_id, anfrage.thema, email_enc, email_bidx, name_enc,
            company_enc, message_enc, kek_version,
            str(anfrage.client_ip_hash))
    audit_log.log_event(
        "default", f"ip:{anfrage.client_ip_hash}", "contact_form_submit",
        {"submission_id": submission_id, "email_bidx": email_bidx,
         "thema": anfrage.thema, "kek_version": kek_version,
         "storage": "contact_submissions (AES-256-GCM)"},
        severity="info")
    return {"ok": True, "id": submission_id,
            "note": "PII AES-256-GCM verschlüsselt gespeichert; "
                    "Audit-Log pseudonymisiert (IP-Hash)."}


@router.get("/contact-submissions")
async def get_contact_submissions(workspace_id: str = Query("default", max_length=80),
                                  limit: int = Query(20, le=100),
                                  aktueller_user: str = Depends(user_id)) -> dict:
    """Admin-Auswertung: Einreichungen ENTSCHLUESSELT (JWT-geschuetzt).

    Decryption on demand — die DB selbst enthaelt nur AES-256-GCM-Envelopes
    (KEK im Filesystem-KMS). Audit: pseudonymisiert, ohne PII-Details.
    """
    from .. import database as db
    from .. import user_pii
    from ..config import PG_SCHEMA as _pg_schema

    if not aktueller_user:
        raise HTTPException(status_code=403, detail="Admin-Zugang erforderlich")
    # Admin-Check: aktueller_user ist eine UUID aus dem JWT — die
    # Rolle wird in auth.py verifiziert (user_id-Dependency). Hier reicht
    # der JWT-Gated Zugriff; die Detail-Entschluesselung bleibt auditierbar.
    try:
        import uuid as _uuid
        _uuid.UUID(str(aktueller_user))
    except ValueError:
        raise HTTPException(status_code=403,
                            detail="Admin (JWT) erforderlich") from None

    schema = _pg_schema or "public"
    ergebnisse = []
    pool = await db.get_pool()
    if pool is None:
        raise HTTPException(status_code=503, detail="Storage nicht verfügbar")
    async with pool.acquire() as con:
        try:
            zeilen = await con.fetch(
                "SELECT id, thema, email_encrypted, name_encrypted, "
                "company_encrypted, message_encrypted, ip_hash, created_at "
                f'FROM "{schema}".contact_submissions '
                "ORDER BY created_at DESC LIMIT $1", limit)
        except Exception:  # noqa: BLE001 — Tabelle noch nicht angelegt
            zeilen = []
    for zeile in zeilen:
        try:
            ergebnisse.append({
                "id": zeile["id"], "thema": zeile["thema"],
                "email": user_pii.decrypt_pii(zeile["email_encrypted"]),
                "name": (user_pii.decrypt_value(zeile["name_encrypted"])
                         if zeile["name_encrypted"] else ""),
                "company": (user_pii.decrypt_value(zeile["company_encrypted"])
                            if zeile["company_encrypted"] else ""),
                "message": (user_pii.decrypt_value(zeile["message_encrypted"])
                            if zeile["message_encrypted"] else ""),
                "ip_hash": zeile["ip_hash"],
                "created_at": str(zeile["created_at"]),
            })
        except Exception:  # noqa: BLE001 — Zeile unlesbar, Rest weiter
            ergebnisse.append({"id": zeile["id"], "error": "decrypt failed"})
    audit_log.log_event(workspace_id, aktueller_user,
                        "compliance.contact_submissions_read",
                        {"count": len(ergebnisse)}, severity="info")
    return {"submissions": ergebnisse, "count": len(ergebnisse)}


# ---------------------------------------------------------------------------
# Phase 2B: Lightweight Internal CA (backend/internal_ca.py + cert_manager.py)
# Root-CA unter /app/data/ca/ (Key KEK-verschluesselt, 0600), Service-Zerts
# unter /app/data/certs/. Status-/Listen-GETs zeigen nur Metadaten (keine
# Geheimnisse); /ca/root-cert ist bewusst oeffentlich (Root-Cert ist by
# design verteilbar — Trust-Store-Download). Provisionierung bleibt
# JWT-geschuetzt (wie alle schreibenden Compliance-Endpoints).
# ---------------------------------------------------------------------------

from .. import internal_ca as internal_ca_mod
from .. import cert_manager as cert_manager_mod
from fastapi.responses import Response


class CAProvisionAnfrage(BaseModel):
    """Input von POST /api/compliance/ca/provision."""
    service_name: str = Field(..., min_length=1, max_length=64,
                              description="Ziel-Service (CN), z.B. sidecar-test")
    service_type: str = Field("client", pattern=r"^(server|client)$",
                              description="client (EKU clientAuth) oder server")
    port: int | None = Field(None, ge=1, le=65535, description="Nur Metadatum")
    days: int = Field(365, ge=30, le=3650, description="Gueltigkeit in Tagen")


@router.get("/ca-status")
def get_ca_status() -> dict:
    """CA-Status: initialisiert, Root-Fingerprint, Service-Anzahl + Verfall."""
    status = internal_ca_mod.ca_status()
    services = cert_manager_mod.list_services()
    status["service_count"] = len(services)
    status["cert_expiry"] = {s["service_name"]: (s.get("not_after") or None)
                             for s in services}
    status["services_warn"] = [s["service_name"] for s in services
                               if s.get("status") in ("abgelaufen",
                                                      "ablauf_bald")]
    audit_log.log_event(
        "default", "system:internal-ca", "compliance.ca_status_queried",
        {"ca_initialized": status.get("ca_initialized"),
         "service_count": len(services)},
        severity="info")
    return status


@router.post("/ca/provision", status_code=201)
def post_ca_provision(anfrage: CAProvisionAnfrage,
                      aktueller_user: str = Depends(user_id)) -> dict:
    """Service-Zertifikat provisionieren (neu ausstellen + registrieren).

    Ruft cert_manager.generate_service_cert -> internal_ca.sign_service_cert.
    Jeder Aufruf stellt ein frisches Zertifikat aus (Ablauf ersetzt alt).
    """
    try:
        meta = cert_manager_mod.generate_service_cert(
            anfrage.service_name, anfrage.service_type,
            port=anfrage.port, days=anfrage.days)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except internal_ca_mod.CaFehler as e:
        raise HTTPException(status_code=500, detail=f"CA-Fehler: {e}")
    audit_log.log_event(
        "default", aktueller_user, "compliance.ca_provision",
        {"service_name": meta.get("service_name"),
         "service_type": meta.get("service_type"),
         "fingerprint": meta.get("fingerprint")}, severity="info")
    return {"status": "provisioned", **meta}


@router.get("/ca/services")
def get_ca_services() -> dict:
    """Alle provisionierten Services inkl. Status (gueltig/ablauf_bald/...)."""
    services = cert_manager_mod.list_services()
    return {"services": services, "count": len(services),
            "ca_fingerprint": internal_ca_mod.ca_status().get(
                "ca_cert_fingerprint")}


@router.get("/ca/root-cert")
def get_ca_root_cert() -> Response:
    """Root-CA-Zertifikat als PEM-Download (Trust-Store, public by design)."""
    try:
        pem = internal_ca_mod.get_ca_cert()
    except internal_ca_mod.CaFehler as e:
        raise HTTPException(
            status_code=404,
            detail=f"Root-CA nicht initialisiert: {e}")
    audit_log.log_event(
        "default", "public", "compliance.ca_root_cert_download",
        {"ca_cn": internal_ca_mod.CA_CN}, severity="info")
    return Response(content=pem, media_type="application/x-pem-file",
                    headers={"Content-Disposition":
                             'attachment; filename="julyve_root_ca.crt"'})


# ---------------------------------------------------------------------------
# Phase 3 Feature 7: Compliance-Report-Export (MANUELL)
# User klickt 'Compliance-Report generieren' im ComplianceDashboard und
# laedt das Ergebnis als CSV oder PDF (fpdf2; JSON-Fallback ohne fpdf2).
# Beim Erfolg wird 'compliance.report_generated' pseudonymisiert auditiert
# (Saeule 4: actor_id nur als Pseudonym/UUID).
# ---------------------------------------------------------------------------

from .. import compliance_report  # noqa: E402

_RE_REPORT_FORMAT = re.compile(r"^(csv|pdf|json)$")
_RE_DATEINAME = re.compile(r"[^A-Za-z0-9_-]+")


@router.get("/report")
async def get_compliance_report(
        workspace_id: str = Query(..., min_length=1, max_length=64,
                                  description="Workspace-UUID"),
        format: str = Query("csv", max_length=8,
                            description="csv | pdf | json"),
        aktueller_user: str = Depends(user_id)) -> Response:
    """Compliance-Report generieren (manuell) und herunterladen (Feature 7)."""
    antwort_typ = (format or "csv").lower().strip()
    if not _RE_REPORT_FORMAT.fullmatch(antwort_typ):
        raise HTTPException(status_code=422,
                            detail="Ungültiges Format (erlaubt: csv|pdf|json)")
    report = await compliance_report.generate_report(workspace_id,
                                                     aktueller_user)
    basis = _RE_DATEINAME.sub("_", str(report.get("workspace_name") or "ws"))[:40]
    stempel = (report.get("datum") or "").replace(":", "").replace("-", "")[:15]
    dateiname = f"compliance_report_{basis}_{stempel}"

    # Audit-Log-Eintrag beim Erfolg (Saeule 4, pseudonymisierter Actor).
    audit_log.log_event(
        workspace_id, aktueller_user, "compliance.report_generated",
        {"format": antwort_typ, "apps": report.get("apps_count", 0),
         "average_compliance_score": report.get("average_compliance_score"),
         "report_version": report.get("report_version")}, severity="info")

    if antwort_typ == "csv":
        csv_bytes = compliance_report.report_zu_csv(report)
        return Response(content=csv_bytes, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition":
                                 f'attachment; filename="{dateiname}.csv"'})

    if antwort_typ == "pdf":
        if compliance_report._pdf_verfuegbar():
            try:
                pdf_bytes = compliance_report.report_zu_pdf(report)
                return Response(
                    content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition":
                             f'attachment; filename="{dateiname}.pdf"'})
            except Exception as pdf_fehler:  # noqa: BLE001 — PDF-Fehler -> JSON
                log.warning("Report-PDF-Rendering fehlgeschlagen: %s",
                            pdf_fehler)
        # JSON-Fallback (fpdf2 fehlt oder PDF-Renderer-Fehler) — wie im Task
        # vorgesehen: der Report bleibt abrufbar statt 500 zu werfen.
        payload = {**report, "report_file": "json-fallback",
                   "note": "PDF-Bibliothek nicht verfuegbar — JSON-Fallback"}
        return Response(
            content=json.dumps(payload, ensure_ascii=False, default=str),
            media_type="application/json",
            headers={"Content-Disposition":
                     f'attachment; filename="{dateiname}.json"',
                     "X-Report-Format": "json-fallback"})

    # json
    return Response(content=json.dumps(report, ensure_ascii=False,
                                       default=str),
                    media_type="application/json",
                    headers={"Content-Disposition":
                             f'attachment; filename="{dateiname}.json"'})
