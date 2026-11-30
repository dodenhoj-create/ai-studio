# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Prozess-Tiefen-Begrenzung (Konzept §18.13).

Prozesse dürfen maximal `max_prozess_ebene` (Default 4, vom Wurzel-Objekt
`data.max_prozess_ebene` setzbar) Ebenen prozess→prozess verfeinert werden.
Geprüft wird der komplette §18.13-Mechanismus:

1. `models.verfeinerung_ziele_fuer_prozess()`: dynamische Ziel-Liste je Ebene —
   unter dem Limit inkl. 'prozess', am Limit ohne.
2. `generator.verfeinere_objekt()`: neue Prozess-Kinder erben
   `data.prozess_ebene = parent.ebene + 1`; das Verfeinerungs-Kind-Mapping
   migriert illegale 'prozess'-Kinder am Limit auf 'modul' (ziele[0]).
3. `generator.verfeinern_vollstaendig()`: die Tiefen-Prüfung greift auch bei
   `neu=False` (Altbestand mit vorhandenen Kindern), gemeldet als Warnung.
4. `generator._hat_fremdes_ziel()`: mit/ohne dynamische Ziel-Liste.
5. Prompt-Injektion: der Verfeinerungs-Prompt enthält am Limit das
   "Generiere keine weiteren Prozesse"-Verbot.

Netzwerkfrei: jeder KI-Call wird gemonkeypatcht, Storage läuft auf einem
Temp-Verzeichnis.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import generator, main, storage  # noqa: E402
from backend.models import (DEFAULT_MAX_PROZESS_EBENE,  # noqa: E402
                            PROZESS_ZIELE,
                            PROZESS_ZIELE_AM_LIMIT,
                            verfeinerung_ziele_fuer_prozess)


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def client(monkeypatch, temp_dir):
    with TestClient(main.app) as c:
        yield c


def _fange_ki(monkeypatch, gesehen: list):
    """chat_json fälschen: liefert pro Call EIN 'prozess'-Kind und protokolliert
    den Prompt, damit die Injektion geprüft werden kann."""
    def fake(nachrichten, *args, **kwargs):
        prompt = nachrichten[-1]["content"]
        gesehen.append(prompt)
        return {"kinder": [{"type": "prozess", "title": "Teilprozess",
                            "data": {}}]}
    monkeypatch.setattr(generator, "chat_json", fake)
    return gesehen


# ---------------------------------------------------- dynamische Ziel-Liste

def test_ziele_unter_dem_limit_enthalten_prozess():
    """Ebene < max: die volle Liste erlaubt den weiteren prozess→prozess-Schritt."""
    ziele = verfeinerung_ziele_fuer_prozess(1, 4)
    assert ziele == PROZESS_ZIELE
    assert "prozess" in ziele


def test_ziele_am_limit_enthalten_kein_prozess():
    """Ebene >= max: 'prozess' entfällt, die KI MUSS verzweigen (§18.13.3)."""
    ziele = verfeinerung_ziele_fuer_prozess(4, 4)
    assert ziele == PROZESS_ZIELE_AM_LIMIT
    assert "prozess" not in ziele
    assert set(ziele) == {"modul", "code", "entscheidungstabelle", "datenmodell"}


def test_default_max_gilt_ohne_override():
    """Ohne Wurzel-Override greift der Default 4 (analog ERP-Strukturen)."""
    assert DEFAULT_MAX_PROZESS_EBENE == 4
    assert verfeinerung_ziele_fuer_prozess(4) == PROZESS_ZIELE_AM_LIMIT
    assert verfeinerung_ziele_fuer_prozess(3) == PROZESS_ZIELE


# ------------------------------------------------ Root-Override (data.max...)

def test_root_override_max_prozess_ebene(temp_dir, monkeypatch):
    """data.max_prozess_ebene am Wurzel-Objekt setzt das Limit global (§18.13)."""
    idee = storage.neues_objekt("idee", "Hochkomplexe Domäne")
    konz = storage.neues_objekt("konzept", "Konzept", parent=idee["id"])
    p1 = storage.neues_objekt("prozess", "Hauptprozess", parent=konz["id"])
    storage.update_objekt(idee["id"], {"data": {"max_prozess_ebene": 2}})

    def fake(nachrichten, *args, **kwargs):
        return {"kinder": [{"type": "prozess", "title": "Teilprozess",
                            "data": {}}]}
    monkeypatch.setattr(generator, "chat_json", fake)

    p2 = generator.verfeinere_objekt(p1["id"])["erzeugt"][0]
    assert (p2["data"] or {}).get("prozess_ebene") == 2  # P2 erlaubt (1 < 2)

    p3_kinder = generator.verfeinere_objekt(p2["id"])["erzeugt"]
    # P3 wäre Ebene 3 >= max 2 → 'prozess' migriert auf 'modul' (ziele[0]).
    assert all(k["type"] != "prozess" for k in p3_kinder)
    assert p3_kinder[0]["type"] == "modul"


# --------------------------------------------------------- Stempel der Kinder

def test_kinder_erben_prozess_ebene_inkrementell(temp_dir, monkeypatch):
    """`data.prozess_ebene = parent.ebene + 1` auf neuen Prozess-Kindern
    (§18.13.2); Nicht-Prozess-Kinder erhalten keinen Stempel."""
    konz = storage.neues_objekt("konzept", "Konzept")
    p1 = storage.neues_objekt("prozess", "Hauptprozess", parent=konz["id"])

    def fake(nachrichten, *args, **kwargs):
        # Ein Call liefert beide Kinder: weiterer Prozess + ET.
        return {"kinder": [
            {"type": "prozess", "title": "TP", "data": {}},
            {"type": "entscheidungstabelle", "title": "T", "data": {}}]}

    monkeypatch.setattr(generator, "chat_json", fake)
    kinder = generator.verfeinere_objekt(p1["id"])["erzeugt"]
    assert len(kinder) == 2
    prozess_kind = next(k for k in kinder if k["type"] == "prozess")
    et_kind = next(k for k in kinder if k["type"] == "entscheidungstabelle")
    assert (prozess_kind["data"] or {}).get("prozess_ebene") == 2
    assert "prozess_ebene" not in (et_kind["data"] or {})


def test_wurzel_prozess_ohne_stempel_hat_ebene_1(temp_dir):
    """Ein Root-Prozess (kein prozess-Elternteil) zählt als Ebene 1 — auch
    ohne Stempel (Altbestand): strukturelle Ableitung, kein harter Default."""
    konz = storage.neues_objekt("konzept", "Konzept")
    p = storage.neues_objekt("prozess", "Wurzel-Prozess", parent=konz["id"])
    ebene, mx = generator._prozess_ebene_kontext(storage.lade_objekt(p["id"]))
    assert ebene == 1
    assert mx == DEFAULT_MAX_PROZESS_EBENE


def test_kette_vier_ebenen_erreicht_limit(temp_dir):
    """P1 (1) → P2 (2) → P3 (3) → P4 (4): Ebene 4 ist am Limit."""
    konz = storage.neues_objekt("konzept", "Konzept")
    p = storage.neues_objekt("prozess", "P1", parent=konz["id"])
    eltern = p["id"]
    for stufe in range(2, 6):  # P2..P5
        kind = storage.neues_objekt("prozess", f"P{stufe}", parent=eltern,
                                    data={"prozess_ebene": stufe - 1})
        eltern = kind["id"]
    obj = storage.lade_objekt(eltern)  # P4
    ebene, mx = generator._prozess_ebene_kontext(obj)
    assert ebene == 4
    assert mx == DEFAULT_MAX_PROZESS_EBENE


# ------------------------------------------- Verfeinerung am Limit (Hand-out)

def test_verfeinere_am_limit_verzweigt_in_implementierung(temp_dir, monkeypatch):
    """P4 verfeinern: das geforderte 'prozess'-Kind wird auf 'modul' migriert
    (ziele[0]) — der deterministische Hand-out aus der Prozess-Rekursion."""
    konz = storage.neues_objekt("konzept", "Konzept")
    p4 = storage.neues_objekt("prozess", "Arbeitsschritt", parent=konz["id"],
                              data={"prozess_ebene": 4})

    def fake(nachrichten, *args, **kwargs):
        return {"kinder": [{"type": "prozess", "title": "Noch ein Prozess",
                            "data": {}}]}
    monkeypatch.setattr(generator, "chat_json", fake)
    kinder = generator.verfeinere_objekt(p4["id"])["erzeugt"]
    assert all(k["type"] != "prozess" for k in kinder), (
        "am Limit darf kein Prozess-Kind entstehen")
    assert kinder[0]["type"] == "modul"


def test_verfeinern_vollstaendig_stoppt_prozesskette_bei_4(temp_dir, monkeypatch):
    """End-to-End (§18.13): Endlos-'prozess'-Modell — die Kette stoppt, das 5.
    Kind wird Modul, die KI-Ziele enden im Code. Der Notfall-Stopp (20) wird
    nie erreicht."""
    p1 = storage.neues_objekt("prozess", "Endlos-Kette")

    def fake(nachrichten, *args, **kwargs):
        return {"kinder": [{"type": "prozess", "title": "Ebene tiefer",
                            "data": {}}]}
    monkeypatch.setattr(generator, "chat_json", fake)
    erg = generator.verfeinern_vollstaendig(p1["id"])

    prozesse: list[dict] = []
    stapel = [p1["id"]]
    while stapel:
        o = storage.lade_objekt(stapel.pop())
        if o["type"] == "prozess":
            prozesse.append(o)
        stapel.extend(o.get("children") or [])
    # Die Wurzel (P1) wurde beim ersten Verfeinerungsgriff gestempelt (§18.13.1:
    # jedes Prozess-Objekt erhält das Metadatum), die Kinder tragen 2..4.
    stempel = sorted(int((p["data"] or {}).get("prozess_ebene", 0))
                     for p in prozesse)
    assert stempel == [1, 2, 3, 4], f"Stempel: {stempel}"
    # Kein 5. Prozess: das Migration-Ziel (modul) und sein Code-Blatt existiert.
    assert erg["ebenen"]["modul"]
    assert erg["ebenen"]["code"]
    assert erg["notfall_stopp"] is False


# ---------------------------------------------------- Altbestand (neu=False)

def test_altbestand_am_limit_wird_nicht_weiter_in_prozesse_verfeinert(
        temp_dir, monkeypatch):
    """verfeinern_vollstaendig bei vorhandenen Kindern (neu=False): die Tiefen-
    Prüfung greift auch hier — am Limit erscheint die Warnung (§18.13.3)."""
    p1 = storage.neues_objekt("prozess", "Kette")
    p2 = storage.neues_objekt("prozess", "L2", parent=p1["id"],
                              data={"prozess_ebene": 2})
    p3 = storage.neues_objekt("prozess", "L3", parent=p2["id"],
                              data={"prozess_ebene": 3})
    p4 = storage.neues_objekt("prozess", "L4", parent=p3["id"],
                              data={"prozess_ebene": 4})
    # p4 (am Limit) hat ein vorhandenes Implementierungs-Kind; die ganze
    # Kette ist bereits verfeinert, damit der Lauf OHNE KI-Call durchläuft.
    et = storage.neues_objekt("entscheidungstabelle", "Regeln",
                              parent=p4["id"])
    storage.neues_objekt("code", "regel.py", parent=et["id"])

    # Fallensicherung: kein einziger KI-Call darf in diesem Lauf passieren —
    # ein versehentlicher Call bricht den Test sofort ab statt zu hängen.
    def fail(*args, **kwargs):
        raise AssertionError("unerwarteter KI-Call im Altbestand-Lauf")
    monkeypatch.setattr(generator, "chat_json", fail)

    erg = generator.verfeinern_vollstaendig(p1["id"])
    am_limit = [w for w in erg["warnungen"] if "Tiefen-Begrenzung" in w]
    assert am_limit, "die Tiefen-Prüfung muss auch bei Altbestand greifen"
    assert any(u["objekt"] == p4["id"] for u in erg["uebersprungen"])


# ------------------------------------------------------- _hat_fremdes_ziel

def test_hat_fremdes_ziel_prozess_dynamisch():
    """_hat_fremdes_ziel mit der dynamischen Liste: unter dem Limit True
    (prozess darf prozess erzeugen), mit der Limit-Liste ebenfalls True
    (modul etc. sind fremd); die STATISCHE Liste hat prozess als Ziel, der
    Fallback 'attribut' käme sonst beim Endtyp-Check in vollstaendig durch."""
    assert generator._hat_fremdes_ziel("prozess") is True
    assert generator._hat_fremdes_ziel(
        "prozess", verfeinerung_ziele_fuer_prozess(1, 4)) is True
    assert generator._hat_fremdes_ziel(
        "prozess", verfeinerung_ziele_fuer_prozess(4, 4)) is True


def test_hat_fremdes_ziel_andere_typen_unveraendert():
    """Nicht-Prozess-Typen verhalten sich wie bisher (code/test: kein Ziel)."""
    assert generator._hat_fremdes_ziel("code") is False
    assert generator._hat_fremdes_ziel("test") is False
    assert generator._hat_fremdes_ziel("attribut") is False
    assert generator._hat_fremdes_ziel("modul") is True


# -------------------------------------------------------- Prompt-Injektion

def test_prompt_am_limit_verbietet_prozesse(temp_dir, monkeypatch):
    """Der §18.13.3-Status-Block im Prompt: am Limit mit dem wörtlichen
    'Generiere KEINE weiteren Prozesse', unter dem Limit mit Stufen-Anzeige."""
    gesehen: list[str] = []
    konz = storage.neues_objekt("konzept", "Konzept")
    p4 = storage.neues_objekt("prozess", "Arbeitsschritt", parent=konz["id"],
                              data={"prozess_ebene": 4})
    p1 = storage.neues_objekt("prozess", "Hauptprozess", parent=konz["id"],
                              data={"prozess_ebene": 1})

    _fange_ki(monkeypatch, gesehen)
    generator.verfeinere_objekt(p4["id"])
    generator.verfeinere_objekt(p1["id"])

    begrenzt = gesehen[0]
    frei = gesehen[1]
    assert "Generiere KEINE weiteren Prozesse" in begrenzt
    assert "MUSS" in begrenzt
    assert "Prozessebene 1/" in frei
    assert "KEINE weiteren Prozesse" not in frei


# ------------------------------------------------- /api/typen konsistent

def test_api_typen_statische_prozess_ziele_unter_limit(client):
    """/api/typen liefert die statischen Ziele (Frontend nutzt sie fürs
    Kind-Dial­og); der 'prozess'-Eintrag enthält 'prozess' (Limit-Fall wird
    serverseitig erzwungen)."""
    r = client.get("/api/typen")
    assert r.status_code == 200
    ziele = r.json()["verfeinerung_ziele"]
    assert "prozess" in ziele["prozess"]
    assert "modul" in ziele["prozess"]