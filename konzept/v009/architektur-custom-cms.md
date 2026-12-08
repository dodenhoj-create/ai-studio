# Architektur: Custom CMS

**Objekt-ID:** `konzept-5e7b85` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Zielbild

Hosta ist ein Custom-CMS fuer Client-Websites: ein Mandantenfaehiges Content-Management ohne Plug-in-Ballast, das Julyve fuer Kunden-Websites betreiben kann (mehrere Instanzen: Prod + Test je Client-Projekt).

## Architektur

- **Kern:** Server-gerenderte Seiten aus verwaltetem Content (Collections, Templates, Medienverwaltung) - bewusst kein Headless-OVERKILL: Content + Renderung in einem System.
- **Instanzmodell:** Pro Client eine Deployment-Instanz (eigener Container/Port hinter dem Cloudflare-Tunnel); gemeinsame Basis, projektlokale Konfiguration.
- **Templates:** Seiten-Templates fuer typische Client-Strukturen (Landing, Ueber-uns, Leistungen, Kontakt, Blog) mit Slot-Fuellung statt Code-Kopie je Website.

## Kern-Features

- WYSIWYG-nahe Textbearbeitung mit strukturierten Blöcken (Headline, Text, Bild, Galerie, Liste).
- Medienverwaltung mit Alt-Texten und SEO-Feldern (Title/Description je Seite).
- Rollen: Editor (Inhalte) vs. Admin (Struktur/Deployment); Workflows mit Freigabe.

## Deployment & Betrieb

- Prod + Test-Instanz je Client; Rebuild bei Struktur-Aenderungen, Content-Edits ohne Neustart.
- Backup der Content-DB/Medien vor Release; Tunnel-basierter externer Zugriff.

## Status

Konzept-Objekt im AI-Studio-Baum (Hosta CMS-Projekt); Umsetzung in Planung - Basis-Templates und das erste Client-Projekt (Hosta Web) definieren den Funktionsumfang.
