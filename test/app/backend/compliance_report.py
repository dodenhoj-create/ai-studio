# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Compliance-Report (Phase 3, Feature 7: 'Compliance-Report-Export', manuell).

User klickt 'Compliance-Report generieren' im ComplianceDashboard; der
Router (routers/compliance.py GET /api/compliance/report) ruft
generate_report(workspace_id) und rendert das Ergebnis als CSV oder PDF
(fpdf2; fallback JSON wenn fpdf2 fehlt). Der Report ist MANUELL — kein
Scheduler, kein automatischer Mail-Versand.

Datensammlung von allen Compliance-Modulen (konzept 'Secure by Design'
v1.1, Phase 3 Feature 7):
- KMS-Status            -> kms.rotation_status() (+ DEK-Owner-Count)
- CA-Status             -> internal_ca.ca_status() + cert_manager.list_services()
- Audit-Log             -> audit_log.read_events() (pseudonymisierte Actors)
- SBOM                  -> sbom_generator.lade_sbom / generate_sbom (pro generierter App)
- PII-Klassifizierung   -> compliance_config.get_config + pii_classification-Spalte
- ET-Validierung        -> et_validator.validate_et (2^n-Pruefung der ET-Daten)
- AI-Act-Triage         -> ai_act_triage.triage_use_case (Apps ohne Risiko-Eintrag)
- Code-Inspektion       -> routers.compliance Semgrep/Bandit (best-effort, gedeckelt)

Compliance-Score pro App (0-100, Start 100, Abzuege dokumentiert):
-15 keine SBOM | -10 PII-Datenmodell und KEK nicht initialisiert |
-10/5 je high/medium-Low-Codebefund (max -30) | -10 AI-Act unclassified
bei unacceptable/high-Triage.

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from . import ai_act_triage
from . import audit_log
from . import cert_manager
from . import compliance_config
from . import database
from . import et_validator
from . import internal_ca
from . import kms as kms_mod
from . import sbom_generator

log = logging.getLogger(__name__)

REPORT_VERSION = "1.0"

_MAX_APPS = 500
_MAX_AUDIT = 50
# Code-Inspektion: gedeckelt (Semgrep kalt ~5-15 s je Probe).
_MAX_SCAN_APPS = 3
_SCAN_TIMEOUT_S = 45

_GENERIERT_DIR = Path(os.environ.get("KI_GENERIERT_DIR", "/app/data/generiert"))


def _app_verzeichnisse(limit: int = _MAX_SCAN_APPS) -> list[tuple[str, Path]]:
    """Generierte App-Verzeichnisse unter /app/data/generiert (best-effort)."""
    try:
        dirs = sorted((p for p in Path(str(_GENERIERT_DIR)).iterdir() if p.is_dir()),
                      key=lambda p: p.name)
    except (OSError, TypeError):
        return []
    return [(p.name, p) for p in dirs[:max(1, limit)]]


def _repraesentative_datei(app_dir: Path) -> Path | None:
    """Groesste Python-Datei der App als Scan-Probe (gedeckelter Aufwand)."""
    try:
        kandidaten = sorted(app_dir.rglob("*.py"), key=lambda p: p.stat().st_size,
                            reverse=True)
    except OSError:
        return None
    return kandidaten[0] if kandidaten else None


async def _code_inspection(workspace_id: str) -> list[dict]:
    """Code-Inspektion fuer bis zu _MAX_SCAN_APPS generierte Apps (Semgrep+Bandit).

    Lazy-Import von routers.compliance (Subprocess-Runner) — ein Fehler hier
    senkt NUR den Sektion-Status (available=False), kein Report-Abbruch.
    """
    ergebnisse: list[dict] = []
    try:
        from .routers import compliance as compliance_router
        _run_semgrep = compliance_router._run_semgrep
        _run_bandit = compliance_router._run_bandit
    except Exception as e:  # noqa: BLE001 — Modul fehlt -> Sektion abwerten
        return [{"app_id": "-", "available": False,
                 "error": f"Compliance-Scan-Modul nicht ladbar: {e}"}]

    loop = asyncio.get_running_loop()
    for app_id, app_dir in _app_verzeichnisse():
        probe = _repraesentative_datei(app_dir)
        if probe is None:
            ergebnisse.append({"app_id": app_id, "available": False,
                               "note": "Keine Python-Quelle im App-Verzeichnis"})
            continue
        findings = []
        fehler = []
        semgrep_available = bandit_available = True
        try:
            semgrep_erg, bandit_erg = await asyncio.wait_for(
                loop.run_in_executor(
                    None,
                    lambda: (_run_semgrep(probe), _run_bandit(probe, "python"))),
                timeout=_SCAN_TIMEOUT_S)
        except asyncio.TimeoutError:
            ergebnisse.append({"app_id": app_id, "available": False,
                               "error": f"Scan-Timeout nach {_SCAN_TIMEOUT_S}s"})
            continue
        except Exception as e:  # noqa: BLE001 — Subprocess-Probleme best-effort
            ergebnisse.append({"app_id": app_id, "available": False,
                               "error": str(e)[:200]})
            continue
        for tool in (semgrep_erg, bandit_erg):
            if tool.get("error"):
                fehler.append(str(tool["error"])[:200])
            findings.extend(tool.get("findings", []))
        semgrep_available = bool(semgrep_erg.get("available"))
        bandit_available = bool(bandit_erg.get("available"))
        high = sum(1 for f in findings if f.get("severity") == "high")
        mittel = sum(1 for f in findings
                     if f.get("severity") in ("medium", "low"))
        ergebnisse.append({
            "app_id": app_id,
            "available": semgrep_available and bandit_available,
            "probe": str(probe), 
            "findings_total": len(findings),
            "findings_high": high,
            "findings_mittel_oder_niedrig": mittel,
            "clean": len(findings) == 0 and not fehler,
            "errors": fehler[:3],
        })
    return ergebnisse


def _iso(dt) -> str | None:
    """asyncpg-Datetime -> ISO-String (Z-Suffix); Rohtext ungeaendert."""
    if dt is not None and hasattr(dt, "isoformat"):
        return dt.isoformat().replace("+00:00", "Z")
    return None


async def _workspace_knoten(workspace_id: str,
                            schema_name: str | None) -> list[dict]:
    """Alle aktiven Knoten des Workspaces (RLS-Kontext, schema-qualifiziert)."""
    if not schema_name or not database.workspace_schema_gueltig(schema_name):
        return []
    pool = await database.get_pool()
    if pool is None:
        return []
    try:
        async with pool.acquire() as con:
            async with con.transaction():
                # RLS-Kontext: init_request_context (0006) setzt search_path
                # UND app.current_workspace_id transaktionslokal; Fallback
                # = direkte set_config-Calls (wie compliance_config).
                try:
                    await con.execute(
                        "SELECT julyve_enterprise.init_request_context("
                        "$1, $2::uuid, $3, $4, $5, $6)",
                        schema_name, workspace_id, "", "viewer", "", False)
                except Exception:  # noqa: BLE001 — 0006 evtl. nicht bereit
                    await con.execute(
                        "SELECT set_config('search_path', $1, true)",
                        schema_name)
                    await con.execute(
                        "SELECT set_config('app.current_workspace_id', "
                        "$1, true)", workspace_id)
                zeilen = await con.fetch(
                    f"""
                    SELECT id::text AS id, name, node_type::text AS node_type,
                           description, status::text AS status,
                           lx_state::text AS lx_state,
                           pii_classification::text AS pii_classification,
                           ai_act_risk, ai_act_status,
                           properties
                      FROM "{schema_name}".architecture_nodes
                     WHERE workspace_id = $1::uuid AND deleted_at IS NULL
                     ORDER BY node_type, name
                     LIMIT {_MAX_APPS}
                    """,
                    workspace_id)
        return [dict(z) for z in zeilen]
    except Exception as e:  # noqa: BLE001 — Report darf an fehlender DB nicht 500n
        log.warning("compliance_report._workspace_knoten(%s): %s",
                    str(workspace_id)[:8], e)
        return []


def _et_daten_aus_properties(properties) -> tuple[list, list] | None:
    """ET-Daten (conditions + rules) aus node.properties, oder None.

    Tolerant je Schreibweise: conditions/bedingungen + rules/regeln
    (Werte wie im 2^n-Validator: dict/str/Liste).
    """
    if not isinstance(properties, (dict, str)):
        return None
    props = properties
    if isinstance(props, str):
        try:
            props = json.loads(props)
        except (json.JSONDecodeError, TypeError):
            return None
    conditions = props.get("conditions") or props.get("bedingungen")
    rules = props.get("rules") or props.get("regeln")
    if not conditions or not rules:
        return None
    return list(conditions), list(rules)


def _sbom_status(app_id: str) -> dict:
    """SBOM-Verfuegbarkeit fuer eine App (lade_sbom; on-demand generieren)."""
    gespeichert = sbom_generator.lade_sbom(app_id)
    if gespeichert is not None:
        return {"app_id": app_id, "verfuegbar": True, "stored": True,
                "components": len(gespeichert.get("components", []))}
    pfad = sbom_generator.aufloese_app_pfad(app_id)[1]
    if not pfad.is_dir():
        return {"app_id": app_id, "verfuegbar": False, "note":
                "Kein generiertes App-Verzeichnis"}
    try:
        erg = sbom_generator.generate_sbom(app_id)
        return {"app_id": app_id, "verfuegbar": True, "stored": False,
                "components": erg.get("component_count", 0)}
    except Exception as e:  # noqa: BLE001 — SBOM darf den Report nicht blocken
        return {"app_id": app_id, "verfuegbar": False, "error": str(e)[:200]}


def _score_app(*, pii_classification: str | None, ai_act_risk: str | None,
               risk_category: str | None | False, kek_aktiv: bool,
               sbom_verfuegbar: bool, scan: dict | None) -> tuple[int, list[str]]:
    """Compliance-Score 0-100 fuer eine App (transparente Abzuege)."""
    score = 100
    gruende: list[str] = []
    if not sbom_verfuegbar:
        score -= 15
        gruende.append("keine SBOM (-15)")
    if (str(pii_classification or "none") != "none") and not kek_aktiv:
        score -= 10
        gruende.append("PII-Kontext ohne aktives KEK (-10)")
    if scan and scan.get("available"):
        high = int(scan.get("findings_high") or 0)
        anderer = int(scan.get("findings_mittel_oder_niedrig") or 0)
        abzug = min(30, 10 * high + 5 * anderer)
        if abzug:
            score -= abzug
            gruende.append(f"Code-Inspektion-Befunde (-{abzug})")
    if risk_category is not False and risk_category in (
            "unacceptable", "high") and not ai_act_risk:
        score -= 10
        gruende.append("AI-Act unklassifiziert bei erhoehtem Risiko (-10)")
    return max(0, min(100, score)), gruende


def _latin1_sicher(text) -> str:
    """PDF-Fonts (core latin-1): nicht darstellbare Zeichen neutralisieren."""
    s = str(text if text is not None else "")
    ersatz = {"\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'",
              "\u201c": '"', "\u201d": '"', "\u2022": "*", "\u2705": "[OK]",
              "\U0001f6d1": "[STOP]", "\u26a0": "[!]", "\u274c": "[X]",
              "\u2713": "[OK]", "\u2714": "[OK]", "\u20ac": "EUR"}
    for roh, neu in ersatz.items():
        s = s.replace(roh, neu)
    return s.encode("latin-1", "replace").decode("latin-1")


async def generate_report(workspace_id: str, actor: str = "") -> dict:
    """Compliance-Daten ALLER Module sammeln (Feature 7) und als dict liefern.

    Der Router rendert daraus CSV / PDF (fpdf2, sonst JSON-Fallback) und
    schreibt beim Erfolg den Audit-Log-Eintrag 'compliance.report_generated'
    (pseudonymisierter Actor — audit_log.pseudonymisiere).
    """
    jetzt = datetime.now(timezone.utc).isoformat(timespec="seconds") \
        .replace("+00:00", "Z")
    info = await database.workspace_info_holen(workspace_id) or {}
    ws_name = str(info.get("name") or workspace_id)
    schema_name = info.get("schema_name") or None

    # ---- Module, die nicht vom Workspace-Data-Schema abhaengen ----------
    pool = await database.get_pool()
    kms_status = {"available": False}
    try:
        kms_status = dict(kms_mod.rotation_status())
        kms_status["dek_owners"] = len(kms_mod.list_dek_owners())
        kms_status["available"] = True
    except Exception as e:  # noqa: BLE001 — KMS-Fehler degradiert nur diese Sektion
        kms_status = {"available": False, "error": str(e)[:200]}
    kek_aktiv = bool(kms_status.get("kek_initialized"))

    ca_status: dict = {"available": False}
    try:
        ca_status = dict(internal_ca.ca_status())
        services = cert_manager.list_services()
        ca_status["service_count"] = len(services)
        ca_status["services"] = [
            {"service_name": s.get("service_name"), "status": s.get("status"),
             "not_after": s.get("not_after")} for s in services[:20]]
        ca_status["available"] = True
    except Exception as e:  # noqa: BLE001 — CA-Fehler degradiert nur diese Sektion
        ca_status = {"available": False, "error": str(e)[:200]}

    audit_eintraege = audit_log.read_events(workspace_id, _MAX_AUDIT)

    configs: dict = {"preset": "logistik", "custom_rules": []}
    try:
        configs = await compliance_config.get_config(workspace_id)
    except Exception as e:  # noqa: BLE001 — Config-Fehler degradiert Sektion
        configs = {"preset": "logistik", "custom_rules": [],
                   "error": str(e)[:200]}

    # ---- Workspace-Knoten (Apps, PII, ET, AI-Act) -----------------------
    knoten = await _workspace_knoten(workspace_id, schema_name)
    apps = [k for k in knoten if k.get("node_type") == "Application"][:_MAX_APPS]

    pii_felder: dict[str, int] = {"none": 0, "personal": 0, "special_category": 0}
    for k in knoten:
        klasse = str(k.get("pii_classification") or "none") or "none"
        pii_felder[klasse] = pii_felder.get(klasse, 0) + 1

    # ---- ET-Validierung (2^n) ueber alle ET-Knoten mit Daten ------------
    et_geprueft = 0
    et_problem = 0
    et_ohne_daten = 0
    et_details: list[dict] = []
    for k in knoten:
        if k.get("node_type") != "entscheidungstabelle":
            continue
        daten = _et_daten_aus_properties(k.get("properties"))
        if daten is None:
            et_ohne_daten += 1
            continue
        try:
            erg = et_validator.validate_et(daten[0], daten[1])
            et_geprueft += 1
            problems = (len(erg.get("missing_combinations") or [])
                        + len(erg.get("contradictions") or [])
                        + len(erg.get("redundancies") or []))
            if problems:
                et_problem += 1
            et_details.append({"name": k.get("name"),
                               "is_complete": erg.get("is_complete"),
                               "problems": problems,
                               "warnings": erg.get("warnings", [])[:3]})
        except Exception as e:  # noqa: BLE001 — einzelne ET darf nicht 500n
            et_problem += 1
            et_details.append({"name": k.get("name"), "error": str(e)[:120]})

    # ---- AI-Act-Triage fuer Apps ohne Risiko-Eintrag --------------------
    triage_erg = {"geprueft": 0, "risiken": {}}
    triage_je_app: dict[str, str] = {}
    for app in apps:
        risk = app.get("ai_act_risk")
        if risk:
            continue
        basis = f"{app.get('name') or ''} {app.get('description') or ''}".strip()
        if len(basis) < 3:
            continue
        try:
            t = ai_act_triage.triage_use_case(basis[:5000])
            triage_erg["geprueft"] += 1
            kat = str(t.get("risk_class") or t.get("risk_category") or "unbekannt")
            triage_erg["risiken"][kat] = triage_erg["risiken"].get(kat, 0) + 1
            triage_je_app[app.get("id", "")] = kat
        except Exception:  # noqa: BLE001 — Triage-Fehler wird nicht zum Blocker
            continue

    # ---- Code-Inspektion (gedeckelt, best-effort) -----------------------
    code_inspection = await _code_inspection(workspace_id)

    # ---- SBOM + Score je App -------------------------------------------
    app_zeilen: list[dict] = []
    scores: list[int] = []
    for app in apps:
        app_id = str(app.get("id") or "")
        sbom = _sbom_status(app_id)
        scan = next((c for c in code_inspection
                     if c.get("app_id") == app_id), None)
        score, gruende = _score_app(
            pii_classification=app.get("pii_classification"),
            ai_act_risk=app.get("ai_act_risk"),
            risk_category=triage_je_app.get(app_id),
            kek_aktiv=kek_aktiv,
            sbom_verfuegbar=bool(sbom.get("verfuegbar")),
            scan=scan)
        scores.append(score)
        app_zeilen.append({
            "app_id": app_id,
            "name": app.get("name") or "-",
            "pii_classification": app.get("pii_classification") or "none",
            "ai_act_risk": app.get("ai_act_risk"),
            "ai_act_status": app.get("ai_act_status"),
            "ai_act_triage": triage_je_app.get(app_id),
            "status": app.get("status"),
            "quality_seal": app.get("lx_state"),
            "compliance_score": score,
            "score_gruende": gruende,
            "sbom": sbom,
            "code_inspection": scan,
        })

    # generierte Apps ohne Inventory-Knoten: SBOM-Status separat aufnehmen
    sbom_details = [_sbom_status(app_id) for app_id, _ in _app_verzeichnisse()]

    durchschnitt = round(sum(scores) / len(scores), 1) if scores else None

    return {
        "report_version": REPORT_VERSION,
        "workspace_id": str(workspace_id),
        "workspace_name": ws_name,
        "datum": jetzt,
        "generated_by": audit_log.pseudonymisiere(actor or "unbekannt"),
        "apps_count": len(app_zeilen),
        "average_compliance_score": durchschnitt,
        "apps": app_zeilen,
        "pii_klassifizierung": {
            "verteilung_knoten": pii_felder,
            "config_preset": configs.get("preset"),
            "custom_rules_count": len(configs.get("custom_rules") or []),
            "verschlusselung": {
                "kek_initialisiert": bool(kek_aktiv),
                "methode": "AES-256-GCM (user_pii.py) + Blind Index "
                           "(HMAC-SHA256) via Plattform-KMS",
            },
        },
        "kms_status": kms_status,
        "ca_status": ca_status,
        "audit_log": {
            "count_gelesen": len(audit_eintraege),
            "eintraege": audit_eintraege,
            "pseudonymisiert": True,
        },
        "sbom": {
            "verfuegbar_apps": sum(1 for z in app_zeilen
                                   if z["sbom"].get("verfuegbar")),
            "generierte_apps_geprueft": len(sbom_details),
            "details": sbom_details,
        },
        "et_validierung": {
            "et_gesamt": et_geprueft + et_ohne_daten,
            "geprueft": et_geprueft,
            "mit_problemen": et_problem,
            "ohne_daten": et_ohne_daten,
            "details": et_details[:20],
            "tool": "et_validator.validate_et (2^n, 0 LLM-Tokens)",
        },
        "ai_act_triage": {
            "apps_gesamt": len(apps),
            "klassifiziert": sum(1 for a in apps if a.get("ai_act_risk")),
            "getriaget_ohne_eintrag": triage_erg,
        },
        "code_inspection": {
            "apps_geprueft": sum(1 for c in code_inspection
                                 if c.get("app_id") != "-"),
            "ergebnisse": code_inspection,
            "tools": "Semgrep (offline rules) + Bandit",
        },
    }


# ---------------------------------------------------------------------------
# CSV-Renderer
# ---------------------------------------------------------------------------

def _csv_str(wert) -> str:
    """CSV-Zelleninhalt: dicts/lists kompakt JSON, None -> leer."""
    if wert is None:
        return ""
    if isinstance(wert, (dict, list)):
        return json.dumps(wert, ensure_ascii=False, default=str,
                          separators=(",", ":"))
    return str(wert)


def report_zu_csv(report: dict) -> bytes:
    """Report als CSV (3 Sektionen: Kopf/Module/Apps) — UTF-8 mit BOM
    (Excel-kompatibel)."""
    puff = io.StringIO()
    w = csv.writer(puff)

    # --- Sektion 1: Kopf
    w.writerow(["Sektion", "Schluessel", "Wert"])
    w.writerow(["kopf", "workspace_name", report.get("workspace_name")])
    w.writerow(["kopf", "datum", report.get("datum")])
    w.writerow(["kopf", "anzahl_apps", report.get("apps_count")])
    w.writerow(["kopf", "average_compliance_score",
                report.get("average_compliance_score", "")])
    w.writerow(["kopf", "report_version", report.get("report_version")])

    # --- Sektion 2: Compliance-Module
    w.writerow(["modul", "schluessel", "wert"])
    for modul, daten in (
            ("KMS", report.get("kms_status") or {}),
            ("CA", report.get("ca_status") or {})):
        for schluessel, wert in (daten or {}).items():
            if isinstance(wert, (dict, list)):
                if modul == "CA" and schluessel == "services":
                    for s in wert[:10]:
                        w.writerow([modul, schluessel, _csv_str(s)])
                    continue
                w.writerow([modul, schluessel, _csv_str(wert)])
            else:
                w.writerow([modul, schluessel, wert])

    pii = report.get("pii_klassifizierung") or {}
    for schluessel, wert in pii.items():
        w.writerow(["PII", schluessel, _csv_str(wert)])
    for schluessel, wert in (report.get("et_validierung") or {}).items():
        if schluessel == "details":
            for d in wert[:10]:
                w.writerow(["ET_VALIDIERUNG", "detail", _csv_str(d)])
            continue
        w.writerow(["ET_VALIDIERUNG", schluessel, _csv_str(wert)])
    for schluessel, wert in (report.get("ai_act_triage") or {}).items():
        w.writerow(["AI_ACT", schluessel, _csv_str(wert)])
    audit = report.get("audit_log") or {}
    w.writerow(["AUDIT_LOG", "count", audit.get("count_gelesen")])
    w.writerow(["AUDIT_LOG", "pseudonymisiert", "true"])
    for e in (audit.get("eintraege") or [])[:20]:
        w.writerow(["AUDIT_LOG", "eintrag", _csv_str({
            "timestamp": e.get("timestamp"), "actor_id": e.get("actor_id"),
            "action": e.get("action"), "severity": e.get("severity")})])
    for c in ((report.get("code_inspection") or {}).get("ergebnisse") or []):
        w.writerow(["CODE_INSPEKTION", c.get("app_id", "-"), _csv_str(c)])

    # --- Sektion 3: Apps (ein Datensatz je App)
    w.writerow([])
    w.writerow(["apps"])
    w.writerow(["app_id", "name", "pii_classification", "ai_act_risk",
                "ai_act_status", "ai_act_triage", "status", "quality_seal",
                "compliance_score", "sbom_verfuegbar", "sbom_components",
                "scan_available", "scan_high", "scan_mittel_niedrig",
                "score_gruende"])
    for app in report.get("apps") or []:
        sbom = app.get("sbom") or {}
        scan = app.get("code_inspection") or {}
        w.writerow([
            app.get("app_id"), app.get("name"),
            app.get("pii_classification"), _csv_str(app.get("ai_act_risk")),
            _csv_str(app.get("ai_act_status")),
            _csv_str(app.get("ai_act_triage")),
            _csv_str(app.get("status")), _csv_str(app.get("quality_seal")),
            app.get("compliance_score"),
            bool(sbom.get("verfuegbar")), sbom.get("components", 0),
            bool(scan.get("available")) if scan else "",
            scan.get("findings_high", 0) if scan else "",
            scan.get("findings_mittel_oder_niedrig", 0) if scan else "",
            _csv_str(app.get("score_gruende")),
        ])
    return puff.getvalue().encode("utf-8-sig")


# ---------------------------------------------------------------------------
# PDF-Renderer (fpdf2) — bei fehlendem fpdf2 nutzt der Router JSON-Fallback.
# ---------------------------------------------------------------------------

def _pdf_verfuegbar() -> bool:
    try:
        import fpdf  # noqa: F401
        return True
    except ImportError:
        return False


def report_zu_pdf(report: dict) -> bytes:
    """Report als PDF via fpdf2 (Section-Report mit App-Tabelle)."""
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    def zeile(text: str, stil: str = "", groesse: float = 10,
              nach: float = 2.5) -> None:
        pdf.set_font("helvetica", stil or "", groesse)
        text = _latin1_sicher(text)
        pdf.cell(0, 5.5, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(nach)

    def kopfzeile(text: str) -> None:
        pdf.set_font("helvetica", "B", 12)
        pdf.set_fill_color(222, 231, 245)
        pdf.cell(0, 7, _latin1_sicher(text), fill=True,
                 new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)

    titel = (f"Compliance-Report - {report.get('workspace_name')}")
    zeile(titel, stil="B", groesse=16, nach=1)
    zeile(f"Datum: {report.get('datum')}  |  Report v{report.get('report_version')}",
          groesse=9, nach=6)

    kopfzeile(f"Kopf ({report.get('apps_count')} Apps, "
              f"Ø-Score {report.get('average_compliance_score')})")
    zeile(f"Workspace: {report.get('workspace_name')} "
          f"({report.get('workspace_id')})", groesse=10)

    kopfzeile("KMS-Status (Verschluesselung)")
    kms = report.get("kms_status") or {}
    if not kms.get("available"):
        zeile(f"KMS nicht verfuegbar: {kms.get('error')}", groesse=10)
    for schluessel in ("kek_initialized", "active_version", "rotation_due",
                       "days_since_rotation", "dek_owners"):
        if schluessel in kms:
            zeile(f"  {schluessel}: {kms[schluessel]}", groesse=10)

    kopfzeile("CA-Status")
    ca = report.get("ca_status") or {}
    if not ca.get("available"):
        zeile(f"CA nicht verfuegbar: {ca.get('error')}", groesse=10)
    else:
        for schluessel in ("ca_initialized", "ca_cn", "ca_cert_fingerprint",
                           "service_count", "rotation_due"):
            if schluessel in ca:
                zeile(f"  {schluessel}: {ca[schluessel]}", groesse=10)

    kopfzeile("PII-Klassifizierung")
    pii = report.get("pii_klassifizierung") or {}
    zeile(f"  Knoten-Verteilung: {pii.get('verteilung_knoten')}")
    versch = pii.get("verschlusselung") or {}
    zeile(f"  KEK initialisiert: {versch.get('kek_initialisiert')} "
          f"({versch.get('methode')})")
    zeile(f"  Config-Preset: {pii.get('config_preset')} "
          f"({pii.get('custom_rules_count')} Custom-Rules)")

    kopfzeile("ET-Validierung / AI-Act / Code-Inspektion")
    et = report.get("et_validierung") or {}
    zeile(f"  ETs: {et.get('et_gesamt')} gesamt, {et.get('geprueft')} "
          f"2^n-geprueft, {et.get('mit_problemen')} mit Problemen")
    triage = report.get("ai_act_triage") or {}
    zeile(f"  AI Act: {triage.get('apps_gesamt')} Apps, "
          f"{triage.get('klassifiziert')} klassifiziert, "
          f"{str((triage.get('getriaget_ohne_eintrag') or {}).get('risiken'))}")
    insp = report.get("code_inspection") or {}
    zeile(f"  Code-Inspektion: {insp.get('apps_geprueft')} generierte Apps "
          f"geprueft ({insp.get('tools')})")

    kopfzeile(f"Audit-Log ({(report.get('audit_log') or {}).get('count_gelesen')}"
              " Eintraege pseudonymisiert)")
    for e in (report.get("audit_log") or {}).get("eintraege") or []:
        if pdf.get_y() > 250:
            break
        zeile(f"  {e.get('timestamp')} {e.get('action')} "
              f"({e.get('severity')}) Actor={str(e.get('actor_id'))[:13]}...",
              groesse=8.5, nach=0.5)

    kopfzeile("Apps")
    spalten = [
        ("name", 38), ("pii", 24), ("ai_act", 24), ("sbom", 14),
        ("score", 16), ("seal", 24), ("scan", 14), ("gruende", 0)]
    pdf.set_font("helvetica", "B", 8.5)
    pdf.cell(spalten[0][1], 6, "App", border=1)
    pdf.cell(spalten[1][1], 6, "PII", border=1)
    pdf.cell(spalten[2][1], 6, "AI Act", border=1)
    pdf.cell(spalten[3][1], 6, "SBOM", border=1)
    pdf.cell(spalten[4][1], 6, "Score", border=1)
    pdf.cell(spalten[5][1], 6, "Seal", border=1)
    pdf.cell(spalten[6][1], 6, "Scan", border=1)
    pdf.cell(0, 6, "Abzuege", border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    for app in report.get("apps") or []:
        pdf.set_font("helvetica", "", 7.5)
        sbom = app.get("sbom") or {}
        scan = app.get("code_inspection") or {}
        pdf.cell(spalten[0][1], 6, _latin1_sicher(str(app.get("name"))[:34]),
                 border=1)
        pdf.cell(spalten[1][1], 6, _latin1_sicher(str(app.get("pii_classification"))[:12]),
                 border=1)
        pdf.cell(spalten[2][1], 6, _latin1_sicher(str(app.get("ai_act_risk") or "-")[:12]),
                 border=1)
        pdf.cell(spalten[3][1], 6, "ja" if sbom.get("verfuegbar") else "nein",
                 border=1)
        pdf.cell(spalten[4][1], 6, str(app.get("compliance_score")), border=1)
        pdf.cell(spalten[5][1], 6, _latin1_sicher(str(app.get("quality_seal") or "-")[:12]),
                 border=1)
        pdf.cell(spalten[6][1], 6, ("ok" if scan.get("clean")
                                    else str(scan.get("findings_high", 0)) + "H")
                 if scan and scan.get("available") else "-", border=1)
        pdf.cell(0, 6, _latin1_sicher(" ".join(app.get("score_gruende") or [])),
                 border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(4)
    zeile("DSGVO Tech-Controls aktiv - NIEMALS 'DSGVO-konform' (Haftungsrisiko); "
          "organisatorische Pflichten beim Kunden. Audit-Log pseudonymisiert.",
          groesse=8.5)
    return bytes(pdf.output())
