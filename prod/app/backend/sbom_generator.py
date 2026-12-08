# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""CycloneDX-SBOM-Auto-Generierung (Phase 2B, 'Secure by Design' v1.1 Saeule 4).

Konzept: konzept/v009/secure_by_design_konzept.md, Saeule 4
('CycloneDX-SBOM: Welche Bibliotheken, welche Versionen?') und
Saeule 3 (Approval-Karte: 'CycloneDX-SBOM generiert').

Funktion:
    generate_sbom(app_id | app_pfad) -> CycloneDX v1.5 JSON (dict)

Scannt requirements.txt (PEP 508, vereinfacht) und package.json
(dependencies + devDependencies) im App-Pfad und erzeugt ein
CycloneDX-1.5-BOM mit components + metadata. Das BOM wird nach
    /app/data/sboms/<app_id>.json
geschrieben (verifizierbarer Nachweis fuer das Approval Gate und
/_agent/self), der app-spezifische Basisordner ist standardmaessig
/app/data/generiert/<app_id>.

Kein CPE/Hash-Guessing: nur was wirklich aus den Manifesten steht
(Version unbekannt -> component ohne version + Property julyve:pinned=false).
ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

# CycloneDX-Spec-Version (feste Anforderung: v1.5).
CYCLONEDX_SPEC_VERSION = "1.5"
SBOM_FORMAT = "CycloneDX"
SBOM_GENERATOR_NAME = "julyve-sbom-generator"
SBOM_GENERATOR_VERSION = "2B.1"

# Basis-Pfade (Container-Sicht); per ENV ueberschreibbar fuer Tests.
_SBOM_DIR = os.environ.get("KI_SBOM_DIR", "/app/data/sboms")
_GENERIERT_DIR = os.environ.get("KI_GENERIERT_DIR", "/app/data/generiert")

# Ungepinnte Anforderungen erzeugen keine Version im BOM.
_PINNED_FALSE = "false"
_PROP_PREFIX = "julyve:"


def _sbom_dir() -> str:
    return os.environ.get("KI_SBOM_DIR", _SBOM_DIR)


def _generiert_dir() -> str:
    return os.environ.get("KI_GENERIERT_DIR", _GENERIERT_DIR)


def _bereinige_app_id(app_id: str) -> str:
    """Pfad-sicherer Dateiname (Path-Traversal-Schutz, wie audit_log.py)."""
    text = str(app_id or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]+", text or ""):
        return text
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
    return f"app_{digest}"


def aufloese_app_pfad(app_pfad: str) -> tuple[str, Path]:
    """app_id oder App-Pfad -> (app_id, Pfad des App-Verzeichnisses).

    - absoluter Pfad (existiert) -> direkt verwenden
    - 'ai-studio' (die Plattform selbst) -> Backend-Quellverzeichnis
      /app/backend (scannt das echte requirements.txt)
    - sonst: /app/data/generiert/<app_id>
    """
    text = str(app_pfad or "").strip()
    koennte_pfad = ("/" in text or "\\" in text
                    or text in (".", ".."))
    if koennte_pfad:
        p = Path(text)
        if p.is_dir():
            return _bereinige_app_id(p.name or "app"), p
    app_id = _bereinige_app_id(text)
    if app_id == "ai-studio":
        return app_id, Path(os.environ.get("KI_BACKEND_DIR", "/app/backend"))
    return app_id, Path(_generiert_dir()) / app_id


# ---------------------------------------------------------------------------
# Manifest-Parser (requirements.txt / package.json)
# ---------------------------------------------------------------------------

# PEP 508 'name[extra1,extra2]>=1.2.3' (vereinfacht, keine URLs/VCS-Zeilen).
_REQ_ZEILE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[-\w.,\s]*\])?\s*==\s*([^\s#]+)\s*(?:#.*)?$")
# Ungepinnt ODER mit Versions-Band (>=, ~=, !=): Name wird erfasst,
# Version bleibt unbekannt (julyve:pinned=false).
_REQ_UNGEPINNT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*[^#]*$")


def _parse_requirements(text: str) -> list[tuple[str, str | None]]:
    """requirements.txt -> [(name, version|None)]; Kommentare/Edits/-r uebersprungen."""
    komponenten: list[tuple[str, str | None]] = []
    gesehen: set[str] = set()
    for raw in (text or "").splitlines():
        zeile = raw.split("#", 1)[0].strip()
        if not zeile:
            continue
        if zeile.startswith(("-", "+")):  # -r, -e, +deps (URLs/VCS bewusst aus)
            continue
        gepinnte = _REQ_ZEILE.match(zeile)
        if gepinnte:
            name, version = gepinnte.group(1), gepinnte.group(3)
        else:
            unpin = _REQ_UNGEPINNT.match(zeile)
            if not unpin:
                continue  # PEP 508-Konstrukt, das wir bewusst nicht auflösen
            name, version = unpin.group(1), None
        nname = name.lower()
        if nname in gesehen:
            continue
        gesehen.add(nname)
        komponenten.append((nname, version))
    return komponenten


def _parse_package_json(text: str) -> list[tuple[str, str | None, str]]:
    """package.json -> [(name, version, scope)]; scope: required|optional."""
    roh = json.loads(text)
    out: list[tuple[str, str | None, str]] = []
    for scope, key in (("required", "dependencies"), ("optional", "devDependencies")):
        deps = roh.get(key) or {}
        if isinstance(deps, dict):
            for name, version in deps.items():
                if isinstance(name, str) and name not in [p[0] for p in out]:
                    v = str(version) if version else None
                    out.append((name, v, scope))
    return out


def _purl_pypi(name: str, version: str | None) -> str:
    base = f"pkg:pypi/{name.replace('_', '-')}"
    return f"{base}@{version}" if version else base


def _purl_npm(name: str, version: str | None) -> str:
    safe = name.replace("/", "%2f") if name.startswith("@") else name
    base = f"pkg:npm/{safe}"
    return f"{base}@{version}" if version else base


def _komponente_npm(name: str, version: str | None, scope: str,
                    nummer: int) -> dict:
    ref = f"npm:{name}@{version or '0'}:{nummer}"
    comp = {
        "type": "library",
        "bom-ref": ref,
        "name": name,
        "purl": _purl_npm(name, version),
        "scope": "required" if scope == "required" else "optional",
    }
    if version:
        comp["version"] = version
    return comp


def _komponente_pypi(name: str, version: str | None, nummer: int) -> dict:
    ref = f"py:{name}@{version or 'ungpinnt'}:{nummer}"
    comp: dict = {
        "type": "library",
        "bom-ref": ref,
        "name": name,
        "purl": _purl_pypi(name, version),
        "scope": "required",
        "properties": [{"name": f"{_PROP_PREFIX}manifest",
                        "value": "requirements.txt"}],
    }
    if version:
        comp["version"] = version
    else:
        comp["properties"].append({
            "name": f"{_PROP_PREFIX}pinned", "value": _PINNED_FALSE})
    return comp


def _app_komponente(app_id: str, version: str | None, bom_ref: str) -> dict:
    comp = {
        "type": "application",
        "bom-ref": bom_ref,
        "name": app_id,
        "scope": "required",
        "supplier": {"name": "Julyve AI Studio (generierte App)"},
        "properties": [
            {"name": f"{_PROP_PREFIX}origin",
             "value": "AI Studio Code-Generator (konzept v009)"},
        ],
    }
    if version:
        comp["version"] = version
    return comp


# ---------------------------------------------------------------------------
# SBOM-Erzeugung
# ---------------------------------------------------------------------------

def erzeuge_bom(app_pfad: str, version: str | None = None) -> dict:
    """CycloneDX-1.5-BOM (dict) fuer eine App erzeugen (ohne zu speichern)."""
    app_id, pfad = aufloese_app_pfad(app_pfad)
    komponenten: list[dict] = []
    manifest_props: list[dict] = []

    req_pfad = pfad / "requirements.txt"
    if req_pfad.is_file():
        roh = req_pfad.read_text(encoding="utf-8", errors="replace")
        sha = hashlib.sha256(roh.encode("utf-8")).hexdigest()
        manifest_props.append({
            "name": f"{_PROP_PREFIX}manifest_requirements_sha256",
            "value": sha})
        for i, (name, ver) in enumerate(_parse_requirements(roh), start=1):
            komponenten.append(_komponente_pypi(name, ver, i))

    pkg_pfad = pfad / "package.json"
    if pkg_pfad.is_file():
        roh = pkg_pfad.read_text(encoding="utf-8", errors="replace")
        sha = hashlib.sha256(roh.encode("utf-8")).hexdigest()
        manifest_props.append({
            "name": f"{_PROP_PREFIX}manifest_package_json_sha256",
            "value": sha})
        for i, (name, ver, scope) in enumerate(_parse_package_json(roh),
                                              start=1):
            komponenten.append(_komponente_npm(name, ver, scope, i))

    app_ref = f"app:{app_id}"
    bom = {
        "bomFormat": SBOM_FORMAT,
        "specVersion": CYCLONEDX_SPEC_VERSION,
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc)
                            .isoformat(timespec="seconds").replace("+00:00", "Z"),
            "tools": {"components": [{
                "type": "application",
                "name": SBOM_GENERATOR_NAME,
                "version": SBOM_GENERATOR_VERSION,
            }]},
            "component": _app_komponente(app_id, version, app_ref),
            "properties": manifest_props,
        },
        "components": komponenten,
        "dependencies": [{
            "ref": app_ref,
            "dependsOn": [c["bom-ref"] for c in komponenten],
        }],
    }
    return bom


def persistiere_sbom(app_pfad: str, bom: dict) -> Path:
    """BOM nach /app/data/sboms/<app_id>.json schreiben (atomar)."""
    app_id, _ = aufloese_app_pfad(app_pfad)
    ziel = Path(_sbom_dir())
    ziel.mkdir(parents=True, exist_ok=True)
    ziel_datei = ziel / f"{app_id}.json"
    tmp = ziel / f".{app_id}.json.tmp"
    tmp.write_text(json.dumps(bom, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    os.replace(tmp, ziel_datei)
    return ziel_datei


def generate_sbom(app_pfad: str, version: str | None = None) -> dict:
    """SBOM erzeugen + persistieren (Phase-2B-Kontraktfunktion).

    Returns: {"app_id", "pfad", "component_count", "bom", "written": bool}
    """
    bom = erzeuge_bom(app_pfad, version=version)
    app_id, _ = aufloese_app_pfad(app_pfad)
    pfad = persistiere_sbom(app_id, bom)
    return {
        "app_id": app_id,
        "pfad": str(pfad),
        "component_count": len(bom.get("components", [])),
        "bom": bom,
    }


def lade_sbom(app_id: str) -> dict | None:
    """Gespeicherte SBOM (JSON) laden oder None."""
    app_id = _bereinige_app_id(app_id)
    datei = Path(_sbom_dir()) / f"{app_id}.json"
    if not datei.is_file():
        return None
    try:
        return json.loads(datei.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        log.warning("[sbom] nicht lesbar: %s", datei)
        return None


def sbom_info(app_id: str) -> dict | None:
    """Metadaten (ohne components) der letzten SBOM — fuer /_agent/self."""
    bom = lade_sbom(app_id)
    if not bom:
        return None
    meta = bom.get("metadata") or {}
    component = meta.get("component") or {}
    return {
        "app_id": component.get("name"),
        "serial_number": bom.get("serialNumber"),
        "spec_version": bom.get("specVersion"),
        "timestamp": meta.get("timestamp"),
        "component_count": len(bom.get("components", [])),
        "file": str(Path(_sbom_dir()) / f"{_bereinige_app_id(app_id)}.json"),
    }
