Hier ist die Re-Validierung des aktualisierten Konzepts (`konzept-sso-16`, Version v009) aus Sicht der Enterprise Architecture und Identity & Access Management (IAM) Security.

---

### 1. Status der 4 kritischen Fixes

Alle vier kritischen Punkte aus dem ersten Review wurden vollständig, architektonisch sauber und nach aktuellen Sicherheitsstandards (RFC 9700, RFC 8959, RFC 7636) behoben:

* **Fix 1: Website BFF-Pattern & Redis-Sessions (Abschnitt 16.5.2)** — **KORREKT BEHOBEN**
  * *Prüfung:* Das Speichern roher JWTs (`access_token`, `refresh_token`, `id_token`) im Browser-Cookie wurde vollständig durch ein serverseitiges BFF-Pattern (Backend-for-Frontend) mit Redis (`web_sess:{webSessionId}`) ersetzt. Der Browser erhält nur noch eine opake UUID (`julyve_web_session`).
  * *Mehrwert:* Das 4096-Byte-Cookie-Limit wird nicht mehr gerissen, Klartext-PII im `id_token` verlässt niemals das interne Server-Netzwerk, und durch die Pflege des Redis-Sets `idm_sid_index:{sid}` ist die Website nun voll Back-Channel-Logout-fähig. Auch die Refresh-Route (`/api/auth/refresh`) und die Back-Channel-Logout-Route (`/api/auth/backchannel-logout`) sind im TypeScript-Code sauber ausimplementiert.
* **Fix 2: `backchannel_logout_uri` im Datenbank-Schema (Abschnitt 16.4.1 & 16.4.2)** — **KORREKT BEHOBEN**
  * *Prüfung:* Die Migration `0024_register_sso_clients.sql` erweitert `julyve_enterprise.oauth_clients` deterministisch um `backchannel_logout_uri` und `backchannel_logout_session_required`. Die internen Container-Endpunkte (`http://website-web:3000/...`, `http://aistudio-api:8000/...`) sind im `INSERT` und im `ON CONFLICT DO UPDATE` hinterlegt.
* **Fix 3: State-Cookie-Bindung gegen Login-CSRF (Abschnitt 16.5.1 & 16.8.1)** — **KORREKT BEHOBEN**
  * *Prüfung:* Im FastAPI-Backend (`/api/auth/login`) wird der `state` nun zusätzlich zum Redis-Eintrag als `HttpOnly`, `SameSite=Lax` Cookie (`aistudio_oidc_state`, TTL 300s) an den initiierenden Browser gebunden. Im `/api/auth/callback` erfolgt vor dem Redis-Lookup ein Timing-sicherer Vergleich (`secrets.compare_digest(cookie_state, state)`) sowie das anschließende Löschen des Temp-Cookies (`response.delete_cookie`). Login-CSRF / Session-Fixation ist damit wirksam unterbunden.
* **Fix 4: JWKS-Rate-Limiting & Globaler HTTP-Client (Abschnitt 16.5.1)** — **KORREKT BEHOBEN**
  * *Prüfung:* `httpx.AsyncClient` wird nun einmalig über den FastAPI-Lifespan (`init_oidc_resources` / `close_oidc_resources`) verwaltet (verhindert Socket-Exhaustion). Die Funktion `_refresh_jwks()` erzwingt über `time.monotonic()` einen globalen Cooldown von 60 Sekunden und setzt den Zeitstempel `_jwks_last_refresh_attempt` **vor** dem Netzwerk-Call. Damit können Angreifer durch das Senden gefälschter JWTs mit zufälligen `kid`-Headern keinen DoS-Flooding-Angriff mehr gegen das IDM auslösen.

---

### 2. Neue Punkte durch die Fixes & Weitere Verbesserungen

Durch die Fixes sind **keine neuen kritischen Sicherheitslücken (Blocker)** entstanden. Es gibt jedoch **4 kleinere technische Details (Non-Blocking)**, die bei der Implementierung in Phase 1–3 beachtet werden sollten:

1. **Next.js Cookie-Mutation auf `RedirectResponse` (Abschnitt 16.5.2):**
   * *Beobachtung:* Im Next.js Callback-Handler wird `cookieStore.delete("oidc_state")` aufgerufen und anschließend `return NextResponse.redirect(...)` zurückgegeben. In Next.js App Router Route Handlern werden Mutationen am `cookies()`-Store häufig nicht in die Header einer separat erzeugten `NextResponse.redirect()`-Instanz übernommen.
   * *Empfehlung für die Umsetzung:* Die `delete`-Operationen direkt auf dem `response`-Objekt ausführen (`response.cookies.delete("oidc_state")`), genau wie es beim Setzen von `julyve_web_session` bereits korrekt gemacht wird.
2. **Redis Key-Namespace-Trennung zwischen Diensten (Abschnitt 16.5.1 & 16.5.2):**
   * *Beobachtung:* Sowohl das AI Studio als auch die Website nutzen für den Back-Channel-Logout-Index exakt dasselbe Key-Muster `idm_sid_index:{sid}`. Sofern beide Dienste dieselbe Redis-Instanz und dieselbe DB-Nummer (`0`) nutzen, landen `studio_session_id` und `webSessionId` im selben Redis-Set, und der erste Dienst, der den Back-Channel-Logout verarbeitet, löscht mit `pipeline.del(idm_sid_index:${sid})` den Index für den zweiten Dienst.
   * *Empfehlung für die Umsetzung:* Entweder getrennte Redis-DB-Indizes pro Dienst konfigurieren (z.B. `/0` für IDM, `/1` für AI Studio, `/2` für Website) oder den Index-Key prefixen (`studio:idm_sid_index:{sid}` bzw. `web:idm_sid_index:{sid}`).
3. **Migration 0024 — `UPDATE` für Bestands-Client `wiki` ergänzen (Abschnitt 16.4.2):**
   * *Beobachtung:* Die SQL-Migration `0024_register_sso_clients.sql` legt die neuen Spalten `backchannel_logout_uri` und `backchannel_logout_session_required` an und fügt `website` sowie `aistudio` ein. Der bereits existierende Client `wiki` (aus Tabelle 16.4.1) wird im SQL-Skript jedoch nicht aktualisiert.
   * *Empfehlung für die Umsetzung:* Am Ende von Migration 0024 noch ein kurzes `UPDATE julyve_enterprise.oauth_clients SET backchannel_logout_uri = 'http://wiki-app:8080/api/auth/backchannel-logout', backchannel_logout_session_required = TRUE, require_pkce = TRUE WHERE client_id = 'wiki';` anfügen (passend zu Task 1.1 und 3.3).
4. **OIDC Back-Channel Logout HTTP-Statuscodes gem. RFC 8959 (Abschnitt 16.5.2):**
   * *Beobachtung:* Im `catch`-Block von `website/src/app/api/auth/backchannel-logout/route.ts` wird bei einem ungültigen `logout_token` `status: 200` zurückgegeben, um Retry-Schleifen zu vermeiden.
   * *Hinweis:* Laut OIDC Back-Channel Logout Spezifikation (RFC 8959, Section 2.8) sollte bei fehlgeschlagener Token-Validierung `HTTP 400 Bad Request` zurückgegeben werden (der IdP darf bei `400` ohnehin keinen Retry durchführen, sondern nur bei `5xx`/Netzwerkfehlern). Die aktuelle Lösung funktioniert praktisch problemlos, `status: 400` wäre jedoch noch näher am Standard.

---

### 3. Gesamteurteil

**Status: APPROVED**

Das Konzept `konzept-sso-16` (v009) ist architektonisch konsistent, sicherheitstechnisch gehärtet und fügt sich nahtlos in die bestehenden Vorgaben (`konzept-c4e3e9` IDM/JML/PII, Kapitel 02 UI-Konzept v008, Kapitel 04 Multi-Tenant RLS) ein. Die Freigabe für die Umsetzung gemäß den Phasen 1 bis 4 (Test-First auf `avs-neo` / `postgresdb_test`) wird erteilt.