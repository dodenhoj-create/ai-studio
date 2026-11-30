# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-Smoke-Test des A2A-Routings (Sidecar an/aus).

Voraussetzungen: Sidecar `sidecar-prod` läuft (Port 9903), Projekt
existiert. Nicht Teil der Unit-Suite (braucht Netz + laufenden Sidecar).

Aus dem Container/Compose-Kontext:
    cd app && .venv/Scripts/python.exe backend/a2a_smoke_test.py
Vom Host aus (Port direkt statt docker-intern):
    A2A_SIDECAR_URL=http://127.0.0.1:9903 python backend/a2a_smoke_test.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import a2a_client, chat, storage  # noqa: E402

FRAGE = "Nenne in EINEM kurzen Satz zwei konkrete naechste Tasks fuer dieses Projekt."


def _projekt_id() -> str:
    wurzeln = storage.baum()["wurzeln"]
    if not wurzeln:
        print("Kein Projekt vorhanden — bitte erst eines anlegen.")
        sys.exit(1)
    return wurzeln[0]["id"]


def main() -> None:
    projekt_id = _projekt_id()
    print(f"Projekt: {projekt_id}")

    print("\n=== 1) Sidecar-Diagnose (Agent-Card) ===")
    print("aktiv:", a2a_client.aktiv(), "| url:", a2a_client.basis_url())
    try:
        card = a2a_client.agent_card()
        print("Agent:", card.get("name"), "| Version:", card.get("version"))
    except a2a_client.A2AFehler as e:
        print("NICHT erreichbar:", e)
        print("→ Projekt-Chat fällt auf den direkten LLM-Call zurück (Punkt 3).")

    print("\n=== 2) Einzelner A2A-Aufruf (message/send) ===")
    try:
        ergebnis = a2a_client.sende("Antworte ausschliesslich mit dem Wort BEREIT.")
        print("Zustand:", ergebnis["zustand"], "| Text:", repr(ergebnis["text"][:120]))
        print("task_id:", ergebnis["task_id"], "| context_id:", ergebnis["context_id"])
    except a2a_client.A2AFehler as e:
        print("A2A-Aufruf fehlgeschlagen:", e)

    print("\n=== 3) Projekt-Chat (Routing + Fallback) ===")
    antwort = chat.projekt_chat(projekt_id, FRAGE)
    print("quelle:", antwort["quelle"])
    print("warnung:", antwort.get("warnung") or "(keine)")
    print("sidecar:", antwort.get("sidecar"))
    print("aktionen:", len(antwort["aktionen"]),
          "| vorgeschlagene_tasks:", len(antwort["vorgeschlagene_tasks"]))
    print("kontext:", antwort["kontext"])
    print("antwort:", antwort["antwort"][:300].replace("\n", " "))

    print("\n=== 4) Fallback-Beweis (A2A erzwungen aus) ===")
    os.environ["A2A_SIDECAR_ENABLED"] = "false"
    import importlib

    from backend import config  # noqa: PLC0415

    importlib.reload(config)
    importlib.reload(chat)  # liest config.A2A_SIDECAR_ENABLED zur Laufzeit
    direkt = chat.projekt_chat(projekt_id, FRAGE)
    print("quelle:", direkt["quelle"], "| warnung:", direkt.get("warnung") or "(keine)")


if __name__ == "__main__":
    main()
