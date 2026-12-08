# E2E Audit-Trail verification: PATCH node -> revision patch filled (t_auditrail)
import json
import sys

import urllib.request

BASE = "http://localhost:80"
WS = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
NODE = "b745a894-b662-4236-964f-ac2d01d72fb8"  # Hosta Web Test, rev 6


def req(method: str, path: str, token: str | None = None, body: dict | None = None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method)
    r.add_header("Content-Type", "application/json")
    if token:
        r.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {}


# 1. Health
status, health = req("GET", "/api/health")
print("HEALTH", status, str(health)[:80])

# 2. Login Julian
status, login = req("POST", "/api/auth/login", body={
    "email": "julian.dodenhoff@gmx.de", "password": "Julyve2026!"})
print("LOGIN", status, "token" if login.get("token") else login)
token = login.get("token")
if not token:
    sys.exit(1)

# 3. Current node state
status, node = req("GET", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token)
rev0 = node.get("rev")
status, detail = req("GET", f"/api/eam/inventory/{NODE}?workspace_id={WS}", token)
revs_hist = detail.get("revisions", [])
desc0 = node.get("description") or ""
name0 = node.get("name") or ""
print("NODE", status, "rev", rev0)

# 4. PATCH description + name (real change) -> expect patch filled
status, upd = req("PATCH", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token, {
    "rev": rev0,
    "name": name0,  # unchanged -> must NOT appear in patch
    "description": desc0 + " [Audit-Trail-Test]",
})
print("PATCH1", status, "new rev:", upd.get("rev"))

status, node2 = req("GET", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token)
status, detail2 = req("GET", f"/api/eam/inventory/{NODE}?workspace_id={WS}", token)
revs = {r["rev"]: r for r in detail2.get("revisions", [])}
top = revs.get(node2.get("rev"))
print("REVISION_TOP rev", top and top["rev"], "type", top and top["change_type"],
      "changed_by", top and top.get("changed_by"))
if top and top.get("patch"):
    for p in top["patch"]:
        print("  PATCH_FELD", json.dumps(p, ensure_ascii=False))
else:
    print("  PATCH_FELD MISSING!", json.dumps(top, ensure_ascii=False)[:300])

# 5. No-change PATCH -> patch must stay empty/null
status, upd = req("PATCH", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token, {
    "rev": node2.get("rev"), "name": name0})
status, node3 = req("GET", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token)
status, detail3 = req("GET", f"/api/eam/inventory/{NODE}?workspace_id={WS}", token)
top3 = {r["rev"]: r for r in detail3.get("revisions", [])}.get(node3.get("rev"))
print("PATCH2_NOCHANGE", status, "rev", node3.get("rev"),
      "patch:", top3 and top3.get("patch"))

# 6. properties subfield change
props0 = dict(node3.get("properties") or {})
props0["audit_test_prop"] = "v1-" + str(node3.get("rev"))
status, upd = req("PATCH", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token, {
    "rev": node3.get("rev"), "properties": props0})
status, node4 = req("GET", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token)
status, detail4 = req("GET", f"/api/eam/inventory/{NODE}?workspace_id={WS}", token)
top4 = {r["rev"]: r for r in detail4.get("revisions", [])}.get(node4.get("rev"))
if top4 and top4.get("patch"):
    print("PATCH3_PROPERTIES", json.dumps(top4["patch"], ensure_ascii=False))
else:
    print("PATCH3_PROPERTIES MISSING", json.dumps(top4, ensure_ascii=False)[:200])

# 7. Cleanup: Restore description + properties (DB hygiene)
status, node5 = req("GET", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token)
props_clean = {k: v for k, v in (node5.get("properties") or {}).items()
               if not k.startswith("audit_test_prop")}
status, upd = req("PATCH", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token, {
    "rev": node5.get("rev"), "description": desc0, "properties": props_clean})
print("CLEANUP", status, "restored desc + props")

status, node6 = req("GET", f"/api/eam/nodes/{NODE}?workspace_id={WS}", token)
status, detail6 = req("GET", f"/api/eam/inventory/{NODE}?workspace_id={WS}", token)
top6 = {r["rev"]: r for r in detail6.get("revisions", [])}.get(node6.get("rev"))
print("CLEANUP_PATCH", json.dumps(top6["patch"], ensure_ascii=False) if top6 and top6.get("patch") else "null")

print("RESULT", status == 200,
      bool(top4 is not None and top4.get("patch") is not None))

