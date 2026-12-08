# Gesamtkonzept: AVS — Anforderungs-Verfolgungs-System (GAIN-Anforderungsmanagement)

**Objekt-ID:** `konzept-b24d4f` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Systemeinordnung

AVS ist ein Microsoft Access-basiertes Anforderungs-Verfolgungs-System (AfO = Anforderung/Arbeitsauftrag) fuer Steuerung und Nachverfolgung von Software-Entwicklungsprojekten (GAIN-Anforderungsmanagement-Kontext). Dieses Objekt ist das konsolidierte GESAMTKONZEPT aus den RE-Fragmenten.

## Konsolidierungs-Pfad

- Schritt 1 (RE-Import): Fragmente aus .accdb - Schema, Stammdaten, Forms & VBA-Logic, Reports, Relationen, Queries (je eine Konzept-Ebene).
- Schritt 1.5 (Konsolidierung): Deduplizierung, Konflikt-Aufloesung, Querverweise, Abstraktion auf Systemebene -> genau 1 Gesamtkonzept-Node (dieses Objekt).
- Human-in-the-Loop: Review + Freigabe, dann weiterverarbeitet als Kontextanker.

## Kern-Erkenntnisse (aus Fragment-Summen)

- Domäne: Request/Afo, Application/Realisation, Metriken, Stammdaten (Details im Schwester-Konzept 'Domäne').
- Technologie: Access 2.0-Ära-Formate, ACE12-DB, VBA-Logik in 123 Modulen, 56 Reports, 36 Relations.
- Modernisierungspfad: AI-Studio-Baum (IDM Neo / REST-Neubau) statt 1:1-Portierung.

## Datenfelder

`data` traegt die strukturierte Zusammenfassung: kern_entitaeten, hauptbeziehungen, workflows, tech_stack, forms, architektur, quelle, import_status, fragment_anzahl, modell.

## Status

Bestehendes Import-Objekt (Quelle: AVS_64bit_fixed_094acec0): Gesamtkonzept freigegeben und als Kontextanker fuer Variant-Entwicklung im Einsatz.
