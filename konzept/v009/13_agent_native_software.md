# Kapitel 12 — Agent-native Software: Compliance by Design, AI-Ready, Agent-Deployable & Agent-Operable

**Dokument-Status:** Verbindliche Spezifikation (v009-Release)  
**Bezug:** Erweiterung der Ebene 2 (`code`-Artefaktgenerierung) und Schnittstelle zu Ebene 0 (`RunEnvironment`) und Ebene 1 (`Quality Seal Gate`).

---

## 12.1 Einleitung & Paradigmenwechsel

In den Versionen bis v008 definierte Julyve AI Studio den Übergang von Architekturentscheidungen zur Ausführung über die Kette der 10 TOGAF-Entwicklungstypen auf Ebene 2 (`idee` → `attribut` → `konzept` → `design` → `prozess` → `entscheidungstabelle` → `datenmodell` → `modul` → `code` → `test`). Der Schritt der Code-Generierung behandelte das resultierende Artefakt jedoch als passives Zielobjekt: Die Plattform generierte applikationsspezifische Logik, während Betrieb, Compliance-Nachweise und Schnittstellen-Introspektion externen Werkzeugen überlassen blieben.

Mit v009 führt Julyve AI Studio das Paradigma der **Agent-native Software** ein. 

> **Definition (Agent-native Software):** Eine durch Julyve AI Studio generierte Software-Einheit ist nicht nur ausführbarer Programmcode, sondern ein autonom interagierender, selbstbeschreibender und regulatorisch determinierter Systemknoten. Sie ist *by construction* (nicht durch nachträgliches Tooling) darauf ausgelegt, von KI-Agenten verstanden, verifiziert, ausgerollt und im laufenden Betrieb gesteuert zu werden – unter strikter Wahrung menschlicher Kontrollhoheit (Human-in-the-Loop) bei zustandsverändernden kritischen Pfaden.

```
+-----------------------------------------------------------------------------+
|                        AGENT-NATIVE SOFTWARE ARTIFACT                       |
|                                                                             |
|  +-----------------------------------------------------------------------+  |
|  |                     Core Business Logic (Ebene 2)                     |  |
|  +-----------------------------------------------------------------------+  |
|  | Layer 0: Compliance DNA   | PII-Enforcer, Audit-Logger, AI-Act-Meta   |  |
|  +---------------------------+-------------------------------------------+  |
|  | Layer 1: Agent Interface  | /_agent/self, Dry-Run, Semantic Errors    |  |
|  +---------------------------+-------------------------------------------+  |
|  | Layer 2: Agent-Deployable | Neutral Spec, Approval Gate, Auto-Rollback|  |
|  +---------------------------+-------------------------------------------+  |
|  | Layer 3: Agent-Operable   | /_agent/state, Self-Heal, CVE-Signaling   |  |
|  +---------------------------+-------------------------------------------+  |
+-----------------------------------------------------------------------------+
         ^                              ^                              ^
         | Introspektion & Intent       | Deployment (Approved)        | Telemetry & Ops
         v                              v                              v
+-----------------+            +-----------------+            +-----------------+
|   Other Agents  |            | Deployment Agent|            |   Ops / FinOps  |
|  (A2A Protocol) |            | + Human Gate    |            |     Agents      |
+-----------------+            +-----------------+            +-----------------+
```

### Der architektonische USP
Klassische Plattformen trennen Applikationsentwicklung (Dev), Sicherheitsnachweise (Sec/Compliance) und Betrieb (Ops). In Julyve v009 verschmelzen diese Domänen im Moment der Code-Generierung durch vier komplementäre Lifecycle-Layer. Die generierte Software bringt ihre eigene Compliance-Dokumentation, ihre eigene Deployment-Maschinerie und ihre eigene Betriebs-API als unveränderlichen Teil ihrer binären bzw. quellcodebasierten DNA mit.

---

## 12.1.1 Interne Architektur der generierten Software

### 1. Problemstellung: Das „Blackbox-Zentrum“
Die in Kapitel 12 definierten vier agent-native Lifecycle-Layer (Layer 0 bis Layer 3) bilden einen standardisierten, operativen **Ring um die generierte Software**. Sie stellen sicher, dass das System compliant ist (Layer 0), von Agenten verstanden und gesteuert werden kann (Layer 1), autonom deploybar ist (Layer 2) und im Betrieb überwacht wird (Layer 3).

Was in dieser Betrachtung bisher fehlte, ist die Spezifikation des **Zentrums**: die interne Code-Architektur der eigentlichen Applikation („Core Business Logic“). Wenn der Generator aus den Artefakten der Ebene 2 (`datenmodell`, `prozess`, `entscheidungstabelle`) ausführbaren Code erzeugt, darf dieser nicht als monolithischer Spaghetticode entstehen. 

Eine klassische **MVC-Architektur (Model-View-Controller) scheidet als Standard aus**:
1. **Kein UI-Zwang:** Nicht jede generierte Software besitzt eine Benutzeroberfläche. Reine API-Services, Event-Worker oder Batch-Jobs haben keine „View“.
2. **Rigidität bei Template-Overrides:** MVC koppelt Datenhaltung (Active Record) oft zu eng an die Geschäftslogik. Dies kollidiert mit dem Template-Override-Prinzip (AD-v009-04), bei dem Infrastruktur-Templates (z. B. Wechsel von PostgreSQL auf MongoDB) ausgetauscht werden müssen, ohne die Geschäftslogik zu berühren.
3. **Testbarkeit durch Agenten:** Für die deterministische Verifikation der $2^n$-Entscheidungstabellen muss die Geschäftslogik vollkommen frei von I/O-Operationen (Datenbank, Netzwerk) ausgeführt werden können.

### 2. Die 3-Schichten-Architektur (Clean / Hexagonal Approach)
Julyve AI Studio generiert den Applikationskern nach den Prinzipien der **Clean Architecture (Hexagonal Architecture / Ports & Adapters)** in drei strikt getrennten Schichten: **Interface Layer**, **Domain Layer** und **Infrastructure Layer**.

```
+=============================================================================+
|                      RING: 4 AGENT-NATIVE LIFECYCLE LAYER                   |
|                  (Layer 0: Compliance | Layer 1: Agent API |                |
|                   Layer 2: Deploy     | Layer 3: Operate)                   |
+=============================================================================+
                                      |
                                      | umschließt & injiziert
                                      v
+-----------------------------------------------------------------------------+
| INTERNE ARCHITEKTUR DER GENERIERTEN SOFTWARE                                |
|                                                                             |
|  +-----------------------------------------------------------------------+  |
|  | 1. INTERFACE LAYER (Driving Adapters)                                 |  |
|  |    - Nutzerfacing: FastAPI Routes, React UI, CLI, GraphQL             |  |
|  |    - Agentfacing:  /_agent/self, /_agent/intent (Layer 1 Integration) |  |
|  +-----------------------------------------------------------------------+  |
|                                     |                                       |
|                                     | ruft auf (Use Cases / Ports)          |
|                                     v                                       |
|  +-----------------------------------------------------------------------+  |
|  | 2. DOMAIN LAYER (Core Business Logic)                                 |  |
|  |    - Entitäten & Value Objects (aus Ebene 2: datenmodell)             |  |
|  |    - Use Cases & Services (aus Ebene 2: prozess)                      |  |
|  |    - Reine 2^n-Logik (aus Ebene 2: entscheidungstabelle)              |  |
|  |    - Repository Interfaces (Ports) -> KEIN I/O, KEINE DB, KEIN HTTP!  |  |
|  +-----------------------------------------------------------------------+  |
|                                     ^                                       |
|                                     | implementiert Interfaces (DI)         |
|                                     |                                       |
|  +-----------------------------------------------------------------------+  |
|  | 3. INFRASTRUCTURE LAYER (Driven Adapters)                             |  |
|  |    - DB-Repositories (SQLAlchemy, Prisma), Cache (Redis), Ext. APIs   |  |
|  |    - Layer 0 Hooks: PII-Encryption, Audit-Trail-Writer                |  |
|  |    - Layer 3 Hooks: /_agent/state Telemetry Collector                 |  |
|  +-----------------------------------------------------------------------+  |
+-----------------------------------------------------------------------------+
```

#### 2.1 Interface Layer (API, UI, CLI)
Der Interface Layer ist der Eintrittspunkt für alle externen Akteure (Menschen, Drittsysteme, Julyve-Agenten). Er enthält keinerlei Geschäftslogik, sondern übersetzt externe Requests in Aufrufe des Domain Layers.
*   **Ausprägungen:** 
    *   *Full-Stack App:* FastAPI (REST/GraphQL) + React Frontend.
    *   *Microservice/API:* Reine FastAPI-Router ohne View-Komponenten.
    *   *Batch/Worker:* CLI-Entrypoints (z. B. via `Typer`) oder Message-Queue-Consumer.
*   **Agent-Native Integration:** Hier werden die **Layer-1-Endpunkte** (`/_agent/self`, `/_agent/intent`, `/_agent/verify`) direkt neben den fachlichen Endpunkten gemountet.

#### 2.2 Domain Layer (Reine Geschäftslogik)
Das Herzstück der generierten Software. Diese Schicht ist die direkte, 1:1-Code-Repräsentation der Ebene-2-Artefakte aus dem Knowledge Graph.
*   **Inhalt:** Pydantic-Entitäten (aus `datenmodell`), Domain-Services (aus `prozess`) und deterministische Regel-Engines (aus `entscheidungstabelle`).
*   **Striktes I/O-Verbot:** Im Domain Layer existieren keine Datenbank-Treiber, keine HTTP-Clients, keine Umgebungsvariablen und keine UI-Logik. Wenn Daten geladen oder gespeichert werden müssen, definiert der Domain Layer lediglich ein abstraktes Interface (Port), z. B. `AbstractKundenRepository`.

#### 2.3 Infrastructure Layer (DB, Cache, External Services)
Der Infrastructure Layer kommuniziert mit der physischen Außenwelt und implementiert die Interfaces (Ports), die der Domain Layer vorgibt.
*   **Inhalt:** Konkrete Datenbank-Adapter (z. B. `PostgresKundenRepository`), Redis-Caches, SMTP-Clients, Message-Broker-Publisher.
*   **Agent-Native Integration:** In dieser Schicht greifen **Layer 0 (Compliance DNA)**, **Layer 2 (Deploy)** und **Layer 3 (Operate)**. Wenn das `PostgresKundenRepository` ein Objekt speichert, sorgt ein Layer-0-Decorator im Infrastructure Layer automatisch für die PII-Feldverschlüsselung und den Eintrag ins Audit-Log, ohne dass der Domain Layer davon weiß.

---

### 3. Die Dependency Rule (Inversionsprinzip)
Die fundamentale Architekturregel für den Code-Generator lautet: **Abhängigkeiten zeigen ausschließlich nach innen (Richtung Domain Layer).**

*   Der **Interface Layer** kennt den Domain Layer (ruft Use Cases auf).
*   Der **Infrastructure Layer** kennt den Domain Layer (implementiert dessen Interfaces).
*   Der **Domain Layer** kennt **niemanden**. Er importiert keine Module aus `interface` oder `infrastructure`.

#### Code-Beispiel: Dependency Inversion & Layer-0-Injektion

**1. Domain Layer (`src/domain/kunde.py`) – Reine Logik & Interfaces:**
```python
from abc import ABC, abstractmethod
from pydantic import BaseModel

# Aus Ebene 2: datenmodell
class Kunde(BaseModel):
    id: str
    name: str
    steuer_id: str  # Im Graph als PII markiert, aber Domain behandelt es als reinen String
    umsatz: float

# Port (Interface), das die Domain fordert
class KundenRepositoryPort(ABC):
    @abstractmethod
    async def save(self, kunde: Kunde) -> None:
        pass

# Aus Ebene 2: prozess & entscheidungstabelle
class KreditPruefungService:
    def __init__(self, repo: KundenRepositoryPort):
        self.repo = repo  # Dependency Injection des Interfaces

    async def pruefe_und_speichere(self, kunde: Kunde) -> bool:
        # Reine 2^n Entscheidungslogik (deterministisch, ohne I/O testbar)
        ist_kreditwuerdig = kunde.umsatz > 50000.0
        if ist_kreditwuerdig:
            await self.repo.save(kunde)
        return ist_kreditwuerdig
```

**2. Infrastructure Layer (`src/infrastructure/db_repo.py`) – I/O & Layer 0 Compliance:**
```python
from src.domain.kunde import Kunde, KundenRepositoryPort
from src.layer0_compliance import pii_vault, audit_logger  # Layer 0 Integration

class PostgresKundenRepository(KundenRepositoryPort):
    def __init__(self, db_session):
        self.db = db_session

    @audit_logger.log_access(entity="Kunde", action="WRITE")
    async def save(self, kunde: Kunde) -> None:
        # Layer 0: Automatische PII-Verschlüsselung vor dem DB-Write
        encrypted_steuer_id = await pii_vault.encrypt(kunde.steuer_id, subject_id=kunde.id)
        
        db_record = {
            "id": kunde.id,
            "name": kunde.name,
            "steuer_id_enc": encrypted_steuer_id,
            "umsatz": kunde.umsatz
        }
        await self.db.execute("INSERT INTO kunden ...", db_record)
```

**3. Interface Layer (`src/interface/api.py`) – FastAPI & Wiring:**
```python
from fastapi import APIRouter, Depends
from src.domain.kunde import Kunde, KreditPruefungService
from src.infrastructure.db_repo import PostgresKundenRepository, get_db

router = APIRouter()

def get_service(db = Depends(get_db)) -> KreditPruefungService:
    # Wiring: Infrastructure wird in Domain injiziert
    repo = PostgresKundenRepository(db)
    return KreditPruefungService(repo=repo)

@router.post("/kunden/kreditpruefung")
async def pruefe_kredit(kunde: Kunde, service: KreditPruefungService = Depends(get_service)):
    result = await service.pruefe_und_speichere(kunde)
    return {"kreditwuerdig": result}
```

#### Warum diese Regel für Julyve kritisch ist:
1.  **Zero-I/O Agent-Verifikation:** Der Testing-Agent kann den `KreditPruefungService` mit einem In-Memory-Mock-Repository instanziieren und alle $2^n$ Zustände der Entscheidungstabelle in Millisekunden durchtesten, ohne eine Datenbank hochfahren zu müssen.
2.  **Kapselung der Compliance (Layer 0):** Der Domain-Code bleibt frei von kryptografischem Boilerplate. Ob `steuer_id` via AWS KMS, HashiCorp Vault oder lokalem AES verschlüsselt wird, entscheidet allein der Infrastructure Layer.
3.  **Gefahrloser Template-Override:** Möchte ein Kunde statt PostgreSQL eine MongoDB oder eine externe SAP-API als Backend nutzen, überschreibt er lediglich das `tpl-infrastructure` Template (`MongoKundenRepository`). Der generierte Domain- und Interface-Code bleibt zu 100 % unverändert.

---

### 4. Template-Integration
Um diese interne 3-Schichten-Struktur sauber zu generieren, wird das bestehende Template-System (bisher fokussiert auf die 4 Lifecycle-Layer) um drei **Core-Architektur-Templates** erweitert. 

Die Generierungs-Pipeline merged dabei die Core-Templates mit den Lifecycle-Layer-Templates:

| Template-ID (Neu) | Ziel-Schicht | Generierter Inhalt | Verzahnung mit Lifecycle-Templates |
| :--- | :--- | :--- | :--- |
| **`tpl-domain`** | Domain Layer | Pydantic-Models (`datenmodell`), Use-Case-Klassen (`prozess`), Regel-Funktionen (`entscheidungstabelle`), Repository-ABC-Interfaces. | *Keine.* Muss zu 100 % frei von Lifecycle-Abhängigkeiten bleiben. |
| **`tpl-infrastructure`** | Infrastructure Layer | SQLAlchemy/Prisma-Adapter, Redis-Clients, HTTP-Adapter (implementieren die ABC-Interfaces aus `tpl-domain`). | Inkludiert **`tpl-layer0-compliance`** (PII-Encryption, Audit) und **`tpl-layer3-operate`** (Telemetry-Hooks, DB-Healthchecks) sowie **`tpl-layer2-deploy`** (DB-Migrations, ODDS-Specs). |
| **`tpl-interface`** | Interface Layer | FastAPI-Router, CLI-Commands, React-Views (optional), Dependency-Injection-Container (`wiring.py`). | Inkludiert **`tpl-layer1-interface`** (mountet `/_agent/self` und `/_agent/intent` Router in dieselbe FastAPI-Instanz). |

*(Hinweis: Das bisherige `tpl-layer1-interface` bleibt für die spezifischen `/_agent/*`-Endpunkte bestehen, wird aber beim Build-Prozess in das umfassendere `tpl-interface` eingehängt).*

---

### 5. Verzahnung mit dem 3-Ebenen-Modell
Die Kombination aus dem 3-Ebenen-Modell des Knowledge Graphen (Kapitel 3), den 4 agent-native Lifecycle-Layern (Kapitel 12.2) und der internen 3-Schichten-Architektur ergibt ein geschlossenes, deterministisches Gesamtbild:

```
KNOWLEDGE GRAPH (3 Ebenen)          GENERIERTE SOFTWARE (3 Schichten + 4 Layer)
==========================          ===========================================

+------------------------+
| EBENE 0: Gesetze       | -------> [ Layer 0: Compliance DNA ]
| (DSGVO, BaFin, AI Act) |                 |
+------------------------+                 | injiziert PII-Vault & Audit-Log in
                                           v
+------------------------+          +-----------------------------------------+
| EBENE 1: Kanzlei/Org   |          | INFRASTRUCTURE LAYER                    |
| (Mandanten, Rollen,    | -------> | - DB Repositories, External APIs        |
|  Tech-Stack-Vorgaben)  |          | - [ Layer 2: ODDS Deployment Configs ]  |
+------------------------+          | - [ Layer 3: /_agent/state Telemetry ]  |
                                    +-----------------------------------------+
                                           ^
                                           | implementiert Ports (DI)
+------------------------+          +-----------------------------------------+
| EBENE 2: Fachlichkeit  |          | DOMAIN LAYER                            |
| - datenmodell          | =======> | - Entities & Value Objects              |
| - prozess              | (1:1)    | - Use Cases & Business Services         |
| - entscheidungstabelle |          | - Reine 2^n Regel-Logik (Zero I/O)      |
+------------------------+          +-----------------------------------------+
                                           ^
                                           | ruft Use Cases auf
                                    +-----------------------------------------+
                                    | INTERFACE LAYER                         |
                                    | - Nutzer-API (FastAPI) / UI (React)     |
                                    | - [ Layer 1: /_agent/self & /intent ]   |
                                    +-----------------------------------------+
```

*   **Ebene 2 $\rightarrow$ Domain Layer:** Die fachliche Spezifikation wird ohne technische Verwässerung direkt in den Domain Layer kompiliert.
*   **Ebene 1 $\rightarrow$ Infrastructure & Interface Layer:** Vorgaben der Organisation (z. B. „Nutze PostgreSQL“, „Authentifizierung via OIDC“) steuern die Auswahl der `tpl-infrastructure` und `tpl-interface` Templates.
*   **Ebene 0 $\rightarrow$ Infrastructure Layer (via Layer 0):** Regulatorische Vorgaben werden als nicht-verhandelbare Decorators und Middlewares in den Infrastructure- und Interface-Layer gewebt.

---

### 6. Architekturentscheidung: AD-v009-05

```
+-----------------------------------------------------------------------------+
| AD-v009-05: 3-Schichten Clean Architecture für generierte Software          |
+-----------------------------------------------------------------------------+
| Status:       Akzeptiert (v009)                                             |
| Datum:        2026-03-30                                                    |
| Entscheider:  Julian (Lead Architect)                                       |
| Betrifft:     Code-Generator, Template-Engine, Kapitel 12                   |
+-----------------------------------------------------------------------------+
```

*   **Kontext:** Kapitel 12 definierte bisher nur die vier äußeren agent-native Lifecycle-Layer (Layer 0–3), ließ aber offen, nach welchem Architekturmuster der eigentliche Applikationskern (Core Business Logic) generiert wird. Ein implizites MVC-Muster erwies sich in der Analyse als ungeeignet für Headless-Services (APIs, Batch-Jobs) und zu starr für das in AD-v009-04 beschlossene Template-Override-System.
*   **Entscheidung:** Jede von Julyve AI Studio generierte Software wird intern zwingend nach einer 3-Schichten-Architektur (Clean / Hexagonal Architecture) strukturiert: *Interface Layer*, *Domain Layer* und *Infrastructure Layer*. Es gilt die strikte Dependency Rule (Abhängigkeiten zeigen nur nach innen zum Domain Layer; Infrastructure wird per Dependency Inversion injiziert). Das Template-System wird um `tpl-domain`, `tpl-infrastructure` und `tpl-interface` ergänzt.
*   **Begründung:**
    1. *UI-Agnostik:* Die Architektur funktioniert identisch für Full-Stack-Web-Apps, reine REST-Microservices, Event-Worker und CLI-Batch-Jobs.
    2. *Isolierte Verifizierbarkeit:* Da der Domain Layer (Ebene-2-Logik) zu 100 % frei von I/O-Operationen ist, können Agenten alle $2^n$-Entscheidungstabellen isoliert und deterministisch in-memory verifizieren.
    3. *Saubere Lifecycle-Injektion:* Layer 0 (PII-Verschlüsselung, Audit) und Layer 3 (Telemetrie) können im Infrastructure Layer gekapselt werden, ohne die fachliche Geschäftslogik im Domain Layer mit technischem Boilerplate zu verschmutzen.
    4. *Modularer Template-Override:* Durch die Dependency Inversion können Kunden das `tpl-infrastructure` Template austauschen (z. B. Wechsel der Datenbank-Technologie), ohne dass der Generator für den Domain- oder Interface-Layer angepasst werden muss.

---

## 12.2 Die 4 Lifecycle-Layer im Detail

Jedes durch Julyve AI Studio aus einem `modul`- und `datenmodell`-Typ abgeleitete `code`-Artefakt wird zwingend mit vier standardisierten Layern umschlossen.

### 12.2.1 Layer 0 — Compliance DNA (Entwurfszeit)

Compliance wird nicht durch nachgelagerte Audits geprüft, sondern auf Schema- und Komponentenebene erzwungen. Das Datenmodell (Ebene 2) diktiert das Laufzeitverhalten des generierten Codes in Bezug auf Datenschutz (DSGVO), KI-Regulierung (EU AI Act) und Informationssicherheit (ISO 27001 / SOC2).

#### Architektur-Mechanismen
1. **Schema-Level PII-Tagging & Enforcement:** Jedes Attribut im Typ `datenmodell` besitzt zwingend den Classifier `pii_classification`. Der Code-Generator erzeugt daraus automatisch Datenbank-Verschlüsselung, Maskierungs-Filter für Logs, Consent-Validatoren und Cron-basierte Lösch-Routinen (Data Minimization).
2. **EU AI Act Built-in Metadata:** Das Modul kompiliert seine eigene Risikoklassifizierung, den Status der Grundrechte-Folgenabschätzung (FRIA) und Verweise auf die technische Dokumentation direkt in das Artefakt ein.
3. **Immutable Audit Trail Pattern:** Schreibende Zugriffe auf Geschäftsdaten oder Konfigurationszustände laufen zwingend durch einen generierten Interceptor, der strukturierte Audit-Logs (Wer, Was, Wann, Warum/Intent, Vorher/Nachher-Hash) revisionssicher ausschreibt.
4. **Hardened Infrastructure Defaults:** Templates erzwingen Encryption-at-Rest, TLS 1.3+ für In-Transit, strikte Netzwerk-Segmentierung und SOC2-Trust-Services-Criteria-Labels auf Komponentenebene.

```
[Datenmodell: User] 
   +-- field: email (pii: personal, retention: 365d)
   +-- field: health_note (pii: special_category, consent_req: true)
          |
          v  (Julyve Layer 0 Code Generator)
+--------------------------------------------------------------------+
| Generierte Persistence & Service Layer                             |
|  1. Transparent Field Encryption (AES-256-GCM) für 'health_note'   |
|  2. Pre-Query Hook: Prüft gültigen Consent-Token vor SELECT/INSERT |
|  3. Auto-Generated Retention Worker: Löscht nach 365d Inaktivität  |
|  4. Audit-Emit: Loggt jeden Lesezugriff auf 'special_category'     |
+--------------------------------------------------------------------+
```

#### Code-Spezifikation (Python / Pydantic — Layer 0 Template)
```python
# Generiert aus Ebene 2: datenmodell -> code (Layer 0 Compliance DNA)
from enum import Enum
from datetime import timedelta
from pydantic import BaseModel, Field
from julyve.compliance.decorators import enforce_dsgvo, audit_trail, soc2_component
from julyve.compliance.ai_act import AIActRiskClass, AIActMetadata

class PIIClassification(str, Enum):
    NONE = "none"
    PERSONAL = "personal"
    SPECIAL_CATEGORY = "special_category"

# EU AI Act & SOC2 Deklaration auf Komponenten-Ebene
COMPONENT_COMPLIANCE_META = AIActMetadata(
    risk_class=AIActRiskClass.HIGH_RISK,
    fria_status="APPROVED",
    fria_reference_id="EAM-FRIA-2026-0042",
    conformity_assessment="INTERNAL_CONTROL_ANNEX_VI",
    soc2_criteria=["CC6.1", "CC6.7", "CC7.2", "P4.2"],
    iso27001_controls=["A.8.24", "A.8.15", "A.5.34"]
)

@soc2_component(criteria=COMPONENT_COMPLIANCE_META.soc2_criteria)
@enforce_dsgvo(auto_retention_job=True, block_unconsented_writes=True)
class PatientRecordSchema(BaseModel):
    record_id: str = Field(
        ..., 
        json_schema_extra={"pii_classification": PIIClassification.NONE}
    )
    patient_email: str = Field(
        ..., 
        json_schema_extra={
            "pii_classification": PIIClassification.PERSONAL,
            "retention_period": timedelta(days=730).total_seconds(),
            " anonymization_strategy": "crypto_shredding"
        }
    )
    anamnesis_summary: str = Field(
        ..., 
        json_schema_extra={
            "pii_classification": PIIClassification.SPECIAL_CATEGORY,
            "requires_explicit_consent_scope": "medical_ai_processing",
            "encryption_at_rest": "envelope_kms_strict"
        }
    )

    @audit_trail(actor_source="jwt_sub", log_payload_hash=True)
    def save_record(self, context: dict) -> dict:
        # Der Decorator verhindert Ausführung ohne gültigen Consent-Kontext
        # und schreibt deterministisch in den WORM-Audit-Sink.
        return {"status": "persisted", "record_id": self.record_id}
```

---

### 12.2.2 Layer 1 — Agent Interface (API-Zeit)

Damit Software von KI-Agenten (sowohl plattforminternen Julyve-Agenten als auch externen Domänen-Agenten via Agent-to-Agent-Protokoll, A2A) sicher bedient werden kann, reicht eine klassische REST-API nicht aus. Layer 1 implementiert einen deterministischen, semantisch angereicherten Interaktions-Layer unter dem reservierten Namespace `/_agent/*`.

#### Architektur-Mechanismen
1. **Self-Description Endpoint (`GET /_agent/self`):** Liefert die vollständige maschinenlesbare Identität der Laufzeitinstanz inklusive Fähigkeiten (Capabilities), Abhängigkeiten, Version und aktuellem Compliance-Zustand (aus Layer 0).
2. **Semantic OpenAPI & A2A-Readiness:** OpenAPI-Spezifikationen werden mit LLM-optimierten System-Prompts, Vorbedingungen (Preconditions), Nachbedingungen (Postconditions) und Token-Kostenschätzungen pro Endpunkt generiert.
3. **Strukturierte Fehler-Taxonomie:** Kein unstrukturierter HTTP-500-Output. Jeder Fehler liefert einen deterministischen `remediation_hint`, der dem aufrufenden Agenten exakt mitteilt, wie er seinen Request korrigieren muss.
4. **Universal Dry-Run (`?dry_run=true`):** Jede zustandsverändernde Operation (`POST`, `PUT`, `PATCH`, `DELETE`) unterstützt einen Simulationsmodus. Dieser berechnet State-Diffs, prüft Berechtigungen und validiert Constraints, ohne Transaktionen zu committen.
5. **Intent-Based Execution (`POST /_agent/intent`):** Statt granulare CRUD-Aufrufe zu orchestrieren, kann ein autorisierter Agent einen deklarativen Intent übergeben, den die Software intern in transaktionssichere Einzelschritte übersetzt.

```
+---------------+                                      +-----------------------+
| Calling Agent |                                      | Agent-native Software |
+---------------+                                      +-----------------------+
        |                                                          |
        | 1. GET /_agent/self                                      |
        |--------------------------------------------------------->|
        |<---------------------------------------------------------|
        |    Returns: Capabilities, Compliance-Status, Intents     |
        |                                                          |
        | 2. POST /api/v1/records?dry_run=true                     |
        |--------------------------------------------------------->|
        |<---------------------------------------------------------|
        |    Returns: 422 SemanticError + remediation_hint         |
        |                                                          |
        | 3. POST /_agent/intent {"intent": "archive_expired_pii"} |
        |--------------------------------------------------------->|
        |<---------------------------------------------------------|
        |    Returns: ExecutionReceipt (Audit-Linked)              |
```

#### Code-Spezifikation (TypeScript — Layer 1 Interfaces & Responses)
```typescript
// Generiert für Layer 1: Agent Interface Contract

export interface AgentSelfDescription {
  artifact_id: string;              // Verknüpfung zu Ebene 1 EAM-Inventory
  version: string;                  // SemVer + Git-Commit-Hash
  togaf_lineage_ref: string;        // Referenz auf Ebene-2-Ursprungsmodell
  capabilities: {
    a2a_protocol_version: "1.0";
    supported_intents: Array<{
      intent_name: string;
      description: string;
      required_permissions: string[];
      destructive: boolean;
      requires_human_approval: boolean;
    }>;
  };
  compliance_status: {
    eu_ai_act_risk_class: "NONE" | "LIMITED" | "HIGH_RISK";
    fria_valid: boolean;
    dsgvo_pii_active: boolean;
    iso27001_baseline_enforced: boolean;
    last_compliance_self_check: string; // ISO-8601 Timestamp
  };
  dependencies: Array<{
    service_id: string;
    contract_version: string;
    status: "HEALTHY" | "DEGRADED" | "UNREACHABLE";
  }>;
}

export interface AgentStructuredError {
  error_code: string;               // z.B. "ERR_DSGVO_CONSENT_MISSING"
  error_category: "VALIDATION" | "COMPLIANCE_BLOCK" | "DEPENDENCY" | "AUTHZ" | "INTERNAL";
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  human_message: string;
  agent_remediation_hint: string;   // Anweisung für das LLM zur Selbstkorrektur
  retry_strategy: {
    retryable: boolean;
    backoff_seconds?: number;
    required_state_change_before_retry?: string;
  };
  trace_id: string;
}

export interface DryRunResponse<T> {
  dry_run: true;
  would_succeed: boolean;
  validation_errors: AgentStructuredError[];
  predicted_state_diff: {
    entities_created: number;
    entities_modified: number;
    entities_deleted: number;
    pii_fields_affected: string[];
  };
  estimated_cost_impact_eur?: number; // FinOps-Kopplung zu Ebene 0
  simulated_result?: T;
}
```

---

### 12.2.3 Layer 2 — Agent-Deployable (Deployment-Zeit)

Layer 2 abstrahiert den Bereitstellungsprozess vollständig vom darunterliegenden Orchestrator (kein Kubernetes-Lock-in) und erzwingt das **Human-in-the-Loop Approval Gate** als unverrückbare Sicherheitsbarriere.

#### Architektur-Mechanismen
1. **Orchestrator-neutrale Declarative Deployment Spec (ODDS):** Die Software beschreibt ihre Laufzeitanforderungen (Compute, Storage, Egress/Ingress-Regeln, Secrets, Compliance-Zonen) in einem kanonischen, plattformunabhängigen Format. Adapter auf Ebene 0 kompilieren diese Spec zur Laufzeit in das Zielsystem (z. B. Kubernetes, AWS ECS, Nomad, Bare-Metal/Systemd oder Serverless-Runtimes).
2. **Strikte Idempotenz:** Der Deployment-Trigger ist mathematisch idempotent: $f(x) = f(f(x))$. Ein zehnfacher Aufruf mit derselben Spec-Signatur führt exakt zum selben Infrastrukturzustand ohne Seiteneffekte.
3. **Two-Stage Human-Approval Gate:** Ein Agent kann ein Deployment niemals direkt exekutieren.
   * `POST /_agent/deploy/prepare` → Agent reicht Spec ein; System prüft Richtlinien, reserviert Ressourcen im Dry-Run, erstellt einen unveränderlichen (gehashten) Deployment-Plan und setzt den Status auf `PENDING_HUMAN_APPROVAL`.
   * `POST /_agent/deploy/approve` → Erfordert kryptografisch signierten Token eines menschlichen Principals (Rolle: *Release Approver* gemäß Ebene-1-Governance). Erst dieser Aufruf startet den Rollout.
4. **Auto-Rollback & Post-Deploy Health Gate:** Vor jeder Änderung wird ein atomarer Rollback-Snapshot erzeugt. Nach dem Rollout ruft der Deployment-Controller das interne Health-Gate auf. Schlägt dieses fehl oder werden Compliance-Invarianten verletzt, erfolgt ohne weitere Rückfrage der sofortige Auto-Rollback auf den letzten stabilen Snapshot.

```
+------------------+       +------------------------+       +--------------------+
| Deployment Agent |       | Layer 2 Deploy Engine  |       |   Human Approver   |
+------------------+       +------------------------+       +--------------------+
         |                             |                               |
         | 1. POST /_agent/deploy      |                               |
         |    (Submit Neutral Spec)    |                               |
         |---------------------------->|                               |
         |                             |-- [Validate Compliance & FinOps]
         |                             |-- [Create Snapshot & Plan Hash]
         |<----------------------------|                               |
         |    Return: PlanID (PENDING) |                               |
         |                             |                               |
         |                             | 2. Notify Approval Request    |
         |                             |------------------------------>|
         |                             |                               |
         |                             | 3. POST /_agent/deploy/approve|
         |                             |    (PlanID + Human MFA Token) |
         |                             |<------------------------------|
         |                             |                               |
         |                             |-- [Execute Idempotent Rollout]|
         |                             |-- [Run Post-Deploy HealthGate]|
         |                             |      |                        |
         |                             |      +--> [Pass]: Commit      |
         |                             |      +--> [Fail]: AutoRollback|
```

#### Spezifikation: Orchestrator-neutrale Deployment Spec (YAML)
```yaml
# Generiert durch Layer 2 Template: deployment.odds.yaml (Orchestrator-Neutral)
schema_version: "julyve.odds/v1"
artifact_ref: "urn:julyve:eam:artifact:patient-intake-service:v1.4.2"

compute:
  execution_model: "stateless_service" # Alternativen: batch_job, event_worker
  instances:
    min: 2
    max: 10
    scaling_metric: "cpu_utilization_75_pct"
  resources_per_instance:
    cpu_cores: 1.0
    memory_mb: 2048
    ephemeral_storage_mb: 512

networking:
  ingress:
    expose_internal: true
    expose_public: false
    protocol: "HTTPS_TLS13_STRICT"
    port: 8443
    agent_api_path_prefix: "/_agent"
  egress_allowlist:
    - target: "urn:julyve:eam:resource:postgres-medical-prod"
      port: 5432
      protocol: "TCP_TLS"
    - target: "urn:julyve:eam:resource:central-audit-sink"
      port: 443
      protocol: "HTTPS"
  default_egress_policy: "DENY_ALL" # ISO 27001 Network Segmentation Default

compliance_assertions:
  required_jurisdiction: ["EU-CENTRAL-1", "DE-FRA"] # DSGVO Geo-Fencing
  encryption_at_rest_kms_required: true
  soc2_logging_level: "FULL_AUDIT"
  iso27001_network_zone: "CONFIDENTIAL_TIER_1"

lifecycle_gates:
  human_approval_required: true
  approver_pillar_role: "TECHNICAL_OWNER" # Gemäß Ebene 1 4-Säulen-Ownership
  post_deploy_health_gate:
    endpoint: "GET /_agent/state"
    expected_status: "HEALTHY"
    verify_compliance_flags: true
    timeout_seconds: 30
    on_failure: "IMMEDIATE_AUTO_ROLLBACK"
```

---

### 12.2.4 Layer 3 — Agent-Operable (Laufzeit)

Nach erfolgreichem Deployment ermöglicht Layer 3 den autonomen Tag-2-Betrieb durch Ops- und FinOps-Agenten. Auch hier gilt die strikte Trennung: **Beobachtung und Datensicherung sind vollautonom; Eingriffe in Kapazität, Version oder Zustand unterliegen dem Human-Approval-Gate.**

#### Architektur-Mechanismen
1. **Structured State API (`GET /_agent/state`):** Liefert in Echtzeit Konfigurations-Drift, Gesundheitszustand, aktive Verbindungen, Latenz-Histogramme und den Status aller Upstream/Downstream-Dependencies.
2. **Proactive Dependency Vulnerability Signals:** Die Software führt eine eingebettete SBOM (Software Bill of Materials) mit und gleicht diese gegen CVE-Feeds ab. Bei Erkennung einer Schwachstelle emittiert sie aktiv ein strukturiertes Signal an Ebene 1/0.
3. **Capacity & FinOps Signals:** Die Software analysiert ihre eigenen Ressourcen-Trends (Memory-Growth, Request-Saturation) und berechnet proaktive Skalierungsempfehlungen, bevor SLAs gerissen werden.
4. **First-Class Backup & Restore API (`POST /_agent/backup`):** Ermöglicht Agenten das Auslösen applikationskonsistenter Backups (inkl. PII-Verschlüsselungs-Metadaten) per API-Call. Das Ergebnis enthält einen verifizierten Restore-Descriptor.
5. **Gated Mutating Ops (`update`, `heal`, `scale`, `rollback`):** Ein Ops-Agent kann Selbstheilungs-Routinen (z. B. Cache-Flush, Connection-Pool-Reset, Replica-Restart), Zero-Downtime-Updates (Rolling/Blue-Green) oder Skalierungen anfordern. Kritische Mutationen erzeugen analog zu Layer 2 einen *Action-Proposal*, der durch einen menschlichen Operator freigegeben werden muss.

#### Code-Spezifikation (Python — Layer 3 Runtime Endpoints)
```python
# Generiert durch Layer 3 Template: agent_operable_router.py
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from julyve.runtime.auth import verify_agent_identity, require_human_approval_token
from julyve.runtime.telemetry import get_sbom_cve_status, get_capacity_forecast
from julyve.runtime.backup import create_consistent_snapshot

router = APIRouter(prefix="/_agent")

class RuntimeStateResponse(BaseModel):
    status: str # "HEALTHY" | "DEGRADED" | "CRITICAL"
    config_hash: str
    config_drift_detected: bool
    active_cve_alerts: list[dict]
    capacity_signals: dict
    uptime_seconds: int

# 1. VOLLAUTONOM (Read-Only): Agent darf jederzeit abfragen
@router.get("/state", response_model=RuntimeStateResponse)
async def get_structured_state(agent=Depends(verify_agent_identity)):
    return RuntimeStateResponse(
        status="HEALTHY",
        config_hash="sha256:9f86d081884c7d659a2feaa0c55ad015",
        config_drift_detected=False,
        active_cve_alerts=get_sbom_cve_status(), # Proaktives CVE-Signaling
        capacity_signals=get_capacity_forecast(horizon_hours=24),
        uptime_seconds=864000
    )

# 2. VOLLAUTONOM (Non-Destructive Safety Action): Backup erstellen
@router.post("/backup")
async def trigger_backup(agent=Depends(verify_agent_identity)):
    snapshot = await create_consistent_snapshot(include_pii_kms_envelope=True)
    return {
        "backup_id": snapshot.id,
        "timestamp": snapshot.created_at,
        "integrity_hash": snapshot.sha256,
        "restore_endpoint": f"POST /_agent/restore/{snapshot.id}",
        "requires_human_approval_for_restore": True
    }

# 3. HUMAN-GATED (Mutating): Zero-Downtime Update / Scale / Rollback
@router.post("/update/propose")
async def propose_zero_downtime_update(target_version: str, strategy: str = "BLUE_GREEN", agent=Depends(verify_agent_identity)):
    proposal_id = f"prop-upd-{target_version}"
    # Registriert den Vorschlag in der Control Plane und benachrichtigt den Operator
    return {
        "proposal_id": proposal_id,
        "action": "UPDATE",
        "strategy": strategy,
        "status": "AWAITING_HUMAN_APPROVAL",
        "approval_endpoint": f"POST /_agent/update/approve/{proposal_id}"
    }

@router.post("/update/approve/{proposal_id}")
async def execute_approved_update(proposal_id: str, human_token=Depends(require_human_approval_token)):
    # Wird NUR ausgeführt, wenn kryptografischer Human-Approval-Token vorliegt
    return {"proposal_id": proposal_id, "status": "ROLLING_OUT_ZERO_DOWNTIME"}
```

---

## 12.3 Das Template-System: Architektur, Override & Versionierung

Die 4 Lifecycle-Layer sind keine Black-Box-Magie des Compilers, sondern basieren auf einem transparenten, hierarchischen **Code-Template-System**. Templates fungieren als standardisierter Startpunkt (Scaffolding mit eingebauter Governance), nicht als starre Zwangsjacke.

### 12.3.1 Die 7 Template-Kategorien

Jeder Code-Generierungslauf auf Ebene 2 assembliert das Zielartefakt aus **sieben** versionierten Template-Paketen — vier Lifecycle-Layer-Templates (äußerer Ring) und drei Core-Architektur-Templates (interne 3-Schichten-Struktur, siehe Abschnitt 12.1.1):

**Lifecycle-Layer-Templates (äußerer Ring):**
1. **`tpl-layer0-compliance`**: Annotationen, DB-Interceptoren, Audit-Sinks, PII-Scrubber, AI-Act-Metadaten-Header.
2. **`tpl-layer1-interface`**: `/_agent/self`-Generator, Dry-Run-Middleware, Semantic-Error-Handler, A2A-Adapter.
3. **`tpl-layer2-deploy`**: Orchestrator-neutrale ODDS-Manifeste, Idempotenz-Wrapper, Approval-Gate-Hooks.
4. **`tpl-layer3-operate`**: `/_agent/state`-Telemetrie, SBOM/CVE-Scanner-Hook, Backup-Controller, Self-Healing-Endpunkte.

**Core-Architektur-Templates (interne 3-Schichten, neu in v009):**
5. **`tpl-domain`**: Pydantic-Models (`datenmodell`), Use-Case-Klassen (`prozess`), Regel-Funktionen (`entscheidungstabelle`), Repository-ABC-Interfaces. Muss zu 100 % frei von Lifecycle-Abhängingkeiten bleiben.
6. **`tpl-infrastructure`**: SQLAlchemy/Prisma-Adapter, Redis-Clients, HTTP-Adapter (implementieren die ABC-Interfaces aus `tpl-domain`). Inkludiert `tpl-layer0-compliance` (PII-Encryption, Audit) und `tpl-layer3-operate` (Telemetrie-Hooks).
7. **`tpl-interface`**: FastAPI-Router, CLI-Commands, React-Views (optional), Dependency-Injection-Container. Inkludiert `tpl-layer1-interface` (mountet `/_agent/self` und `/_agent/intent` Router).

### 12.3.2 Kaskadierender Override-Mechanismus
Templates werden in einer vierstufigen Hierarchie vererbt und können auf jeder Ebene gezielt überschrieben werden (Template-Override):

```
+-------------------------------------------------------------------+
| Stufe 0: Julyve Core System Defaults (Unveränderliche Baseline)   |
+-------------------------------------------------------------------+
                                  | vererbt an
                                  v
+-------------------------------------------------------------------+
| Stufe 1: Tenant-Level Templates (z.B. AHD-weite Sicherheitsregeln)|
+-------------------------------------------------------------------+
                                  | überschreibt / erweitert
                                  v
+-------------------------------------------------------------------+
| Stufe 2: Workspace-Level Templates (Domänen-Spezifika, z.B. SaaS) |
+-------------------------------------------------------------------+
                                  | überschreibt / erweitert
                                  v
+-------------------------------------------------------------------+
| Stufe 3: Project / Artifact-Level Override (Lokale Anpassung)     |
+-------------------------------------------------------------------+
```

#### Schutz der Compliance-Floor-Invarianten (Guardrail gegen Downgrades)
Ein Override auf Projekt- oder Workspace-Ebene darf Funktionalität erweitern oder an spezifische Frameworks anpassen, aber **niemals regulatorische Mindestanforderungen (den Compliance Floor) deaktivieren**. 
* *Erlaubter Override:* Austausch des Standard-Backup-Treibers in Layer 3 durch einen projektspezifischen S3-Snapshotting-Mechanismus.
* *Blockierter Override:* Entfernen des `require_human_approval_token`-Decorators am Deployment-Endpunkt oder Deaktivieren des PII-Verschlüsselungs-Hooks für `special_category`-Felder.

Wird ein Override eingereicht, prüft der **Policy-Linter** vor dem Commit ins GitOps-Repository, ob die AST-Struktur (Abstract Syntax Tree) des überschriebenen Templates alle Pflicht-Assertions der Ebene 1 erfüllt. Schlägt dies fehl, verweigert Ebene 1 das *Quality Seal Gate*.

### 12.3.3 GitOps-Versionierung
Jedes Template und jeder Override wird als deklaratives Artefakt in Git versioniert. Ändert sich ein Tenant-Template (z. B. Verschärfung einer ISO-27001-Logging-Regel in `tpl-layer0-compliance` von `v1.2.0` auf `v1.3.0`), erkennt Julyve AI Studio automatisch alle abhängigen `code`-Artefakte auf Ebene 2 als *Out-of-Sync* und kann über einen Agenten Pull-Requests zur Aktualisierung der abgeleiteten Software-Systeme generieren.

---

## 12.4 Human-in-the-Loop Guardrails (Autonomie-Matrix)

Gemäß der verbindlichen Architekturentscheidung (AD-v009-02) ist die Grenze zwischen autonomer Agenten-Aktion und menschlicher Entscheidungsgewalt hart im Code der generierten Software verankert. Agenten agieren als hochgradig fähige *Vorbereiter, Analysten und Wächter*, während der Mensch bei zustands- oder kapazitätsverändernden Eingriffen die *exklusive Exekutivgewalt* behält.

| Lifecycle-Layer | Aktion / Endpunkt | Ausführungs-Modus | Rolle des Agenten | Rolle des Menschen (Principal) | Technischer Enforcement-Mechanismus |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Layer 0** *(Compliance)* | PII-Verschlüsselung, Audit-Logging, Retention-Löschung | **Vollautonom (Deterministisch)** | Überwacht Einhaltung über Compliance-Metriken. | Definiert Klassifizierung zur Design-Zeit im Datenmodell. | Code-Level Interceptor (nicht zur Laufzeit umgehbar). |
| **Layer 1** *(Interface)* | `GET /_agent/self` & Schema-Introspektion | **Vollautonom** | Liest Fähigkeiten, Compliance-Status und API-Semantik aus. | Keine Aktion erforderlich. | mTLS / Agent-Identity-JWT (Read-Scope). |
| **Layer 1** *(Interface)* | Schreibende API-Calls mit `?dry_run=true` | **Vollautonom** | Simuliert Aktionen, analysiert State-Diffs und Kostenfolgen. | Keine Aktion erforderlich. | Datenbank-Transaktions-Rollback auf Middleware-Ebene erzwungen. |
| **Layer 1** *(Interface)* | `POST /_agent/intent` (Nicht-destruktive Geschäftslogik) | **Autonom innerhalb Policy-Grenzen** | Führt reguläre fachliche Prozesse via A2A aus. | Definiert erlaubte Intents im TOGAF-Prozessmodell. | Policy-Engine + RBAC-Prüfung gegen Agenten-Manifest. |
| **Layer 2** *(Deploy)* | `POST /_agent/deploy/prepare` | **Autonom (Nur Vorbereitung)** | Erstellt Deployment-Plan, prüft FinOps-Budget & Compliance. | Keine Aktion bei Vorbereitung. | Erzeugt lediglich ein unveränderliches Plan-Objekt (`PENDING`). |
| **Layer 2** *(Deploy)* | `POST /_agent/deploy/approve` (Rollout in Produktion) | **STRIKT HUMAN-GATED** | **Gesperrt.** Agent darf diesen Endpunkt nicht aufrufen. | Prüft Plan-Diff und gibt Rollout per MFA-Signatur frei. | Kryptografische Signaturprüfung (`require_human_approval_token`). |
| **Layer 2** *(Deploy)* | Auto-Rollback bei Health-Gate-Failure | **Vollautonom (Notfall-Schutz)** | Überwacht Post-Deploy-Health-Gate und triggert Notfall-Revert. | Wird post-factum über fehlgeschlagenen Rollout informiert. | Interner Watchdog-Timer im Deployment-Controller. |
| **Layer 3** *(Operate)* | `GET /_agent/state`, CVE-Check, Capacity-Signals | **Vollautonom** | Kontinuierliches Monitoring, Anomalie-Erkennung. | Keine Aktion erforderlich. | Read-Only API ohne Seiteneffekte. |
| **Layer 3** *(Operate)* | `POST /_agent/backup` (Snapshot erzeugen) | **Vollautonom** | Triggert präventive Backups (z. B. vor Wartungsfenstern). | Keine Aktion erforderlich (nicht-destruktiv). | Rate-Limiting gegen Storage-Exhaustion; Read-Only auf Quell-DB. |
| **Layer 3** *(Operate)* | `POST /_agent/heal` (Level 1: Non-disruptive, z.B. Cache-Clear) | **Autonom innerhalb Policy** | Führt risikoarme Selbstheilung bei Degradation aus. | Definiert erlaubte Level-1-Heilungsaktionen im Template. | Whitelist-Prüfung im Self-Healing-Controller. |
| **Layer 3** *(Operate)* | `POST /_agent/update`, `/scale`, `/rollback`, `/restore` | **STRIKT HUMAN-GATED** | Erstellt Proposal (z. B. "Skaliere +4 Nodes wegen Lasttrend"). | **Muss Proposal explizit per Approval-Click bestätigen.** | 2-Phasen-Commit (`propose` → `approve` mit Human-Token). |

---

## 12.5 Compliance-Matrix (Regulatorisches Mapping auf die 4 Layer)

Durch die verbindliche Entscheidung (AD-v009-01), sowohl den europäischen Rechtsrahmen für den internen Einsatz (AHD: **EU AI Act + DSGVO**) als auch internationale Sicherheitsstandards für die externe SaaS-Vermarktung (**ISO 27001 + SOC2**) simultan abzudecken, ergibt sich folgende Verankerung der Controls in den vier Layern:

| Layer | EU AI Act (AHD & EU-Markt) | DSGVO / GDPR (Datenschutz) | ISO/IEC 27001:2022 (ISMS / SaaS) | SOC 2 Type II (Trust Services Criteria) |
| :--- | :--- | :--- | :--- | :--- |
| **Layer 0** *(Compliance DNA)* | **Art. 9 (Risikomanagement) & Art. 11 (Tech. Doku):** Fest einkompilierte `AIActMetadata` (Risk-Class, FRIA-Status, Conformity Assessment).<br>**Art. 12 (Aufzeichnungspflichten):** Automatischer Audit-Logger für alle KI-Entscheidungspfade. | **Art. 25 (Privacy by Design):** Schema-Level `pii_classification`.<br>**Art. 5 (Datenminimierung) & Art. 17 (Löschung):** Auto-generierte Retention-Worker & Crypto-Shredding.<br>**Art. 7 (Einwilligung):** Pre-Query Consent-Enforcer. | **A.8.24 (Kryptografie):** Erzwungene Feld- und Storage-Verschlüsselung.<br>**A.8.15 (Logging):** Unveränderliche WORM-Audit-Logs.<br>**A.5.34 (PII-Schutz):** Schutz personenbezogener Daten im Schema. | **CC6.1 & CC6.7 (Logical Access & Encryption):** Zugriffskontrolle und Verschlüsselung auf Datenebene.<br>**P1.0–P8.0 (Privacy Criteria):** Durchsetzung der Datenschutz-Metadaten im Code. |
| **Layer 1** *(Agent Interface)* | **Art. 13 (Transparenz) & Art. 14 (Menschliche Aufsicht):** `/_agent/self` legt Systemfähigkeiten und Grenzen offen; `?dry_run=true` erlaubt Vorabprüfung jeder Aktion vor Ausführung. | **Art. 15 (Auskunftsrecht) & Art. 20 (Datenübertragbarkeit):** Strukturierte semantische APIs ermöglichen automatisierte Extraktion von Betroffenendaten per Intent. | **A.8.26 (Anforderung an Anwendungssicherheit):** Strikte Input-Validierung, strukturierte Fehlerrückgabe ohne Stacktrace-Leaks. | **CC7.1 (System Operations):** Transparente Selbstbeschreibung und deterministische Fehlerbehandlung zur Vermeidung unkontrollierter Zustände. |
| **Layer 2** *(Agent-Deployable)* | **Art. 14 (Human Oversight) & Art. 15 (Robustheit):** **Human-Approval Gate** verhindert unkontrolliertes Ausrollen von KI-Modellen/Services; Auto-Rollback sichert Systemstabilität. | **Art. 44 ff. (Drittlandtransfer / Geo-Fencing):** Declarative Deployment Spec erzwingt `required_jurisdiction` (z. B. nur EU-Rechenzentren). | **A.8.32 (Änderungsmanagement):** Formales 2-Stufen-Deployment (`prepare` / `approve`) mit Audit-Trail.<br>**A.8.20 & A.8.22 (Netzwerksicherheit/Segmentierung):** Default-Deny Egress/Ingress in der Spec. | **CC8.1 (Change Management):** Nachweisbare menschliche Freigabe jeder Produktionsänderung inkl. Hash des Deployment-Plans und automatischem Health-Gate. |
| **Layer 3** *(Agent-Operable)* | **Art. 72 (Post-Market Monitoring):** Kontinuierliche Laufzeitüberwachung über `/_agent/state` und Meldung von Drift oder Anomalien. | **Art. 32 (Sicherheit der Verarbeitung — Verfügbarkeit & Belastbarkeit):** First-Class Backup/Restore-API (`/_agent/backup`) sichert Wiederherstellbarkeit nach Vorfällen. | **A.8.8 (Management technischer Schwachstellen):** Proaktives Dependency-CVE-Signaling zur Laufzeit.<br>**A.8.13 (Informationssicherung) & A.8.6 (Kapazitätsmanagement):** Backup-API & Capacity-Signals. | **CC7.2 & CC7.3 (Incident Detection & Vulnerability Mgmt):** Echtzeit-Signalisierung von CVEs und Config-Drift.<br>**A1.2 (Availability & Recovery):** Verifizierte Backup- und Zero-Downtime-Update-Prozesse. |

---

## 12.6 Integration in das Julyve 3-Ebenen-Modell

Das Konzept der Agent-native Software fügt sich nahtlos in die bestehende Drei-Ebenen-Architektur von Julyve AI Studio ein und schließt die Rückkopplungsschleife zwischen Entwurf (Ebene 2), Governance (Ebene 1) und Infrastruktur (Ebene 0).

```
+=============================================================================+
| EBENE 2: TOGAF KI-Entwicklungs- & Transformations-Layer                     |
|                                                                             |
|  [idee] -> ... -> [prozess] -> [datenmodell] -> [modul]                     |
|                                     |              |                        |
|                        (PII-Tags)   v              v  (Intents/Caps)        |
|                              +----------------------------+                 |
|                              |   CODE & TEST GENERATION   |                 |
|                              | Inkl. Layer 0, 1, 2, 3 Tpl |                 |
|                              +----------------------------+                 |
+=====================================|=======================================+
                                      |
                                      | 1. Artefakt-Registrierung & Verifikation
                                      v
+=============================================================================+
| EBENE 1: EAM Inventory & Governance                                         |
|                                                                             |
|  +-----------------------------------------------------------------------+  |
|  | QUALITY SEAL GATE                                                     |  |
|  |  - Prüft AST auf Layer-0 Compliance Floor (Kein unzulässiger Override)|  |
|  |  - Validiert `/_agent/self` Spec gegen die 12 kanonischen EA-Typen    |  |
|  |  - Verknüpft 4-Säulen-Ownership mit Layer-2/3 Approval-Rollen         |  |
|  +-----------------------------------------------------------------------+  |
+=====================================|=======================================+
                                      |
                                      | 2. Freigabe & ODDS-Übergabe (Human Gate)
                                      v
+=============================================================================+
| EBENE 0: Infrastructure & FinOps (RunEnvironment)                           |
|                                                                             |
|  +---------------------------+         +---------------------------------+  |
|  | Target Adapter Compiler   |         | Runtime Agent Fleet (Ops/FinOps)|  |
|  | Übersetzt Layer-2 ODDS in |-------->| Kommuniziert mit Layer 1 & 3:   |  |
|  | K8s / ECS / Nomad / VM    |         | /_agent/state, /backup, /deploy |  |
|  +---------------------------+         +---------------------------------+  |
+=============================================================================+
```

### Zusammenspiel der Ebenen im Detail:

1. **Ebene 2 (Ursprung der Layer-Metadaten):**
   * Die zehn TOGAF-Artefakttypen liefern die semantischen Rohdaten für die vier Layer.
   * Aus `datenmodell` werden die PII-Klassifizierungen und Retention-Regeln für **Layer 0** extrahiert.
   * Aus `prozess` und `entscheidungstabelle` werden die erlaubten fachlichen Intents und Dry-Run-Regeln für **Layer 1** generiert.
   * Aus `design` und `modul` werden die Abhängigkeiten und Ressourcengrenzen für **Layer 2** abgeleitet.
   * Der Schritt `code` kompiliert die Geschäftslogik zusammen mit den vier Template-Kategorien; der Schritt `test` generiert automatisch Compliance- und Agent-Interface-Verifikationstests (z. B. Test, ob ein Schreibzugriff ohne Consent-Token tatsächlich mit `ERR_DSGVO_CONSENT_MISSING` abgewiesen wird).

2. **Ebene 1 (Governance, Ownership & Quality Seal Gate):**
   * Bevor ein generiertes Software-Artefakt als deploybar gilt, muss es das **Quality Seal Gate** auf Ebene 1 passieren. Das Gate verifiziert maschinell, dass alle vier Layer intakt sind und kein Template-Override gegen den Compliance Floor verstoßen hat.
   * Die **12 kanonischen EA-Standard-Typen** im EAM-Inventory aktualisieren ihren Zustand dynamisch über den Endpunkt `GET /_agent/self` (Layer 1) und `GET /_agent/state` (Layer 3). Es gibt keine veraltete Architektur-Dokumentation mehr, da das Inventar die laufende Software direkt befragt.
   * Das **4-Säulen-Ownership-Modell** auf Ebene 1 definiert deterministisch, welche natürlichen Personen die Berechtigung besitzen, die **Human-Approval Gates** in Layer 2 (`deploy/approve`) und Layer 3 (`update/approve`, `scale/approve`) auszulösen.

3. **Ebene 0 (RunEnvironment & FinOps):**
   * Ebene 0 nimmt die orchestrator-neutrale Deployment Spec (ODDS) aus **Layer 2** entgegen und übersetzt sie über austauschbare Infrastruktur-Adapter in die konkrete Zielumgebung (Cloud, On-Premise, Hybrid).
   * Die FinOps-Engine auf Ebene 0 konsumiert die `Capacity Signals` aus **Layer 3** sowie die Kostenschätzungen aus den `Dry-Run`-Antworten von **Layer 1**, um Kostenanomalien präventiv zu verhindern und Skalierungsvorschläge wirtschaftlich zu bewerten, bevor sie einem Menschen zur Freigabe vorgelegt werden.

---

## 12.7 Architekturentscheidungen (Architecture Decision Records)

Die Gestaltung von Kapitel 12 basiert auf vier verbindlichen strategischen Architekturentscheidungen (ADs), die für alle Komponenten ab v009 Gültigkeit besitzen.

---

### AD-v009-01: Dualer Compliance-Scope (EU AI Act + DSGVO sowie ISO 27001 + SOC2) im Standard-Template
* **Status:** Verbindlich entschieden (Julian)
* **Kontext:** Julyve AI Studio wird einerseits intern für AHD-Anwendungsfälle im streng regulierten europäischen Raum eingesetzt, andererseits als SaaS-Plattform bzw. zur Generierung von SaaS-Produkten für externe Enterprise-Kunden vermarktet.
* **Entscheidung:** Layer 0 bis Layer 3 implementieren simultan sowohl die europäischen Rechtsanforderungen (EU AI Act, DSGVO) als auch die internationalen B2B-Sicherheits- und Audit-Standards (ISO/IEC 27001:2022, SOC2 Trust Services Criteria) als nicht-optionale Baseline in den Standard-Templates.
* **Begründung & Konsequenzen:** Eine nachträgliche Zertifizierung oder Nachrüstung von SOC2/ISO-Controls für den SaaS-Vertrieb führt in der Praxis zu teuren Refactorings. Durch die Verankerung beider Welten in der Template-DNA ist jedes generierte Artefakt sofort sowohl im europäischen Gesundheits-/Behördenkontext als auch im internationalen Enterprise-SaaS-Markt auditierbar einsetzbar.

---

### AD-v009-02: Human-in-the-Loop als unverrückbare Guardrail bei Deployment und kritischen Laufzeit-Mutationen
* **Status:** Verbindlich entschieden (Julian)
* **Kontext:** KI-Agenten sind in der Lage, Deployments, Updates und Skalierungen selbstständig zu planen und auszuführen. Vollautonome Änderungen an Produktionssystemen bergen jedoch erhebliche operative, finanzielle (FinOps) und haftungsrechtliche Risiken (insb. unter EU AI Act Art. 14).
* **Entscheidung:** Agenten dürfen Deployments (Layer 2) sowie kritische Laufzeit-Eingriffe wie Updates, Rollbacks, Restores und Skalierungen (Layer 3) ausschließlich **vorbereiten und vorschlagen** (`propose`/`prepare`). Die tatsächliche Ausführung erfordert technisch zwingend ein kryptografisch verifiziertes Approval eines autorisierten Menschen (`approve`). Lediglich lesende Operationen (`state`, `self`, `dry_run`) und nicht-destruktive Schutzmaßnahmen (`backup`, Auto-Rollback bei Health-Gate-Failure) laufen vollautonom.
* **Begründung & Konsequenzen:** Dieses Prinzip ("Agent prepares, Human decides") maximiert die Effizienzgewinne durch KI-Automatisierung (der Mensch muss keine Skripte schreiben oder Logs korrelieren, sondern prüft einen fertigen, validierten Plan), wahrt aber zu 100 % die menschliche Letztverantwortung und verhindert unkontrollierte Kaskadenfehler durch halluzinierende oder fehlkonfigurierte Agenten.

---

### AD-v009-03: Strikte Orchestrator-Unabhängigkeit (Kein Kubernetes-Lock-in)
* **Status:** Verbindlich entschieden (Julian)
* **Kontext:** Moderne Cloud-Native-Architekturen setzen häufig implizit Kubernetes (K8s) inklusive spezifischer CRDs und Helm-Charts voraus. Viele Zielumgebungen (z. B. schlanke Edge-/On-Premise-Installationen, Serverless-PaaS oder spezifische Kunden-Infrastrukturen) nutzen jedoch kein Kubernetes.
* **Entscheidung:** Die generierte Software und ihr Layer-2-Deployment-Template sind strikt orchestrator-neutral. Anstelle von K8s-Manifesten generiert Layer 2 eine kanonische, deklarative Spezifikation (*Orchestrator-Neutral Declarative Deployment Spec*, ODDS). Erst die Zielumgebung auf Ebene 0 (`RunEnvironment`) übersetzt diese Spec über austauschbare Treiber in das konkrete Zielsystem (Kubernetes, Docker Compose/Swarm, AWS ECS, HashiCorp Nomad oder Bare-Metal).
* **Begründung & Konsequenzen:** Die auf Ebene 2 generierte Software bleibt über Jahre hinweg portabel und frei von Infrastruktur-Lock-in. Ein Wechsel des Orchestrators auf Ebene 0 erfordert keinerlei Änderung am generierten Applikationscode oder dessen Layer-2-Spezifikation.

---

### AD-v009-04: Template-basierte Generierung mit hierarchischer Änderbarkeit (Startpunkt statt Zwangsjacke)
* **Status:** Verbindlich entschieden (Julian)
* **Kontext:** Standardisierte Code-Generatoren scheitern in der Praxis oft daran, dass sie Entwicklern bei Sonderfällen keine Eingriffsmöglichkeiten bieten ("Black-Box-Generator") oder dass manuelle Änderungen beim nächsten Generierungslauf überschrieben werden.
* **Entscheidung:** Die vier Lifecycle-Layer werden über ein offenes, GitOps-versioniertes Template-System realisiert. Templates sind pro Tenant, pro Workspace und pro Projekt überschreibbar (Template-Override). Die generierten Layer liegen als lesbarer, modifizierbarer Quellcode vor. Einzig der regulatorische Mindeststandard (Compliance Floor) wird über das Quality Seal Gate auf Ebene 1 gegen Deaktivierung geschützt.
* **Begründung & Konsequenzen:** Entwicklungsteams erhalten mit der ersten Code-Generierung eine sofort produktionsreife, vollwertige Referenzimplementierung aller vier Layer, behalten aber die volle architektonische Flexibilität, das Verhalten für spezifische Domänenanforderungen kontrolliert und revisionssicher anzupassen.