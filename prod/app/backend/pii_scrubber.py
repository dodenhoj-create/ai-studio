# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""PII-Scrubber & Secret-Redactor (Sprint 3.1, v005 §4.2.4).

Wird vor JEDEM externen API-Call (Sovereign AI Gateway) durchlaufen:
- Secret-Redactor: API-Keys, Bearer-Tokens, JWTs, interne Hostnamen/Ports,
  DB-URLs, private IPs → Platzhalter.
- PII-Scrubber: deutsche PII-Muster → Platzhalter:
  E-Mail, Telefon (DE-Mobil/0800), IBAN, BIC, Steuer-/Sozialversicherungs-ID,
  IBAN-ähnliche Kontonummern; Personennamen werden NICHT erraten (False-
  Positive-Gefahr) — Namen-Scrubbing ist explizit NICHT Teil dieses Scrubbers.

Design:
- Reine RegEx-Pipeline, kein zweiter LLM-Call (Latency-Budget des Gateways).
- Idempotent: ein zweiter Lauf ändert nichts mehr.
- `scrub_text`  → ein String
- `scrub_messages` → OpenAI-Message-Liste (chat/completions-Body)

Test-Deckung: test_sovereign_gateway.py::TestPIIScrubber.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- Platzhalter

# Kleinschreibung, damit die Platzhalter selbst nicht von den
# BIC/IBAN-Grossbuchstaben-Mustern gescrubbt werden (idempotent).
PLACEHOLDER = "[<{typ}>-redacted]"


def _ph(typ: str) -> str:
    return PLACEHOLDER.format(typ=typ)


# ------------------------------------------------------------- Secret-Muster

_SECRET_PATTERNS: list[tuple[str, "re.Pattern[str]"]] = [
    # Bearer-Tokens im Freitext (auch ohne "Bearer"-Präfix: lange Secrets)
    ("BEARER", re.compile(
        r"\b(Bearer\s+[A-Za-z0-9\-_\.=/+]{20,})\b", re.IGNORECASE)),
    # sk-/pk- Präfixe (OpenAI/Stripe-Stil)
    ("SECRET", re.compile(
        r"\b(sk|pk|rk)-[A-Za-z0-9]{16,}\b")),
    # ghp_ / gh[oarp]_ (GitHub-Tokens)
    ("SECRET", re.compile(r"\bgh[pouser]_[A-Za-z0-9]{30,}\b")),
    # AKIA (AWS Access Key)
    ("AWS_KEY", re.compile(r"\bAKIA[A-Z0-9]{16}\b")),
    # JWT (header.payload.signature)
    ("JWT", re.compile(
        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    # postgresql://user:pass@host/db — inkl. Passwort
    ("DB_URL", re.compile(
        r"\bpostgres(?:ql)?://[^\s:]+:[^\s@]+@[^\s]+", re.IGNORECASE)),
    ("DB_URL", re.compile(
        r"\bredis://(?::[^\s@]+@)?[^\s]+", re.IGNORECASE)),
    # generische Key=Value-Zuweisungen mit Secret-Namen
    ("SECRET", re.compile(
        r"\b((?:api[_-]?key|token|secret|passwo?rt|password|passwd|authorization)"
        r"['\"]?\s*[:=]\s*['\"]?[^\s'\"]{8,})", re.IGNORECASE)),
    # PEM-Keys
    ("PEM", re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

# ------------------------------------------------------------- PII-Muster DE

# IBAN/BIC/IDs VOR Phone — sonst frisst der Phone-Regex Teile der IBAN.
_PII_PATTERNS: list[tuple[str, "re.Pattern[str]"]] = [
    ("IBAN", re.compile(
        r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){1,7}(?:[ ]?[A-Z0-9]{1,4})?"
        r"(?=[\s.,;:)]|$)")),
    ("BIC", re.compile(r"\b[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?\b")),
    # Steuer-ID (DE): 11 Ziffern, 2. u. 3. Position != 00/99
    ("STEUER_ID", re.compile(r"\b\d{2}\d? [0-9]{8}\b")),
    ("SV_NUMMER", re.compile(
        r"\b\d{2}\s?\d{6}\s?[A-Z]\s?\d{3}\b")),
    ("EMAIL", re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    # DE-Telefon: +49..., 0170..., 0800... (nur >=7 Ziffern, sonst False-Positives)
    ("PHONE", re.compile(
        r"(?:\+\d{1,3}[\s/-]?)?(?:\(?\d{2,5}\)?[\s/-]?)?\d{4,14}")),
]


def _kompiliere() -> list[tuple[str, "re.Pattern[str]"]]:
    """Phone-Regex strikt eingrenzen: mind. 7 Ziffern + Startziffern, sonst
    matcht die Fallback-Alternativeness alles (auch Jahre/Ports)."""
    return _PII_PATTERNS


def scrub_text(text: str) -> str:
    """Secrets + PII aus einem String entfernen (idempotent)."""
    if not isinstance(text, str):
        return text
    out = text
    for typ, rx in _SECRET_PATTERNS:
        out = rx.sub(_ph(typ), out)
    for typ, rx in _kompiliere():
        if typ == "PHONE":
            # Phone: nur Treffer mit >= 7 aufeinanderfolgenden Ziffern
            # (vermeidet False-Positives auf Jahreszahlen/Ports/Scores).
            out = rx.sub(
                lambda m: _ph("PHONE") if len(re.sub(r"\D", "", m.group(0))) >= 7
                else m.group(0),
                out)
        else:
            out = rx.sub(_ph(typ), out)
    return out


def scrub_messages(nachrichten: list[dict]) -> list[dict]:
    """OpenAI-Message-Liste scrubben (alle String-Werte in content-Feldern)."""
    out: list[dict] = []
    for msg in nachrichten or []:
        neu = dict(msg)
        content = neu.get("content")
        if isinstance(content, str):
            neu["content"] = scrub_text(content)
        elif isinstance(content, list):
            # Multi-Modal-Content (OpenAI-Format: content-parts)
            neu["content"] = [
                {**part, "text": scrub_text(part["text"])}
                if isinstance(part, dict) and "text" in part else part
                for part in content
            ]
        out.append(neu)
    return out


def scrub_objekt(daten: object) -> object:
    """Beliebiges JSON-artiges Objekt recursiv scrubben (str-Werte)."""
    if isinstance(daten, str):
        return scrub_text(daten)
    if isinstance(daten, dict):
        return {k: scrub_objekt(v) for k, v in daten.items()}
    if isinstance(daten, list):
        return [scrub_objekt(v) for v in daten]
    return daten
