# Julyve Software-Reifegradmodell: Von der Schatten-KI zur optimierten Unternehmensanwendung

> **v010:** Kapitel 22 — unverändert aus v009 übernommen (vorher ohne Nummer `software_reifegradmodell.md`).

> **Version:** 1.1 (29.11.2026) — von Gemini 4 Argon validiert und ueberarbeitet
> **Status:** Zur Diskussion
> **Autor:** Hermes Agent (fuer Julian)
> **Bezug:** KI-Reifegradmodell (Wiki Page 93), Secure by Design Konzept v1.1, v009 Konzept

---

## Idee

Das bestehende KI-Reifegradmodell beschreibt, wie Unternehmen KI einfuehren — von ersten Experimenten bis zur transformation. Aber es beschreibt nicht, was **Julyve mit der Software selbst** macht. Julyve ist keine KI-Beratung, sondern eine **Software-Fabrik**: Wir nehmen Software (oder Manualprozesse) und fuehren sie durch einen industriellen Reifeprozess — von der Entdeckung der Schatten-KI bis zur optimierten, betriebsbereiten Unternehmensanwendung.

Dieses Modell strukturiert diesen Prozess in 7 Stufen. Jede Stufe hat einen klaren Kundennutzen, eine konkrete Julyve-Leistung und einen Bezug zur v009-Pipeline.

**Neu in v1.1:** Der Reifeprozess ist kein Einmal-Projekt. Anforderungen aendern sich — Software muss sich mit entwickeln. Das Modell enthaelt daher einen **Change-Management-Loop**: Wenn sich Geschaeftslogik aendert, kehrt die Anwendung zurueck in eine fruehere Stufe und durchlaeuft den Prozess erneut.

**Neu in v1.1:** Nicht jeder Fall beginnt mit Legacy-Systeme. Manche Kunden haben eine **komplett neue Idee** (Greenfield) — ein Prozess der bisher manueller im Kopf ablief. dafuer gibt es den Einstiegspunkt **Stufe 0: Initiieren**.

---

## Die 7 Reifestufen

### Stufe 0: Initiieren — "Wir starten von null"

**Was wir tun:** Fuer komplett neue Prozesse ohne Altsystem — der Einstiegspunkt fuer Greenfield-Projekte. Aus Ideen, Notizen, Muendlicher Beschreibung entsteht ein erstes Projekt-Objekt.

**Kundennutzen:** Auch ohne Legacy-Systeme kann Julyve helfen. Die Fabrik nimmt nicht nur Altsoftware auseinander, sondern baut auch von Grund auf neu.

**Julyve-Leistung:** Chat-basierte Projekt-Initialisierung (Sidecar-Brainstorming via A2A). Aus dem Chat entsteht direkt ein Idee-Objekt im AI Studio.

**v009-Pipeline:** Idee (Wurzel-Objekt)

**Bezug:** Fuer Greenfield-Projekte, **vor** KI-Reifegrad Stufe 1.

---

### Stufe 1: Entdecken — "Wir finden Ihre Schatten-KI"

**Was wir tun:** Wir inventarisieren alle KI-Systeme und Manualprozesse im Unternehmen.

**Kundennutzen:** Transparenz ueber die tatsaechliche KI-Landschaft.

**Julyve-Leistung:** EAM Inventory + Landscape Explorer.

**v009-Pipeline:** Idee

---

### Stufe 2: Verstehen — "Wir reverse-engineeren Ihre Altsysteme"

**Was wir tun:** Wir analysieren Legacy-Systeme (MS Access, VBA, Excel) und extrahieren deren Datenmodell, Geschaeftslogik und Prozesse — in einer isolierten Sandbox.

**Kundennutzen:** Das alte System ist kein Blackbox mehr.

**Julyve-Leistung:** RE-Sandbox + Datenmodell-Extraktion + Schritt 1.5 Konsolidierung.

**v009-Pipeline:** Konzept + Datenmodell

---

### Stufe 3: Sichern — "Wir machen Ihre Software Secure by Design"

**Was wir tun:** Sicherheit wird beim Generieren eingebaut. PII-Verschlüsselung, Entscheidungstabellen, Human Approval Gate, Audit-Log — alles als ausfuehrbarer Code.

**Kundennutzen:** DSGVO-konforme Anwendungen ohne Haftungsrisiko.

**Julyve-Leistung:** Secure by Design — 7 Säulen. Compliance-Configurator (3-Tier-Modell).

**v009-Pipeline:** Entscheidungstabelle + Design

---

### Stufe 4: Befaehigen — "Wir machen Ihre Software Agentic by Design"

**Was wir tun:** Wir verwandeln Tools in autonome Multi-Agenten-Systeme.

**Kundennutzen:** Software die "KI ist" — autonome Systeme die 24/7 arbeiten.

**Julyve-Leistung:** Agentic by Design — A2A-Multi-Agent-Orchestration, Sidecar, MCP-Server.

**v009-Pipeline:** Modul + Code + Test

---

### Stufe 5: Betreiben — "Wir deployen und ueberwachen"

**Was wir tun:** Containerisiertes Deployment mit Health-Checks, Auto-Rollback, Telemetry. Nichts ohne menschliche Freigabe.

**Kundennutzen:** Software die laeuft — nicht nur auf dem Papier.

**Julyve-Leistung:** ODDS-Deployment, /_agent/self (mTLS), CycloneDX-SBOM, Auto-Rollback.

**v009-Pipeline:** Deployment

---

### Stufe 6: Optimieren — "Wir senken Ihre Kosten"

**Was wir tun:** Open-Source-Modelle (kostenlos) statt kommerzieller APIs. BYOK fuer Enterprise. FinOps.

**Kundennutzen:** KI-Anwendungen die nicht 500€/Monat an API-Kosten fressen.

**Julyve-Leistung:** LLM-Routing (ollama-cloud, Mistral EU), BYOK, FinOps.

**v009-Pipeline:** Operate (Telemetry)

---

## Evolution: Der Change-Management-Loop

Software ist nie fertig. Der Reifeprozess ist **zyklisch**, nicht linear:

- Anforderungen aendern sich → Anwendung kehrt zurueck zu Stufe 2 (Verstehen: was hat sich geaendert?)
- Neue Compliance-Regeln → Stufe 3 (Sichern: neue Regeln pruefen)
- Aktualisierte Anwendung → Stufe 4-6 (neu bauen, deployen, optimieren)

**Projekt als Bindeglied:** Jeder Reifeprozess wird als **Projekt** im EAM Inventory gefuehrt — ein Konzept das Julyve aus LeanIX uebernimmt (dort ungenutzt). Ein Projekt verbindet die Architektur-Landschaft (Inventory) mit der Entwicklung (AI Studio). Der Projekt-Manager-Chat ueberwacht den Status und schlaegt Folge-Tasks bei Aenderungen.

---

## Uebersicht

| Stufe | Name | Kundennutzen | Pipeline-Schritt |
|-------|------|---------------|-------------------|
| 0 | **Initiieren** | Auch ohne Legacy | Idee |
| 1 | **Entdecken** | Transparenz | Idee |
| 2 | **Verstehen** | Keine Blackbox | Konzept + Datenmodell |
| 3 | **Sichern** | DSGVO-konform | ET + Design |
| 4 | **Befaehigen** | Autonome Systeme | Modul + Code + Test |
| 5 | **Betreiben** | Laeuft, ueberwachbar | Deployment |
| 6 | **Optimieren** | Kosteneffizient | Operate |

---

## Die Fabrik-Metapher

0. **Initiieren** = Auftragsannahme
1. **Entdecken** = Rohstoff-Exploration
2. **Verstehen** = Materialanalyse
3. **Sichern** = Reinraum & TUEV-Bauplan
4. **Befaehigen** = Maschinenbau
5. **Betreiben** = Inbetriebnahme
6. **Optimieren** = Kontinuierliche Verbesserung

> **Intelligenz kommt heute aus der Steckdose. Julyve AI Studio ist die Software-Fabrik, die diese Energie in sichere, standardisierte und autonome Unternehmensanwendungen verwandelt.**

---

## Bezug zum KI-Reifegradmodell

Beide Modelle sind **unabhaengige Dimensionen** — ein Unternehmen kann KI-Reifegrad Stufe 1 sein und gleichzeitig Software auf Stufe 4 bauen. Sie bedingen einander nicht.

---

## Marketing: Business-Tech-Uebersetzung

| Technisch (intern) | Business-Tech (Marketing) |
|--------------------|-----------------------|
| 2^n-Entscheidungstabellen | Deterministische Geschaeftsregeln |
| A2A-Multi-Agent | Orchestrierte KI-Agenten |
| ODDS-Deployment | Container-Deployment mit Auto-Rollback |
| /_agent/self | Anwendungs-Diagnose |
| CycloneDX-SBOM | Software-Beipackzettel (Lizenz-Sicherheit) |
| PII-Verschlüsselung + Blind Index | DSGVO-Verschlüsselung (durchsuchbar) |
| mTLS + Internal CA | Abhoersichere Verbindungen |

---

## Siehe auch

- [KI-Reifegradmodell](/konzepte/ki-reifegradmodell) — Organisatorisches Pendant
- [Secure by Design im AI Studio](/secure-by-design) — Technische Säulen
- [Julyve AI Studio](/ai-studio) — Plattform-Ueberblick
- [Website V003](/website-v003) — Marketing-Story
- [v009 Konzept](/v009-konzept) — Pipeline-Architektur
