# Architektur: Hermes Agent + A2A

**Objekt-ID:** `konzept-7d3dc8` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Architektur

- **Basis:** Hermes Agent als Sidecar-Service (eigener Container, `sidecar-test` 9904 -> intern 9903; `sidecar-prod` 9903), nicht im App-Container: KI-Tools (Terminal, Browser, Web-Search, File-IO) brauchen eigene Sandbox.
- **Protokoll:** A2A (Agent-to-Agent) - der AI-Studio-Chat delegiert Aufgaben an den Sidecar; Antwort-Stream per SSE (funktioniert durch Cloudflare-Tunnel und Proxies, Reconnect via Last-Event-ID).
- **LLM-Routing:** OLLAMA_BASE_URL/api (Modelle zai-glm fuer Chat + Codegen); Prod = Mistral EU (DSGVO), Test = ollama-cloud.
- **Config:** config.yaml host-mounted (Token + Provider); die App kennt nur den Sidecar-Endpunkt (A2A_SIDECAR_URL/TOKEN).

## A2A-Vertrag

- Tasks: Chat-Antwort, Web-Research, Code-Review, Deployment-Checks; Status-Events waehrend der Ausfuehrung.
- Fallback: Nichterreichbarkeit des Sidecars -> direkter LLM-Call im Backend (Gradual Migration).

## Deployment & Betrieb

- Beide Instanzen auf `shared-ai-net`; Port-Mappings (9904/9903) nur intern.
- Log-Review bei Token-/Netz-Fehlern; Versionssync mit dem App-Container.

## Verbindungen

- v009/04 definiert den Sidecar als Kontextanker der Verfeinerung; v009/13 beschreibt die agent-nativen Software-Prinzipien (Tools statt UI-Durchklicken).
