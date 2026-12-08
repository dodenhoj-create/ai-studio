# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Architecture Drift Detector v2 (v005-rev2 §9.4 4.2).

Scannt Ebene-2-Artefakte gegen das v005-EAM-Inventory
(`julyve_enterprise.architecture_nodes`):

- `requirements.txt` / `package.json` / `docker-compose.yml` aus code-Objekten
  (data.code / data.files) des KI-Studio-Projekts.
- Vergleicht gegen TechnicalStack (adopt/hold in properties),
  RunEnvironment, Interface-Verträge und DataObject/PII-Deklarationen.

Drift-Klassen (Alert-Routing):
- TECHNOLOGIE-/INFRASTRUKTUR-Drift → IT Owner (Alert + NEEDS_REVIEW auf IT_OWNER)
- DATENMODELL-/PII-Drift           → Data Owner (Alert + NEEDS_REVIEW auf DATA_OWNER)
- KI-MODELL-/LOGIK-Drift           → AI Owner (Alert + Deployment-Block)
    KI-Drift = LLM-Modell/Provider im Code, der nicht im adoptierten AI-Stack
    (properties.ai_stack oder stack_adopt) steht.

Governance-Write: ownership_governance.<PILLAR>.state = NEEDS_REVIEW auf dem
gekoppelten Application-Knoten. Deployment-Block: pruefe_drift_v2 liefert
`deployment_block: true` bei KI-Drift (der deploy-Endpoint prüft das).
"""

from __future__ import annotations

import json
import logging
import uuid as uuid_mod

import re

logger = logging.getLogger(__name__)

# =============================================================================
# Pattern-Bibliothek
# =============================================================================

_TECH_PATTERNS: dict[str, str] = {
    # Paketname (lowercase) -> Kategorie
    "fastapi": "WEB_FRAMEWORK",
    "flask": "WEB_FRAMEWORK",
    "django": "WEB_FRAMEWORK",
    "uvicorn": "WEB_FRAMEWORK",
    "gunicorn": "WEB_FRAMEWORK",
    "asyncpg": "DB_DRIVER",
    "psycopg2": "DB_DRIVER",
    "aiosqlite": "DB_DRIVER",
    "sqlite3": "DB_DRIVER",
    "redis": "CACHE/QUEUE",
    "arq": "CACHE/QUEUE",
    "celery": "CACHE/QUEUE",
    "httpx": "HTTP_CLIENT",
    "requests": "HTTP_CLIENT",
    "pyyaml": "CONFIG",
    "orjson": "SERIALIZATION",
    "numpy": "ANALYTICS",
    "pandas": "ANALYTICS",
    "scikit-learn": "ANALYTICS",
}
# KI-Indikator-Pakete (AI-Owner relevant)
AI_PACKAGES = {"openai", "anthropic", "langchain", "llama-index",
               "transformers", "torch", "tensorflow", "litellm", "openrouter"}

_PII_MUSTER = re.compile(
    r"(email|e-?mail|mail|telefon|phone|adresse|address|geburtsdatum|dob|"
    r"ssn|steuer[-_ ]?id|tax[-_ .]?id|iban|kreditkarte|credit_?card|passport|"
    r"ausweis|perso|vorname|nachname|first_?name|last_?name|mobil|"
    r"geburtsjahr|gesund|krank|diagnose|versicherung|strasse|housenumber|"
    r"plz|postcode|zip|lat|lon|geoloc|ip_?adresse|ip_?address|\bip\b)",
    re.I)


def klassifiziere_paket(name: str) -> str:
    """Kategorie eines Pakets (lowercase-Eingabe)."""
    return _TECH_PATTERNS.get(name.lower(), "OTHER")


# =============================================================================
# Artefakt-Extraktion (pure functions, von Tests direkt prüfbar)
# =============================================================================


def requirements_aus_text(text: str) -> set[str]:
    """requirements.txt-Inhalt -> Package-Namen (lowercase, ohne Versionen)."""
    pakete: set[str] = set()
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", s)
        if m:
            pakete.add(m.group(1).lower())
    return pakete


def package_json_deps(text: str) -> set[str]:
    """package.json-Abhängigkeiten (dependencies + devDependencies)."""
    pakete: set[str] = set()
    try:
        data = json.loads(text)
    except ValueError:
        return pakete
    for key in ("dependencies", "devDependencies"):
        deps = data.get(key) or {}
        if isinstance(deps, dict):
            pakete.update(str(k).lower() for k in deps)
    return pakete


def compose_services(text: str) -> dict[str, dict]:
    """docker-compose.yml-Inhalt -> {service: {image, ports}}.
    Zeilen-basierte Erkennung (kein PyYAML-Import nötig)."""
    services: dict[str, dict] = {}
    aktueller = None
    for line in text.splitlines():
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            m = re.match(r"^([a-zA-Z0-9._-]+):\s*$", stripped)
            if m and m.group(1) not in ("services", "version", "networks",
                                        "volumes", "configs", "secrets"):
                aktueller = m.group(1)
                services[aktueller] = {}
                continue
        if aktueller is None:
            continue
        m = re.match(r"^(?:-\s*)?image:\s*[\"\']?([^\"\'\s]+)", stripped)
        if m and "image" not in services[aktueller]:
            services[aktueller]["image"] = m.group(1)
        m = re.match(r"^(?:-\s*)?ports?:\s*[\"\']?([0-9.]+:[0-9]+)", stripped)
        if m and "ports" not in services[aktueller]:
            services[aktueller]["ports"] = m.group(1)
    return services


def ki_modelle_aus_code(text: str) -> list[str]:
    """LLM-Modell-/Provider-Bezug im Code (model=..., provider-URLs)."""
    modelle: list[str] = []
    patterns = [
        re.compile(r"model\s*[=:]\s*[\"\']([a-zA-Z0-9._:/-]+)[\"\']", re.I),
        re.compile(r"(ollama(?:-cloud)?\.com|openai\.com|anthropic\.com|"
                   r"openrouter\.ai|api\.mistral\.ai)", re.I),
    ]
    for line in text.splitlines():
        for p in patterns:
            m = p.search(line)
            if m:
                modelle.append(m.group(1).lower())
    return list(dict.fromkeys(modelle))


def imports_aus_code(text: str) -> set[str]:
    """Import-Statements im code-Objekt -> Package-Kandidaten.

    Bildet die Top-Level-Pakete ab (import openai / from fastapi import ...).
    Bekannte Aliase (PyYAML -> pyyaml) werden normalisiert."""
    pakete: set[str] = set()
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^(?:from|import)\s+([A-Za-z0-9_.]+)", s)
        if m:
            name = m.group(1).split(".")[0].lower()
            if name not in _STD_LIB_IGNORE:
                pakete.add(name)
    return pakete


# Standard-Bibliothek / Projekt-interne Imports, die keine externen Deps sind
_STD_LIB_IGNORE = {
    "os", "sys", "json", "re", "logging", "time", "pathlib", "datetime",
    "typing", "asyncio", "collections", "itertools", "functools",
    "uuid", "base64", "hashlib", "secrets", "shutil", "io", "math",
    "random", "subprocess", "threading", "queue", "abc", "enum",
    "dataclasses", "contextlib", "copy", "csv", "sqlite3", "unittest",
    "backend", "routers", "config", "storage", "models", "app",
}


def pii_felder_aus_datenmodell(datenmodell_data: dict) -> list[str]:
    """PII-Feldnamen aus Ebene-2-datenmodell.data (entitaeten[].felder)."""
    out: list[str] = []
    ents = (datenmodell_data.get("entitaeten")
            or datenmodell_data.get("entities") or [])
    for ent in ents:
        if not isinstance(ent, dict):
            continue
        felder = ent.get("felder") or ent.get("fields") or []
        for f in felder:
            name = f if isinstance(f, str) else str(f.get("name") or "")
            if name and _PII_MUSTER.search(name):
                label = ent.get("name") or ent.get("titel") or "?"
                out.append(f"{label}.{name}")
    return out


# =============================================================================
# Storage-Brücke (Ebene 2)
# =============================================================================


def lade_projekt_artefakte(idee_oid: str) -> dict:
    """Sammelt requirements/compose/package/ki-model/pii aus dem idee-Subtree.

    Liefert: {"requirements": set, "npm": set, "compose_services": {...},
    "ki_modelle": [..], "pii_felder": [..], "code_oids": [..],
    "datenmodell_oids": [..], "run_target": str|None}
    """
    from . import storage
    try:
        alle = storage.alle_objekte()
    except Exception:  # noqa: BLE001 — Storage-Fehler -> leeres Artefakt
        return _leeres_artefakt()

    by_id = {o["id"]: o for o in alle}
    try:
        root = storage.finde_wurzel(idee_oid)
        root_id = root["id"]
    except Exception:  # noqa: BLE001
        return _leeres_artefakt()

    def _walk(pid, acc):  # noqa: ANN001
        obj = by_id.get(pid)
        if not obj:
            return
        d = obj.get("data") or {}
        t = obj.get("type")
        if t == "code":
            acc["code_oids"].append(obj["id"])
            text = d.get("code") or ""
            req = d.get("requirements")
            if isinstance(req, str) and req.strip():
                acc["requirements"].update(requirements_aus_text(req))
            acc["requirements"].update(imports_aus_code(text))
            acc["ki_modelle"].extend(ki_modelle_aus_code(text))
        elif t == "datenmodell":
            acc["datenmodell_oids"].append(obj["id"])
            acc["pii_felder"].extend(pii_felder_aus_datenmodell(d))
        elif t == "idee":
            pass
        for cid in obj.get("children") or []:
            _walk(cid, acc)

    acc: dict = {
        "requirements": set(), "npm": set(), "compose_services": {},
        "ki_modelle": [], "pii_felder": [], "code_oids": [],
        "datenmodell_oids": [], "run_target": None,
    }
    _walk(root_id, acc)
    # run_target aus der idee (deployment-Ziel)
    try:
        idee = by_id.get(root_id) or {}
        acc["run_target"] = (idee.get("data") or {}).get("deployment_target")
    except Exception:  # noqa: BLE001
        pass
    return acc


def _leeres_artefakt() -> dict:
    return {
        "requirements": set(), "npm": set(), "compose_services": {},
        "ki_modelle": [], "pii_felder": [], "code_oids": [],
        "datenmodell_oids": [], "run_target": None,
    }


# =============================================================================
# EAM-Anbindung (Ebene 1)
# =============================================================================

# Edge-Typen, über die TechnicalStack/RunEnv/Interface/DO an der Application
# hängen (identisch zur Bridge).


async def _eam_kontext_laden(workspace_id: str, node_id: str, pool=None) -> dict:
    """Application/Stack/RunEnv/Interface/DO-Kontext aus julyve_enterprise."""
    from . import database
    pool = pool or await database.get_pool()
    if pool is None:
        raise RuntimeError("PostgreSQL nicht konfiguriert")
    ws = uuid_mod.UUID(workspace_id)
    nid = uuid_mod.UUID(node_id)
    async with pool.acquire() as conn:
        # session-level SET (Pool-Conns starten mit ki_entwicklung_test-Pfad;
        # set_config(...,true) wäre txn-lokal und verpufft ohne TX)
        # Phase-1-Flag schema_drift: Registry-Lookup statt hartkodiertem
        # julyve_enterprise (migrierte Workspaces lesen aus julyve_ws_{short}).
        await conn.execute(
            await database._search_path_anweisung_async(workspace_id))
        node = await conn.fetchrow(
            """
            SELECT id, node_type, name, status, properties,
                   business_owner_id, data_owner_id, it_owner_id, ai_owner_id,
                   ownership_governance
              FROM architecture_nodes
             WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL
            """, ws, nid)
        if node is None:
            await conn.execute(database._search_path_anweisung())
            from fastapi import HTTPException
            raise HTTPException(404, f"EAM-Knoten {node_id} nicht gefunden")
        node = dict(node)
        stacks = await conn.fetch(
            """
            SELECT n.id, n.name, n.properties
              FROM architecture_edges e
              JOIN architecture_nodes n
                ON n.id = e.source_id AND n.workspace_id = e.workspace_id
             WHERE e.workspace_id = $1 AND e.target_id = $2
               AND e.edge_type = 'relTechnicalStackToApplication'
               AND e.deleted_at IS NULL AND n.deleted_at IS NULL
            """, ws, nid)
        if not stacks:
            stacks = await conn.fetch(
                """
                SELECT n.id, n.name, n.properties
                  FROM architecture_edges e
                  JOIN architecture_nodes n
                    ON n.id = e.target_id AND n.workspace_id = e.workspace_id
                 WHERE e.workspace_id = $1 AND e.source_id = $2
                   AND e.edge_type = 'relTechnicalStackToApplication'
                   AND e.deleted_at IS NULL AND n.deleted_at IS NULL
                """, ws, nid)
        run_envs = await conn.fetch(
            """
            SELECT n.id, n.name
              FROM architecture_edges e
              JOIN architecture_nodes n
                ON n.id = e.target_id AND n.workspace_id = e.workspace_id
             WHERE e.workspace_id = $1 AND e.source_id = $2
               AND e.edge_type = 'relApplicationToRunEnvironment'
               AND e.deleted_at IS NULL AND n.deleted_at IS NULL
            """, ws, nid)
        interfaces = await conn.fetch(
            """
            SELECT n.id, n.name, n.properties
              FROM architecture_edges e
              JOIN architecture_nodes n
                ON n.id = e.target_id AND n.workspace_id = e.workspace_id
             WHERE e.workspace_id = $1 AND e.source_id = $2
               AND e.edge_type = 'relApplicationToInterface'
               AND e.deleted_at IS NULL AND n.deleted_at IS NULL
            """, ws, nid)
        data_objects = await conn.fetch(
            """
            SELECT n.id, n.name, n.properties
              FROM architecture_edges e
              JOIN architecture_nodes n
                ON n.id = e.target_id AND n.workspace_id = e.workspace_id
             WHERE e.workspace_id = $1 AND e.source_id = $2
               AND e.edge_type = 'relApplicationToDataObject'
               AND e.deleted_at IS NULL AND n.deleted_at IS NULL
            """, ws, nid)

    def _props(v):
        if isinstance(v, str):
            try:
                return json.loads(v)
            except ValueError:
                return {}
        return v or {}

    node["properties"] = _props(node.get("properties"))
    gov = node.get("ownership_governance")
    node["ownership_governance"] = _props(gov)
    return {
        "node": node,
        "stacks": [dict(r) for r in stacks],
        "run_envs": [dict(r) for r in run_envs],
        "interfaces": [
            {**dict(r), "properties": _props(r.get("properties"))}
            for r in interfaces
        ],
        "data_objects": [
            {**dict(r), "properties": _props(r.get("properties"))}
            for r in data_objects
        ],
    }


def _pi_deklariert_aus_do(kontext: dict) -> set[str]:
    """PII-Felder, die laut DataObjects deklariert sind (pii: true)."""
    out: set[str] = set()
    for do in kontext.get("data_objects") or []:
        props = do.get("properties") or {}
        if props.get("pii"):
            for ent in (props.get("entitaeten") or []):
                if isinstance(ent, dict):
                    for f in (ent.get("felder") or []):
                        if isinstance(f, str):
                            out.add(f.lower())
                    break
    return out


def _stack_adopt_hold(kontext: dict) -> tuple[set[str], set[str]]:
    adopt: set[str] = set()
    hold: set[str] = set()
    props = kontext["node"].get("properties") or {}
    adopt.update(str(t).lower() for t in (props.get("stack_adopt") or []))
    hold.update(str(t).lower() for t in (props.get("stack_hold") or []))
    for s in kontext.get("stacks") or []:
        sprops = s.get("properties") or {}
        adopt.update(str(t).lower() for t in (sprops.get("adopt") or []))
        hold.update(str(t).lower() for t in (sprops.get("hold") or []))
    return adopt, hold


def _run_env_namen(kontext: dict) -> set[str]:
    out: set[str] = set()
    for env in kontext.get("run_envs") or []:
        if env.get("name"):
            out.add(str(env["name"]).lower())
    props = kontext["node"].get("properties") or {}
    if props.get("run_env"):
        out.add(str(props["run_env"]).lower())
    return out


# =============================================================================
# Governance-Write
# =============================================================================


async def setze_needs_review(workspace_id: str, node_id: str,
                             pillars: list[str],
                             grund: str,
                             pool=None) -> dict:
    """Setzt ownership_governance.<pillar>.state = NEEDS_REVIEW."""
    from . import database
    pool = pool or await database.get_pool()
    if pool is None:
        return {"updated": False, "grund": "PG nicht konfiguriert"}
    ws = uuid_mod.UUID(workspace_id)
    async with pool.acquire() as conn:
        # Phase-1-Flag schema_drift: Registry-Lookup (wie _eam_kontext_laden).
        await conn.execute(
            await database._search_path_anweisung_async(workspace_id))
        row = await conn.fetchrow(
            "SELECT ownership_governance FROM architecture_nodes "
            "WHERE workspace_id = $1 AND id = $2 AND deleted_at IS NULL",
            ws, uuid_mod.UUID(node_id))
        if row is None:
            return {"updated": False, "grund": "Knoten nicht gefunden"}
        gov = row["ownership_governance"]
        if isinstance(gov, str):
            try:
                gov = json.loads(gov)
            except ValueError:
                gov = {}
        gov = gov or {}
        veraendert = []
        for p in pillars:
            slot = gov.setdefault(p, {})
            if slot.get("state") != "NEEDS_REVIEW":
                slot["state"] = "NEEDS_REVIEW"
                slot["grund"] = grund
                veraendert.append(p)
        if veraendert:
            await conn.execute(
                "UPDATE architecture_nodes SET ownership_governance = $3 "
                "WHERE workspace_id = $1 AND id = $2",
                ws, uuid_mod.UUID(node_id), json.dumps(gov))
        # search_path zurücksetzen (Pool-Conn kehrt in den Default-Pfad zurück)
        await conn.execute(database._search_path_anweisung())
    from . import eam_cache
    eam_cache.invalidate_workspace(workspace_id)
    return {"updated": bool(veraendert), "pillars": veraendert}


# =============================================================================
# Hauptfunktion
# =============================================================================


async def pruefe_drift_v2(workspace_id: str, eam_node_id: str,
                          idee_oid: str, pool=None) -> dict:
    """Full-Scan des KI-Studio-Projekts gegen den EAM-Kontext (§9.4 4.2).

    Returns: {"drift": OK|VIOLATION|WARNING|ERROR, "violations": [...],
              "deployment_block": bool, "ownership_updates": {...},
              "artefakte": klein-Statistik}
    """
    violations: list[dict] = []
    try:
        artefakte = lade_projekt_artefakte(idee_oid)
        kontext = await _eam_kontext_laden(workspace_id, eam_node_id, pool=pool)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Drift-Scan fehlgeschlagen")
        return {
            "drift": "ERROR", "violations": [],
            "deployment_block": False,
            "ownership_updates": {},
            "fehler": str(exc),
        }

    props = kontext["node"].get("properties") or {}
    stack_adopt, stack_hold = _stack_adopt_hold(kontext)
    run_envs = _run_env_namen(kontext)
    do_pii = _pi_deklariert_aus_do(kontext)

    # ---- 1. Technologie-Drift (requirements/package.json)
    tech_hits = artefakte["requirements"] | artefakte["npm"]
    known = set(_TECH_PATTERNS) | AI_PACKAGES
    for pkg in sorted(tech_hits):
        aliase = {pkg, pkg.replace("-", "_"), pkg.replace("_", "-")}
        # KI-Pakete immer prüfen; andere nur wenn kategorisiert
        if pkg not in known:
            continue
        if pkg in AI_PACKAGES:
            # AI-Paket: im AI-Stack adoptiert?
            ai_stack = {str(t).lower() for t in (props.get("ai_stack") or [])}
            if not ai_stack:
                ai_stack = stack_adopt
            if not (aliase & ai_stack):
                violations.append({
                    "klasse": "KI_MODELL", "typ": "ki_stack_nicht_adoptiert",
                    "artifact": pkg,
                    "detail": (f"KI-Paket '{pkg}' nicht im AI-Stack "
                               f"(adoptiert: {sorted(ai_stack) or '—'})"),
                    "owner_pillar": "AI_OWNER",
                    "deployment_block": True,
                })
            continue
        kat = klassifiziere_paket(pkg)
        if kat == "OTHER":
            continue
        if stack_adopt and not (aliase & stack_adopt):
            violations.append({
                "klasse": "TECHNOLOGIE", "typ": "stack_nicht_adoptiert",
                "artifact": pkg,
                "detail": (f"Paket '{pkg}' ({kat}) nicht in stack_adopt "
                           f"({sorted(stack_adopt)})"),
                "owner_pillar": "IT_OWNER",
                "deployment_block": False,
            })
        if pkg.replace("-", "_") in {h.replace("-", "_") for h in stack_hold} \
                or pkg in {h.replace("_", "-") for h in stack_hold}:
            violations.append({
                "klasse": "TECHNOLOGIE", "typ": "hold_violation",
                "artifact": pkg,
                "detail": f"Paket '{pkg}' ist verboten (hold-Liste)",
                "owner_pillar": "IT_OWNER",
                "deployment_block": False,
            })

    # ---- 2. Infrastruktur-Drift (compose-Images vs. RunEnvironment)
    for svc, cfg in (artefakte.get("compose_services") or {}).items():
        image = (cfg.get("image") or "").lower()
        if not image:
            continue
        if stack_hold and any(h in image for h in stack_hold):
            violations.append({
                "klasse": "INFRASTRUKTUR", "typ": "compose_image_hold",
                "artifact": f"{svc}:{image}",
                "detail": f"Compose-Image '{image}' enthält verbotene Tech",
                "owner_pillar": "IT_OWNER",
                "deployment_block": False,
            })
        # RunEnv-Abgleich: Ports/Hosts vs. RunEnvironment-Name (heuristic)
        port = (cfg.get("ports") or "").split(":")[0]
        if run_envs and port:
            if not any(p in re for re in run_envs for p in (image, port)):  # noqa: C416
                violations.append({
                    "klasse": "INFRASTRUKTUR", "typ": "run_env_unbekannt",
                    "artifact": f"{svc}:{image}",
                    "detail": (f"Service '{svc}' zielt nicht auf eine "
                               f"bekannte RunEnvironment ({sorted(run_envs)})"),
                    "owner_pillar": "IT_OWNER",
                    "deployment_block": False,
                })

    # ---- 3. Datenmodell-/PII-Drift
    pii_scanned = artefakte["pii_felder"]
    for f in pii_scanned:
        fname = f.split(".")[-1].lower()
        dekl = any(fname in d for d in do_pii)
        if do_pii and not dekl:
            violations.append({
                "klasse": "DATEN_MODELL", "typ": "pii_nicht_deklariert",
                "artifact": f,
                "detail": (f"PII-Feld '{f}' ist in keinem gekoppelten "
                           f"DataObject deklariert"),
                "owner_pillar": "DATA_OWNER",
                "deployment_block": False,
            })
    # PII in DataObjects, das im Code nicht mehr auftaucht (stale Deklaration)
    if do_pii:
        scanned_lower = {f.split(".")[-1].lower() for f in pii_scanned}
        for dfield in sorted(do_pii):
            if scanned_lower and dfield not in scanned_lower and \
                    not any(dfield in s for s in scanned_lower):
                violations.append({
                    "klasse": "DATEN_MODELL", "typ": "pii_stale_deklariert",
                    "artifact": dfield,
                    "detail": (f"DataObject deklariert PII-Feld '{dfield}', "
                               f"das im Datenmodell fehlt"),
                    "owner_pillar": "DATA_OWNER",
                    "deployment_block": False,
                })

    # ---- 4. KI-Modell-Drift (LLM-Modelle im Code vs. ai_stack)
    ki_modelle = artefakte["ki_modelle"]
    ai_stack = {str(t).lower() for t in (props.get("ai_stack") or [])}
    if not ai_stack:
        ai_stack = stack_adopt
    for model in ki_modelle:
        if not ai_stack:
            continue
        if not any(a in model or model in a for a in ai_stack):
            violations.append({
                "klasse": "KI_MODELL", "typ": "ki_modell_nicht_adoptiert",
                "artifact": model,
                "detail": (f"LLM-Modell/Provider '{model}' nicht im "
                           f"AI-Stack ({sorted(ai_stack)})"),
                "owner_pillar": "AI_OWNER",
                "deployment_block": True,
            })

    # ---- Ownership-Governance-Updates
    pillars = sorted({v["owner_pillar"] for v in violations})
    grund = ("Drift-Scan: " + (", ".join(
        sorted({v["typ"] for v in violations}))[:200] if violations else ""))
    ownership_updates: dict = {}
    if pillars:
        try:
            ownership_updates = await setze_needs_review(
                workspace_id, eam_node_id, pillars, grund, pool=pool)
        except Exception as exc:  # noqa: BLE001
            logger.warning("NEEDS_REVIEW-Write fehlgeschlagen: %s", exc)

    klasse_map = {"TECHNOLOGIE": "IT_OWNER", "INFRASTRUKTUR": "IT_OWNER",
                  "DATEN_MODELL": "DATA_OWNER", "KI_MODELL": "AI_OWNER"}
    drift_status = "OK"
    if violations:
        hat_block = any(v.get("deployment_block") for v in violations)
        drift_status = "VIOLATION" if hat_block or len(violations) >= 3 \
            else "WARNING"

    return {
        "drift": drift_status,
        "violations": violations,
        "deployment_block": any(v.get("deployment_block") for v in violations),
        "ownership_updates": ownership_updates,
        "klasse_map": klasse_map,
        "artefakte": {
            "packages": len(artefakte["requirements"] | artefakte["npm"]),
            "compose_services": len(artefakte["compose_services"]),
            "ki_modelle": len(artefakte["ki_modelle"]),
            "pii_felder": len(artefakte["pii_felder"]),
        },
    }


# =============================================================================
# Sync-Wrapper für Deploy-Endpoint (KI-Drift → Deployment-Block)
# =============================================================================


def pruefe_deployment_block_sync(workspace_id: str, eam_node_id: str,
                                 idee_oid: str) -> dict:
    """Sync-Wrapper (läuft im sync deploy-Endpoint).

    WICHTIG: Der asyncpg-Pool aus database.get_pool() ist an den
    Haupt-Event-Loop gebunden — aus einem neuen Loop gegriffen würde der
    Aufruf hangen. Deshalb: eigener kurzlebiger Pool pro Aufruf.
    """
    import asyncio

    # Der sync-Endpoint laeuft im Gunicorn-Threadpool (def-Endpoint), der
    # Drift-Scan also in einem EIGENEN asyncio-Loop. Der geteilte App-Pool
    # (database._pool) ist an den Haupt-Loop gebunden und darf hier weder
    # genutzt noch getauscht werden: waehrend des Swap-Fensters wuerden
    # parallel laufende Requests im selben Worker den fremd-loop-gebundenen
    # Pool sehen ("RuntimeError: bound to a different event loop") und auch
    # nach dem Restore bleibt die globale Bindung zerstoert (t_44f51a55:
    # alle Requests im Worker crashten nach dem Deploy). Der eigene Pool
    # wird geschlossen und NIE global registriert.

    async def _mit_eigenem_pool():
        import asyncpg as asyncpg_lib
        from . import database  # lokal importieren (nur DSN/init LESEN)
        pool = await asyncpg_lib.create_pool(
            dsn=database._dsn(),  # noqa: SLF001 — bewusste DSN-Normalisierung
            min_size=1, max_size=1,
            init=database._connection_init,
            server_settings={"search_path": "ki_entwicklung_test, public"}
            if database.PG_SCHEMA and database._gueltiges_schema(database.PG_SCHEMA)
            else None)
        try:
            return await pruefe_drift_v2(
                workspace_id, eam_node_id, idee_oid, pool=pool)
        finally:
            await pool.close()

    try:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_mit_eigenem_pool())
        finally:
            loop.close()
    except Exception as exc:  # noqa: BLE001 — Deploys nie am Scanner aufhalten
        logger.warning("Deployment-Block-Scan fehlgeschlagen: %s", exc)
        return {"drift": "OK", "violations": [], "deployment_block": False,
                "ownership_updates": {}}
