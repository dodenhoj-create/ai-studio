# Julyve v006 — Dokument 05: Bezahllmodell

**Version:** v006 (Dokument-Sammlung)
**Datum:** 07.11.2026
**Teil der Sammlung:** [05_bezahllmodell.md ← Sie befinden sich hier] · 00_zielbild · 01_eam_datenmodell · 02_ui_konzept · 03_ki_entwicklung · 04_multi_tenant · 06_technologie_stack · 07_roadmap · 99_argon_review
**Querverweise:** Credit-Spalten im Datenmodell siehe `04_multi_tenant.md § 3.1` · Token-Accounting im Gateway siehe `03_ki_entwicklung.md § 5` · API-Key-Limits siehe `04_multi_tenant.md § 4.5`

---

## 1. Dual-Value-Prinzip

Das Dual-Value-Pricing kombiniert **planbare ARR-Umsätze über das EAM-System-of-Record** (Ebene 0 & 1) mit **skalierbaren Verbrauchs-Umsätzen über die KI-Execution-Engine** (Ebene 2) — bei signifikantem Kostenvorteil gegenüber den klassischen SAP-LeanIX-Enterprise-Lizenzen.

v006 liefert **eine einzige, verbindliche Pricing-Matrix** (Argon-Befund 1.3 / Fix 7): Die widersprüchlichen Zahlen aus v005 § 8 (User-Sätze, Knoten-Kontingente) und Multi-Tenant v3 § 7 sind hier harmonisiert. Diese Tabelle ist referenzierend für Implementierung, Stripe-Produktkonfiguration und Sales-Dokus.

## 2. Die Pricing-Matrix (verbindlich, v006)

| Tier | Preis/Monat | Seats (Editors*) | Free Viewer** | EAM-Knoten-Limit (Ebene 1)*** | Run Environments (Ebene 0) | Rate-Limits (API/MCP) | Inkl. KI-Credits/Monat | Schlüssel-Features |
|---|---|---|---|---|---|---|---|---|
| **Kostenlos** | 0 € | 1 | — (kein Kollaborations-Fokus) | 25 | 1 Env (Lokal) | 60 RPM (read) | 20 € (`q_free`) | Basis-Inventory, 5 Core-Reports, 1 User, Free-Viewer-Funktion nicht enthalten |
| **Starter** | 49 € | 1 (Solo) | 0 | 100 | bis 3 Envs | 300 RPM | 200 € (`q_paid`) | 12 Reports, Free-Draw-Diagrams, API-Keys (Limit § 6) |
| **Professional** | 149 € | bis 5 | **unbegrenzt** | 500 | bis 10 Envs | 1.200 RPM + MCP read | 600 € (`q_paid`) | Alle 28+ Reports & Diagrams, 4-Owner-Governance, EU-AI-Act-Register, **Free Viewer aktiviert** |
| **Business** | 399 € | bis 25 | unbegrenzt | 2.500 | unbegrenzt | 3.000 RPM + Full MCP + BYOK (Azure/AWS) | 1.800 € (`q_paid`) | 1-Klick-LeanIX-Importer (inkl. AHD/GEHE-Schema), Surveys, SBOM, GRC/DSGVO-Export |
| **Enterprise** | ab 999 € | verhandelbar | unbegrenzt | 10.000 bis unbegrenzt | unbegrenzt | 10.000+ RPM, Custom Service PATs, On-Prem vLLM | 5.000 €+ (`q_paid`/dedicated) | AG-Grid-Enterprise-Features, 8-Rollen-RBAC voll, Object-Level-ACLs, SAML/OIDC-SSO, Read-Replica-SLA |

\* **Seats zählen nur schreibende Nutzer (Editors):** Admin, Architect, Developer, Application-Owner — die `workspace_privilege`-Klassen `owner`/`admin`/`member` mit Schreibrechten (`04_multi_tenant.md § 2`). `billing_only` zählt nicht als Editor-Seat.

\** **Reine `stakeholder_viewer` und Sign-Off-Owner sind ab Professional-Tier unbegrenzt kostenlos.** Das rettet den „Free Viewer"-Hebel aus v005 § 8 (Argon-Befund 5.1): Ein Professional-Kunde kann Business Owner, Data Owner oder CIO als Viewer/Sign-Off-User einladen, ohne von 149 € auf 399 € upgraden zu müssen — Voraussetzung dafür, dass das 4-Säulen-Ownership-Modell ohne Kosten-Reibung im Unternehmen ausgerollt wird (das war der strategische Fehler in v3 § 7, wo Viewer voll aufs Seat-Limit zählten).

\*** Analog LeanIX werden Knoten mit `lx_exclude_from_quota = true` sowie standardmäßig `UserGroup`- und `Provider`-Knoten nicht auf das Kontingent angerechnet.

**Konsistenz mit den Quellen:** Die Knoten-Kontingente folgen der v005-Linie (25/100/500/2.500/10.000+); die User-Zählung folgt der v3-Regel „Seats = schreibende Nutzer" — verknüpft über die Free-Viewer-Freigabe ab Professional. Der kostenlose 0-€-Tier existiert damit wieder (in v3 gestrichen) — er ist der Sofort-Einstieg ohne Stripe-Wall (`04_multi_tenant.md § 5.1`).

## 3. Free-Viewer-Hebel (Enterprise-Sales-Argument)

1. **Viral-Adoption durch LeanIX-Gewohnheit:** In Konzernen sind Lesende (Fachbereichsleiter, PM, Einkauf) bei LeanIX „frei" — Julyve übernimmt genau dieses Verkaufsargument ab Professional.
2. **4-Säulen-Ownership braucht Viewers:** Business-/Data-Owner-Sign-Offs kommen überwiegend von Nicht-Editoren; ohne kostenlose Viewer bliebe der `stakeholder_viewer`-Rundlauf wirtschaftlich unnutzbar.
3. **Upgrade-Pfad:** Free-Viewer erhalten Portals-Sicht (`02_ui_konzept.md § 2`, More-Menü) und Surveys-Links; die Konversion zu bezahlten Seats folgt der Nutzung, nicht der Wand.

## 4. Credit-Ledger: NUMERIC(12,4), append-only, atomar

### 4.1 Keine INTEGER-Credits (Argon-Befund 3.2 / Fix 4)

`credits_total INTEGER 200` kann keine API-Kosten im Cent-/Sub-Cent-Bereich abrechnen. v006 nutzt:

- Spalten `NUMERIC(12,4)` auf `julyve_enterprise.workspaces` (`04_multi_tenant.md § 3.1`): `credits_total`, `credits_remaining` — Einheit **Euro-Credits** mit 4 Dezimalstellen (0,0001 € Auflösung; deckt Sub-Cent-Tokenpreise ab).
- Append-only-Tabelle `julyve_enterprise.workspace_credit_ledger`:

```sql
CREATE TABLE julyve_enterprise.workspace_credit_ledger (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workspace_id    UUID NOT NULL,
    delta           NUMERIC(12,4) NOT NULL,        -- negativ = Verbrauch, positiv = Aufladung/Reset
    reason          TEXT NOT NULL,   -- 'llm_call'|'llm_job_step'|'monthly_reset'|'plan_grant'|'reservation'|'reservation_release'
    ref_type        TEXT,            -- 'api_request'|'arq_job'|'proposed_change_release'...
    ref_id          TEXT,
    provider        TEXT,            -- 'mistral'|'azure_openai'|'bedrock'|'vllm'|NULL bei BYOK
    user_id         UUID,            -- Ausloeser oder NULL (service_account)
    key_id          UUID,            -- Ausloesender Key oder NULL
    balance_after   NUMERIC(12,4) NOT NULL,        -- Revisionssichere Fortschreibung
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 4.2 Atomarer Credit-Abzug & append-only Ledger (Argon-Fix 4: Race-Condition-Prevention, NUMERIC(12,4))

Der v3-Middleware-Check `if credits_remaining > 0` erlaubt bei 5 restlichen Credits 10 parallele Requests → Konto tief im Minus. v006 zwingt den atomaren Abzug:

```sql
UPDATE julyve_enterprise.workspaces
SET    credits_remaining = credits_remaining - $est_cost
WHERE  id = $ws
  AND  credits_remaining >= $est_cost
RETURNING credits_remaining;
-- 0 betroffene Zeilen => Credit-Fehler (HTTP 402/429), KEIN Job-Start
```

Keine Read-then-Write-Sequenz, kein `SELECT … FOR UPDATE`-Race-Fenster.

### 4.3 Credit-Reservation für Multi-Step-Jobs (Argon-Befund 3.1)

Ein Ebene-2-Generierungs-Job („Generate Code & Run Pytest Suite" über 12 Module) darf nicht bei Modul 7/12 wegen Credit-Erschöpfung als `AI_GENERATING`-Zombie enden:

1. **Reservation (Pre-Auth):** Vor Job-Start werden die geschätzten Credits reserviert (atomar nach § 4.2; Buchung `delta` als `reservation`, `credits_remaining` sinkt sofort).
2. **Ablauf während des Jobs:** Reservierte Beträge sind für **andere** Requests gesperrt — der laufende Job wird immer sauber beendet.
3. **Abrechnung:** Nach jedem Schritt wird das `token_usage_stats`-Ist gegen die Reservation verrechnet (`reservation_release` inkl. Differenzbuchung); Rest-Rückgabe geht ans Workspace zurück.
4. **Soft-Overdraft-Puffer:** Unterschreitet der Ist die Reservation (z. B. Modell-Wechsel auf günstigeren Provider), wird der laufende Job fertig ausgeführt; erst der **nächste** Job trifft den 402-Gate. `AI_GENERATING`-Zustände werden nie wegen Credits abgebrochen — nur durch Fehler/User-Abbruch mit sauberem Rollback des Lifecycle-Status.
5. **Recovery:** arq-Jobs persistieren den Reservation-Snapshot im Job-Payload; bei Worker-Crash nach TTL-Überschreitung wird die Reservation automatisch freigegeben (kein verbranntes Guthaben).

## 5. BYOK: kein Credit-Abzug (Argon-Befund 5.4)

Bei aktivem **BYOK** (Business/Enterprise: eigener Azure-OpenAI- oder AWS-Bedrock-Key; `03_ki_entwicklung.md § 5`) zahlt der Kunde die Token-Kosten direkt an Microsoft/AWS — Julyve hat keine Inferenzkosten und drosselt nicht:

- Token-Verbrauch wird **trotzdem** vollständig in `architecture_nodes.token_usage_stats` protokolliert (Transparenz + Drift-/Budget-Sicht).
- `credits_remaining` wird bei BYOK-Routen **nicht** reduziert (Ledger-`delta = 0` mit `provider`-Vermerk `byok`).
- Wechselt ein Workspace zwischen BYOK- und Plattform-Routen, entscheidet die Route des konkreten Calls (`workspaces.settings.ai_routing`), nicht der Tier allein.

## 6. API-Key-Limits pro Tier (Account-Sharing-Prevention)

Koppelt an `04_multi_tenant.md § 4.5`:

| Tier | personal_proxy-Keys (gesamt, Workspace) | Concurrent-Requests pro Key |
|---|---|---|
| Kostenlos | 1 | 1 |
| Starter | 2 | 2 |
| Professional | 5 | 4 |
| Business | 25 | 8 |
| Enterprise | verhandelbar | verhandelbar |

- Zusätzlich Client-Fingerprint-Detection (simultane Nutzung eines personal_proxy aus unterschiedlichen IPs/IDE-Fingerprints → Warnung/Temp-Ban).
- Service-Account-Keys zählen in ein separates, Purpose-gebundenes Kontingent (nächtliche Pipelines sind dokumentiert, keine Sharing-Lücke).
- `stakeholder_viewer`-Keys sind read-only und RLS-identisch gefiltert (`04_multi_tenant.md § 4.1`).

## 7. Stripe-Integration

- Products/Prices: 5 Tiers gemäß § 2; monatliche Abrechnung (Jahresrabatt optional).
- Webhooks an Workspace gekoppelt (`04_multi_tenant.md § 9`): `subscription.created/updated/deleted` → `workspaces.tier`, `tier_status`, `credits_total` (Reset auf neues Kontingent, alte Rest-Credits verfallen **nicht** silent — Übertragungsregeln: Rest-Credits bis Monatsende + 1 Fristmonat).
- Credit-Nachkauf (Add-on): 100-€-Credit-Pakete als Metered-Billing/Pre-Paid-Produkt, Buchung via Ledger (`plan_grant`).
- Dunning: `past_due` → Workspace bleibt 7 Tage voll nutzbar, dann read-only bis Zahlung (keine Datensperre der Export-Funktion).

---

**Weiter:** `06_technologie_stack.md` — Gunicorn, Redis-Split, PgBouncer (statement_cache_size=0), SET LOCAL, Crypto-Shredding und Pseudonymisierung.
