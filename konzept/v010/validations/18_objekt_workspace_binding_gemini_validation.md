### Status: **CHANGES_NEEDED**

Das Konzeptkapitel 17 ist architektonisch sehr stark durchdacht, exzellent strukturiert und löst das Kernproblem der gespaltenen Mandantenisolation (PostgreSQL vs. Filesystem) mit klaren Invarianten (`AD-v009-17-01` bis `04`). Insbesondere der Quarantäne-Ansatz, das zweistufige Rollen-Mapping und die strikte Top-Down-Vererbung der `workspace_id` sind Best-Practice-Ansätze für Multi-Tenant-Systeme.

Allerdings gibt es **vier kritische Architektur- und Security-Lücken** (insbesondere an den Systemgrenzen Filesystem/Agenten, SQL-DDL-Zyklen und verteilten Transaktionen), die vor der Umsetzung zwingend im Konzept korrigiert werden müssen, um Produktionsausfälle oder Tenant-Breakouts zu verhindern.

---

### Kritische Punkte (must-fix)

#### 1. Security-Lücke: Agenten-, Build-Runner- & Git-Worktree-Isolation auf Filesystem-Ebene
* **Problem:** In Abschnitt 17.2.1 heißt es, die physische Verzeichnisstruktur unter `/app/data/objekte/` bleibe *„aus Gründen der Abwärtskompatibilität zu Build-Runnern, Git-Worktrees und relativen Pfadreferenzen unverändert flach“*. Die Isolation findet damit **ausschließlich im Python-API-Layer** statt!
* **Risiko (Tenant Breakout):** Da es sich um ein *AI Studio* mit Code-Generierung, Tests und Build-Runnern handelt: Wenn ein AI-Agent, ein Test-Runner (`pytest`) oder ein Build-Prozess Code eines Nutzers ausführt oder Datei-Tools (`read_file`, `grep`, relative Symlinks `../idee-fremd/`) nutzt, greift dieser direkt auf das OS-Filesystem zu – an der FastAPI vorbei. In einer flachen Struktur `/app/data/objekte/{id}` kann ein Prozess aus Workspace A problemlos Verzeichnisse aus Workspace B lesen oder manipulieren.
* **Lösung (Must-fix):**
  1. **Mindestanforderung:** Alle Agenten-Tools, MCP-Server und Runner müssen zwingend über ein Sandboxing (z. B. `chroot` / Bubblewrap / Docker-Volume-Mount nur der zum `workspace_id` gehörenden Objekt-Ordner oder strikte Path-Jail-Validierung im Tool-Executor) abgesichert werden. Symlinks innerhalb von `/app/data/objekte/` müssen verboten und beim Audit (`audit_filesystem_workspace_binding.py` via `p.is_symlink()`) abgewiesen werden.
  2. **Mittelfristig besser:** Physisches Sharding `/app/data/workspaces/{workspace_id}/objekte/{objekt_id}` erwägen (ggf. mit temporären Symlinks während der Übergangsphase). Wenn flach beibehalten wird, muss das Konzept explizit spezifizieren, wie Build-Runner und AI-Agenten am Cross-Workspace-File-Read gehindert werden.

#### 2. DDL-Zirkelbezug (Chicken-and-Egg-Problem) in `julyve_enterprise`
* **Problem:** Laut ERD (17.3.2) und Phase 1 (17.6) gilt:
  * `julyve_enterprise.users.default_workspace_id` ist **`NOT NULL`** (FK auf `workspaces.id`).
  * `julyve_enterprise.workspaces.owner_user_id` ist **`NOT NULL`** (FK auf `users.id`).
* **Risiko:** Ohne `DEFERRABLE INITIALLY DEFERRED` Constraints lässt sich in PostgreSQL weder zuerst der User noch zuerst der Workspace per `INSERT` anlegen – die Migration in Phase 1 und jeder JML-Joiner-Flow (17.3.1) wird mit einem Foreign-Key-Constraint-Fehler abbrechen. Zudem: Was passiert beim Invite-Flow (Kap. 15, Pfad A), solange der User den Status `'invited'` hat, oder wenn der Default-Workspace eines Users gelöscht wird?
* **Lösung (Must-fix):** Im Konzept explizit definieren, dass die Foreign Keys zwischen `users.default_workspace_id` und `workspaces.owner_user_id` als **`DEFERRABLE INITIALLY DEFERRED`** angelegt werden müssen, damit beide Inserts innerhalb einer `BEGIN ... COMMIT`-Transaktion erfolgreich sind. Zudem klären, was bei Löschung des Default-Workspaces passiert (`ON DELETE RESTRICT` + Zwang zur vorherigen Auswahl eines neuen Default-Workspaces).

#### 3. Fehlende Rollback-/Saga-Logik bei verteilten Systemen (IDM ↔ PostgreSQL ↔ Filesystem)
* **Problem:** Das Konzept spricht an zwei kritischen Stellen von „atomar“, wo technisch **keine** Atomarität existiert:
  1. *17.3.1 (JML-Joiner):* „In derselben verteilten Transaktion (bzw. synchronen S2S-Orchestrierung)“ zwischen IDM-DB (Port 8090) und AI-Studio-PostgreSQL (`julyve_enterprise`). Es gibt kein 2-Phase-Commit über HTTP/REST.
  2. *17.2.3 & 17.4.2 (Deep-Clone & EAM-Bridge):* Synchrones Schreiben von PostgreSQL-`ltree`-Knoten und hunderten Filesystem-Verzeichnissen bzw. bidirektionalen Fremdschlüsseln (`eam_node_id` in JSON ↔ `ai_studio_object_id` in PG).
* **Risiko:** Bricht der S2S-Call nach IDM-User-Anlage ab (Netzwerk-Timeout, Pool-Schema leer), entstehen genau wieder jene verwaisten IDM-User mit `workspace_ids = []`, die das Konzept eigentlich beheben will. Bricht die EAM-Bridge oder das Klonen auf halbem Weg ab, entstehen Dangling References zwischen DB und Filesystem.
* **Lösung (Must-fix):**
  * Für **JML-Joiner**: Idempotenter Compensation-/Retry-Mechanismus (Saga-Pattern oder Outbox/Reconciliation-Loop beim ersten OIDC-Login: Falls gültiges IDM-JWT ankommt, aber User in `julyve_enterprise.users` fehlt → Just-in-Time-Provisioning des Default-Workspaces!).
  * Für **EAM-Bridge / Deep-Clone**: Reihenfolge und Fehlerkompensation festlegen (z. B. erst Filesystem-Staging-Ordner schreiben, dann DB-Transaktion committen; bei DB-Rollback Staging-Ordner löschen) + Erweiterung des Audit-Skripts um **Cross-Store-Integrität** (Prüfung, ob jede `objekt.json.eam_node_id` tatsächlich im Schema `julyve_ws_{short}` existiert und umgekehrt).

#### 4. In-Memory-Index (`ObjektIndexService`) bricht bei Multi-Worker-Setups (Split-Brain)
* **Problem:** Phase 3 (17.6) definiert einen In-Memory-Index (`workspace_id -> set[objekt_id]`), der beim Booten eingelesen und *„bei Schreiboperationen synchron aktualisiert“* wird.
* **Risiko:** FastAPI wird in Produktion fast immer mit mehreren Uvicorn/Gunicorn-Workern (oder mehreren Container-Replicas) betrieben – oder externe CLI-/Hintergrund-Runner erzeugen neue Objekte im Filesystem. Aktualisiert Worker 1 seinen RAM-Index bei `POST /objekte`, weiß Worker 2 nichts davon und liefert beim nächsten `GET /baum` oder `GET /objekte/{id}` ein `404 Not Found`!
* **Lösung (Must-fix):** Entweder **Redis** oder **PostgreSQL** (`julyve_enterprise.fs_object_index` bzw. eine Index-Tabelle je Tenant-Schema) als Single Source of Truth für den Metadaten-Index festlegen (in 17.2.1 wurde Redis/SQLite kurz erwähnt, in Phase 3 dann aber auf fehleranfälliges In-Memory verengt). Eine leichtgewichtige Index-Tabelle in PostgreSQL löst das Multi-Worker-Problem sofort und erlaubt zudem transaktionale Locks.

---

### Empfehlungen (should-fix)

1. **Deployment-Reihenfolge & Zero-Downtime / Cutover-Strategie (Phase 2 vs. Phase 3):**
   * In 17.6 läuft erst Phase 2 (Migration auf TEST & PROD) und danach Phase 3 (API-Härtung). Wenn auf PROD Phase 2 läuft, während das **alte** Backend (ohne Phase 3) noch aktiv ist, erzeugen Nutzer im laufenden Betrieb weiterhin neue Objekte *ohne* `workspace_id`!
   * *Empfehlung:* Phase 2, 3 und 4 müssen auf PROD in einem kurzen **Maintenance-Window (Read-Only-Mode)** gemeinsam ausgerollt werden, oder Phase 3 wird vorab im *Dual-Write-Mode* (schreibt bereits `workspace_id`, filtert aber erst per Feature-Flag nach Abschluss von Phase 2) deployed.

2. **Kollaborations-Rechte für Rolle `user` (`member` / `lead_developer`) präzisieren:**
   * In Tabelle 17.3.3 steht für `user`: *„eigene Objekte (`owner_user_id == sub`) und **freigegebene Teilbäume** bearbeiten; Löschen nur für eigene Entwürfe“*.
   * *Lücke:* Im JSON-Schema (17.2.1) existiert **kein Feld** für „freigegebene Teilbäume“ (z. B. `shared_with` oder `acl`), noch ist der Status „Entwurf“ formal gegen andere Statuswerte abgegrenzt. In einem gemeinsamen Firmen-Workspace wollen zwei Entwickler typischerweise am selben Projektbaum arbeiten.
   * *Empfehlung:* Entweder das Berechtigungsmodell für `member` vereinfachen (*„Darf alle Objekte im Workspace bearbeiten, aber nur eigene Objekte löschen; Root-Projekte löschen darf nur Owner/Admin“*) oder das Feld für Teilbaum-Freigaben in `objekt.json` spezifizieren.

3. **Migrations-Kaskade Stufe 1 (17.5.1) — Kollaborations-Realität bei den 4 bestehenden Usern:**
   * Stufe 1 weist ein Projekt anhand von `erstellt_von` / Git-Blame dem `default_workspace_id` (also dem *persönlichen* Einzel-Workspace) des jeweiligen Users zu. Falls die 4 bestehenden IDM-User bisher gemeinsam an den 43 PROD-Projekten gearbeitet haben, werden die Projekte dadurch auf 4 isolierte Einzel-Workspaces zerrissen.
   * *Empfehlung:* Prüfen, ob für die Bestandsprojekte ein gemeinsamer initialer Team-Workspace (z. B. `julyve-core-team`) sinnvoller ist, in dem die relevanten Bestands-User Mitglied sind, anstatt alles in isolierte Default-Workspaces zu schieben.

4. **Workspace-Transfer (`POST /api/v1/admin/objekte/{root_id}/transfer-workspace`) & EAM-Bridge:**
   * In 17.5.2 wird ein Admin-Endpunkt zum Verschieben von Root-Bäumen aus der Quarantäne in einen Kunden-Workspace eingeführt.
   * *Empfehlung:* Explizit ergänzen, was passiert, wenn ein zu verschiebendes Objekt bereits eine `eam_node_id` besitzt! Da EAM-Knoten physisch in `julyve_ws_{old}.architecture_nodes` liegen, muss der Transfer-Endpunkt entweder den EAM-Knoten samt Kanten in das Schema `julyve_ws_{new}` mitmigrieren, die Verknüpfung kappen oder den Transfer mit `409 Conflict` verweigern, solange eine aktive EAM-Bridge besteht.

5. **JML-Leaver-Edge-Case: Was wenn der Workspace-Owner selbst ausscheidet?**
   * In `AD-v009-17-04` (Regel 3) heißt es: Scheidet ein Mitarbeiter aus, fallen seine Objekte an `workspaces.owner_user_id`.
   * *Lücke:* Was passiert, wenn genau dieser `owner_user_id` das Unternehmen verlässt (JML-Leaver)?
   * *Empfehlung:* Regel ergänzen: Ein User, der `owner_user_id` eines aktiven Workspaces mit weiteren Mitgliedern ist, kann erst auf `disabled` gesetzt / entfernt werden, wenn die Workspace-Ownership zuvor auf einen anderen aktiven `admin` (oder Plattform-Admin / Quarantäne) übertragen wurde.

6. **Konsistenz zu Kapitel 16 (SSO / JWT Claims) & Kapitel 04 (Tier-Enum):**
   * **JWT-Staleness:** In Phase 1 (Punkt 3) werden `workspace_ids` in die IDM-DB zurückgeschrieben, *„damit OIDC-Claims konsistent sind“*. Wenn ein User per Invite (Kap. 15) einem Workspace beitritt, enthält sein aktuell laufendes Access-Token den neuen Workspace noch nicht, bis das Token refresht wird. Klarstellen, dass `julyve_enterprise.workspace_memberships` zur Laufzeit die autoritative Quelle für Autorisierung ist (wie in 17.2.2 richtig angedeutet) und nicht ein potenziell veraltetes Array im JWT-Claim!
   * **Tier-Enum:** Im ERD (17.3.2) ist `workspaces.tier` als `('free'|'pro'|'public')` definiert; in 17.5.2 wird für die Quarantäne jedoch `tier: internal` eingeführt. Das `CHECK`-Constraint / Enum in `julyve_enterprise.workspaces` muss zwingend um `'internal'` (und ggf. `'enterprise'` aus Kap. 04) erweitert werden.

---

### Implementierungs-Hinweise

* **Concurrency Control bei `objekt.json`-Updates:**
  `Write-Temp-and-Rename` (`os.replace()`) in 17.2.2 verhindert zwar halb geschriebene/korrupte JSON-Dateien, verhindert aber **keine Lost Updates** (Race Condition: Agent A liest JSON, Agent B liest JSON, Agent A schreibt, Agent B überschreibt Änderung von A). Nutzt pro `objekt_id` ein `fcntl.flock` Lockfile (`.lock`) oder führt ein `version`-Feld (Optimistic Locking / ETag) in `objekt.json` ein. Temp-Files zudem mit eindeutigem Suffix schreiben (`objekt.json.{uuid4().hex}.tmp`), da zwei parallele Requests sonst in dieselbe `objekt.json.tmp` schreiben, bevor `os.replace()` greift!
* **Redundante Workspace-Übergabe im API-Client bereinigen (Phase 4):**
  Im TypeScript-Snippet (`fetchWorkspaceObjektBaum`) wird `workspaceId` gleichzeitig im URL-Pfad (`/api/v1/workspaces/${workspaceId}/...`) **und** im Header (`X-Workspace-Id`) gesendet. Wenn beides gesendet wird, muss das Backend zwingend prüfen, ob `Header == Path` (sonst droht Parameter-Pollution / Authorization-Bypass, falls Middleware den Header prüft, der Controller aber den Pfad nutzt!). Besser: Bei Workspace-gescopten URLs **nur** den Pfad-Parameter als Single Source of Truth verwenden.
* **URL-Slug vs. Workspace-UUID:**
  Die Frontend-Route lautet `/w/{workspace_slug}/studio`, die Backend-API erwartet `/api/v1/workspaces/{workspace_id}/...` (UUID). Stellt sicher, dass das Frontend beim initialen Laden über einen Bootstrap-Endpunkt (`/api/v1/me/workspaces`) die Zuordnung `slug <-> workspace_id` samt der eigenen `workspace_privilege` und `eam_role` für die UI-Button-Steuerung erhält.
* **Performance des Audit-Skripts & Cross-DB-Check:**
  Ergänzt `audit_filesystem_workspace_binding.py` um ein `try/except json.JSONDecodeError`, damit eine einzelne defekte Datei den Nightly-Audit-Run nicht mit einer unbehandelten Exception abbricht, sondern als `CORRUPT_MANIFEST: {d.name}` meldet. Zudem sollte das Skript die `eam_node_id` direkt gegen das jeweilige PostgreSQL-Tenant-Schema validieren.