# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Import (Konzept §18.9.1) und Traceability-Links (§18.9.3).

Der Import-Pfad wird ohne Netzwerk geprüft: die Sidecar-Beauftragung wird
gemonkeypatcht. Der App-Backend analysiert selbst nichts — er speichert, legt
die Wurzel an und beauftragt den Sidecar.
"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from backend import import_handler, storage  # noqa: E402


def _warte_auf_status(wurzel_id: str, erwartet: str, timeout: float = 5.0) -> dict:
    """Pollen bis der Hintergrund-Thread den Importstatus gesetzt hat.

    Die Sidecar-Beauftragung läuft asynchron (§18.9.1), deshalb ist der
    Status unmittelbar nach dem Upload noch 'verarbeitung'.
    """
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        data = storage.lade_objekt(wurzel_id)["data"]
        if data.get("import_status") == erwartet:
            return data
        time.sleep(0.05)
    raise AssertionError(
        f"import_status wurde nicht '{erwartet}': "
        f"{storage.lade_objekt(wurzel_id)['data'].get('import_status')}")


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(import_handler, "UPLOADS_DIR", tmp_path / "uploads")
    return tmp_path


@pytest.fixture()
def ohne_sidecar(monkeypatch):
    """Sidecar-Beauftragung stilllegen — nur Speichern + Wurzel testen."""
    monkeypatch.setattr(import_handler, "_sidecar_beauftragen",
                        lambda *a, **kw: None)


# ---------------------------------------------------------------- Import

def test_import_speichert_datei_und_legt_wurzel_an(temp_dir, ohne_sidecar):
    inhalt = b"PK\x03\x04 fake zip bytes"
    res = import_handler.import_verarbeiten("alt_app.zip", inhalt)

    assert res["status"] == "processing"
    dateien = list(import_handler.UPLOADS_DIR.iterdir())
    assert len(dateien) == 1
    assert dateien[0].read_bytes() == inhalt
    assert dateien[0].name.startswith("alt_app_")
    assert dateien[0].suffix == ".zip"

    wurzel = storage.lade_objekt(res["wurzel_id"])
    assert wurzel["type"] == "idee"
    assert "alt_app.zip" in wurzel["title"]
    assert wurzel["data"]["import_status"] == "verarbeitung"
    assert wurzel["data"]["import_quelle"] == "alt_app.zip"


def test_import_erzeugt_eindeutige_dateinamen(temp_dir, ohne_sidecar):
    r1 = import_handler.import_verarbeiten("gleich.zip", b"a")
    r2 = import_handler.import_verarbeiten("gleich.zip", b"b")
    assert r1["pfad"] != r2["pfad"]
    assert len(list(import_handler.UPLOADS_DIR.iterdir())) == 2


def test_import_status_abfrage(temp_dir, ohne_sidecar):
    res = import_handler.import_verarbeiten("x.zip", b"data")
    status = import_handler.import_status(res["wurzel_id"])
    assert status["wurzel_id"] == res["wurzel_id"]
    assert status["status"] == "verarbeitung"
    assert status["kinder_anzahl"] == 0
    assert status["import_quelle"] == "x.zip"


def test_import_status_nicht_gefunden(temp_dir):
    assert import_handler.import_status("nicht-da-xyz")["status"] == "nicht_gefunden"


def test_sidecar_fehler_bricht_import_nicht_ab(temp_dir, monkeypatch):
    """Ein nicht erreichbarer Sidecar darf den Import nie scheitern lassen."""
    from backend import a2a_client

    monkeypatch.setattr(a2a_client, "aktiv", lambda: True)

    def knall(*a, **kw):
        raise a2a_client.A2AFehler("Sidecar nicht erreichbar")

    monkeypatch.setattr(a2a_client, "sende", knall)

    res = import_handler.import_verarbeiten("test.zip", b"x")
    assert res["status"] == "processing"
    # Der Hintergrund-Thread setzt den Fehlerstatus, die Wurzel bleibt bestehen
    data = _warte_auf_status(res["wurzel_id"], "fehler")
    assert "Sidecar" in data["import_fehler"]


def test_sidecar_deaktiviert_speichert_trotzdem(temp_dir, monkeypatch):
    from backend import a2a_client
    monkeypatch.setattr(a2a_client, "aktiv", lambda: False)
    res = import_handler.import_verarbeiten("test.zip", b"x")
    assert res["status"] == "processing"
    assert storage.lade_objekt(res["wurzel_id"])["data"]["import_status"] == "verarbeitung"


def test_sidecar_beauftragung_ist_asynchron(temp_dir, monkeypatch):
    """Der Upload darf NICHT auf die Agent-Antwort warten (§18.9.1).

    Ein langsamer Sidecar (blockierender Call) darf den Import-Aufruf nicht
    aufhalten — die Beauftragung läuft im Hintergrund-Thread.
    """
    from backend import a2a_client

    laeuft = threading.Event()
    fertig = threading.Event()

    monkeypatch.setattr(a2a_client, "aktiv", lambda: True)

    def langsam(nachricht, **kw):
        laeuft.set()
        fertig.wait(timeout=10)     # blockiert bis der Test freigibt
        return {"text": "ok"}

    monkeypatch.setattr(a2a_client, "sende", langsam)

    start = time.monotonic()
    res = import_handler.import_verarbeiten("gross.zip", b"x")
    dauer = time.monotonic() - start

    # Der Aufruf kehrt sofort zurück, obwohl der Sidecar noch blockiert
    assert dauer < 2.0, f"Import blockierte {dauer:.1f}s auf den Sidecar"
    assert res["status"] == "processing"

    # Der Hintergrund-Thread hat den Auftrag tatsächlich abgeschickt
    assert laeuft.wait(timeout=5), "Sidecar-Auftrag wurde nicht gestartet"
    fertig.set()


def test_sidecar_beauftragung_setzt_kinder_der_wurzel_als_ziel(temp_dir, monkeypatch):
    """Der Sidecar-Auftrag muss die Wurzel-ID und den App-API-Pfad enthalten."""
    from backend import a2a_client
    gesehen: dict = {}
    ankunft = threading.Event()

    monkeypatch.setattr(a2a_client, "aktiv", lambda: True)

    def merken(nachricht, **kw):
        gesehen.update({"nachricht": nachricht, **kw})
        ankunft.set()
        return {"text": "ok"}

    monkeypatch.setattr(a2a_client, "sende", merken)
    # mdb-tables / mdb-schema mocken: b"db" ist keine echte ACCDB,
    # aber der Test prüft den Sidecar-Auftrag, nicht die Schema-Extraktion.
    monkeypatch.setattr(import_handler, "_mdbtools_call",
                        lambda cmd, **kw: "Tabelle1\nTabelle2" if "tables" in cmd[0] else
                        "CREATE TABLE Tabelle1 (id INTEGER);\nCREATE TABLE Tabelle2 (id INTEGER);" if "schema" in cmd[0] else
                        "1\n2\n")
    res = import_handler.import_verarbeiten("alt.accdb", b"db")
    assert ankunft.wait(timeout=5), "Sidecar-Auftrag wurde nicht abgeschickt"

    assert res["wurzel_id"] in gesehen["nachricht"]
    assert "alt_" in gesehen["nachricht"]        # Datei-Pfad im Auftrag
    # §18.16: Sidecar liefert JSON zurück, legt keine Objekte selbst an.
    # Die Nachricht enthält den Download-Pfad für die ACCDB-Datei.
    assert "/api/import/" in gesehen["nachricht"]
    assert gesehen["meta"]["wurzel_id"] == res["wurzel_id"]


def test_erlaubte_endungen_decken_das_konzept_ab():
    """§18.9.2: ZIP, .accdb/.mdb sowie manuelle Exporte (.sql/.bas)."""
    for endung in (".zip", ".accdb", ".mdb", ".sql", ".bas", ".csv", ".json"):
        assert endung in import_handler.ERLAUBTE_ENDUNGEN


def test_import_app_url_konfigurierbar(monkeypatch):
    monkeypatch.setenv("AISTUDIO_APP_URL", "http://app:8081/")
    assert import_handler.app_url() == "http://app:8081"


# ---------------------------------------- Datei-Download für den Sidecar

def test_datei_url_zeigt_auf_download_endpoint(monkeypatch):
    """Der Sidecar kann den Container-Pfad nicht lesen → er bekommt eine URL."""
    monkeypatch.setenv("AISTUDIO_APP_URL", "http://app:8081")
    assert import_handler.datei_url("idee-abc") == \
        "http://app:8081/api/import/idee-abc/datei"


def test_datei_holen_liefert_datei_und_originalnamen(temp_dir, ohne_sidecar):
    res = import_handler.import_verarbeiten("kreditvergabe.zip", b"inhalt")
    treffer = import_handler.datei_holen(res["wurzel_id"])
    assert treffer is not None
    pfad, original = treffer
    assert pfad.read_bytes() == b"inhalt"
    assert original == "kreditvergabe.zip"


def test_datei_holen_weist_unbekanntes_objekt_ab(temp_dir):
    assert import_handler.datei_holen("gibts-nicht") is None


def test_datei_holen_weist_pfad_ausserhalb_des_uploads_ab(temp_dir, ohne_sidecar):
    """Kein Path-Traversal: nur Dateien aus data/uploads/ werden ausgeliefert."""
    fremd = temp_dir / "geheim.txt"
    fremd.write_text("streng geheim", encoding="utf-8")

    wurzel = storage.neues_objekt("idee", "Böse", data={
        "import_quelle": "geheim.txt", "import_pfad": str(fremd)})
    assert import_handler.datei_holen(wurzel["id"]) is None


def test_datei_holen_weist_traversal_ueber_uploads_ab(temp_dir, ohne_sidecar):
    import_handler.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    ausbruch = import_handler.UPLOADS_DIR / ".." / "nachbar.txt"
    (temp_dir / "nachbar.txt").write_text("nachbar", encoding="utf-8")

    wurzel = storage.neues_objekt("idee", "Böse", data={
        "import_quelle": "nachbar.txt", "import_pfad": str(ausbruch)})
    assert import_handler.datei_holen(wurzel["id"]) is None


# ----------------------------------------------------- Traceability (§18.9.3)

def test_ersetzt_link_anlegen(temp_dir):
    """Ein ersetzt-Link verbindet neuen Code mit altem VBA-Modul."""
    idee = storage.neues_objekt("idee", "Test")
    vba = storage.neues_objekt("code", "modBerechnung (VBA)", parent=idee["id"])
    py = storage.neues_objekt("code", "kredit_berechnung.py", parent=idee["id"])

    storage.link_hinzufuegen(py["id"], vba["id"], typ="ersetzt",
                             beschreibung="Python-Code ersetzt VBA-Modul")
    links = storage.links_lesen(py["id"], typ="ersetzt")
    assert len(links) == 1
    assert links[0]["ziel_id"] == vba["id"]
    assert links[0]["typ"] == "ersetzt"
    assert "ersetzt" in links[0]["beschreibung"]


def test_link_typ_validierung(temp_dir):
    a = storage.neues_objekt("code", "a")
    b = storage.neues_objekt("code", "b")
    with pytest.raises(ValueError, match="Link-Typ"):
        storage.link_hinzufuegen(a["id"], b["id"], typ="unbekannt")


def test_ersetzt_duplikat_vermieden(temp_dir):
    a = storage.neues_objekt("code", "a")
    b = storage.neues_objekt("code", "b")
    storage.link_hinzufuegen(a["id"], b["id"], typ="ersetzt")
    storage.link_hinzufuegen(a["id"], b["id"], typ="ersetzt")
    assert len(storage.links_lesen(a["id"], typ="ersetzt")) == 1
    # Ein Link anderen Typs auf dasselbe Ziel ist erlaubt
    storage.link_hinzufuegen(a["id"], b["id"], typ="verweis")
    assert len(storage.links_lesen(a["id"])) == 2


def test_entfernen_nur_des_passenden_typs(temp_dir):
    a = storage.neues_objekt("code", "a")
    b = storage.neues_objekt("code", "b")
    storage.link_hinzufuegen(a["id"], b["id"], typ="ersetzt")
    storage.link_hinzufuegen(a["id"], b["id"], typ="verweis")
    storage.link_entfernen(a["id"], b["id"], typ="ersetzt")
    links = storage.links_lesen(a["id"])
    assert len(links) == 1
    assert links[0]["typ"] == "verweis"


def test_filter_nach_typ(temp_dir):
    a = storage.neues_objekt("modul", "A")
    b = storage.neues_objekt("modul", "B")
    c = storage.neues_objekt("modul", "C")
    storage.link_hinzufuegen(a["id"], b["id"], typ="verweis")
    storage.link_hinzufuegen(a["id"], c["id"], typ="ersetzt")
    assert [l["ziel_id"] for l in storage.links_lesen(a["id"], typ="ersetzt")] == [c["id"]]
    assert [l["ziel_id"] for l in storage.links_lesen(a["id"], typ="verweis")] == [b["id"]]
    assert len(storage.links_lesen(a["id"])) == 2


def test_alte_string_links_werden_zu_dicts(temp_dir):
    """Rückwärtskompatibilität: String-Links aus der Vorgängerversion."""
    import json

    a = storage.neues_objekt("code", "a")
    b = storage.neues_objekt("code", "b")
    obj = storage.lade_objekt(a["id"])
    obj["links"] = [b["id"]]  # altes Format: reiner String
    (storage.OBJEKTE_DIR / a["id"] / "objekt.json").write_text(
        json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    # Lesen liefert schon normalisierte Dicts
    assert storage.links_lesen(a["id"]) == [
        {"ziel_id": b["id"], "typ": "verweis", "beschreibung": ""}]

    # Ein neuer Link schreibt die Datei im Dict-Format
    c = storage.neues_objekt("code", "c")
    storage.link_hinzufuegen(a["id"], c["id"], typ="ersetzt", beschreibung="t")
    links = storage.links_lesen(a["id"])
    assert all(isinstance(l, dict) for l in links)
    assert any(l["typ"] == "verweis" and l["ziel_id"] == b["id"] for l in links)
    assert any(l["typ"] == "ersetzt" and l["ziel_id"] == c["id"] for l in links)


def test_links_queren_projektgrenzen_ohne_baumbau(temp_dir):
    """Traceability darf über Projekte hinweg zeigen (Migration)."""
    alt = storage.neues_objekt("idee", "Legacy-Access-App")
    neu = storage.neues_objekt("idee", "Neue Web-App")
    vba = storage.neues_objekt("code", "mod.bas", parent=alt["id"])
    py = storage.neues_objekt("code", "modul.py", parent=neu["id"])

    storage.link_hinzufuegen(py["id"], vba["id"], typ="ersetzt", beschreibung="migriert")
    # Der Baum bleibt unangetastet: jedes Objekt bei seinem Parent
    assert storage.lade_objekt(vba["id"])["parent"] == alt["id"]
    assert storage.lade_objekt(py["id"])["parent"] == neu["id"]
    assert storage.links_lesen(py["id"], typ="ersetzt")[0]["ziel_id"] == vba["id"]


def test_link_selbstbezug_und_unbekanntes_ziel(temp_dir):
    a = storage.neues_objekt("modul", "A")
    with pytest.raises(ValueError):
        storage.link_hinzufuegen(a["id"], a["id"])
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.link_hinzufuegen(a["id"], "gibts-nicht")


# ------------------------------------------------------- Verschieben (§11.3)

def test_verschieben_zieht_children_beider_parents_mit(temp_dir):
    """§18.9.2 hängt Kinder um — ohne children-Pflege bliebe der Baum kaputt."""
    a = storage.neues_objekt("idee", "A")
    b = storage.neues_objekt("modul", "B", parent=a["id"])
    c = storage.neues_objekt("modul", "C", parent=a["id"])

    storage.verschiebe_objekt(c["id"], b["id"])

    assert c["id"] in storage.lade_objekt(b["id"])["children"]
    assert c["id"] not in storage.lade_objekt(a["id"])["children"]
    assert storage.lade_objekt(c["id"])["parent"] == b["id"]
    aktionen = [h.get("action") for h in storage.historie_lesen(c["id"])]
    assert "verschieben" in aktionen


def test_verschieben_an_die_wurzel(temp_dir):
    a = storage.neues_objekt("idee", "A")
    b = storage.neues_objekt("modul", "B", parent=a["id"])
    storage.verschiebe_objekt(b["id"], None)
    assert storage.lade_objekt(b["id"])["parent"] is None
    assert storage.lade_objekt(a["id"])["children"] == []
    assert sorted(w["id"] for w in storage.baum()["wurzeln"]) == \
        sorted([a["id"], b["id"]])


def test_verschieben_weist_selbstbezug_und_unbekannten_parent_ab(temp_dir):
    a = storage.neues_objekt("modul", "A")
    with pytest.raises(ValueError):
        storage.verschiebe_objekt(a["id"], a["id"])
    with pytest.raises(storage.ObjektNichtGefunden):
        storage.verschiebe_objekt(a["id"], "gibts-nicht")


def test_update_objekt_mit_parent_verschiebt_den_baum(temp_dir):
    """PATCH mit parent muss den Baum umhängen, nicht nur das Feld setzen."""
    a = storage.neues_objekt("idee", "A")
    b = storage.neues_objekt("modul", "B", parent=a["id"])
    storage.update_objekt(b["id"], {"parent": None})
    assert storage.lade_objekt(b["id"])["parent"] is None
    assert storage.lade_objekt(a["id"])["children"] == []
