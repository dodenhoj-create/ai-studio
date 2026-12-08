# Entität: Application

**Objekt-ID:** `konzept-ed63f1` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Für das Thema "Entität: Application" konnten keine Daten analysiert werden: Das übergebene Schema war leer ({}), und der Download der Access-Datenbank schlug fehl (die API antwortete mit {"detail":"Keine importierte Datei zu diesem Objekt"}). Zudem ist mdbtools in dieser Umgebung nicht installiert, sodass ein direkter Zugriff auf die Tabellen tblApplication und tblApplicationHistory nicht möglich ist. Ohne verfügbare Spalten, Datensätze oder Schema-Informationen ist keine belastbare Aussage über

## Tabellen (2)

Spalten- und Zeilenzahlen aus dem Schwester-Konzept „Datenbankschema“ (konzept-d47843, Schema-RE-Import der AVS-Tracking-Datenbank) — in diesem Objekt selbst lag beim RE-Lauf noch kein Schemadownload vor:

### tblApplication — 14.266 Zeilen

| Spalte | Typ |
|---|---|
| lngApplicationId | Long Integer |
| lngRealisationPartId | Long Integer |
| strResponsibleDev | Text (50) |
| strDepartmentDev | Text (50) |
| strResponsibleSTest | Text (50) |
| strApplication | Text (50) |
| strAfoStatus | Text (50) |
| strSystemTestStatus | Text (50) |
| strAcceptanceTestStatus | Text (50) |
| strDevelopmentVersion | Text (10) |
| sngPlannedEffortDev | Single |
| sngPlannedEffortSTest | Single |
| sngPlannedEffortDiv | Single |
| sngRealEffortDev | Single |
| sngRealEffortSTest | Single |
| sngRealEffortDiv | Single |

### tblApplicationHistory — 58.964 Zeilen

| Spalte | Typ |
|---|---|
| lngApplicationId | Long Integer |
| lngRealisationPartId | Long Integer NOT NULL |
| dateModification | DateTime NOT NULL |
| strWho | Text (50) |
| strField | Text (50) |
| strDescription | Text (50) |
| strValue | Text (255) |
| strOldValue | Text (255) |

## Analyse

- Datenmodell-Kinder: 0
- Entscheidungstabellen: 0

Import-Status: fertig.
