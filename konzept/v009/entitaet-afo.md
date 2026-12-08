# Entität: Afo

**Objekt-ID:** `konzept-21fcd4` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Für das Thema "Entität: Afo" wurden die Tabellen tblAfoLink und tblAfoLinkHistory zur Analyse angefordert. Das Schema war leer und die zugehörige Access-Datenbankdatei konnte nicht heruntergeladen werden (API-Antwort: "Keine importierte Datei zu diesem Objekt"). Daher können Struktur, Felder, Status-Workflow und Beziehungen nicht analysiert werden — es liegen keine verlässlichen Daten vor.

## Tabellen (2)

Spalten- und Zeilenzahlen aus dem Schwester-Konzept „Datenbankschema“ (konzept-d47843, Schema-RE-Import der AVS-Tracking-Datenbank) — in diesem Objekt selbst lag beim RE-Lauf noch kein Schemadownload vor:

### tblAfoLink — 888 Zeilen

| Spalte | Typ |
|---|---|
| strAfoId | Text (50) |
| strLinkedAfoId | Text (50) |
| strLinkType | Text (50) |

### tblAfoLinkHistory — 770 Zeilen

| Spalte | Typ |
|---|---|
| strAfoId | Text (50) |
| dateModification | DateTime |
| strWho | Text (50) |
| strField | Text (50) |
| strDescription | Text (50) |
| strValue | Text (255) |
| strOldValue | Text (255) |

## Analyse

- Datenmodell-Kinder: 0
- Entscheidungstabellen: 0

Import-Status: fertig.
