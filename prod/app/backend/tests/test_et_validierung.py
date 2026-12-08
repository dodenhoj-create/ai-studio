# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: ET-Validierung (Konzept §10.3).

Deckt Vollständigkeit, Konsistenz, Redundanz, Else-Regel und den
API-Endpoint POST /api/objekte/{oid}/validieren_et ab. Netzwerkfrei —
Storage läuft auf einem Temp-Verzeichnis.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import et_validierung, storage  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


def _et(**kw):
    """Minimale ET-Daten."""
    d = {"name": "T", "bedingungen": {"a": "j/n"}, "aktionen": {"x": "j/n"},
         "regeln": []}
    d.update(kw)
    return d


def _regel(rid, bed, akt, **extra):
    r = {"id": rid, "bedingungen": bed, "aktionen": akt}
    r.update(extra)
    return r


# --------------------------------------------------------- Vollständigkeit

def test_vollstaendig_zwei_regeln_ohne_dontcare():
    et = _et(regeln=[
        _regel("R1", {"a": "j"}, {"x": "j"}),
        _regel("R2", {"a": "n"}, {"x": "n"}),
    ])
    assert et_validierung.pruefe_vollstaendigkeit(et) == []


def test_unvollstaendig_fehlende_kombination():
    et = _et(regeln=[_regel("R1", {"a": "j"}, {"x": "j"})])
    fehlend = et_validierung.pruefe_vollstaendigkeit(et)
    assert fehlend == [{"a": "n"}]


def test_vollstaendig_durch_dontcare():
    et = _et(bedingungen={"a": "j/n", "b": "j/n"}, regeln=[
        _regel("R1", {"a": "j", "b": "-"}, {"x": "j"}),
        _regel("R2", {"a": "n", "b": "-"}, {"x": "n"}),
    ])
    assert et_validierung.pruefe_vollstaendigkeit(et) == []


def test_unvollstaendig_trotz_dontcare_teilweise():
    et = _et(bedingungen={"a": "j/n", "b": "j/n"}, regeln=[
        _regel("R1", {"a": "j", "b": "j"}, {"x": "j"}),
        _regel("R2", {"a": "n", "b": "-"}, {"x": "n"}),
    ])
    assert et_validierung.pruefe_vollstaendigkeit(et) == [{"a": "j", "b": "n"}]


def test_unvollstaendig_gemildert_durch_else():
    et = _et(regeln=[
        _regel("R1", {"a": "j"}, {"x": "j"}),
        _regel("R-ELSE", {}, {"x": "n"}, **{"else": True}),
    ])
    assert et_validierung.pruefe_vollstaendigkeit(et) == []
    assert et_validierung.pruefe_else(et) is True


# ------------------------------------------------------------- Konsistenz

def test_konsistent_keine_ueberlappung():
    et = _et(regeln=[
        _regel("R1", {"a": "j"}, {"x": "j"}),
        _regel("R2", {"a": "n"}, {"x": "n"}),
    ])
    assert et_validierung.pruefe_konsistenz(et) == []


def test_konsistent_ueberlappung_gleiche_aktionen():
    # Überlappung mit identischen Aktionen ist kein Widerspruch
    # (ggf. Redundanz, nicht Konsistenz-Bruch).
    et = _et(bedingungen={"a": "j/n", "b": "j/n"}, regeln=[
        _regel("R1", {"a": "j", "b": "-"}, {"x": "j"}),
        _regel("R2", {"a": "j", "b": "j"}, {"x": "j"}),
    ])
    assert et_validierung.pruefe_konsistenz(et) == []


def test_widerspruch_erkannt():
    et = _et(bedingungen={"a": "j/n", "b": "j/n"}, regeln=[
        _regel("R1", {"a": "j", "b": "-"}, {"x": "j"}),
        _regel("R2", {"a": "j", "b": "j"}, {"x": "n"}),
    ])
    w = et_validierung.pruefe_konsistenz(et)
    assert len(w) == 1
    assert {w[0]["regel_a"], w[0]["regel_b"]} == {"R1", "R2"}


def test_kein_widerspruch_disjunkt():
    et = _et(bedingungen={"a": "j/n", "b": "j/n"}, regeln=[
        _regel("R1", {"a": "j"}, {"x": "j"}),
        _regel("R2", {"a": "n"}, {"x": "n"}),
    ])
    assert et_validierung.pruefe_konsistenz(et) == []


# ------------------------------------------------------------- Redundanz

def test_redundanz_erkannt():
    et = _et(bedingungen={"a": "j/n", "b": "j/n"}, regeln=[
        _regel("R1", {"a": "j", "b": "-"}, {"x": "j"}),
        _regel("R2", {"a": "j", "b": "j"}, {"x": "j"}),  # ⊂ R1, gleiche Aktion
        _regel("R3", {"a": "n", "b": "-"}, {"x": "n"}),
    ])
    red = et_validierung.pruefe_redundanz(et)
    assert red == [{"regel": "R2", "abgedeckt_von": "R1"}]


def test_keine_redundanz_bei_anderen_aktionen():
    et = _et(bedingungen={"a": "j/n", "b": "j/n"}, regeln=[
        _regel("R1", {"a": "j", "b": "-"}, {"x": "j"}),
        _regel("R2", {"a": "j", "b": "j"}, {"x": "n"}),  # Widerspruch, nicht Redundanz
    ])
    assert et_validierung.pruefe_redundanz(et) == []


# ---------------------------------------------------------------- Else

def test_else_erkannt():
    et = _et(regeln=[_regel("R1", {"a": "j"}, {"x": "j"}),
                     _regel("ELSE", {}, {"x": "n"}, **{"else": True})])
    assert et_validierung.pruefe_else(et) is True


def test_else_fehlt():
    et = _et(regeln=[_regel("R1", {"a": "j"}, {"x": "j"})])
    assert et_validierung.pruefe_else(et) is False


# --------------------------------------------------------- validiere_et

def test_validiere_et_schreibt_data(temp_dir):
    obj = storage.neues_objekt("entscheidungstabelle", "Kredit",
                               data=_et(regeln=[
                                   _regel("R1", {"a": "j"}, {"x": "j"}),
                                   _regel("R2", {"a": "n"}, {"x": "n"}),
                               ]))
    erg = et_validierung.validiere_et(obj["id"])
    assert erg["valid"] is True
    assert erg["vollstaendig"] and erg["konsistent"] and erg["redundanzfrei"]
    geladen = storage.lade_objekt(obj["id"])
    assert geladen["data"]["et_validiert"] is True
    assert "et_validierung" in geladen["data"]


def test_validiere_et_fehlerhaft(temp_dir):
    obj = storage.neues_objekt("entscheidungstabelle", "Kaputt",
                               data=_et(bedingungen={"a": "j/n", "b": "j/n"},
                                        regeln=[
                                            _regel("R1", {"a": "j", "b": "-"},
                                                   {"x": "j"}),
                                            # fehlt: a=n,* und a=j,b=n-Fall hat
                                            # eigenen Eintrag mit Konflikt:
                                            _regel("R2", {"a": "j", "b": "j"},
                                                   {"x": "n"}),
                                        ]))
    erg = et_validierung.validiere_et(obj["id"])
    assert erg["valid"] is False
    assert erg["konsistent"] is False
    assert erg["vollstaendig"] is False
    assert erg["fehlende_kombinationen"]
    assert erg["widersprueche"]


def test_validiere_et_falsches_type(temp_dir):
    obj = storage.neues_objekt("prozess", "Kein ET")
    with pytest.raises(ValueError):
        et_validierung.validiere_et(obj["id"])


# ----------------------------------------------------------- API-Endpoint

def test_endpoint_validieren_et(temp_dir):
    obj = storage.neues_objekt("entscheidungstabelle", "API-ET",
                               data=_et(regeln=[
                                   _regel("R1", {"a": "j"}, {"x": "j"}),
                                   _regel("R2", {"a": "n"}, {"x": "n"}),
                               ]))
    client = TestClient(app)
    r = client.post(f"/api/objekte/{obj['id']}/validieren_et")
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is True
    assert body["vollstaendig"] and body["konsistent"]
    assert "hat_else" in body and body["hat_else"] is False
    assert any("Else" in w for w in body["warnings"])


def test_endpoint_404_bei_unbekanntem_objekt(temp_dir):
    client = TestClient(app)
    r = client.post("/api/objekte/gibts_nicht/validieren_et")
    assert r.status_code == 404


def test_endpoint_422_bei_falschem_typ(temp_dir):
    obj = storage.neues_objekt("idee", "Keine Tabelle")
    client = TestClient(app)
    r = client.post(f"/api/objekte/{obj['id']}/validieren_et")
    assert r.status_code == 422


# ------------------------------------- Mehrwertige Domains + Else (Dogfood)

def test_mehrwertige_domain_vollstaendig():
    # Editor-Format: Spalte mit werte-Domain; jeder Wert hat eine Regel.
    # Vor dem Fix lief hier 2^n über j/n → 'rolle=j/rolle=n' als fehlend.
    et = {"bedingungen": [{"name": "rolle",
                           "werte": ["admin", "mitarbeiter", "partner", "keine"]}],
          "aktionen": [{"name": "zugriff", "werte": ["erlauben", "verweigern"]}],
          "regeln": [
              _regel("R1", {"rolle": "admin"}, {"zugriff": "erlauben"}),
              _regel("R2", {"rolle": "mitarbeiter"}, {"zugriff": "verweigern"}),
              _regel("R3", {"rolle": "partner"}, {"zugriff": "verweigern"}),
              _regel("R4", {"rolle": "keine"}, {"zugriff": "verweigern"}),
          ]}
    assert et_validierung.pruefe_vollstaendigkeit(et) == []


def test_mehrwertige_domain_fehlende_kombination():
    et = {"bedingungen": [{"name": "rolle", "werte": ["admin", "user"]}],
          "aktionen": [{"name": "x", "werte": ["ja", "nein"]}],
          "regeln": [_regel("R1", {"rolle": "admin"}, {"x": "ja"})]}
    assert et_validierung.pruefe_vollstaendigkeit(et) == [{"rolle": "user"}]


def test_else_aktion_zaehlt_als_else():
    # Catch-All/Default: nicht-leere else_aktion = Else vorhanden.
    et = _et(regeln=[_regel("R1", {"a": "j"}, {"x": "j"})],
             **{"else_aktion": {"x": "n"}})
    assert et_validierung.pruefe_else(et) is True


def test_catchall_regel_ist_else():
    # Regel ohne alle Bedingungen (alle don't-care) wirkt als Else/Catch-All.
    et = _et(regeln=[_regel("R1", {"a": "j"}, {"x": "j"}),
                     _regel("ELSE", {}, {"x": "n"})])
    assert et_validierung.pruefe_else(et) is True


def test_kein_else_ohne_zeichen():
    et = _et(regeln=[_regel("R1", {"a": "j"}, {"x": "j"})],
             **{"else_aktion": {}})
    assert et_validierung.pruefe_else(et) is False


def test_validiere_et_idm_tabelle_validiert(temp_dir):
    # Echte Dogfood-IDM-Tabelle (4 Mehrwert-Regeln) → ET_VALIDATED = True.
    obj = storage.neues_objekt(
        "entscheidungstabelle", "IDM-Anmeldungen",
        data={"bedingungen": [{"name": "rolle",
                               "werte": ["admin", "mitarbeiter", "partner", "keine"]}],
              "aktionen": [{"name": "zugriff", "werte": ["erlauben", "verweigern"]}],
              "regeln": [
                  {"id": "R1", "bedingungen": {"rolle": "admin"},
                   "aktionen": {"zugriff": "erlauben"}},
                  {"id": "R2", "bedingungen": {"rolle": "mitarbeiter"},
                   "aktionen": {"zugriff": "verweigern"}},
                  {"id": "R3", "bedingungen": {"rolle": "partner"},
                   "aktionen": {"zugriff": "verweigern"}},
                  {"id": "R4", "bedingungen": {"rolle": "keine"},
                   "aktionen": {"zugriff": "verweigern"}, "else": True},
              ]})
    erg = et_validierung.validiere_et(obj["id"])
    assert erg["valid"] is True
    assert erg["vollstaendig"] and erg["konsistent"] and erg["redundanzfrei"]
    assert erg["hat_else"] is True
    geladen = storage.lade_objekt(obj["id"])
    assert geladen["data"]["et_validiert"] is True
