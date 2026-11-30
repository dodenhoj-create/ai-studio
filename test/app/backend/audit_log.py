# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Audit-Log (Phase 1 MVP, 'Secure by Design' v1.1 Saeule 4).

JSON-File-basierte, append-only Implementierung fuer den Test-Container
(Phase 2 migriert auf PostgreSQL / WORM). Layout:

    /app/data/audit_logs/<WORKSPACE_ID>.jsonl   (JSON Lines, eine Event/Zeile)

Regeln:
- Append-only: nie veraendern oder loeschen (Crypto-Shredding macht das
  spaeter unlesbar, das File selbst bleibt unangetastet).
- Pseudonymisierung (DSGVO, 99_argon_review): der Actor wird IMMER als
  user_id-UUID geloggt, nie als Klartext-Name. Wird der Router mit "Julian"
  o.ae. aufgerufen, leitet dieses Modul daraus einen deterministischen
  Pseudonym-UUID ab (SHA-256-basiert, stabile Zuordnung pro Actor).
- Ein Event pro Zeile (compact JSON, garantiert ohne Zeilenumbruch in den
  Werten), damit JSONL-Reader nie brechen.

ASCII-only Modul (Projekt-Konvention, vgl. generators/compliance_generator.py).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger(__name__)

# Basis-Pfad: im Container /app/data; ueberschreibbar fuer lokale Tests.
_AUDIT_DIR = os.environ.get("KI_AUDIT_LOG_DIR", "/app/data/audit_logs")

# Namespace, damit Actor-Pseudonyme NICHT ueber Systeme hinweg rueckrechenbar
# sind (anders als der generische DNS-Namespace). Intern, fest verdrahtet.
_PSEUDONYM_NAMESPACE = "89f6a3a0-3a2f-4e4e-9b0b-1c1d2e3f4a5b"

_SEVERITIES = ("info", "warn", "error")

# Details defensiv kappen, damit kein Event das File sprengen kann.
_MAX_DETAILS_BYTES = 16_000


# Globale Sperre: FastAPI faehrt sync-Endpoints im Threadpool aus, mehrere
# gleichzeitige Schreibzugriffe duerfen keine verschränkten Zeilen ergeben.
_LOCK = threading.Lock()


def pseudonymisiere(user_id: str) -> str:
    """Actor pseudonymisieren (Saeule 4: 'nie Klarnamen').

    - echte user_id-UUIDs gehen unveraendert durch
    - Klartext (Name, E-Mail, 'user', ...) wird deterministisch zu einem
      UUID-Pseudonym gehasht — gleicher Actor => gleiche ID im Log
    - leer/None => Pseudonym aus dem leeren String (kein Identitaets-Hinweis)
    """
    text = str(user_id or "").strip()
    try:
        uuid.UUID(text)
        return text  # bereits eine UUID -> unveraendert (pseudonym)
    except ValueError:
        pass
    seed = f"{_PSEUDONYM_NAMESPACE}::{text.lower()}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    # Formatkonforme UUID aus dem Digest (Version/Determinismus egal,
    # Eindeutigkeit pro Actor reicht).
    return f"{digest[0:8]}-{digest[8:12]}-{digest[12:16]}-{digest[16:20]}-{digest[20:32]}"


def _bereinige_workspace_id(workspace_id: str) -> str:
    """Pfad-sicherer Dateiname: nur [A-Za-z0-9_-], max 64 Zeichen.

    Path-Traversal-Schutz (../) und fremde Sonderzeichen werden deterministisch
    gehasht, sodass die Zuordnung pro Workspace stabil bleibt.
    """
    text = str(workspace_id or "default").strip()
    if not text:
        text = "default"
    if len(text) <= 64 and re.fullmatch(r"[A-Za-z0-9_-]+", text):
        return text
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
    return f"ws_{digest}"


def _basis_dir() -> str:
    return _AUDIT_DIR


def log_event(workspace_id: str, actor: str, action: str,
              details: Any | None = None, severity: str = "info") -> dict:
    """Einen Audit-Event anhaengen (append-only JSONL) und das Event returnen.

    severity: 'info' | 'warn' | 'error' (unbekannt -> info).
    details: alles JSON-Serialisierbare (dict/list/scalar); nicht-serialisierbare
    Werte fallen auf str() zurueck, damit nie ein Event verloren geht.
    """
    pseudonym = pseudonymisiere(actor)
    if severity not in _SEVERITIES:
        severity = "info"
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                     .replace("+00:00", "Z"),
        "workspace_id": str(workspace_id or "default"),
        "actor_id": pseudonym,          # IMMER UUID-Pseudonym, nie Klartext
        "action": str(action or "unbekannt"),
        "severity": severity,
        "details": _details_sicher(details),
    }
    zeile = json.dumps(event, ensure_ascii=False, default=str,
                       separators=(",", ":"))
    dateiname = _bereinige_workspace_id(workspace_id)
    os.makedirs(_AUDIT_DIR, exist_ok=True)
    pfad = os.path.join(_AUDIT_DIR, f"{dateiname}.jsonl")
    with _LOCK:
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(zeile + "\n")
    # Log-Zeile enthaelt NUR Pseudonym-Daten (keine details-Ausgabe).
    log.info("[audit] ws=%s action=%s severity=%s",
             dateiname, event["action"], severity)
    return event


def read_events(workspace_id: str, limit: int = 50) -> list[dict]:
    """Die letzten `limit` Events des Workspaces, neueste zuerst.

    Kaputte Zeilen (manuell editiertes File) werden uebersprungen — ein
    defekter Eintrag bricht die History nicht.
    """
    limit = max(1, min(int(limit or 50), 500))
    dateiname = _bereinige_workspace_id(workspace_id)
    pfad = os.path.join(_AUDIT_DIR, f"{dateiname}.jsonl")
    if not os.path.exists(pfad):
        return []
    events: list[dict] = []
    with _LOCK:
        with open(pfad, "r", encoding="utf-8") as f:
            zeilen = f.readlines()
    for zeile in reversed(zeilen):  # neueste zuerst
        zeile = zeile.strip()
        if not zeile:
            continue
        try:
            events.append(json.loads(zeile))
        except json.JSONDecodeError:
            continue
        if len(events) >= limit:
            break
    return events


def _details_sicher(details: Any | None) -> Any:
    """Details JSON-sicher machen: nicht-serialisierbar -> str, groesse-kappt."""
    try:
        json.dumps(details, ensure_ascii=False, default=str)
        roh = details
    except (TypeError, ValueError):
        roh = str(details)
    if roh is None:
        return None
    als_text = json.dumps(roh, ensure_ascii=False, default=str)
    if len(als_text.encode("utf-8")) > _MAX_DETAILS_BYTES:
        return {"truncated_text": als_text[:_MAX_DETAILS_BYTES]}
    return roh
