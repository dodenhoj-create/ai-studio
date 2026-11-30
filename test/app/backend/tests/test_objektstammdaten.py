# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests fuer ObjektTypMeta / OBJEKT_TYPEN und validiere_objekt_baum() (§18.26)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.models import (  # noqa: E402
    OBJEKT_TYPEN,
    ObjektTypMeta,
    TOKEN_KOSTEN,
    TYPEN,
    validiere_objekt_baum,
)


# --------------------------------------------------------------- Hilfs-Daten

def _o(oid, typ, parent=None, children=None, status=None, data=None):
    return {
        "id": oid,
        "type": typ,
        "parent": parent,
        "children": list(children or []),
        "status": status,
        "data": data or {},
    }


def _baum_gueltig():
    """idee -> konzept -> prozess -> ET -> test + code (via modul)."""
    return [
        _o("i1", "idee", None, ["k1", "a1"], "entwurf"),
        _o("a1", "attribut", "i1", [], "entwurf"),
        _o("k1", "konzept", "i1", ["p1", "dm1"], "entwurf"),
        _o("dm1", "datenmodell", "k1", [], "entwurf"),
        _o("p1", "prozess", "k1", ["et1", "m1"], "entwurf"),
        _o("m1", "modul", "p1", ["c1"], "entwurf"),
        _o("et1", "entscheidungstabelle", "p1", ["t1"], "entwurf",
           data={"bedingungen": [{"name": "b", "werte": [0, 1]}],
                 "aktionen": [{"name": "a", "werte": [0, 1]}],
                 "regeln": [{"id": "r1", "bedingungen": [1], "aktionen": [1]}]}),
        _o("t1", "test", "et1", [], "entwurf"),
        _o("c1", "code", "m1", [], "generiert",
           data={"sprache": "python", "code": "print(1)"}),
    ]


# ------------------------------------------------------------------ Tests

def test_objekt_typen_alle_vorhanden():
    assert set(OBJEKT_TYPEN.keys()) == set(TYPEN)
    for typ, meta in OBJEKT_TYPEN.items():
        assert isinstance(meta, ObjektTypMeta)
        assert meta.id == typ
        assert TOKEN_KOSTEN[typ] == meta.token_kosten


def test_validiere_gueltiger_baum():
    assert validiere_objekt_baum(_baum_gueltig()) == []


def test_idee_unter_idee_verletzung():
    baum = _baum_gueltig()
    baum.append(_o("i2", "idee", None, [], "entwurf"))  # zweite Wurzel
    verletzungen = validiere_objekt_baum(baum)
    assert any("darf keinen parent haben" in v for v in verletzungen) or \
           any("Mehrere Wurzeln" in v for v in verletzungen)


def test_modul_direkt_unter_idee_verletzung():
    baum = _baum_gueltig()
    baum.append(_o("m1", "modul", "i1", [], "entwurf"))
    verletzungen = validiere_objekt_baum(baum)
    assert any("parent-Typ 'idee' nicht erlaubt" in v for v in verletzungen)


def test_entscheidungstabelle_direkt_unter_idee_verletzung():
    baum = _baum_gueltig()
    # ET direkt unter idee (statt unter prozess)
    baum.append(_o("et2", "entscheidungstabelle", "i1", [], "entwurf"))
    verletzungen = validiere_objekt_baum(baum)
    assert any("parent-Typ 'idee' nicht erlaubt" in v for v in verletzungen)


def test_code_status_entwurf_verletzung():
    baum = _baum_gueltig()
    baum.append(_o("c2", "code", "dm1", [], "entwurf",
                   data={"sprache": "sql", "code": "SELECT 1"}))
    verletzungen = validiere_objekt_baum(baum)
    assert any("status 'entwurf' nicht erlaubt" in v for v in verletzungen)


def test_idee_ohne_kinder_pflicht_verletzung():
    baum = _baum_gueltig()
    baum[0]["children"] = []  # idee hat keine Kinder mehr
    verletzungen = validiere_objekt_baum(baum)
    assert any("Pflicht-Kinder verletzt" in v for v in verletzungen)


def test_entscheidungstabelle_ohne_test_pflicht_verletzung():
    baum = _baum_gueltig()
    # ET (index 6 in _baum_gueltig) hat nur code, kein test
    baum[6]["children"] = []
    # test t1 haengt dann ohne parent im Baum — aber wir wollen nur die
    # Pflicht-Kinder-Verletzung pruefen, also entfernen wir t1 komplett.
    baum = [o for o in baum if o["id"] != "t1"]
    verletzungen = validiere_objekt_baum(baum)
    assert any("Pflicht-Kinder verletzt" in v and "entscheidungstabelle:et1" in v
               for v in verletzungen)


def test_fehlender_pflicht_typ_verletzung():
    baum = _baum_gueltig()
    baum = [o for o in baum if o["id"] != "dm1"]  # datenmodell entfernen
    verletzungen = validiere_objekt_baum(baum)
    assert any("Pflicht-Typ 'datenmodell' fehlt" in v for v in verletzungen)


def test_code_als_kind_von_idee_verletzung():
    baum = _baum_gueltig()
    baum.append(_o("c2", "code", "i1", [], "generiert",
                   data={"sprache": "python", "code": "x"}))
    verletzungen = validiere_objekt_baum(baum)
    assert any("parent-Typ 'idee' nicht erlaubt" in v for v in verletzungen)


def test_code_als_kind_von_datenmodell_ok():
    baum = _baum_gueltig()
    baum.append(_o("c2", "code", "dm1", [], "generiert",
                   data={"sprache": "sql", "code": "SELECT 1"}))
    verletzungen = validiere_objekt_baum(baum)
    assert not any("code:c2" in v for v in verletzungen)


def test_modul_als_kind_von_konzept_verletzung():
    baum = _baum_gueltig()
    baum.append(_o("m1", "modul", "k1", [], "entwurf"))
    verletzungen = validiere_objekt_baum(baum)
    assert any("parent-Typ 'konzept' nicht erlaubt" in v for v in verletzungen)


def test_blatt_mit_kindern_verletzung():
    baum = _baum_gueltig()
    # c1 (index 8) bekommt ein Kind, obwohl code ein Blatt-Typ ist
    baum[8]["children"] = ["c2"]
    baum.append(_o("c2", "code", "c1", [], "generiert",
                   data={"sprache": "python", "code": "x"}))
    verletzungen = validiere_objekt_baum(baum)
    assert any("Blatt-Typ 'code' darf keine Kinder haben" in v
               for v in verletzungen)
