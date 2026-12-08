# Cloudflare Tunnel für externen Zugriff

**Objekt-ID:** `konzept-b0057f` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Zweck

Cloudflare Tunnel stellt die internen Julyve-Services (AI Studio Prod/Test, Website, Sidecar-Ports, ggf. IDM) sicher fuer externe Nutzer bereit - ohne Port-Forwarding oder offene Firewall-Ports.

## Architektur

- **Outbound-only:** cloudflared verbindet sich ausgehend zu Cloudflare; Ports bleiben firewall-geschlossen.
- **Routing:** DNS-Eintraege (aistudio.julyve.de -> 8080, aistudio-test.julyve.de -> 8081, julyve.de -> website) zeigen auf cloudflared, das lokal auf die Container-Ports routet.
- **Proxy-Kompatibilitaet:** SSE (`text/event-stream`, HTTP/2) laeuft korrekt durch den Tunnel - entscheidend fuer den A2A-Chat-Stream (Architekten-Entscheid 5, v009/11).

## Betrieb

- Tunnel-Konfiguration als Host-Service (Windows-Dienst); Reconnect automatisch.
- Health-Check: externe URL muss 200 + Login liefern; danach API-Smoke (`/api/health`).
- Kein TLS selbst betreiben (Cloudflare-Terminierung); interne Ports bleiben 127.0.0.1-gebunden.

## Grenzen & Regeln

- Keine neuen Services ohne DNS+Tunnel-Review (Security-Audit-Prozess).
- Wartung: cloudflared-Updates + Cert-Rollover dokumentieren.

## Status

Konzept-Objekt (Julyve Tunnel-Projekt): Prod-/Test-Routen sind aktiv (seit 2026-11-12), neue Hosts werden analog aufgenommen.
