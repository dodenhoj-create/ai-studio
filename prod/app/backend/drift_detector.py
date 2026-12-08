# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Architecture Drift Detector (konzept_julyve_005 §7.1).

Vergleicht Ebene-2-Code (data.stack, data.sprache, requirements) mit den
Ebene-1-Guardrails (Application/ITArchitecture/TechnicalStack) und meldet
Drift-Violations.

 drift_violation types:
 - stack_violation: Verwendete Technologie nicht in Adopt-Liste
 - hold_violation: Verwendete Technologie ist in Hold-Liste (verboten)
 - run_env_violation: Deployment-Ziel weicht von RunEnvironment ab
 - pii_drift: Neue PII-Felder nicht im DataObject deklariert
"""

import re
from typing import Any

from . import storage


def _lade_guardrails(oid: str) -> dict[str, Any]:
    """Guardrails eines EAM-Objekts laden (Application, ITArchitecture, TechnicalStack).

    Gibt ein vereinheitlichtes Dict zurück:
    {
        "stack_adopt": [...], "stack_hold": [...],
        "run_env": "azure-eu-central",
        "interfaces": [...],
        "owners": {"business": ..., "data": ..., "it": ..., "ai": ...},
    }
    """
    obj = storage.lade_objekt(oid)
    data = obj.get("data") or {}
    guardrails = data.get("guardrails") or {}

    # Fallback: Guardrails direkt aus data-Feldern (TechnicalStack)
    if obj.get("type") == "technical_stack":
        guardrails = {
            "stack_adopt": data.get("adopt", []),
            "stack_hold": data.get("hold", []),
            "run_env": data.get("run_env", ""),
            "interfaces": data.get("interfaces", []),
            "owners": data.get("owners", {}),
        }

    return {
        "stack_adopt": guardrails.get("stack_adopt", []),
        "stack_hold": guardrails.get("stack_hold", []),
        "run_env": guardrails.get("run_env", ""),
        "interfaces": guardrails.get("interfaces", []),
        "owners": guardrails.get("owners", {}),
    }


def _finde_eam_kontext(oid: str) -> dict[str, Any] | None:
    """EAM-Kontext für ein Ebene-2-Objekt finden.

    Sucht vom Objekt aus nach oben (parent-Kette) nach verknüpften
    Application/ITArchitecture-Objekten. Nutzt data.linked_idee_id bzw.
    data.linked_application_id / data.linked_it_architecture_id.
    """
    # Direkte Verknüpfung am Objekt?
    obj = storage.lade_objekt(oid)
    data = obj.get("data") or {}

    # 1. Explizite Verknüpfung am Objekt selbst
    if data.get("linked_application_id"):
        app = storage.lade_objekt(data["linked_application_id"])
        return {"application": app, "via": "linked_application_id"}
    if data.get("linked_it_architecture_id"):
        arch = storage.lade_objekt(data["linked_it_architecture_id"])
        return {"it_architecture": arch, "via": "linked_it_architecture_id"}

    # 2. Verknüpfung über die Wurzel (idee → application)
    wurzel = storage.finde_wurzel(oid)
    w_data = wurzel.get("data") or {}
    if w_data.get("linked_application_id"):
        app = storage.lade_objekt(w_data["linked_application_id"])
        return {"application": app, "via": "wurzel_linked_application_id"}
    if w_data.get("linked_it_architecture_id"):
        arch = storage.lade_objekt(w_data["linked_it_architecture_id"])
        return {"it_architecture": arch, "via": "wurzel_linked_it_architecture_id"}

    # 3. Suche über parent-Kette: application/it_architecture als Elternteil?
    # (EAM-Objekte können Wurzeln sein und idee als Kind haben)
    current = obj
    for _ in range(20):  # Sicherheits-Limit
        parent_id = current.get("parent")
        if not parent_id:
            break
        try:
            parent = storage.lade_objekt(parent_id)
        except storage.ObjektNichtGefunden:
            break
        if parent.get("type") in ("application", "it_architecture"):
            return {
                parent["type"]: parent,
                "via": f"parent_{parent['type']}",
            }
        current = parent

    return None


def _extrahiere_stack_aus_code(code_obj: dict) -> list[str]:
    """Technologie-Stack aus einem code-Objekt extrahieren.

    Sucht in data.code / data.pfad-Inhalt nach bekannten Patterns:
    - requirements.txt: paket==version
    - docker-compose.yml: image: postgres:16
    - package.json: "react": "^18"
    - Python-Imports: import fastapi, from pydantic
    """
    stack: set[str] = set()
    data = code_obj.get("data") or {}

    # 1. Expliziter data.stack (höchste Priorität)
    if data.get("stack"):
        if isinstance(data["stack"], list):
            stack.update(str(s).lower() for s in data["stack"])
        elif isinstance(data["stack"], str):
            stack.add(data["stack"].lower())

    # 2. Sprache aus data.sprache
    if data.get("sprache"):
        stack.add(data["sprache"].lower())

    # 3. Code-Inhalt analysieren
    code = data.get("code", "")
    if not code and data.get("pfad"):
        # Datei von Disk lesen
        from .config import APP_DIR
        pfad = data["pfad"].replace("\\", "/")
        abs_pfad = (APP_DIR / pfad).resolve()
        if abs_pfad.is_file():
            code = abs_pfad.read_text(encoding="utf-8", errors="replace")

    if code:
        # requirements.txt Pattern: paket==version, paket>=version, paket
        # Nur Zeilen die wie ein Paket-Specifier aussehen (kein Code!)
        for match in re.finditer(r'^([a-zA-Z0-9][a-zA-Z0-9_-]*)\s*(?:[=<>!~]|$)', code, re.MULTILINE):
            paket = match.group(1).lower()
            # Nur wenn es nicht wie ein Python-Keyword aussieht
            if paket not in ('import', 'from', 'def', 'class', 'return', 'if', 'else',
                            'elif', 'for', 'while', 'try', 'except', 'finally', 'with',
                            'as', 'pass', 'break', 'continue', 'and', 'or', 'not',
                            'in', 'is', 'lambda', 'yield', 'raise', 'assert', 'del',
                            'global', 'nonlocal', 'async', 'await', 'print', 'app',
                            'logger', 'log', 'self', 'cls', 'true', 'false', 'none'):
                stack.add(paket)

        # docker-compose image Pattern
        for match in re.finditer(r'image:\s*([a-zA-Z0-9_/-]+):', code):
            image = match.group(1).lower()
            stack.add(image.split('/')[-1])  # postgres:16 -> postgres

        # import/from Pattern (Python)
        for match in re.finditer(r'(?:import|from)\s+([a-zA-Z0-9_]+)', code):
            modul = match.group(1).lower()
            if modul not in ('os', 'sys', 're', 'json', 'pathlib', 'typing',
                             'datetime', 'uuid', 'abc', 'enum', 'dataclasses',
                             'collections', 'functools', 'itertools', 'math',
                             'random', 'string', 'io', 'time', 'warnings',
                             'contextlib', 'copy', 'glob', 'shutil', 'subprocess',
                             'tempfile', 'threading', 'multiprocessing', 'asyncio',
                             'concurrent', 'queue', 'socket', 'ssl', 'http',
                             'urllib', 'email', 'html', 'xml', 'csv', 'sqlite3',
                             'gzip', 'zipfile', 'tarfile', 'hashlib', 'hmac',
                             'secrets', 'base64', 'binascii', 'struct', 'codecs',
                             'pickle', 'shelve', 'dbm', 'ctypes', 'platform',
                             'errno', 'signal', 'resource', 'syslog', 'argparse',
                             'getopt', 'logging', 'getpass', 'curses', 'pty',
                             'tty', 'termios', 'fcntl', 'pipes', 'posix',
                             'pwd', 'grp', 'spwd', 'crypt', 'nis', 'nisplus',
                             'nntplib', 'smtplib', 'poplib', 'imaplib', 'ftplib',
                             'telnetlib', 'gopherlib', 'httplib', 'urlparse',
                             'xmlrpclib', 'simplejson', 'anyjson', 'ujson',
                             'bson', 'msgpack', 'protobuf', 'thrift', 'avro',
                             'parquet', 'orc', 'arrow', 'feather', 'fastparquet',
                             'pyarrow', 'pandas', 'numpy', 'scipy', 'sklearn',
                             'tensorflow', 'torch', 'keras', 'jax', 'flax',
                             'optax', 'haiku', 'dm', 'trax', 't5', 'bert',
                             'transformers', 'tokenizers', 'datasets', 'evaluate',
                             'accelerate', 'deepspeed', 'fairscale', 'megatron',
                             'colossalai', 'lightning', 'pytorch_lightning',
                             'ignite', 'fastai', 'kornia', 'timm', 'albumentations',
                             'opencv', 'pillow', 'imageio', 'skimage', 'matplotlib',
                             'seaborn', 'plotly', 'bokeh', 'altair', 'holoviews',
                             'datashader', 'panel', 'streamlit', 'gradio', 'dash',
                             'flask', 'django', 'fastapi', 'starlette', 'tornado',
                             'aiohttp', 'httpx', 'requests', 'urllib3', 'websocket',
                             'websockets', 'grpc', 'thrift', 'avro', 'kafka',
                             'pika', 'celery', 'rq', 'huey', 'dramatiq', 'apscheduler',
                             'schedule', 'croniter', 'watchdog', 'watchfiles',
                             'inotify', 'pyinotify', 'pathtools', 'send2trash',
                             'psutil', 'py-cpuinfo', 'gputil', 'nvidia-ml-py',
                             'pynvml', 'py3nvml', 'numba', 'cython', 'cffi',
                             'ctypes', 'swig', 'pybind11', 'cppimport', 'pyximport',
                             'pyx', 'pyxfile'):
                stack.add(modul)

        # package.json dependencies
        for match in re.finditer(r'"([^"]+)":\s*"[^"]*"', code):
            paket = match.group(1).lower()
            if not paket.startswith(('@types/', '@babel/', '@eslint/')):
                stack.add(paket)

    return sorted(stack)


def pruefe_drift(code_oid: str) -> dict[str, Any]:
    """Drift-Check für ein einzelnes code-Objekt.

    Vergleicht den Stack des Code-Objekts mit den Guardrails der verknüpften
    EAM-Objekte (Application/ITArchitecture/TechnicalStack).

    Returns:
        {
            "drift": "OK" | "VIOLATION" | "WARNING",
            "violations": [{"type": "...", "detail": "..."}],
            "stack": [...],  # erkannter Stack
            "guardrails": {...},  # angewandte Guardrails
            "eam_kontext": {...},  # verknüpftes EAM-Objekt
        }
    """
    code_obj = storage.lade_objekt(code_oid)
    if code_obj.get("type") != "code":
        return {"drift": "ERROR", "violations": [{"type": "wrong_type",
                "detail": f"Objekt ist kein code-Objekt: {code_obj.get('type')}"}]}

    # EAM-Kontext finden
    kontext = _finde_eam_kontext(code_oid)
    if not kontext:
        return {
            "drift": "WARNING",
            "violations": [{
                "type": "no_eam_context",
                "detail": "Kein verknüpftes EAM-Objekt gefunden — keine Guardrails anwendbar",
            }],
            "stack": _extrahiere_stack_aus_code(code_obj),
            "guardrails": {},
            "eam_kontext": None,
        }

    # Guardrails laden (Application hat Vorrang vor ITArchitecture)
    if "application" in kontext:
        guardrails = _lade_guardrails(kontext["application"]["id"])
        eam_obj = kontext["application"]
    else:
        guardrails = _lade_guardrails(kontext["it_architecture"]["id"])
        eam_obj = kontext["it_architecture"]

    stack = _extrahiere_stack_aus_code(code_obj)
    violations: list[dict[str, str]] = []

    # 1. Hold-Liste prüfen (verbotene Technologien)
    for tech in guardrails["stack_hold"]:
        if tech.lower() in stack:
            violations.append({
                "type": "hold_violation",
                "detail": f"Verbotene Technologie verwendet: {tech}",
            })

    # 2. Adopt-Liste prüfen (erlaubte Technologien)
    if guardrails["stack_adopt"]:
        for tech in stack:
            if tech not in [t.lower() for t in guardrails["stack_adopt"]]:
                # Ausnahmen: Standard-Bibliotheken, YAML, JSON, etc.
                if tech not in ('yaml', 'json', 'text', 'python', 'bash',
                                 'dockerfile', 'docker-compose', 'sh', 'sql',
                                 'typescript', 'javascript', 'html', 'css'):
                    violations.append({
                        "type": "stack_violation",
                        "detail": f"Technologie nicht in Adopt-Liste: {tech}",
                    })

    # 3. RunEnvironment prüfen
    if guardrails["run_env"]:
        run_env = guardrails["run_env"].lower()
        data = code_obj.get("data") or {}
        deploy_target = str(data.get("deploy_target", "")).lower()
        if deploy_target and deploy_target != run_env:
            violations.append({
                "type": "run_env_violation",
                "detail": f"Deployment-Ziel '{deploy_target}' != RunEnvironment '{run_env}'",
            })

    drift_status = "VIOLATION" if violations else "OK"
    if not violations and not guardrails["stack_adopt"]:
        drift_status = "WARNING"  # Keine Guardrails definiert

    return {
        "drift": drift_status,
        "violations": violations,
        "stack": stack,
        "guardrails": guardrails,
        "eam_kontext": {
            "id": eam_obj["id"],
            "type": eam_obj["type"],
            "title": eam_obj["title"],
            "via": kontext.get("via", ""),
        },
    }


def pruefe_projekt_drift(projekt_oid: str) -> dict[str, Any]:
    """Drift-Check für ein ganzes Projekt (alle code-Objekte).

    Geht den Baum von der Wurzel aus durch und prüft jedes code-Objekt.
    Aggregiert die Ergebnisse.
    """
    wurzel = storage.finde_wurzel(projekt_oid)
    alle_objekte = storage.alle_objekte()
    by_id = {o["id"]: o for o in alle_objekte}

    # Alle code-Objekte im Projekt finden
    def _finde_code(oid: str) -> list[str]:
        code_ids = []
        obj = by_id.get(oid)
        if not obj:
            return code_ids
        if obj.get("type") == "code":
            code_ids.append(oid)
        for kind_id in obj.get("children") or []:
            code_ids.extend(_finde_code(kind_id))
        return code_ids

    code_ids = _finde_code(wurzel["id"])
    ergebnisse = []
    violation_count = 0

    for cid in code_ids:
        res = pruefe_drift(cid)
        ergebnisse.append(res)
        if res["drift"] == "VIOLATION":
            violation_count += 1

    gesamt_status = "VIOLATION" if violation_count > 0 else "OK"
    if not code_ids:
        gesamt_status = "WARNING"

    return {
        "drift": gesamt_status,
        "anzahl_code_objekte": len(code_ids),
        "anzahl_violations": violation_count,
        "ergebnisse": ergebnisse,
        "projekt_id": wurzel["id"],
        "projekt_title": wurzel.get("title", ""),
    }


def triggere_closed_loop(idee_oid: str) -> dict[str, Any]:
    """Closed-Loop Trigger (konzept_julyve_005 §7.2).

    Wird aufgerufen, wenn ein idee-Objekt erfolgreich deployt wurde.
    Sucht verknüpfte EAM-Objekte und setzt deren Status:
    - Application → ACTIVE
    - ITArchitecture → BOARD_VERIFIED

    Returns:
        {
            "deployed_idee": idee_oid,
            "closed_loop_ausgeloest": bool,
            "aktualisiert": [{"id": ..., "type": ..., "status_alt": ..., "status_neu": ...}],
        }
    """
    idee = storage.lade_objekt(idee_oid)
    if idee.get("type") != "idee":
        return {
            "deployed_idee": idee_oid,
            "closed_loop_ausgeloest": False,
            "aktualisiert": [],
            "fehler": f"Objekt ist keine idee: {idee.get('type')}",
        }

    # EAM-Kontext suchen (über die Verknüpfung am idee-Objekt oder dessen Kindern)
    kontext = _finde_eam_kontext(idee_oid)
    if not kontext:
        return {
            "deployed_idee": idee_oid,
            "closed_loop_ausgeloest": False,
            "aktualisiert": [],
            "info": "Kein verknüpftes EAM-Objekt gefunden",
        }

    aktualisiert: list[dict[str, str]] = []

    # Application → ACTIVE
    if "application" in kontext:
        app_obj = kontext["application"]
        if app_obj.get("status") != "ACTIVE":
            alt = app_obj.get("status", "")
            storage.update_objekt(app_obj["id"], {"status": "ACTIVE"})
            aktualisiert.append({
                "id": app_obj["id"],
                "type": "application",
                "status_alt": alt,
                "status_neu": "ACTIVE",
            })

    # ITArchitecture → BOARD_VERIFIED
    if "it_architecture" in kontext:
        arch_obj = kontext["it_architecture"]
        if arch_obj.get("status") != "BOARD_VERIFIED":
            alt = arch_obj.get("status", "")
            storage.update_objekt(arch_obj["id"], {"status": "BOARD_VERIFIED"})
            aktualisiert.append({
                "id": arch_obj["id"],
                "type": "it_architecture",
                "status_alt": alt,
                "status_neu": "BOARD_VERIFIED",
            })

    return {
        "deployed_idee": idee_oid,
        "closed_loop_ausgeloest": len(aktualisiert) > 0,
        "aktualisiert": aktualisiert,
    }
