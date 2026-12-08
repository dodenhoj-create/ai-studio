# VBA-Module

**Objekt-ID:** `konzept-81af97` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Beschreibung

COM-extrahierte VBA-Module (14)

Die Code-Einträge enthalten Extraktionsmetadaten (Typ, Zeilen, Zeichen) via win32com — der RE-Lauf persistierte keine Rohcode-Dateien. Voller Kontext: Quelldatei „MS Access Reverse Engineering mit jetdb“.

## Module (14)

`mdlShutdown`, `mdlUtilAddEntries2TableHistory`, `mdlUtilConvertGainVersionName`, `mdlUtilCreateHtmlHeader`, `mdlUtilCreateQueryDoc`, `mdlUtilCreateTableDoc`, `mdlUtilCurrentDbPathName`, `mdlUtilGetComputerName`, `mdlUtilGetCurrentDirectory`, `mdlUtilGetRecodsetCount`, `mdlUtilGetUserName`, `mdlUtilInit`, `mdlUtilQuit`, `mdlUtilWrite2AccessLog`.

## VBA-Codemodule mit Metadaten (58)

Typen: form_report: 44, standard_module: 14.

| Modul | Typ | Zeilen | Zeichen |
|---|---|---|---|
| `mdlUtilInit` | standard_module | 310 | 12.252 |
| `mdlUtilCreateTableDoc` | standard_module | 270 | 9.607 |
| `mdlUtilAddEntries2TableHistory` | standard_module | 262 | 14.196 |
| `mdlUtilConvertGainVersionName` | standard_module | 139 | 5.403 |
| `mdlUtilCreateQueryDoc` | standard_module | 94 | 2.877 |
| `Report_rptVcl` | form_report | 56 | 2.241 |
| `Report_Kopie von rptVcl` | form_report | 56 | 2.241 |
| `mdlUtilQuit` | standard_module | 52 | 2.168 |
| `Report_rptTemplateList` | form_report | 42 | 2.327 |
| `Report_rptVersionList` | form_report | 42 | 2.327 |
| `Report_rptResponsibleDevList` | form_report | 42 | 2.327 |
| `Report_rptResponsibleSTestList` | form_report | 42 | 2.327 |
| `Report_rptGroupList` | form_report | 42 | 2.327 |
| `Report_rptRequesterList` | form_report | 42 | 2.327 |
| `Report_rptSponsorList` | form_report | 42 | 2.327 |
| `Report_rptAfoStatusGlobalList` | form_report | 42 | 2.327 |
| `Report_rptTechnicalAfoList` | form_report | 42 | 2.327 |
| `Report_rptCurrentAfosList` | form_report | 42 | 2.327 |
| `Report_rptExpiredAfosList` | form_report | 42 | 2.327 |
| `Report_rptAfoIdList` | form_report | 42 | 2.327 |
| `Report_rptTemplateShort` | form_report | 41 | 2.361 |
| `Report_rptTemplateDetail` | form_report | 41 | 2.399 |
| `Report_rptVersionShort` | form_report | 41 | 2.361 |
| `Report_rptResponsibleDevShort` | form_report | 41 | 2.361 |
| `Report_rptResponsibleSTestShort` | form_report | 41 | 2.361 |
| `Report_rptGroupShort` | form_report | 41 | 2.361 |
| `Report_rptRequesterShort` | form_report | 41 | 2.361 |
| `Report_rptSponsorShort` | form_report | 41 | 2.361 |
| `Report_rptAfoStatusGlobalShort` | form_report | 41 | 2.361 |
| `Report_rptTechnicalAfoShort` | form_report | 41 | 2.361 |
| `Report_rptCurrentAfosShort` | form_report | 41 | 2.361 |
| `Report_rptAfoIdShort` | form_report | 41 | 2.361 |
| `Report_rptVersionDetail` | form_report | 41 | 2.399 |
| `Report_rptResponsibleDevDetail` | form_report | 41 | 2.399 |
| `Report_rptResponsibleSTestDetail` | form_report | 41 | 2.399 |
| `Report_rptGroupDetail` | form_report | 41 | 2.399 |
| `Report_rptRequesterDetail` | form_report | 41 | 2.399 |
| `Report_rptSponsorDetail` | form_report | 41 | 2.399 |
| `Report_rptAfoStatusGlobalDetail` | form_report | 41 | 2.399 |
| `Report_rptTechnicalAfoDetail` | form_report | 41 | 2.399 |
| `Report_rptAfoIdDetail` | form_report | 41 | 2.399 |
| `Report_tasks-rau-202108` | form_report | 41 | 2.399 |
| `Report_task-fj-202108` | form_report | 41 | 2.399 |
| `Report_Kopie von rptResponsibleDevDetail` | form_report | 41 | 2.399 |
| `mdlUtilGetUserName` | standard_module | 25 | 557 |
| `Report_rptPatchHotfix` | form_report | 24 | 902 |
| `mdlUtilGetCurrentDirectory` | standard_module | 22 | 526 |
| `mdlShutdown` | standard_module | 21 | 570 |
| `mdlUtilGetComputerName` | standard_module | 17 | 481 |
| `mdlUtilCreateHtmlHeader` | standard_module | 15 | 534 |
| `mdlUtilGetRecodsetCount` | standard_module | 14 | 345 |
| `mdlUtilWrite2AccessLog` | standard_module | 12 | 448 |
| `mdlUtilCurrentDbPathName` | standard_module | 9 | 175 |
| `Report_rptFilterDetail` | form_report | 7 | 192 |
| `Report_rptFilterShort` | form_report | 3 | 42 |
| `Report_rptFilterList` | form_report | 3 | 42 |
| `Report_srpFilterHeader` | form_report | 3 | 42 |
| `Report_rptFilterListPSB` | form_report | 3 | 42 |

Summe: 2.905 Zeilen / 140.965 Zeichen in 58 Modulen.

## Quelle

COM-Extraktion via `win32com` aus der AVS-Access-Datenbank.
