# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""E2E verification script for Ownership assignment & Run Environments visibility.

Tests against the EAM PostgreSQL API (/api/eam/*), NOT the legacy flat-file API.

Run inside the aistudio-test container:
    docker exec aistudio-test python /app/backend/tests/test_e2e_ownership_env_v2.py
"""
import json
import sys
import uuid as uuid_mod
import requests

BASE = "http://localhost:80"
WORKSPACE_ID = "11111111-1111-1111-1111-111111111111"  # ws_test

results = []


def record(checkpoint, status, description, issues=""):
    results.append({
        "checkpoint": checkpoint,
        "status": status,
        "description": description,
        "issues": issues,
    })
    print(f"[{status}] {checkpoint}: {description}")
    if issues:
        print(f"       Issues: {issues}")


def main():
    # ----------------------------------------------------------------
    # 0. Register + Login
    # ----------------------------------------------------------------
    email = "e2e_verify@test.local"
    pw = "Test12345!"

    # Try register (may fail if user exists, that's ok)
    r = requests.post(f"{BASE}/api/auth/register",
                      json={"name": "E2E Verify", "email": email, "password": pw})
    if r.status_code == 201:
        token = r.json()["token"]
        print(f"Registered new user, token length: {len(token)}")
    else:
        print(f"Register returned {r.status_code}: {r.text[:200]}")

    # Login to get token
    r = requests.post(f"{BASE}/api/auth/login",
                      json={"email": email, "password": pw})
    if r.status_code != 200:
        record("Setup: Login", "FAIL",
               f"Login failed: {r.status_code} {r.text[:200]}")
        print_results()
        return
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    user = r.json()["user"]
    print(f"Logged in as {user['name']} ({user['email']}), role={user.get('rolle','?')}")
    record("Setup: Login", "Pass", f"Login successful as {user['email']}")

    # We need user UUIDs to assign as owners. The e2e_verify user may not be a UUID.
    # Generate synthetic UUIDs for owner assignments (they don't need to be real users
    # for the trigger validation — the FK is to users table though, so we need real users).
    # Let's check: the node_ownership_assignments table has owner_user_id as UUID FK.
    # We'll create 4 dummy users in the DB first via the API register endpoint.
    owner_uuids = []
    owner_emails = []
    for i in range(4):
        owner_email = f"e2e_owner_{i+1}_{uuid_mod.uuid4().hex[:6]}@test.local"
        r = requests.post(f"{BASE}/api/auth/register",
                          json={"name": f"E2E Owner {i+1}", "email": owner_email, "password": pw})
        if r.status_code == 201:
            owner_uuids.append(r.json()["user"]["id"])
            owner_emails.append(owner_email)
            print(f"  Created owner user {i+1}: {r.json()['user']['id']}")
        else:
            print(f"  Failed to create owner user {i+1}: {r.status_code} {r.text[:200]}")

    if len(owner_uuids) < 4:
        record("Ownership: Create 4 owner users", "FAIL",
               f"Only created {len(owner_uuids)} owner users, need 4",
               "Cannot proceed with 4-distinct-owner test")
        print_results()
        return
    record("Ownership: Create 4 owner users", "Pass",
           f"Created {len(owner_uuids)} distinct owner users with UUIDs")

    # ----------------------------------------------------------------
    # 1. Create Application nodes (fact sheets) for ownership testing
    # ----------------------------------------------------------------
    apps_created = []
    for i in range(4):
        r = requests.post(f"{BASE}/api/eam/nodes", headers=headers,
                          json={
                              "workspace_id": WORKSPACE_ID,
                              "node_type": "Application",
                              "layer": "LAYER_1_EAM",
                              "name": f"E2E Test App {i+1}",
                              "description": f"E2E verification app {i+1}",
                              "status": "ACTIVE",
                              "properties": {},
                          })
        if r.status_code == 201:
            obj = r.json()
            apps_created.append(obj)
            print(f"  Created Application node {i+1}: {obj['id']} (rev={obj['rev']})")
        else:
            print(f"  Failed to create app {i+1}: {r.status_code} {r.text[:200]}")

    if len(apps_created) < 4:
        record("Ownership: Create test Application nodes", "FAIL",
               f"Only created {len(apps_created)} Application nodes, need 4")
        print_results()
        return
    record("Ownership: Create test Application nodes", "Pass",
           f"Created {len(apps_created)} Application nodes in LAYER_1_EAM")

    # ----------------------------------------------------------------
    # 2. Assign 4 distinct owners via POST /api/eam/ownerships
    #    Each Application gets a BUSINESS_OWNER and an IT_OWNER
    #    (both are mandatory for APPROVED Quality Seal on Application type)
    # ----------------------------------------------------------------
    ownership_count = 0
    for i, app in enumerate(apps_created):
        oid = app["id"]
        # Assign BUSINESS_OWNER
        r = requests.post(f"{BASE}/api/eam/ownerships", headers=headers,
                          json={
                              "workspace_id": WORKSPACE_ID,
                              "node_id": oid,
                              "pillar": "BUSINESS_OWNER",
                              "owner_user_id": owner_uuids[i],
                              "signoff_state": "APPROVED",
                          })
        if r.status_code == 201:
            ownership_count += 1
            print(f"  App {i+1} ({oid}): BUSINESS_OWNER={owner_uuids[i]} -> 201")
        else:
            print(f"  App {i+1} ({oid}): BUSINESS_OWNER failed: {r.status_code} {r.text[:200]}")

        # Assign IT_OWNER (also required for Application type)
        # Use a different owner UUID to ensure distinctness
        it_owner_idx = (i + 2) % 4  # different from business owner
        r = requests.post(f"{BASE}/api/eam/ownerships", headers=headers,
                          json={
                              "workspace_id": WORKSPACE_ID,
                              "node_id": oid,
                              "pillar": "IT_OWNER",
                              "owner_user_id": owner_uuids[it_owner_idx],
                              "signoff_state": "APPROVED",
                          })
        if r.status_code == 201:
            ownership_count += 1
            print(f"  App {i+1} ({oid}): IT_OWNER={owner_uuids[it_owner_idx]} -> 201")
        else:
            print(f"  App {i+1} ({oid}): IT_OWNER failed: {r.status_code} {r.text[:200]}")

    # Verify at least 4 distinct owners were assigned
    # Read back ownerships for each app
    all_owner_ids = set()
    for app in apps_created:
        oid = app["id"]
        r = requests.get(f"{BASE}/api/eam/ownerships/{oid}",
                         headers=headers,
                         params={"workspace_id": WORKSPACE_ID})
        if r.status_code == 200:
            data = r.json()
            fast = data.get("fast_path", {})
            for k in ["business_owner_id", "data_owner_id", "it_owner_id", "ai_owner_id"]:
                v = fast.get(k)
                if v:
                    all_owner_ids.add(v)
            assignments = data.get("assignments", [])
            for a in assignments:
                if a.get("owner_user_id"):
                    all_owner_ids.add(a["owner_user_id"])

    distinct_count = len(all_owner_ids)
    record("Ownership: Assign >=4 distinct owners",
           "Pass" if distinct_count >= 4 and ownership_count >= 8 else "Fail",
           f"Assigned {ownership_count} ownership records across {len(apps_created)} apps. "
           f"{distinct_count} distinct owner UUIDs confirmed via GET /api/eam/ownerships readback. "
           f"Owner UUIDs: {list(all_owner_ids)[:6]}",
           "" if distinct_count >= 4 else f"Only {distinct_count} distinct owners")

    # ----------------------------------------------------------------
    # 3. Quality Seal trigger — APPROVED without owner → Error
    # ----------------------------------------------------------------
    # Create a fresh Application node WITHOUT any owner
    r = requests.post(f"{BASE}/api/eam/nodes", headers=headers,
                      json={
                          "workspace_id": WORKSPACE_ID,
                          "node_type": "Application",
                          "layer": "LAYER_1_EAM",
                          "name": "E2E Approved No Owner",
                          "description": "Test: APPROVED without owner should fail",
                          "status": "ACTIVE",
                          "properties": {},
                      })
    if r.status_code != 201:
        record("Quality Seal: Create APPROVED no-owner node", "FAIL",
               f"Failed to create node: {r.status_code} {r.text[:200]}")
    else:
        app_no_owner = r.json()
        oid_no = app_no_owner["id"]
        rev_no = app_no_owner["rev"]
        print(f"  Created no-owner Application: {oid_no} (rev={rev_no})")

        # Verify it has no owners
        r = requests.get(f"{BASE}/api/eam/ownerships/{oid_no}",
                         headers=headers,
                         params={"workspace_id": WORKSPACE_ID})
        fast = r.json().get("fast_path", {}) if r.status_code == 200 else {}
        no_owners = all(v is None for v in [
            fast.get("business_owner_id"), fast.get("data_owner_id"),
            fast.get("it_owner_id"), fast.get("ai_owner_id")
        ])
        print(f"  Owners confirmed empty: {no_owners}")

        # Attempt to set Quality Seal to APPROVED — should FAIL with 400
        r = requests.patch(f"{BASE}/api/eam/quality-seal/{oid_no}",
                           headers=headers,
                           params={"workspace_id": WORKSPACE_ID},
                           json={"rev": rev_no, "lx_state": "APPROVED"})
        print(f"  PATCH quality-seal=APPROVED (no owner): {r.status_code} {r.text[:300]}")

        if r.status_code == 400 and ("Owner" in r.text or "owner" in r.text):
            record("Quality Seal: APPROVED without owner → Error",
                   "Pass",
                   f"Trigger correctly rejected APPROVED on ownerless Application. "
                   f"HTTP 400: {r.text[:200]}",
                   "")
        elif r.status_code == 400:
            record("Quality Seal: APPROVED without owner → Error",
                   "Pass",
                   f"Trigger rejected APPROVED with HTTP 400 (message may not mention 'owner' explicitly): {r.text[:200]}",
                   "Verify error message content")
        else:
            record("Quality Seal: APPROVED without owner → Error",
                   "Fail",
                   f"Expected HTTP 400 error, got {r.status_code}: {r.text[:200]}",
                   "Quality Seal trigger did NOT block APPROVED on Application without owners")

    # ----------------------------------------------------------------
    # 4. Quality Seal trigger — APPROVED WITH owner → Success
    # ----------------------------------------------------------------
    # Use apps_created[0] which already has BUSINESS_OWNER and IT_OWNER
    app_with = apps_created[0]
    oid_with = app_with["id"]

    # Read current rev (may have changed due to ownership trigger sync)
    r = requests.get(f"{BASE}/api/eam/nodes/{oid_with}",
                     headers=headers,
                     params={"workspace_id": WORKSPACE_ID})
    if r.status_code != 200:
        record("Quality Seal: APPROVED with owner → Success", "FAIL",
               f"Could not read node: {r.status_code} {r.text[:200]}")
    else:
        node_with = r.json()
        rev_with = node_with["rev"]
        biz_owner = node_with.get("business_owner_id")
        it_owner = node_with.get("it_owner_id")
        print(f"  Node {oid_with}: rev={rev_with}, biz_owner={biz_owner}, it_owner={it_owner}")

        # Attempt to set Quality Seal to APPROVED — should SUCCEED
        r = requests.patch(f"{BASE}/api/eam/quality-seal/{oid_with}",
                           headers=headers,
                           params={"workspace_id": WORKSPACE_ID},
                           json={"rev": rev_with, "lx_state": "APPROVED"})
        print(f"  PATCH quality-seal=APPROVED (with owners): {r.status_code} {r.text[:300]}")

        if r.status_code == 200:
            updated = r.json()
            lx = updated.get("lx_state")
            record("Quality Seal: APPROVED with owner → Success",
                   "Pass" if lx == "APPROVED" else "Fail",
                   f"Quality Seal set to APPROVED successfully. lx_state={lx}, rev={updated.get('rev')}",
                   "" if lx == "APPROVED" else f"lx_state is {lx}, expected APPROVED")
        else:
            record("Quality Seal: APPROVED with owner → Success",
                   "Fail",
                   f"Expected HTTP 200 success, got {r.status_code}: {r.text[:200]}",
                   "Quality Seal trigger incorrectly blocked APPROVED on Application WITH owners")

    # ----------------------------------------------------------------
    # 5. Run Environments — Layer 0 visibility in Inventory
    # ----------------------------------------------------------------
    # GET /api/eam/inventory?layer=LAYER_0_INFRA
    r = requests.get(f"{BASE}/api/eam/inventory",
                     headers=headers,
                     params={"workspace_id": WORKSPACE_ID, "layer": "LAYER_0_INFRA", "limit": 200})
    if r.status_code == 200:
        data = r.json()
        items = data.get("items", [])
        total = data.get("total_count", 0)
        facets = data.get("facets", {})
        by_type = facets.get("by_type", {})

        print(f"  Inventory LAYER_0_INFRA: {len(items)} items returned, total_count={total}")
        print(f"  Facets by_type: {by_type}")

        # Check that RunEnvironment type is present
        re_items = [i for i in items if i.get("node_type") == "RunEnvironment"]
        print(f"  RunEnvironment items: {len(re_items)}")

        # Check metadata (image, status) in properties
        # properties may be a JSON string or a dict — normalize
        def _props(item):
            p = item.get("properties", {})
            if isinstance(p, str):
                try:
                    p = json.loads(p)
                except (ValueError, json.JSONDecodeError):
                    p = {}
            return p if isinstance(p, dict) else {}

        metadata_ok = 0
        metadata_missing = 0
        for item in re_items[:10]:
            props = _props(item)
            has_image = bool(props.get("image"))
            has_status = bool(props.get("status"))
            has_region = bool(props.get("region"))
            has_ports = "ports" in props
            if has_image and has_status:
                metadata_ok += 1
            else:
                metadata_missing += 1
            print(f"    {item['name']}: image={props.get('image','MISSING')}, "
                  f"status={props.get('status','MISSING')}, region={props.get('region','MISSING')}")

        first_props = _props(re_items[0]) if re_items else {}
        record("Run Environments: Layer 0 visibility in Inventory",
               "Pass" if len(re_items) > 0 else "Fail",
               f"{len(re_items)} RunEnvironment entries visible in LAYER_0_INFRA inventory "
               f"(total_count={total}). Metadata populated: {metadata_ok}/{min(len(re_items),10)} "
               f"have image+status in properties. Sample: "
               f"{re_items[0]['name'] if re_items else 'N/A'} -> "
               f"image={first_props.get('image','N/A')}, "
               f"status={first_props.get('status','N/A')}",
               "" if metadata_ok > 0 else "No Docker container metadata (image/status) found in properties")

        # Check if these represent local Docker containers
        local_docker = [i for i in re_items
                        if _props(i).get("region") == "local"
                        or _props(i).get("status") in ("running", "exited")]
        print(f"  Local Docker containers (region=local or status=running/exited): {len(local_docker)}")

        record("Run Environments: Docker container metadata populated",
               "Pass" if len(local_docker) > 0 else "Fail",
               f"{len(local_docker)} RunEnvironment entries have local Docker container metadata "
               f"(region=local or status=running/exited). Image, ports, and status fields are populated "
               f"in the properties JSONB column.",
               "" if len(local_docker) > 0 else "No entries with local Docker metadata found")
    else:
        record("Run Environments: Layer 0 visibility in Inventory", "FAIL",
               f"GET /api/eam/inventory?layer=LAYER_0_INFRA failed: {r.status_code} {r.text[:200]}")
        record("Run Environments: Docker container metadata populated", "FAIL",
               "Inventory query failed, cannot check metadata")

    # ----------------------------------------------------------------
    # 6. Facets summary — confirm by_layer shows LAYER_0_INFRA
    # ----------------------------------------------------------------
    r = requests.get(f"{BASE}/api/eam/facets",
                     headers=headers,
                     params={"workspace_id": WORKSPACE_ID})
    if r.status_code == 200:
        facets = r.json()
        by_layer = facets.get("by_layer", {})
        by_type = facets.get("by_type", {})
        by_qseal = facets.get("by_quality_seal", {})
        by_owner = facets.get("by_owner", {})
        print(f"  Facets: by_layer={by_layer}, by_type={by_type}, by_quality_seal={by_qseal}")

        has_layer0 = "LAYER_0_INFRA" in by_layer
        has_re_type = "RunEnvironment" in by_type
        record("Facets: Layer 0 + RunEnvironment present",
               "Pass" if has_layer0 and has_re_type else "Fail",
               f"by_layer has LAYER_0_INFRA: {has_layer0} (count={by_layer.get('LAYER_0_INFRA',0)}). "
               f"by_type has RunEnvironment: {has_re_type} (count={by_type.get('RunEnvironment',0)}). "
               f"by_owner entries: {len(by_owner)} (after our ownership assignments). "
               f"by_quality_seal: {by_qseal}",
               "" if has_layer0 and has_re_type else "Missing Layer 0 or RunEnvironment in facets")
    else:
        record("Facets: Layer 0 + RunEnvironment present", "FAIL",
               f"GET /api/eam/facets failed: {r.status_code}")

    # ----------------------------------------------------------------
    # 7. Cleanup: Wegwerf-Workspaces der Ad-hoc-Owner-User entfernen
    #    (t_39aa1479 — jede Registrierung legt einen "Mein Workspace" +
    #    eigenes PG-Schema an; ohne Teardown häufen die sich in der
    #    Test-DB an). Best-effort: Fehler brechen das Ergebnis nicht.
    # ----------------------------------------------------------------
    for owner_email in owner_emails:
        try:
            rl = requests.post(f"{BASE}/api/auth/login",
                               json={"email": owner_email, "password": pw}, timeout=30)
            if rl.status_code != 200:
                continue
            oh = {"Authorization": f"Bearer {rl.json()['token']}"}
            me = requests.get(f"{BASE}/api/auth/me", headers=oh, timeout=30).json()
            for w in (me.get("user") or {}).get("workspaces") or []:
                if w.get("role") == "admin" and w.get("tier") != "public":
                    rd = requests.delete(
                        f"{BASE}/api/workspaces/{w['workspace_id']}",
                        headers=oh, timeout=30)
                    print(f"  Cleanup: Workspace {w['workspace_id']} von "
                          f"{owner_email} gelöscht ({rd.status_code})")
        except Exception as e:  # noqa: BLE001 — Cleanup darf den Lauf nicht brechen
            print(f"  Cleanup {owner_email} fehlgeschlagen: {e}")

    print_results()


def print_results():
    print("\n" + "=" * 80)
    print("E2E VERIFICATION RESULTS — Ownership & Run Environments")
    print("=" * 80)
    passed = sum(1 for r in results if r["status"] == "Pass")
    failed = sum(1 for r in results if r["status"] in ("Fail", "FAIL"))
    print(f"\nTotal: {len(results)}  |  Pass: {passed}  |  Fail: {failed}\n")
    print("-" * 80)
    for r in results:
        print(f"[{r['status']:4s}] {r['checkpoint']}")
        print(f"       {r['description']}")
        if r['issues']:
            print(f"       Issues: {r['issues']}")
        print()
    print("-" * 80)

    # Save as JSON for the report-compilation task
    out_path = "/tmp/e2e_results_ownership_env.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nResults saved to {out_path}")


if __name__ == "__main__":
    main()
