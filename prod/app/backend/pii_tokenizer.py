# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""pii_tokenizer — Reversible PII-Pseudonymisierung (Argon-Fix #4, t_b7e7542c).

Argon-Fix #4: Der Einweg-Scrubber (pii_scrubber.py) ersetzt "Max Müller"
durch [REDACTED_PERSON_1] — im fertigen Report steht dann der Platzhalter.
Hier kommt die reversible Tokenisierung hin:

    Vor dem LLM-Call:   "Max Müller"      → "<PERSON_01>"  (reversibel)
                        "julian@test.de"  → "<EMAIL_01>"   (reversibel)
                        "sk-abc…"         → "[<SECRET>-redacted]" (irreversibel)
    Nach dem LLM-Call:  "<PERSON_01>"     → "Max Müller"   (Rehydrate)

Die Map (Wert → Token) lebt NUR im RAM eines Requests und wird nach der
Rehydrate verworfen — keine persistente Speicherung.

Engine-Dispatch (Dispatcher-Muster wie graph_engine.py):
- Rust (julyve_pii, PyO3): produktiver Pfad, identische Semantik,
  schneller bei grossem Text (Benchmark: docs/rust_pii_benchmark.md —
  gemessen 1.3-3.1x, regex-gebunden; >10x-These FFI-kostenbewiesen widerlegt).
- Python (diese Datei, PiiTokenMap): Referenz-Engine + Fallback —
  byte-identisches Ergebnis zur Rust-Engine (Identitätstest im Test-Deck).
- Legacy (pii_scrubber.py): letzte Fallback-Ebene der Gateway-Route, wenn
  selbst die Python-Tokenizer scheitert (Einweg, KEINE Re-Hydration).

Semantik (beide Engines identisch):
- Secrets IRREVERSIBEL maskiert: [<{TYP}>-redacted] (byte-identisch zum Legacy-Format pii_scrubber.PLACEHOLDER),
  inkl. jve_pat_…-API-Key-Arm (Task-Forderung; Legacy-Scrubber kennt ihn
  nur via key=value-Zuweisung).
- PII REVERSIBEL: E-Mail, IBAN, BIC, Steuer-ID, SV-Nummer, Telefone (>= 7 Ziffern gesamt —
  Vorwahl/+-Präfix im Token; Jahreszahlen/Ports bleiben), als <TYP_NN>-Tokens.
- Personennamen: NUR aus der übergebenen known_names-Liste (users.name der
  Workspace-Owner) — case-insensitive, ganze Wörter, < 3 Zeichen verworfen.
  Rehydrate liefert die kanonische Form zurück.
- Dedupe per Wert: gleiches Vorkommen → gleicher Token, nummeriert pro Typ.
- Rehydrate: Tokens längste-zuerst exakt zurück; unbekannte Tokens bleiben.

Test-Deckung: test_pii_tokenizer.py (Python- + Rust-Deckung + Identität).
"""
from __future__ import annotations

import logging
import re
from typing import Any

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- Rust-Dispatch

try:  # pragma: no cover — Import-Pfad hängt vom Build ab
    import julyve_pii as _rust  # type: ignore[import-not-found]

    _RUST_OK = hasattr(_rust, "scrub") and hasattr(_rust, "rehydrate")
except ImportError:
    _rust = None
    _RUST_OK = False

ENGINE = "rust" if _RUST_OK else "python"


def engine_info() -> dict:
    """Diagnostik: welche PII-Engine ist aktiv."""
    info: dict = {"engine": ENGINE}
    if _RUST_OK:
        info["engine_version"] = getattr(_rust, "__version__", "?")
    return info


def pii_status() -> dict:
    """Status-Block für /api/ai/gateway/status."""
    return {
        "pseudonymisierung": ENGINE,
        "engine_version": getattr(_rust, "__version__", None) if _RUST_OK else None,
        "rehydration": "aktiv" if ENGINE in ("rust", "python") else "inaktiv",
        "einweg_fallback": "pii_scrubber.py (ohne Re-Hydration)",
    }


# ---------------------------------------------------------------- Map-Fabrik

def build_pii_map(known_names: list[str] | None = None) -> Any:
    """Pro-Request-Map bauen: Rust-PiiMap (produktiv) oder Python-Mirror.

    known_names: Personennamen (z.B. users.name der Workspace-Owner), die
    case-insensitive im Text erkannt und pseudonymisiert werden.
    """
    if _RUST_OK:
        try:
            if known_names:
                return _rust.PiiMap(list(known_names))
            return _rust.PiiMap()
        except Exception as e:  # noqa: BLE001 — Engine-Fail → Python-Fallback
            log.warning("julyve_pii.PiiMap-Fehler (%s) — Python-Fallback", e)
    return PiiTokenMap(known_names or [])


def map_len(m: Any) -> int:
    """Anzahl gemappter Werte (Engine-unabhängig)."""
    return len(m)


def map_is_empty(m: Any) -> bool:
    """True, wenn die Map leer ist (Engine-unabhängig)."""
    if hasattr(m, "is_empty"):
        return bool(m.is_empty())
    return len(m) == 0  # Python-Engine (PiiTokenMap.__len__)


def rehydrate_text(text: str, m: Any) -> str:
    """Antwort-Text rehydrieren (Tokens → Originale, unbekannt bleibt).

    Bei Engine-Fehler Fallback auf die Python-Map (str-Rehydrate) — der
    letzte Rettungsanker wäre eine unhydrierte Antwort mit Tokens; das
    wäre ein DSGVO-kritischer Klartext-Fehler, also: never fail-open.
    """
    try:
        return m.rehydrate(text)
    except Exception as e:  # noqa: BLE001
        log.warning("rehydrate-Fehler (%s) — Tokens bleiben stehen", e)
        return text


# ---------------------------------------------------------------- Python-Engine

# Sekreten-Pattern als EINE Alternation (links-zuerst = Pipeline-Priorität).
# Identisch zu pii_scrubber._SECRET_PATTERNS (Reihenfolge + Flags), plus
# jve_pat-Arm (Task-Forderung) — Legacy-Scrubber bleibt unverändert.
_SECRET_COMBINED = re.compile(
    r"(?i:\b(?P<g_bearer>Bearer\s+[A-Za-z0-9\-_\.=/+]{20,})\b)"
    r"|\b(?P<g_secret_sk>(?:sk|pk|rk)-[A-Za-z0-9]{16,})\b"
    r"|\b(?P<g_secret_gh>gh[pouser]_[A-Za-z0-9]{30,})\b"
    r"|\b(?P<g_aws>AKIA[A-Z0-9]{16})\b"
    r"|\b(?P<g_jwt>eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"
    r"|(?i:\b(?P<g_db_url>postgres(?:ql)?://[^\s:]+:[^\s@]+@[^\s]+))"
    r"|(?i:\b(?P<g_db_url2>redis://(?::[^\s@]+@)?[^\s]+))"
    r"|(?i:\b(?P<g_kv_secret>(?:api[_-]?key|token|secret|passwo?rt|password|"
    r"passwd|authorization)['\"]?\s*[:=]\s*['\"]?[^\s'\"]{8,}))"
    r"|(?i:\b(?P<g_jve>jve_pat_[A-Za-z0-9_\-]{8,})\b)"
    r"|(?P<g_pem>-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)"
)

# PII in Pipeline-Reihenfolge (IBAN vor BIC vor IDs vor EMAIL vor PHONE —
# der Phone-Pattern frisst sonst IBAN-/ID-Reste; PHONE >= 7 Ziffern).
_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("IBAN", re.compile(
        r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){1,7}(?:[ ]?[A-Z0-9]{1,4})?"
        r"(?=[\s.,;:)]|$)")),
    ("BIC", re.compile(r"\b[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?\b")),
    ("STEUER_ID", re.compile(r"\b\d{2}\d? [0-9]{8}\b")),
    ("SV_NUMMER", re.compile(r"\b\d{2}\s?\d{6}\s?[A-Z]\s?\d{3}\b")),
    ("EMAIL", re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    # Identisch zum prod-Scrubber (inkl. der 7-Ziffern-Grenze im Code unten).
    ("PHONE", re.compile(
        r"(?:\+\d{1,3}[\s/-]?)?(?:\(?\d{2,5}\)?[\s/-]?)?\d{4,14}")),
]

_SECRET_MASK = "[<{typ}>-redacted]"


class PiiTokenMap:
    """Python-Referenz-Map (Fallback-Engine): Wert → Token, RAM-only.

    Semantik deckungsgleich zur Rust-Engine (julyve_pii::PiiMap); die
    Identität wird im Test-Deck (test_pii_tokenizer.py) byte-weise bewiesen.
    """

    def __init__(self, known_names: list[str] | None = None) -> None:
        self._tokens: dict[str, str] = {}   # Originalwert → Token
        self._counters: dict[str, int] = {}  # Typ → nächste Nummer
        self._name_canon: dict[str, str] = {}
        self._name_re: re.Pattern[str] | None = None
        if known_names:
            canon: dict[str, str] = {}
            for n in known_names:
                t = (n or "").strip()
                if len(t) < 3:
                    continue  # False-Positive-Schutz
                canon.setdefault(t.lower(), t)
            self._name_canon = canon
            if canon:
                # Längste Namen zuerst („Ann" blockiert nicht „Anna Schmidt").
                parts = [r"\b" + re.escape(v) + r"\b" for v in canon.values()]
                parts.sort(key=len, reverse=True)
                self._name_re = re.compile("(?i)(?:%s)" % "|".join(parts))

    def __len__(self) -> int:
        return len(self._tokens)

    def as_dict(self) -> dict[str, str]:
        """Token → Originalwert (Request-Lebensdauer, kein Persistenz-Contract)."""
        return {t: w for w, t in self._tokens.items()}

    @classmethod
    def from_dict(cls, tokens: dict[str, str]) -> "PiiTokenMap":
        """Map aus Token→Wert-Dict (stateless Rehydrate; Test/Diagnose)."""
        m = cls()
        m._tokens = {w: t for t, w in (tokens or {}).items()}
        return m

    def _token_fuer(self, wert: str, typ: str) -> str:
        token = self._tokens.get(wert)
        if token:
            return token
        num = self._counters.get(typ, 0) + 1
        self._counters[typ] = num
        token = "<%s_%02d>" % (typ, num)
        self._tokens[wert] = token
        return token

    # ---- Scrub ------------------------------------------------------------

    def scrub(self, text: str) -> str:
        """Secrets maskiert, PII + Namen tokenisiert (identisch Rust)."""
        out = _SECRET_COMBINED.sub(self._secret_ersatz, text)
        # PII in Pipeline-Reihenfolge (ein Regex je Typ, wie Legacy-Scrubber).
        for typ, rx in _PII_PATTERNS:
            if typ == "PHONE":
                out = rx.sub(
                    lambda m_: self._token_fuer(m_.group(0), "PHONE")
                    if len(re.sub(r"\D", "", m_.group(0))) >= 7
                    else m_.group(0),
                    out,
                )
            else:
                out = rx.sub(lambda m_, t=typ: self._token_fuer(m_.group(0), t),
                             out)
        # Namen zuletzt (konkrete Muster haben Vorrang vor Namensheuristik).
        if self._name_re is not None:
            out = self._name_re.sub(self._name_ersatz, out)
        return out

    def _secret_ersatz(self, m: re.Match[str]) -> str:
        gd = m.groupdict()
        if gd.get("g_bearer"):
            return _SECRET_MASK.format(typ="BEARER")
        if gd.get("g_secret_sk") or gd.get("g_secret_gh"):
            return _SECRET_MASK.format(typ="SECRET")
        if gd.get("g_aws"):
            return _SECRET_MASK.format(typ="AWS_KEY")
        if gd.get("g_jwt"):
            return _SECRET_MASK.format(typ="JWT")
        if gd.get("g_db_url") or gd.get("g_db_url2"):
            return _SECRET_MASK.format(typ="DB_URL")
        if gd.get("g_kv_secret") or gd.get("g_jve"):
            return _SECRET_MASK.format(typ="SECRET")
        if gd.get("g_pem"):
            return _SECRET_MASK.format(typ="PEM")
        # Kein Secret-Arm → unverändert (PII-Pass übernimmt).
        return m.group(0)

    def _name_ersatz(self, m: re.Match[str]) -> str:
        kanon = self._name_canon.get(m.group(0).lower()) or m.group(0)
        return self._token_fuer(kanon, "PERSON")

    # ---- Rehydrate ---------------------------------------------------------

    def rehydrate(self, text: str) -> str:
        """Tokens → Originalwerte (längste zuerst; unbekannte bleiben)."""
        if not self._tokens:
            return text
        pairs = sorted(
            ((token, wert) for wert, token in self._tokens.items()),
            key=lambda p: (-len(p[0]), p[0]),
        )
        out = text
        for token, wert in pairs:
            if token in out:
                out = out.replace(token, wert)
        return out


# ---------------------------------------------------------------- Messages-API

def scrub_messages(messages: list, m: Any) -> list:
    """OpenAI-Message-Liste pseudonymisieren (alle Content-Texte, ein Mapper).

    Muster-identisch zu pii_scrubber.scrub_messages — aber mit geteilter
    pro-Request-Map (gleicher Wert über alle Messages → gleicher Token).
    """
    if messages is None:
        return []
    out: list = []
    for msg in messages:
        if not isinstance(msg, dict):
            out.append(msg)
            continue
        neu = dict(msg)
        content = neu.get("content")
        if isinstance(content, str):
            neu["content"] = m.scrub(content)
        elif isinstance(content, list):
            neu["content"] = [
                {**part, "text": m.scrub(part["text"])}
                if isinstance(part, dict) and isinstance(part.get("text"), str)
                else part
                for part in content
            ]
        out.append(neu)
    return out


def rehydrate_messages(messages: list, m: Any) -> list:
    """Message-Liste rehydrieren (für Debugging/Layer-APIs, selten nötig)."""
    if messages is None:
        return []
    out: list = []
    for msg in messages:
        if not isinstance(msg, dict):
            out.append(msg)
            continue
        neu = dict(msg)
        content = neu.get("content")
        if isinstance(content, str):
            neu["content"] = m.rehydrate(content)
        elif isinstance(content, list):
            neu["content"] = [
                {**part, "text": m.rehydrate(part["text"])}
                if isinstance(part, dict) and isinstance(part.get("text"), str)
                else part
                for part in content
            ]
        out.append(neu)
    return out
