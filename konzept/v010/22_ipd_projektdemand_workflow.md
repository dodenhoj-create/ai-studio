# IT-Projektdemand-Workflow: Von der Anforderung zur Anwendung

> **v010:** Kapitel 21 — unverändert aus v009 übernommen (vorher ohne Nummer `ipd_projektdemand_workflow.md`).

> **Version:** 1.4 (29.11.2026) — Von Gemini 4 Argon validiert, Parent-Child + Status-Machine finalisiert
> **Status:** Zur Diskussion
> **Autor:** Hermes Agent (fuer Julian), mit Gemini 4 Argon validiert
> **Bezug:** Software-Reifegradmodell v1.1, v009 Konzept, EAM Inventory, Kanban-API

---

## Kanban-Integration: Parent-Child-Modell

Das IPD-Projekt ist ein EAM-Knoten (Typ: `Projekt`). Es bekommt einen **Kanban-Root-Task**. Alle Schritte — sowohl Governance als auch Pipeline — werden als **Kanban-Child-Tasks** an den Root-Task gehaengt.

### Governance-Tasks (Schritte 1-4, vor Pipeline)

Wenn ein Projekt erstellt wird, generiert das System automatisch diese Governance-Tasks als erste Kinder:

| Child | Bedingung |
|-------|-----------|
| Impact-Analyse & Zielarchitektur | immer |
| HLD erstellen | immer (Pflicht) |
| Compliance Pre-Check | wenn `dsgvo_relevant=true` |
| AI-Act-Triage | wenn `ai_relevant=true` |
| Architektur-Board / ADR | bei majoreren Architektur-Aenderungen |

### Pipeline-Tasks (Schritt 5, pro betroffener Anwendung)

Erst wenn alle Governance-Gates gruen sind, werden die v009-Pipeline-Tasks eingehaengt:

```
Projekt-Root-Task
  ├── [Governance] Impact-Analyse & Zielarchitektur
  ├── [Governance] HLD erstellen
  ├── [Governance] Compliance Pre-Check (wenn DSGVO)
  ├── [Governance] AI-Act-Triage (wenn AI)
  ├── [Governance] Architektur-Board / ADR (wenn major)
  │
  ├── [App 1] Idee → Konzept → Datenmodell → ET → Design → Code → Test → Deployment
  ├── [App 2] Idee → Konzept → ... (wenn impact_anwendungen > 1)
  └── [App n] ...
```

**1:N-Loesung:** Wenn ein Projekt mehrere Anwendungen betrifft (`impact_anwendungen` Array), wird pro App ein eigener Pipeline-Container unter dem Root-Task erstellt.

---

## Status-Machine

### Bottom-Up Status (computed, read-only)

`geplant`, `in_bearbeitung`, `umgesetzt` werden **aus den Kinder-Statusen abgeleitet** — niemand darf diese manuell setzen:

| Bedingung | Projekt-Status |
|-----------|---------------|
| Alle Kinder `umgesetzt` | `umgesetzt` |
| Mind. ein Kind `in_bearbeitung` | `in_bearbeitung` |
| Alle Kinder `geplant` | `geplant` |

### Top-Down Status (override, nur Projektleiter)

`pausiert` und `canceled` werden **manuell vom Projektleiter** gesetzt und ueberschreiben den Bottom-Up-Status:

| Status | Bedeutung | Wer setzt |
|--------|-----------|------------|
| `pausiert` | Projekt ruhert | Projektleiter |
| `canceled` | Projekt abgebrochen | Projektleiter |

**Kein Sync-Konflikt:** Bottom-Up ist read-only, Top-Down ist override. `pausiert`/`canceled` frieren die Kinder ein (werden auch pausiert/canceled).

---

## Sichtbarkeit

| View | Wie | Was |
|------|-----|-----|
| **Kanban-Board** | Parent-Task mit allen Kinder (Governance + Pipeline) | Vollstaendiger Projekt-Fortschritt |
| **Inventory** | EAM-Knoten Typ `Projekt` | Projektdemand, -status, -leiter, Felder |

Beide Sichten zeigen das gleiche Projekt aus unterschiedlichen Perspektiven.

---

## Projekt-Felder

### Pflichtfelder

| Feld | Typ | Beschreibung |
|------|-----|-------------|
| `id` | TEXT, auto | `IPD-JJJJ-NNN` (Mensch) / UUID (DB) |
| `titel` | TEXT | Kurze Zusammenfassung |
| `beschreibung` | TEXT | Detaillierte Beschreibung |
| `status` | ENUM | `geplant` / `in_bearbeitung` / `umgesetzt` / `pausiert` / `canceled` |
| `author` | UUID | Wer hat die Anforderung gestellt |
| `projektleiter` | UUID | Wer ist verantwortlich |
| `datum_einrichtung` | TIMESTAMP | Wann eingereicht (auto) |
| `wunschdatum_umsetzung` | DATE | Bis wann umsetzen |
| `prioritaet` | ENUM | `hoch` / `medium` / `niedrig` |
| `kanban_task_id` | UUID | Root-Task im Kanban |

### Compliance/AI-Felder

| Feld | Typ | Beschreibung |
|------|-----|-------------|
| `dsgvo_relevant` | BOOLEAN | Triggert Compliance Pre-Check |
| `ai_relevant` | BOOLEAN | Triggert AI-Act-Triage |
| `ai_act_risikoklasse` | ENUM | Auto aus Triage |

### Architektur-Felder

| Feld | Typ | Beschreibung |
|------|-----|-------------|
| `impact_anwendungen` | UUID[] | Betroffene Apps (1:N → mehrere Pipelines) |
| `neue_anwendung` | BOOLEAN | Neue App oder bestehende erweitern? |
| `zielarchitektur` | UUID[] | Soll-Zustand |
| `hld_referenz` | UUID | High Level Design |
| `adr_referenz` | UUID | Architektur-Decision-Record |

### Tracking-Felder

| Feld | Typ | Beschreibung |
|------|-----|-------------|
| `fortsschritt` | INTEGER (%) | 0-100 (computed aus Kinder) |
| `datum_umsetzung` | TIMESTAMP | Auto bei Status=umgesetzt |
| `status_mode` | ENUM | `computed` (bottom-up) / `overridden` (top-down pausiert/canceled) |

### Optional

| Feld | Typ | Beschreibung |
|------|-----|-------------|
| `kostenschaetzung` | TEXT | Geschaetzte Kosten |
| `ressourcen` | JSONB | Welche Rollen noetig |
| `notizen` | TEXT | Freitext |

---

## Regeln

1. **HLD-Pflicht:** Kein HLD, keine Umsetzung.
2. **Governance-Tasks auto:** Impact, HLD, Compliance, AI-Act, Board werden als Kanban-Kinder automatisch erstellt.
3. **DSGVO + AI auto:** `dsgvo_relevant=true` → Compliance Pre-Check Task. `ai_relevant=true` → AI-Act-Triage Task.
4. **Status bottom-up:** `geplant/in_bearbeitung/umgesetzt` = computed, read-only.
5. **Status top-down:** `pausiert/canceled` = override durch Projektleiter.
6. **1:N-Pipelines:** Pro betroffener Anwendung ein eigener Pipeline-Container.
7. **Change-Management-Loop:** Anforderungen geaendert → Loop zu Zielarchitektur + HLD.

---

## Ablauf

```
1. IT-PROJEKTDEMAND
   ↓
2. PROJEKT ERSTELLEN (im Inventory) + Root-Task
   → Governance-Kinder auto: Impact, HLD, [Compliance], [AI-Act], [Board]
   ↓
3. Governance-Gates gruen?
   ↓ NEIN → Loop zurueck zu HLD/Board
   ↓ JA
4. UMSETZUNG — pro App: v009-Pipeline-Tasks an Root-Task
   ↓
5. PROJEKT-FORTSCHRITt (computed aus allen Kinder)
   ↓
   Anforderungen geaendert? → Loop zu Schritt 3
```

---

## Siehe auch

- [Software-Reifegradmodell](/software-reifegradmodell) — 7-Stufiges Reifegrad
- [KI-Reifegradmodell](/konzepte/ki-reifegradmodell) — Organisatorisches Pendant
- [Secure by Design](/secure-by-design) — Compliance-Säulen
- [v009 Konzept](/v009-konzept) — Pipeline-Architektur
