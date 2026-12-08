# Client Website auf Hosta CMS

**Objekt-ID:** `konzept-7b171d` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Aufbau der Client-Website

Die Hosta-Client-Website ist die erste Realisierung auf dem Hosta-CMS: klassische Marketing-Struktur (Home, Leistungen/Ueber-uns, Referenzen, Kontakt) auf Basis der CMS-Templates.

## Architektur

- **Rendering:** Server-gerendert aus CMS-Inhalten; Themes/Slots statt eigener Frontend-Codebasis.
- **Instanzen:** Prod + Test (getrennte Deployment-Instanzen mit identischem Template-Set).
- **SEO:** Title/Description/OG je CMS-Seite; sitemap wird aus der Seitenstruktur generiert.

## Inhalte

- Texte und Medien werden im CMS gepflegt (keine Git-Abhaengigkeit fuern Redakteure).
- Client-spezifische Farbwelt/Logo als Theme-Konfiguration.

## Deployment & Betrieb

- Deployment im gleichen Muster wie die anderen Julyve-Web-Instanzen: Container hinter Cloudflare-Tunnel, Staging zuerst.
- Content-Freigaben mit Review-Schritt (Entwurf -> Freigegeben).

## Status

Konzept-Objekt im AI-Studio-Baum (Hosta Web-Projekt); konkreter Funktionsumfang wächst mit dem ersten CMS-Build (Hosta CMS ist das Eltern-Projekt).
