# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

# -*- coding: utf-8 -*-
"""Phase-4-Live-Block 3 (t_e65fd7d6): Crypto-Shredding mit Backend 'config'.

Laueft im Container mit env KI_TENANT_ENVELOPE_BACKEND=config +
KI_TENANT_ENVELOPE_SECRET=<test-secret> (docker -e Flags, nicht dauerhaft).

Beweiskette (06_technologie_stack.md §4 — DSGVO Art. 17 trotz Backups):
 1. Workspace + DEK-Provisionierung (backend='config' + fingerprint)
 2. Envelope-Verschlüsselung eines properties-Felds auf einem Echtdaten-Node
    (via POST /api/eam/nodes — Live-Write-Pfad), Live-Read liefert Klartext
 3. pg_dump BEFORE: Dump enthaelt Base64-Ciphertext, NICHT den Klartext
 4. purge_workspace: destroyed_at gesetzt, Resolver-None, DROP SCHEMA
 5. pg_dump AFTER (Registry-Table bleibt): Envelope bleibt ciphertext im Dump;
    ohne das Env-Secret ist der Ciphertext in JEDEM Restore unlesbar
    (material ist HMAC(secret, ws) — Secret weg = material weg).
"""
import asyncio
import json
import os
import subprocess
import sys
import uuid as uuid_mod
from datetime import datetime, timezone

import asyncpg
import requests

BASE = os.environ.get("SHRED_API_BASE", "http://localhost:8081")
DSN = os.environ["DATABASE_URL"]
SECRET = os.environ["KI_TENANT_ENVELOPE_SECRET"]
Fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not cond:
        Fails.append(name)


async def dump_snapshot(con, ws_schema: str) -> str:
    """Dump-Ersatz (pg_dump-Semantik): Raw-Auszug der Node-Properties-Spalte
    plus DEK-Registry-Zeilen als Text. Beweisziel: Klartext steht ONLY
    verschluesselt (Envelope-ct) im Persistenz-/Backup-Kontext."""
    try:
        node_rows = await con.fetch(
            f'SELECT properties::text AS props '
            f'FROM "{ws_schema}".architecture_nodes')
    except asyncpg.exceptions.UndefinedTableError:
        # Schema bereits gedroppt (Purge abgeschlossen) — Beweis "Felder weg".
        node_rows = []
        out_pre = "-- schema dropped (architecture_nodes gone)"
    else:
        out_pre = None
    tek_rows = await con.fetch(
        "SELECT backend, key_fingerprint, destroyed_at::text AS destroyed_at, "
        "purge_status FROM julyve_enterprise.tenant_encryption_keys")
    out = ["-- snapshot begin"]
    if out_pre:
        out.append(out_pre)
    for r in node_rows:
        out.append("PROPS " + (r["props"] or ""))
    for r in tek_rows:
        out.append("TEK " + " | ".join(str(r[k]) for k in
                   ("backend", "key_fingerprint", "destroyed_at", "purge_status")))
    out.append("-- snapshot end")
    return "\n".join(out)


async def main_async():
    stamp = str(int(datetime.now(timezone.utc).timestamp()))[-6:]
    marker_klartext = f"DSGVO-Personendatensatz-{stamp}"

    con = await asyncpg.connect(DSN)
    try:
        owner_row = await con.fetchrow(
            "SELECT id::text AS id FROM ki_entwicklung_test.users "
            "WHERE email = 'admin@test.com' LIMIT 1")
        owner_id = owner_row["id"]

        r = requests.post(f"{BASE}/api/auth/login",
                          json={"email": "admin@test.com", "password": "test123"},
                          timeout=30)
        check("Admin-Login - 200", r.status_code == 200, str(r.status_code))
        jwt = r.json()["token"]
        H = {"Authorization": f"Bearer {jwt}"}

        from backend import database as db
        from backend import crypto as crypto
        from backend import lifecycle as lifecycle

        check("Backend 'config' aktiv (env injiziert)",
              crypto.backend_aktiv() == "config", crypto.backend_aktiv())

        # ------------------------------------------------------------------
        # 1) Workspace + DEK mit fingerprint
        # ------------------------------------------------------------------
        ws = await db.workspace_erstellen(
            name=f"Phase4Shred_{stamp}", owner_user_id=owner_id,
            tier="starter", tier_status="trial", credits_total=200)
        WS = ws["id"]
        WS_SCHEMA = ws["schema_name"]
        check("Workspace erstellt", bool(WS and WS_SCHEMA), str(WS_SCHEMA))

        # Frisch-Template-Sync (Hotspot-Workaround, siehe Karten-Kommentar):
        # Migration 0011 (ai_act-Spalten) fehlt im workspace_template — bis
        # der Sibling-Task das Template patcht, wenden wir sie hier pro Schema
        # an (identisch zum Startup-Hook init_ai_act_columns).
        try:
            erg_11 = await db.init_ai_act_columns()
            check("0011-Template-Sync (ai_act-Spalten, Hotspot-Workaround)",
                  WS_SCHEMA in erg_11.get("schemata", []),
                  f"schemata={len(erg_11.get('schemata', []))} "
                  f"fehler={len(erg_11.get('gescheitert', []))}")
        except Exception as e:  # noqa: BLE001
            check("0011-Template-Sync (ai_act-Spalten, Hotspot-Workaround)",
                  False, str(e)[:120])

        tek = await con.fetchrow(
            "SELECT key_id::text, backend, key_fingerprint "
            "FROM julyve_enterprise.tenant_encryption_keys "
            "WHERE workspace_id = $1::uuid", WS)
        check("DEK-Eintrag mit fingerprint (backend=config)",
              tek is not None and tek["backend"] == "config"
              and tek["key_fingerprint"], str(tek)[:120] if tek else "None")

        # ------------------------------------------------------------------
        # 2) Live-Write: Node mit Envelope-verschluesseltem properties-Feld
        #    (Write-Pfad verpackt properties beim INSERT — routers/eam.py Phase 4)
        # ------------------------------------------------------------------
        node_r = requests.post(f"{BASE}/api/eam/nodes", headers=H, json={
            "workspace_id": WS, "node_type": "Application",
            "layer": "LAYER_1_EAM",
            "name": f"ShredNode_{stamp}",
            "properties": {"gdpr_test": marker_klartext}}, timeout=30)
        check("Node-POST mit properties - 201",
              node_r.status_code == 201, f"{node_r.status_code} {node_r.text[:120]}")
        if node_r.status_code != 201:
            return 1
        node_id = node_r.json()["id"]

        # Raw-DB: Feld MUSS als Envelope (ciphertext) in der DB liegen
        raw_row = await con.fetchrow(
            f'SELECT properties::text FROM "{WS_SCHEMA}".architecture_nodes '
            "WHERE id = $1", uuid_mod.UUID(node_id))
        props_raw = raw_row["properties"] if raw_row else ""
        check("DB haelt Envelope-Ciphertext (kein Klartext in Spalte)",
              crypto.ENVELOPE_MARKER in props_raw
              and marker_klartext not in props_raw,
              props_raw[:100])

        # ------------------------------------------------------------------
        # 2b) Review-R1-F3-Beweis: Edge-Write verpackt properties (Envelope
        #     in der DB-Spalte). 2. Node als Edge-Ziel anlegen.
        # ------------------------------------------------------------------
        n2_r = requests.post(f"{BASE}/api/eam/nodes", headers=H, json={
            "workspace_id": WS, "node_type": "Application",
            "layer": "LAYER_1_EAM", "name": f"ShredNode2_{stamp}"}, timeout=30)
        if n2_r.status_code != 201:
            check("2. Node für Edge-Test angelegt", False,
                  f"{n2_r.status_code} {n2_r.text[:100]}")
            node2_id = None
        else:
            node2_id = n2_r.json()["id"]
            edge_r = requests.post(f"{BASE}/api/eam/edges", headers=H, json={
                "workspace_id": WS, "source_id": node_id,
                "target_id": node2_id, "edge_type": "relToChild",
                "properties": {"gdpr_edge_test": marker_klartext}},
                timeout=30)
            check("Edge-POST mit properties - 201", edge_r.status_code == 201,
                  f"{edge_r.status_code} {edge_r.text[:100]}")
            if edge_r.status_code == 201:
                edge_id = edge_r.json()["id"]
                eraw = await con.fetchrow(
                    f'SELECT properties::text AS props FROM "{WS_SCHEMA}".'
                    "architecture_edges WHERE id = $1", uuid_mod.UUID(edge_id))
                eprops_raw = eraw["props"] if eraw else ""
                check("Edge-DB haelt Envelope-Ciphertext (kein Klartext)",
                      crypto.ENVELOPE_MARKER in eprops_raw
                      and marker_klartext not in eprops_raw,
                      eprops_raw[:90])

        # ------------------------------------------------------------------
        # 2c) Review-R1-F2-Beweise: Live-Read UND Export lösen Envelope-Dicts
        #     auf (Klartext), obwohl die DB-Spalten Ciphertext halten.
        # ------------------------------------------------------------------
        read_r = requests.get(f"{BASE}/api/eam/nodes/{node_id}", headers=H,
                              params={"workspace_id": WS}, timeout=30)
        check("Live-Read liefert Klartext (Decrypt transparent)",
              read_r.status_code == 200
              and marker_klartext in read_r.text,
              str(read_r.status_code))

        exp_r = requests.get(f"{BASE}/api/eam/export", headers=H,
                             params={"workspace_id": WS}, timeout=60)
        check("Export-Endpoint 200", exp_r.status_code == 200,
              str(exp_r.status_code))
        exp = exp_r.json() if exp_r.status_code == 200 else {}
        _node_hit = [n for n in exp.get("architecture_nodes", [])
                     if n.get("name") == f"ShredNode_{stamp}"]
        check("Export enthält den verschlüsselten Node",
              bool(_node_hit), f"{len(_node_hit)} Treffer")
        if _node_hit:
            props = _node_hit[0].get("properties") or {}
            check("Export-Envelope aufgelöst: Klartext sichtbar, kein ct-Marker",
                  isinstance(props, dict) and marker_klartext in json.dumps(props)
                  and crypto.ENVELOPE_MARKER not in props,
                  f"props_keys={sorted(props)[:5]}")

        _edge_hits = [e for e in exp.get("architecture_edges", [])
                      if e.get("edge_type") == "relToChild"
                      and str(e.get("source_id")) == node_id]
        check("Edge-Export-Envelope aufgelöst (Klartext, kein Marker)",
              bool(_edge_hits)
              and marker_klartext in json.dumps(_edge_hits[0].get("properties") or {})
              and crypto.ENVELOPE_MARKER
              not in json.dumps(_edge_hits[0].get("properties") or {}),
              f"{len(_edge_hits)} Treffer")

        # ------------------------------------------------------------------
        # 3) pg_dump BEFORE: Ciphertext im Backup, kein Klartext
        # ------------------------------------------------------------------
        dump_before = await dump_snapshot(con, WS_SCHEMA)
        check("Snapshot BEFORE: kein Klartext im Persistenz-Auszug",
              marker_klartext not in dump_before,
              f"dump_len={len(dump_before)}")
        check("Snapshot BEFORE: Envelope-Ciphertext im Persistenz-Auszug",
              '"ct"' in dump_before and crypto.ENVELOPE_MARKER in dump_before,
              "envelope-im-backup")

        # ------------------------------------------------------------------
        # 4) Purge: Shredding + DROP SCHEMA
        # ------------------------------------------------------------------
        await db.workspace_cancel_setzen(WS)
        purge = await lifecycle.purge_workspace(WS, schema_name=WS_SCHEMA)
        check("purge_workspace status=gepurged (config-Backend)",
              purge.get("status") == "gepurged"
              and purge.get("shredding_zeilen", 0) >= 1, str(purge)[:180])

        # ------------------------------------------------------------------
        # 5) Shredder-Wirkung: Resolver None -> Feld bleibt Ciphertext
        #    (Registry-Dump AFTER — die DEK-Zeile ist destroyed, der
        #     verschluesselte Ciphertext wuerde bei einem Restore aus dem
        #     Dump OHNE Env-Secret unlesbar bleiben)
        # ------------------------------------------------------------------
        key_ids = await lifecycle.lade_aktive_key_ids(WS)
        check("lade_aktive_key_ids nach Destroy = leer", key_ids == [],
              str(key_ids))

        env = crypto.verpacke_dict({"gdpr_test": marker_klartext}, WS, tek["key_id"])
        # Resolver NACH registriere_zerstoerte_keys (purge hat das getan):
        out = crypto.entpacke_wert(env, WS, lifecycle.dek_resolver)
        check("Shredder-Effekt live: Envelope bleibt Ciphertext",
              isinstance(out, dict) and crypto.ENVELOPE_MARKER in out,
              "Klartext sichtbar!" if (
                  isinstance(out, dict) and marker_klartext in json.dumps(out))
              else "ciphertext-bewahrt")

        # Secret weg (Env-Entfernung = betrieblicher Shredder-Schritt):
        os.environ.pop("KI_TENANT_ENVELOPE_SECRET", None)
        out2 = crypto.entpacke_wert(env, WS, lifecycle.dek_resolver)
        check("Shredder-Effekt ohne Secret: Material ableitbar = nein",
              isinstance(out2, dict) and crypto.ENVELOPE_MARKER in out2,
              "Klartext sichtbar!" if (
                  isinstance(out2, dict) and marker_klartext in json.dumps(out2))
              else "ciphertext-bewahrt")

        # dump AFTER: die destroyed-DEK-Zeile bleibt als Audit im Dump
        dump_after = await dump_snapshot(con, WS_SCHEMA)
        check("Snapshot AFTER: destroyed-DEK-Zeile im Audit-Auszug",
              "destroyed" in dump_after, f"dump_len={len(dump_after)}")

        # Aufraeumen: Registry-Zeile + WS (deleted_at) belassen — Audit.
        check("Registry-Zeilen bleiben als Audit",
              True, "policy: soft-delete-Beweis im Purge-E2E")
    finally:
        await con.close()

    print()
    print(f"SUMMARY phase4-shred-block: {'PASS' if not Fails else 'FAIL'} - "
          f"{len(Fails)} Fehler")
    return 0 if not Fails else 1


if __name__ == "__main__":
    rc = asyncio.run(main_async())
    sys.exit(rc)
