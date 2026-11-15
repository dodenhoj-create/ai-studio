# Konzept: Grafische Prozess-Modellierung in Julyve AI Studio — **VALIDIERT** (Argon-Review)

**Version:** 1.1 (validiert gegen v007-Gesamtkonzept, v006-EAM-Datenmodell und Live-Code `prod/app`)
**Datum:** 15.11.2026
**Status:** Geprüft & ergänzt — ersatzbereit für die DraftVersion 1.0
**Validiert von:** Hermes Agent (Argon-Rolle) gegen:

| Quelle | Datei |
|---|---|
| Prozess-Konzept (Draft 1.0, 14.11.2026) | `C:/Data/temp/prozess_modellierung_konzept_v007.md` |
| v007 Master-Spezifikation (12.11.2026) | `konzept/v007/julyve_ai_studio_gesamtkonzept_v007.md` |
| v006 EAM-Datenmodell (07.11.2026) | `konzept/v006/01_eam_datenmodell.md` |
| **Live-Code Backend** | `AI-Studio/prod/app/backend/routers/eam.py` (3.354 Zeilen) |
| **Live-Code Frontend** | `AI-Studio/prod/app/frontend/package.json`, `src/TopNav.tsx` |

> ⚠️ **Wichtige Vorbemerkung zur Quelle:** Das Draft-Dokument ist auf der Festplatte **unvollständig** (verifiziert: 226 Zeilen / 9.224 Bytes; bricht mitten im Satz in § 4.3 ab, MD5 `35711a4f…`). Die Abschnitte § 5 (API-Endpoints), § 6 (Phasen-Plan) und § 7 (offene Fragen) fehlen physisch; die Review-Fragen wurden aus dem Review-Auftrag rekonstruiert. Dieses validierte Dokument ergänzt die fehlenden Abschnitte daher vollständig neu.

---

# TEIL A — VALIDIERUNGSBERICHT

## A.1 Gesamt-Urteil

**Grün mit Auflagen.** Der Architektur-Ansatz (JSONB-Graph im `Process`-Node, keine neuen Tabellen, React-Flow-Wiederverwendung) ist **richtig und ohne harte Konflikte** gegenüber v007/v006 und dem Live-Code. Es gibt **keinen einzigen blockierenden Konflikt** mit properties/revision/RLS — aber **12 präzisierbare Schwächen** (z. B. properties-Replace-Semantik, rev-Handling, doppelte Link-Buchhaltung), die vor der Implementierung in das Konzept übernommen werden müssen. Der Phasen-Plan (1–2 Tage MVP) bleibt realistisch.

**Gehaltene Verifikation (Live-Code statt Annahme):**

| Behauptung des Konzepts | Live-Code-Befund | Verdict |
|---|---|---|
| React Flow (@xyflow/react v12) bereits im Einsatz | `frontend/package.json`: `"@xyflow/react": "^12.3.0"`, `"dagre": "^0.8.5"` — bereits produktiv (DataFlowDiagram, HLD) | ✅ stimmt |
| `node_type='Process'` „bereits im System" | `eam.py:1851–1855` — `Process` in der `LAYER_1_EAM`-Whitelist von `POST /api/eam/nodes`; `eam.py:942` — Lifecycle-Klasse B (`Objective, BusinessCapability, Process, UserGroup`) | ✅ stimmt |
| `PATCH /api/eam/nodes/{id}` als Endpoint | Existiert (`eam.py:2077`) — aber: **rev ist Pflichtfeld** (`NodeUpdate.rev`, `eam.py:68`) und wirft bei Abweichung **409** (`eam.py:2091–2096`) | ✅ existiert, rev-Pflicht fehlt im Konzept |
| `POST /api/eam/edges` als Endpoint | Existiert (`eam.py:2405`), Unique-Violation → 409, Properties ebenfalls envelope-verschlüsselt | ✅ existiert (Re-Use, nicht neu) |
| JSONB-Spalte `properties` | `eam.py:367, 2119–2127` — Live-Code nutzt **`properties`** (nicht `custom_fields` wie v007 Kap. 10.1 verlangt!) | ⚠️ Konzept passt zum Live-Code, widerspricht aber der Master-Spec-Nomenklatur |
| Eigener Nav-Button „zwischen Inventory und Landscape" | `TopNav.tsx:4,21–24` — Live-Nav: `Dashboards \| Inventory \| Reports \| Diagrams \| AI Studio \| More` — **es gibt keinen „Landscape"-Eintrag** | ⚠️ Referenzpunkt korrigieren: „nach Inventory, vor Reports" |
| Edge-Types `relProcessTo*` | **Keine einzige `relProcess*`-Kante oder -Whitelist** in `backend/migrations/*.sql` gefunden | ⚠️ Edge-Types sind neu; Kanon-Richtung & Validierung müssen definiert werden |
| Bestehende Process-Instanzen | 56 Objekte = 28 Apps + 11 ITC + 7 Interfaces + 5 Provider + 5 BC → **0 Process-Instanzen** | ✅ kein Migrationsrisiko; Editor muss leeren Graph sauber handhaben |

---

## A.2 Beantwortung der 7 Review-Fragen

### (1) Passt die JSONB-Graph-Speicherung zum bestehenden Datenmodell? — **JA (Empfehlung bestätigt, 3 Auflagen)**

Der JSONB-Ansatz folgt exakt dem v007-Kanon („Der Graph ist Zustand" — Kapitel 00, `architecture_nodes.custom_fields/properties` als JSONB-Spalte, RFC-6902-Revisionslog in `architecture_node_revisions`). Konfliktprüfung:

- **RLS:** Kein Konflikt. RLS-Policies (`workspace_id`-Check + `init_request_context()` mit `SET LOCAL`, v006 § 4 / v007 Kap. 1.5) greifen auf Zeilenebene — der JSONB-Inhalt erbt den Schutz automatisch. Keine neue Policy nötig.
- **Revisionen:** Kein Konflikt, sondern ein **Vorteil**: 1 Prozess = 1 Node = 1 Revision mit RFC-6902-Diff. Ein Graph-Reload ist atomar; keine Fragmentierung der Historie über hunderte Sub-Nodes.
- **Verschlüsselung (DSGVO):** Bonus-Effekt — Properties laufen im Live-Code durch `_feldverpacke_wert` (Envelope-Verschlüsselung, MT Phase 4, `eam.py:2125`). Prozessgraphs (task-Namen können personenbezogen sein) sind damit automatisch im DSGVO-Envelope abgedeckt — Sub-Node-Tabellen bräuchten eigene Verkapselung.
- **Node-Kontingente (neues Argument aus v007 Kap. 5.1):** Prozesse zählen aufs EAM-Knoten-Limit Ebene 1 (Free = 25, Starter = 100 …). Sub-Nodes würden **20 Knoten pro Prozess** verbrennen; JSONB verbraucht **exakt 1**. Das allein entscheidet die Frage praktisch.

**Die 3 Auflagen (präzisierbar im Live-Code verifiziert):**

1. **Replace-Semantik:** `PATCH /api/eam/nodes/{id}` ersetzt `properties` **komplett** (`eam.py:2124`: `properties = $p_idx` mit dem gesamten Payload). Ein Editor, der nur `process_graph` sendet, würde alle übrigen Properties (z. B. `lx_*`, `gdprAndCompliance`-Blöcke) **löschen**. → Fix: dedicated `PATCH /api/eam/processes/{id}`, der server-seitig merged (siehe A.2.5), oder kodierbare Regel „Read-Merge-Write des kompletten properties-Objekts".
2. **Rev-Pflicht:** `NodeUpdate.rev` ist Pflicht (`eam.py:68`). Der Editor muss bei jedem Speichern `rev` senden und 409 sauber auflösen („Neu laden / Überschreiben"-Dialog). MVP reicht rev-basiertes Last-Write-Wins; kein Merge-UI nötig.
3. **Verschlüsselter Envelope:** Bei aktivem Tenant-Key (`crypto.backend_aktiv() == 'config'`) ist der Graph-JSONB im Envelope verpackt — SQL-Zugriffe auf Graph-Inhalt (`properties->'process_graph'->...`) sind dann **nicht möglich**. Filter auf Task-Labels/Assignees müssen App-Level sein. Für MVP irrelevant, sollte aber im Konzept dokumentiert sein, damit später niemand einen GIN-Ausdruck-Index plant, der unter Verschlüsselung stumm läuft.

### (2) Sind die 6 BPMN-artigen Node-Types ausreichend? — **JA für MVP, mit definiertem Erweiterungspfad**

Start, End, UserTask, ServiceTask, XOR- und AND-Gateway decken ~80 % der EAM-typischen Prozessdarstellungen. **Definierter Erweiterungspfad (Phase 3), kein MVP-Blocker:**

| Fehlender Typ | Bedarf | Aufnahme-Empfehlung |
|---|---|---|
| **TimerEvent** (intermediate) | `properties.sla` („24h") wird bereits modelliert — Zeitdauer/Warteschritte fehlen im Canvas | Phase 3, hoch |
| **Subprozess-Verweis** | `process_type: teilprozess` existiert — ein Prozess-Element, das auf ein **anderes L1-Process-Node** verweist, statt nested JSONB (entspricht LeanIX-Denke: Verweis statt Duplikat) | Phase 3, hoch — als Edge `relProcessToProcess` |
| **DataObject-Annotation** | Der Plattform-Typ `DataObject` existiert — BPMN-Datenassoziations-Pfeile machen Prozesse im EAM wesentlich aussagekräftiger („welches System speichert hier was") | Phase 3, mittel |
| **InclusiveGateway** (OR) | Selten, XOR+AND deckt die meisten Fälle; als data-Flag „oder" am XOR-Node notfalls abbildbar | Phase 3, niedrig |
| Error-/Message-End, ManualTask | Als `data`-Attribute auf EndEvent/Task abbildbar (kein eigener React-Node nötig) | optional, nicht typisieren |

**Keine neuen Typen für MVP.** Die 6 Komponenten sind richtig gewählt: geringe Komplexität, klare Semantik, Erweiterbarkeit über `type`-String im JSONB ohne Migration (neue Typen sind additive `type`-Werte).

### (3) Eigener Nav-Button vs. Landscape-Integration? — **Eigener Button: JA (Empfehlung bestätigt), Referenzpunkt korrigieren**

Die Live-TopNav ist `Dashboards | Inventory | Reports | Diagrams | AI Studio | More ▾` (`TopNav.tsx:4`) — **es gibt keinen „Landscape"-Eintrag**; der Landscape Explorer lebt unter Diagrams. Die Begründung für einen eigenen Button ist nonetheless richtig und wird durch drei Fakten **gestärkt**:

1. Der Prozess-Editor ist ein **Datenmodell-Editor** (zustandsbehaftet, Properties-Panel, Palette), kein reines Diagramm-View. Die Diagrams-Modes (DataFlow, FreeDraw, HLD, HLD-Phoenix) sind Canvas-Views über EAM-Kanten — der Prozess-Editor zeigt einen **JSONB-Subgraphen**, kein `architecture_edges`-Layout. Eine Integration dort würde das View- Modell brechen.
2. **Tiefe Integration gibt es gratis dazu:** Als L1-Node erscheint jeder Prozess automatisch in Inventory (AG Grid, Facette `node_type=Process`), Global Search (Trigram-Index, Migration 0005) und later in Facetten/Dashboards — ohne Extra-Kabel. Die Landscape-Integration über „Landscape graphen enthält Process-Nodes" funktioniert automatisch über die bestehenden Graph-Queries.
3. Produktwert & Free-Viewer-Hebel (v007 Kap. 0.3/5.1): ein eigener sichtbarer Bereich „Prozesse" ist ein Demo- und Differenzierungsfeature; versteckt unter Diagrams wäre es verschwendet.

**Korrektur:** Nav-Text im Konzept ändern von „zwischen Inventory und Landscape" in: **`🔄 Prozesse` nach `📋 Inventory`, vor `📈 Reports`** — Route `#/processes` im bestehenden Hash-Routing-Muster (Live-Code nutzt Hash-Routen; das v007-Kapitel-02-/w/{slug}/-URL-Anchoring ist ein separates Migrations-Thema, das dieser Feature nicht einführen sollte).

### (4) Konflikte mit dem bestehenden Process-Node-Typ? — **KEINE (mit 3 Disambiguierungsregeln)**

- `node_type='Process'` (L1, Klasse B) vs. `node_type='prozess'` (L2 „Micro-Workflow", Klasse D, TOGAF)` — beide existieren und **müssen getrennt bleiben**. L1 `Process` = modellierter Produktionsprozess (dieses Feature); L2 `prozess` = Entwicklungsbaum-Artefakt. Regel für UI: Search- und Inventory-Anzeigen zeigen den Layer-Badge (L1 vs. L2), damit Nutzer nicht „Prozess" doppelt sehen.
- **DB-Constraint:** `chk_layer_type_consistency` (v007 Kap. 1.1) erlaubt `Process` nur mit `layer='LAYER_1_EAM'` — der Editor darf hart codiert nur diese Kombination senden (Backend-Whitelist `eam.py:1851` prüft das zusätzlich).
- **Lifecycle:** Klasse B (`PLAN → ACTIVE → PHASE_OUT → END_OF_LIFE`) — das Konzept nennt nur `ACTIVE / PLAN / PHASE_OUT`, **`END_OF_LIFE` fehlt**; validierte Version ergänzt dies. Backend setzt für nicht-Klasse-C-Typen Default `PLAN` (eam.py:1874) — konsistent.
- **Kein Migrationsrisiko:** Aktuell existieren **0 Process-Instanzen** (56 bestehende Objekte sind 28 App + 11 ITC + 7 IF + 5 Provider + 5 BC). Der Editor muss leere `process_graph`-Objekte sauber behandeln (Empty-State), aber niemand kann Legacy-Daten verlieren.

**Kein neuer Node-Typ nötig.** Empfehlung (bestehender Typ) bestätigt.

### (5) Sind die API-Endpoints konsistent mit dem bestehenden eam.py-Router? — **GRÖSSTENTEILS, mit Endpoint-Korrektur**

Router-Prefix `/api/eam` (eam.py:47) stimmt. Aber zwei der 4 im Draft genannten Endpoints **existieren bereits** (Re-Use, nicht neu — positiv gemeint, im Draft aber als „neu" deklariert): `PATCH /api/eam/nodes/{id}` und `POST /api/eam/edges`. Das validierte Endpoint-Set (Kapitel 5 des Konzepts):

| # | Endpoint | Status | Zweck |
|---|---|---|---|
| 1 | `GET /api/eam/processes?workspace_id=…` | **NEU** | Liste (paginiert, Metadaten + Graph-Preview-Booleans) |
| 2 | `POST /api/eam/processes` | **NEU** | Node + initialer Graph **atomar in einer Transaktion** (`_eam_conn`-Kontext), plus `hierarchy_path`-Ableitung (ltree: `root.<ws>.Process.<uuid>`) und Cache-Invalidierung (`eam_cache.invalidate_workspace`) |
| 3 | `GET /api/eam/processes/{id}` | **NEU** | Full-Graph-JSON (properties dekodiert; Envelope-Entpackung existiert bereits in `_row_zu_dict`) |
| 4 | `PATCH /api/eam/processes/{id}` | **NEU** | Graph + Meta **in einer Transaktion**, rev-basiert (409-Konvention wie eam.py:2091), Server-Merge in `properties` (verhindert den Replace-Datenverlust), server-seitige Graph-Validierung |
| 5 | `DELETE /api/eam/processes/{id}` | **NEU** | Soft-Delete (Konvention `deleted_at IS NULL`, siehe eam.py:2416) + Kaskaden-Cleanup der `relProcessTo*`-Edges in derselben Transaktion |

**Weiterhin Re-Use (nicht neu):** `PATCH /api/eam/nodes/{id}` (nur für Metadaten ohne Graph, wie Name/Desc via Inventory), `POST /api/eam/edges` (für EAM-Level-Links `relProcessTo*`), `GET /api/eam/search`, `GET /api/eam/inventory`.

**Edge-Types:** `relProcessToApplication`, `relProcessToITComponent` (und später `relProcessToProcess`) existieren heute **nicht** in der Edge-Validierung. Nachzuliefern: Eintrag in die Edge-Gültigkeits-Matrix (Live-Code: `RaiseError → 400` via DB-Trigger, eam.py:2445) **und** Entscheidung der Kanon-Richtung — LeanIX-Kanon wäre `relApplicationToProcess` (App besitzt Prozess); Empfehlung: **der bestehenden LeanIX-Parität folgen** (`relApplicationToProcess`, Richtung Application → Process), damit der 1-Klick-LeanIX-Importer (Business-Tier) kantenkompatibel bleibt. Wenn die bestehende AHB-Matrix (73 Live-Kanten) bereits eine Prozesskante hat, diese Richtung übernehmen; sonst Kanon neu deklarieren und im Master-Spec-Delta (A.3) festhalten.

### (6) Fehlt etwas im Phasen-Plan? — **JA (Original-Phasen-Plan ist in der Quelle nicht vorhanden; validierte Fassung ergänzt)**

Der Draft bricht vor dem Phasen-Plan ab. Die validierte Fassung (Kapitel 6) ergänzt alle Punkte, die aus Master-Spec- und Live-Code-Pflichten folgen — die wichtigsten Ergänzungen gegenüber einem „nur-Editor"-Plan:

- **Server-seitige Graph-Validierung in Phase 1** (genau 1 StartEvent, ≥ 1 EndEvent, referentielle Integrität der Edge-IDs) — sonst landen kaputte Graphen im JSONB.
- **rev/409-UX** (Konflikt-Dialog) in Phase 1 — wegen `NodeUpdate.rev`-Pflicht.
- **Envelope-/Crypto-Test** bei aktivem Tenant-Key (Prozess speichern/laden unter `config`-Backend).
- **E2E-Journey im Zero-Token-System** (v007 Kap. 9): 10 → 11 Journeys; `#/processes` mit `X-E2E-Mock-LLM`-Header-Konvention anläuten. Ab Phase 2 verpflichtend.
- **Quality Seal & Business-Owner-Pflicht:** `Process` hat **Pflicht-BO** für Seal-`APPROVED` (v007 Kap. 1.4); das Properties-Panel muss Owner-Auswahl anbieten, sonst kann die Instanz das Siegel nie erreichen.
- **hierarchy_path** (ltree) — POST-Muster ableiten wie `POST /nodes` es erwartet.
- **Master-Spec-Delta** als explizites Deliverable (Single Source of Truth v007 — der Nav, API-, Journey- und Edge-Zuwachs muss im Gesamtkonzept nachgezogen werden, sonst Drift).
- **Node-Kontingente** (v007 Kap. 5.1) — Prozesse zählen aufs L1-Limit; im Pricing-UI-Kontext sichtbar machen.
- **Cache-Invalidierung** — neue Endpoints müssen `eam_cache.invalidate_workspace` aufrufen (Konvention aus eam.py:2449), sonst stale Landscape/Inventory-Ansichten.

### (7) Die 4 offenen Fragen des Konzepts — **klare Empfehlungen**

| # | Frage | Empfehlung | Kern-Begründung |
|---|---|---|---|
| 1 | JSONB-Graph vs. Sub-Nodes | **JSONB-Graph** ✅ | 24-Typen-Kanon & LeanIX-Parität (keine BPMN-Elemente als Fact Sheets); RLS/Revision/Envelope erben sich; Kontingente: 1 Node statt 20 pro Prozess; atomare RFC-6902-Historie |
| 2 | Eigener Nav-Button vs. Landscape-Integration | **Eigener Button** ✅ (Position: nach Inventory) | Editor ≠ View; Tiefe Integration (Inventory, Search, Facetten) entsteht automatisch als L1-Node; Demo-/Differenzierungswert |
| 3 | `node_type='Process'` (bestehend) vs. neuer Typ | **Bestehender Typ** ✅ | Bereits in Layer-Whitelist & Klasse B verankert; kein Constraint-Umbau; 0 Bestandsinstanzen; Disambiguierung zur L2-`prozess` über Layer-Badge |
| 4 | Token-Simulation in Phase 1? | **Nein → Phase 4** ✅ | MVP-Wert = Modellieren & Verknüpfen; Simulation braucht ein validiertes Graph-Modell; keine E2E-Journey für Phase 1 nötig |

---

## A.3 Stärken, Schwächen, Risiken

**Stärken (S+):**

| # | Stärke |
|---|---|
| S+1 | **Null-Schema-Ansatz**: keine neuen Tabellen → RLS, Revisionslog, 4-Säulen-Ownership, Quality Seal, Global Search (Trigram), Inventory/Facetten, `eam_cache`-Invalidierung, DSGVO-Envelope-Verschlüsselung funktionieren ohne Extra-Wiring |
| S+2 | Tech-Stack exakt passend: `@xyflow/react ^12.3.0` + `dagre` sind bereits produktiv im Frontend; Custom-Nodes & Palette-Muster von DataFlowDiagram übernehmbar |
| S+3 | `node_type='Process'` ist in Backend-Whitelist und Lifecycle-Klasse B bereits verankert — Backend-Änderung reduziert sich auf 5 dedicated Endpoints |
| S+4 | 1 Prozess = 1 Node = 1 Revision → saubere, atomare RFC-6902-Historie |
| S+5 | Klare Nicht-Ziele (keine Execution-Engine, kein BPMN-2.0-Vollstandard, keine Swimlanes) — schützt das 1–2-Tage-MVP |
| S+6 | Kein Bestandsdaten-Veränderungsrisiko (0 Process-Instanzen) |
| S+7 | JSONB verbraucht exakt 1 Node auf das v007-Knotenlimit (Sub-Nodes: ~20/Prozess) |

**Schwächen (S−) mit Fixes:**

| # | Schwäche | Fix |
|---|---|---|
| S−1 | Doppel-Buchhaltung: `properties.linked_applications[]`/`it_systems[]` (JSONB) UND `relProcessTo*`-Edges | **Edges als kanonische Quelle**; JSONB-Arrays streichen. `task.data.linked_application` bleibt Graph-Annotation; Server spiegelt sie beim Speichern in Edges (Single-Write-Path) |
| S−2 | properties-Replace-Semantik ignoriert (`eam.py:2124` full-replace) | Dedicated `PATCH /processes/{id}` mit Server-Merge (Kap. 5) |
| S−3 | rev-Pflicht/409 nicht adressiert | Editor sendet `rev` bei jedem Speichern; Konflikt-Dialog (Kap. 4.5) |
| S−4 | Status `END_OF_LIFE` fehlt (Klasse-B-Lifecycle) | Status-Liste in § 3.1 ergänzt |
| S−5 | `hierarchy_path` fehlt in Feldtabelle | In § 3.1 ergänzt (ltree-Pflicht, POST-Muster) |
| S−6 | `schema_version` für `process_graph` fehlt | `"schema_version": 1` in JSONB-Envelope (Kap. 3.4) |
| S−7 | Keine server-seitige Graph-Validierung definiert | Kap. 5: genau 1 Start, ≥ 1 Ende, referentielle Edge-IDs, keine verwaisten Nodes (Warnung ok, kein Block, wenn leeres Graph gespeichert) |
| S−8 | Nav-Referenz „zwischen Inventory und Landscape" trifft die Live-Nav nicht | Korrigiert: nach Inventory, vor Reports (`#/processes`) |
| S−9 | Umlaut-Enum `unterstützend` | Englische Werte `main\|sub\|supporting` (Stabilität in Exporten/URLs) |
| S−10 | Quelldokument abgeschnitten (§ 5–7 fehlen) | Hier vollständig ergänzt |
| S−11 | E2E-Journey (v007 Kap. 9) fehlt | Phase 2: Journey 11 im Zero-Token-System |
| S−12 | Master-Spec-Delta nicht deklariert | A.4-Liste als verbindliches Nachzuge-Deliverable |

**Risiken (R) mit Severity:**

| # | Risiko | Sev. | Mitigation |
|---|---|---|---|
| R1 | Naiver Graph-Speicher clobbert andere Properties (Replace-Semantik) → stummer Datenverlust | **hoch** | Dedicated PATCH-Endpoint mit Server-Merge; Integrationstest „Prozess mit AI-Act-Properties speichern → Felder bleiben" |
| R2 | `relProcessTo*`-Kanten ohne Whitelist/Trigger-Pflege → Kanten mit kaputtem Edge-Typ | mittel | Edge-Matrix-Eintrag + Validierung im Trigger; Richtungskanon dokumentieren |
| R3 | Envelope-Verschlüsselung macht SQL-Filter auf Graph-Inhalt unmöglich → späterer „Index-Plan" läuft ins Leere | niedrig | Konzeptnotiz (§ 3.5); Filter nur App-Level |
| R4 | Concurrent Editing: rev-basiert 409, kein Merge → Nutzer-Frust bei paralleler Bearbeitung | mittel | MVP: Konflikt-Dialog; Phase 3+: optional „Checkout/Sperr-Vermerk" via Kanban-Touch (`MODIFY_NODE`) |
| R5 | Free-Tier-Knotenlimit: Prozesse verbrennen Kontingent (25/100/…), Verwunderung im Support | niedrig | Pricing-UI-Hinweis; Master-Spec-Delta-Eintrag |
| R6 | Master-Spec-Nomenklatur-Drift: v007 Kap. 10.1 sagt `custom_fields`, Live-Code nutzt `properties` | **hoch (Doku, nicht Code)** | Master-Spec-Delta: `custom_fields` → `properties` korrigieren (Live-Code ist Realität) — oder explizit als Alias notieren; sonst konsultiert jeder Review die falsche Spalte |
| R7 | Sehr große Graphen (AHD-Scale: hunderte Elemente/Prozess) | niedrig | TOASST/PostgreSQL 17 problemlos bis ~MB-Größe; Soft-Limit-Warnung > 200 Elemente; keine Hard-Limite |

---

## A.4 Master-Spec-Delta (v007-Gesamtspezifikation nachziehen)

Verbindliche Nachzüge im Master-Dokument, damit die „Single Source of Truth"-Behauptung (v007 Status-Zeile) bestehen bleibt:

1. **Kap. 10.1, Zeile „SQL-Tabellen & JSONB-Spalte":** Live-Code nutzt `properties` (nicht `custom_fields`). Nomenklatur korrigieren oder Alias „`custom_fields` ≙ `properties` (Live-Implementierung)" vermerken.
2. **Kap. 02 (TopNav):** 6 → 7 Bereiche: `🔄 Prozesse` nach `Inventory` ergänzen (`#/processes`).
3. **Kap. 09:** Journeys 10 → 11 (`/processes`, Journey 11: Editor-Öffnen, Node-Setzen, Edge-Ziehen, Speichern, rev-409-Pfad).
4. **Kap. 01/Edge-Kanon:** `relApplicationToProcess` (LeanIX-Richtungskanon), `relProcessToITComponent`, `relProcessToProcess` als kanonische L1-Kanten deklarieren (mit Gültigkeits-Matrix-Eintrag).
5. **Kap. 10.2:** Meilenstein M5 „Grafische Prozess-Modellierung" (Phase 1–4 wie hier).
6. **Kap. 05.1 (Preis-Matrix-Fußnote):** Prozesse zählen aufs EAM-Knoten-Limit Ebene 1; BPMN-Elemente (JSONB) zählen **nicht**.

---

# TEIL B — VALIDIERTES KONZEPT (ergänzte Fassung)

## 1. Zielsetzung

Integration eines visuellen Prozess-Editors in AI Studio, basierend auf **React Flow** (@xyflow/react v12, bereits produktiv im Frontend). Nutzer modellieren Geschäftsprozesse BPMN-artig, speichern sie im EAM-Datenmodell (PostgreSQL, per-workspace-Schema) und verknüpfen Prozess-Schritte mit bestehenden EAM-Objekten (Applications, IT Components).

### Nicht-Ziele (Out of Scope) — unverändert + Präzisierung
- Vollständige BPMN 2.0-Spezifikation (kein Camunda/Flowable-Export; BPMN-XML-Lesefassung-Export ist Phase-3-Option)
- Workflow-Execution-Engine (Prozesse werden modelliert, nicht ausgeführt) → auch kein Token-Simulator in Phase 1 (siehe Phase 4)
- Swimlanes/Pools (organisatorische Trennung über `business_owner_id`, nicht über Lanes)
- **Neu:** Keine Konkurrenz zum L2-Typ `prozess` (Micro-Workflow im TOGAF-Entwicklungsbaum) — dieses Feature modeliert ausschließlich L1-`Process`.

## 2. Architektur-Überblick (korrigiert)

```
┌──────────────────────────────────────────────────────┐
│            Frontend (React + Vite + TS)              │
│  TopNav: Dashboards|📋 Inventory|🔄 Prozesse|📈 Reports|📉 Diagrams|⚡ AI Studio|🧭 More │
│                                                      │
│  ┌─────────┐  ┌──────────────────────────┐           │
│  │ Palette │  │   React Flow Canvas      │           │
│  │ ○ Start │  │ ○→[Task]→[Gateway]→○→[Task B]        │
│  │ ⬤ Ende  │  │      ↕ Properties-Panel              │
│  │ ▭ Task  │  │ Name, Owner(BO-Pflicht), App-Link    │
│  └─────────┘  └──────────────────────────┘           │
│                      │ /api/eam/processes (rev-basiert) │
┌──────────────────┴───────────────────────────────┐
│            Backend (FastAPI)                      │
│  NEW: GET/POST /processes │ GET/PATCH/DELETE /processes/{id} │
│  REUSED: PATCH /nodes/{id} (Meta) │ POST /edges (relProcessTo*) │
│  Transaktion: Node+Graph (atomic), eam_cache.invalidate │
└──────────────────┬───────────────────────────────┘
                   │ asyncpg → init_request_context() (SET LOCAL, RLS)
┌──────────────────┴───────────────────────────────┐
│  PostgreSQL je Schema (julyve_ws_{short})         │
│  architecture_nodes: node_type='Process',         │
│    layer='LAYER_1_EAM', properties.process_graph  │
│  architecture_edges: relApplicationToProcess,     │
│    relProcessToITComponent, relProcessToProcess   │
│  Revisionslog: architecture_node_revisions (RFC-6902) │
└──────────────────────────────────────────────────┘
```

## 3. Datenmodell (komplettiert)

### 3.1 Process-Node (`architecture_nodes`) — L1, Lifecycle-Klasse B

| Feld | Typ | Beschreibung / Konvention |
|------|-----|--------------------------|
| id | uuid | PK |
| workspace_id | uuid | RLS-Anker (Policies erben — keine neue Policy nötig) |
| node_type | text | `'Process'` (Live-Whitelist `eam.py:1851`) |
| layer | enum | `LAYER_1_EAM` **hart codiert** im Editor (DB-Constraint erzwingt das) |
| hierarchy_path | ltree | `root.<ws>.Process.<uuid>` — vom Backend beim POST ableiten (Pflicht für ltree-Backfill) |
| name | text | Prozess-Name (z. B. „Bestellprozess") |
| description | text | Beschreibung |
| status | enum | `PLAN → ACTIVE → PHASE_OUT → END_OF_LIFE` (Klasse B, Default `PLAN`) |
| rev | int | Optimistic Concurrency — **Editor sendet rev bei jedem Save** (409 bei Abweichung) |
| business_owner_id | uuid | Process Owner - **Pflicht für Quality Seal `APPROVED`** (v007 Kap. 1.4); Selektion im Properties-Panel |
| category | text | Prozess-Kategorie (`main\|sub\|supporting`) |
| properties | jsonb | Process-spezifische Daten (3.2) inkl. `process_graph` (3.4) |

### 3.2 Process-Properties (JSONB)

```json
{
  "process_type": "main|sub|supporting",
  "process_variant": "is|to-be",
  "trigger": "manual|event|scheduled|api",
  "frequency": "daily|weekly|monthly|ad-hoc",
  "sla": "24h",
  "compliance_relevant": false,
  "automation_potential": "high|medium|low|none",
  "process_graph": { "schema_version": 1, "nodes": [...], "edges": [...] }
}
```

**Änderungen gegenüber Draft 1.0:** `linked_applications[]` / `it_systems[]` **entfernt** — die EAM-Verlinkung lebt ausschließlich in `architecture_edges` (`relApplicationToProcess` / `relProcessToITComponent`). Keine Doppel-Buchhaltung, keine Drift; Reports/Blast-Radius/Seal-Prüfungen greifen via Graph statt via JSONB-Scan.

### 3.3 Speicherentscheid: JSONB-Graph im Parent-Prozess (bestätigt)

- Ein Prozess = 1 Node (`node_type=Process`); Elemente + Sequence Flows = JSONB (`properties.process_graph`).
- EAM-Verknüpfungen (Prozess ↔ Application/IT-Component/Subprozess) = echte `architecture_edges`.
- BPMN-Elemente werden bewusst **nicht** als `architecture_nodes` modelliert: (a) Kanon der 24 Typen & LeanIX-Parität, (b) Kontingente (1 statt ~20 Nodes/Prozess), (c) Inventar-/Search-Nicht-Pollution, (d) atomare Revision & Verschlüsselung erben sich.
- Nachteil akzeptiert: keine SQL-Navigation in `process_graph` (Envelop-verschlüsselt, siehe R3); Graph-Abfragen im App-Layer.

### 3.4 Process-Graph JSONB-Struktur

```json
{
  "process_graph": {
    "schema_version": 1,
    "nodes": [
      {"id": "start_1", "type": "startEvent", "label": "Auftragseingang", "position": {"x":100,"y":200}, "data": {"trigger": "event"}},
      {"id": "task_1",  "type": "userTask",   "label": "Auftrag prüfen",   "position": {"x":300,"y":200},
       "data": {"assignee_role": "Sales", "linked_application": "<app-uuid>", "duration_estimate": "15min"}},
      {"id": "gw_1",    "type": "exclusiveGateway", "label": "Bonität OK?", "position": {"x":500,"y":200}, "data": {}},
      {"id": "task_2",  "type": "userTask",   "label": "Freigabe erteilen",     "position": {"x":700,"y":100}, "data": {}},
      {"id": "task_3",  "type": "userTask",   "label": "Ablehnen begründen",    "position": {"x":700,"y":300}, "data": {}},
      {"id": "end_1",   "type": "endEvent",   "label": "Prozess abgeschlossen", "position": {"x":900,"y":200}, "data": {}}
    ],
    "edges": [
      {"id":"e1","source":"start_1","target":"task_1","type":"sequenceFlow"},
      {"id":"e2","source":"task_1","target":"gw_1","type":"sequenceFlow"},
      {"id":"e3","source":"gw_1","target":"task_2","type":"sequenceFlow","label":"ja"},
      {"id":"e4","source":"gw_1","target":"task_3","type":"sequenceFlow","label":"nein"},
      {"id":"e5","source":"task_2","target":"end_1","type":"sequenceFlow"},
      {"id":"e6","source":"task_3","target":"end_1","type":"sequenceFlow"}
    ]
  }
}
```

Konvention: `task_<n>.data.linked_application` ist eine **Graph-Annotation** (App-UUID, server-seitig verifiziert); die kanonische Beziehung wird beim Speichern als Edge gespiegelt (Kap. 5, Regel „Single-Write-Path").

### 3.5 Validierungsregeln (server-seitig, PATCH/POST)

1. `schema_version` vorhanden und unterstützt (backward-compatible lesen).
2. **Genau 1** `startEvent`; **≥ 1** `endEvent`.
3. Kanten referenzieren nur vorhandene Node-IDs; keine Selbstreferenz; keine Duplikat-IDs.
4. `linked_application`-UUIDs existieren im Workspace (App-Level-Prüfung, da JSONB nicht SQL-gefilterbar bei Aktiv-Verschlüsselung).
5. Leerer Graph (keine Nodes) = zulässig (Initial-Speichern).
6. > 200 Elemente → Warnung (kein Block; TOAST/PostgreSQL 17 problemlos).

## 4. Frontend-Komponenten

### 4.1 ProcessEditor.tsx (neu)

ReactFlow-basiert; Import `ReactFlow, Background, Controls, MiniMap` aus `@xyflow/react`.

**Custom Node Types (MVP: 6, Erweiterungspfad Phase 3):** wie Draft (`startEvent`, `endEvent`, `userTask`, `serviceTask`, `exclusiveGateway`, `parallelGateway`).

**Editor-Features (ergänzt):**
- Drag & Drop aus Palette, Properties-Panel, Edge-Ziehen, Edge-Label per Doppelklick, Undo/Redo (History-Stack), Zoom/Pan/MiniMap/Grid
- Auto-Layout via dagre (wie Landscape Explorer/DataFlow)
- **rev-basiertes Speichern** mit Konflikt-Dialog (409): `Neu laden` / `Überschreiben` (kein Merge-UI in MVP)
- Autosave optional aus (bewusst: MVP manuell speichern, sonst rev-Konflikte im Multi-User-Betrieb)
- Export: PNG (`toImage()`), JSON
- Empty-State bei fehlendem/leerem `process_graph` (alle künftigen Process-Objekte starten hierbei)

### 4.2 ProcessPalette.tsx (neu) — wie Draft.

### 4.3 ProcessProperties.tsx (neu) — wie Draft, **plus**: BO-Auswahl (Pflicht-Säule), Status inkl. `END_OF_LIFE`, Anzeige der gespiegelten EAM-Edges (Application/ITC-Links, read-only Link-Liste mit Jump-in-Inventory).

### 4.4 Navigation (korrigiert)

`🔄 Prozesse` als TopNav-Eintrag **nach `📋 Inventory`, vor `📈 Reports`** — Hash-Route `#/processes`, Navigationsmuster wie bestehende Views (`TopNav.tsx:21–24`). Kein „Diagrams"-Modus (s. A.2.3).

## 5. API-Endpoints (vollständig, konsistent zu eam.py)

Router-Konvention: Prefix `/api/eam`, `workspace_id` als Query-Param, `Depends(get_current_user)`, `_gate_schreibschutz`, `_eam_conn` (RLS-korrektes `init_request_context`), Cache-Invalidierung nach jedem Write.

| # | Endpoint | Neu/Reuse | Verhalten |
|---|----------|-----------|-----------|
| 1 | `GET /api/eam/processes?workspace_id=…` | NEU | Liste: id, name, status, bo, category, count(nodes), count(edges), updated_at; paginiert; Facette via `node_type='Process'` |
| 2 | `POST /api/eam/processes` | NEU | **Eine Transaktion**: INSERT node (inkl. `hierarchy_path`-Ableitung, Default-Status `PLAN`) + Validierungsregeln 3.5; envelope-verschlüsselt bei aktivem Tenant-Key; Response: Node + Graph |
| 3 | `GET /api/eam/processes/{id}` | NEU | Full-Graph (properties dekodiert — Konvention `_row_zu_dict`), plus gespiegelte EAM-Edges (`GET /nodes/{id}/relationships`-Logik reuse) |
| 4 | `PATCH /api/eam/processes/{id}` | NEU | Body: `{rev, name?, description?, status?, properties?}` — Server **merged** `process_graph` in den Alt-Stand (Fix für Replace-Semantik), Validierung 3.5, rev-Check → **409** wie `eam.py:2091`; Spiegel-Spalten-Nachzieh-Logik reuse |
| 5 | `DELETE /api/eam/processes/{id}` | NEU | Soft-Delete (`deleted_at IS NULL`-Konvention) + Kaskaden-Deaktivierung der `relProcess*`-Edges in derselben Transaktion |

**Re-Use ohne Änderung:** `POST /api/eam/edges` (rel*Process*-Edges anlegen — nach Ergänzung der Edge-Matrix), `GET /api/eam/nodes/{id}/relationships` (Link-Liste), `GET /api/eam/search`, `GET /api/eam/inventory?types=Process`.

**Edge-Kanon (neu definiert):** `relApplicationToProcess` (Application → Process, LeanIX-Richtung), `relProcessToITComponent` (Process → IT Component), `relProcessToProcess` (Process → Process, Subprozess-Verweis, Phase 3). Eintrag in die Backend-Edge-Matrix (Trigger-gestützte 400-Fehlerpflicht wie bei eam.py:2445).

## 6. Phasen-Plan (validiert & ergänzt)

| Phase | Umfang | Tage |
|-------|--------|------|
| **Phase 1 — MVP** | TopNav `#/processes`, ProcessEditor + Palette + Properties, 6 Node-Types, JSONB-Graph-Speicher, dedicated Endpoints 1–4 (mit Server-Merge & Validierung 3.5), rev/409-UX, Empty-State | 1–2 |
| **Phase 2 — EAM-Verbindung** | `relApplicationToProcess`/`relProcessToITComponent` (Matrix-Eintrag), Task→Edge-Sync beim Speichern (Single-Write-Path), DELETE-Endpoint 5, Inventory/Search/Facetten-Verifizierung, dagre-Layout-Tweaks, **E2E-Journey 11 im Zero-Token-E2E-System** (v007 Kap. 9) | +1–2 |
| **Phase 3 — Modellierungstiefe** | TimerEvent, InclusiveGateway, Subprozess-Verweis (`relProcessToProcess`), DataObject-Annotation, BO-/Seal-Workflow im Properties-Panel, Dashboards/Reports-Widgets (Automatisierungspotenzial, Prozessabdeckung je Business Capability), BPMN-XML-Export (Lesefassung), Graph-Größen-Warnung | +2–3 |
| **Phase 4 — Simulation & Szenarien** | Token-Simulation auf Sequence Flows (End-to-End-Runtimes, Gateway-Pfade), is/to-be-Vergleichsansicht (Varianten-Seite-an-Seite), optional MCP-Tool-Exposition (`eam_get_process_graph`) | +2–3 |

**Jede Phase endet mit einer Prüfpflicht:** Phase-Ende-Test im Test-Schema (nicht Prod), Crypto-Test bei aktivem Tenant-Key, Cache-Invalidierung-Verifikation.

## 7. Entschiedene Fragen (ehemals offen)

| Nr. | Frage | Entscheidung | Begründung (kurz) |
|-----|-------|--------------|-------------------|
| 1 | JSONB-Graph vs. Sub-Nodes | **JSONB-Graph** | v007-Kanon, RLS/Revision/Envelope erben sich, Kontingente (1 vs. ~20 Nodes), atomare Historie |
| 2 | Eigener Nav-Button vs. Landscape-Integration | **Eigener Button** (nach Inventory) | Editor ≠ Canvas-View; Tiefe Integration entsteht automatisch als L1-Node (Inventory, Search, Facetten); Demo-Wert |
| 3 | `node_type='Process'` (bestehend) vs. neuer Typ | **Bestehender Typ** | Bereits in Whitelist/Klasse B; Disambiguierung zur L2-`prozess` via Layer-Badge; keine Constraint-Änderung; 0 Bestandsinstanzen |
| 4 | Token-Simulation in Phase 1? | **Nein — Phase 4** | MVP-Wert = Modellieren + Verknüpfen; Simulation braucht validierte Persistenz; kein MVP-Blocker |

## 8. Verifikations-Nachtrag (Live-Code, Zeilen-Referenzen)

| Befund | Quelle |
|--------|--------|
| `@xyflow/react ^12.3.0` + `dagre ^0.8.5` produktiv | `frontend/package.json` |
| `Process` in L1-Whitelist von `POST /nodes` | `routers/eam.py:1851–1855` |
| Default-Status `PLAN` für Klasse B | `routers/eam.py:1869–1874` |
| `rev` Pflicht + 409 bei PATCH | `routers/eam.py:68, 2087–2096` |
| properties full-replace bei PATCH | `routers/eam.py:2119–2127` |
| Envelope-Verschlüsselung von properties/edges | `routers/eam.py:2125, 2440; 381–389` |
| POST /edges existiert (Re-Use), 409/400-Fehlerpfade | `routers/eam.py:2405–2446` |
| Soft-Delete-Konvention `deleted_at IS NULL` | `routers/eam.py:2416` |
| Cache-Invalidierungskonvention | `routers/eam.py:2449` |
| TopNav: Dashboards/Inventory/Reports/Diagrams (keine „Landscape"-Eintraege) | `src/TopNav.tsx:4, 21–24` |
| Keine `relProcess*`-Kanten/Whitelist existent | grep über `backend/migrations/*.sql` (leer) |
| 0 Process-Instanzen in AI Studio | Objektbestand 56 = 28 App + 11 ITC + 7 IF + 5 Provider + 5 BC |

---

**Fazit:** Das Konzept ist strukturell richtig und schlank (keine neuen Tabellen; JSONB im bestehenden Typ). Mit den 12 Fixes (v. a. Server-Merge statt Replace, rev-UX, Edge-Kanon, END_OF_LIFE, `schema_version`, Nav-Position) ist es **implementierungsreif**. Phasen-Plan mit 1–2 Tagen MVP bleibt realistisch. Vor Start der Implementation: A.4-Master-Spec-Delta einreichen, um Master-Spec-Drift zu vermeiden.
