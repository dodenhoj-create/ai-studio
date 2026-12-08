# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import json, os
base = "/app/data/objekte"
for d in sorted(os.listdir(base)):
    try:
        with open(os.path.join(base, d, "objekt.json")) as f:
            o = json.load(f)
            if o.get("parent") == "idee-954d99":
                print(f"CHILD: {o['id']} - {o['type']} - {o['title'][:60]}")
    except:
        pass
print("---grandchildren under konzept-c4e3e9---")
for d in sorted(os.listdir(base)):
    try:
        with open(os.path.join(base, d, "objekt.json")) as f:
            o = json.load(f)
            if o.get("parent") == "konzept-c4e3e9":
                print(f"  GC: {o['id']} - {o['type']} - {o['title'][:60]}")
    except:
        pass
