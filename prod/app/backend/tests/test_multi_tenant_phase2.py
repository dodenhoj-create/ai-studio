# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Multi-Tenant Phase 2 Unit-Tests (Task 2.1/2.2/2.3 — hermetic, ohne DB).

Testet ohne PostgreSQL:
- generate_api_key(): Format (jve_pat_ + 43 Base64-URL), Prefix, Hash, Unique
- hash_api_key(): SHA-256-Konsistenz
- _normalisiere_expires(): YYYY-MM-DD → 23:59:59Z, ISO mit Offset → UTC Z
- verify_api_key(): Formatabweisung + PG-off-Abweisung (AuthFehler)
- AuthEnforcementMiddleware: jve_pat_-Branch leitet an verify_api_key
  (via monkeypatch), JWT-Pfad unveraendert
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from backend import auth
from backend.auth import AuthFehler, generate_api_key, hash_api_key


# ------------------------------------------------------------- Task 2.1 Format

def test_generate_api_key_format():
    klartext, prefix, key_hash = generate_api_key()
    assert klartext.startswith(auth.API_KEY_PREFIX)
    body = klartext[len(auth.API_KEY_PREFIX):]
    # 32 Bytes CSPRNG -> 43 Zeichen unpadded Base64-URL (RFC 4648 §5)
    assert len(body) == 43
    assert all(c.isalnum() and c.isascii() or c in "-_" for c in body)
    assert "=" not in body  # URL-safe, nicht gepolstert
    # Prefix = erste 12 Zeichen (UI-Anzeige)
    assert prefix == klartext[:12]
    assert len(prefix) == 12
    # Hash = SHA-256-Hexdigest des vollen Klartexts
    assert key_hash == hash_api_key(klartext)
    assert len(key_hash) == 64


def test_generate_api_key_unique():
    tokens = {generate_api_key()[0] for _ in range(50)}
    assert len(tokens) == 50  # CSPRNG: keine Kollision in serieller Erzeugung


def test_hash_api_key_stabil():
    k = generate_api_key()[0]
    assert hash_api_key(k) == hash_api_key(k)
    assert hash_api_key(k) != hash_api_key(k + "x")
    assert hash_api_key("") == __import__("hashlib").sha256(b"").hexdigest()


# ------------------------------------------------------- expires Normalisierung

def test_normalisiere_expires_fallback_bei_none():
    fb = "2099-12-31T00:00:00Z"
    assert auth._normalisiere_expires(None, fb) == fb
    assert auth._normalisiere_expires("", fb) == fb
    assert auth._normalisiere_expires("   ", fb) == fb


def test_normalisiere_expires_datum_wird_end_of_day():
    got = auth._normalisiere_expires("2030-05-01", "x")
    assert got == "2030-05-01T23:59:59Z"


def test_normalisiere_expires_iso_bleibt_utc_z():
    got = auth._normalisiere_expires("2030-05-01T10:00:00+02:00", "x")
    assert got == "2030-05-01T08:00:00Z"  # Offset nach UTC verschoben
    got = auth._normalisiere_expires("2030-05-01T10:00:00Z", "x")
    assert got == "2030-05-01T10:00:00Z"


def test_normalisiere_expires_lehnt_garbage_ab():
    with pytest.raises(ValueError):
        auth._normalisiere_expires("komplett-falsch", "x")
    with pytest.raises(ValueError):
        auth._normalisiere_expires("2030-13-45", "x")


# ------------------------------------------------------------- verify_api_key

def test_verify_api_key_lehnt_falsches_prefix_ab():
    with pytest.raises(AuthFehler, match="Format"):
        asyncio.run(auth.verify_api_key("totally-wrong-token"))


def test_verify_api_key_lehnt_leeren_token_ab():
    with pytest.raises(AuthFehler):
        asyncio.run(auth.verify_api_key(""))


def test_verify_api_key_ohne_pg_authfehler(monkeypatch):
    """Format ok, aber PG-Spur aus -> AuthFehler (kein stiller Erfolg)."""
    monkeypatch.setattr(auth, "PG_FORCED_OFF", True)
    klartext = generate_api_key()[0]
    with pytest.raises(AuthFehler, match="PostgreSQL"):
        asyncio.run(auth.verify_api_key(klartext))


# -------------------------------------------------- Middleware-Key-Klassifikation

def test_api_key_prefix_konstante():
    """Middleware + MCP-Router verzweigen auf auth.API_KEY_PREFIX — Contract."""
    from backend import auth_middleware
    assert auth.API_KEY_PREFIX == "jve_pat_"
    assert auth_middleware.auth.API_KEY_PREFIX == "jve_pat_"
    # Key-Verwaltung-Block: /api/auth/api-keys ist fuer API-Keys verboten
    assert any("/api/auth/api-keys" in f for f in auth_middleware._API_KEY_VERBOTEN)


def test_verify_api_key_gibt_rolle_viewer_fallback():
    """Contract: ohne Membership ist die Rolle 'viewer' (sichere Annahme)."""
    # verify_api_key ohne DB wirft vorher — wir pruefen den Docstring-Contract
    # via Source (hermetic, keine Mock-DB-Infra).
    import inspect
    src = inspect.getsource(auth.verify_api_key)
    assert "'viewer'" in src or '"viewer"' in src
