## Kapitel 09: Autonomes Zero-Token E2E-Testsystem (`aistudio-test`)

1. **Paradigma:** *Zero-LLM Deterministic Execution + Single-Shot Post-Run Sidecar Audit*.
2. **Ephemeral Schema Cloning in $< 1{,}5\text{ s}$:** Vor jedem nächtlichen Lauf (Hermes Cron um 02:30 Uhr) klont das Orchestrator-Skript `run_e2e.sh` die 14.463 realen Knoten des Referenz-Bestands per `CREATE TABLE ... (LIKE ... INCLUDING ALL)` in ein isoliertes Test-Schema `julyve_ws_e2e_sandbox` (Workspace-UUID `99999999-9999-9999-9999-999999999999`, User `qa-bot@aistudio.julyve.de`). Ein `trap cleanup EXIT ERR INT TERM` garantiert das restlose `DROP SCHEMA julyve_ws_e2e_sandbox CASCADE` nach jedem Lauf; ein Prod-Guard bricht bei Port `:8080` sofort hart ab.
3. **11 Deterministische Playwright-Journeys (0 LLM-Tokens, erweitert für v008):**
   - **`00_chat_a2a_and_public_templates.spec.ts` *(Neu in v008)*:** Testet den Login-Landing-Flow direkt in `💬 Chat`, das Anlegen/Umbenennen/Durchsuchen mehrerer Chat-Sessions, das A2A-SSE-Streaming mit Header `X-E2E-Mock-LLM: true`, den Upload einer Test-Binary an den Mock-RE-Container, das Klicken der Projekt-Action-Card (`Chat → AI Studio`) sowie das Kopieren einer Vorlage aus dem `Public Workspace` (`a1b2c3d4-0000-0000-0000-000000000001`).
   - Bestehende Journeys `01` bis `10`: Testen Global Search (`01`), ECharts-Dashboards (`02`), Inventory inkl. `Set Your Role` und `Data Quality Insights` (`03`), Reports (`04`), AntV-G6-Diagramme (`05`), AI Studio React-Flow-Baum & Varianten-Kartenstapel (`06`), Kanban-Orchestrierung (`07`), Forum (`08`), Settings/API-Keys (`09`) und Governance-Module (`10`).
4. **Single-Shot Sidecar Meta-Audit (~3.000 Tokens):** Nach Abschluss des Playwright-Laufs wertet `sidecar-test` den gesamten JSON-Report + DOM-Snapshots in einem einzigen Aufruf auf semantische Plausibilität aus und speichert den `sidecar_health_score` in `julyve_enterprise.qa_test_runs`.

---
