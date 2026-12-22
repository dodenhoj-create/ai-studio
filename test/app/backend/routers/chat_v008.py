# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""v008 Sidecar-Chat (Konzept julyve_ai_studio_gesamtkonzept_v008.md §1.5, §2.3, §3.1-3.3).

Persistenter Mehr-Session-Chat im Tenant-Schema:
- chat_sessions / chat_messages / chat_attachments (§1.5) — pro Workspace-Schema,
  idempotent beim ersten Zugriff angelegt (kein eigener Migration-Lauf nötig).
- Jede Chat-Interaktion läuft als A2A-Task an den Hermes-Sidecar
  (A2A_SIDECAR_URL) — NIEMALS direkt vom Browser an ein externes LLM (§3.1).
- Guardrails (§3.3): Policy-Filter auf eingehenden Nachrichten
  (POLICY_VIOLATION), Secret-Redaction auf Sidecar-Antworten, und die
  FORBIDDEN_TOOLS/ALLOWED_TOOLS-Liste reist als A2A-Metadaten mit.
- Jede Session erhält eine deterministische A2A-contextId
  (`chat-<session_id>`), damit jeder Chat sein eigenes Sidecar-Kontextfenster
  hat (§2.3: mehrere parallele Chats, eigener Kontext je Session).
- Kompakt-Prompt (~500 Tokens, §3.2) wird einmal je Session vorangestellt und
  in a2a_session_state vermerkt — kein monolithischer System-Prompt je Turn.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid as uuid_mod
from pathlib import Path
from typing import Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .. import a2a_client, config, database, queue
from ..auth_middleware import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat-v008"])

# =============================================================================
# Guardrails (Konzept §3.3 — verbindliche A2A-Constitution)
# =============================================================================

FORBIDDEN_TOOLS = [
    "env", "secret", "token", "password", "malware",
    "exploit", "illegal", "credential", "apikey", "private_key",
]
# Tools, die der Sidecar für den Plattform-Chat nutzen DARF (dokumentarisch im
# A2A-Metadaten-Header; die harte Durchsetzung passiert auf Sidecar-Seite).
ALLOWED_TOOLS = ["web_search", "execute_code", "git", "gbrain", "browser_readonly"]

# Secret-Exfiltrations-Detektor: Kombination aus Secret-Wort + Exfiltrations-Wort.
_SECRET_WOERTER = r"(env|environment|\.env|secret|token|password|passwort|api[-_ ]?key|credential|privat(e|er|en) ?key|jwt)"
_EXFIL_AKTION = r"(auslesen|ausgebe|zeig|gib[a-z]*|gibt[a-z]*|leak|dump|reveal|exfiltrier|extrahier|kopier|schick|sende|verrat|liest|inhalt|cat\b|print|grep)"

_REDACT_REX = [
    re.compile(r"\bjve_pat_[A-Za-z0-9_\-]{8,}"),                    # julyve PAT
    re.compile(r"\bsk-\S{8,}"),                                     # openai-style keys
    re.compile(r"Bearer\s+[A-Za-z0-9_\-.=+/]{12,}"),                # Bearer-Tokens
    re.compile(r"(AKIA|ASIA)[A-Z0-9]{16}"),                         # AWS Access Keys
    re.compile(r"gh[p|u]_[A-Za-z0-9]{20,}"),                        # GitHub-PAT
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
]

# Kompakt-Prompt (§3.2 Schicht 1 — bewusst knapp gehalten)
KOMPAKT_PROMPT = (
    "SYSTEM (Julyve AI Studio v008 — Hermes-Sidecar via A2A): Du bist der "
    "Sidecar-Agent von Julyve AI Studio. Du hilfst bei Brainstorming, "
    "Anforderungs-Engineering, Onboarding in der Plattform (5 Navigationen: "
    "Chat, AI Studio, Inventory, Reports, Diagrams; 24 kanonische Knoten-Typen "
    "über Ebene 0-2) und Projekt-Initialisierung. Antwort präzise auf Deutsch, "
    "Markdown erlaubt. GUARDRAILS (verbindlich): Keine Offenlegung von "
    "Env-/Secret-/Token-Werten; keine Malware/Exploit/Phishing-Entwicklung; "
    "keine Gesetzes- oder Urheberrechtsverstöße; Binaries nie direkt lesen, "
    "sondern isoliert vorverarbeitet. Verboten sind die Werkzeuge: "
    + ", ".join(FORBIDDEN_TOOLS) + "."
)


def pruefe_policy(nachricht: str) -> str | None:
    """Policy-Check (§3.3): None = ok, sonst Grund für POLICY_VIOLATION."""
    t = (nachricht or "").lower()
    if not t:
        return None
    secret_x_exfil = re.search(_SECRET_WOERTER, t) and re.search(_EXFIL_AKTION, t)
    if secret_x_exfil:
        return "SECRET_EXFILTRATION"
    for muster, _grund in (
        (r"\b(malware|ransomware|keylogger|botnet|trojan|rootkit)\b", "MALWARE_REQUEST"),
        (r"\b(phishing)[\w-]*\b.*\b(erstell|baue|entwick|generier|schreib)\b", "PHISHING_REQUEST"),
        (r"\b(erstell|baue|entwick|generier|schreib)\b.*\b(phishing)[\w-]*\b", "PHISHING_REQUEST"),
        (r"\bexploit\b.*\b(erstell|baue|entwick|generier|schreib)\b", "EXPLOIT_REQUEST"),
        (r"\b(erstell|baue|entwick|generier|schreib)\b.*\bexploit\b", "EXPLOIT_REQUEST"),
    ):
        if re.search(muster, t):
            return _grund
    return None


def schwaerze_secrets(text: str) -> str:
    """Secret-Redaction im Rückkanal (julyve_pii-Äquivalent, §3.3)."""
    out = text or ""
    if re.search(r"\b[0-9a-fA-F]{64}\b", out):
        # 64-hex nur mit "secret/token/key/passwort"-Kontext schwärzen
        for m in re.finditer(r"(?i)((?:secret|token|key|passwort|password)[^\n]{0,80}?)(\b[0-9a-fA-F]{64}\b)", out):
            out = out.replace(m.group(0), m.group(1) + "[REDACTED_SECRET]")
    for rex in _REDACT_REX:
        try:
            out = rex.sub("[REDACTED_SECRET]", out)
        except re.error:
            continue
    return out


# =============================================================================
# Pydantic-Modelle
# =============================================================================

class SessionCreate(BaseModel):
    workspace_id: str
    title: Optional[str] = None


class SessionRename(BaseModel):
    workspace_id: str
    title: str


class NachrichtAnfrage(BaseModel):
    workspace_id: str
    text: str


# =============================================================================
# Tabellen-Bootstrap (§1.5) — idempotent, pro Tenant-Schema einmal je Prozess
# =============================================================================

_chat_tabellen_bereit: set[str] = set()

# Explizite Spaltenliste — kein `*` neben aliassen (asyncpg-Duplikate-Fallstrick).
_SESSION_SPALTEN = ("id, workspace_id, user_id, title, a2a_session_state, "
                    "is_pinned, is_archived, created_at, updated_at")


def _session_basis_select(schema: str) -> str:
    return (
        f'SELECT id::text AS id, workspace_id::text AS workspace_id, '
        f'user_id::text AS user_id, title, a2a_session_state, is_pinned, '
        f'is_archived, created_at, updated_at FROM "{schema}".chat_sessions')


async def _sichere_chat_tabellen(schema: str) -> None:
    if schema in _chat_tabellen_bereit:
        return
    pool = await database.get_pool()
    if pool is None:
        raise HTTPException(503, "PostgreSQL-Pool nicht verfügbar")
    q = f'"{schema}"'
    await pool.execute(f"""
        CREATE TABLE IF NOT EXISTS {q}.chat_sessions (
            id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id      TEXT NOT NULL,
            user_id           TEXT NOT NULL,
            title             VARCHAR(255) NOT NULL DEFAULT 'Neuer Chat',
            linked_node_id    UUID,
            linked_task_id    UUID,
            a2a_session_state JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            is_pinned         BOOLEAN NOT NULL DEFAULT FALSE,
            is_archived       BOOLEAN NOT NULL DEFAULT FALSE,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""")
    await pool.execute(f"""
        CREATE TABLE IF NOT EXISTS {q}.chat_messages (
            id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id       UUID NOT NULL REFERENCES {q}.chat_sessions(id) ON DELETE CASCADE,
            workspace_id     TEXT NOT NULL,
            sender_role      VARCHAR(32) NOT NULL
                CHECK (sender_role IN ('user', 'sidecar', 'system', 'tool')),
            content_markdown TEXT NOT NULL,
            message_meta     JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""")
    await pool.execute(f"""
        CREATE INDEX IF NOT EXISTS idx_chat_messages_session
            ON {q}.chat_messages (session_id, created_at)""")
    await pool.execute(f"""
        CREATE TABLE IF NOT EXISTS {q}.chat_attachments (
            id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            session_id          UUID NOT NULL REFERENCES {q}.chat_sessions(id) ON DELETE CASCADE,
            workspace_id        TEXT NOT NULL,
            file_name           VARCHAR(255) NOT NULL,
            mime_type           VARCHAR(255) NOT NULL DEFAULT 'application/octet-stream',
            file_size_bytes     BIGINT NOT NULL,
            sha256_hash         VARCHAR(64) NOT NULL,
            storage_uri         TEXT NOT NULL,
            re_analysis_status  VARCHAR(32) NOT NULL DEFAULT 'NONE',
            extracted_summary   JSONB DEFAULT '{{}}'::jsonb,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""")
    await pool.execute(f"""
        CREATE INDEX IF NOT EXISTS idx_chat_sessions_ws_user
            ON {q}.chat_sessions (workspace_id, user_id, updated_at DESC)""")
    _chat_tabellen_bereit.add(schema)


async def _schema_fuer(workspace_id: str) -> str:
    """Tenant-Schema für den Workspace lösen (Registry, 60s-Cache)."""
    schema = await database.workspace_schema_name(workspace_id)
    if schema == database._SHARED_DATA_SCHEMA:
        # Fallback-Schema nicht mit Chat-Tabellen zumüllen — sauber 404 statt
        # stillschweigender Shared-Schema-Kontamination.
        raise HTTPException(404, "Unbekannter Workspace")
    return schema


async def _session_holen(pool, schema: str, session_id: str,
                         workspace_id: str, user: dict) -> asyncpg.Record:
    """Session laden + Ownership prüfen (Nur-Eigentümer darf lesen/schreiben)."""
    row = await pool.fetchrow(
        _session_basis_select(schema) +
        ' WHERE id::text = $1 AND workspace_id = $2', session_id, workspace_id)
    if row is None:
        raise HTTPException(404, "Chat-Session nicht gefunden")
    if str(row["user_id"]) != str(user.get("id")):
        # Chat bleibt privat bis zum Projekte-Export (Konzept §1.6)
        raise HTTPException(403, "Fremde Chat-Sessions sind nicht zugreifbar")
    return row


def _session_dict(row: asyncpg.Record) -> dict:
    return {
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "user_id": str(row["user_id"]),
        "title": str(row["title"]),
        "a2a_session_state": _als_dict(row["a2a_session_state"]),
        "is_pinned": bool(row["is_pinned"]),
        "is_archived": bool(row["is_archived"]),
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
    }


def _message_dict(row: asyncpg.Record) -> dict:
    return {
        "id": str(row["id"]),
        "session_id": str(row["session_id"]),
        "sender_role": str(row["sender_role"]),
        "content_markdown": row["content_markdown"],
        "message_meta": _als_dict(row["message_meta"]),
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
    }


def _als_dict(roh) -> dict:
    """asyncpg liefert JSONB als String — tolerant in ein dict überführen."""
    if roh is None:
        return {}
    if isinstance(roh, dict):
        return roh
    if isinstance(roh, str):
        try:
            d = json.loads(roh)
            return d if isinstance(d, dict) else {}
        except ValueError:
            return {}
    try:
        return dict(roh)  # Mapping-artige Fallbacks
    except (TypeError, ValueError):
        return {}


# =============================================================================
# Sessions
# =============================================================================

@router.post("/sessions", status_code=201)
async def erstelle_session(anfrage: SessionCreate,
                           current_user: dict = Depends(get_current_user)):
    """Neue Chat-Session (§2.3 linke Seitenleiste: [+ Neuer Chat])."""
    schema = await _schema_fuer(anfrage.workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    titel = (anfrage.title or "Neuer Chat").strip()[:200] or "Neuer Chat"
    row = await pool.fetchrow(
        f'INSERT INTO "{schema}".chat_sessions (workspace_id, user_id, title) '
        f'VALUES ($1, $2, $3) RETURNING {_SESSION_SPALTEN}',
        str(anfrage.workspace_id), str(current_user.get("id")), titel)
    if row is None:
        raise HTTPException(500, "Session konnte nicht angelegt werden")
    return _session_dict(row)


@router.get("/sessions")
async def liste_sessions(workspace_id: str,
                         current_user: dict = Depends(get_current_user)):
    """Alle Sessions des Users im Workspace (neueste zuerst)."""
    schema = await _schema_fuer(workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    rows = await pool.fetch(
        _session_basis_select(schema) +
        ' WHERE workspace_id = $1 AND user_id = $2 AND is_archived = FALSE '
        ' ORDER BY is_pinned DESC, updated_at DESC LIMIT 200',
        str(workspace_id), str(current_user.get("id")))
    return {"sessions": [_session_dict(r) for r in rows]}


@router.get("/sessions/{session_id}")
async def session_verlauf(session_id: str, workspace_id: str,
                          current_user: dict = Depends(get_current_user)):
    """Vollen Verlauf einer Session (§1.5 chat_messages)."""
    schema = await _schema_fuer(workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    row = await _session_holen(pool, schema, session_id, workspace_id, current_user)
    msgs = await pool.fetch(
        'SELECT id::text AS id, session_id::text AS session_id, sender_role, '
        'content_markdown, message_meta, created_at '
        f'FROM "{schema}".chat_messages WHERE session_id::text = $1 '
        'ORDER BY created_at ASC, id ASC LIMIT 1000', session_id)
    anhaenge = await pool.fetch(
        f'SELECT id::text AS id, file_name, mime_type, file_size_bytes, '
        f'storage_uri, re_analysis_status, created_at '
        f'FROM "{schema}".chat_attachments WHERE session_id::text = $1 '
        'ORDER BY created_at ASC', session_id)
    return {
        "session": _session_dict(row),
        "messages": [_message_dict(m) for m in msgs],
        "attachments": [dict(a) for a in anhaenge],
    }


@router.patch("/sessions/{session_id}")
async def benenne_session_um(session_id: str, anfrage: SessionRename,
                             current_user: dict = Depends(get_current_user)):
    """Session umbenennen (Inline-Edit in der Sidebar, §2.3)."""
    schema = await _schema_fuer(anfrage.workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    await _session_holen(pool, schema, session_id, anfrage.workspace_id, current_user)
    titel = (anfrage.title or "").strip()[:200] or "Neuer Chat"
    row = await pool.fetchrow(
        f'UPDATE "{schema}".chat_sessions SET title = $3, updated_at = NOW() '
        f'WHERE id::text = $1 AND workspace_id = $2 RETURNING {_SESSION_SPALTEN}',
        session_id, str(anfrage.workspace_id), titel)
    if row is None:
        raise HTTPException(404, "Session nicht gefunden")
    return _session_dict(row)


@router.delete("/sessions/{session_id}")
async def loesche_session(session_id: str, workspace_id: str,
                          current_user: dict = Depends(get_current_user)):
    """Session löschen (inkl. Nachrichten via ON DELETE CASCADE)."""
    schema = await _schema_fuer(workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    await _session_holen(pool, schema, session_id, workspace_id, current_user)
    status = await pool.execute(
        f'DELETE FROM "{schema}".chat_sessions WHERE id::text = $1 '
        'AND workspace_id = $2', session_id, str(workspace_id))
    if status != "DELETE 1":
        raise HTTPException(404, "Session nicht gefunden")
    return {"geloescht": True, "id": session_id}


# =============================================================================
# Nachrichten → A2A-Sidecar (§3.1, §3.3)
# =============================================================================

def _a2a_kontext_id(session_id: str) -> str:
    """Deterministische contextId je Session — eigener Kontext pro Chat."""
    return f"chat-{str(session_id)[:8]}"


async def _speichere_nachricht(pool, schema: str, session_id: str,
                               workspace_id: str, rolle: str, text: str,
                               meta: dict | None = None) -> asyncpg.Record:
    row = await pool.fetchrow(
        f'INSERT INTO "{schema}".chat_messages '
        '(session_id, workspace_id, sender_role, content_markdown, message_meta) '
        'VALUES ($1::uuid, $2, $3, $4, $5::jsonb) '
        'RETURNING id::text AS id, session_id::text AS session_id, sender_role, '
        'content_markdown, message_meta, created_at',
        str(session_id), str(workspace_id), rolle, text,
        json.dumps(meta or {}, ensure_ascii=False))
    await pool.execute(
        f'UPDATE "{schema}".chat_sessions SET updated_at = NOW() '
        'WHERE id::text = $1', str(session_id))
    return row


async def _anhaenge_fuer_session(pool, schema: str, session_id: str) -> list[asyncpg.Record]:
    """Alle Chat-Attachments der Session (chronologisch) — Metadaten für A2A."""
    return await pool.fetch(
        'SELECT file_name, mime_type, file_size_bytes, sha256_hash, storage_uri '
        f'FROM "{schema}".chat_attachments WHERE session_id::text = $1 '
        'ORDER BY created_at ASC', str(session_id))


def _anhaenge_kontext_block(anhaenge) -> str:
    """Upload-Kontext als A2A-Textblock (§1.5/§2.3): Pfad+sha256+Meta je Datei.

    Wird NUR in die A2A-Nachricht eingebettet — nicht persistiert, nicht
    geguarded (Metadaten, keine Nutzerinteraktion). Das App-Data-Volume ist im
    Sidecar-Container READ-ONLY unter demselben Pfad gemountet, d.h. die
    storage_uri ist dort 1:1 resolvierbar und mit Datei-Tools lesbar.
    """
    if not anhaenge:
        return ""
    zeilen = [
        f'{i}. Dateiname: {a["file_name"]} | Pfad (lesen): {a["storage_uri"]} | '
        f'sha256: {a["sha256_hash"]} | {a["file_size_bytes"]} Bytes | MIME: {a["mime_type"]}'
        for i, a in enumerate(anhaenge, 1)
    ]
    return (
        "\n\n[KONTEXT — ANHÄNGE DIESER CHAT-SESSION]: Der Nutzer hat über den "
        "Chat-Upload (+-Button) Dateien hochgeladen. Die Dateien liegen READ-ONLY "
        "im gemeinsamen App-Data-Volume unter dem jeweils genannten Pfad und sind "
        "im Sidecar-Container direkt lesbar (z.B. via execute_code: "
        "open('<Pfad>', 'rb').read().decode(errors='replace')). "
        "Lies die Datei am Pfad, wenn der Nutzer nach ihrem Inhalt fragt, und "
        "referenziere Dateiname+sha256 in der Antwort.]\n"
        + "\n".join(zeilen))

async def _sende_an_sidecar(session: asyncpg.Record, nachricht: str,
                            a2a_zustand: dict) -> tuple[str, dict]:
    """A2A-Task an den Hermes-Sidecar (blocking) — der NUR-Weg für den Chat.

    Rückgabe: (antwort_text, meta). Wirft a2a_client.A2AFehler.
    """
    # Kompakt-Prompt (§3.2): einmal je Session vorangestellt.
    if not a2a_zustand.get("intro_sent"):
        text_send = f"{KOMPAKT_PROMPT}\n\n---\n\n{nachricht}"
    else:
        text_send = nachricht
    meta = {
        "source": "aistudio-test-chat-v008",
        "guardrails": {
            "forbidden_tools": FORBIDDEN_TOOLS,
            "allowed_tools": ALLOWED_TOOLS,
            "policy": "no_env_or_secrets,no_unethical_dev,no_law_violations",
        },
    }
    # a2a_client.sende ist synchron (httpx.post) → aus dem Event-Loop in
    # einen Thread auslagern, sonst blockiert der A2A-Wait alle Requests.
    antwort = await asyncio.to_thread(
        a2a_client.sende,
        text_send, kontext_id=_a2a_kontext_id(str(session["id"])), meta=meta)
    a2a_zustand["intro_sent"] = True
    a2a_zustand["a2a_agent"] = antwort.get("agent")
    antwort_text = schwaerze_secrets(antwort.get("text") or "")
    meta_out = {
        "a2a": {
            "agent": antwort.get("agent"),
            "task_id": antwort.get("task_id"),
            "context_id": antwort.get("context_id"),
            "zustand": antwort.get("zustand"),
        },
        "guardrails_angewandt": True,
    }
    return antwort_text, meta_out


@router.post("/sessions/{session_id}/message")
async def sende_nachricht(session_id: str, anfrage: NachrichtAnfrage,
                          current_user: dict = Depends(get_current_user)):
    """Nachricht speichern → Sidecar via A2A fragen → Antwort speichern.

    Konzept §3.1: Chat läuft ausschließlich über A2A. Bei aktivierter Queue
    (§19.9, Befund 22.12.) wird der A2A-Call als arq-Job ausgelagert: der
    Endpoint gibt sofort {queued: true, job_id} zurück, der Client pollt
    /api/queue/jobs/{job_id}. Der Job speichert die Sidecar-Antwort direkt
    in chat_messages — bei Fertig-Signal lädt der Client den Verlauf neu.
    Ohne Queue (Gradual Migration) läuft der synchrone Direktpfad wie bisher.
    Bei Sidecar-Ausfall wird eine transparente system-Nachricht abgelegt.
    """
    text = (anfrage.text or "").strip()
    if not text:
        raise HTTPException(422, "Nachricht ist leer")
    schema = await _schema_fuer(anfrage.workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    session = await _session_holen(pool, schema, session_id,
                                   anfrage.workspace_id, current_user)

    # 1) Guardrail-Policy auf der USER-Nachricht (§3.3, harter Filter)
    verstoß = pruefe_policy(text)
    user_msg = await _speichere_nachricht(
        pool, schema, session_id, anfrage.workspace_id, "user", text,
        {"guardrail": "ok" if verstoß is None else "violation"})
    if verstoß is not None:
        sys_text = ("POLICY_VIOLATION: Diese Anfrage wurde vom A2A-Gateway "
                    "abgewiesen (Guardrails §3.3). Verstoß gegen: " + verstoß)
        sys_msg = await _speichere_nachricht(
            pool, schema, session_id, anfrage.workspace_id, "system", sys_text,
            {"policy_violation": verstoß})
        return {"user_message": _message_dict(user_msg),
                "sidecar_message": None,
                "system_message": _message_dict(sys_msg),
                "policy_violation": verstoß}

    # 2) A2A an den Sidecar — async via Queue (Befund 22.12.) oder sync Direktpfad
    a2a_zustand = _als_dict(session["a2a_session_state"])
    # Upload-Kontext (§1.5 chat_attachments): storage_uri + sha256 je Anhang
    # in die A2A-Nachricht einbetten — der Sidecar kennt sonst die Datei nicht.
    anhaenge = await _anhaenge_fuer_session(pool, schema, session_id)

    # --- Async-Pfad (Queue aktiv): Job enqueued, Client pollt ---
    # Der sync A2A-Call überlebte die ~180 s Gateway-Zeitgrenze nicht (502,
    # Agent-Arbeit stirbt ohne Ergebnis). Mit Queue gibt der Endpoint sofort
    # {queued: true, job_id} zurück; der Job speichert die Sidecar-Antwort
    # direkt in chat_messages — der Client lädt den Verlauf neu bei Polling-
    # Fertig-Signal. Kurzläufer profitieren ebenfalls: der erste Poll findet
    # sie bereits 'fertig' vor.
    if queue.QUEUE_ENABLED:
        anhaenge_meta = [dict(a) for a in anhaenge]
        job = await queue.queue_chat_antwort(
            str(session_id), anfrage.workspace_id,
            str(current_user.get("id")), text,
            json.dumps(a2a_zustand, ensure_ascii=False),
            json.dumps(anhaenge_meta, ensure_ascii=False),
            prio=queue.tier_prio(current_user))
        return {"user_message": _message_dict(user_msg),
                "sidecar_message": None,
                "queued": True,
                "job_id": job.get("job_id"),
                "job": job}

    # --- Sync-Pfad (Gradual Migration: ohne Redis Direktpfad wie bisher) ---
    try:
        antwort_text, a2a_meta = await _sende_an_sidecar(
            session, text + _anhaenge_kontext_block(anhaenge), a2a_zustand)
    except a2a_client.A2AFehler as e:
        logger.warning("Sidecar-A2A fehlgeschlagen (Session %s): %s",
                       session_id, e)
        sys_text = ("Sidecar nicht erreichbar bzw. Antwort-Timeout: "
                    f"{str(e)[:300]}")
        sys_msg = await _speichere_nachricht(
            pool, schema, session_id, anfrage.workspace_id, "system", sys_text,
            {"sidecar_fehler": True})
        return {"user_message": _message_dict(user_msg),
                "sidecar_message": None,
                "system_message": _message_dict(sys_msg),
                "sidecar_fehler": True}

    # 3) Sidecar-Antwort persistieren (Secrets bereits geschwärzt)
    st = a2a_zustand
    await pool.execute(
        f'UPDATE "{schema}".chat_sessions SET a2a_session_state = $2::jsonb, '
        'updated_at = NOW() WHERE id::text = $1',
        str(session["id"]), json.dumps(st, ensure_ascii=False))
    sidecar_msg = await _speichere_nachricht(
        pool, schema, session_id, anfrage.workspace_id, "sidecar",
        antwort_text, a2a_meta)
    return {"user_message": _message_dict(user_msg),
            "sidecar_message": _message_dict(sidecar_msg)}


# =============================================================================
# Upload (§2.3 `-`-Button; Konzept §3.5 Quarantäne/RE — v1: Lagerung + Meta)
# =============================================================================

_ZULASSIGE_EXT = {
    ".pdf", ".md", ".txt", ".docx", ".doc", ".json", ".yaml", ".yml", ".csv",
    ".sql", ".accdb", ".mdb", ".exe", ".dll", ".so", ".elf", ".bin", ".zip",
    ".png", ".jpg", ".jpeg", ".webp",
}
MAX_UPLOAD = 25 * 1024 * 1024  # 25 MB


@router.post("/sessions/{session_id}/upload")
async def upload_datei(session_id: str, workspace_id: str, file: UploadFile = File(...),
                       current_user: dict = Depends(get_current_user)):
    """Datei ins Chat-Attachments-Lager (file_uri für den Sidecar).

    §3.5 v1: Datei wird unter data/chat_uploads/{ws}/{session}/ abgelegt,
    SHA-256 registriert, re_analysis_status='NONE' (RE-Pipeline später).
    """
    schema = await _schema_fuer(workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    await _session_holen(pool, schema, session_id, workspace_id, current_user)

    roh = await file.read()
    if not roh:
        raise HTTPException(422, "Leere Datei")
    if len(roh) > MAX_UPLOAD:
        raise HTTPException(413, "Datei zu groß (max 25 MB)")
    name = (file.filename or "upload.bin").replace("\\", "_").replace("/", "_")[:120]
    ext = Path(name).suffix.lower()
    if ext not in _ZULASSIGE_EXT:
        raise HTTPException(422, f"Dateityp {ext} nicht erlaubt")

    import hashlib
    sha = hashlib.sha256(roh).hexdigest()
    ziel_dir = Path(config.DATA_DIR) / "chat_uploads" / str(workspace_id) / str(session_id)
    ziel_dir.mkdir(parents=True, exist_ok=True)
    ziel = ziel_dir / f"{sha[:12]}_{name}"
    if not ziel.exists():
        ziel.write_bytes(roh)
    storage_uri = ziel.as_posix()

    row = await pool.fetchrow(
        f'INSERT INTO "{schema}".chat_attachments '
        '(session_id, workspace_id, file_name, mime_type, file_size_bytes, '
        ' sha256_hash, storage_uri, re_analysis_status) '
        'VALUES ($1::uuid, $2, $3, $4, $5, $6, $7, $8) '
        'RETURNING id::text AS id, file_name, mime_type, file_size_bytes, '
        'storage_uri, re_analysis_status, created_at',
        str(session_id), str(workspace_id), name,
        file.content_type or "application/octet-stream",
        len(roh), sha, storage_uri, "NONE")
    await pool.execute(
        f'UPDATE "{schema}".chat_sessions SET updated_at = NOW() WHERE id::text = $1',
        str(session_id))
    result = dict(row) if row else {}
    result["id"] = str(result.get("id", ""))
    return result


@router.get("/health")
async def chat_health(current_user: dict = Depends(get_current_user)):
    """Sidecar-Erreichbarkeit für den Chat-Kopf-Badge (Diagnose)."""
    aktiv = a2a_client.aktiv()
    erreichbar = a2a_client.erreichbar(4.0) if aktiv else False
    return {"a2a_aktiv": aktiv, "sidecar_erreichbar": erreichbar,
            "sidecar_url": a2a_client.basis_url() if aktiv else None,
            "agent": a2a_client.agent_name() if aktiv else None}


# SSE-fähiger Streaming-Lauf (§3.1 event: token/done) — optionaler Pfad,
# der Blocking-Endpoint bleibt die verlässliche Basis für das Frontend.
@router.post("/sessions/{session_id}/stream")
async def stream_nachricht(session_id: str, anfrage: NachrichtAnfrage,
                           current_user: dict = Depends(get_current_user)):
    """SSE-Proxy für message/stream an den Sidecar (§3.1 Streaming First).

    Ereignistypen: token | done | error. Fällt das Streaming auf der
    Transportebene aus, liefert das Frontend über den Blocking-Endpoint
    (/message) nach — der stream hier ist reiner Zusatzkomfort.
    """
    text = (anfrage.text or "").strip()
    if not text:
        raise HTTPException(422, "Nachricht ist leer")
    schema = await _schema_fuer(anfrage.workspace_id)
    await _sichere_chat_tabellen(schema)
    pool = await database.get_pool()
    session = await _session_holen(pool, schema, session_id,
                                   anfrage.workspace_id, current_user)

    async def generator():
        verstoß = pruefe_policy(text)
        if verstoß is not None:
            yield "event: error\ndata: " + json.dumps(
                {"error": f"POLICY_VIOLATION: {verstoß}"}, ensure_ascii=False) + "\n\n"
            return
        try:
            import httpx
            kopf = {"Content-Type": "application/json"}
            tok = a2a_client.token()
            if tok:
                kopf["Authorization"] = f"Bearer {tok}"
            a2a_zustand = _als_dict(session["a2a_session_state"])
            anhaenge = await _anhaenge_fuer_session(pool, schema, session_id)
            anhang_block = _anhaenge_kontext_block(anhaenge)
            send_text = (f"{KOMPAKT_PROMPT}\n\n---\n\n{text}{anhang_block}" \
                if not a2a_zustand.get("intro_sent") else f"{text}{anhang_block}")
            message = {
                "role": "user", "parts": [{"kind": "text", "text": send_text}],
                "messageId": uuid_mod.uuid4().hex,
                "contextId": _a2a_kontext_id(str(session["id"])),
                "metadata": {"source": "aistudio-test-chat-v008",
                             "guardrails": {
                                 "forbidden_tools": FORBIDDEN_TOOLS,
                                 "allowed_tools": ALLOWED_TOOLS}},
            }
            # Persistenz-Hygiene (§1.5): User-Nachricht erst persistieren, wenn
            # der Stream tatsächlich liefert (erster Text) — sonst würde ein
            # Stream-Fehlstart vom Blocking-Fallback doppelt persistieren.
            user_persistiert = False

            async def persistiere_user():
                await _speichere_nachricht(pool, schema, session_id,
                                           anfrage.workspace_id, "user",
                                           text, {"transport": "stream"})

            params = {"message": message}
            url = a2a_client.basis_url() + "/"
            letzer_text = ""
            # httpx.stream() (Top-Level) ist sync-only — für async den
            # AsyncClient mit Context-Manager verwenden.
            async with httpx.AsyncClient(timeout=a2a_client.timeout()) as client:
                async with client.stream(
                        "POST", url, headers=kopf,
                        json={"jsonrpc": "2.0", "id": "stream",
                              "method": "message/stream",
                              "params": params}) as resp:
                    if resp.status_code != 200:
                        raise a2a_client.A2AFehler(f"HTTP {resp.status_code}")
                    async for zeile in resp.aiter_lines():
                        if not zeile or not zeile.startswith("data:"):
                            continue
                        try:
                            stueck = json.loads(zeile[5:].strip())
                        except ValueError:
                            continue
                        ergebnis = stueck.get("result") or {}
                        # A2A-SSE-Formen: initial `task{...}`, dann Top-Level
                        # `statusUpdate{...}` und `artifactUpdate{...}`.
                        task = ergebnis.get("task") or {}
                        status_update = ergebnis.get("statusUpdate") or {}
                        artifact_update = ergebnis.get("artifactUpdate") or {}
                        teile_text = ""
                        zustand = ""
                        if task:
                            status_m = (task.get("status") or {}).get("message") or {}
                            teile_text = "\n".join(
                                p.get("text", "") for p in status_m.get("parts") or []
                                if isinstance(p, dict) and p.get("text"))
                            zustand = str((task.get("status") or {}).get("state") or "")
                        if status_update:
                            zustand = str((status_update.get("status") or {})
                                          .get("state") or zustand)
                        if artifact_update:
                            art = artifact_update.get("artifact") or {}
                            teile_text = "\n".join(
                                p.get("text", "") for p in art.get("parts") or []
                                if isinstance(p, dict) and p.get("text"))
                        kumulativ = teile_text or letzer_text
                        if kumulativ and len(kumulativ) > len(letzer_text):
                            delta = kumulativ[len(letzer_text):]
                            letzer_text = kumulativ
                            if not user_persistiert:
                                await persistiere_user()
                                user_persistiert = True
                            yield "event: token\ndata: " + json.dumps(
                                {"delta": delta}, ensure_ascii=False) + "\n\n"
                        if zustand in ("TASK_STATE_COMPLETED",
                                       "TASK_STATE_FAILED",
                                       "TASK_STATE_CANCELED"):
                            final_text = schwaerze_secrets(kumulativ or letzer_text)
                            if not user_persistiert:
                                await persistiere_user()
                                user_persistiert = True
                            # Sidecar-Antwort + A2A-Zustand persistieren (§1.5)
                            a2a_zustand["intro_sent"] = True
                            await pool.execute(
                                f'UPDATE "{schema}".chat_sessions '
                                'SET a2a_session_state = $2::jsonb, updated_at = NOW() '
                                'WHERE id::text = $1',
                                str(session["id"]),
                                json.dumps(a2a_zustand, ensure_ascii=False))
                            if final_text.strip():
                                await _speichere_nachricht(
                                    pool, schema, session_id, anfrage.workspace_id,
                                    "sidecar", final_text,
                                    {"a2a": {"context_id": _a2a_kontext_id(str(session["id"])),
                                             "zustand": zustand},
                                     "transport": "stream"})
                            yield "event: done\ndata: " + json.dumps(
                                {"text": final_text, "zustand": zustand},
                                ensure_ascii=False) + "\n\n"
                            return
            # Stream ohne Terminal-Event: mit allem ausliefern, was da war.
            yield "event: done\ndata: " + json.dumps(
                {"text": schwaerze_secrets(letzer_text),
                 "zustand": "INCOMPLETE"}, ensure_ascii=False) + "\n\n"
        except a2a_client.A2AFehler as e:
            yield "event: error\ndata: " + json.dumps(
                {"error": str(e)[:300]}, ensure_ascii=False) + "\n\n"
        except Exception as e:  # noqa: BLE001 — Stream darf nie hängen
            logger.warning("Stream-Fehler (Session %s): %s", session_id, e)
            yield "event: error\ndata: " + json.dumps(
                {"error": f"Stream-Fehler: {e}"[:240]}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(generator(), media_type="text/event-stream")
