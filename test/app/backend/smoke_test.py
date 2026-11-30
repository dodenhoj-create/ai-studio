# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-Smoke-Test der ollama-cloud-Integration (glm-5.2).

Testet die echten KI-Pfade: Chat pro Objekt, Verfeinern ↓,
Code-Generierung aus Entscheidungstabelle, Test-Generierung.
Nicht Teil der Unit-Suite (braucht Netz + API-Key + ~2-4 min).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import generator, llm, storage  # noqa: E402


def main() -> None:
    print("=== 1) Objekt-Chat (Konzept §4) ===")
    wurzel = storage.baum()["wurzeln"][0]
    antwort = generator.objekt_chat(
        wurzel["id"],
        "Nenne in einem Satz das wichtigste Risiko dieser Idee.")
    print("KI:", antwort[:280].replace("\n", " "))

    print("\n=== 2) Verfeinern ↓ (Konzept §10.1) ===")
    prozess = next(o for o in storage.alle_objekte()
                   if o["type"] == "prozess")
    ergebnis = generator.verfeinere_objekt(
        prozess["id"], "Fokussiere auf die Annahme des Kreditantrags")
    print("Neue Kinder:", [k["id"] + " (" + k["title"] + ")"
                           for k in ergebnis["erzeugt"]])

    print("\n=== 3) Code-Generierung aus Entscheidungstabelle ===")
    et = next(o for o in storage.alle_objekte()
              if o["type"] == "entscheidungstabelle")
    code_erg = generator.generiere_code_aus_tabelle(et["id"])
    print("Modus:", code_erg["modus"], "| Pfad:", code_erg["pfad"])
    ns: dict = {}
    exec(code_erg["code"], ns)  # noqa: S102
    print("Probe R1:", ns["entscheide"](alter_ueber_18="ja",
                                        bonitaet="gut", einkommen="hoch"))
    print("Probe ELSE:", ns["entscheide"](alter_ueber_18="vielleicht"))

    print("\n=== 4) Test-Generierung (1 Regel = 1 Test) ===")
    test_erg = generator.generiere_tests_aus_tabelle(et["id"])
    print("Tests:", test_erg["anzahl_tests"], "| Pfad:", test_erg["pfad"])

    print("\n=== Chat-JSONL des Wurzel-Objekts ===")
    for m in storage.chat_lesen(wurzel["id"])[-2:]:
        print(f"[{m['role']}] {m['text'][:120]}...")


if __name__ == "__main__":
    main()