# Internes CMS für Julyve

**Objekt-ID:** `konzept-880335` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Zielbild

Internes CMS fuer Julyve-eigene Inhalte: zentrale Pflege von Texten, Referenzen, Wissenssnippets und Landing-Page-Bausteinen, die Website und Wiki als Quelle nutzen koennen.

## Architektur

- **Instanzen:** Prod + Staging (julve-Web und Staging-Vorschau bleiben getrennt); Content-DB unterstuetzt Versionierung.
- **Rollen:** Julian (Admin), Redakteure mit eingeschraenktem Slot-Scope; alle Aenderungen mit Versionshistorie.
- **Schnittstellen:** Read-API fuer Website/CI (statisch gecacht) - Inhalte muessen nicht in zwei Systemen gepflegt werden.

## Kern-Features

- Strukturierte Collections: Referenzprojekte (AVS, AI Studio, Website), Leistungen, FAQ, Screenshots/Medien.
- Wiederverwendung: ein Inhalt, mehrere Ausgabekanäle (Website-Block, Wiki-Snippet, Chat-Kontext fuer den Sidecar).

## Deployment & Betrieb

- Ggf. gleiche Container-Architektur wie Hosta CMS (gemeinsame Basis moeglich), intern im Julyve-Netz hinter Tunnel.
- Backup der Content-DB; Freigabe-Workflow mit Prod-Promotion.

## Status

Konzept-Objekt im AI-Studio-Baum (Julyve CMS-Projekt); Priorisierung hinter Kundenprojekten - Basisdesign folgt dem Hosta-CMS-Baustein.
