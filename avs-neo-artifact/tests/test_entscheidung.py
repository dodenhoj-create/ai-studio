"""Automatisch generierte Tests: 1 Regel = 1 Testfall.
Quelle: Entscheidungstabelle entscheidungstabelle-0c643c (Entscheidungstabelle: RBAC-Zugriffsregeln (IDM))."""
import importlib.util
from pathlib import Path

_PFAD = Path(__file__).resolve().parent / 'entscheidung.py'

def _lade():
    spec = importlib.util.spec_from_file_location('entscheidung', _PFAD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_regel_r1():
    """Regel R1: {'rolle': 'admin', 'ressource': '-'} -> '{"access": "CRUD", "scope": "all"}'"""
    mod = _lade()
    ergebnis = mod.entscheide(rolle='admin', ressource='-')
    assert ergebnis == {"access": "CRUD", "scope": "all"}


def test_regel_r2():
    """Regel R2: {'rolle': 'user', 'ressource': '-'} -> '{"access": "own_data", "scope": "own+roles-read"}'"""
    mod = _lade()
    ergebnis = mod.entscheide(rolle='user', ressource='-')
    assert ergebnis == {"access": "own_data", "scope": "own+roles-read"}


def test_regel_r3():
    """Regel R3: {'rolle': 'viewer', 'ressource': '-'} -> '{"access": "read", "scope": "all"}'"""
    mod = _lade()
    ergebnis = mod.entscheide(rolle='viewer', ressource='-')
    assert ergebnis == {"access": "read", "scope": "all"}


def test_regel_r4():
    """Regel R4: {'rolle': '-', 'ressource': '-'} -> '{"access": "deny", "scope": "none"}'"""
    mod = _lade()
    ergebnis = mod.entscheide(rolle='-', ressource='-')
    assert ergebnis == {"access": "deny", "scope": "none"}
