-- =====================================================================================
-- ARGON-FIX #2+#5 (Task t_3ddf6e5f) — init_request_context() + SET LOCAL für ALLES
-- Konzept: konzept_v006/99_argon_review.md §7-Korrektur 2 + §6.3
--
-- Problem: SET search_path ohne LOCAL ist ein Session-Level-Befehl. Hinter
-- PgBouncer (transaction mode) wird dieselbe Server-Session von verschiedenen
-- Requests genutzt — ein verbleibender Session-Suchpfad kann den nächsten
-- Request in ein FREMDES Workspace-Schema auflösen (Cross-Tenant-Leak).
--
-- Lösung: EINE Stored Function setzt den Kontext eines Requests atomar und
-- AUSSCHLIESSLICH transaktionslokal (set_config(..., is_local=>true)). Sie wird
-- von _set_rls_gucs() (routers/eam.py, routers/eam_reports.py) als ERSTES
-- Statement innerhalb der Request-Transaktion gerufen. Endet die Transaktion
-- (Commit oder Rollback), setzt PostgreSQL search_path und alle app.*-GUCs
-- automatisch auf den vorherigen Wert zurück — die Server-Session bleibt neutral.
--
-- Idempotent (CREATE OR REPLACE), ausgeführt von database.init_enterprise_meta()
-- direkt nach 0004_multi_tenant_phase1.sql.
-- =====================================================================================

CREATE OR REPLACE FUNCTION julyve_enterprise.init_request_context(
    p_schema_name    TEXT,
    p_workspace_id   UUID,
    p_user_id        TEXT,
    p_eam_role       TEXT,
    p_acl_groups     TEXT DEFAULT '',
    p_is_agent       BOOLEAN DEFAULT FALSE
) RETURNS void AS $$
BEGIN
    -- search_path: transaktionslokal! (Argon-Fix: kein Session-Level-SET mehr)
    PERFORM set_config('search_path',
                       p_schema_name || ',julyve_enterprise,public',
                       true);
    -- RLS-GUCs: alle is_local=true → End-of-Transaction-Reset
    PERFORM set_config('app.current_workspace_id', p_workspace_id::text, true);
    PERFORM set_config('app.current_user_id',      p_user_id::text,      true);
    PERFORM set_config('app.current_user_role',    p_eam_role,           true);
    PERFORM set_config('app.current_user_acl_groups', COALESCE(p_acl_groups, ''), true);
    PERFORM set_config('app.is_agentic_session',   p_is_agent::text,     true);
END;
$$ LANGUAGE plpgsql;
