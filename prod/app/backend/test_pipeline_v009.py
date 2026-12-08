# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

from generators.pipeline import assemble_artifact
import asyncio

result = asyncio.run(assemble_artifact(
    datenmodell_node="6ca6f77d-d7d5-40f0-81e4-dd8579eeab76",
    prozess_node="799e65ed-014b-4ebe-b8aa-f9745e7238c6",
    entscheidungstabelle_node="2cef80a0-2c01-4544-afb9-2d62c43c111e",
    modul_node="01a9787e-bc0c-4c3b-9926-9c5e065b4648",
    design_node=None,
    tenant_id="test",
    workspace_id="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
    out_dir="/app/data/generiert/avs_neo_v009"
))
if isinstance(result, dict):
    files = result.get("files", {})
    print(f"Pipeline result keys: {list(result.keys())}")
    print(f"Files generated: {len(files)}")
    print(f"Compliance: {result.get('compliance_check', {})}")
    for k in sorted(files.keys()):
        print(f"  {k}")
else:
    print(f"Result: {result}")
