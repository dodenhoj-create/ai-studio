# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Tests fuer die RE-Konsolidierung (Kanban t_2610834f).

Netzwerkfrei: Sidecar- und LLM-Calls werden gemonkeypatcht, Storage laeuft
auf einem Temp-Verzeichnis (SQLite-Index statt PostgreSQL). Geprueft wird:

- 10 konzept + 17 datenmodell Fragmente -> genau EIN Gesamtkonzept-Knoten
  (typ konzept, quelle=konsolidierung) mit beschreibung + kern_entitaeten
  + workflows, parent = Wurzel, abgelegt in DB-Index UND Dateisystem
- Sidecar-Versand wenn A2A aktiv ist (kein direkter LLM-Call)
- Retry bei malformed JSON (nach fehlerhafter Antwort wird erneut gefragt)
- Alle Versuche fehlschlagen -> KonsolidierungsFehler, kein Knoten angelegt
- Endpoint POST /api/import/{id}/konsolidieren: 202 + Hintergrund-Thread
  setzt konsolidierung_status am Wurzel-Objekt; 404/422-Validierung
"""
import json
import sqlite3
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import a2a_client, config, konsolidierung, llm, storage  # noqa: E402


_GESAMTKONZEPT_TEXT = json.dumps({
    "titel": "Gesamtkonzept: AVS",
    "beschreibung": (
        "Die AVS-Anwendung verwaltet Antraege und Vertragsprozesse. "
        "Zwei-Schichten-Architektur mit Access-Frontend und Excel-Export."),
    "kern_entitaeten": [
        {"name": "Kunde", "beschreibung": "Stammdaten der Kunden"},
        {"name": "Antrag", "beschreibung": "Zentrales Geschaeftsobjekt"},
        {"name": "Vertrag", "beschreibung": "Abgeschlossene Antraege"},
    ],
    "hauptbeziehungen": [
        {"von": "Kunde", "zu": "Antrag", "art": "1:n"},
        {"von": "Antrag", "zu": "Vertrag", "art": "1:1"},
    ],
    "workflows": [
        {"name": "Antrag bearbeiten",
         "schritte": ["Antrag anlegen", "Pruefung", "Entscheidung"]},
    ],
    "tech_stack": ["MS Access", "VBA", "Excel-Export"],
    "forms": [{"name": "frmAntrag", "zweck": "Antragsmaske"}],
    "architektur": "Client-Server innerhalb Access: Forms + gebundene "
                   "Tabellen + VBA-Logik.",
})


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    """Hermetisches Storage: Objekte + Projekte + SQLite-Index auf tmp_path."""
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    return tmp_path


def _llm_aus(monkeypatch, antworten: list[str]) -> list[dict]:
    """llm.chat faelschen (gibt JSON-Texte der Reihe nach) + Aufrufe zaehlen."""
    gesehen: list = []

    def fake(nachrichten, *args, **kwargs):
        gesehen.append({"prompt": nachrichten[-1]["content"],
                         "kwargs": kwargs})
        return antworten.pop(0)

    monkeypatch.setattr(llm, "chat", fake)
    return gesehen


def _re_baum():
    """RE-Baum mit 10 konzept- und 17 datenmodell-Fragmenten erzeugen.

    Die datenmodell-Objekte verteilen sich auf Wurzel UND Konzept-Fragmente -
    die Sammlung muss ALLE Nachkommen rekursiv erfassen.
    """
    wurzel = storage.neues_objekt(
        type_="idee", title="Reverse Engineering: AVS.accdb",
        beschreibung="RE-Import", user="ki")
    themen = [storage.neues_objekt(
        type_="konzept", title=f"Thema {i}", parent=wurzel["id"],
        beschreibung=f"Themaszenario {i}",
        data={"tabellen": [f"tblThema{i}"], "import_status": "fertig",
              "quelle": "sidecar_json"}, user="ki")
        for i in range(10)]
    datenmodelle = [storage.neues_objekt(
        type_="datenmodell", title=f"Entitaet {i}", parent=wurzel["id"],
        beschreibung=f"Entitaet {i}",
        data={"tabellen": [f"tblNeu{i}"], "import_status": "fertig"},
        user="ki")
        for i in range(12)]
    for i in range(5):
        datenmodelle.append(storage.neues_objekt(
            type_="datenmodell", title=f"Unterente {i}",
            parent=themen[i]["id"], beschreibung=f"Unterente {i}",
            data={"tabellen": [f"tblSub{i}"], "import_status": "fertig"},
            user="ki"))
    return wurzel, themen, datenmodelle


def _konsolidierte(wurzel_id: str) -> list[dict]:
    """Alle (hier: max. 1) Konsolidierungs-Knoten unter der Wurzel lesen."""
    wurzel = storage.lade_objekt(wurzel_id)
    treffer = []
    for kind_id in wurzel.get("children") or []:
        try:
            kind = storage.lade_objekt(kind_id)
        except storage.ObjektNichtGefunden:
            continue
        if (kind.get("data") or {}).get("quelle") == "konsolidierung":
            treffer.append(kind)
    return treffer


# ------------------------------------------------------ Akzeptanzkriterium

def test_zehn_konzept_siebzehn_datenmodell_erzeugen_ein_gesamtkonzept(
        temp_dir, monkeypatch):
    """10 konzept + 17 datenmodell -> EIN Gesamtkonzept (DB + FS, parent=Wurzel)."""
    wurzel, _, _ = _re_baum()
    aufrufe = _llm_aus(monkeypatch, [_GESAMTKONZEPT_TEXT])

    ergebnis = konsolidierung.konsolidiere_objekte(wurzel["id"])

    # Fragmente wurden vollstaendig gesammelt und nach Typ gruppiert
    assert ergebnis["fragmente_pro_typ"] == {
        "datenmodell": 17, "konzept": 10}
    assert ergebnis["quellen"] == 27

    # Genau EIN neuer konzept-Knoten mit quelle=konsolidierung
    treffer = _konsolidierte(wurzel["id"])
    assert len(treffer) == 1
    konzept = treffer[0]
    assert konzept["parent"] == wurzel["id"]
    assert konzept["title"].startswith("Gesamtkonzept")
    # Beschreibung + Kern-Entitaeten + Workflows vorhanden
    assert konzept["beschreibung"]
    data = konzept["data"]
    assert data["kern_entitaeten"], "kern_entitaeten darf nicht leer sein"
    assert data["workflows"], "workflows darf nicht leer sein"
    assert data["fragment_anzahl"] == 27
    assert data["fragmente_pro_typ"] == {"datenmodell": 17, "konzept": 10}

    # Dateisystem: objekt.json am Knotenpfad existiert
    fs_pfad = (storage.OBJEKTE_DIR / konzept["id"] / "objekt.json")
    assert fs_pfad.is_file()
    auf_platte = json.loads(fs_pfad.read_text(encoding="utf-8"))
    assert auf_platte["parent"] == wurzel["id"]

    # DB: Eintrag im Objekt-Index (SQLite-Fallback lauft in den Tests)
    con = sqlite3.connect(storage.INDEX_DB)
    try:
        zeile = con.execute(
            "SELECT type, parent, beschreibung FROM objekte WHERE id = ?",
            (konzept["id"],)).fetchone()
    finally:
        con.close()
    assert zeile is not None
    assert zeile[0] == "konzept"
    assert zeile[1] == wurzel["id"]
    assert zeile[2]  # beschreibung nicht leer

    # Prompt enthaelt Fragmente beider Typen
    prompt = aufrufe[0]["prompt"]
    assert "Typ datenmodell (17 Fragmente)" in prompt
    assert "Typ konzept (10 Fragmente)" in prompt


def test_sidecar_wird_verwendet_wenn_aktiv(temp_dir, monkeypatch):
    """Bei aktivem A2A laeuft Versuch 1 ueber den Sidecar, nicht per LLM."""
    wurzel, _, _ = _re_baum()
    monkeypatch.setattr(config, "A2A_SIDECAR_ENABLED", True)
    gesehen: list = []

    def fake_sende(nachricht, **kwargs):
        gesehen.append(nachricht)
        return {"text": _GESAMTKONZEPT_TEXT, "zustand": "TASK_STATE_COMPLETED"}

    monkeypatch.setattr(a2a_client, "sende", fake_sende)
    monkeypatch.setattr(llm, "chat", MagicMock())

    ergebnis = konsolidierung.konsolidiere_objekte(wurzel["id"])

    assert ergebnis["quelle"] == "sidecar"
    assert ergebnis["versuche"] == 1
    assert len(gesehen) == 1
    llm.chat.assert_not_called()


def test_retry_bei_malformed_json(temp_dir, monkeypatch):
    """Erste (unparsebare) Antwort -> Retry im direkten LLM-Pfad."""
    wurzel, _, _ = _re_baum()
    calls = _llm_aus(monkeypatch, [
        "Ich habe Ihr Konzept leider ohne JSON verfasst.",  # kein JSon
        _GESAMTKONZEPT_TEXT,
    ])

    ergebnis = konsolidierung.konsolidiere_objekte(wurzel["id"])

    assert ergebnis["versuche"] == 2
    assert ergebnis["quelle"] == "llm"
    assert len(calls) == 2
    assert len(_konsolidierte(wurzel["id"])) == 1


def test_alle_versuche_falsch_laufen_ins_leere(temp_dir, monkeypatch):
    """Kein valides JSON nach allen Versuchen -> Fehler, KEIN Knoten."""
    wurzel, _, _ = _re_baum()
    calls = _llm_aus(monkeypatch, [
        "kein JSON", "auch kein JSON", "immer noch kein JSON"])

    with pytest.raises(konsolidierung.KonsolidierungsFehler):
        konsolidierung.konsolidiere_objekte(wurzel["id"], max_versuche=3)

    assert len(calls) == 3
    assert _konsolidierte(wurzel["id"]) == []
    # Wurzel unveraendert: nur die 10 konzept-Fragmente
    wurzel_neu = storage.lade_objekt(wurzel["id"])
    konzept_kinder = [k for k in (wurzel_neu.get("children") or [])
                      if storage.lade_objekt(k)["type"] == "konzept"]
    assert len(konzept_kinder) == 10


def test_leerer_baum_bricht_konsolidierung_ab(temp_dir):
    """Wurzel ohne Nachkommen -> KonsolidierungsFehler."""
    wurzel = storage.neues_objekt(type_="idee", title="Leer", user="ki")
    with pytest.raises(konsolidierung.KonsolidierungsFehler) as excinfo:
        konsolidierung.konsolidiere_objekte(wurzel["id"])
    assert "Keine Analyse-Fragmente" in str(excinfo.value)


def test_validiere_konzept_lehnt_leere_kernentitaeten_ab():
    """beschreibung vorhanden, aber kern_entitaeten UND workflows leer ->
    nicht valide (loest Retry aus)."""
    with pytest.raises(konsolidierung.KonsolidierungsFehler):
        konsolidierung.validiere_konzept({
            "beschreibung": "leeres Konzept",
            "kern_entitaeten": [], "workflows": []})


# ------------------------------------------------------------------ Endpoint

def test_endpoint_startet_konsolidierung_und_schreibt_status(
        temp_dir, monkeypatch):
    """POST 202 + Hintergrund-Thread -> konsolidierung_status=fertig am
    Wurzel-Objekt, konsolidierung_konzept_id gesetzt, EIN Knoten."""
    wurzel, _, _ = _re_baum()
    _llm_aus(monkeypatch, [_GESAMTKONZEPT_TEXT])
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as c:
        antwort = c.post(
            f"/api/import/{wurzel['id']}/konsolidieren")
        assert antwort.status_code == 202
        body = antwort.json()
        assert body["status"] == "gestartet"
        assert body["fragmente"] == 27
        assert body["fragmente_pro_typ"] == {"datenmodell": 17, "konzept": 10}

        # Hintergrund-Thread (gemocktes LLM) schnell fertig
        status = None
        for _ in range(100):
            w = storage.lade_objekt(wurzel["id"])
            status = (w.get("data") or {}).get("konsolidierung_status")
            if status == "fertig":
                break
            time.sleep(0.1)
        w = storage.lade_objekt(wurzel["id"])
        assert status == "fertig"
        konzept_id = (w.get("data") or {}).get("konsolidierung_konzept_id")
        assert konzept_id
        konzept = storage.lade_objekt(konzept_id)
        assert konzept["parent"] == wurzel["id"]
        assert (konzept.get("data") or {}).get("quelle") == "konsolidierung"


def test_endpoint_404_bei_unbekannter_wurzel(temp_dir):
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as c:
        antwort = c.post("/api/import/fehlt-nirgends/konsolidieren")
        assert antwort.status_code == 404


def test_endpoint_422_ohne_fragmente(temp_dir):
    """Wurzel ohne Nachkommen -> 422 (kein Fragment zur Konsolidierung)."""
    wurzel = storage.neues_objekt(type_="idee", title="Leer", user="ki")
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as c:
        antwort = c.post(
            f"/api/import/{wurzel['id']}/konsolidieren")
        assert antwort.status_code == 422
