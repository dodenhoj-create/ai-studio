# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import json, sys, asyncio
sys.path.insert(0, "/app/backend")

from backend.generators.pipeline import assemble_artifact

dm_identity = "6ca6f77d-d7d5-40f0-81e4-dd8579eeab76"
prozess = "799e65ed-014b-4ebe-b8aa-f9745e7238c6"
et = "2cef80a0-2c01-4544-afb9-2d62c43c111e"
modul = "01a9787e-bc0c-4c3b-9926-9c5e065b4648"
ws = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"

result = asyncio.run(assemble_artifact(
    datenmodell_node=dm_identity,
    prozess_node=prozess,
    entscheidungstabelle_node=et,
    modul_node=modul,
    design_node=None,
    tenant_id="test",
    workspace_id=ws,
    out_dir="/app/data/generiert/avs_neo_v009"
))
print(f"Pipeline result keys: {list(result.keys())}")
print(f"Files: {len(result.get('files',{}))}")
print(f"Compliance: {result.get('compliance_check',{})}")
for k in result.get("files",{}):
    print(f"  {k}")
