# Entität: Realisation

**Objekt-ID:** `konzept-89c740` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Die Entität 'Realisation' modelliert die Umsetzung von Anforderungen (AfO = Anforderungen/Funktionen/Objekte) in Software-Versionen. tblRealisationPart ist die Haupttabelle mit 7.237 Datensätzen und steuert den gesamten Realisations-Workflow: von der Planung (GEPL) über Spezifikation (SPEZ), Entwicklung (ENTW/EENTW), System-Test (STEST) und Akzeptanz-Test (ATEST) bis zur Produktion (PROD). tblRealisationPartEffort speichert 1:1 die geplanten und tatsächlichen Aufwände (Entwicklung, System-Test,

## Tabellen (3)

Spalten- und Zeilenzahlen aus dem Schwester-Konzept „Datenbankschema“ (konzept-d47843, Schema-RE-Import der AVS-Tracking-Datenbank) — in diesem Objekt selbst lag beim RE-Lauf noch kein Schemadownload vor:

### tblRealisationPartEffort — 7.237 Zeilen

| Spalte | Typ |
|---|---|
| lngRealisationPartId | Long Integer |
| sngPlannedEffortDev | Single |
| sngPlannedEffortSTest | Single |
| sngPlannedEffortDiv | Single |
| sngRealEffortDev | Single |
| sngRealEffortStest | Single |
| sngRealEffortDiv | Single |

### tblRealisationPart — 9.664 Zeilen

| Spalte | Typ |
|---|---|
| lngRealisationPartId | Long Integer |
| strAfoId | Text (50) NOT NULL |
| strVersion | Text (20) |
| boolVersionApproved | Boolean NOT NULL |
| intPostDeliveryNumber | Integer |
| strAfoStatus | Text (20) |
| strSystemTestStatus | Text (50) |
| strAcceptanceTestStatus | Text (50) |
| boolDesign | Boolean NOT NULL |
| boolActivateSwitch | Boolean NOT NULL |
| boolSrnEntry | Boolean NOT NULL |
| memTaskDevelopment | Memo/Hyperlink (255) |
| memTaskSystemTest | Memo/Hyperlink (255) |
| memRemarks | Memo/Hyperlink (255) |
| memDatabaseRemarks | Memo/Hyperlink (255) |
| memTrackingRemarks | Memo/Hyperlink (255) |
| strPlannedCat4EffortDev | Text (3) |
| strPlannedCat4EffortSTest | Text (3) |
| strPlannedCat4EffortDiv | Text (3) |
| strPlannedCat4EffortTot | Text (3) |
| dateStartDevelopment | DateTime |
| dateEndDevelopment | DateTime |
| dateStartSystemTest | DateTime |
| dateEndSystemTest | DateTime |
| dateStartAcceptanceTest | DateTime |
| dateEndAcceptanceTest | DateTime |
| dateSTestOk | DateTime |
| dateATestOk | DateTime |
| dateRollout | DateTime |

### tblRealisationPartHistory — 39.991 Zeilen

| Spalte | Typ |
|---|---|
| lngRealisationPartId | Long Integer |
| strAfoId | Text (50) |
| dateModification | DateTime |
| strWho | Text (50) |
| strField | Text (50) |
| strDescription | Text (50) |
| strValue | Text (255) |
| strOldValue | Text (255) |

## Analyse

- Datenmodell-Kinder: 3
- Entscheidungstabellen: 3

Import-Status: fertig.
