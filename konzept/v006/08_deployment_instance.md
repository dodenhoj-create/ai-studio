> **⚠️ DEPRECATED — Superseded by `10_kanban_deployment_overall.md`**
> Inhalte vollständig integriert und radikal vereinfacht.

# Julyve v006 — Konzept-Erweiterung: DeploymentInstance (24. Typ)

**Datum:** 09.11.2026  
**Autor:** Gemini Argon (Senior Enterprise Architect & Product Strategist)  
**Status:** Architektur-Entwurf & Validierung  
**Referenz:** Erweiterung zu `00_zielbild.md`, `01_eam_datenmodell.md`, `03_ki_entwicklung.md`

---

## TEIL 1: Architektonische Validierung (Argon-Review)

Julians Erkenntnis trifft den wunden Punkt klassischer EAM-Systeme: LeanIX & Co. verwechseln den **Bauplan** (Logische Applikation) mit dem **Gebäude** (Laufende Instanz). Wenn Julyve Entwicklung, Deployment und Betrieb in einem Closed-Loop vereinen will, reicht das bestehende 23-Typen-Modell nicht aus.

Hier ist die kritische Prüfung der 10 Kernfragen aus Enterprise-Architektur-Sicht:

### 1. Knoten (24. Typ) vs. Angereicherte Edge (`relApplicationToRunEnvironment`)
**Urteil: Der 24. Knoten-Typ ist zwingend erforderlich. Der Edge-Ansatz bricht.**
*   **Warum die Edge bricht:** In unserem Graph-Modell (PostgreSQL `architecture_edges`) können Kanten keine ausgehenden Kanten zu anderen Knoten haben (kein Hypergraph). 
*   **Das reale Szenario:** Eine `DeploymentInstance` (z. B. *KI-Portal v1.1-test*) läuft auf einer `RunEnvironment` (*Test-Cluster*), nutzt dort aber eine spezifische `ITComponent` (*PostgreSQL v15 Instanz B*) und wird von einem spezifischen `code`-Knoten (*Commit a1b2c3*) gespeist. Zudem hängen an einer Instanz spezifische Telemetrie-Daten, Drift-Metriken und eigene Kosten (FinOps). Eine Edge kann diese sternförmigen Beziehungen nicht abbilden. `DeploymentInstance` ist eine "Reified Relationship" (vergegenständlichte Beziehung) und muss ein First-Class-Node sein.

### 2. Ebenen-Zuordnung (Wo lebt `DeploymentInstance`?)
**Urteil: Ebene 0 (`LAYER_0_INFRA`). Keine neue Ebene 0.5!**
*   **Begründung:** Eine neue Ebene "0.5" bricht das mentale Modell, unsere SQL-Constraints und die UI-Filterlogik wegen eines einzigen Typs. 
*   **Warum nicht Ebene 1 (EAM)?** EAM ist logisch, abstrakt und geschäftszentriert. Dort lebt die "Application".
*   **Warum nicht Ebene 2 (Execution)?** Ebene 2 beschreibt den *Weg zur Software* (Design, Code, Test).
*   **Warum Ebene 0 (Infra & FinOps)?** Ebene 0 ist die **physische/virtuelle Realität** (Runtime). Eine `DeploymentInstance` ist ein laufender Container, ein Pod, eine VM oder ein Serverless-Deployment. Sie verbraucht CPU/RAM, verursacht Cloud-Kosten (FinOps!) und wirft Logs. Damit wird Ebene 0 vom reinen "RunEnvironment-Layer" zum vollwertigen **"Runtime & Infrastructure Layer"** mit 2 Typen (`RunEnvironment`, `DeploymentInstance`).

### 3. Lifecycle-Klasse
**Urteil: Bestehende Klasse A (Temporal Asset) ist ausreichend, erfordert aber operatives Feintuning im `custom_fields`-Status.**
*   Wir führen **keine Klasse E** ein, um die State-Machine-Komplexität niedrig zu halten.
*   Eine `DeploymentInstance` durchläuft auf EAM-Ebene genau Klasse A:
    *   `PLAN`: Deployment ist in der Pipeline geplant / angekündigt.
    *   `PHASE_IN`: Deployment läuft gerade (Canary, Blue/Green, Container starten).
    *   `ACTIVE`: Instanz läuft stabil und bedient Traffic.
    *   `PHASE_OUT`: Instanz wird abgelöst (Draining).
    *   `END_OF_LIFE`: Instanz wurde terminiert / gelöscht (Historisierung).
*   *Ergänzung:* Der technische Echtzeit-Status (`RUNNING`, `CRASH_LOOP`, `STOPPED`) gehört **nicht** in den Architektur-Lifecycle, sondern in das JSONB-Feld `operational_status` (gefüttert durch Health-Checks/Drift-Detector).

### 4. Hierarchie-Pfad (`ltree`) & Das Multi-Homing-Dilemma
**Urteil: Option B — `DeploymentInstance` ist im `ltree` ein direktes Kind von `RunEnvironment`!**
*   **Die Lösung für Julians Vision:** Julian will den Drill-Down: *IT-Landschaft → RunEnvironment → Was läuft dort?*. 
*   Eine logische `Application` kann auf 5 `RunEnvironments` laufen (Multi-Homing) – sie kann also im `ltree` (der nur *einen* Parent erlaubt) niemals unter der `RunEnvironment` hängen.
*   Aber: Eine `DeploymentInstance` (z. B. *Pod XY auf Prod-Cluster*) existiert physisch **genau in einer** `RunEnvironment`!
*   **Der `ltree`-Pfad:** `root.<ws>.RunEnvironment.<env_uuid>.DeploymentInstance.<deploy_uuid>`
*   **Die Brücke:** Die Verbindung zur logischen `Application` (`root.<ws>.Application.<app_uuid>`) erfolgt über die gerichtete Graph-Edge `relApplicationToDeployment`. Damit haben wir eine saubere **physische Baum-Hierarchie** (für Julians Infrastruktur-Drilldown) und eine **logische Graph-Verknüpfung** (für die Applikations-Sicht)!

### 5. Closed-Loop-Integration & Rollbacks
**Urteil: Entkopplung von Build und Run.**
*   **Alt:** `code` → `DEPLOYED_PRODUCTION` → setzt `Application` direkt auf `ACTIVE`. (Zu naiv, da Test-Deployments die App fälschlicherweise aktivieren würden).
*   **Neu:** 
    1. `code` + `test` (`TEST_PASSED`) triggern die Erstellung/Aktualisierung einer `DeploymentInstance`.
    2. Die `DeploymentInstance` geht auf `ACTIVE`.
    3. **Nur wenn** die zugehörige `RunEnvironment` vom Typ `PRODUCTION` ist, triggert dies den Übergang der logischen `Application` auf `ACTIVE` (und das Projekt-Board auf `BOARD_VERIFIED`).
*   **Rollback:** Ein Rollback auf v1.0.0 erzeugt keinen neuen Knoten, sondern reaktiviert die bestehende `DeploymentInstance` v1.0.0 (`END_OF_LIFE` → `ACTIVE`) und setzt die fehlerhafte v1.1.0 auf `END_OF_LIFE` (inkl. Incident-Flag).

### 6. Drift-Check (Soll vs. Ist)
**Urteil: Massiver Architektur-Gewinn.**
*   Ohne `DeploymentInstance` wusste der Drift-Detector nur: *"Auf dem Server läuft irgendein Container namens ki-portal"*.
*   Mit `DeploymentInstance` prüft der Agent auf dem Docker-Host/K8s-Cluster das laufende Image-Tag/Commit-Hash (`v1.1.2-hotfix`) gegen das im Knoten `DeploymentInstance` dokumentierte `version_tag` (`v1.1.0`). 
*   Abweichung = **Version Drift** (Jemand hat am EAM/CI-CD vorbei manuell gepatcht!).

### 7. LeanIX-Import (Abwärtskompatibilität)
**Urteil: Automatische Generierung von "Implicit Instances".**
*   Wenn LeanIX-Daten importiert werden, gibt es dort oft nur Applikationen (oder IT-Komponenten als Server-Ersatz).
*   Findet der Importer eine Verknüpfung zwischen `Application` und `RunEnvironment`, legt er automatisch eine **Default-DeploymentInstance** an: Name = `<App-Name> (Default Instance)`, Version = `unknown/legacy`, `is_implicit = true`. So bricht die UI-Hierarchie für Bestandsdaten niemals.

### 8. Multi-Tenant & Ownership
**Urteil: Trennung von Business- und Betriebshoheit.**
*   Logische `Application`: Gehört dem **Business Owner** (Fachbereich) und **Application Owner** (Architekt/Product Owner).
*   `DeploymentInstance`: Gehört dem **IT Operations Owner (DevOps/SRE)** und ggf. dem **AI Owner** (wenn die Instanz durch den Julyve KI-Agenten autonom deployed wurde). Das erlaubt granulare RBAC-Rechte: Ein Entwickler darf auf `aistudio-test` eine `DeploymentInstance` erstellen, aber nur der Ops-Owner auf `aistudio-prod-prod`.

### 9. UI-Auswirkungen (Canvas & Tree)
**Urteil: Zwei dedizierte Ansichten (Lenses) im selben Graphen.**
*   Julians Wunsch (*Wurzel → RunEnv → Apps*) ist die **Infrastructure Lens (Physischer Baum)**. Da `DeploymentInstance` im `ltree` unter `RunEnvironment` hängt, zeigt der Drill-Down unter dem Rechenzentrum sofort alle dort laufenden Instanzen (inkl. App-Icon und Versions-Badge).
*   Klickt der User auf eine Instanz, kann er über die Edge zur **Logischen Applikation** springen (oder in die **Application Lens** wechseln, die alle Instanzen unter der App gruppiert).

### 10. Alternativen-Prüfung
*   *Alternative A (ITComponent mit category=deployment):* **Abgelehnt.** `ITComponent` ist für Drittanbieter-Basissoftware (Postgres, NGINX, Hardware) gedacht. Eigene App-Releases damit zu vermischen, zerstört das LeanIX-Mapping.
*   *Alternative B (Sub-Type von Application):* **Abgelehnt.** Würde bedeuten, dass 5 Deployments als 5 Applikationen im EAM-Katalog gezählt werden (Lizenz- und Metrik-Chaos).
*   *Alternative C (Separate SQL-Tabelle außerhalb des Graphen):* **Abgelehnt.** Wenn es kein Knoten in `architecture_nodes` ist, können wir keine Standard-Edges (`architecture_edges`) von `code` oder zu `ITComponent` ziehen und der Canvas-Renderer (AntV G6 / React Flow) benötigt komplexe Sonderlogik.

---

## TEIL 2: Konzept-Ausarbeitung (Spezifikation v006.1)

### 1. Das erweiterte 3-Ebenen-Modell (24 Typen)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ EBENE 1: EAM INVENTORY & GOVERNANCE LAYER (12 Typen - Logisch / Fachlich)   │
│ Objective | ITArchitecture | BusinessCapability | Process | UserGroup       │
│ Project | Application | Interface | DataObject | ITComponent | Provider ... │
└──────────────────┬──────────────────────────────────────────────────────────┘
                   │
                   │  [relApplicationToDeployment] (Logische App hat Instanzen)
                   ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ EBENE 0: RUNTIME, INFRASTRUCTURE & FINOPS LAYER (2 Typen - Physisch / Real) │
│ • RunEnvironment (Wo läuft es? Azure, AWS, Local Docker, On-Prem)           │
│   └──► DeploymentInstance (NEU: Was läuft konkret? Release, Container, Pod) │
└──────────────────▲──────────────────────────────────────────────────────────┘
                   │
                   │  [relCodeToDeployment] (Build erzeugt Instanz)
                   │
┌──────────────────┴──────────────────────────────────────────────────────────┐
│ EBENE 2: TOGAF KI-ENTWICKLUNGS-LAYER (10 Typen - Engineering / Build)       │
│ idee → konzept → design → datenmodell/modul → code → test                   │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

### 2. Typ-Definition: `DeploymentInstance`

*   **Node Type:** `DeploymentInstance`
*   **Layer:** `LAYER_0_INFRA`
*   **Lifecycle-Klasse:** `CLASS_A_TEMPORAL` (`PLAN` → `PHASE_IN` → `ACTIVE` → `PHASE_OUT` → `END_OF_LIFE`)
*   **Beschreibung:** Repräsentiert ein konkretes, versioniertes Release/Build einer logischen `Application`, das auf einer spezifischen `RunEnvironment` ausgeführt wird.

#### Spezifische Attribute (in `custom_fields` JSONB):

| Feldname | Typ | Pflicht | Beschreibung / Beispiel |
| :--- | :--- | :---: | :--- |
| `version_tag` | `string` | Ja | SemVer oder Release-Name (z. B. `"v1.0.0"`, `"v1.1.0-dev"`, `"latest"`) |
| `environment_stage` | `enum` | Ja | `PROD`, `STAGING`, `TEST`, `DEV`, `DR` (Disaster Recovery) |
| `commit_hash` | `string` | Nein | Git SHA-1/SHA-256 Hash des deployten Codes (z. B. `"a1b2c3d4"`) |
| `artifact_uri` | `string` | Nein | Docker-Image / Paket-Pfad (z. B. `"registry.julyve.local/ki-portal:1.0.0"`) |
| `deployed_at` | `timestamp` | Nein | Zeitpunkt des letzten erfolgreichen Deployments (ISO-8601) |
| `deployed_by` | `string` | Nein | User-UUID oder `"JULYVE_AI_PIPELINE"` |
| `operational_status` | `enum` | Ja | Echtzeit-Status: `RUNNING`, `STARTING`, `STOPPED`, `DEGRADED`, `CRASH_LOOP`, `UNKNOWN` |
| `replica_count` | `integer` | Nein | Anzahl der laufenden Instanzen/Pods (Skalierung, z. B. `3`) |
| `endpoint_url` | `string` | Nein | Konkrete URL dieser Instanz (z. B. `"https://test.ki-portal.intern"`) |
| ` allocated_cost_monthly` | `numeric` | Nein | Direkte FinOps-Kosten dieser Instanz in EUR/Monat |
| `drift_status` | `enum` | Ja | `IN_SYNC`, `VERSION_DRIFT`, `CONFIG_DRIFT`, `MISSING_IN_RUNTIME`, `UNTRACKED` |
| `is_implicit` | `boolean` | Ja | `true`, wenn automatisch durch LeanIX-Import/Migration generiert (Default: `false`) |

---

### 3. SQL-DDL & Datenbank-Anpassungen

```sql
-- ============================================================================
-- MIGRATION v006.1: Einführung von DeploymentInstance (24. Knoten-Typ)
-- ============================================================================

BEGIN;

-- 1. Layer-Constraint aktualisieren (DeploymentInstance in LAYER_0_INFRA aufnehmen)
ALTER TABLE architecture_nodes DROP CONSTRAINT IF EXISTS chk_layer_type_consistency;

ALTER TABLE architecture_nodes ADD CONSTRAINT chk_layer_type_consistency CHECK (
    (layer = 'LAYER_0_INFRA' AND node_type IN (
        'RunEnvironment', 
        'DeploymentInstance' -- NEU: 24. Typ
    )) OR
    (layer = 'LAYER_1_EAM' AND node_type IN (
        'Objective', 'Application', 'ITComponent', 'Interface', 'BusinessCapability', 'Process',
        'TechnicalStack', 'Provider', 'DataObject', 'ITArchitecture', 'UserGroup', 'Project'
    )) OR
    (layer = 'LAYER_2_EXECUTION' AND node_type IN (
        'idee', 'attribut', 'konzept', 'design', 'prozess',
        'entscheidungstabelle', 'datenmodell', 'modul', 'code', 'test'
    ))
);

-- 2. Lifecycle-Class Constraint aktualisieren (DeploymentInstance -> CLASS_A_TEMPORAL)
ALTER TABLE architecture_nodes DROP CONSTRAINT IF EXISTS chk_lifecycle_class_consistency;

ALTER TABLE architecture_nodes ADD CONSTRAINT chk_lifecycle_class_consistency CHECK (
    (lifecycle_class = 'CLASS_A_TEMPORAL' AND node_type IN (
        'RunEnvironment', 'DeploymentInstance', 'Application', 'ITComponent', 
        'Interface', 'TechnicalStack', 'Provider', 'DataObject'
    )) OR
    (lifecycle_class = 'CLASS_B_STRUCTURAL' AND node_type IN (
        'Objective', 'BusinessCapability', 'Process', 'UserGroup'
    )) OR
    (lifecycle_class = 'CLASS_C_GOVERNANCE' AND node_type IN (
        'ITArchitecture', 'Project'
    )) OR
    (lifecycle_class = 'CLASS_D_ENGINEERING' AND layer = 'LAYER_2_EXECUTION')
);

-- 3. JSONB-Validierungs-Constraint für DeploymentInstance Pflichtfelder
ALTER TABLE architecture_nodes ADD CONSTRAINT chk_deployment_instance_fields CHECK (
    node_type != 'DeploymentInstance' OR (
        custom_fields ? 'version_tag' AND
        custom_fields ? 'environment_stage' AND
        custom_fields ? 'operational_status'
    )
);

-- 4. Performance-Index für schnelle Versions- und Drift-Abfragen
CREATE INDEX IF NOT EXISTS idx_nodes_deployment_version 
ON architecture_nodes ((custom_fields->>'version_tag')) 
WHERE node_type = 'DeploymentInstance';

CREATE INDEX IF NOT EXISTS idx_nodes_deployment_drift 
ON architecture_nodes ((custom_fields->>'drift_status')) 
WHERE node_type = 'DeploymentInstance';

COMMIT;
```

---

### 4. Neue Edge-Typen & Beziehungs-Matrix

Die alte Kante `relApplicationToRunEnvironment` wird als **deprecated** markiert und durch eine präzise Dreiecksbeziehung ersetzt:

| Edge-Typ (`edge_type`) | Source Node | Target Node | Kardinalität | Semantik / Bedeutung |
| :--- | :--- | :--- | :---: | :--- |
| **`relRunEnvToDeployment`** | `RunEnvironment` | `DeploymentInstance` | 1 : N | Physisches Hosting: RunEnv hostet diese Instanz (deckongsgleich mit `ltree` Parent-Child). |
| **`relApplicationToDeployment`** | `Application` | `DeploymentInstance` | 1 : N | Logische Instanziierung: App wird durch dieses Release repräsentiert. |
| **`relCodeToDeployment`** | `code` | `DeploymentInstance` | N : M | Build-Traceability: Dieser Code-Stand wurde in diese Instanz kompiliert/deployed. |
| **`relDeploymentToITComponent`** | `DeploymentInstance` | `ITComponent` | N : M | Laufzeit-Abhängigkeit: Instanz nutzt spezifische DB/Cache/Broker-Komponente. |

---

### 5. Hierarchie-Pfad (`ltree`) & Zwei-Sichten-Architektur

Um Julians Anforderung ("Wurzel = IT-Landschaft → Drill-Down RunEnv → darunter die Apps") nativ und performant per `ltree` zu unterstützen, wird `DeploymentInstance` physisch unter der `RunEnvironment` eingehängt.

#### Das `ltree` Schema in der Datenbank:
*   **RunEnvironment:** `root.ws_<id>.RunEnvironment.<env_uuid>`
*   **DeploymentInstance:** `root.ws_<id>.RunEnvironment.<env_uuid>.DeploymentInstance.<deploy_uuid>`
*   **Logische Application:** `root.ws_<id>.Application.<app_uuid>`
*   **KI-Entwicklung (Ebene 2):** `root.ws_<id>.Application.<app_uuid>.idee.<idee_uuid>...`

#### Sicht 1: Die Infrastruktur-Sicht (Julians Haupt-Drill-Down / Physischer Baum)
*Datenquelle: Reiner `ltree`-Scan (`hierarchy_path <@ 'root.ws_1.RunEnvironment'`) + Join über `relApplicationToDeployment` für den App-Namen.*

```
🌍 IT-Landschaft (Workspace Root)
│
├── 🖥️ RunEnvironment: "aistudio-prod (Prod)" [ACTIVE]
│   ├── 🚀 DeploymentInstance: "KI-Entwicklungsportal @ v1.0.0" [RUNNING | PROD]
│   │   ├── 🔗 Gehört zu Logischer App: "KI-Entwicklungsportal"
│   │   └── 🧱 Nutzt ITComponent: "PostgreSQL 15 Prod-Cluster"
│   └── 🚀 DeploymentInstance: "FinOps-Collector @ v2.4.1" [RUNNING | PROD]
│
└── 🧪 RunEnvironment: "aistudio-test (Test)" [ACTIVE]
    └── 🚀 DeploymentInstance: "KI-Entwicklungsportal @ v1.1.0-dev" [RUNNING | TEST]
        ├── 🔗 Gehört zu Logischer App: "KI-Entwicklungsportal"
        └── ⚠️ Drift-Status: VERSION_DRIFT (Container meldet v1.1.1-dirty)
```

#### Sicht 2: Die Applikations-Sicht (Product Owner & EAM Lens / Logischer Baum)
*Datenquelle: `ltree` ab `Application` + Graph-Traversierung über `relApplicationToDeployment`.*

```
📦 Logische Application: "KI-Entwicklungsportal" [ACTIVE] (Business Case & EAM-Hülle)
│
├── 🧠 KI-Entwicklung (Ebene 2 - über ltree unter Application)
│   └── 💡 idee: "Multi-Tenant RBAC"
│       └── 📄 konzept → 🎨 design → 💻 code (Commit: a1b2c3d) → ✅ test [TEST_PASSED]
│
└── 🌐 Aktive Deployments (Ebene 0 - über Edge relApplicationToDeployment)
    ├── 🚀 v1.0.0 (PROD) ──► läuft auf: 🖥️ aistudio-prod (Prod) [Seit 14 Tagen]
    └── 🚀 v1.1.0-dev (TEST) ──► läuft auf: 🧪 aistudio-test (Test) [Seit 2 Std.]
```

---

### 6. Angepasster Closed-Loop-Trigger (PostgreSQL Trigger-Logik)

Der Closed-Loop wird durch `DeploymentInstance` deutlich präziser, da wir jetzt zwischen Test-Deployments und Produktions-Go-Lives unterscheiden können:

```
[Ebene 2: code + test (TEST_PASSED)]
       │
       ▼ (CI/CD Pipeline oder KI-Deployer erstellt Knoten)
[Ebene 0: DeploymentInstance (PHASE_IN -> ACTIVE)]
       │
       ├──► Läuft auf RunEnvironment (stage = 'TEST')
       │    └──► Logische Application bleibt in 'PLAN' oder 'PHASE_IN'
       │
       └──► Läuft auf RunEnvironment (stage = 'PROD')
            ├──► Setzt bisherige PROD-DeploymentInstance auf 'END_OF_LIFE'
            ├──► Setzt Ebene 2 (idee..code) auf 'DEPLOYED_PRODUCTION'
            ├──► Setzt Logische Application (Ebene 1) auf 'ACTIVE'
            └──► Setzt Project / ITArchitecture auf 'BOARD_VERIFIED'
```

```sql
-- Trigger-Funktion für den neuen Closed-Loop bei Aktivierung einer DeploymentInstance
CREATE OR REPLACE FUNCTION trg_fn_deployment_closed_loop()
RETURNS TRIGGER AS $$
DECLARE
    v_app_id UUID;
    v_env_stage TEXT;
BEGIN
    -- Nur feuern, wenn eine DeploymentInstance auf ACTIVE wechselt
    IF NEW.node_type = 'DeploymentInstance' AND NEW.lifecycle_status = 'ACTIVE' 
       AND (OLD.lifecycle_status IS DISTINCT FROM 'ACTIVE') THEN

        v_env_stage := NEW.custom_fields->>'environment_stage';

        -- Finde die zugehörige logische Application
        SELECT source_id INTO v_app_id
        FROM architecture_edges
        WHERE target_id = NEW.id AND edge_type = 'relApplicationToDeployment'
        LIMIT 1;

        -- Wenn es ein PROD-Deployment ist -> Closed Loop auf Ebene 1 & 2 durchschlagen!
        IF v_env_stage = 'PROD' AND v_app_id IS NOT NULL THEN
            
            -- 1. Andere aktive PROD-Instanzen derselben App auf PHASE_OUT/END_OF_LIFE setzen
            UPDATE architecture_nodes n
            SET lifecycle_status = 'END_OF_LIFE',
                custom_fields = jsonb_set(n.custom_fields, '{operational_status}', '"STOPPED"'),
                updated_at = NOW()
            FROM architecture_edges e
            WHERE e.source_id = v_app_id 
              AND e.target_id = n.id
              AND e.edge_type = 'relApplicationToDeployment'
              AND n.id != NEW.id
              AND n.lifecycle_status = 'ACTIVE'
              AND n.custom_fields->>'environment_stage' = 'PROD';

            -- 2. Logische Application auf ACTIVE setzen (falls noch in PLAN oder PHASE_IN)
            UPDATE architecture_nodes
            SET lifecycle_status = 'ACTIVE', updated_at = NOW()
            WHERE id = v_app_id AND lifecycle_status IN ('PLAN', 'PHASE_IN');

            -- 3. Verknüpfte Ebene-2 Code-Artefakte auf DEPLOYED_PRODUCTION setzen
            UPDATE architecture_nodes n
            SET lifecycle_status = 'DEPLOYED_PRODUCTION', updated_at = NOW()
            FROM architecture_edges e
            WHERE e.source_id = n.id 
              AND e.target_id = NEW.id 
              AND e.edge_type = 'relCodeToDeployment';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_deployment_closed_loop
AFTER UPDATE OF lifecycle_status ON architecture_nodes
FOR EACH ROW EXECUTE FUNCTION trg_fn_deployment_closed_loop();
```

---

### 7. UI- & Canvas-Konzept (AntV G6 / React Flow)

Um die Übersichtlichkeit im Canvas trotz des neuen Knotentyps zu wahren, führen wir **"Compound Nodes" (Container-Knoten)** und **"View Modes"** ein:

1.  **Infrastruktur-Drill-Down (Standard-Startansicht nach Julians Vorgabe):**
    *   **Level 0 (Root):** Zeigt die `RunEnvironments` als große Cluster-Boxen (z. B. *aistudio-prod Prod*, *Azure West Europe*).
    *   **Level 1 (Klick auf RunEnvironment):** Die Box klappt auf (Sub-Graph). Darin liegen die `DeploymentInstances` als Karten.
    *   **Karten-Design (`DeploymentInstance`):** Zeigt prominent den Namen der **Logischen App**, darunter als Pill-Badge die `version_tag` (`v1.0.0`) und einen pulsierenden Punkt für `operational_status` (Grün = `RUNNING`, Rot = `CRASH_LOOP`, Gelb = `VERSION_DRIFT`).
    *   **Vorteil:** Für den User fühlt es sich so an, als lägen die Apps im Rechenzentrum, architektonisch sieht er aber die präzisen Releases!
2.  **Kontext-Menü auf der Karte:**
    *   *"Gehe zu Logischer App (EAM-Akte)"* → Fokussiert den `Application`-Knoten.
    *   *"Zeige deployten Code (Ebene 2)"* → Öffnet den Trace zum `code`-Knoten.
    *   *"Vergleiche mit Test-Instanz"* → Diff-View zwischen `v1.0.0` (Prod) und `v1.1.0-dev` (Test).

---

### 8. API-Endpoints (REST Erweiterungen)

Neue bzw. angepasste Endpoints im Backend (`/api/v1/...`):

*   `POST /api/v1/deployments/register`
    *   **Zweck:** Webhook für CI/CD-Pipelines (GitHub Actions, GitLab CI, Julyve AI Deployer).
    *   **Payload:** `{ "app_id": "...", "run_env_id": "...", "version_tag": "v1.1.0", "stage": "TEST", "commit_hash": "a1b2c3", "code_node_id": "..." }`
    *   **Logik:** Erstellt automatisch den `DeploymentInstance`-Knoten im richtigen `ltree` unter der `RunEnvironment` und zieht alle 3 Kanten (`relRunEnvToDeployment`, `relApplicationToDeployment`, `relCodeToDeployment`).
*   `GET /api/v1/environments/{env_id}/deployments`
    *   **Zweck:** Liefert alle laufenden Instanzen einer Umgebung inkl. aufgelöster App-Namen für den schnellen UI-Drill-Down.
*   `POST /api/v1/deployments/{deploy_id}/heartbeat`
    *   **Zweck:** Empfängt Telemetrie- und Drift-Daten vom Infrastruktur-Agenten (setzt `operational_status` und prüft auf `VERSION_DRIFT`).

---

### 9. Daten-Migration (Bestandsdaten in Test-DB überführen)

Aktuell existieren in der Datenbank **26 `relApplicationToRunEnvironment`-Edges** (sowie 355 Apps und 57 RunEnvs). Diese werden verlustfrei in das neue Modell migriert:

```sql
-- ============================================================================
-- DATEN-MIGRATION: Konvertiere bestehende 26 Edges in echte DeploymentInstances
-- ============================================================================

DO $$
DECLARE
    r RECORD;
    v_new_deploy_id UUID;
    v_clean_deploy_id TEXT;
    v_new_ltree ltree;
    v_env_stage TEXT;
BEGIN
    FOR r IN 
        SELECT 
            e.id AS edge_id,
            e.workspace_id,
            app.id AS app_id,
            app.name AS app_name,
            env.id AS env_id,
            env.name AS env_name,
            env.hierarchy_path AS env_path
        FROM architecture_edges e
        JOIN architecture_nodes app ON e.source_id = app.id AND app.node_type = 'Application'
        JOIN architecture_nodes env ON e.target_id = env.id AND env.node_type = 'RunEnvironment'
        WHERE e.edge_type = 'relApplicationToRunEnvironment'
    LOOP
        v_new_deploy_id := gen_random_uuid();
        v_clean_deploy_id := replace(v_new_deploy_id::text, '-', '_');
        
        -- ltree Pfad unter der RunEnvironment konstruieren
        v_new_ltree := r.env_path || ('DeploymentInstance.' || v_clean_deploy_id)::ltree;
        
        -- Stage heuristisch aus dem RunEnv-Namen ableiten
        IF r.env_name ILIKE '%test%' OR r.env_name ILIKE '%dev%' THEN
            v_env_stage := 'TEST';
        ELSIF r.env_name ILIKE '%stag%' THEN
            v_env_stage := 'STAGING';
        ELSE
            v_env_stage := 'PROD';
        END IF;

        -- 1. Neuen DeploymentInstance Knoten anlegen
        INSERT INTO architecture_nodes (
            id, workspace_id, name, node_type, layer, 
            lifecycle_class, lifecycle_status, hierarchy_path, custom_fields
        ) VALUES (
            v_new_deploy_id,
            r.workspace_id,
            r.app_name || ' (' || v_env_stage || ' Instance)',
            'DeploymentInstance',
            'LAYER_0_INFRA',
            'CLASS_A_TEMPORAL',
            'ACTIVE',
            v_new_ltree,
            jsonb_build_object(
                'version_tag', 'v1.0.0-legacy',
                'environment_stage', v_env_stage,
                'operational_status', 'RUNNING',
                'drift_status', 'IN_SYNC',
                'is_implicit', true,
                'migrated_from_edge_id', r.edge_id
            )
        );

        -- 2. Kante: Logische Application -> DeploymentInstance
        INSERT INTO architecture_edges (id, workspace_id, source_id, target_id, edge_type)
        VALUES (gen_random_uuid(), r.workspace_id, r.app_id, v_new_deploy_id, 'relApplicationToDeployment');

        -- 3. Kante: RunEnvironment -> DeploymentInstance
        INSERT INTO architecture_edges (id, workspace_id, source_id, target_id, edge_type)
        VALUES (gen_random_uuid(), r.workspace_id, r.env_id, v_new_deploy_id, 'relRunEnvToDeployment');

        -- 4. Alte direkte Kante löschen
        DELETE FROM architecture_edges WHERE id = r.edge_id;
        
    END LOOP;
END $$;
```

---

## Fazit & Empfehlung

Die Einführung von `DeploymentInstance` als **24. Knoten-Typ auf Ebene 0 (`LAYER_0_INFRA`)** ist der **fehlende Schlussstein** in der Julyve v006 Architektur:

1. **Julians UI-Vision wird ohne Hacks erfüllbar:** Der `ltree` unter `RunEnvironment` liefert eine echte, physische Drill-Down-Hierarchie (*IT-Landschaft → Rechenzentrum → Laufende Releases*), ohne dass logische Applikationen dupliziert werden müssen.
2. **Überlegenheit gegenüber LeanIX:** Julyve trennt sauber zwischen dem fachlichen Asset (`Application`) und der technischen Laufzeit-Realität (`DeploymentInstance`).
3. **Echter Closed-Loop:** KI-generierter Code (Ebene 2) deployed nicht mehr abstrakt "in eine App", sondern erzeugt konkrete, versionierte Instanzen auf Test- und Prod-Umgebungen (Ebene 0), die wiederum den Reifegrad des EAM-Portfolios (Ebene 1) automatisiert steuern.