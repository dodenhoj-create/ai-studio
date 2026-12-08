#!/usr/bin/env python3
# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Beispiel-Projekt 'Kreditvergabe-App' seeden (Konzept §7, §2.2).

Legt einen kleinen, realistischen Baum an:
Idee -> Attribute, Prozess -> Entscheidungstabelle (12 Regeln laut
Konzept-Beispiel: Alter, Bonität dreistufig, Einkommen), Modul, Tests.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import storage  # noqa: E402


def kredit_regeln() -> list[dict]:
    """12 Regeln: Alter(>18 j/n) x Bonität(gut/mittel/schlecht) x Einkommen(hoch/niedrig)."""
    regeln = []
    i = 0
    for alter in ["ja", "nein"]:
        for bonitaet in ["gut", "mittel", "schlecht"]:
            for einkommen in ["hoch", "niedrig"]:
                i += 1
                if alter == "nein":
                    aktion = {"entscheidung": "ablehnen",
                              "begruendung": "Minderjährig"}
                elif bonitaet == "schlecht":
                    aktion = {"entscheidung": "ablehnen",
                              "begruendung": "Bonität schlecht"}
                elif bonitaet == "mittel" and einkommen == "niedrig":
                    aktion = {"entscheidung": "pruefen",
                              "begruendung": "Manuelle Prüfung"}
                else:
                    aktion = {"entscheidung": "genehmigen",
                              "begruendung": "Kriterien erfüllt"}
                regeln.append({
                    "id": f"R{i}",
                    "bedingungen": {"alter_ueber_18": alter,
                                    "bonitaet": bonitaet,
                                    "einkommen": einkommen},
                    "aktionen": aktion,
                })
    return regeln


def main() -> None:
    vorhanden = [o for o in storage.alle_objekte() if o["type"] == "idee"]
    if vorhanden:
        print(f"Überspringen: Es existiert bereits eine Idee "
              f"({vorhanden[0]['id']}).")
        return

    idee = storage.neues_objekt(
        type_="idee", title="Kreditvergabe-App",
        beschreibung="Eine Anwendung zur digitalen Beantragung und "
                     "automatischen Vorprüfung von Privatkrediten. Kunden "
                     "geben Alter, Einkommen und Bonitätsdaten an; die App "
                     "entscheidet nach festen Regeln über Vorab-Zusage, "
                     "manuelle Prüfung oder Absage.")
    for titel, beschr in [
        ("Schnelle Entscheidung",
         "Antragsteller erhalten binnen Minuten eine Vorab-Entscheidung."),
        ("Compliance",
         "Jede Entscheidung muss regelbasiert und nachvollziehbar "
         "begründet sein (Kein Blackbox-Scoring)."),
        ("Offline-fähig",
         "Die Kernentscheidungslogik läuft ohne Cloud-Anbindung."),
    ]:
        storage.neues_objekt(type_="attribut", title=titel, parent=idee["id"],
                             beschreibung=beschr,
                             data={"value_type": "qualitative"})

    prozess = storage.neues_objekt(
        type_="prozess", title="Kreditantrag bearbeiten", parent=idee["id"],
        beschreibung="1) Antragsteller gibt Daten ein. 2) System prüft "
                     "Vollständigkeit. 3) Entscheidungstabelle wendet Regeln "
                     "an. 4) Ergebnis: Zusage/Prüfung/Absage mit Begründung. "
                     "5) Bei Zusage: Vertragsversand.")

    et = storage.neues_objekt(
        type_="entscheidungstabelle", title="Kreditvergabe",
        parent=prozess["id"],
        beschreibung="12 Regeln: Alter (j/n) x Bonität "
                     "(gut/mittel/schlecht) x Einkommen (hoch/niedrig). "
                     "Aktionen: genehmigen / prüfen / ablehnen.",
        data={
            "bedingungen": [
                {"name": "alter_ueber_18", "werte": ["ja", "nein"]},
                {"name": "bonitaet", "werte": ["gut", "mittel", "schlecht"]},
                {"name": "einkommen", "werte": ["hoch", "niedrig"]},
            ],
            "aktionen": [
                {"name": "entscheidung",
                 "werte": ["genehmigen", "pruefen", "ablehnen"]},
                {"name": "begruendung", "werte": ["<text>"]},
            ],
            "regeln": kredit_regeln(),
            "else_aktion": {"entscheidung": "pruefen",
                            "begruendung": "Nicht abgedeckte Kombination"},
        })

    modul = storage.neues_objekt(
        type_="modul", title="Entscheidungs-Engine", parent=idee["id"],
        beschreibung="Python-Modul, das die Entscheidungstabelle "
                     "'Kreditvergabe' als reine Funktion abbildet: "
                     "entscheide(alter_ueber_18, bonitaet, einkommen) -> "
                     "{entscheidung, begruendung, regel}.")

    print(json.dumps({
        "idee": idee["id"], "prozess": prozess["id"],
        "entscheidungstabelle": et["id"], "modul": modul["id"],
        "regeln": len(kredit_regeln()),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()