# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""LeanIX Prod Importer (EAM Sprint 1.2).

Importiert alle Fact Sheets aus der LeanIX Prod GraphQL API in das
vereinheitlichte PostgreSQL-Schema `julyve_enterprise`
(architecture_nodes / architecture_edges / node_subscriptions).

Aufruf (aus app/.venv):
    cd app/backend
    ../.venv/Scripts/python.exe leanix_importer.py [--workspace <uuid>] [--dry-run]

Datenquellen:
  * https://eu-4.leanix.net/services/mtm/v1/oauth2/token  (OAuth client credentials)
  * https://eu-4.leanix.net/services/pathfinder/v1/graphql
  * API-Key: LeanIX_API_KEY_PROD aus der Hermes-.env
  * DB: postgres_db / postgresdb_prod (POSTGRES_PASSWORD aus Ki-Entwicklung-test/.env)

Task-Referenz: t_6b041c84 / konzept_julyve_005 §3.2 + §9 Sprint 1.

Mapping (LeanIX → architecture_nodes):
  node_type        <- FactSheet.type (passt 1:1 auf canonical_node_type)
  layer            <- 'LAYER_1_EAM' (alle LeanIX-Typen, §chk_layer_type_consistency)
  name             <- displayName, fallback name
  description      <- description
  status           <- FactSheetStatus (ACTIVE/PLAN/PHASE_IN/PHASE_OUT/END_OF_LIFE);
                      ITArchitecture + Project via decisionStatus -> BOARD_*
  lx_state         <- qualitySeal (DRAFT/APPROVED/REJECTED/BROKEN)
  properties       <- alle typspezifischen Felder + lxMilestones + tags +
                      leanix_id + import_source (JSONB)
  category         <- category (z.B. 'aiModel' bei ITComponent)
  na_fields        <- naFields
  lx_milestones    <- lxMilestones
  completion_score <- completion.percentage (0..100)

Edges (architecture_edges):
  edge_type           <- LeanIX Rel-Name (z.B. 'relApplicationToITComponent')
  source_id/target_id <- architecture_nodes.id (UUIDv5 aus LeanIX-id)
  properties          <- {typeOfRelation, description, import_source}

Subscriptions (node_subscriptions):
  raci_role          <- type (RESPONSIBLE/ACCOUNTABLE/CONSULTED/INFORMED/OBSERVER)
  custom_role_detail <- roles[0].name (z.B. 'Business Owner', 'Enterprise Architect')
  user_id            <- UUIDv5 aus LeanIX-user.id (Referenz-User aus LeanIX,
                      NICHT aus dem Ki-Entwicklung-Benutzerstamm)
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error, request

# Prevent backend/queue.py from shadowing the stdlib `queue` module.
_script_dir = str(Path(__file__).resolve().parent)
if _script_dir in sys.path:
    sys.path.remove(_script_dir)

import asyncpg

log = logging.getLogger("leanix_importer")

# ---------------------------------------------------------------------------
# Konfiguration
# ---------------------------------------------------------------------------

DEFAULT_WORKSPACE = "11111111-1111-1111-1111-111111111111"  # Test/Dev-Workspace
LEANIX_OAUTH_URL = "https://eu-4.leanix.net/services/mtm/v1/oauth2/token"
LEANIX_GRAPHQL_URL = "https://eu-4.leanix.net/services/pathfinder/v1/graphql"

# In LeanIX Prod (AHD) aktive Fact-Sheet-Typen.
# Process / Objective / TechCategory existieren in der Prod-Instanz nicht als
# eigene allFactSheets-Typen (None / 0 via factSheetType-Filter) — daher nicht
# in der Import-Liste.
FACT_SHEET_TYPES: list[str] = [
    "Application", "ITComponent", "Interface", "DataObject",
    "Provider", "BusinessCapability", "UserGroup", "Project",
    "ITArchitecture",
]

# LeanIX FactSheetStatus → kanonischer lifecycle_state (Klasse A/B)
STATUS_MAP = {
    "ACTIVE": "ACTIVE",
    "PLAN": "PLAN",
    "PHASE_IN": "PHASE_IN",
    "PHASE_OUT": "PHASE_OUT",
    "END_OF_LIFE": "END_OF_LIFE",
}

# LeanIX ITArchitecture.decisionStatus → Klasse C (Stage-Gate)
DECISION_STATUS_MAP = {
    "Draft": "BOARD_DRAFT",
    "BoardPresentation": "BOARD_PRESENTATION",
    "Approved": "BOARD_APPROVED",
    "ApprovedWithConditions": "BOARD_APPROVED_WITH_CONDITIONS",
    "Rejected": "BOARD_REJECTED",
    "Implemented": "BOARD_IMPLEMENTED",
    "Verified": "BOARD_VERIFIED",
}

QUALITY_SEAL_MAP = {
    "APPROVED": "APPROVED",
    "DRAFT": "DRAFT",
    "REJECTED": "REJECTED",
    "BROKEN": "BROKEN",
    # DISABLED = Fact Sheet hat das Quality Seal explizit deaktiviert.
    # Wird auf DRAFT gemappt (neutraler Zustand) — kein Verlust, da
    # der Originalwert in properties.qualitySeal erhalten bleibt.
    "DISABLED": "DRAFT",
}

# LeanIX Subscription Role Names → 4-Säulen-Ownership-Pillar
# (§6.4: BUSINESS_OWNER / DATA_OWNER / IT_OWNER / AI_OWNER).
# LeanIX Prod nutzt in AHD u.a. 'Business Owner', 'Product Owner',
# 'Enterprise Architect', 'Quality Owner' (siehe Sprint 1.2 Probe-Query).
ROLE_TO_PILLAR = {
    "business owner":        "BUSINESS_OWNER",
    "it owner":              "IT_OWNER",
    "enterprise architect":  "IT_OWNER",
    "data owner":            "DATA_OWNER",
    "quality owner":         "DATA_OWNER",
    "ai owner":              "AI_OWNER",
    "product owner":         "BUSINESS_OWNER",
}


# Namespaces fuer stabile UUIDv5-Ableitung aus LeanIX-IDs
_NS_ROOT = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")  # DNS namespace
NS_LEANIX = uuid.uuid5(_NS_ROOT, "julyve.leanix")
NS_LEANIX_NODE = uuid.uuid5(NS_LEANIX, "node")
NS_LEANIX_USER = uuid.uuid5(NS_LEANIX, "user")


def leanix_to_uuid(leanix_id: str) -> uuid.UUID:
    """Stabile UUID-Ableitung: gleiche LeanIX-ID → gleiche UUID."""
    return uuid.uuid5(NS_LEANIX_NODE, leanix_id)


def leanix_user_uuid(leanix_user_id: str) -> uuid.UUID:
    return uuid.uuid5(NS_LEANIX_USER, leanix_user_id)


# ---------------------------------------------------------------------------
# LeanIX API Client
# ---------------------------------------------------------------------------

class LeanIXClient:
    def __init__(self, api_key: str, timeout: float = 60.0):
        self.api_key = api_key
        self.timeout = timeout
        self._token: str | None = None
        self._token_at: float = 0.0

    def _http_post(self, url: str, body: bytes, headers: dict) -> dict:
        req = request.Request(url, data=body, headers=headers, method="POST")
        try:
            with request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except error.HTTPError as e:
            body_text = e.read().decode("utf-8", errors="replace")[:800]
            raise RuntimeError(f"HTTP {e.code} from {url}: {body_text}") from e

    def token(self) -> str:
        import time
        # 50-Min-Puffer — Token läuft nach 3599s ab
        if self._token and (time.time() - self._token_at) < 3000:
            return self._token
        auth = base64.b64encode(f"apitoken:{self.api_key}".encode()).decode()
        resp = self._http_post(
            LEANIX_OAUTH_URL,
            b"grant_type=client_credentials",
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {auth}",
            },
        )
        self._token = resp["access_token"]
        self._token_at = time.time()
        return self._token

    def graphql(self, query: str, variables: dict | None = None) -> dict:
        body: dict[str, Any] = {"query": query}
        if variables:
            body["variables"] = variables
        resp = self._http_post(
            LEANIX_GRAPHQL_URL,
            json.dumps(body).encode("utf-8"),
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.token()}",
            },
        )
        if resp.get("errors"):
            raise RuntimeError(f"GraphQL errors: {resp['errors']}")
        return resp.get("data", {})

    def fetch_all_fact_sheets(self, fact_sheet_type: str, page_size: int = 200):
        """Generator: paginiert alle Fact Sheets eines Typs."""
        type_fragments = {
            "Application": """
                applicationType businessCriticality
                functionalSuitability technicalSuitability
                release alias
                lifecycle { phases { phase startDate } }
            """,
            "ITArchitecture": "decisionStatus",
        }
        frag = type_fragments.get(fact_sheet_type, "").strip()
        inline_frag = (
            f"... on {fact_sheet_type} {{ {frag} }}" if frag else ""
        )
        query = f"""
        query ($type: FactSheetType!, $first: Int, $after: String) {{
          allFactSheets(factSheetType: $type, first: $first, after: $after) {{
            totalCount
            pageInfo {{ hasNextPage endCursor }}
            edges {{
              node {{
                ... on BaseFactSheet {{
                  id type name displayName description
                  level lxState status qualitySeal category
                  completion {{ percentage }}
                  naFields
                  lxMilestones {{ id name date }}
                  createdAt updatedAt
                  subscriptions(first: 100) {{
                    edges {{ node {{
                      id type
                      user {{ id userName email firstName lastName }}
                      roles {{ name comment }}
                    }} }}
                  }}
                }}
                {inline_frag}
              }}
            }}
          }}
        }}
        """
        after: str | None = None
        while True:
            data = self.graphql(query, {
                "type": fact_sheet_type,
                "first": page_size,
                "after": after,
            })
            afs = data.get("allFactSheets") or {}
            edges = afs.get("edges") or []
            if not edges:
                break
            for e in edges:
                yield e["node"]
            page = afs.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            after = page.get("endCursor")

    def list_rel_fields(self, fact_sheet_type: str) -> list[str]:
        """Alle rel*-Connection-Felder eines Typs via Introspection.

        Filtert auf OBJECT / LIST-of-OBJECT (Connections) — scalar Felder wie
        `release` (SCALAR) werden so trotz 'rel'-Praefix ausgeschlossen.
        """
        introspect = """
        query ($t: String!) {
          __type(name: $t) {
            fields {
              name
              type { kind ofType { kind name ofType { kind name } } }
            }
          }
        }
        """
        data = self.graphql(introspect, {"t": fact_sheet_type})
        out = []
        for f in (data.get("__type") or {}).get("fields") or []:
            n = f["name"]
            if not n.startswith("rel"):
                continue
            # Nur OBJECTs und NON_NULL(OBJECT) — skalare Felder ausschliessen
            t = f.get("type") or {}
            kind = t.get("kind")
            inner_kind = (t.get("ofType") or {}).get("kind")
            if kind == "OBJECT" or (kind == "NON_NULL" and inner_kind == "OBJECT"):
                out.append(n)
        return out

    def fetch_edges_for_type(self, fact_sheet_type: str, rel_fields: list[str],
                              page_size: int = 200):
        """Liefert alle Outgoing-Relations eines Typs (Quelle → Ziel)."""
        if not rel_fields:
            return
        # Relation-Node-Felder variieren je Relationstyp (description ist z.B.
        # auf RelApplicationToITArchitecture NICHT definiert, auf
        # RelApplicationToITComponent dagegen schon). Wir selektieren nur das
        # garantiert gemeinsame Kern-Set: id + type (RelationType-Enum).
        parts = [
            f"{n} {{ edges {{ node {{ factSheet {{ id type }} id type }} }} }}"
            for n in rel_fields
        ]
        rel_block = "\n            ".join(parts)
        query = f"""
        query ($type: FactSheetType!, $first: Int, $after: String) {{
          allFactSheets(factSheetType: $type, first: $first, after: $after) {{
            pageInfo {{ hasNextPage endCursor }}
            edges {{
              node {{
                id
                ... on {fact_sheet_type} {{
                  {rel_block}
                }}
              }}
            }}
          }}
        }}
        """
        after = None
        while True:
            data = self.graphql(query, {
                "type": fact_sheet_type,
                "first": page_size,
                "after": after,
            })
            afs = data.get("allFactSheets") or {}
            edges = afs.get("edges") or []
            if not edges:
                break
            for e in edges:
                src = e["node"]
                src_id = src.get("id")
                for fname in rel_fields:
                    conn = src.get(fname) or {}
                    for rel_edge in conn.get("edges") or []:
                        rel_node = rel_edge.get("node") or {}
                        fs = rel_node.get("factSheet") or {}
                        target_id = fs.get("id")
                        if not target_id:
                            continue
                        yield {
                            "source_lx_id": src_id,
                            "target_lx_id": target_id,
                            "edge_type": fname,
                            "relation_id": rel_node.get("id"),
                            "relation_type": rel_node.get("type"),
                        }
            page = afs.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            after = page.get("endCursor")


# ---------------------------------------------------------------------------
# Importer
# ---------------------------------------------------------------------------

class LeanIXImporter:
    def __init__(self, client: LeanIXClient, workspace_id: str, dry_run: bool = False):
        self.client = client
        self.workspace_id = workspace_id
        self.dry_run = dry_run
        self.stats = {
            "nodes_inserted": 0, "nodes_updated": 0,
            "edges_inserted": 0, "edges_skipped": 0,
            "subs_inserted": 0, "subs_skipped": 0,
            "per_type": {},
        }

    @staticmethod
    def _map_status(fs_type: str, fs: dict) -> str:
        if fs_type in ("ITArchitecture", "Project"):
            ds = fs.get("decisionStatus")
            if ds and ds in DECISION_STATUS_MAP:
                return DECISION_STATUS_MAP[ds]
            return "BOARD_DRAFT" if fs_type == "ITArchitecture" else "BOARD_PRESENTATION"
        s = fs.get("status") or "ACTIVE"
        return STATUS_MAP.get(s, "ACTIVE")

    @staticmethod
    def _map_quality_seal(fs: dict) -> str:
        qs = fs.get("qualitySeal") or "DRAFT"
        return QUALITY_SEAL_MAP.get(qs, "DRAFT")

    @staticmethod
    def _build_properties(fs: dict, fs_type: str) -> dict:
        base = dict(fs)
        base.pop("subscriptions", None)
        base.pop("completion", None)
        base["leanix_id"] = fs["id"]
        base["leanix_type"] = fs_type
        base["import_source"] = "leanix_prod"
        base["import_timestamp"] = datetime.now(timezone.utc).isoformat()
        return base

    async def run(self, dsn: str) -> dict:
        log.info("Starte LeanIX-Import → workspace %s (dry_run=%s)",
                 self.workspace_id, self.dry_run)
        conn = await asyncpg.connect(dsn)
        try:
            # Phase-1-Flag schema_drift: Registry-Lookup statt hartkodiertem
            # julyve_enterprise (t_a23bfe77 Review — Importer schreiben post-
            # Migration weiterhin ins Shared-Schema).
            from . import database as _db
            await conn.execute(await _db._search_path_anweisung_async(self.workspace_id))
            await conn.execute(
                "SELECT set_config('app.current_workspace_id', $1, false)",
                self.workspace_id,
            )

            # 1) Nodes pro Type
            for fs_type in FACT_SHEET_TYPES:
                n_ins, n_upd = await self._import_nodes_for_type(conn, fs_type)
                self.stats["per_type"][fs_type] = {
                    "inserted": n_ins, "updated": n_upd,
                    "total": n_ins + n_upd,
                }
                self.stats["nodes_inserted"] += n_ins
                self.stats["nodes_updated"] += n_upd
                log.info("  nodes %-22s %d new, %d updated", fs_type, n_ins, n_upd)

            # 2) Edges pro Type (nachdem alle Knoten existieren)
            for fs_type in FACT_SHEET_TYPES:
                rel_fields = self.client.list_rel_fields(fs_type)
                n_ins, n_skip = await self._import_edges_for_type(
                    conn, fs_type, rel_fields)
                self.stats["edges_inserted"] += n_ins
                self.stats["edges_skipped"] += n_skip
                log.info("  edges %-22s (%d rel-types) %d new, %d skipped",
                         fs_type, len(rel_fields), n_ins, n_skip)
        finally:
            await conn.close()
        return self.stats

    async def _import_nodes_for_type(self, conn, fs_type: str) -> tuple[int, int]:
        """Importiert Nodes eines Typs in 3 Schritten (wegen Quality-Seal-Gate):

        1. INSERT mit lx_state='DRAFT'  — der §6.4-Trigger verlangt Pflicht-Owner
           fuer lx_state='APPROVED' (z.B. Business Owner fuer Application), die
           aber erst aus den Subscriptions entstehen. Daher immer mit DRAFT starten.
        2. node_ownership_assignments aus Subscriptions aufbauen
           (der §6.4-Sync-Trigger spiegelt sie in die business_owner_id- /
           it_owner_id-Spalten etc.).
        3. UPDATE lx_state auf das tatsächliche qualitySeal aus LeanIX
           — nur möglich, wenn die Pflicht-Owner inzwischen gesetzt sind.
        """
        inserted, updated = 0, 0
        for fs in self.client.fetch_all_fact_sheets(fs_type):
            node_id = leanix_to_uuid(fs["id"])
            name = fs.get("displayName") or fs.get("name") or "(unnamed)"
            status = self._map_status(fs_type, fs)
            target_seal = self._map_quality_seal(fs)
            completion = (fs.get("completion") or {}).get("percentage") or 0
            category = fs.get("category")
            na_fields = fs.get("naFields") or []
            lx_milestones = fs.get("lxMilestones") or []
            properties = self._build_properties(fs, fs_type)

            exists = await conn.fetchval(
                "SELECT 1, lx_state FROM architecture_nodes "
                "WHERE workspace_id=$1 AND id=$2",
                self.workspace_id, node_id,
            )

            if self.dry_run:
                if exists:
                    updated += 1
                else:
                    inserted += 1
                continue

            # Schritt 1: Insert mit DRAFT, Update ohne lx_state-Änderung
            if not exists:
                try:
                    await conn.execute(
                        """
                        INSERT INTO architecture_nodes
                          (id, workspace_id, node_type, layer, name, description,
                           status, lx_state, properties, category, na_fields,
                           lx_milestones, completion_score)
                        VALUES ($1,$2,$3,'LAYER_1_EAM',$4,$5,$6,'DRAFT',
                                $7::jsonb,$8,$9,$10::jsonb,$11)
                        """,
                        node_id, self.workspace_id, fs_type,
                        name, fs.get("description"), status,
                        json.dumps(properties), category, na_fields,
                        json.dumps(lx_milestones), float(completion),
                    )
                    inserted += 1
                except Exception as exc:
                    log.warning("  SKIP %s %s (%s): %s",
                                fs_type, name, node_id, exc)
                    continue
            else:
                await conn.execute(
                    """
                    UPDATE architecture_nodes
                       SET name=$3, description=$4, status=$5,
                           properties=$6::jsonb, category=$7, na_fields=$8,
                           lx_milestones=$9::jsonb, completion_score=$10,
                           updated_at=NOW()
                     WHERE workspace_id=$1 AND id=$2
                    """,
                    self.workspace_id, node_id,
                    name, fs.get("description"), status,
                    json.dumps(properties), category, na_fields,
                    json.dumps(lx_milestones), float(completion),
                )
                updated += 1

            # Schritt 2: Subscriptions → node_subscriptions + node_ownership_assignments
            subs = (fs.get("subscriptions") or {}).get("edges") or []
            for s in subs:
                n = s.get("node") or {}
                user = n.get("user") or {}
                if not user.get("id"):
                    continue
                raci = (n.get("type") or "OBSERVER").upper()
                if raci not in ("RESPONSIBLE", "ACCOUNTABLE", "CONSULTED",
                                "INFORMED", "OBSERVER"):
                    raci = "OBSERVER"
                roles = n.get("roles") or []
                custom = roles[0]["name"] if roles and roles[0].get("name") else None
                user_uuid = leanix_user_uuid(user["id"])

                res = await conn.execute(
                    """
                    INSERT INTO node_subscriptions
                      (workspace_id, node_id, user_id, raci_role,
                       custom_role_detail, notify_on_change, created_by)
                    VALUES ($1,$2,$3,$4,$5,TRUE,$6)
                    ON CONFLICT (workspace_id, node_id, user_id, raci_role)
                      DO NOTHING
                    """,
                    self.workspace_id, node_id, user_uuid, raci,
                    custom, user_uuid,
                )
                if res and res.endswith(" 1"):
                    self.stats["subs_inserted"] += 1
                else:
                    self.stats["subs_skipped"] += 1

                # Pillar-Assignment (nur wenn Role gemappt werden kann)
                pillar = ROLE_TO_PILLAR.get((custom or "").strip().lower())
                if pillar:
                    try:
                        await conn.execute(
                            """
                            INSERT INTO node_ownership_assignments
                              (workspace_id, node_id, pillar, owner_user_id,
                               signoff_state, assigned_by_user_id)
                            VALUES ($1,$2,$3,$4,'PENDING',$4)
                            ON CONFLICT (workspace_id, node_id, pillar)
                              DO UPDATE SET owner_user_id   = EXCLUDED.owner_user_id,
                                            updated_at       = NOW()
                            """,
                            self.workspace_id, node_id, pillar, user_uuid,
                        )
                    except Exception as exc:
                        log.debug("  pillar-skip %s/%s on %s: %s",
                                  pillar, custom, name, exc)

            # Schritt 3: lx_state anheben (Quality-Seal-Gate greift, wenn
            # Pflicht-Owner nicht gesetzt)
            if target_seal != "DRAFT":
                try:
                    await conn.execute(
                        """
                        UPDATE architecture_nodes
                           SET lx_state=$3, updated_at=NOW()
                         WHERE workspace_id=$1 AND id=$2
                        """,
                        self.workspace_id, node_id, target_seal,
                    )
                except Exception as exc:
                    # Seal-Gate verweigert -> bleibt auf DRAFT
                    log.debug("  seal-skip %s (%s): %s", name, fs_type, exc)
        return inserted, updated

    async def _import_edges_for_type(
        self, conn, fs_type: str, rel_fields: list[str]
    ) -> tuple[int, int]:
        inserted, skipped = 0, 0
        for rel in self.client.fetch_edges_for_type(fs_type, rel_fields):
            src_uuid = leanix_to_uuid(rel["source_lx_id"])
            tgt_uuid = leanix_to_uuid(rel["target_lx_id"])
            cnt = await conn.fetchval(
                "SELECT count(*) FROM architecture_nodes "
                "WHERE workspace_id=$1 AND id = ANY($2::uuid[])",
                self.workspace_id, [src_uuid, tgt_uuid],
            )
            if cnt != 2:
                skipped += 1
                continue
            props = {
                "relation_id": rel.get("relation_id"),
                "relation_type": rel.get("relation_type"),
                "import_source": "leanix_prod",
            }
            if not self.dry_run:
                res = await conn.execute(
                    """
                    INSERT INTO architecture_edges
                      (workspace_id, source_id, target_id, edge_type, properties)
                    VALUES ($1,$2,$3,$4,$5::jsonb)
                    ON CONFLICT (workspace_id, source_id, target_id, edge_type)
                      DO NOTHING
                    """,
                    self.workspace_id, src_uuid, tgt_uuid,
                    rel["edge_type"], json.dumps(props),
                )
                if res and res.endswith(" 1"):
                    inserted += 1
                else:
                    skipped += 1
        return inserted, skipped


# ---------------------------------------------------------------------------
# Verifikation (Akzeptanz-Query aus dem Task-Body)
# ---------------------------------------------------------------------------

async def verify_import(dsn: str, workspace_id: str) -> dict:
    conn = await asyncpg.connect(dsn)
    try:
        # Phase-1-Flag schema_drift: Registry-Lookup (wie run()).
        from . import database as _db
        await conn.execute(await _db._search_path_anweisung_async(workspace_id))
        rows = await conn.fetch(
            "SELECT node_type, count(*) AS c FROM architecture_nodes "
            "WHERE workspace_id=$1 GROUP BY node_type ORDER BY c DESC",
            workspace_id,
        )
        by_type = {r["node_type"]: r["c"] for r in rows}
        total_nodes = await conn.fetchval(
            "SELECT count(*) FROM architecture_nodes WHERE workspace_id=$1",
            workspace_id,
        )
        total_edges = await conn.fetchval(
            "SELECT count(*) FROM architecture_edges WHERE workspace_id=$1",
            workspace_id,
        )
        total_subs = await conn.fetchval(
            "SELECT count(*) FROM node_subscriptions WHERE workspace_id=$1",
            workspace_id,
        )
        rows = await conn.fetch(
            "SELECT lx_state, count(*) AS c FROM architecture_nodes "
            "WHERE workspace_id=$1 GROUP BY lx_state",
            workspace_id,
        )
        by_seal = {r["lx_state"]: r["c"] for r in rows}
        return {
            "by_type": by_type,
            "by_quality_seal": by_seal,
            "total_nodes": total_nodes,
            "total_edges": total_edges,
            "total_subscriptions": total_subs,
        }
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def load_leanix_key() -> str:
    env_path = Path(os.path.expanduser(r"~\AppData\Local\hermes\.env"))
    with open(env_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("LeanIX_API_KEY_PROD="):
                return line.split("=", 1)[1].strip()
    raise SystemExit(f"LeanIX_API_KEY_PROD nicht gefunden in {env_path}")


def load_postgres_dsn() -> str:
    env_path = Path(r"C:\Data\privat\AI\projekte\Ki-Entwicklung-test\.env")
    pw = None
    with open(env_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("POSTGRES_PASSWORD="):
                pw = line.split("=", 1)[1].strip()
                break
    if not pw:
        raise SystemExit("POSTGRES_PASSWORD nicht gefunden")
    return f"postgresql://postgres:{pw}@localhost:5432/postgresdb_prod"


async def amain() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stderr,
    )

    client = LeanIXClient(api_key=load_leanix_key())
    dsn = load_postgres_dsn()
    imp = LeanIXImporter(client, args.workspace, dry_run=args.dry_run)
    stats = await imp.run(dsn)

    sys.stderr.write("--- Import-Statistik ---\n")
    sys.stderr.write(json.dumps(stats, indent=2, default=str) + "\n")

    if not args.dry_run:
        v = await verify_import(dsn, args.workspace)
        sys.stderr.write("--- Verifikation ---\n")
        sys.stderr.write(json.dumps(v, indent=2, default=str) + "\n")
        if v["total_nodes"] < 4375:
            sys.stderr.write(
                f"WARNUNG: weniger als 4.375 Knoten ({v['total_nodes']}) — "
                "Akzeptanzkriterium NICHT erfüllt.\n")
        else:
            sys.stderr.write("OK: >= 4.375 Knoten importiert.\n")


if __name__ == "__main__":
    asyncio.run(amain())
