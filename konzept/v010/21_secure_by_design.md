# Secure by Design: Komplett-Konzept für das Julyve AI Studio

> **v010:** Kapitel 20 — unverändert aus v009 übernommen (vorher ohne Nummer `secure_by_design_konzept.md`).

**Version:** 1.1 (28.11.2026)
**Status:** Final — validiert durch Gemini 4 Argon
**Bezug:** v009 Konzept (Layer 0, AD-v009-01), V003 Website-Story, Diskussion Julian ↔ Hermes ↔ Gemini

---

## 1. Problemstellung

Wenn ein Entwickler heute mit ChatGPT oder Copilot eine Anwendung baut, entstehen Sicherheitslücken nicht durch Bösartigkeit, sondern durch architektonische Ignoranz:

- Geschäftsregeln stehen in Text-Prompts (halluzinationsanfällig, nicht verifizierbar)
- PII-Felder (Name, E-Mail, Gesundheitsdaten) liegen unverschlüsselt in der Datenbank
- Kein Audit-Trail: Niemand weiß nachträglich, welche KI-Entscheidung zu welchem Code führte
- Keine Freigabe: KI-Generierter Code geht direkt in Produktion
- Keine DSGVO/EU-AI-Act-Prüfung: Compliance wird "irgendwann nachgeholt"

**Julyve AI Studio löst das** — nicht mit einem nachträglichen Audit, sondern architektonisch, im generierten Code selbst. Sicherheit wird beim Generieren eingebaut, nicht nachträglich geprüft. Wie bei einem Auto: Die Bremsen werden beim Bau eingebaut, nicht nachträglich vom TÜV bemängelt.

---

## 2. Die 7 Säulen von "Secure by Design"

### Säule 1: Layer 0 Compliance DNA (im Code, nicht im Wiki)

**Prinzip:** Sicherheit ist keine Dokumentation, sondern ausführbarer Code.

Jede generierte Anwendung erhält automatisch einen Compliance-Ring, der beim Kompilieren aktiv wird — nicht als Kommentar, sondern als ausführbarer Code. Die Compliance-Logik liegt dabei in der **Infrastruktur-Schicht** (SQLAlchemy Event Listeners, FastAPI Middleware), nicht im Domain-Model — die Annotationen sind reine Metadaten.

```python
# Automatisch generiert — Layer 0 Compliance DNA
from julyve_compliance import pii_encrypt, blind_index, consent_check, audit_log, ai_act_metadata

class UserSchema(BaseModel):
    name: str                                # ← public
    email: str = Field(..., pii=True)        # ← AES-256-GCM + Blind Index
    health_data: str = Field(..., pii=True,
        special_category=True,               # ← DSGVO Art. 9: ausdrückliche Einwilligung
        retention_policy="10y")              # ← Aufbewahrungsfrist (entkoppelt von Art. 9)
    api_key: str = Field(..., secret=True)   # ← [REDACTED_SECRET]
```

Automatische Maßnahmen:
- `pii=True` → **Zwei DB-Spalten**: `email_encrypted` (AES-256-GCM, nicht deterministisch) + `email_bidx` (HMAC-SHA256 Blind Index für `WHERE`-Suche). Ermöglicht `WHERE email_bidx = hash(input)` ohne Klartext-Speicherung.
- `special_category=True` → DSGVO Art. 9: Ausdrückliche Einwilligung + erhöhte TOMs. `retention_policy` ist separat konfigurierbar (z.B. `"10y"` für medizinische Daten, `"30d"` für transient). **Nicht automatisch 30 Tage Löschung** — das widerspräche gesetzlichen Aufbewahrungsfristen.
- `secret=True` → `[REDACTED_SECRET]` im Logging, nie im Plaintext
- `consent_check` → Automatische Consent-Prüfung vor jedem Lesezugriff
- `audit_log` → WORM-Audit-Eintrag bei jeder Mutation — **nur pseudonymisiert**: `user_id: 98123`, nie Klarnamen
- **Crypto-Shredding**: Jedem User (Data Subject) wird ein eigener Data Encryption Key (DEK) zugewiesen. Bei DSGVO Art. 17 Löschungsantrag wird der Key gelöscht → alle Daten in DB, Backups und WORM-Log sofort unlesbar, ohne das WORM-Log verändern zu müssen.

**Key Management (KMS):**
- Encryption Keys liegen nicht im Application Environment, sondern in einem KMS (Key Management Service)
- Für KMU: Julyve verwaltet ein integriertes KMS (Container-basiert, HashiCorp Vault lightweight)
- Für Enterprise: BYOK (Bring Your Own Key) mit externem Vault/KMS
- Key Rotation: Automatisch alle 90 Tage, ohne Downtime (Re-Encryption im Hintergrund)

**UI im AI Studio — Compliance Pre-Check im Chat:**

Wenn ein Nutzer im Chat eine App beschreibt, zeigt das AI Studio vor der Code-Generierung einen Compliance Pre-Check:

```
┌─────────────────────────────────────────────────┐
│ ⚠️  Compliance Pre-Check                          │
├─────────────────────────────────────────────────┤
│ Feld           │ Klassifizierung   │ Layer 0 Maßnahme           │
├─────────────────────────────────────────────────┤
│ name           │ public             │ —                          │
│ email          │ personal (PII)    │ AES-256-GCM + Blind Index  │
│ health_data    │ special_category  │ Art.9 + Consent + 10y Ret. │
│ api_key        │ secret             │ REDACTED_SECRET            │
└─────────────────────────────────────────────────┘
✅ DSGVO Tech-Controls aktiv │ ✅ EU AI Act getriaget │ ✅ ISO 27001
```

> **Wichtiger Hinweis:** Julyve zeigt "DSGVO Tech-Controls aktiv", nie "DSGVO-konform". Ein Tool kann nur technische Kontrollen garantieren, nicht die organisatorischen Prozesse beim Kunden. "DSGVO-konform" wäre eine Haftungsaussage die Julyve nicht übernehmen kann.

---

### Säule 2: $2^n$-Entscheidungstabellen (0 LLM-Tokens für Verifikation)

**Prinzip:** Geschäftsregeln werden mathematisch verifiziert — nicht von einem LLM "behauptet".

**Workflow:** Prompt → LLM generiert Tabellen-Entwurf → `et_validator.py` prüft auf Lücken → UI zeigt fehlende Kombinationen → Mensch korrigiert nur Lücken → Deterministische Code-Generierung.

Der LLM-Assistent erstellt den ersten Entwurf der Entscheidungstabelle aus dem natürlichsprachlichen Prompt. Der Mensch muss nur noch die Lücken füllen und freigeben. Die mathematische Verifikation bleibt deterministisch (0 LLM-Tokens).

```
┌──────────────────────────────────────────────────┐
│ Entscheidungstabelle: MwSt-Berechnung             │
├──────────────────────────────────────────────────┤
│ Bedingung A │ Bedingung B │ Bedingung C │ → Aktion     │
├──────────────────────────────────────────────────┤
│ true       │ true       │ true       │ 19%           │
│ true       │ true       │ false      │ 7%            │
│ true       │ false      │ *          │ 0% (steuerfrei) │
│ false      │ *          │ *          │ ERROR         │
└──────────────────────────────────────────────────┘
$2^3 = 8 Kombinationen │ 4 relevant │ 0 LLM-Tokens (Verifikation)
✅ ET_VALIDATED (4/4) │ Pytest auto-generiert
```

- `et_validator.py` prüft in <5 ms: Alle $2^n$ Kombinationen vollständig? Widerspruchsfrei? Redundant?
- Bei `ET_VALIDATED`: Code-Generierung startet + 1 Pytest pro Regelspalte
- Bei Fehler: Rote Markierung, keine Code-Generierung, Fehlermeldung mit exakter Angabe welche Kombination fehlt
- **Skalierung:** Bei vielen Bedingungen (z.B. 7 = 128 Zeilen) hilft der LLM-Assistent beim Ausfüllen. Die Verifikation bleibt deterministisch.

---

### Säule 3: Human-in-the-Loop Approval Gate

**Prinzip:** "Agent prepares, Human decides." Keine KI-Entscheidung in Produktion ohne menschliche Freigabe.

```
┌──────────────────────────────────────────────────┐
│ 🛑  Approval Gate — Deployment "LagerApp v1.2"    │
├──────────────────────────────────────────────────┤
│                                                      │
│  Agent hat vorbereitet:                              │
│  ✅ Code-Generierung abgeschlossen              │
│  ✅ $2^n$-Validierung: 6/6 Regeln ET_VALIDATED   │
│  ✅ Layer 0: PII-Verschlüsselung + Blind Index  │
│  ✅ Pytests: 47/47 grün                          │
│  ✅ CycloneDX-SBOM generiert                     │
│  ✅ EU-AI-Act-Triage: Use Case = limited_risk   │
│  ✅ Code-Inspektion: Semgrep + Bandit clean    │
│  ✅ AuthN/AuthZ: Row-Level Security aktiv       │
│                                                      │
│  ⏳  Wartet auf Ihre Freigabe...                   │
│                                                      │
│  [Freigeben]  [Ablehnen]  [Dry-Run ansehen]    │
└──────────────────────────────────────────────────┘
```

- KI-Agent bereitet alles vor (`POST /_agent/deploy/prepare`)
- Mensch sieht: Was wird deployed? Compliance-Status? Tests? SBOM? Code-Inspektion?
- Mensch freigt per MFA-Token frei (`POST /_agent/deploy/approve`)
- Ohne Freigabe: Keine Deployment, keine Ausnahme
- Bei Health-Check-Fehler nach Deployment: Auto-Rollback

---

### Säule 4: Auditierbarkeit & Lückenloses Logging

**Prinzip:** Jede KI-Entscheidung ist nachträglich nachvollziehbar — nicht als "Blackbox".

Jede generierte Anwendung exposes automatisch `/_agent/self`:

```json
{
  "app": "LagerApp",
  "version": "1.2",
  "compliance": {
    "pii_fields": ["email", "health_data"],
    "encrypted": true,
    "blind_index": true,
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

**Sicherheit des `/_agent/self` Endpoints:**
- Der Endpoint exponiert Compliance-Status und SBOM — für Angreifer ein Reconnaissance-Ziel
- **Zwingend mTLS-authentifiziert**: Nur der Julyve Control-Plane-Agent kann zugreifen
- **Nie public erreichbar**: Kein Zugriff ohne Client-Zertifikat
- Bei versehentlicher Exposition: Keine Secrets im Response, nur Metadaten

- Dry-Run (`?dry_run=true`): Simuliert Änderungen ohne echten Datenbank-Zugriff
- Audit-Log: Wer hat was wann freigegeben? Welche $2^n$-Regel war Basis? **Nur pseudonymisierte User-IDs, nie Klarnamen**
- CycloneDX-SBOM: Welche Bibliotheken, welche Versionen?

---

### Säule 5: Code-Inspektion (AST-basiert, deterministisch)

**Prinzip:** Generierter Code wird automatisch statisch analysiert — als Verifikation der bereits injizierten Compliance DNA, nicht als alleinige Sicherheitsmaßnahme.

**Ebene 1: Deterministische AST-Analyse (instant, 0 LLM-Tokens)**
- **Semgrep** (github.com/semgrep/semgrep) — 30+ Sprachen, YAML-Rules, open source. Findet: SQL-Injection, hardcoded Secrets, unsafe eval, fehlende PII-Verschlüsselung
- **Bandit** (github.com/PyCQA/bandit) — Python-spezifisch, ~90 Plugins, AST-basiert. Findet LLM-Antipatterns: `eval()`, `pickle.load()`, weak crypto, SQL-Strings
- **Ruff** — Rust-basiert, 10-100x schneller als Bandit, portiert Bandit S-Rules
- Läuft als Pre-Commit Hook + CI Step in <5 Sekunden. Deterministisch, keine Hallucinations.

**Ebene 2: AI-spezifische Risikoanalyse (LLM-basiert, Post-Generation)**
- Eigene LLM-basierte Analyse auf AI-spezifische Risiken: Prompt Injection (XPIA), Sensitive Info Disclosure, Excessive Agency
- Läuft lokal im AI Studio (keine Cloud-Abhängigkeit, nutzt ollama-cloud)
- Generiert Advisory-Report mit Autofix-Vorschlägen
- **GitHub Advanced Security (GHAS) Integration nur als Phase 3 Enterprise-Option** — GHAS ist mit ~49$/Committer/Monat zu teuer für KMU. Open-Source-Stack (Semgrep + Bandit + eigenes LLM-Review) als Standard.

**Ebene 3: Compliance Floor Linter (v009 Eigenentwicklung)**
- AST-Policy-Check der verifiziert dass Layer 0 DNA vorhanden ist
- Prüft: Ist `pii=True` auf allen PII-Feldern? Sind Consent-Checks da? Audit-Log importiert? Blind Index vorhanden?
- Blockt Deployment wenn Compliance Floor fehlt — kein Override möglich

**Pipeline-Integration:**

```
Code-Generierung abgeschlossen
        ↓
[1] Semgrep + Bandit (AST-Lint)     ← deterministisch, <5s
        ↓ Pass
[2] AI-Risiko-Scan (lokal, LLM)     ← Prompt Injection, Excessive Agency
        ↓ Pass
[3] Compliance Floor Linter          ← Layer 0 DNA vorhanden?
        ↓ Pass
[4] Human Approval Gate              ← Mensch freigt frei
        ↓
    Deployment
```

### Internal CA: Lightweight PKI für mTLS-Zertifikate

Die mTLS-Bausteine (Säule 4 `/_agent/self`, `netz_mtls`, `a2a_mtls`) brauchen ausstellbare Zertifikate. Julyve betreibt dafür eine **Lightweight Internal CA** — bewusst keine Enterprise-PKI:

- **Python-basiert:** Zertifikatserstellung über die `cryptography`-Library, integriert im generierten Compliance-Stack — kein Microsoft ADCS, keine Vault PKI Engine
- **CA-Key im KMS:** Das CA-Keypair liegt verschlüsselt beim integrierten KMS (Envelope Encryption), nicht los im Application-Filesystem
- **365-Tage-Rotation:** Zertifikate rotieren standardmäßig jährlich (Baustein `netz_cert_rotation`); der CA-Key folgt dem bestehenden KMS-Rotations-Workflow
- **Keine CRL/OCSP:** Sperrung über ein revoked-Flag im KMS (Lookup nach Seriennummer) — der Infrastruktur-Aufwand einer CRL/OCSP-Kette lohnt bei internen Service-to-Service-Verbindungen nicht; Prüfung auf Signatur + Ablaufdatum genügt
- **Self-signed ausgeschlossen:** `netz_ca_required` schreibt vor, dass mTLS-Zertifikate CA-signiert sind — ein generiertes App hat keinen legitimierten Weg, ein Self-Signed-Zertifikat einzusetzen

---

### Säule 6: AuthN/AuthZ & Row-Level Security

**Prinzip:** Innerhalb der generierten App darf Nutzer A nicht die Daten von Nutzer B sehen (BOLA-Schutz, OWASP API Top 1).

- Layer 0 generiert automatisch **Row-Level Security (RLS)** Policies für PostgreSQL
- Mandantentrennung: `WHERE tenant_id = current_user.tenant_id` wird automatisch injiziert
- Object-Level Authorization: Jede DB-Query wird automatisch mit Owner-Check versehen
- Keine manuelle Implementierung nötig — die Field-Metadata `tenant=True` reicht

```python
class OrderSchema(BaseModel):
    id: str
    tenant_id: str = Field(..., tenant=True)  # ← RLS auto
    customer: str = Field(..., pii=True)
    total: float
# Generiert: PostgreSQL RLS Policy + SQLAlchemy Query Filter
```

---

### Säule 7: Schema-Evolution & Data Migration

**Prinzip:** Wenn Compliance-Regeln nachträglich geändert werden, müssen bestehende Daten migriert werden — ohne Crashes.

Szenario: Eine bestehende App mit 10.000 Datensätzen. Ein Feld wird nachträglich als `pii=True` eingestuft. Die 10.000 Zeilen sind noch unverschlüsselt → Decryption-Error beim Lesen.

**Lösung: Data-Migration-Agent**
- Wenn `Compliance-Check → [App aktualisieren]` geklickt wird, generiert das AI Studio einen Migrations-Plan:
  1. Neue verschlüsselte Spalten hinzufügen (`email_encrypted`, `email_bidx`)
  2. Hintergrund-Job: Re-Encrypt aller bestehenden Zeilen in Batches (1000/Batch)
  3. Progress-Bar: "Migriere 10.000 Datensätze... 45% complete"
  4. Nach Abschluss: Alte Klartext-Spalte droppen
  5. Audit-Log: "Migration completed by Julian, 28.11.2026 14:32"
- Dry-Run zeigt vorher: "10.000 Datensätze werden migriert, geschätzt 12 Minuten"
- Bei Fehler: Auto-Rollback auf pre-migration state

---

## 3. Compliance-Konfiguration: 3-Tier-Modell

### Prinzip

Nicht alle Unternehmen haben die gleichen Compliance-Anforderungen. Ein Logistik-Unternehmen braucht andere Regeln als ein Pharma-Hersteller. Aber gesetzliche Mindeststandards sind nicht verhandelbar.

### Die 3 Tiers

```
┌──────────────────────────────────────────────────┐
│  TIER 3: Company Custom (nur additiv)              │
│  Baustein-System: [Netzwerk] → [Erzwinge mTLS]    │
│  Kein Freitext → deterministisch prüfbar         │
│  → User kann hinzufügen, NICHT entfernen         │
├──────────────────────────────────────────────────┤
│  TIER 2: Industry Preset (überlagerbar)            │
│  Pharma → GDP, 21 CFR Part 11                     │
│  Finanzen → SOX, BaFin, KRITIS                    │
│  Logistik → nur DSGVO + ISO 27001 Basis          │
│  → User wählt Preset, kann anpassen             │
├──────────────────────────────────────────────────┤
│  TIER 1: Legal Floor (UN-ÜBERSCHREIBBAR)           │
│  DSGVO, EU AI Act, ISO 27001 Basis              │
│  → Fest von Julyve, immer aktiv, kein Override  │
└──────────────────────────────────────────────────┘
```

**Regel: Strictness wins, nie laxness.**
- Tier 1 kann niemand ändern — gesetzlich zwingend
- Tier 2 ist ein Preset-Wähler — der Owner wählt eine Branche
- Tier 3 ist das was der Owner editieren kann — aber nur additions, keine removals von Tier 1/2

### Tier 3: Baustein-System (kein Freitext)

Tier 3 Rules werden **nicht als Freitext** eingegeben, sondern als strukturierte Policy-Bausteine ausgewählt. Nur so lässt sich über den AST-Linter deterministisch prüfen, ob eine generierte App die Company Rules erfüllt.

```
[Regel hinzufügen]
  ├── 🌐 Netzwerk
  │    ├── Erzwinge mTLS für alle API-Verbindungen
  │    ├── mTLS-Zertifikate müssen CA-signiert sein (netz_ca_required)
  │    ├── Zertifikats-Rotation: 365 Tage (netz_cert_rotation)
  │    ├── A2A-Verbindungen müssen mTLS nutzen (a2a_mtls)
  │    ├── Verbiete externe HTTP-Calls (nur HTTPS)
  │    └── Erlaube nur Whitelist-Domains
  ├── 🗄️ Datenbank
  │    ├── Erlaube nur: On-Prem PostgreSQL
  │    ├── Verbiete Cloud-DBs
  │    └── Erzwinge Connection-Pooling
  ├── 📝 Logging
  │    ├── WORM-Logging für Finanz-Apps
  │    ├── Pseudonymisierung für alle Logs
  │    └── 7-Jahre Aufbewahrung
  └── 🔐 Verschlüsselung
       ├── Erzwinge Key-Rotation < 90 Tage
       ├── BYOK (eigener KMS)
       └── Verbiete Shared-Keys
```

Jeder Baustein generiert eine deterministische Policy-Regel (im Hintergrund als Open Policy Agent / Rego), die der Compliance Floor Linter automatisch prüfen kann.

**Baustein-Tabelle (15 Bausteine — IDs identisch in Backend `compliance_config.py` und Frontend `complianceShared.ts`):**

| Kategorie | Baustein-ID | Regel |
|-----------|-------------|-------|
| Netzwerk | `netz_mtls` | Erzwinge mTLS für alle API-Verbindungen |
| Netzwerk | `netz_ca_required` | mTLS-Zertifikate müssen CA-signiert sein, nicht self-signed |
| Netzwerk | `netz_cert_rotation` | Zertifikate müssen rotiert werden (Default: 365 Tage) |
| Netzwerk | `a2a_mtls` | A2A-Verbindungen müssen mTLS nutzen |
| Netzwerk | `netz_https` | Verbiete externe HTTP-Calls (nur HTTPS) |
| Netzwerk | `netz_whitelist` | Erlaube nur Whitelist-Domains |
| Datenbank | `db_onprem` | Erlaube nur On-Prem PostgreSQL |
| Datenbank | `db_no_cloud` | Verbiete Cloud-DBs |
| Datenbank | `db_pooling` | Erzwinge Connection-Pooling |
| Logging | `log_worm` | WORM-Logging für Finanz-Apps |
| Logging | `log_pseudonym` | Pseudonymisierung für alle Logs |
| Logging | `log_retention_7j` | 7-Jahres-Aufbewahrung |
| Verschlüsselung | `enc_rotation_90` | Erzwinge Key-Rotation < 90 Tage |
| Verschlüsselung | `enc_byok` | BYOK (eigener KMS) |
| Verschlüsselung | `enc_no_shared_keys` | Verbiete Shared-Keys |

Die drei PKI-Bausteine (`netz_ca_required`, `netz_cert_rotation`, `a2a_mtls`) setzen auf die Lightweight Internal CA als Zertifikatsquelle — siehe Säule 5 (Internal CA).

### Geltungsbereich: Nur neue Apps

**Neue Compliance-Regeln gelten ab Aktivierung nur für neu generierte Apps.** Bestehende Apps werden nicht automatisch geprüft oder blockiert. Das verhindert dass eine Regeländerung laufende Produktion kaputt macht.

Bestehende Apps können stattdessen on-demand geprüft werden (siehe Menüpunkt 2). Bei `[App aktualisieren]` wird ein Data-Migration-Agent gestartet (siehe Säule 7).

### Merge-Strategie bei Updates

Wenn Julyve Tier 1 oder Tier 2 updated (z.B. neuer EU AI Act Amendment):
- Neue Requirements fließen automatisch in Tier 1/2 ein
- Gelten nur für Apps die danach generiert werden
- Bestehende Apps: Werden im Workspace-Audit als "⚠️ erfüllt neue Regel nicht" markiert, aber nicht blockiert
- Company Custom Rules (Tier 3) bleiben immer erhalten

### EU AI Act Triage

Die EU-AI-Act-Triage fragt den **Use Case** der App ab, nicht nur die technischen Features. Eine App die Lebensläufe filtert oder Kreditwürdigkeit prüft, ist laut EU AI Act Annex III ein **High-Risk AI System** — selbst wenn die App selbst gar keine KI nutzt, sondern nur eine durch KI generierte Entscheidungstabelle.

Triage-Stufen:
1. **Use Case Abfrage:** "Was macht diese App?" → Kategorien: HR/Bewertung, Finanzen, Gesundheit, Biometrie, Infrastruktur, Sonstiges
2. **Risiko-Klassifizierung:** Unacceptable Risk (verboten), High Risk (Annex III), Limited Risk, Minimal Risk
3. **Maßnahmen:** High Risk → zusätzliche Dokumentations-Pflicht, Konformitätsbewertung, menschliche Aufsicht

---

## 4. Rollen-Modell

### Prinzip: kleine Unternehmen enablen, nicht Enterprise-Bürokratie aufzwingen

Julyve will kleine Unternehmen enablen. Ein Logistik-Unternehmen mit 20 Mitarbeitern will nicht erst einen "Compliance Officer" einrichten müssen um eine PII-Regel zu ändern.

### 3 Stufen der Rollen-Konfiguration

**Default (kleines Unternehmen):**
- Haupt-Account-Owner = Admin + Compliance Officer + Developer
- Kann alles. Eine Person, eine Rolle, volle Kontrolle.
- Keine Rollen-Trennung, keine Freigabe-Prozesse

**Optional (mittleres Unternehmen):**
- Owner kann Rollen an Mitarbeiter delegieren
- "Yvonne ist Compliance Officer, Thomas ist Developer"
- Owner behält immer alle Rechte
- Rollen-Trennung möglich, aber nicht erzwungen

**Enterprise (Großkunde, später, Opt-In):**
- Owner kann 4-Augen-Prinzip erzwingen
- "Compliance-Änderung braucht 2 Freigaben"
- "Deployment braucht Compliance Officer + Developer Freigabe"
- Alles Opt-In, nie Default

### Rollen

| Rolle | Rechte | Default für |
|-------|--------|-------------|
| Owner | Alles: Regeln editieren, Apps erstellen, deployen, User verwalten | Haupt-Account |
| Compliance Officer | Regeln editieren (Tier 2/3), Apps auditieren | Optional delegierbar |
| Developer | Apps erstellen, Code generieren, Deployments freigeben | Optional delegierbar |
| Viewer | Nur-Lese-Zugriff auf Apps und Audit-Logs | Optional |

---

## 5. UI: Menüpunkte

### Menüpunkt 1: "Compliance & Standards" (global, Workspace-Ebene)

Regeln definieren und editieren. Gilt ab Aktivierung nur für neu generierte Apps.

```
┌──────────────────────────────────────────────────┐
│  ⚙️  Compliance & Standards                       │
├──────────────────────────────────────────────────┤
│                                                      │
│  📋 Legal Floor (Tier 1)     🔒 READ-ONLY        │
│     DSGVO │ EU AI Act │ ISO 27001              │
│     [Details ansehen]                               │
│                                                      │
│  🏭 Industry Preset (Tier 2)  ✏️ Wählbar          │
│     ● Logistik (aktiv)                              │
│     ○ Pharma (GDP, 21 CFR Part 11)                 │
│     ○ Finanzen (SOX, BaFin, KRITIS)               │
│     ○ Custom (nur Tier 1 + eigene Rules)         │
│                                                      │
│  🏢 Company Rules (Tier 3)   ✏️ Editierbar        │
│  ┌─────────────────────────────────────────┐    │
│  │ 🌐 Netzwerk → Erzwinge mTLS            │ ✅   │
│  │ 🗄️ Datenbank → On-Prem PostgreSQL only │ ✅   │
│  │ 📝 Logging → WORM für Finanz-Apps      │ ✅   │
│  │ + [Regel hinzufügen — Baustein wählen]   │      │
│  └─────────────────────────────────────────┘    │
│                                                      │
│  📝 Änderungsverlauf (Audit)                        │
│     28.11.2026 Julian: +Rule "mTLS" hinzugefügt │
│     15.11.2026 Julian: Preset→Logistik gewechselt │
│                                                      │
│  [Speichern]                                        │
│  Hinweis: "Regeln gelten nur für neu generierte │
│           Apps. Bestehende: Workspace-Audit prüfen."│
└──────────────────────────────────────────────────┘
```

Features:
- Tier 1 ist read-only (gesetzlich vorgegeben)
- Tier 2 ist ein Preset-Wähler mit Beschreibung
- Tier 3 ist Baustein-Editor (strukturierte Auswahl, kein Freitext) — nur additions, keine removals von Tier 1/2
- Validierung beim Editieren: Konflikt mit existierender Rule? Live-Feedback
- Versionierung + Audit-Log: Jede Änderung wird geloggt (Wer, wann, was, vorher/nachher)
- Hinweis auf Geltungsbereich: nur neue Apps

---

### Menüpunkt 2: "Compliance-Check" (pro App, in der App-Ansicht)

Prüft eine bestehende App gegen das aktuelle Rule-Set. Nicht-blockierend — zeigt nur Status, bricht nichts.

```
┌──────────────────────────────────────────────────┐
│  📋 Compliance-Check: LagerApp v1.2                │
├──────────────────────────────────────────────────┤
│                                                      │
│  Legal Floor (Tier 1)                               │
│  ✅ DSGVO: PII-Verschlüsselung + Blind Index      │
│  ✅ EU AI Act: Use Case = limited_risk            │
│  ✅ ISO 27001: Audit-Log aktiv (pseudonymisiert) │
│                                                      │
│  Industry Preset (Tier 2: Logistik)                │
│  ✅ WORM-Logging für Finanzdaten                   │
│  ⚠️ Kein Data-Retention-Policy (seit 15.11. neu)  │
│                                                      │
│  Company Rules (Tier 3)                             │
│  ✅ On-Prem PostgreSQL                              │
│  ❌ mTLS fehlt (Regel seit 28.11. aktiv)           │
│                                                      │
│  Gesamtbewertung: 5/7 compliant                     │
│                                                      │
│  [App aktualisieren*]  [Ignorieren]  [Export]    │
│  * Startet Data-Migration-Agent falls nötig        │
└──────────────────────────────────────────────────┘
```

Features:
- Repräsentativ, nicht-blockierend — kein laufendes Deployment wird gestoppt
- Zeigt: Was ist compliant, was fehlt, welche Regel ist neu dazu gekommen
- "App aktualisieren": Startet ein Update der App + Data-Migration-Agent falls Schema-Änderungen nötig (Säule 7)
- "Ignorieren": Owner entscheidet bewusst die Lücke zu akzeptieren (wird im Audit-Log protokolliert)
- "Export": PDF-Report für Compliance-Nachweise

---

### Menüpunkt 3: "Workspace-Audit" (global, Übersicht aller Apps)

Tabelle: Alle Apps × alle Regeln = Heatmap. Grün/Gelb/Rot pro App. Sortierbar nach "meiste Lücken". Nicht-blockierend, nur Übersicht.

```
┌──────────────────────────────────────────────────┐
│  📊 Workspace-Audit                                │
├──────────────────────────────────────────────────┤
│  App          │ Tier 1 │ Tier 2 │ Tier 3 │ Gesamt  │
├──────────────────────────────────────────────────┤
│ LagerApp v1.2 │  ✅    │  ⚠️    │  ❌    │ 5/7    │
│ BestellApp    │  ✅    │  ✅    │  ✅    │ 7/7    │
│ FormelApp     │  ✅    │  ✅    │  ⚠️    │ 6/7    │
│ KontaktApp    │  ✅    │  ⚠️    │  ⚠️    │ 4/7    │
│ ...           │  ...   │  ...   │  ...   │  ...   │
├──────────────────────────────────────────────────┤
│ Gesamt: 47 Apps │ 47 ✅ │ 41 ✅ │ 38 ✅ │ 89%   │
│                                                      │
│  [Sortieren: Meiste Lücken]  [Export CSV]       │
└──────────────────────────────────────────────────┘
```

---

## 6. Implementierungs-Phasen

### Phase 1 (MVP — Test-Container)
- `et_validator.py` im Test-Container deployen (bereits vorhanden)
- Compliance Pre-Check im Chat (UI-Komponente)
- $2^n$-Validierung als Badge in der UI + LLM-Assistent für Tabellen-Entwurf
- Audit-Log (Basic: JSON-File, später PostgreSQL)
- Semgrep + Bandit als Post-Generation Scan
- "DSGVO Tech-Controls aktiv" Badge (statt "DSGVO-konform")

### Phase 2 (Vollständig — Test+Prod)
- Layer 0 Code-Generierung (PII-Encryption + Blind Index, Consent, Audit-Log im generierten Code)
- Crypto-Shredding (Per-User DEK)
- Row-Level Security (Säule 6)
- Human Approval Gate (MFA-signiert, Kanban-Pipeline)
- `/_agent/self` Endpoint (mTLS-geschützt) in generierten Apps
- CycloneDX-SBOM auto-Generierung
- EU-AI-Act-Triage-Wizard (Use Case basiert)
- Compliance & Standards Menüpunkt (Tier 1-3 Baustein-Editor)
- Compliance-Check pro App
- Workspace-Audit Übersicht
- Data-Migration-Agent (Säule 7)
- Integriertes KMS (HashiCorp Vault lightweight)

### Phase 3 (Enterprise — später)
- `julyve_pii` Rust-Scrubber im Sidecar
- RE-Sandbox-Container (`julyve-re-sandbox`)
- Sovereign AI Gateway (EU-Only, BYOK mit externem KMS)
- ISO 27001/SOC2 auto-Compliance-Reports
- GitHub Advanced Security (GHAS) Integration — nur Enterprise
- Rollen-Delegation (Compliance Officer, Developer)
- 4-Augen-Prinzip (Opt-In)

---

## 7. Abgrenzung: Was "Secure by Design" NICHT ist

- ❌ Keine alleinige Abhängigkeit von nachträglichen Scannern — Scanner verifizieren nur die bereits injizierte Compliance DNA, sie sind nicht die primäre Sicherheitsmaßnahme
- ❌ Kein "Compliance-Wiki" das niemand liest
- ❌ Kein manuelles PII-Marking (passiert automatisch via Field-Metadata)
- ❌ Kein "Auto-Approve" (Human Gate ist zwingend)
- ❌ Keine "Security-Notes" im Code (Sicherheit ist ausführbarer Code, nicht Kommentare)
- ❌ Keine retroaktive Blockade bestehender Apps bei Regeländerungen
- ❌ Keine erzwungene Rollen-Trennung für kleine Unternehmen
- ❌ Keine "DSGVO-konform" Zertifizierung durch ein Tool (nur "DSGVO Tech-Controls aktiv")
- ❌ Kein Freitext für Compliance-Regeln (nur strukturierte Bausteine für deterministische Prüfung)

**Das Prinzip:** Sicherheit wird beim Generieren eingebaut, nicht nachträglich geprüft. Compliance-Regeln gelten für neue Apps, bestehende Apps werden on-demand audiert, nie automatisch blockiert. Verschlüsselte Felder bleiben durchsuchbar via Blind Index. Audit-Logs enthalten nur pseudonymisierte IDs. Der `/_agent/self` Endpoint ist mTLS-geschützt und nie public.
