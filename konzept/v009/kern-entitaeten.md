# Kern-Entitäten

**Objekt-ID:** `konzept-ec60c1` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Das Thema 'Kern-Entitäten' umfasst hier eine Mischung aus Access-Systemtabellen und fachlichen Hilfsentitäten des GAIN-Anforderungsmanagements. Objektnamen-Autokorrektur-Protokoll (442 Zeilen, Objekttypen Bericht/Abfrage/Formular) und Switchboard Items (1 Zeile, Menüpunkt 'Hauptübersicht') sind Access-eigene Metadaten-/Navigationstabellen ohne Geschäftslogik. Die fachlichen Tabellen tblDeliveryDate (5.333 Liefertermine je RealisationPart) und tblDocumentationLink (1.962 Dokumentations-Links je A

## Tabellen (6)

Spalten- und Zeilenzahlen aus dem Schwester-Konzept „Datenbankschema“ (konzept-d47843, Schema-RE-Import der AVS-Tracking-Datenbank) — in diesem Objekt selbst lag beim RE-Lauf noch kein Schemadownload vor:

### Objektnamen-Autokorrektur-Protokoll — 442 Zeilen

| Spalte | Typ |
|---|---|
| Objekttyp | Text (255) |
| Objektname | Text (255) |
| Steuerelementname | Text (255) |
| Eigenschaftenname | Text (255) |
| Alter Wert | Memo/Hyperlink (255) |
| Neuer Wert | Memo/Hyperlink (255) |
| Zeit | DateTime |

### Switchboard Items — 1 Zeilen

| Spalte | Typ |
|---|---|
| SwitchboardID | Long Integer |
| ItemNumber | Integer |
| ItemText | Text (255) |
| Command | Integer |
| Argument | Text (255) |

### tblDeliveryDate — 5.333 Zeilen

| Spalte | Typ |
|---|---|
| lngRealisationPartId | Long Integer |
| dateDelivery | DateTime |

### tblDocumentationLink — 1.969 Zeilen

| Spalte | Typ |
|---|---|
| strDocumentationLink | Text (255) |
| strAfoId | Text (7) |

### tblDeliveryDateHistory — 726 Zeilen

| Spalte | Typ |
|---|---|
| lngRealisationPartId | Long Integer NOT NULL |
| dateModification | DateTime NOT NULL |
| strWho | Text (50) |
| strField | Text (50) |
| strDescription | Text (50) |
| strValue | Text (255) |
| strOldValue | Text (255) |

### tblDocumentationLinkHistory — 406 Zeilen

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

- Datenmodell-Kinder: 6
- Entscheidungstabellen: 0

Import-Status: fertig.
