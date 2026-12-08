# Domäne: Anforderungs-Verfolgungs-System

**Objekt-ID:** `konzept-78826e` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Domainskizze

AVS = Anforderungs-Verfolgungs-System (AfO = Anforderung/Arbeitsauftrag): steuert und verfolgt Software-Entwicklungsprojekte - von der Anforderung ueber Realisierungsteile bis zur Freigabe.

## Kern-Entitaeten

- **Request (Afo):** Anforderung mit Status-Workflow (AfoStatus, AcsysNumber, Workflow-Schritte).
- **Application / Product / Version:** Applikationsstamm + Versionen je Realisierungsteil.
- **Realisation / RealisationPart:** Realisierung mit Lieferdaten (DeliveryDateHistory) und Aufwand (Effort).
- **AvsMetric:** Kennzahlen-Metrik-Snapshot fuer Reporting.
- **Stammdaten:** Country, Category/Effort-Klassifizierung, Selection-Listen, Documentation-Links.

## Workflows

- **AFO-Status-Workflow (Entwicklung):** Statuskette mit Uebergangsregeln (Entscheidungstabelle).
- **VCL-Freigabeprozess:** boolVersionApproved mit Routing je GroupType.
- **Test-Phasen-Workflow:** SystemTest- und AcceptanceTest-Status-Progression.
- **Aufwandsberechnung:** boolCalculateEffort-Regel.

## Reverse-Engineering-Kontext

Die Domäne wurde aus dem Access-Original rekonstruiert (Schema + Forms/VBA/Reports) und im RE-Prozess (v009/14) vom Fragment-Set zum Gesamtkonzept konsolidiert; die Entitaeten liegen als datenmodell-Knoten im AI-Studio-Baum.

## Status

Konzept-Objekt (AVS App-Domäne): Modell stabil, Workflows als Entscheidungstabellen modelliert - Basis der AVS-Neo-Modernisierung (IDM, REST-Aufbau).
