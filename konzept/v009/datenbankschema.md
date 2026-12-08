# Datenbankschema

**Objekt-ID:** `konzept-d47843` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

Das Datenbankschema beschreibt eine AVS-Tracking-Datenbank (Anforderungs-Verfolgungs-System) für Software-Entwicklungsprojekte. Die Kern-Entitäten sind Anforderung (tblRequest), Realisierungsteil (tblRealisationPart) und Applikation (tblApplication), die über strAfoId bzw. lngRealisationPartId hierarchisch verknüpft sind. Jede Kern-Entität besitzt einen Status-Workflow (strAfoStatus, strSystemTestStatus, strAcceptanceTestStatus) mit entsprechenden Phasen-Datumsfeldern und wird durchgehend durch

RE-Import der AVS-Tracking-Datenbank (win32com/jetdb): 41 Tabellen mit vollstaendigem Spaltenschema und Zeilenzahlen, 0 Queries.

## Tabellen (41)

| Tabelle | Zeilen |
|---|---|
| `Objektnamen-Autokorrektur-Protokoll` | 442 |
| `Switchboard Items` | 1 |
| `tblAfoLink` | 888 |
| `tblAfoLinkHistory` | 770 |
| `tblApplication` | 14.266 |
| `tblAvsMetric` | 63 |
| `tblCountry` | 2.689 |
| `tblCountryHistory` | 405 |
| `tblDeliveryDate` | 5.333 |
| `tblDeliveryDateHistory` | 726 |
| `tblDocumentationLink` | 1.969 |
| `tblDocumentationLinkHistory` | 406 |
| `tblRealisationPartEffort` | 7.237 |
| `tblRealisationPartHistory` | 39.991 |
| `tblRequest` | 7.022 |
| `tblRequestEffort` | 4.967 |
| `tblRequestHistory` | 32.650 |
| `tblResponsibility` | 4.967 |
| `tblResponsibilityHistory` | 70 |
| `tblSelectionAcsysNumber` | 336 |
| `tblSelectionAfoStatus` | 10 |
| `tblSelectionAfoType` | 3 |
| `tblSelectionAuthorSpec` | 128 |
| `tblSelectionCategoryEffort` | 5 |
| `tblSelectionCountry` | 3 |
| `tblSelectionDepartment` | 27 |
| `tblSelectionGroup` | 150 |
| `tblSelectionLinkType` | 3 |
| `tblSelectionPerson` | 155 |
| `tblSelectionRequester` | 172 |
| `tblSelectionResponsibility` | 3 |
| `tblSelectionSponsor` | 19 |
| `tblSelectionTestStatus` | 10 |
| `tblSelectionVclApprovalGroup` | 105 |
| `tblSelectionVclApprovalGroupType` | 34 |
| `tblSelectionVclApprovalPerson` | 55 |
| `tblApplicationHistory` | 58.964 |
| `tblRealisationPart` | 9.664 |
| `tblSelectionApplication` | 170 |
| `tblSelectionProduct` | 64 |
| `tblSelectionVersion` | 1.094 |

## Spaltenschema (41 Tabellen)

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

### tblAvsMetric — 63 Zeilen

| Spalte | Typ |
|---|---|
| dateCreation | DateTime |
| lngTotal | Long Integer |
| lngProjects | Long Integer |
| lngAfos | Long Integer |
| lngCrs | Long Integer |
| lngTechnicalAfos | Long Integer |
| lngCurrentAfos | Long Integer |
| lngExpiredAfos | Long Integer |
| lngAtest | Long Integer |
| lngDes | Long Integer |
| lngEentw | Long Integer |
| lngEntw | Long Integer |
| lngGeloe | Long Integer |
| lngGepl | Long Integer |
| lngProd | Long Integer |
| lngSpez | Long Integer |
| lngStest | Long Integer |
| lngZurueck | Long Integer |
| lngNoAfoStatus | Long Integer |

### tblCountry — 2.689 Zeilen

| Spalte | Typ |
|---|---|
| strCountry | Text (3) |
| strAfoId | Text (7) |

### tblCountryHistory — 405 Zeilen

| Spalte | Typ |
|---|---|
| strAfoId | Text (50) |
| dateModification | DateTime |
| strWho | Text (50) |
| strField | Text (50) |
| strDescription | Text (50) |
| strValue | Text (255) |
| strOldValue | Text (255) |

### tblDeliveryDate — 5.333 Zeilen

| Spalte | Typ |
|---|---|
| lngRealisationPartId | Long Integer |
| dateDelivery | DateTime |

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

### tblDocumentationLink — 1.969 Zeilen

| Spalte | Typ |
|---|---|
| strDocumentationLink | Text (255) |
| strAfoId | Text (7) |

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

## Queries

Keine Queries im RE-Lauf erfasst.

## Analyse

- Datenmodell-Kinder: 9
- Entscheidungstabellen: 4
