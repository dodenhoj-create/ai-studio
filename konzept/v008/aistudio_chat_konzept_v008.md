# Konzept: AI Studio v008 — Chat als Einstieg

**Version:** 1.1 (Argon-Validierung berücksichtigt)
**Datum:** 17.11.2026
**Status:** Entwurf — zur erneuten Validierung durch Gemini4 Argon

---

## 1. Vision

AI Studio wird von einem EAM-Tool mit Dashboard zu einer KI-Entwicklungs-Plattform mit Chat-Einstieg. Der Nutzer startet wo der Wert ist — im Gespräch mit dem Sidecar — und folgt dann natürlich seinem Workflow: Idee → Code → Dokumentation → Analyse.

## 2. Neue Navigation (5 Haupt-Navigationen)

| Nav | Icon | Purpose |
|---|---|---|
| 💬 Chat | Einstieg — Sidecar-Brainstorming via A2A |
| ⚡ AI Studio | Entwicklung — Idee → Code |
| 📋 Inventory | Dokumentation — deployte Software |
| 📈 Reports | Analyse & Reports |
| 📉 Diagrams | Visualisierung & Data-Explorer |

**📊 Dashboards:** Bleiben bestehen, benötigen aber eine Überarbeitung. Konzept dafür wird **zurückgestellt** — erst nach Chat/AI-Studio/Inventory umgesetzt.

## 3. Chat-Fenster (Haupt-Einstieg)

### 3.1 Architektur
- Chat geht **NICHT direkt ans LLM** — sondern **via A2A an den Sidecar** (gleiches Muster wie AI-Studio-View)
- Sidecar ist Hermes Agent mit Tools (`terminal`, `git`, `web_search`, `execute_code`)
- Guardrails werden **im A2A-Protokoll enforce**
- Streaming via **SSE (Server-Sent Events)** oder WebSockets für lange Aktionen

### 3.2 Chat-UI
- Chat-Verlauf mit History (wie ChatGPT/Claude/Hermes)
- Texteingabe-Feld
- `+` Button für Uploads (Dateien, Binaries, Anforderungen, Konzepte)
- Code-Blocks mit Syntax-Highlighting
- Streaming-Responses via A2A/SSE

### 3.3 Chat-Historie
- Jeder Nutzer kann **mehrere Chats** erstellen
- Linke Seitenleiste: Chat-Historie (abgespeckte Version der Hermes-Browser-Oberfläche)
- Chats können umbenannt, gelöscht, durchsucht werden
- Jeder Chat hat eigenes Kontext-Fenster

### 3.4 Sidecar-Fähigkeiten (via A2A)
- **Brainstorming:** Ideen ausarbeiten, verfeinern, Anforderungen sammeln
- **Reverse Engineering:** Binaries hochladen → Sidecar nutzt **Tooling-Pipeline** (isolierter Container mit Ghidra/radare2/objdump, NICHT direkter LLM-Binary-Read)
- **Projekt-Erstellung:** Erstellt Entwicklungsprojekte in AI Studio
- **Verfeinerung:** KI-Verfeinerung von Idee → Konzept → Code → Test
- **Navigation:** Führt Nutzer durch die Plattform
- **Onboarding:** Zeigt wie man die Plattform bestmöglich verwendet

### 3.5 Sidecar-Guardrails (Constitution)
- **KEINE** Env/Secrets/Token nach außen (Guardrail im A2A-Protokoll)
- **KEINE** unethische Entwicklungen (Malware, Exploits)
- **KEINE** Gesetzesüberschreitungen (urheberrechtliche RE nur mit Berechtigung)
- **KEINE** unbefugte Zugriffe auf fremde Systeme
- RE nur in **isolierter Container** (Ghidra/radare2) — Sidecar orchestriert, LLM bekommt nur Text-Extrakte

## 4. Sidecar-Konfiguration (Wissens-Injektion)

### Problem
Argon-Review: Gesamtkonzept als System-Prompt bei jedem Prompt = Token-Overload + Sicherheitsrisiko (Prompt-Injection).

### Lösung: Hybrid-Ansatz (Kompakt-Prompt + RAG)

| Schicht | Was | Wann | Token-Overhead |
|---|---|---|---|
| **Kompakt-Prompt** | Kern-Regeln, Guardrails, Plattform-Überblick (~500 Token) | 1× beim Sidecar-Start | Minimal |
| **RAG (gBrain)** | Konzept-Docs, Handbuch, API-Docs — bei Bedarf geladen | On-demand pro Chat-Session | Nur relevante Abschnitte |
| **File-Load** | `konzept/v008/` Docs — Sidecar liest zur Laufzeit | Wenn Nutzer fragt "Wie funktioniert X?" | 0 (nur bei Bedarf) |

**Ablauf:**
1. Sidecar-Start: Kompakt-Prompt mit Kern-Regeln + Guardrails (~500 Token)
2. Nutzer fragt etwas → Sidecar sucht in gBrain nach relevanten Konzept-Abschnitten (RAG)
3. Sidecar injekt nur die relevanten Abschnitte in den Kontext (nicht das ganze Konzept)
4. Wenn Nutzer spezifisch fragt: Sidecar liest das Doc aus `/konzept/v008/` zur Laufzeit

**Vorteile:**
- Kein Token-Overhead bei jedem Prompt (nur ~500 Token permanent)
- Konzept bleibt aktuell (auf Disk, nicht im Prompt)
- Sicherheitsrisiko minimiert (Sidecar kennt nur Kern-Regeln, nicht Backend-Implementierung)
- RAG nutzt vorhandene gBrain-Infrastruktur

## 5. Public Workspace (Vorlagen-Gallery)

### 5.1 Konzept
- Jeder Nutzer bekommt **lesenden Zugriff** auf öffentlichen Workspace "Public Vorlagen"
- Beispiels-Anwendungen (Docker-Compose, Code-Templates, Architektur-Beispielle)
- **"Kopieren in meinen Workspace"** Button
- Tier: `public` — read-only für alle, schreibend nur Admins

### 5.2 Status
- ✅ Workspace erstellt: `a1b2c3d4-0000-0000-0000-000000000001` ("Public Vorlagen")
- ✅ Julian ist Admin (owner + membership)
- ✅ Schema mit RLS erstellt

## 6. Workflow (User-Journey)

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  💬 Chat    │ →   │  ⚡ AI     │ →   │  📋 Inventory │ →   │  📈 Reports  │
│  Idee       │     │  Studio    │     │  Dokument.   │     │              │
│  via A2A    │     │  Code       │     │  Fact Sheet  │     ├──────────────┤
│  Brainstorm  │     │  Deploy      │     │  IT-Land.   │     │  📉 Diagrams  │
└──────────────┘     └──────────────┘     └──────────────┘     └──────────────┘     └──────────────┘
```

1. 💬 Chat: Idee brainstormen (via A2A → Sidecar), Anforderungen hochladen
2. ⚡ AI Studio: Sidecar erstellt Projekt, verfeinert, generiert Code, deployt
3. 📋 Inventory: deployte Software wird als Fact-Sheet dokumentiert
4. 📈 Reports / 📉 Diagrams: IT-Landschaft analysieren & visualisieren

## 7. Offene Fragen (für Vorschläge)

1. **Chat → AI Studio Übergang:** Wie kommt der Nutzer vom Chat zur AI-Studio-View? Automatisch nach Projekt-Erstellung oder manueller Klick?
2. **Chat-Historie Speicher:** Wo gespeichert? DB? Local-Storage? Limit pro Nutzer?
3. **Public Workspace Access:** Für alle lesbar oder nur registrierte Nutzer? Gast-Zugriff?
4. **RE-Tooling:** Welcher Container für Ghidra/radare2? Eigener Container oder im bestehenden RE-Container?
5. **SSE vs WebSockets:** Welches Streaming-Protokoll für A2A-Chat?
6. **Sidecar-Overload:** Wie viele parallele Chat-Sessions pro Nutzer? Limit?
7. **Dashboard-Überarbeitung:** Konzept zurückgestellt — wann angehen?
