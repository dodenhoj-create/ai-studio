## Kapitel 06: High-Scale Technologie-Stack, PgBouncer, Redis-Split & DSGVO-Betrieb

1. **Application Tier:** Traefik v3 / Envoy Ingress vor horizontal skalierten FastAPI-Containern unter **Gunicorn + `UvicornWorker`** ($W = 2 \times \text{vCPU} + 1$, `uvloop`, `httptools`), A2A-SSE-Streaming-Muxer und durchgängiger Rust-JSON-Serialisierung via **`ORJSONResponse`** (~2,1 ms für 500 Fact Sheets).
2. **Database Tier & PgBouncer Transaction Pooling:**
   - **PgBouncer 1.23** im `transaction`-Modus bündelt hunderte App-/Worker-Connections auf ~80 physische PostgreSQL-17-Verbindungen.
   - Verbindliche Parameter: `statement_cache_size=0` in `asyncpg.create_pool(...)`, `ignore_startup_parameters = extra_float_digits,search_path` in `pgbouncer.ini` sowie `SET LOCAL` für `search_path` und alle RLS-Variablen über `init_request_context()`.
   - **Wichtig für SSE-Streaming in v008:** Während der Hermes-Sidecar über SSE Token streamt, hält FastAPI **keine** Datenbank-Transaktion offen! Die DB-Connection wird nur für wenige Millisekunden beim Speichern der User-Nachricht und nach Stream-Abschluss beim Persistieren der Sidecar-Antwort aus dem PgBouncer-Pool entnommen.
3. **Zweigeteilte Redis-7.4-Architektur:**
   - **Redis A (Cache — `allkeys-lru`):** Sub-5ms Graph-, Facetten-, gBrain-Embedding- und Dashboard-Cache mit $O(1)$-Invalidierung über den pro Workspace geführten Generation-Counter `INCR ws:{workspace_id}:rev`.
   - **Redis B (Jobs, A2A-Streams & Koordination — `noeviction` + AOF):** Persistente **arq**-Job-Queues (`q_paid` / `q_free` / `q_re_sandbox`), Concurrency-Semaphoren für parallele A2A-Sidecar-Streams, Rate-Limiter und der 30-Sekunden-WebSocket-Ticket-Store.
4. **DSGVO-Betrieb (Crypto-Shredding & Pseudonymisierung):**
   - **Crypto-Shredding für Backups (Art. 17 DSGVO):** Jeder Workspace besitzt einen eigenen KMS-verwalteten Data-Encryption-Key (`data_key_id`) für sensible JSONB-Felder und Chat-Inhalte. Nach Ablauf der 90-tägigen Kündigungs-Schonfrist wird nach dem `DROP SCHEMA` auch der Tenant-KMS-Schlüssel vernichtet, womit alle sensiblen Daten in historischen WAL-Archiven und Full-Backups kryptografisch unlesbar sind.
   - **Revisionssichere User-Pseudonymisierung (`gdpr_anonymize_user`):** Statt `ON DELETE CASCADE` (was die nach IDW PS 330 / SOX geschützte Audit-Historie zerstören würde) gilt `ON DELETE RESTRICT`. Beim Ausscheiden eines Nutzers schwärzt `julyve_enterprise.gdpr_anonymize_user(user_id)` nach erfolgtem Ownership-Handover E-Mail und Klarnamen (`Ehemaliger Nutzer #8f9a`), während UUID und Revisionskette intakt bleiben.

---
