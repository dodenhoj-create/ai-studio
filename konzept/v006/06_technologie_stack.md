# Julyve v006 — Dokument 06: Technologie-Stack & DSGVO-Betrieb

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [06_technologie_stack.md ← Sie befinden sich hier] · 00_zielbild · 01_eam_datenmodell · 02_ui_konzept · 03_ki_entwicklung · 04_multi_tenant · 05_bezahllmodell · 07_roadmap · 99_argon_review
**Querverweise:** `init_request_context()`-Definition siehe `01_eam_datenmodell.md § 4.2` · Middleware-Flow siehe `04_multi_tenant.md § 7` · Stack-Audit-Begründungen aus v005 § 4

---

## 1. Backend-Server: Gunicorn + Uvicorn Workers + orjson

Ein einzelner Uvicorn-Prozess nutzt wegen des Python-GIL nur 1 CPU-Kern; bei 500 gleichzeitigen Usern blockieren JSON-Serialisierungen großer Graph-Payloads die Event-Loop. Verbindliche Produktions-Topologie:

1. **Traefik v3 / Envoy Ingress** vor **4–8 stateless Container-Pods** (horizontale Skalierung über Kubernetes HPA / Docker Swarm).
2. **Gunicorn als Process Manager** mit `UvicornWorker` (`uvloop` + `httptools`), Worker-Formel $W = 2 \times \text{vCPU} + 1$ (z. B. 4 vCPUs → 8 Worker-Prozesse).
3. **orjson überall:** alle JSON-Antworten über `ORJSONResponse` (Rust-Serialisierung) — 500-Fact-Sheet-Inventory-Antwort sinkt von ~18 ms auf **~2,1 ms**.
4. **CPU-Last nie im HTTP-Worker:** deterministischer $2^n$-ET-Validator-Batches, Excel-/LeanIX-Importe, PDF-/SBOM-Generierung gehen zwingend an dedizierte **arq-Background-Worker-Pods**.

## 2. PostgreSQL-Zugriff & PgBouncer (Argon-Fixes zu `SET LOCAL`)

### 2.1 Warum PgBouncer unverzichtbar ist

Die Rechnung: 6 FastAPI-Pods × 8 Uvicorn-Worker × asyncpg-Pool 10 = **480 Direkt-Verbindungen** (+ ~30 arq-Worker + Reporting-Replicas). PostgreSQL verbraucht pro Verbindung ~10 MB RAM und bricht ab > 200 aktiven Verbindungen unter Contention ein.

**PgBouncer 1.23 im `transaction`-Pooling-Modus** vor PostgreSQL Primary & Read Replicas: alle Worker verbinden sich über PgBouncer, der auf ~80 physische Verbindungen pro DB-Node multiplext.

### 2.2 Two-Parameter-Regeln (Argon-Fix, hart im Code verankert)

1. **`asyncpg.create_pool(..., statement_cache_size=0)`** — Pflicht für PgBouncer `transaction` mode: PgBouncer tauscht Server-Verbindungen zwischen Transaktionen; gecachte Prepared-Statements würden auf der falschen physischen Verbindung landen und mit "prepared statement does not exist" abstürzen.
2. **`pgbouncer.ini`: `ignore_startup_parameters = extra_float_digits,search_path`** — der `search_path` darf **nicht** im Startup-Paket/Session-Level gesetzt werden; er wird ausschließlich transaktionslokal gesetzt (§ 2.3).

### 2.3 `SET LOCAL` für alles — inklusive `search_path` (Argon-Fix)

`SET search_path` ohne `LOCAL` ist ein Session-Level-Befehl: Unter PgBouncer-Transaction-Pooling würde der Kontext von Request A auf der wiederverwendeten physischen Verbindung zum Kontext von Request B werden (Cross-Tenant-Leseweg). v006 erzwingt den atomaren Kontext-Wrapper:

```python
async with db_pool.acquire() as conn:
    async with conn.transaction():
        await conn.execute(
            "SELECT julyve_enterprise.init_request_context($1, $2, $3, $4, $5);",
            schema_name, workspace_id, user_id, eam_role, is_agent,
        )
        return await conn.fetch(query, *args)
```

`init_request_context()` setzt **alles** mit `set_config(..., is_local => true)` — `search_path` und alle RLS-GUCs (`app.current_workspace_id`, `app.current_user_id`, `app.current_user_role`, `app.current_user_acl_groups`, `app.is_agentic_session`). Bei `COMMIT`/`ROLLBACK` löscht der PostgreSQL-Kernel sämtliche Werte garantiert — keine Kontamination über Pool-Verbindungen. Definition und Signatur: `01_eam_datenmodell.md § 4.2`; Middleware-Integration: `04_multi_tenant.md § 7.1`.

## 3. Frontend-Engines (Stack-Audit-Matrix, verbindlich)

| Bereich | Verbindliche Wahl | Begründung (10.000+ Knoten / 500+ User) |
|---|---|---|
| **Graph-Rendering (hybrid)** | **React Flow (`@xyflow/react` v12)** für KI-Studio-Baum (Ebene 2), Free Draw, HLD („interactive-dom < 300 Knoten") · **AntV G6 v5 (WebGL/WebGPU)** für EAM-Landscape-Explorer, Interface Circle Map, Blast-Radius („high-scale-webgl", 10.000–50.000 Knoten @ 60 FPS, Combo-Nodes, WebWorker-Layout) | React Flow (DOM/SVG) bricht ab ~800 Knoten auf < 8 FPS ein; reine WebGL-Komponenten wären im KI-Studio zu steif — beides gekapselt hinter `<JulyveUnifiedCanvas mode="interactive-dom \| high-scale-webgl" />` |
| **Inventory-Tabelle** | **AG Grid v32 (Enterprise)** mit Server-Side Row Model & Viewport-Virtualization | LeanIX-Features out-of-the-box: Multi-Column-Grouping, Tree-Hierarchie, Fill-Handle, angepinnte Spalten, nativer `.xlsx`-Export; TanStack Table nur noch für leichte Dialog-Tabellen |
| **Charts & 28+ Reports** | **Apache ECharts 5.5 (Canvas/WebGL-Mode)** | Treemaps, Sunbursts, Chord-Diagramme (Interface Circle Map), Heatmaps mit 50.000+ Datenpunkten |
| **Async-Queue** | **arq** auf Redis-Instanz B (§ 6) | Batch-Operationen, Tier-Priorisierung, Fallback; getrennt vom Cache |

## 4. DSGVO-Betrieb: Crypto-Shredding für Backups (Argon-Befund 4.1)

**Das Backup-Paradoxon:** `DROP SCHEMA` löscht Live-Daten — **nicht** aber PITR-WAL-Archive und tägliche Cluster-Full-Backups (Retention 30–90 Tage). Ein „physisch gelöscht, DSGVO-konform" ist ohne weitere Maßnahme falsch (Art. 17 DSGVO).

v006-Lösung: **Crypto-Shredding mit Tenant-KMS-Schlüssel:**

1. Jeder Workspace erhält bei Erstellung einen eigenen Data-Encryption-Key (`data_key_id`, KMS-verwaltet); sensible JSONB-Felder (`gdprAndCompliance`-Block, personenbezogene Owner-Felder, Survey-Antworten) werden als verschlüsselte Envelope persistiert (DEK ummantelt vom KMS-Key, Rotation jährlich).
2. Bei berechtigter Löschung (Art. 17, nach 90-Tage-Frist `04_multi_tenant.md § 9.3`) wird der Tenant-KMS-Schlüssel **vernichtet** → alle ciphertexts in Live-System **und** allen unveränderlichen Backups/WAL-Archiven dauerhaft unlesbar.
3. Nicht-sensible Architektur-Fakten (Typ, Name, Kanten) bleiben in Backups statistisch lesbar; die dokumentierte Backup-Retention-Policy + Schlüsselvernichtung bildet den Art.-17-Abs.-3-Nachweis (TOM-Dokumentation).
4. Performance: Feld-Envelope-Entschlüsselung nur im Read-Pfad betroffener Felder; Plaintext-LRU im Redis-Cache mit Workspace-Generation-Invalidierung (§ 6) begrenzt den Aufwand.

## 5. Pseudonymisierung statt `ON DELETE CASCADE` für Users (Argon-Fix 5)

**Das Problem:** `architecture_node_revisions` und `node_ownership_assignments` referenzieren User. Wegen IDW PS 330 / SOX / KRITIS-Nachweispflicht darf die Revisions-Historie bei Art.-17-Löschbegehren **nicht** gelöscht werden — `ON DELETE CASCADE` auf `users` wäre katastrophal (Audit-Kette samt Ownership-Spalten weg).

v006-Lösung:

1. **FK-Politik:** Audit- und Ownership-Tabellen referenzieren `julyve_enterprise.users(id)` mit `ON DELETE RESTRICT` — kein CASCADE (`04_multi_tenant.md § 3.1`).
2. **Migrations-Pflicht:** `users` lebt im Meta-Schema `julyve_enterprise.users` — die Referenz auf `ki_entwicklung_test.users` aus v3 § 4.1 ist vollständig bereinigt (Produktiv-Schema referenziert niemals ein historisches Test-Schema).
3. **Anonymisierungs-Prozedur:**

```sql
SELECT julyve_enterprise.gdpr_anonymize_user('<user-uuid>');
-- Wirkung:
--   email       -> 'deleted_user_8f9a@anonymized.local'   (Hash-Suffix aus user_id)
--   name        -> 'Ehemaliger Nutzer #8f9a'
--   password_hash -> NULL, is_active -> false
-- UUID und alle Revisionen / Ownership-Historie bleiben revisionssicher intakt.
```

4. **Guard:** Die Prozedur verweigert die Anonymisierung solange der User aktive Owner-Zuordnungen (`node_ownership_assignments`), aktive Memberships oder gültige API-Keys besitzt — vorher zwingend Ownership-Handover (`02_ui_konzept.md § 11`) und Membership-/Key-Revocation.
5. Ergebnis: Der Wirtschaftsprüfer sieht „Ehemaliger Nutzer #8f9a" mit vollständiger Audit-Kette; die Person ist datenschutzkonform entfernt.

## 6. Redis-Split (Cache vs. Queue strikt getrennt)

Ein voller Cache darf niemals Background-Jobs löschen. Logische Trennung auf zwei Redis-7.4-Instanzen:

| Instanz | Policy | Verwendung |
|---|---|---|
| **A — Cache** | `allkeys-lru`, ~8 GB | Sub-5ms Graph-/Facetten-/Report-Cache; Client-Graph-Nachbarschaften (1-/2-Hop) |
| **B — Jobs & Coordination** | `noeviction` + AOF-Persistenz | arq-Job-Queues, Rate-Limiter, WebSocket-Pub/Sub, 30-s-WS-Ticket-Store (`04_multi_tenant.md § 7.3`) |

**Invalidierung per Generation-Counter (O(1)):** pro Workspace ein atomarer Integer `ws:{workspace_id}:rev`; jeder Cache-Key enthält die Revision (`cache:ws:{id}:r:{rev}:q:{hash}`). Ein Schreibzugriff macht nur `INCR ws:{id}:rev` (~0,1 ms) — alte Generation wird über `allkeys-lru` verdrängt, kein SCAN/DEL.

**Speicher-Kalkulation:** kompakt-serialisiertes Fact Sheet ≈ 2,5 KB; 10.000 Fact Sheets ≈ 25 MB (LZ4/Zstd ≈ 6 MB); inkl. Facetten, Nachbarschaften und 50 Mandanten liegen 4–8 GB Gesamtbudget realistisch.

---

**Weiter:** `07_roadmap.md` — Umsetzungsstand, Multi-Tenant-Queue und das v006-Korrektur-Backlog aus dem Argon Review.
