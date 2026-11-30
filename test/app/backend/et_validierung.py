# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Validierung von Entscheidungstabellen (Konzept §10.3).

Prüft Vollständigkeit (alle binären Bedingungskombinationen abgedeckt),
Konsistenz (keine sich überschneidenden Regeln mit unterschiedlichen
Aktionen), Redundanz (eine Regel deckt eine andere vollständig ab) und
das Vorhandensein einer Else-Regel.

ET-Format (row-based):
    {
      "bedingungen": {"a": "j/n", ...}     # Namen der Bedingungen
      "aktionen":    {"x": "j/n", ...},    # Namen der Aktionen
      "regeln": [
        {"id": "R1",
         "bedingungen": {"a": "j", "b": "-"},   # '-' = don't care
         "aktionen":    {"x": "j"}}
      ]
    }
"""
from __future__ import annotations

from itertools import product
from typing import Any

from . import storage

DONT_CARE = {"-", "*", "", None}
JA = {"j", "ja", "yes", "true", "1", "x"}
NEIN = {"n", "nein", "no", "false", "0"}


def _norm_wert(v: Any) -> str | None:
    """Normalisiert einen Zellwert: 'j' / 'n' / None (don't care).

    Mehrwertige Werte behalten ihre ORIGINAL-Schreibweise (kein lower()) —
    nur die j/n/don't-care-Erkennung ist case-insensitive. Sonst matchen
    Zellwerte wie 'XML-Objektliste' nicht mehr gegen den Wertebereich."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    sl = s.lower()
    if sl in DONT_CARE:
        return None
    if sl in JA:
        return "j"
    if sl in NEIN:
        return "n"
    return s  # nicht-binärer Wert, wörtlich nehmen


def _bedingungs_namen(et: dict) -> list[str]:
    b = et.get("bedingungen") or {}
    if isinstance(b, dict):
        return list(b.keys())
    if isinstance(b, list):  # columnar-Toleranz
        return [str(e.get("name")) for e in b if isinstance(e, dict) and e.get("name")]
    return []


def _aktions_namen(et: dict) -> list[str]:
    a = et.get("aktionen") or {}
    if isinstance(a, dict):
        return list(a.keys())
    if isinstance(a, list):
        return [str(e.get("name")) for e in a if isinstance(e, dict) and e.get("name")]
    return []


def _regeln_normalisiert(et: dict) -> list[dict]:
    """Regeln-Liste vereinheitlichen: Werte normalisiert, fehlende
    Bedingungen gelten als don't-care."""
    out = []
    for i, r in enumerate(et.get("regeln") or []):
        if not isinstance(r, dict):
            continue
        b = {_k: _norm_wert(v) for _k, v in (r.get("bedingungen") or {}).items()}
        a = {_k: _norm_wert(v) for _k, v in (r.get("aktionen") or {}).items()}
        out.append({"id": str(r.get("id") or f"R{i + 1}"),
                    "bedingungen": b, "aktionen": a,
                    "else": bool(r.get("else"))})
    return out


def _passt(regel_b: dict, kombi: dict) -> bool:
    """True, wenn die Regel-Bedingungen die konkrete Kombination abdecken."""
    for k, v in kombi.items():
        rv = regel_b.get(k)
        if rv is None:  # don't care
            continue
        if rv != v:
            return False
    return True


def _ueberlappen(b1: dict, b2: dict) -> bool:
    """True, wenn zwei Regel-Bedingungen mindestens eine gemeinsame
    Kombination abdecken."""
    for k in set(b1) | set(b2):
        v1, v2 = b1.get(k), b2.get(k)
        if v1 is not None and v2 is not None and v1 != v2:
            return False
    return True


def _deckt(b_decker: dict, b_ziel: dict) -> bool:
    """True, wenn b_decker jede Kombination abdeckt, die b_ziel abdeckt
    (b_decker ist mindestens so allgemein)."""
    for k, v in b_decker.items():
        if v is None:
            continue
        zv = b_ziel.get(k)
        if zv is None:  # Ziel ist don't-care, Decker konkret → deckt nicht
            return False
        if zv != v:
            return False
    return True


def _bedingungs_bereiche(et: dict) -> list[tuple[str, list[str]]]:
    """(Name, Wertebereich)-Paare je Bedingung.

    Mehrwertige Domains stammen aus dem `werte`-Feld des Spalten-Eintrags
    ({name, werte} — Format des ET-Editors); ohne werte gilt binär (j/n).
    dict-Format ({name: "j/n"} Headline-Spur) bleibt binär, außer der Eintrag
    ist explizit eine Liste ({name: ["admin", ...]}).
    """
    b = et.get("bedingungen") or {}
    out: list[tuple[str, list[str]]] = []
    if isinstance(b, dict):
        for name, werte in b.items():
            w = [str(x) for x in werte] if (isinstance(werte, list) and werte) else []
            out.append((str(name), w if w else ["j", "n"]))
        return out
    if isinstance(b, list):
        for e in b:
            if isinstance(e, dict) and e.get("name"):
                w = e.get("werte")
                ww = [str(x) for x in w] if (isinstance(w, list) and w) else []
                out.append((str(e["name"]), ww if ww else ["j", "n"]))
    return out


def pruefe_vollstaendigkeit(et: dict) -> list[dict]:
    """Fehlende Bedingungskombinationen.

    Kreuzprodukt über den ECHTEN Wertebereich jeder Bedingung — 'j/n' nur
    dann, wenn der Eintrag keine `werte`-Domäne hat (binäre Bedingung).
    Berücksichtigt don't-care-Einträge und Else-Regeln (Else deckt alle
    nicht anderweitig abgedeckten Kombinationen ab → keine fehlenden).
    """
    dom = _bedingungs_bereiche(et)
    if not dom:
        return []
    regeln = _regeln_normalisiert(et)
    wenn_regeln = [r for r in regeln if not r["else"]]
    hat_else = pruefe_else(et)
    fehlend: list[dict] = []
    namen = [n for n, _ in dom]
    bereiche = [w for _, w in dom]
    for tupel in product(*bereiche):
        kombi = dict(zip(namen, tupel))
        if any(_passt(r["bedingungen"], kombi) for r in wenn_regeln):
            continue
        if hat_else:
            continue
        fehlend.append(kombi)
    return fehlend


def pruefe_konsistenz(et: dict) -> list[dict]:
    """Regel-Paare, die sich überschneiden UND unterschiedliche Aktionen
    haben (Widerspruch)."""
    regeln = [r for r in _regeln_normalisiert(et) if not r["else"]]
    widerspruch: list[dict] = []
    for i in range(len(regeln)):
        for j in range(i + 1, len(regeln)):
            r1, r2 = regeln[i], regeln[j]
            if not _ueberlappen(r1["bedingungen"], r2["bedingungen"]):
                continue
            if r1["aktionen"] != r2["aktionen"]:
                widerspruch.append({
                    "regel_a": r1["id"], "regel_b": r2["id"],
                    "aktionen_a": r1["aktionen"],
                    "aktionen_b": r2["aktionen"]})
    return widerspruch


def pruefe_redundanz(et: dict) -> list[dict]:
    """Regeln, die von einer anderen Regel mit gleichen Aktionen
    vollständig abgedeckt werden."""
    regeln = [r for r in _regeln_normalisiert(et) if not r["else"]]
    redundant: list[dict] = []
    for i in range(len(regeln)):
        for j in range(len(regeln)):
            if i == j:
                continue
            ziel, decker = regeln[i], regeln[j]
            if ziel["aktionen"] != decker["aktionen"]:
                continue
            if _deckt(decker["bedingungen"], ziel["bedingungen"]):
                redundant.append({"regel": ziel["id"],
                                  "abgedeckt_von": decker["id"]})
                break
    return redundant


def pruefe_else(et: dict) -> bool:
    """True, wenn eine Else/Default-Abdeckung existiert. Erkannt werden
    drei Formen (Catch-All/Default):
    1. eine Regel mit explizitem `else`-Flag,
    2. eine Regel ohne alle Bedingungen (alle don't-care → Catch-All),
    3. eine nicht-leere `else_aktion` (Default-Aktion für Restfälle).
    """
    regeln = _regeln_normalisiert(et)
    if any(r["else"] for r in regeln):
        return True
    if any(
        not r["bedingungen"] or all(v is None for v in r["bedingungen"].values())
        for r in regeln
    ):
        return True
    else_aktion = et.get("else_aktion") or et.get("sonstige_regel")
    if isinstance(else_aktion, dict) and any(
        str(v).strip() != "" for v in else_aktion.values()):
        return True
    if isinstance(else_aktion, str) and else_aktion.strip() != "":
        return True
    return False


def validiere_et(oid: str) -> dict:
    """Alle Prüfungen auf der Entscheidungstabelle `oid` (Konzept §10.3).

    Speichert das Ergebnis in `data.et_validiert` (True = vollständig +
    konsistent) und gibt ein strukturiertes Ergebnis zurück.
    """
    obj = storage.lade_objekt(oid)
    if obj.get("type") != "entscheidungstabelle":
        raise ValueError(f"Objekt {oid} ist keine Entscheidungstabelle")
    et = obj.get("data") or {}

    fehlend = pruefe_vollstaendigkeit(et)
    widerspruch = pruefe_konsistenz(et)
    redundant = pruefe_redundanz(et)
    hat_else = pruefe_else(et)

    fehler: list[str] = []
    warnings: list[str] = []
    if widerspruch:
        fehler.append(f"{len(widerspruch)} Widerspruch(e): " + ", ".join(
            f"{w['regel_a']}↔{w['regel_b']}" for w in widerspruch))
    if redundant:
        fehler.append(f"{len(redundant)} redundante Regel(n): " + ", ".join(
            f"{r['regel']} (von {r['abgedeckt_von']})" for r in redundant))
    if fehlend:
        fehler.append(f"{len(fehlend)} Bedingungskombination(en) fehlen")
    if not hat_else:
        warnings.append("Keine Else-Regel vorhanden — unvollständige Tabellen "
                        "schlagen nicht als Fehler durch")

    ergebnis = {
        "oid": oid,
        "vollstaendig": not fehlend,
        "konsistent": not widerspruch,
        "redundanzfrei": not redundant,
        "hat_else": hat_else,
        "fehlende_kombinationen": fehlend,
        "widersprueche": widerspruch,
        "redundante_regeln": redundant,
        "fehler": fehler,
        "warnings": warnings,
    }
    ergebnis["valid"] = ergebnis["vollstaendig"] and ergebnis["konsistent"]

    # Argon Tipp 2: zusätzlich den deterministischen Validator (et_validator)
    # laufen lassen und die kompakten Text-Warnings in `data.validation_warnings`
    # ablegen. Das Frontend zeigt sie als Badge im ET-Editor; der LLM-Prompt
    # bei `verfeinere_objekt` bekommt sie als Arbeitsauftrag injiziert.
    validation_warnings: list[str] = []
    try:
        from . import et_validator
        _et_res = et_validator.validate_et(
            et.get("bedingungen") or [], et.get("regeln") or [])
        validation_warnings = _et_res["warnings"]
    except Exception:
        validation_warnings = []

    # Ergebnis am Objekt festhalten (§10.3): `data.et_validiert` + Detail.
    data = dict(obj.get("data") or {})
    data["et_validiert"] = ergebnis["valid"]
    data["et_validierung"] = {k: v for k, v in ergebnis.items() if k != "oid"}
    data["validation_warnings"] = validation_warnings
    # Phase 6: Validierer-Stempel sind Metadaten (kein fachlicher Inhalt) —
    # der Auto-Hook in update_objekt würde hier ohnehin keinen Snapshot
    # anlegen (nur _METADATA_SCHLUESSEL-Schlüssel ändern sich).
    storage.update_objekt(oid, {"data": data}, user="ki", propagieren=False)
    ergebnis["validation_warnings"] = validation_warnings
    return ergebnis
