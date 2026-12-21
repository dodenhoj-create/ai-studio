### Status: **CHANGES_NEEDED** *(Bedingte Freigabe: 3 kleine, aber sicherheits-/datenkritische Restpunkte vor Sprint-Start schärfen)*

Das überarbeitete Konzept (v2) hat einen massiven Qualitätssprung gemacht. Die großen architektonischen Blocker aus Runde 1 (DDL-Deadlock, fehlende Saga-Kompensation, JWT-Staleness, Cutover-Lücke) wurden sauber durch verbindliche Architecture Decisions (`AD-v009-17-05` bis `11`) aufgelöst.

Dennoch gibt es **drei präzise Restlücken** – insbesondere eine gefährliche Sicherheitslücke bei der Build-Runner-Ausführung (Must-Fix 1 ist nur halb geschlossen), ein Cache-Invalidierungs-Widerspruch in Phase 3 und ein Datenverlust-Edge-Case in der neuen Regel `AD-v009-17-09` –, die vor der Implementierung angepasst werden müssen.

---

### Adressierte Punkte

#### 1. Prüfung der 4 Must-Fix-Punkte aus Runde 1

* **Must-Fix 1 (Filesystem- & Runner-Isolation – `AD-v009-17-05`):** ⚠️ **Teilweise adressiert (Lücke bei Code-Execution!)**
  * *Positiv:* Path-Jail-Validierung im AI-Tool-Executor und das Symlink-Verbot wurden aufgenommen.
  * *Kritische Restlücke:* Eine Path-Jail-Validierung im *Tool-Executor* schützt nur vor AI-Agenten-Tools (`read_file`, `write_file`). Sobald jedoch **`pytest` oder ein Build-Runner** vom Nutzer/AI generierten Python-Code ausführt, läuft dieser Code direkt als OS-Prozess und nutzt Standard-Python (`open('/app/data/objekte/idee-fremd/objekt.json')` oder `os.listdir('/app/data/objekte')`) – komplett am Tool-Executor vorbei!
  * *Kleiner Bug im Code-Snippet (17.5.3):* `AD-v009-17-05` verspricht, dass `audit_filesystem_workspace_binding.py` Symlinks via `p.is_symlink()` als `SYMLINK_VIOLATION` meldet – im abgedruckten Python-Code in 17.5.3 fehlt dieser Check jedoch noch (und es fehlt `rglob`, um auch Symlinks *innerhalb* der Objekt-Unterordner zu finden).

* **Must-Fix 2 (DDL-Zirkelbezug `users` ↔ `workspaces` – `AD-v009-17-06`):** ✅ **Vollständig und korrekt adressiert.**
  * `DEFERRABLE INITIALLY DEFERRED` für beide FKs innerhalb einer `BEGIN ... COMMIT`-Transaktion sowie `ON DELETE RESTRICT` lösen das Henne-Ei-Problem in PostgreSQL Lehrbuch-mäßig.

* **Must-Fix 3 (Verteilte Transaktionen / Saga-Pattern – `17.3.4`):** ✅ **Vollständig und korrekt adressiert.**
  * Just-in-Time-Provisioning beim ersten OIDC-Login heilt abgebrochene JML-Joiner-Flows zuverlässig. Staging-Ordner + Cross-Store-Audit sichern die EAM-Bridge sauber ab (Hinweis: Deep-Clone aus 17.2.3 explizit denselben Staging-Mechanismus nutzen lassen).

* **Must-Fix 4 (Multi-Worker Split-Brain beim Index – `17.6 Phase 3`):** ⚠️ **Fast komplett, aber kleiner Widerspruch im Text!**
  * *Positiv:* Die Einführung von `julyve_ws_{short}.fs_object_index` als PostgreSQL-Single-Source-of-Truth ist genau die richtige Architektur.
  * *Widerspruch in Phase 3.1:* Im Text steht erst: *„Beim Booten liest der ObjektIndexService diese Tabelle und **hält einen RAM-Cache bereit**“* und direkt im nächsten Satz: *„Worker 2 sieht den Update von Worker 1 beim nächsten DB-Read“*. Wenn Worker 2 einen lokalen RAM-Cache aus der Boot-Phase hält, macht er bei Lesezugriffen keinen DB-Read und hat weiterhin Stale Data!
  * *Korrektur:* Den lokalen RAM-Cache im Python-Worker streichen! Eine indizierte Abfrage auf `julyve_ws_{short}.fs_object_index` (wenige hundert Zeilen pro Tenant) dauert in PostgreSQL `< 0.5 ms`. Direkt aus PG lesen = 100 % Multi-Worker-konsistent ohne Cache-Invalidierungs-Komplexität.

---

#### 2. Prüfung der übernommenen Empfehlungen (Should-Fix 1, 2, 4, 6)

* **Should-Fix 1 (Zero-Downtime / Cutover – `AD-v009-17-11`):** ✅ **Korrekt umgesetzt.** Read-Only-Maintenance-Window bzw. Dual-Write-Strategie verhindert ungebundene Objekte während des Rollouts. *(Hinweis: In Phase 2 die Reihenfolge beachten – nicht erst `TEST`+`PROD` migrieren und danach Phase 3 bauen, sondern `TEST` komplett Phase 1–5 durchlaufen, danach im Maintenance-Window `PROD` Phase 1–4 ausrollen).*
* **Should-Fix 2 (Kollaborations-Rechte `user` – `17.3.3`):** ✅ **Korrekt umgesetzt.** Das Modell (*„alle Objekte im Workspace bearbeiten; Löschen nur eigene Entwürfe; Root-Projekte löschen nur Owner/Admin“*) ist klar, praxisnah und braucht keine komplexe Teilbaum-ACL.
* **Should-Fix 4 (Workspace-Transfer & EAM-Bridge – `AD-v009-17-10`):** ✅ **Architektonisch richtig adressiert**, aber kleiner **SQL-Bug in der Beschreibung**: In `17.4.2 (5)` steht `UPDATE ... SET workspace_id = $new`. Da EAM-Knoten physisch in getrennten PostgreSQL-Schemata (`julyve_ws_{old}` vs. `julyve_ws_{new}`) liegen, reicht kein `UPDATE` – es muss technisch ein `INSERT INTO julyve_ws_{new}.architecture_nodes SELECT ... FROM julyve_ws_{old}...` gefolgt von `DELETE FROM julyve_ws_{old}...` innerhalb einer DB-Transaktion sein!
* **Should-Fix 6 (JWT-Staleness & Tier-Enum – `AD-v009-17-07` & `08`):** ✅ **Exzellent umgesetzt.***(Mini-Cleanup: Im ASCII-ERD in 17.3.2 steht noch das alte `tier ('free'|'pro'|'public')` – dort bei Gelegenheit `'internal'|'enterprise'` nachziehen).*

---

#### 3. Bewusst weggelassene Punkte (keine externen Kunden / keine Bestands-Kollaboration)

* **Ist das Weglassen konsequent?** ✅ **Ja, absolut konsequent.**
  Wenn die aktuellen 4 IDM-User intern isoliert arbeiten und noch keine externen Kunden auf dem System sind, wäre ein künstlicher Sammel-Workspace (`julyve-core-team`) unnötiger Overhead. Jeder der 4 Bestands-User erhält seinen sauberen `default_workspace_id`, Stufe 1 der Migrations-Kaskade weist seine Projekte dorthin zu, der Rest landet sicher in `legacy-quarantine` (bei Julian Dodenhoff) und kann bei Bedarf per Transfer-API verschoben werden. Das passt nahtlos zusammen.

---

#### 4. Bewertung der neuen Regel `AD-v009-17-09` (Workspace-Löschung bei Owner-Leaver ohne Admin-Nachfolger)

Die Grundidee („Plattform-Admin darf nicht ungewollt zum rechtlichen/fachlichen Owner verwaister Mandantendaten werden“) ist aus Compliance- und DSGVO-Sicht sehr sauber gedacht. **Aber in einem konkreten Szenario ist die aktuelle Formulierung gefährlich:**

* **Das Risiko (Kollateralschaden für aktive `member`):**
  Angenommen, ein Workspace hat **1 `owner`**, **0 `admin`s**, aber **5 aktive Entwickler (`member`)**, die dort seit Monaten produktiv arbeiten. Scheidet der `owner` nun über den JML-Leaver-Prozess aus, greift nach aktuellem Wortlaut sofort Zweig 2 (*„Es existiert kein weiterer Admin → `rm -rf` & `DROP SCHEMA CASCADE`“*). Die Arbeit von 5 aktiven Mitarbeitern wird unwiderruflich vernichtet, nur weil niemand vorher die Rolle `admin` zugewiesen bekam! Zudem gibt es einen technischen Konflikt, falls einer dieser `member` (über Einladungs-Joiner `AD-v009-17-03`) diesen Firmen-Workspace als seinen **einzigen** Workspace (`default_workspace_id`) besitzt – er hätte danach gar keinen persönlichen Ausweich-Workspace, auf den umgebunden werden könnte!
* **Empfohlene Schärfung für `AD-v009-17-09` (3-stufige Kaskade + Soft-Delete):**
  1. **Existiert ein aktiver `admin`?** → Automatischer Ownership-Transfer auf den dienstältesten `admin`.
  2. **Kein `admin`, aber es existieren noch aktive `member`?** → Entweder wird der JML-Leaver-Request mit `HTTP 409 Conflict` blockiert (*„Owner muss vor Deaktivierung einen Nachfolger ernennen oder Mitglieder entfernen“*) **ODER** der dienstälteste aktive `member` (`eam_role != 'stakeholder_viewer'`) wird automatisch zum `owner` hochgestuft.
  3. **Weder `admin` noch aktive `member` (echter verwaister Single-User-/Ghost-Workspace):** → Workspace löschen! (Best Practice: Vor dem physischen `rm -rf` / `DROP SCHEMA` eine 14–30 Tage Soft-Delete-/Archiv-Frist `status = 'pending_deletion'` setzen, um versehentliche Leaver-Trigger im IDM abzufangen).

---

### Neue / Offene Punkte (Zusammenfassung der 3 Rest-Fixes vor Implementierung)

1. **[Security] Runner-/Pytest-Isolation (`AD-v009-17-05`):** Ergänzen, dass Prozesse, die *nutzergenerierten Code ausführen* (`pytest`, Build-Runner), nicht nur per Tool-Path-Jail, sondern auf OS-/Container-Ebene isoliert werden müssen (z. B. `bubblewrap` / `bwrap --ro-bind` oder ephemerer Runner-Container, in den ausschließlich `/app/data/objekte/{projekt_baum_ids}` gemountet wird). Zudem `p.is_symlink()` im Audit-Skript (17.5.3) tatsächlich im Code ergänzen.
2. **[Datenverlust-Schutz] `AD-v009-17-09` absichern:** Verhindern, dass ein Workspace mit noch aktiven `member`-Nutzern hart per `rm -rf` gelöscht wird, nur weil kein `admin` ernannt wurde (Blockade mit `409` oder Promotion des ältesten `member` + Fallback-Regel, falls ein verbleibender User keinen anderen `default_workspace_id` hat).
3. **[Konsistenz] Phase 3.1 & `AD-v009-17-10` glätten:**
   * In Phase 3.1 den lokalen Worker-RAM-Cache streichen und `julyve_ws_{short}.fs_object_index` direkt per SQL abfragen (eliminiert Multi-Worker-Cache-Staleness komplett).
   * In `17.4.2 (5)` klarstellen, dass die Schema-Migration der EAM-Knoten per Cross-Schema `INSERT ... SELECT` + `DELETE` (statt einfachem `UPDATE`) erfolgt.

---

### Fazit: Implementierungsreif?

**Ja — nach Einarbeitung der 3 oben genannten Präzisierungen ist das Konzept voll implementierungsreif.**

Es bedarf **keiner dritten Validierungsrunde** für das Gesamtkonzept. Die Architektur rund um `julyve_enterprise`, das zweistufige RBAC-Mapping, die `DEFERRABLE`-Constraints, die Saga-/JIT-Heilung beim OIDC-Login und die 4-stufige Bestandsmigration mit Quarantäne-Workspace ist hervorragend durchdacht und produktionssicher. Sobald die drei Detail-Korrekturen (insb. Runner-OS-Sandbox und Schutz aktiver `member` bei `AD-v009-17-09`) in die Spezifikation bzw. die Implementierungs-Tickets übernommen sind, kann Phase 1 direkt starten.