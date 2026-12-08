-- =====================================================================================
-- EAM V005 SPRINT 1.2 (KONZEPT 005-REV2 §4.1): LTREE-HIERARCHIE-BACKFILL
--
-- Sprint-Task 1.2: Migration — bestehende Knoten bekommen hierarchy_path basierend
-- auf der Parent-Verkettung (relToChild-Edges), plus Sync-Trigger fuer zukuenftige
-- Inserts. Ziel: Sub-Tree-Queries via `WHERE hierarchy_path <@ '<root-pfad>'`.
--
-- Pfad-Schema: root.ws_<12-hex-der-workspace>.<NodeTyp>.<uuid-ohne-bindestriche>
--              (1 Ebene pro Knoten: Typ + ID-Label, GiST-Index macht <@ schnell)
--
-- EDGE-RICHTUNG (LeanIX-Parität): relToChild: parent → child,
--                                 relToParent: child → parent.
--
-- Idempotent: nur Knoten mit hierarchy_path IS NULL werden gefüllt. Bestehende
-- Pfade (Legacy-RunEnvironment 'root.ws_test.*') bleiben erhalten. Re-Run nach
-- Semantik-Fix: Abschnitt 0 setzt vorher eigene Signature-Roots zurück.
-- Backfill via rekursiver CTE (Zyklus-Schutz: max 30 Ebenen, Mehrfach-Parents:
-- kuerzester Pfad gewinnt via DISTINCT ON ... ORDER BY nlevel).
-- =====================================================================================

SET search_path TO julyve_enterprise, public;

BEGIN;

-- ---------------------------------------------------------------------------------
-- 1. Helper: sicheres ltree-Label (erster Char ist A-Za-z oder _, Rest ohne '.')
--    ltree-Labels dürfen alles außer '.' enthalten, MÜSSEN aber mit A-Za-z, _ oder
--    einer Ziffer danach beginnen dürfen — wir normalisieren strikt: nur
--    [A-Za-z0-9_] bleiben, nicht-leere Ziffer-leading Labels bekommen ein 'n' vorangestellt.
-- ---------------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION node_label(name text) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    v_text text;
BEGIN
    IF name IS NULL THEN
        RETURN 'x';
    END IF;
    -- Nur Buchstaben, Ziffern, Unterstrich behalten; alles andere zu '_'
    v_text := regexp_replace(split_part(name, '.', 1), '[^A-Za-z0-9_]', '_', 'g');
    IF v_text = '' THEN
        v_text := 'x';
    END IF;
    -- ltree-Label darf nicht mit einer Ziffer beginnen
    IF v_text ~ '^[0-9]' THEN
        v_text := 'n' || v_text;
    END IF;
    RETURN left(v_text, 32);
END;
$$;

-- ---------------------------------------------------------------------------------
-- 2. Sync-Trigger: relToChild-Insert füllt hierarchy_path des Kindes aus dem Pfad
--    des Elternknotens (nur wenn der Kind-Pfad noch NULL ist — bestehende Pfade
--    bleiben unangetastet). Kompensiert, dass der LeanIX-Importer und lokale
--    Importer hierarchy_path nicht setzen.
-- ---------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_fn_sync_child_hierarchy_path() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
DECLARE
    v_parent_path ltree;
BEGIN
    SELECT n.hierarchy_path INTO v_parent_path
      FROM architecture_nodes n
     WHERE n.workspace_id = NEW.workspace_id
       AND n.id = NEW.source_id;
    IF v_parent_path IS NULL THEN
        -- Elternknoten noch ohne Pfad: Backfill-Kommando bleibt zuständig
        RETURN NEW;
    END IF;
    UPDATE architecture_nodes n
       SET hierarchy_path = v_parent_path
                        || node_label(n.node_type::text)
                        || node_label(n.id::text)
     WHERE n.workspace_id = NEW.workspace_id
       AND n.id = NEW.target_id
       AND n.hierarchy_path IS NULL;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_child_hierarchy_path ON architecture_edges;
CREATE TRIGGER trg_sync_child_hierarchy_path
AFTER INSERT OR UPDATE OF edge_type ON architecture_edges
FOR EACH ROW
WHEN (NEW.edge_type = 'relToChild' AND NEW.deleted_at IS NULL)
EXECUTE FUNCTION trg_fn_sync_child_hierarchy_path();

-- ---------------------------------------------------------------------------------
-- 3. Backfill: rekursiver CTE über relToChild-Kanten.
--    ROOT = Knoten ohne eingehende relToChild-Kante (kein Elternelement).
--    Zyklus-Schutz lvl < 30; Mehrfach-Parents: kürzester Pfad (DISTINCT ON).
-- ---------------------------------------------------------------------------------

WITH RECURSIVE tree AS (
    SELECT n.workspace_id, n.id,
           ('root.ws_' || left(replace(n.workspace_id::text, '-', ''), 12)
                || '.' || node_label(n.node_type::text)
                || '.' || node_label(n.id::text))::ltree AS p,
           0 AS lvl
      FROM architecture_nodes n
     WHERE n.hierarchy_path IS NULL
       AND n.deleted_at IS NULL
       AND NOT EXISTS (
            SELECT 1
              FROM architecture_edges e
             WHERE e.workspace_id = n.workspace_id
               AND e.target_id = n.id
               AND e.edge_type = 'relToChild'
               AND e.deleted_at IS NULL
       )
    UNION ALL
    SELECT c.workspace_id, c.id,
           t.p || node_label(c.node_type::text) || node_label(c.id::text),
           t.lvl + 1
      FROM architecture_nodes c
      JOIN architecture_edges e
        ON e.workspace_id = c.workspace_id
       AND e.target_id = c.id
       AND e.edge_type = 'relToChild'
       AND e.deleted_at IS NULL
      JOIN tree t
        ON t.workspace_id = e.workspace_id
       AND t.id = e.source_id
     WHERE c.hierarchy_path IS NULL
       AND c.deleted_at IS NULL
       AND t.lvl < 30
),
backfill AS (
    SELECT DISTINCT ON (workspace_id, id) workspace_id, id, p
      FROM tree
     ORDER BY workspace_id, id, nlevel(p), p
)
UPDATE architecture_nodes n
   SET hierarchy_path = b.p,
       updated_at = NOW()
  FROM backfill b
 WHERE n.workspace_id = b.workspace_id
   AND n.id = b.id
   AND n.hierarchy_path IS NULL;

COMMIT;

-- =====================================================================================
-- VERIFIKATION
-- =====================================================================================

\echo '=== hierarchy_path-Abdeckung (Erwartung: without_path klein, nur Zyklen/Inseln) ==='
SELECT count(*) FILTER (WHERE hierarchy_path IS NOT NULL) AS with_path,
       count(*) FILTER (WHERE hierarchy_path IS NULL)     AS without_path,
       count(*) AS total
  FROM julyve_enterprise.architecture_nodes;

\echo '=== Pfad-Tiefe je Typ (Top 10) ==='
SELECT node_type, count(*) AS anzahl, max(nlevel(hierarchy_path)) AS max_ebenen
  FROM julyve_enterprise.architecture_nodes
 WHERE hierarchy_path IS NOT NULL
 GROUP BY node_type
 ORDER BY anzahl DESC
 LIMIT 10;

\echo '=== Stichprobe: Sub-Tree-Query via <@ (Erwartung: > 0 Treffer) ==='
SELECT count(*) AS subtree_treffer
  FROM architecture_nodes n
 WHERE n.hierarchy_path <@ (
       SELECT parent.hierarchy_path
         FROM architecture_edges e
         JOIN architecture_nodes parent
           ON parent.workspace_id = e.workspace_id
          AND parent.id = e.source_id
        WHERE e.workspace_id = '11111111-1111-1111-1111-111111111111'
          AND e.edge_type = 'relToChild'
          AND parent.hierarchy_path::text LIKE 'root.ws_%'
        LIMIT 1
 );
