# Secure by Design: Implementierungs-Vorschlag für das AI Studio

**Version:** 1.0 (28.11.2026)
**Status:** Vorschlag zur Diskussion
**Bezug:** v009 Konzept (Layer 0, AD-v009-01), V003 Website-Story

---

## 1. Das Problem: "Vibe Coding" ist unsicher

Wenn ein Entwickler heute mit ChatGPT oder Copilot eine Anwendung baut, entstehen Sicherheitslücken nicht durch Bösartigkeit, sondern durch **Ignoranz der Architektur**:

- Geschäftsregeln stehen in Text-Prompts (halluzinationsanfällig, nicht verifizierbar)
- PII-Felder (Name, E-Mail, Gesundheitsdaten) liegen unverschlüsselt in der Datenbank
- Kein Audit-Trail: Niemand weiß nachträglich, welche KI-Entscheidung zu welchem Code geführt hat
- Keine Freigabe: KI-Generierter Code geht direkt in Produktion
- Keine DSGVO/EU-AI-Act-Prüfung: Compliance wird "irgendwann nachgeholt"

**Julyve AI Studio löst das** — nicht mit einem nachträglichen Audit, sondern **architektonisch, im generierten Code selbst**.

---

## 2. Die 5 Säulen von "Secure by Design"

### Säule 1: Layer 0 Compliance DNA (im Code, nicht im Wiki)

**Prinzip:** Sicherheit ist keine Dokumentation, sondern ausführbarer Code.

**Umsetzung:** Jede generierte Anwendung erhält automatisch einen **Compliance-Ring**, der beim Kompilieren aktiv wird — nicht als Kommentar, sondern als ausführbarer Code:

```python
# Automatisch generiert — Layer 0 Compliance DNA
from julyve_compliance import pii_encrypt, consent_check, audit_log, ai_act_metadata

class UserSchema(BaseModel):
    name: str                    # ← public
    email: str = Field(..., pii=True)          # ← AES-256-GCM auto
    health_data: str = Field(..., pii=True, 
        special_category=True, 
        auto_delete_days=30)  # ← DSGVO Art. 9
    api_key: str = Field(..., secret=True)    # ← [REDACTED_SECRET]
```

**Was passiert automatisch:**
- `pii=True` → AES-256-GCM-Feldverschlüsselung beim Schreiben
- `special_category=True` → DSGVO Art. 9 + auto-delete Timer
- `secret=True` → `[REDACTED_SECRET]` im Logging, nie im Plaintext
- `consent_check` → Automatische Consent-Prüfung vor jedem Lesezugriff
- `audit_log` → WORM-Audit-Eintrag bei jeder Mutation

**UI im AI Studio:** Wenn der Nutzer im Chat ein Datenmodell beschreibt (z.B. "User hat Name, E-Mail und Gesundheitsdaten"), zeigt das AI Studio automatisch:

```
┌─────────────────────────────────────────────────┐
│ ⚠️  Compliance Pre-Check                          │
├─────────────────────────────────────────────────┤
│ Feld           │ Klassifizierung   │ Layer 0 Maßnahme   │
├─────────────────────────────────────────────────┤
│ name           │ public             │ —                  │
│ email          │ personal (PII)    │ AES-256-GCM        │
│ health_data     │ special_category  │ Art.9 + 30d Delete │
│ api_key        │ secret             │ REDACTED_SECRET   │
└─────────────────────────────────────────────────┘
✅ DSGVO-konform │ ✅ EU AI Act │ ✅ ISO 27001 │ ✅ SOC2
```

---

### Säule 2: $2^n$-Entscheidungstabellen (0 LLM-Tokens)

**Prinzip:** Geschäftsregeln werden **mathematisch** verifiziert — nicht von einem LLM "behauptet".

**Umsetzung:** Der Nutzer beschreibt Geschäftsregeln im AI Studio als Entscheidungstabelle (visuell, nicht als Text):

```
┌──────────────────────────────────────────────────┐
│ Entscheidungstabelle: MwSt-Berechnung             │
├──────────────────────────────────────────────────┤
│ Bedingung A │ Bedingung B │ Bedingun C │ → Aktion     │
├──────────────────────────────────────────────────┤
│ true       │ true       │ true       │ 19%           │
│ true       │ true       │ false      │ 7%            │
│ true       │ false      │ *          │ 0% (steuerfrei) │
│ false      │ *          │ *          │ ERROR         │
└──────────────────────────────────────────────────┘
$2^3 = 8 Kombinationen │ 4 relevant │ 0 LLM-Tokens
✅ ET_VALIDATED (4/4) │ Pytest auto-generiert
```

**Was passiert:**
- `et_validator.py` prüft in <5 ms: Alle $2^n$ Kombinationen vollständig? Widerspruchsfrei? Redundant?
- Bei `ET_VALIDATED`: Code-Generierung startet + 1 Pytest pro Regelspalte
- Bei Fehler: Rote Markierung, keine Code-Generierung, Fehlermeldung mit exakter Angabe welche Kombination fehlt

**UI im AI Studio:** Entscheidungstabellen-Editor als visuelle Tabelle (nicht als Chat-Prompt). Validierung als grüner/roter Badge.

---

### Säule 3: Human-in-the-Loop Approval Gate

**Prinzip:** "Agent prepares, Human decides." Keine KI-Entscheidung in Produktion ohne menschliche Freigabe.

**Umsetzung:** 4-Augen-Prinzip vor jedem Produktiv-Rollout:

```
┌──────────────────────────────────────────────────┐
│ 🛑  Approval Gate — Deployment "LagerApp v1.2"    │
├──────────────────────────────────────────────────┤
│                                                      │
│  Agent hat vorbereitet:                              │
│  ✅ Code-Generierung abgeschlossen              │
│  ✅ $2^n$-Validierung: 6/6 Regeln ET_VALIDATED   │
│  ✅ Layer 0: PII-Verschlüsselung aktiv       │
│  ✅ Pytests: 47/47 grün                          │
│  ✅ CycloneDX-SBOM generiert                     │
│  ✅ EU-AI-Act-Triage: Keine Hochrisiko-Features │
│                                                      │
│  ⏳  Wartet auf Ihre Freigabe...                   │
│                                                      │
│  [Freigeben]  [ Ablehnen]  [Dry-Run ansehen]    │
└──────────────────────────────────────────────────┘
```

**Was passiert:**
- KI-Agent bereitet alles vor (`POST /_agent/deploy/prepare`)
- Mensch sieht: Was wird deployed? Compliance-Status? Tests? SBOM?
- Mensch freigt per MFA-Token frei (`POST /_agent/deploy/approve`)
- Ohne Freigabe: Keine Deployment, keine Ausnahme
- Bei Health-Check-Fehler nach Deployment: Auto-Rollback

**UI im AI Studio:** Approval Gate als zwingender Step in der Kanban-Pipeline. Kein "Skip" möglich.

---

### Säule 4: Auditierbarkeit & Lückenloses Logging

**Prinzip:** Jede KI-Entscheidung ist nachträglich nachvollziehbar — nicht als "Blackbox".

**Umsetzung:** Jede generierte Anwendung exposes automatisch `/_agent/self`:

```json
{
  "app": "LagerApp",
  "version": "1.2",
  "compliance": {
    "pii_fields": ["email", "health_data"],
    "encrypted": true,
    "consent_checks": true,
    "ai_act_category": "limited_risk",
    "sbom": "CycloneDX-2026-11-28-..."
  },
  "decision_tables": ["MwSt", "Lagerort"],
  "validated": true,
  "layers": {
    "layer0": "ACTIVE",
    "layer1": "/_agent/self",
    "layer2": "ODDS ready",
    "layer3": "telemetry active"
  }
}
```

**Was passiert:**
- Jede App gibt maschinenlesbar Auskunft über ihren Compliance-Status
- Dry-Run (`?dry_run=true`): Simuliert Änderungen ohne echten Datenbank-Zugriff
- Audit-Log: Wer hat was wann freigegeben? Welche $2^n$-Regel war basis?
- CycloneDX-SBOM: Welche Bibliotheken, welche Versionen?

**UI im AI Studio:** Audit-Tab in der Applikations-Ansicht. Zeitstrahl aller Entscheidungen, Freigaben und Deployments.

---

### Säule 5: Isolierte RE-Sandbox & PII-Scrubber

**Prinzip:** Alte Binaries werden nie direkt ins LLM geladen. PII verlässt nie unverschlüsselt die Infrastruktur.

**Umsetzung:**
- Reverse Engineering läuft in `julyve-re-sandbox` Container (`--network=none`, `--read-only`, `--cap-drop=ALL`)
- Nach 180s: Container wird restlos zerstört
- `julyve_pii` (Rust): Pseudonymisiert Klarnamen, E-Mails, Secrets **bevor** ein Token an ein externes LLM geht
- Sovereign AI Gateway: EU-Only per Default, China-Endpunkte hart gesperrt

**UI im AI Studio:** Wenn ein Nutzer ein Binary hochlädt, zeigt das AI Studio:
```
┌──────────────────────────────────────────────────┐
│ 🔒 Quarantäne-Container aktiv                          │
│   Artifact: lager_alt.accdb (23 Tabellen, 3 Formulare)  │
│   Network: none │ Lifetime: 180s │ Status: extrahiere...  │
│                                                      │
│   ✅ Schritt 1: Sandbox-Extraktion                   │
│   ✅ Schritt 1.5: Konsolidierung → Gesamtkonzept  │
│   ⏳ Schritt 2: Neubau als Clean Architecture    │
└──────────────────────────────────────────────────┘
```

---

## 3. UI-Integration im AI Studio

### 3.1 Security-Dashboard (neue Tab in der Applikations-Ansicht)

```
┌──────────────────────────────────────────────────┐
│ 🛡️  Security & Compliance                         │
├──────────────────────────────────────────────────┤
│                                                      │
│  Layer 0: Compliance DNA        ✅ ACTIVE       │
│  PII-Verschlüsselung:          3 Felder (AES-256) │
│  Consent-Checks:                aktiv              │
│  Auto-Delete:                   30 Tage            │
│  EU-AI-Act:                      limited_risk     │
│                                                      │
│  $2^n$-Validierung:               6/6 ET_VALIDATED │
│  Entscheidungstabellen:            2 (MwSt, Lagerort) │
│  Pytests:                        47/47 grün    │
│                                                      │
│  Human Approval Gate:              wartet auf Freigabe │
│  CycloneDX-SBOM:                   generiert       │
│  Audit-Log:                       23 Einträge       │
│                                                      │
│  [Details ansehen]  [Dry-Run]  [Freigeben]    │
└──────────────────────────────────────────────────┘
```

### 3.2 Compliance-Pre-Check im Chat

Wenn ein Nutzer im Chat eine App beschreibt, zeigt das AI Studio **vor** der Code-Generierung einen Compliance-Pre-Check:

```
User: "Baue eine Lager-App mit Artikeln, Lieferanten und Bestellungen"

AI Studio: 
⚠️ Compliance Pre-Check:
  → Artikeln: public (12 Felder)
  → Lieferanten: personal (8 Felder) → AES-256-GCM auto
  → Bestellungen: personal + special_category (15 Felder) → Art.9 + Consent + 30d Delete
  → API-Key für Payment: secret → [REDACTED_SECRET]
  
  Layer 0 wird automatisch: ✅ DSGVO │ ✅ EU AI Act │ ✅ ISO 27001
  
Weiter mit Code-Generierung? [Ja]  [Erst ansehen]
```

### 3.3 Security-Ring in der Architektur-Ansicht

Die generierte Anwendung wird visuell als **4-facher Schutzring** dargestellt (das `AgentNativeLayerDiagram`:

```
         ┌─────────────────────┐
         │  LAYER 3        │  /_agent/state (Live-Telemetrie)
         ├─────────────────────┤
         │  LAYER 2        │  ODDS Deploy (Universal-Stecker)
         ├─────────────────────┤
         │  LAYER 1        │  /_agent/self (Diagnosestecker)
         ├─────────────────────┤
         │  LAYER 0        │  Compliance DNA (DSGVO+EU AI Act)
         ├─────────────────────┤
         │  ╔═══════════════╗   │
         │  ║  Interface  ║   │  Ports & Adapters
         │  ║───────────║   │
         │  ║  Domain    ║   │  Geschäftslogik (Zero I/O)
         │  ║───────────║   │
         │  ║  Infra      ║   │  DB, UI, Crypto
         │  ╚═══════════════╝   │
         └─────────────────────┘
```

---

## 4. Implementierungs-Phasen

### Phase 1 (MVP — Test-Container)
- [ ] `et_validator.py` im Test-Container deployen (bereits vorhanden)
- [ ] Compliance Pre-Check im Chat (UI-Komponente)
- [ ] $2^n$-Validierung als Badge in der UI
- [ ] Audit-Log (Basic: JSON-File, später PostgreSQL)

### Phase 2 (Vollständig — Test+Prod)
- [ ] Layer 0 Code-Generierung (PII-Encryption, Consent, Audit-Log im generierten Code)
- [ ] Human Approval Gate (MFA-signiert, Kanban-Pipeline)
- [ ] `/_agent/self` Endpoint in generierten Apps
- [ ] CycloneDX-SBOM auto-Generierung
- [ ] EU-AI-Act-Triage-Wizard

### Phase 3 (Enterprise — später)
- [ ] `julyve_pii` Rust-Scrubber im Sidecar
- [ ] RE-Sandbox-Container (`julyve-re-sandbox`)
- [ ] Sovereign AI Gateway (EU-Only, BYOK)
- [ ] ISO 27001/SOC2 auto-Compliance-Reports

---

## 5. Abgrenzung: Was "Secure by Design" NICHT ist

- ❌ Kein "Security-Scanner" der nachträglich Code durchsucht
- ❌ Kein "Compliance-Wiki" das niemand liest
- ❌ Kein manuelles PII-Marking (passiert automatisch via Field-Metadata)
- ❌ Kein "Auto-Approve" (Human Gate ist zwingend)
- ❌ Keine "Security-Notes" im Code (Sicherheit ist ausführbarer Code, nicht Kommentare)

**Das Prinzip:** Sicherheit wird **beim Generieren** eingebaut, nicht **nachträglich** geprüft. Wie bei einem Auto: Die Bremsen werden beim Bau eingebaut, nicht nachträglich vom TÜV bemängelt.
