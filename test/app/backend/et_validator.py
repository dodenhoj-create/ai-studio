# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Deterministischer ET-Validator (Argon-Tipp 2, Konzept §10.3 Ergänzung).

Reine Python-Prüfung VOR dem LLM-Call. Rechnet exakt aus:
1. Vollständigkeit: 2^n für binäre Bedingungen, Kreuzprodukt für mehrwertige.
2. Widersprüche: gleiche Bedingungs-Kombination → verschiedene Aktionen.
3. Redundanzen: identische Regelzeilen (gleiche Bedingungen + gleiche Aktionen)
   oder eine Regel deckt eine andere vollständig ab.
4. Konsolidierungs-Vorschläge: zwei Regeln, die sich nur in EINER Bedingung
   unterscheiden und gleiche Aktionen haben → don't-care-Vorschlag.

API (`validate_entgültig` / ASCII-Alias `validate_et`):

    validate_et(conditions, rules) -> {
        "is_complete": bool,
        "missing_combinations": [ {cond_name: value, ...}, ... ],
        "contradictions": [ {"rule_a": id, "rule_b": id,
                              "actions_a": {...}, "actions_b": {...}} ],
        "redundancies":   [ {"rule": id, "covered_by": id} ],
        "consolidation_suggestions": [ {"rule_a": id, "rule_b": id,
                                          "merge_on": cond_name} ],
        "warnings": [str, ...],
    }

Eingabe-Schemata:
    conditions — Liste von {name, werte?}. Leere/fehlende `werte` heißt
                 binär (j/n). Sonst Kreuzprodukt über die Liste.
    rules      — Liste von {id?, bedingungen, aktionen?, else?}
                 Werte: 'j'/'n'/... konkrete Werte, '-'/'*'/'' → don't care.

Das Frontend-Format (bedingungen als Liste von {name, werte}, regeln mit
{id, bedingungen, aktionen}) ist das natives Schema. Die Funktion toleriert
aber auch Strings als conditions-Einträge und dict-form für conditions
({name: werteliste}) — analog `et_validierung._bedingungs_namen`.
"""
from __future__ import annotations

from itertools import product
from typing import Any

DONT_CARE = {"-", "*", "", None}
JA = {"j", "ja", "yes", "true", "1", "x"}
NEIN = {"n", "nein", "no", "false", "0"}


def _norm_wert(v: Any) -> str | None:
    """Normalisiert einen Zellwert: 'j' / 'n' / None (don't care) — siehe
    `et_validierung._norm_wert`. Mehrwertige Werte bleiben in ihrer
    ORIGINAL-Schreibweise erhalten: Nur für die j/n/don't-care-Erkennung
    wird case-insensitive geprüft. Ein pauschales lower() würde z.B.
    'XML-Objektliste' → 'xml-objektliste' verunstalten, das dann nicht
    mehr gegen den Wertebereich der Bedingung matcht (Bug: falsche
    'fehlende Kombinationen' auf mehrwertigen Domains)."""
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
    return s


def _konditionen_normalisieren(conditions: Any) -> list[dict]:
    """Gibt [{name, werte}] zurück; binäre Bedingungen haben werte=[]."""
    out: list[dict] = []
    if isinstance(conditions, dict):
        for name, werte in conditions.items():
            w = [str(x) for x in werte] if isinstance(werte, list) else []
            out.append({"name": str(name), "werte": w})
        return out
    if isinstance(conditions, list):
        for c in conditions:
            if isinstance(c, str):
                out.append({"name": c, "werte": []})
            elif isinstance(c, dict) and c.get("name"):
                w = c.get("werte")
                out.append({
                    "name": str(c["name"]),
                    "werte": [str(x) for x in w] if isinstance(w, list) else [],
                })
    return out


def _regeln_normalisieren(rules: Any) -> list[dict]:
    """Vereinheitlicht die Regeln: normalisierte Werte, fehlende Bedingungen
    gelten als don't-care. Else-Regeln werden mit else=True markiert."""
    out: list[dict] = []
    if not isinstance(rules, list):
        return out
    for i, r in enumerate(rules):
        if not isinstance(r, dict):
            continue
        b = {_k: _norm_wert(v) for _k, v in (r.get("bedingungen") or {}).items()}
        a = {_k: _norm_wert(v) for _k, v in (r.get("aktionen") or {}).items()}
        out.append({
            "id": str(r.get("id") or f"R{i + 1}"),
            "bedingungen": b,
            "aktionen": a,
            "else": bool(r.get("else")),
        })
    return out


def _wertebereich(kond: dict) -> list[str]:
    """Liste der erlaubten Werte für eine Bedingung. Binär wenn keine
    `werte` angegeben ist → ['j', 'n']."""
    if kond["werte"]:
        return kond["werte"]
    return ["j", "n"]


def _kombi_passt(regel_b: dict, kombi: dict) -> bool:
    """True, wenn die Regel-Bedingungen die konkrete Kombination abdecken
    (don't-care = None matched alles)."""
    for k, v in kombi.items():
        rv = regel_b.get(k)
        if rv is None:
            continue
        if rv != v:
            return False
    return True


def _ueberlappen(b1: dict, b2: dict) -> bool:
    """True, wenn zwei Bedingungs-Dicts mindestens eine gemeinsame
    Kombination abdecken."""
    for k in set(b1) | set(b2):
        v1, v2 = b1.get(k), b2.get(k)
        if v1 is not None and v2 is not None and v1 != v2:
            return False
    return True


def _deckt(b_decker: dict, b_ziel: dict) -> bool:
    """True, wenn b_decker jede Kombination abdeckt, die b_ziel abdeckt."""
    for k, v in b_decker.items():
        if v is None:
            continue
        zv = b_ziel.get(k)
        if zv is None:
            return False
        if zv != v:
            return False
    return True


def _pruefe_vollstaendigkeit(kond_liste: list[dict],
                              regeln: list[dict]) -> list[dict]:
    """Fehlende Bedingungs-Kombinationen. Kreuzprodukt über die Wertebereiche
    aller Bedingungen. Else-Regeln decken den Rest."""
    if not kond_liste:
        return []
    wenn_regeln = [r for r in regeln if not r["else"]]
    hat_else = any(r["else"] for r in regeln)
    if hat_else:
        return []
    fehlend: list[dict] = []
    namen = [k["name"] for k in kond_liste]
    bereiche = [_wertebereich(k) for k in kond_liste]
    for tupel in product(*bereiche):
        kombi = dict(zip(namen, tupel))
        if any(_kombi_passt(r["bedingungen"], kombi) for r in wenn_regeln):
            continue
        fehlend.append(kombi)
    return fehlend


def _pruefe_widersprueche(regeln: list[dict]) -> list[dict]:
    """Überlappende Regelpaare mit unterschiedlichen Aktionen."""
    wenn = [r for r in regeln if not r["else"]]
    out: list[dict] = []
    for i in range(len(wenn)):
        for j in range(i + 1, len(wenn)):
            r1, r2 = wenn[i], wenn[j]
            if not _ueberlappen(r1["bedingungen"], r2["bedingungen"]):
                continue
            if r1["aktionen"] != r2["aktionen"]:
                out.append({
                    "rule_a": r1["id"],
                    "rule_b": r2["id"],
                    "actions_a": r1["aktionen"],
                    "actions_b": r2["aktionen"],
                })
    return out


def _pruefe_redundanzen(regeln: list[dict]) -> list[dict]:
    """Regeln, die von einer anderen Regel mit gleichen Aktionen vollständig
    abgedeckt werden (inkl. exakt identischer Dubletten)."""
    wenn = [r for r in regeln if not r["else"]]
    out: list[dict] = []
    for i in range(len(wenn)):
        for j in range(len(wenn)):
            if i == j:
                continue
            ziel, decker = wenn[i], wenn[j]
            if ziel["aktionen"] != decker["aktionen"]:
                continue
            if _deckt(decker["bedingungen"], ziel["bedingungen"]):
                out.append({"rule": ziel["id"], "covered_by": decker["id"]})
                break
    return out


def _pruefe_konsolidierung(regeln: list[dict],
                            kond_liste: list[dict]) -> list[dict]:
    """Zwei Regeln mit gleichen Aktionen, die sich in genau EINER Bedingung
    unterscheiden → don't-care-Vorschlag über diese Bedingung."""
    wenn = [r for r in regeln if not r["else"]]
    out: list[dict] = []
    namen = [k["name"] for k in kond_liste]
    for i in range(len(wenn)):
        for j in range(i + 1, len(wenn)):
            r1, r2 = wenn[i], wenn[j]
            if r1["aktionen"] != r2["aktionen"]:
                continue
            # Finde Bedingungen, in denen sich r1 und r2 unterscheiden
            # (beide konkret und ungleich).
            diffs = []
            for n in namen:
                v1 = r1["bedingungen"].get(n)
                v2 = r2["bedingungen"].get(n)
                if v1 is not None and v2 is not None and v1 != v2:
                    diffs.append(n)
            # Alle anderen Bedingungen müssen übereinstimmen ODER don't-care
            # in mindestens einer Regel sein mit gleichem Partner-Wert.
            if len(diffs) != 1:
                continue
            # Prüfe, ob die übrigen Bedingungen kompatibel sind.
            kompatibel = True
            for n in namen:
                if n == diffs[0]:
                    continue
                v1 = r1["bedingungen"].get(n)
                v2 = r2["bedingungen"].get(n)
                if v1 is not None and v2 is not None and v1 != v2:
                    kompatibel = False
                    break
                # don't-care in einer, konkret in der anderen: ist okay,
                # ABER nur sinnvoll wenn beide Werte auf denselben konkreten
                # Wert zeigen würden — wir verlangen hier Strenge: beide
                # konkret + gleich, oder beide don't-care. Mischfälle
                # überspringen wir (zu aggressiv).
                if (v1 is None) != (v2 is None):
                    kompatibel = False
                    break
            if kompatibel:
                out.append({
                    "rule_a": r1["id"],
                    "rule_b": r2["id"],
                    "merge_on": diffs[0],
                    "suggestion": (
                        f"Regeln {r1['id']} und {r2['id']} unterscheiden "
                        f"sich nur in '{diffs[0]}' bei gleichen Aktionen — "
                        f"können zu einer Regel mit '-' (don't care) "
                        f"zusammengelegt werden."),
                })
    return out


def validate_et(conditions: list, rules: list) -> dict:
    """Haupteinstieg: deterministische ET-Validierung (siehe Modul-Docstring).

    Args:
        conditions: Liste von Bedingungen ({name, werte?} oder str).
        rules:      Liste von Regeln ({id?, bedingungen, aktionen, else?}).

    Returns: dict mit den Keys aus dem Modul-Docstring.
    """
    kond_liste = _konditionen_normalisieren(conditions)
    regeln_liste = _regeln_normalisieren(rules)

    fehlend = _pruefe_vollstaendigkeit(kond_liste, regeln_liste)
    widerspruch = _pruefe_widersprueche(regeln_liste)
    redundant = _pruefe_redundanzen(regeln_liste)
    konsolidierung = _pruefe_konsolidierung(regeln_liste, kond_liste)

    warnings: list[str] = []
    if fehlend:
        # Zeige max. 5 Beispiele, sonst Liste zu lang
        beispiele = ", ".join(
            ",".join(f"{k}={v}" for k, v in kombi.items())
            for kombi in fehlend[:5]
        )
        extra = f" (… und {len(fehlend) - 5} weitere)" if len(fehlend) > 5 else ""
        warnings.append(
            f"{len(fehlend)} fehlende Kombination(en): {beispiele}{extra}")
    if widerspruch:
        for w in widerspruch:
            warnings.append(
                f"Widerspruch Regel {w['rule_a']} vs Regel {w['rule_b']}: "
                f"gleiche Bedingungen, unterschiedliche Aktionen "
                f"({w['actions_a']} ≠ {w['actions_b']})")
    if redundant:
        for r in redundant:
            warnings.append(
                f"Redundanz Regel {r['rule']} = Regel {r['covered_by']} "
                f"(gleiche Aktionen, vollständig abgedeckt)")
    for s in konsolidierung:
        warnings.append(f"Konsolidierung: {s['suggestion']}")

    return {
        "is_complete": not fehlend,
        "missing_combinations": fehlend,
        "contradictions": widerspruch,
        "redundancies": redundant,
        "consolidation_suggestions": konsolidierung,
        "warnings": warnings,
    }


# Umlaut-Alias (Body-Spec verlangt `validate_entgültig`). Python 3 erlaubt
# Unicode-Identifier, aber für maximale Editor-/Tool-Verträglichkeit bleibt
# `validate_et` die kanonische Schreibweise.
validate_entgültig = validate_et
