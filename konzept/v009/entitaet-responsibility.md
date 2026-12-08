# Entität: Responsibility

**Objekt-ID:** `konzept-2fb60d` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Für das Thema 'Entität: Responsibility' wurden die Tabellen tblResponsibility und tblResponsibilityHistory vorgesehen, jedoch liegen weder ein Schema noch eine herunterladbare Access-Datenbankdatei vor (die Download-URL lieferte die Fehlermeldung 'Keine importierte Datei zu diesem Objekt'). Eine Struktur-, Feld-, Status-Workflow- oder Beziehungsanalyse ist daher nicht möglich, da keine Datenbasis vorhanden ist. Es wurden keine erfundenen Entitäten, Datenmodelle oder Entscheidungstabellen generie

## Tabellen (2)

Spalten- und Zeilenzahlen aus dem Schwester-Konzept „Datenbankschema“ (konzept-d47843, Schema-RE-Import der AVS-Tracking-Datenbank) — in diesem Objekt selbst lag beim RE-Lauf noch kein Schemadownload vor:

### tblResponsibility — 4.967 Zeilen

| Spalte | Typ |
|---|---|
| strAfoId | Text (50) |
| boolDWH | Boolean NOT NULL |
| booleBS | Boolean NOT NULL |
| boolGAIN | Boolean NOT NULL |
| boolZenAnwe | Boolean NOT NULL |
| boolGPM | Boolean NOT NULL |
| boolTest | Boolean NOT NULL |
| boolBasAnwe | Boolean NOT NULL |
| boolBetrieb | Boolean NOT NULL |

### tblResponsibilityHistory — 70 Zeilen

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
