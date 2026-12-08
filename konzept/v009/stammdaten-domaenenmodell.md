# Stammdaten & Domänenmodell

**Objekt-ID:** `konzept-605f38` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Das Thema 'Stammdaten & Domänenmodell' umfasst 19 Auswahl-/Referenztabellen (tblSelection*), die die Domänenwerte für das gesamte AVS/EAM-System bereitstellen. Diese Tabellen fungieren als Stammdatenschicht für Organisation & Personen (Department, Group, Person, Requester, Responsibility, Sponsor, Author), Application Lifecycle (Application, Product, Version), AFO-Workflow (AfoStatus, AfoType, AcsysNumber), Testing (TestStatus), VCL-Freigabeprozesse (VclApprovalGroup, VclApprovalGroupType, VclAp

## Tabellen (20)

Spalten- und Zeilenzahlen aus dem Schwester-Konzept „Datenbankschema“ (konzept-d47843, Schema-RE-Import der AVS-Tracking-Datenbank) — in diesem Objekt selbst lag beim RE-Lauf noch kein Schemadownload vor:

### tblSelectionAcsysNumber — 336 Zeilen

| Spalte | Typ |
|---|---|
| strAcsysNumber | Text (50) |
| strComment | Text (100) |
| boolActive | Boolean NOT NULL |

### tblSelectionAfoStatus — 10 Zeilen

| Spalte | Typ |
|---|---|
| strAfoStatus | Text (10) |
| strComment | Text (50) |

### tblSelectionAfoType — 3 Zeilen

| Spalte | Typ |
|---|---|
| strAfoType | Text (50) |
| strComment | Text (50) |

### tblSelectionAuthorSpec — 128 Zeilen

| Spalte | Typ |
|---|---|
| strAuthorSpecName | Text (50) |
| boolActive | Boolean NOT NULL |

### tblSelectionCategoryEffort — 5 Zeilen

| Spalte | Typ |
|---|---|
| strCategoryEffort | Text (3) |
| strComment | Text (50) |

### tblSelectionCountry — 3 Zeilen

| Spalte | Typ |
|---|---|
| strCountry | Text (3) |
| strComment | Text (50) |

### tblSelectionDepartment — 27 Zeilen

| Spalte | Typ |
|---|---|
| strDepartment | Text (50) NOT NULL |
| strComment | Text (50) |
| boolActive | Boolean NOT NULL |

### tblSelectionGroup — 150 Zeilen

| Spalte | Typ |
|---|---|
| strGroup | Text (50) |
| strComment | Text (100) |
| boolActive | Boolean NOT NULL |

### tblSelectionLinkType — 3 Zeilen

| Spalte | Typ |
|---|---|
| strLinkType | Text (50) |
| strComment | Text (50) |

### tblSelectionPerson — 155 Zeilen

| Spalte | Typ |
|---|---|
| strInitial | Text (50) NOT NULL |
| strFirstname | Text (50) |
| strName | Text (50) NOT NULL |
| boolActive | Boolean NOT NULL |

### tblSelectionRequester — 172 Zeilen

| Spalte | Typ |
|---|---|
| strRequesterName | Text (50) |
| boolActive | Boolean NOT NULL |

### tblSelectionResponsibility — 3 Zeilen

| Spalte | Typ |
|---|---|
| strResponsible | Text (50) |
| strComment | Text (100) |
| strShortcut | Text (50) |
| boolActive | Boolean NOT NULL |

### tblSelectionSponsor — 19 Zeilen

| Spalte | Typ |
|---|---|
| strSponsor | Text (50) |
| strComment | Text (100) |

### tblSelectionTestStatus — 10 Zeilen

| Spalte | Typ |
|---|---|
| strTestStatus | Text (50) |

### tblSelectionVclApprovalGroup — 105 Zeilen

| Spalte | Typ |
|---|---|
| strGroupName | Text (50) |
| strPerson | Text (50) |

### tblSelectionVclApprovalGroupType — 34 Zeilen

| Spalte | Typ |
|---|---|
| strGroupName | Text (50) |
| strComment | Text (50) |
| boolActive | Boolean NOT NULL |

### tblSelectionVclApprovalPerson — 55 Zeilen

| Spalte | Typ |
|---|---|
| strName | Text (50) |
| strFirma | Text (50) |
| strComment | Text (50) |
| boolActive | Boolean NOT NULL |

### tblSelectionApplication — 170 Zeilen

| Spalte | Typ |
|---|---|
| strApplication | Text (50) |
| strComment | Text (50) |
| boolActive | Boolean NOT NULL |

### tblSelectionProduct — 64 Zeilen

| Spalte | Typ |
|---|---|
| strProduct | Text (50) |
| strComment | Text (100) |
| boolActive | Boolean NOT NULL |

### tblSelectionVersion — 1.094 Zeilen

| Spalte | Typ |
|---|---|
| strVersion | Text (20) NOT NULL |
| strComment | Text (50) |
| boolActive | Boolean NOT NULL |

## Analyse

- Datenmodell-Kinder: 5
- Entscheidungstabellen: 3

Import-Status: fertig.
