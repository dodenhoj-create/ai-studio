# Entität: Request

**Objekt-ID:** `konzept-d4c32f` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Für das Thema 'Entität: Request' wurden die Tabellen tblRequest, tblRequestEffort und tblRequestHistory zur Analyse vorgelegt. Das übergebene Schema war jedoch leer und die verknüpfte Access-Datenbankdatei konnte nicht heruntergeladen werden (die Import-API antwortete mit 'Keine importierte Datei zu diesem Objekt'). Somit liegen weder Spaltendefinitionen, Typen noch Beispieldaten vor, und eine Struktur-, Workflow- oder Beziehungsanalyse ist ohne erfundene Inhalte nicht möglich.

## Tabellen (3)

Spalten- und Zeilenzahlen aus dem Schwester-Konzept „Datenbankschema“ (konzept-d47843, Schema-RE-Import der AVS-Tracking-Datenbank) — in diesem Objekt selbst lag beim RE-Lauf noch kein Schemadownload vor:

### tblRequest — 7.022 Zeilen

| Spalte | Typ |
|---|---|
| strAfoId | Text (7) NOT NULL |
| dateAfoRecorded | DateTime |
| boolActive | Boolean NOT NULL |
| strType | Text (10) |
| boolTechnicalAfo | Boolean NOT NULL |
| intPsbNr | Text (4) |
| datePsb | DateTime |
| strResponsible | Text (50) |
| strGroup | Text (50) |
| strRequester | Text (50) |
| dateRequest | DateTime |
| dateSpec | DateTime |
| strAuthorSpec | Text (50) |
| strSponsor | Text (50) |
| strAcsysNumber | Text (50) |
| strTitle | Text (255) |
| memTaskDevelopment | Memo/Hyperlink (255) |
| memTaskSystemTest | Memo/Hyperlink (255) |
| memRemarks | Memo/Hyperlink (255) |
| strAfoStatus | Text (50) |
| strSystemTestStatus | Text (50) |
| strAcceptanceTestStatus | Text (50) |
| strPlannedCat4EffortDev | Text (3) |
| strPlannedCat4EffortSTest | Text (3) |
| strPlannedCat4EffortDiv | Text (3) |
| strPlannedCat4EffortTot | Text (3) |

### tblRequestEffort — 4.967 Zeilen

| Spalte | Typ |
|---|---|
| strAfoId | Text (7) NOT NULL |
| boolCalculateEffort | Boolean NOT NULL |
| sngPlannedEffortDev | Single |
| sngPlannedEffortSTest | Single |
| sngPlannedEffortDiv | Single |
| sngRealEffortDev | Single |
| sngRealEffortStest | Single |
| sngRealEffortDiv | Single |

### tblRequestHistory — 32.650 Zeilen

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
