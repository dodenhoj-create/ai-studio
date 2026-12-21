# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Zentrale Konfiguration: Pfade, LLM-Zugangsdaten.

API-Key-Reihenfolge:
1. Umgebungsvariable OLLAMA_API_KEY
2. app/.env (KEY=WERT-Zeilen)
3. Hermes-.env (Fallback auf dem Rechner des Nutzers)
"""
import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("KI_DATA_DIR", APP_DIR / "data"))
# Konzept-Verzeichnis (voller Konzept-Kreislauf, docker-compose Volume-Mount):
# erzeugte Konzepte werden von der Verfeinerungs-Pipeline als Markdown-Dateien
# hier abgelegt (/app/konzept/v00X/SLUG.md). Im Container ist das der Bind-Mount
# des Host-Verzeichnisses AI-Studio/konzept; außerhalb des Containers (Host-Dev,
# Tests) existiert das Verzeichnis i.d.R. nicht und der Hook schreibt nichts.
KI_KONZEPT_DIR = os.environ.get("KI_KONZEPT_DIR", "/app/konzept")

def _lade_llm_config() -> dict:
    """llm_config.yaml laden (Hermes-Vorbild: zentrale Datei statt ENV-Wüste).

    Pfad via KI_LLM_CONFIG_FILE überschreibbar (Tests, alternative Deployments).
    Fehlt sie oder ist kaputt -> leeres Dict, die config.py Defaults greifen.
    """
    pfad = Path(os.environ.get("KI_LLM_CONFIG_FILE")
                or (APP_DIR / "llm_config.yaml"))
    if not pfad.is_file():
        return {}
    try:
        import yaml
    except ImportError:  # PyYAML ist in requirements.txt — defensiv bleiben
        return {}
    try:
        daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — kaputte yaml darf das Backend nicht killen
        return {}
    return daten if isinstance(daten, dict) else {}


def _llm_cfg_hole(env_key: str, yaml_wert, default):
    """Config-Quelle nach Priorität: ENV > llm_config.yaml > Default.

    Leer gesetzte ENV gilt als nicht gesetzt — eine Fehlkonfiguration soll
    nicht stillschweigend ein leeres Modell erzeugen.
    """
    v = os.environ.get(env_key)
    if v is not None and v.strip():
        return v
    if yaml_wert is not None:
        return yaml_wert
    return default


_LLM_CONFIG = _lade_llm_config()
_LLM_CONFIG_MODELLE = _LLM_CONFIG.get("models") or {}
_LLM_CONFIG_LIMITS = _LLM_CONFIG.get("limits") or {}

# LLM-Einstellungen — Quellen-Priorität: ENV (KI_LLM_*) > llm_config.yaml >
# config.py Defaults. Modell-/Timeout-Wechsel ohne Rebuild: llm_config.yaml
# bearbeiten + Container neu starten (Compose-Mount /app/llm_config.yaml:ro).
LLM_PROVIDER = _llm_cfg_hole(
    "KI_LLM_PROVIDER", _LLM_CONFIG.get("provider"), "ollama-cloud")
LLM_BASE_URL = _llm_cfg_hole(
    "KI_LLM_BASE_URL", _LLM_CONFIG.get("base_url"), "https://ollama.com/v1")
LLM_MODEL = _llm_cfg_hole(
    "KI_LLM_MODEL", _LLM_CONFIG_MODELLE.get("default"), "glm-5.2")
LLM_TIMEOUT = float(_llm_cfg_hole(
    "KI_LLM_TIMEOUT", _LLM_CONFIG_LIMITS.get("timeout"), "300"))
LLM_MAX_TOKENS_CHAT = int(_llm_cfg_hole(
    "KI_LLM_MAX_TOKENS_CHAT", _LLM_CONFIG_LIMITS.get("max_tokens_chat"), "4000"))
LLM_MAX_TOKENS_GEN = int(_llm_cfg_hole(
    "KI_LLM_MAX_TOKENS_GEN", _LLM_CONFIG_LIMITS.get("max_tokens_gen"), "16000"))

# Modell-Routing je Aufgabe (Konzept §9.4 / §18.8): statt EIN Modell für alles
# bekommt jede Aufgabe das Modell, das sie am besten löst. Jede Variable fällt
# auf ihren llm_config.yaml-Key und erst dann auf LLM_MODEL zurück — ohne die
# ENV-Variablen verhält sich der Import exakt wie vorher (ein Modell für alles).
LLM_MODEL_CHAT = _llm_cfg_hole(
    "KI_LLM_MODEL_CHAT", _LLM_CONFIG_MODELLE.get("chat"), LLM_MODEL)
LLM_MODEL_VERFEINERN = _llm_cfg_hole(
    "KI_LLM_MODEL_VERFEINERN", _LLM_CONFIG_MODELLE.get("verfeinern"), LLM_MODEL)
LLM_MODEL_VERFEINERN_TECHNISCH = _llm_cfg_hole(
    "KI_LLM_MODEL_VERFEINERN_TECHNISCH",
    _LLM_CONFIG_MODELLE.get("verfeinern_technisch"), LLM_MODEL)
LLM_MODEL_CODEGEN = _llm_cfg_hole(
    "KI_LLM_MODEL_CODEGEN", _LLM_CONFIG_MODELLE.get("codegen"), LLM_MODEL)


# A2A-Sidecar (Konzept §18.2 / §18.6): Der Projekt-Chat kann statt direkt zu
# ollama-cloud über den Hermes-Sidecar (Container `sidecar-prod`,
# A2A/JSON-RPC) geroutet werden. Fällt bei Fehlern automatisch auf den
# direkten LLM-Call zurück (siehe chat.projekt_chat).
A2A_SIDECAR_ENABLED = os.environ.get(
    "A2A_SIDECAR_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")
A2A_SIDECAR_URL = os.environ.get(
    "A2A_SIDECAR_URL", "http://host.docker.internal:9903").strip().rstrip("/")
A2A_SIDECAR_TOKEN = os.environ.get("A2A_SIDECAR_TOKEN", "").strip()
# Kontext-Präfix der A2A-contextId (der Sidecar zählt Turns je contextId).
A2A_SIDECAR_CONTEXT = os.environ.get("A2A_SIDECAR_CONTEXT", "aistudio-prod").strip()
# Client-Wartezeit: muss über A2A_REPLY_TIMEOUT des Sidecars (Default 300s) liegen,
# sonst bricht der Client ab, bevor die Agent-Antwort da ist.
A2A_SIDECAR_TIMEOUT = float(os.environ.get("A2A_TIMEOUT", "310"))


# OpenRouter (Fallback für Modelle, die nicht auf ollama-cloud laufen)
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

# Fallback-LLM (konfigurierbar via llm_config.yaml fallback-Section)
# Bei Fallback-Modell nicht auf primärem Provider verfügbar → nutze Fallback-Provider
_LLM_CONFIG_FALLBACK = _LLM_CONFIG.get("fallback") or {}
FALLBACK_PROVIDER = _llm_cfg_hole(
    "KI_LLM_FALLBACK_PROVIDER", _LLM_CONFIG_FALLBACK.get("provider"), "mistral")
FALLBACK_BASE_URL = _llm_cfg_hole(
    "KI_LLM_FALLBACK_BASE_URL", _LLM_CONFIG_FALLBACK.get("base_url"), "https://api.eu.mistral.ai/v1")
FALLBACK_MODEL = _llm_cfg_hole(
    "KI_LLM_FALLBACK_MODEL", _LLM_CONFIG_FALLBACK.get("model"), "zai-glm-5-4")
FALLBACK_API_KEY = (_LLM_CONFIG_FALLBACK.get("api_key")
                       or os.environ.get("MISTRAL_API_KEY", "")
                       or os.environ.get("KI_LLM_FALLBACK_API_KEY", ""))

# PostgreSQL (Phase 2 — DSGVO-konforme Skalierung)
# DATABASE_URL-Format: postgresql://user:pass@host:5432/dbname
# Gradual Migration: ohne DATABASE_URL läuft alles wie vorher (SQLite/JSON).
DATABASE_URL = os.environ.get("DATABASE_URL", "")
PG_ENABLED = bool(DATABASE_URL)
# Optionales Schema (search_path) innerhalb der Datenbank — z.B.
# 'ki_entwicklung_test', damit sich Test/Prod in derselben DB nicht in die
# Quere kommen. Leer = Standard-Schema (`public`).
PG_SCHEMA = os.environ.get("PG_SCHEMA", "")

# Phase 3.1: Redis/arq Queue (Konzept §19.9) — siehe backend/queue.py.
# REDIS_URL gesetzt: Batch-Aufgaben (Verfeinerung/Code-Gen/Import) laufen
# als arq-Jobs; REDIS_URL leer: alter Direktpfad (Gradual Migration).
REDIS_URL = os.environ.get("REDIS_URL", "").strip()
QUEUE_ENABLED = bool(REDIS_URL)


def _parse_env_file(path: Path) -> dict:
    if not path.is_file():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def lade_api_key() -> str:
    """API-Key aus ENV, app/.env oder Hermes-.env holen."""
    key = os.environ.get("OLLAMA_API_KEY", "").strip()
    if key:
        return key
    key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if key:
        return key
    for pfad in (APP_DIR / ".env",
                 Path.home() / "AppData/Local/hermes/.env"):
        key = _parse_env_file(pfad).get("OLLAMA_API_KEY", "").strip()
        if key:
            return key
        key = _parse_env_file(pfad).get("MISTRAL_API_KEY", "").strip()
        if key:
            return key
    return ""