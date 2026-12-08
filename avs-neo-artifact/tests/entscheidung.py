"""Entscheidungstabelle: RBAC-Zugriffsregeln (IDM) - Standalone-Modul.

Deterministische Auswertung ohne Abhaengigkeiten.
"""


def entscheide(rolle: str = "-", ressource: str = "-") -> dict:
    """Wertet die RBAC-Regeln deterministisch aus.

    R1: admin  -> {"access": "CRUD", "scope": "all"}
    R2: user   -> {"access": "own_data", "scope": "own+roles-read"}
    R3: viewer -> {"access": "read", "scope": "all"}
    R4: else   -> {"access": "deny", "scope": "none"}
    """
    rolle = (rolle or "-").strip().lower()
    if rolle == "admin":
        return {"access": "CRUD", "scope": "all"}
    if rolle == "user":
        return {"access": "own_data", "scope": "own+roles-read"}
    if rolle == "viewer":
        return {"access": "read", "scope": "all"}
    return {"access": "deny", "scope": "none"}
