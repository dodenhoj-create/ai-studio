Hier ist die strukturierte Validierung des Konzepts **`konzept-ws-invite-15` (v009)** aus Sicht der Enterprise Architecture, IT-Security und KI-Governance.

---

### 1. Kritische Punkte (must-fix)

Diese Punkte verletzen die im Konzept selbst definierten Architektur-Prinzipien (Boundary-Verletzung) oder stellen reale Sicherheits-/Datenschutzrisiken dar und müssen vor der Implementierung korrigiert werden:

1. **Schwerer Architektur-Widerspruch zwischen Kapitel 15.2 und dem Code in 15.7.3 (KMS-Boundary-Verletzung):**
   * **Befund:** In Abschnitt **15.2** ist explizit und völlig korrekt festgelegt: *„Das AI Studio Backend darf daher niemals direkt schreibend auf `julyve_enterprise.users` zugreifen. Jede Einladung wird über den internen IDM-Endpunkt `/api/users/jml/join-invite` geroutet, der den KMS-gestützten Key Encryption Key (KEK) hält.“*
   * **Widerspruch:** Im Python-Code unter **15.7.3** (`backend/app/api/v1/endpoints/workspace_members.py` im AI Studio) importiert das AI Studio Backend jedoch `compute_email_blind_index, decrypt_pii, encrypt_pii` und führt direkte `INSERT INTO julyve_enterprise.users`-Befehle aus.
   * **Fix:** Der Code in 15.7.3 muss zwingend getrennt werden! Entweder gehört die SQL-/Krypto-Logik in den **IDM-Service** (`POST /api/users/jml/join-invite`) und der AI-Studio-Endpoint macht lediglich einen `httpx`-S2S-Call (wie im Sequenzdiagramm 15.2 dargestellt), oder das Sequenzdiagramm ist falsch. Aus Security-Sicht darf der KMS-PII-Key nur im IDM liegen, niemals im AI Studio Backend.
2. **Account Takeover / Session Confusion bei Pfad B (Existing Global User / JML Mover):**
   * **Befund:** In **15.4 (Fall B)** steht: *„Nach Verifikation des Tokens (und ggf. bestehender SSO-Session oder Login) wird `workspace_memberships.status` sofort auf `'active'` gesetzt.“* Und im E-Mail-Template (15.5): *„Falls Sie bereits ein Julyve-Konto besitzen, wird dieser Workspace nach dem Klick direkt Ihrem bestehenden Konto hinzugefügt.“*
   * **Risiko:** Wenn ein bereits existierender Nutzer `A` eingeladen wird, den E-Mail-Link aber weiterleitet oder auf einem geteilten Rechner öffnet, auf dem Nutzer `B` eingeloggt ist, oder wenn der Link ohne vorherigen Login-Zwang ein Session-JWT für `A` ausstellt, entsteht eine gravierende **Authentication Bypass / Account Takeover**-Lücke.
   * **Fix:** Für **Pfad B (`users.status == 'active'`)** darf der Einladungs-Token **niemals** ein Login-Token ausstellen oder ein Passwort überschreiben! Der Endpunkt `/api/auth/invite/accept` muss prüfen: Ist der Ziel-User bereits `active`, muss der Aufrufer ein gültiges IDM-JWT vorweisen, dessen `sub` (`user_id`) exakt mit dem `user_id`-Eintrag der Einladung übereinstimmt (oder sich zunächst regulär einloggen).
3. **DSGVO Art. 5 (1) e & Art. 17 – Unbefristete Speicherung von Nicht-Nutzern („Tombstone-PII“):**
   * **Befund:** In **15.4 (Punkt 4)** wird festgelegt, dass bei einem Widerruf (`revoked`) oder Ablauf (`expired`) einer Einladung für einen *neuen* Nutzer, der der Plattform nie beigetreten ist, der Datensatz in `julyve_enterprise.users` als „Tombstone-Eintrag“ dauerhaft erhalten bleibt.
   * **Rechtliches Risiko:** Eine eingeladene Person hat weder den Nutzungsbedingungen zugestimmt noch existiert eine vertragliche Beziehung. Die Rechtsgrundlage (berechtigtes Interesse gem. Art. 6 (1) f DSGVO für die Einladung) entfällt nach Ablauf/Widerruf der Einladung. Auch AES-256-GCM-verschlüsselte E-Mail-Adressen + Blind-Index gelten nach DSGVO als personenbezogene Daten (nicht anonymisiert), solange der Schlüssel im KMS existiert.
   * **Fix:** Die IDM-Regel *„Deaktivierung statt Löschen“* gilt für Nutzer, die aktiv waren (Audit-Trail für Änderungen an Architektur-Knoten/KI-Prompts). Für `users` im Status `'invited'`, die **nie** aktiv waren (`joined_at IS NULL`) und nach z. B. 30 Tagen `expired` oder `revoked` sind, muss ein **Crypto-Shredding / PII-Purge** erfolgen (`email_encrypted = NULL`, `name_encrypted = NULL`, `email_bidx = NULL`, `status = 'purged'`).
4. **Fehlende Behandlung von global gesperrten Nutzern (`users.status == 'suspended'`):**
   * **Befund:** Im Code (15.7.3) wird bei `existing_user` nur geprüft, ob `existing_membership["status"] == "active"`. Es wird **nicht** geprüft, ob `existing_user["status"] == "suspended"` (z. B. durch einen globalen JML-Leaver-Prozess oder Security-Sperre).
   * **Fix:** Wenn `existing_user.status == 'suspended'`, muss die Einladung mit `HTTP 403 ERR_USER_GLOBALLY_SUSPENDED` abgelehnt werden; eine Workspace-Einladung darf keinen global gesperrten Account reaktivieren.

---

### 2. Lücken (should-add)

Diese Punkte fehlen für einen reibungslosen Produktionsbetrieb und sollten im Konzept ergänzt werden:

1. **KI-Governance & EU AI Act / Mandanten-Compliance (External Guest Guardrail):**
   * Da es sich um ein **AI Studio** mit Zugriff auf Unternehmens-Architekturdaten (`architecture_nodes`) und KI-Sidecars (A2A, Credit-Ledger-Verbrauch) handelt, fehlt eine Governance-Kontrolle für externe Domains.
   * *Ergänzung:* Ein Workspace-Admin sollte nicht versehentlich `konkurrent@gmail.com` einladen können, wenn der Mandant eine Domain-Restriktion (`allowed_email_domains: ["ahd.de", "julyve.de"]`) konfiguriert hat. Zudem verbraucht die Rolle `user` KI-Credits aus dem Credit-Ledger des Workspaces – darauf sollte im UI bei Auswahl von `user`/`admin` hingewiesen werden.
2. **Inkonsistenzen bei URLs und Tabellennamen bereinigen:**
   * **Tabellenname:** In **15.5** steht `julyve_enterprise.workspace_invites`, in **15.7.1** werden die Spalten aber in `julyve_enterprise.workspace_memberships` per `ALTER TABLE` hinzugefügt. (15.5 muss auf `workspace_memberships` korrigiert werden).
   * **Invite-URL:** In **15.4** lautet der Link `/auth/accept-invite?token=...`, in **15.5** und **15.10** hingegen `/auth/invite?token=...`. Bitte auf eine kanonische Route vereinheitlichen.
   * **HTTP-Statuscode R-04 vs. Implementierung:** In Entscheidungstabelle **15.3 (R-04)** steht `owner -> owner = 422 Unprocessable Entity` mit `ERR_INVITE_OWNER_FORBIDDEN`. Da `InvitableRole = Literal["viewer", "user", "admin"]` in Pydantic definiert ist, wirft FastAPI zwar automatisch `422`, aber mit einem generischen Pydantic-Validierungsfehler statt `ERR_INVITE_OWNER_FORBIDDEN`. Zudem wirft `R-08` (`admin -> owner`) dadurch ebenfalls `422` statt wie in der Tabelle gefordert `403 Forbidden`! Wenn `R-08` zwingend `403` liefern soll (für den Pytest-Testfall), muss `WorkspaceRole` im Request-Schema erlaubt sein und die Prüfung explizit im Handler vorab erfolgen.
3. **E-Mail-Enumeration & Pre-Verify-Endpoint für `/auth/invite`:**
   * Das Frontend unter `/auth/invite?token=...` muss vor dem Anzeigen der UI wissen, ob es das Formular *„Passwort festlegen“* (Pfad A: Neuer User) oder den Button *„Mit bestehendem Konto beitreten“* (Pfad B: Aktiver User) rendern soll.
   * Dazu fehlt in **15.7.2** ein lesender Endpunkt: `GET /api/auth/invite/verify?token=...` (liefert `{workspace_name, inviter_name, requires_password_setup: bool, masked_email}`).
   * *Wichtig:* E-Mail-Security-Gateways (z. B. Microsoft Defender Safe Links, Mimecast) rufen Links in E-Mails automatisiert per `GET` ab. Das Einlösen (Invalidieren des Tokens) darf daher **niemals** bei `GET` passieren, sondern zwingend erst beim `POST /api/auth/invite/accept`!
4. **Umgang mit bestehenden `suspended`-Memberships beim Re-Invite:**
   * Im Code (15.7.3) steht der Kommentar `# Re-Invite bei Status 'invited', 'expired' oder 'revoked'`, das `if existing_membership:` fängt aber auch `status == 'suspended'` ab und überschreibt ihn stillschweigend auf `'invited'`. Es sollte explizit definiert werden, ob ein zuvor aus dem Workspace entfernter User (`suspended`) über denselben Invite-Flow reaktiviert werden darf (und falls ja, eigenes Audit-Event `JML_MEMBER_REINVITED`).

---

### 3. Verbesserungen (nice-to-have)

1. **PII-Sichtbarkeit für `viewer` in `GET /members` einschränken (Datensparsamkeit):**
   * Gemäß Tabelle **15.7.2** darf auch die Rolle `viewer` (oft externe Gäste/Partner, wie im Wireframe 15.6.1 `gast.architekt@partner.de`) den Endpunkt `GET /api/v1/workspaces/{id}/members` aufrufen und erhält alle entschlüsselten E-Mail-Adressen aller Mitglieder und offenen Einladungen.
   * *Empfehlung:* Für `viewer` sollten fremde E-Mail-Adressen maskiert (`y***@julyve.de`) und ausstehende Einladungen (`status IN ('invited', 'expired')`) komplett ausgeblendet werden.
2. **Transaktionale Outbox statt direktem `enqueue` nach `db.commit()`:**
   * In 15.7.3 erfolgt `await db.commit()` und danach `await enqueue_workspace_invite_email(...)`. Fällt Redis/RabbitMQ in genau dieser Millisekunde aus, ist der User in der DB angelegt, der `raw_token` (der nur im RAM existierte!) ist verloren und es geht keine E-Mail raus. (Workaround über „Erneut senden“ im UI ist vorhanden, daher nur nice-to-have).
3. **Vermeidung von N+1 KMS/Crypto-Aufrufen in `list_workspace_members`:**
   * Falls `decrypt_pii()` lokale Envelope-Decryption (mit gecachtem DEK im RAM) nutzt, ist die Schleife in 15.7.3 unproblematisch. Sollte `decrypt_pii()` jedoch einen Netzwerk-Call zum KMS machen, führt ein Workspace mit 100 Mitgliedern zu 200 KMS-Calls pro Seitenaufruf.

---

### 4. Gesamteinschätzung: **CHANGES_NEEDED**

**Begründung:**
Das Konzept ist strukturell hervorragend ausgearbeitet (sehr klare State Machine, sauberes Token-Hashing mit SHA-256, Least-Privilege-Default `viewer` und nahtlose Einbettung in die Multi-Tenant-Architektur). 

Vor der Freigabe zur Implementierung (**Phase 1 & 2**) müssen jedoch zwingend die **4 kritischen Punkte** behoben werden – insbesondere die **Auflösung des Widerspruchs zwischen S2S-IDM-Delegation (15.2) und direktem DB-/Krypto-Zugriff im AI-Studio-Backend (15.7.3)**, die **Absicherung von Pfad B gegen Account Takeover** sowie die **Anpassung des Pydantic-Schemas für die RBAC-Regeln R-04 vs. R-08 (`422` vs. `403`)**.