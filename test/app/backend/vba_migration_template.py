# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: VBA→Python-Migration (Konzept §18.9.7).

Ersetzt das Access/VBA-Pattern, fachliche Geschäftslogik als VBA-Prozeduren
in Access-Modulen zu pflegen: bei einem Reverse-Engineering-Import (§18.9)
wird jede relevante VBA-Funktion 1:1 nach Python migriert und gegen die
dokumentierten Original-Outputs verifiziert.

Provenienz: AVS mdlUtilConvertGainVersionName (139 Zeilen VBA, Modul mdlUtil)
→ version_utils.py — Version-Konversion Fusr ↔ Short, verifiziert gegen die
dokumentierten VBA Test()-Ausgaben (A12345 → A1.23.45, A10305 → A1.3.5).

**Workflow (Konzept.md §18.9.7):**

1. Identifizieren: VBA-Prozedur aus der COM-Extraktion (§18.9.1).
2. Signatur mappen: `vba_signatur_zu_python()` mit der Typ-Map unten.
3. Übersetzen: VBA-Quirks exakt abbilden (1-basierte Indizes, `Like`-Muster,
   Right(x, 1), True = -1) statt sie "schöner" umzudeuten.
4. Test gegen Original-Output: die VBA `Test()`-Funktion liefert bekannte
   Ein-/Ausgabepaare → in `TESTFAELLE` übernehmen, mit `pruefe_migration()`
   automatisch gegen den Python-Ersatz laufen lassen.
5. Edge-Cases ergänzen: ungültige Eingaben, leere Strings, führende Nullen
   → `EDGE_CASES` (Leading-Zero-Handling ist der häufigste VBA-Stolperstein).
6. Traceability: Eintrag in `VBA_ERSATZ` mit dem `ersetzt`-Link
   (Python-Objekt → VBA-Objekt, §18.9.3), abfragbar via `traceability_zeile()`.

**Instanziierung durch den Code-Generator:** Typ-Map, Signatur-Parser,
Test-Runner und Traceability-Struktur werden unverändert übernommen; das
Beispiel-Migrationsobjekt (`kompakte_kennung` mit `VBA_ORIGINAL_BEISPIEL`)
wird durch die konkrete migrierte Funktion ersetzt, `TESTFAELLE`,
`EDGE_CASES` und `VBA_ERSATZ` werden aus der VBA-Extraktion gefüllt.
"""
from __future__ import annotations

import re

# ------------------------------------------------------------- Typ-Mapping

VBA_TYP_MAP: dict[str, str] = {
    "String": "str",
    "Long": "int",
    "Integer": "int",
    "Byte": "int",
    "Double": "float",
    "Single": "float",
    "Currency": "float",
    "Boolean": "bool",
    "Date": "str",            # Access-Extraktion liefert ISO-Strings
    "Variant": "str | None",
    "Object": "object",
}

# VBA-Sondernamen bei Default-Werten:
VBA_DEFAULT_MAP: dict[str, str] = {
    "Nothing": "None",
    "Empty": '""',
}


def vba_typ_zu_python(vba_typ: str) -> str:
    """Access-Typ → Python-Annotation (z.B. 'String' → 'str').

    Unbekannte Typen werden unverändert übernommen und sind im Review
    manuell zu klären (benutzerdefinierte Typen, Collection, …).
    """
    vba_typ = vba_typ.strip()
    return VBA_TYP_MAP.get(vba_typ, vba_typ)


def snake_case(name: str) -> str:
    """camelCase/PascalCase → snake_case (Prozedurnamen-Konvention in Python)."""
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    s = re.sub(r"[^A-Za-z0-9]+", "_", s)
    return s.strip("_").lower() or name


# ----------------------------------------------------- Signatur-Mapping

_FUNCSIG_RX = re.compile(
    r"""^\s*
        (?:(?:Public|Private|Friend)\s+)?   # Modul-Sichtbarkeit → für Python egal
        (?:Static\s+)?
        Function\s+
        (?P<name>\w+)\s*
        \(\s*(?P<params>[^)]*)\)\s*
        (?:As\s+(?P<ret>[\w.]+))?
        \s*$""",
    re.VERBOSE | re.IGNORECASE,
)

_PARAM_RX = re.compile(
    r"""^\s*
        (?:(?:ByVal|ByRef|Optional|ParamArray)\s+)*   # Übergabeart → Python egal
        (?P<name>\w+)\s*
        (?:\(\))?\s*
        (?:As\s+(?P<typ>[\w.]+))?
        (?:\s*=\s*(?P<default>.+?))?\s*$""",
    re.VERBOSE | re.IGNORECASE,
)


def _python_default(raw: str) -> str:
    raw = raw.strip()
    return VBA_DEFAULT_MAP.get(raw, raw) if raw else ""


def vba_signatur_zu_python(vba_signatur: str) -> str:
    """VBA-Function-Zeile → Python-Def-Zeile.

    'Public Function Foo(ByVal a As String, Optional b As Long = 0) As Boolean'
        → 'def foo(a: str, b: int = 0) -> bool:'

    Grenzen: ParamArray → *args (manuell nachziehen); benutzerdefinierte
    Typen bleiben unverändert (manuell klären); mehrzeilige VBA-Signaturen
    (' _'-Fortsetzung) vorher zu einer Zeile verbinden; Optional ohne
    Default → '= None'.
    """
    m = _FUNCSIG_RX.match(vba_signatur)
    if not m:
        raise ValueError(f"Keine VBA-Function-Zeile erkannt: {vba_signatur!r}")

    params: list[str] = []
    raw_params = m.group("params").strip()
    if raw_params:
        for chunk in re.split(r"\s*,\s*", raw_params):
            p = _PARAM_RX.match(chunk)
            if not p:
                raise ValueError(f"VBA-Parameter nicht lesbar: {chunk!r}")
            is_optional = bool(re.search(r"\bOptional\b", chunk, re.IGNORECASE))
            typ = vba_typ_zu_python(p.group("typ")) if p.group("typ") else "str | None"
            decl = f"{snake_case(p.group('name'))}: {typ}"
            if p.group("default"):
                decl += f" = {_python_default(p.group('default'))}"
            elif is_optional:
                decl += " = None"
            params.append(decl)

    ret = vba_typ_zu_python(m.group("ret")) if m.group("ret") else "None"
    return f"def {snake_case(m.group('name'))}({', '.join(params)}) -> {ret}:"


# ------------------------------------------- Test gegen Original-Output
# Struktur: (args, erwartet, beschreibung). Aus der VBA-Test()-Funktion
# extrahierte Ein-/Ausgabepaare landen in TESTFAELLE, zusätzliche
# Edge-Cases (ungültige Inputs, Leading Zeros) in EDGE_CASES. Der Generator
# füllt beide Listen aus der VBA-Extraktion.

TESTFAELLE: list[tuple[tuple, object, str]] = [
    (("01.07",), "1.7", "VBA test(): führende Nullen beider Gruppen gestrippt"),
    (("10.30",), "10.30", "VBA test(): ohne führende Nullen unverändert"),
]

EDGE_CASES: list[tuple[tuple, object, str]] = [
    (("",), None, "Edge-Case: leerer Input"),
    (("00.10",), "0.10", "Edge-Case: Doppel-Null bleibt gültig (nur Leading-Zeros weg)"),
    ((".5",), None, "Edge-Case: leere Gruppe ist ungültig"),
    (("1.2.3",), None, "Edge-Case: zu viele Gruppen"),
]


def pruefe_migration(funktion, testfaelle: list | None = None) -> list[str]:
    """Läuft TESTFAELLE + EDGE_CASES gegen die migrierte Funktion.

    Liefert die Abweichungsliste ("FAIL …"); leer = der dokumentierte
    Original-Output wird vollständig reproduziert. Exceptions zählen als
    Abweichung (der bewusst breite Except-Zweig ist Teil des Runners).
    """
    faelle = list(TESTFAELLE) + list(EDGE_CASES) if testfaelle is None else testfaelle
    abweichungen: list[str] = []
    for args, erwartet, beschreibung in faelle:
        try:
            erhalten = funktion(*args)
        except Exception as exc:  # noqa: BLE001 — Runner bewusst breit
            abweichungen.append(f"FAIL {beschreibung}: Exception {exc!r}")
            continue
        if erhalten != erwartet:
            abweichungen.append(
                f"FAIL {beschreibung}: erwartet {erwartet!r}, erhalten {erhalten!r}"
            )
    return abweichungen


# ------------------------------------------------------------ Traceability
# Python-Objekt → VBA-Objekt. Feld 'ersetzt' ist der Traceability-Link
# (Konzept §18.9.3) zwischen dem migrierten Python-Objekt und dem
# ersetzten VBA-Objekt. Der Generator ergänzt je migrierter Funktion
# einen Eintrag und verweist im Objekt-Docstring auf die Provenienz.

VBA_ERSATZ: dict[str, dict[str, str]] = {
    "kompakte_kennung": {
        "ersetzt": "mdlBeispiel.KompakteKennung",
        "vba_zeilen": "12",
        "quellen": "COM-Extraktion (§18.9.1)",
        "testfaelle": "6",
    },
}


def ersetzt(python_name: str) -> dict[str, str] | None:
    """Traceability-Eintrag für eine Python-Funktion oder None."""
    return VBA_ERSATZ.get(python_name)


def traceability_zeile(python_name: str, python_datei: str = "") -> str:
    """Link-Zeile für Import-Report/Konzept, z.B.:

    'vba_migration_template.py::kompakte_kennung ersetzt
     mdlBeispiel.KompakteKennung (12 Zeilen VBA)'
    """
    eintrag = VBA_ERSATZ.get(python_name)
    if not eintrag:
        return ""
    datei = python_datei or eintrag.get("python_datei", "")
    praefix = f"{datei}::" if datei else ""
    return (
        f"{praefix}{python_name} ersetzt {eintrag['ersetzt']} "
        f"({eintrag.get('vba_zeilen', '?')} Zeilen VBA)"
    )


# ------------------------------------ Beispiel-Migration (Platzhalter)
# Der Generator ersetzt diesen Block durch die konkret migrierte Funktion.

VBA_ORIGINAL_BEISPIEL = """
' Access-Modul mdlBeispiel — VBA-Original (Beispiel, 12 Zeilen):
Public Function KompakteKennung(ByVal s As String) As String
    ' Führende Nullen der beiden Gruppen strippen: "01.07" -> "1.7"
    If s Like "[0-9]*.[0-9]*" Then
        Dim teile() As String
        teile = Split(s, ".")
        If UBound(teile) <> 1 Then
            KompakteKennung = ""
            Exit Function
        End If
        KompakteKennung = CStr(Val(teile(0))) & "." & CStr(Val(teile(1)))
    Else
        KompakteKennung = ""
    End If
End Function

Public Sub test()
    Debug.Assert KompakteKennung("01.07") = "1.7"
    Debug.Assert KompakteKennung("10.30") = "10.30"
End Sub
"""


def kompakte_kennung(kennung: str) -> str | None:
    """Beispiel des Migrationsmusters (Platzhalter): VBA KompakteKennung.

    Semantik exakt wie das VBA-Original: ungültige Eingaben → None
    (VBA: ""), führende Nullen werden pro Gruppe entfernt (VBA: Val()),
    eine Gruppe aus lauter Nullen bleibt als "0" erhalten.
    """
    if not kennung:
        return None
    teile = kennung.split(".")
    if len(teile) != 2:
        return None
    ergebnis: list[str] = []
    for teil in teile:
        if not teil.isdigit():
            return None
        stripped = teil.lstrip("0")
        ergebnis.append(stripped or "0")
    return f"{ergebnis[0]}.{ergebnis[1]}"


if __name__ == "__main__":
    print(vba_signatur_zu_python(
        "Public Function KompakteKennung(ByVal s As String,"
        " Optional n As Long = 0) As String"))
    abweichungen = pruefe_migration(kompakte_kennung)
    print("Abweichungen:", abweichungen if abweichungen
          else "keine — Original-Output reproduziert")
    print(traceability_zeile("kompakte_kennung", "vba_migration_template.py"))