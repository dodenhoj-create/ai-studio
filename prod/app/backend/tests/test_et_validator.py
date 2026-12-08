# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests für et_validator (Argon Tipp 2, deterministische ET-Validierung).

Deckt ab:
- Vollständigkeit (binär + mehrwertig, mit don't-care, mit else)
- Widersprüche
- Redundanzen (identisch + Abdeckung)
- Konsolidierungs-Vorschläge
- Edge Cases (leere Inputs, fehlende Felder, Unicode-Alias)
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend import et_validator  # noqa: E402


# -------------------------------------------------------- Vollständigkeit

def test_binär_komplett():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"bedingungen": {"a": "j", "b": "j"}, "aktionen": {"x": "j"}},
        {"bedingungen": {"a": "j", "b": "n"}, "aktionen": {"x": "n"}},
        {"bedingungen": {"a": "n", "b": "j"}, "aktionen": {"x": "n"}},
        {"bedingungen": {"a": "n", "b": "n"}, "aktionen": {"x": "n"}},
    ]
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is True
    assert res["missing_combinations"] == []


def test_binär_unvollständig_eine_fehlt():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"bedingungen": {"a": "j", "b": "j"}, "aktionen": {"x": "j"}},
        {"bedingungen": {"a": "j", "b": "n"}, "aktionen": {"x": "n"}},
        {"bedingungen": {"a": "n", "b": "j"}, "aktionen": {"x": "n"}},
    ]
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is False
    assert res["missing_combinations"] == [{"a": "n", "b": "n"}]
    assert any("fehlende Kombination" in w for w in res["warnings"])


def test_drei_bedingungen_sieben_von_acht():
    c = [{"name": "a"}, {"name": "b"}, {"name": "c"}]
    r = [
        {"bedingungen": {"a": a, "b": b, "c": cc}, "aktionen": {"x": "j"}}
        for a in ("j", "n")
        for b in ("j", "n")
        for cc in ("j", "n")
        if not (a == "n" and b == "n" and cc == "n")
    ]
    assert len(r) == 7
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is False
    assert res["missing_combinations"] == [{"a": "n", "b": "n", "c": "n"}]


def test_dontcare_deckt_mehrere_kombinationen():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"bedingungen": {"a": "-", "b": "j"}, "aktionen": {"x": "j"}},
        {"bedingungen": {"a": "j", "b": "n"}, "aktionen": {"x": "n"}},
        {"bedingungen": {"a": "n", "b": "n"}, "aktionen": {"x": "n"}},
    ]
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is True


def test_mehrwertig_kreuzprodukt():
    c = [{"name": "status", "werte": ["aktiv", "inaktiv"]}, {"name": "vip"}]
    # 2 x 2 = 4 Kombinationen, nur 1 gedeckt.
    r = [{"bedingungen": {"status": "aktiv", "vip": "j"}, "aktionen": {"x": "j"}}]
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is False
    assert len(res["missing_combinations"]) == 3
    assert {"status": "inaktiv", "vip": "n"} in res["missing_combinations"]


def test_else_regel_macht_komplett():
    c = [{"name": "a"}]
    r = [
        {"bedingungen": {"a": "j"}, "aktionen": {"x": "j"}},
        {"bedingungen": {}, "aktionen": {"x": "n"}, "else": True},
    ]
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is True
    assert res["missing_combinations"] == []


# -------------------------------------------------------- Widersprüche

def test_widerspruch_gleiche_bedingungen_verschiedene_aktionen():
    c = [{"name": "a"}]
    r = [
        {"id": "R3", "bedingungen": {"a": "j"}, "aktionen": {"x": "j"}},
        {"id": "R7", "bedingungen": {"a": "j"}, "aktionen": {"x": "n"}},
    ]
    res = et_validator.validate_et(c, r)
    assert len(res["contradictions"]) == 1
    assert res["contradictions"][0]["rule_a"] == "R3"
    assert res["contradictions"][0]["rule_b"] == "R7"
    assert any("Widerspruch Regel R3 vs Regel R7" in w for w in res["warnings"])


def test_widerspruch_mit_dontcare_ueberlappung():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"id": "R1", "bedingungen": {"a": "j", "b": "-"}, "aktionen": {"x": "j"}},
        {"id": "R2", "bedingungen": {"a": "j", "b": "n"}, "aktionen": {"x": "n"}},
    ]
    res = et_validator.validate_et(c, r)
    # R1 deckt (a=j, b=n) ab — Überschneidung mit R2 → Widerspruch.
    assert len(res["contradictions"]) == 1


# -------------------------------------------------------- Redundanzen

def test_redundanz_identische_regeln():
    c = [{"name": "a"}]
    r = [
        {"id": "R5", "bedingungen": {"a": "j"}, "aktionen": {"x": "j"}},
        {"id": "R9", "bedingungen": {"a": "j"}, "aktionen": {"x": "j"}},
    ]
    res = et_validator.validate_et(c, r)
    assert len(res["redundancies"]) == 2  # jede deckt die andere
    ids = {(e["rule"], e["covered_by"]) for e in res["redundancies"]}
    assert ("R5", "R9") in ids
    assert ("R9", "R5") in ids
    assert any("Redundanz Regel R5" in w for w in res["warnings"])


def test_redundanz_abdeckung_durch_allgemeinere_regel():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"id": "R1", "bedingungen": {"a": "j"}, "aktionen": {"x": "j"}},
        {"id": "R2", "bedingungen": {"a": "j", "b": "n"}, "aktionen": {"x": "j"}},
    ]
    res = et_validator.validate_et(c, r)
    # R2 wird vollständig von R1 abgedeckt.
    assert {"rule": "R2", "covered_by": "R1"} in res["redundancies"]


def test_keine_redundanz_bei_unterschiedlichen_aktionen():
    c = [{"name": "a"}]
    r = [
        {"id": "R1", "bedingungen": {"a": "j"}, "aktionen": {"x": "j"}},
        {"id": "R2", "bedingungen": {"a": "j"}, "aktionen": {"x": "n"}},
    ]
    res = et_validator.validate_et(c, r)
    assert res["redundancies"] == []
    # aber Widerspruch!
    assert len(res["contradictions"]) == 1


# -------------------------------------------------------- Konsolidierung

def test_konsolidierung_vorschlag_eine_differenz():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"id": "R1", "bedingungen": {"a": "j", "b": "j"}, "aktionen": {"x": "j"}},
        {"id": "R2", "bedingungen": {"a": "j", "b": "n"}, "aktionen": {"x": "j"}},
    ]
    res = et_validator.validate_et(c, r)
    assert len(res["consolidation_suggestions"]) == 1
    s = res["consolidation_suggestions"][0]
    assert s["merge_on"] == "b"
    assert any("Konsolidierung" in w for w in res["warnings"])


def test_keine_konsolidierung_bei_zwei_differenzen():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"id": "R1", "bedingungen": {"a": "j", "b": "j"}, "aktionen": {"x": "j"}},
        {"id": "R2", "bedingungen": {"a": "n", "b": "n"}, "aktionen": {"x": "j"}},
    ]
    res = et_validator.validate_et(c, r)
    assert res["consolidation_suggestions"] == []


def test_keine_konsolidierung_bei_unterschiedlichen_aktionen():
    c = [{"name": "a"}, {"name": "b"}]
    r = [
        {"id": "R1", "bedingungen": {"a": "j", "b": "j"}, "aktionen": {"x": "j"}},
        {"id": "R2", "bedingungen": {"a": "j", "b": "n"}, "aktionen": {"x": "n"}},
    ]
    res = et_validator.validate_et(c, r)
    assert res["consolidation_suggestions"] == []


# -------------------------------------------------------- Edge Cases

def test_leere_bedingungen_oder_regeln():
    assert et_validator.validate_et([], [])["is_complete"] is True
    res = et_validator.validate_et([{"name": "a"}], [])
    assert res["is_complete"] is False
    assert len(res["missing_combinations"]) == 2


def test_umlaut_alias_funktioniert():
    f = et_validator.validate_entgültig  # noqa: E501
    assert f is et_validator.validate_et
    res = f([{"name": "a"}], [])
    assert "warnings" in res


def test_conditions_als_dict_toleriert():
    # dict-Form wird vom alten et_validierung-Format unterstützt — wir tolerieren.
    res = et_validator.validate_et({"a": ["j", "n"]}, [])
    assert res["is_complete"] is False
    assert len(res["missing_combinations"]) == 2


# ------------------------------------- Mehrwertige Domains (Dogfood-Bug)

def test_mehrwertige_domain_case_erhalten():
    # Bug-Reproduktion (Dogfood c30707): _norm_wert lowercased Zellwerte
    # ('XML-Objektliste' → 'xml-objektliste'), die matchten dann nicht mehr
    # gegen den Wertebereich → falsche "fehlende Kombinationen".
    c = [{"name": "HTTP-Statuscode", "werte": ["200", "401"]},
         {"name": "Antwortkörper", "werte": ["XML-Objektliste", "leer", "Fehlermeldung"]}]
    r = [
        {"id": "R1", "bedingungen": {"HTTP-Statuscode": "200",
                                     "Antwortkörper": "XML-Objektliste"},
         "aktionen": {"Verarbeitung": "Pagination-Controller aufrufen"}},
        {"id": "R2", "bedingungen": {"HTTP-Statuscode": "200",
                                     "Antwortkörper": "leer"},
         "aktionen": {"Verarbeitung": "Leeres Ergebnis zurückgeben"}},
        {"id": "R3", "bedingungen": {"HTTP-Statuscode": "401",
                                     "Antwortkörper": "*"},
         "aktionen": {"Verarbeitung": "Export abbrechen und Fehler protokollieren"}},
    ]
    res = et_validator.validate_et(c, r)
    # Fehlt nur (200, Fehlermeldung) — R1 deckt (200, XML-Objektliste) ab,
    # R3 als don't-care deckt alle 401er ab.
    assert res["missing_combinations"] == [
        {"HTTP-Statuscode": "200", "Antwortkörper": "Fehlermeldung"}]


def test_mehrwertige_idm_tabelle_vollstaendig():
    # Dogfood IDM-Tabelle: 4 Rolle-Werte, je eine Regel; binär j/n ist hier
    # NICHT der Wertebereich → 'rolle=j/rolle=n' darf nicht gemeldet werden.
    c = [{"name": "rolle", "werte": ["admin", "mitarbeiter", "partner", "keine"]}]
    r = [
        {"id": "R1", "bedingungen": {"rolle": "admin"}, "aktionen": {"z": "alle"}},
        {"id": "R2", "bedingungen": {"rolle": "mitarbeiter"}, "aktionen": {"z": "eigene"}},
        {"id": "R3", "bedingungen": {"rolle": "partner"}, "aktionen": {"z": "partner"}},
        {"id": "R4", "bedingungen": {"rolle": "keine"}, "aktionen": {"z": "verweigern"}},
    ]
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is True
    assert res["missing_combinations"] == []


def test_mehrwertige_domain_fehlt_wirklich():
    c = [{"name": "rolle", "werte": ["admin", "user"]}]
    r = [{"id": "R1", "bedingungen": {"rolle": "admin"}, "aktionen": {"x": "ja"}}]
    res = et_validator.validate_et(c, r)
    assert res["missing_combinations"] == [{"rolle": "user"}]


def test_else_deckt_komplett_ab_und_wird_als_else_gezaehlt():
    c = [{"name": "rolle", "werte": ["admin", "user", "gast"]}]
    r = [
        {"id": "R1", "bedingungen": {"rolle": "admin"}, "aktionen": {"x": "alle"}},
        {"id": "ELSE", "bedingungen": {"rolle": "nicht_admin"},
         "aktionen": {"x": "ja"}, "else": True},
    ]
    res = et_validator.validate_et(c, r)
    assert res["is_complete"] is True
    assert res["contradictions"] == []


def test_conditions_als_strings_toleriert():
    res = et_validator.validate_et(["a", "b"], [])
    assert res["is_complete"] is False
    assert len(res["missing_combinations"]) == 4


def test_response_schema_vollständig():
    res = et_validator.validate_et([{"name": "a"}], [])
    erw = {"is_complete", "missing_combinations", "contradictions",
           "redundancies", "consolidation_suggestions", "warnings"}
    assert erw.issubset(res.keys())
