# Features: LLM-Routing, Tool-Ausführung, A2A

**Objekt-ID:** `konzept-8c4095` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Features im Detail

- **LLM-Routing:** Eintrag in config.yaml pro Aufgabe (Chat, Verfeinerung, Codegen); Provider-Fallback (OpenRouter mit ZDR-Enforcement). Modellwechsel ohne Rebuild (File-Edit + Restart).
- **Tool-Ausfuehrung:** Terminal (arbeitsverzeichnis-scoped), Browser (CDP), Web-Search, File-IO - jeweils als A2A-Toolaufruf; Ergebnisse zurueck in den Chat-Stream.
- **A2A-Kommunikation:** Task-Submission + SSE-Status-Events (starten, tool_call, fertig, Fehler); Task-Kontext (Objekt-ID, Baumausschnitt, Chat-Historie) wird vom Backend beigelegt.

## Sicherheitsgrenzen

- Secrets nur in config.yaml (Host-Mount, kein App-Zugriff); Tools im Sidecar-Scope, nicht global.
- Parallelitaet: max. 2 gleichzeitig streamende Laeufe pro Nutzer (Redis-Semafohr-Modell), Queue bei Mehrbedarf.

## Betrieb

- Health-Check des Sidecars vor Chat-Start; Fallback auf direkten LLM-Call (Gradual Migration).
- Konfig-Reload per Restart; Token-Rotation dokumentiert.

## Status

Konzept-Objekt (Features-Ebene unter Julyve Sidecar): LLM-Routing und Tool-Ausfuehrung sind produktiv, A2A-Streaming ist der Stand der v009-Pipeline.
