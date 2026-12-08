# MS Access Reverse Engineering mit jetdb

**Objekt-ID:** `konzept-f74f89` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Ausgangslage

Original-AVS Access-DB (32 MB, ACE12, 20 Tabellen) - Ziel: vollstaendige Reverse-Engineering-Extraktion ohne die Original-DB zu Oeffnen.

## Tooling: jetdb

- jetdb (Rust, Linux) parst .accdb/.mdb direkt: Tabellen, Spalten, Beziehungen, Abfragen - deterministisch, 0 LLM-Tokens.
- Windows-only-Teile (Forms, Reports, VBA, Macros) ausgelagert: COM-Worker via A2A-Delegation auf dem Windows-Host.

## Extraktionsergebnis

- 41 Tabellen (inkl. System-/Temp-Tabellen), 66 Forms, 56 Reports, 123 VBA-Module, 36 Relations, 84 Queries.
- COM-Extraktion lieferte Formular-/Report-Layouts und VBA-Quelltexte als Fragmente.
- Queries: 84 Access-Queries werden als `konzept`/`datenmodell` gemappt (NICHT als Entscheidungstabellen - bekannter Import-Fix).

## Weiterverarbeitung

- Fragmente -> AI-Studio-Import (9-Phasen-Pipeline): Fragment-basierte Konzept-Objekte je Theme-Gruppe (Schema, Stammdaten, Forms & VBA, Reports, Relationen).
- Konsolidierung (RE-Prozess Schritt 1.5) -> Gesamtkonzept-Node (siehe 'Gesamtkonzept: AVS').

## Regeln

- Original-DB read-only; Extraktion in Sandbox (kein Netz); alle Artefakte versioniert ins Objekt-Storage.

## Status

Konzept-Objekt (AVS App-Projekt): Extraktion abgeschlossen, Fragmente importiert, Weiterentwicklung laeuft im AVS-Neo-Pfad.
