"""Regel-Funktionen aus Entscheidungstabellen (konzept v009 12.1.1).

Deterministische 2^n-Logik: reine Auswertung ohne I/O, ohne Zufall,
ohne Uhrzeit - gleiche Eingaben fuehren zu gleichen Ausgaben.
Don't-care-Zellen ('-', '*', '', None) matchen jede Auspraegung.
Erste zutreffende Regel gewinnt (Reihenfolge = Regelmatrix).
"""
from __future__ import annotations


def _normalisiere_wert(wert) -> str | None:
    """Zellwert-Normalisierung: 'j'/'n'/konkreter Wert, None = don't care."""
    if wert is None:
        return None
    text = str(wert).strip().lower()
    if text in ("-", "*", ""):
        return None
    if text in ("j", "ja", "yes", "true", "1", "x"):
        return "j"
    if text in ("n", "nein", "no", "false", "0"):
        return "n"
    return text


BEDINGUNGEN_ENTSCHEIDUNGSTABELLE_RBAC_ZUGRIFFSREGELN_IDM = [{"name": "rolle", "werte": ["admin", "anders", "user", "viewer"]}, {"name": "ressource", "werte": ["jml", "permissions", "roles", "users"]}]
AKTIONEN_ENTSCHEIDUNGSTABELLE_RBAC_ZUGRIFFSREGELN_IDM = ["access", "scope"]
_REGELMATRIZEN_ENTSCHEIDUNGSTABELLE_RBAC_ZUGRIFFSREGELN_IDM = [{'id': 'R1', 'bedingungen': {'rolle': 'admin', 'ressource': None}, 'aktionen': {'access': 'crud', 'scope': 'all'}}, {'id': 'R2', 'bedingungen': {'rolle': 'user', 'ressource': None}, 'aktionen': {'access': 'own_data', 'scope': 'own+roles-read'}}, {'id': 'R3', 'bedingungen': {'rolle': 'viewer', 'ressource': None}, 'aktionen': {'access': 'read', 'scope': 'all'}}, {'id': 'R4', 'bedingungen': {'rolle': None, 'ressource': None}, 'aktionen': {'access': 'deny', 'scope': None}}]


def pruefe_entscheidungstabelle_rbac_zugriffsregeln_idm(werte: dict | None = None) -> dict:
    """Deterministische Auswertung der Entscheidungstabelle "Entscheidungstabelle: RBAC-Zugriffsregeln (IDM)".

    Args:
        werte: Mapping Bedingungsname -> Zellwert. Fehlende Keys und
            don't-care-Bedingungen der Regel werden ignoriert.

    Returns:
        {'regel_id': str | None, 'aktionen': dict} der ersten
        zutreffenden Regel; None + leere Aktionen, wenn keine Regel
        zutrifft (Else-Regeln sind Teil der Regelmatrix).
    """
    werte = dict(werte or {})
    for regel in _REGELMATRIZEN_ENTSCHEIDUNGSTABELLE_RBAC_ZUGRIFFSREGELN_IDM:
        passt = True
        for kondition, soll in regel["bedingungen"].items():
            if soll is None:
                continue  # don't care
            if _normalisiere_wert(werte.get(kondition)) != soll:
                passt = False
                break
        if passt:
            return {"regel_id": regel["id"], "aktionen": dict(regel["aktionen"])}
    return {"regel_id": None, "aktionen": {}}
