# Architektur: Next.js + Docker

**Objekt-ID:** `konzept-d24c65` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Architektur

- **Next.js Static Site** (App-Router, statischer Export) - keine Serverkomponenten mit Runtime-Pflicht, daher Dockerisierung als Nginx/Caddy-Container.
- **Container:** `julyve-web` (3000, Prod) und `julyve-web-staging` (3003) fuer Vorschau/Staging; hinter Cloudflare Tunnel unter julyve.de.
- **SEO:** robots.txt, sitemap.xml, zentrale `Seo.tsx`-Komponente (Title, Description, OG-Image, Canonical).
- **Legal:** Impressum, Datenschutz, AGB - gemappt auf die Julyve-Entitaeten (Architekturbuero fuer KI).

## Inhalte & Aufbau

- Landing-Struktur: Heroes ueber die drei Kernprodukte (AI Studio, Website-Relaunch, Reverse Engineering), Pricing-Funnel, Feature-Seiten, Wiki-/Knowledge-Verlinkung.
- Design-System: dunkles Theme, Julyve-Farbwelt, responsive; Inhalte werden aus Textbausteinen des Website-Relaunch-Audits (v007) gespeist.

## Deployment & Betrieb

- Build = Static Export; Deployment per Compose (`website-project-setup`), keine DB-Anbindung noetig.
- DNS/Proxy via Cloudflare (SPF/DKIM/DMARC im Mail-Kontext), Tunnel statt Port-Forwarding.

## Naechste Schritte

- Kontinuierliche SEO-Optimierung (julyve-website-seo), Performance-Budget (Lighthouse), Content-Sync mit AI-Studio-Wiki.
