# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Default Blueprint + Docker Build Standard (Konzept §18.12).

Geprüft wird der KURZSCHLUSS vor der Verfeinerung (§18.12.1) und der Docker
Build Standard (§18.12.2):

- **Open-Source-Check:** `pruefe_blueprint_match()` fragt die KI und speichert
  `data.blueprint_match` + `data.loesung` am Objekt.
- **Volltreffer:** `verfeinere_objekt()` erzeugt direkt die SBBs
  (`docker-compose.yml`, `.env.example`, Umgebungsvariablen-`attribut`) und
  überspringt die Ebenen 2+3 — keine Konzepte, keine Prozesse, keine ETs.
- **Teiltreffer:** normale Verfeinerung, OSS-Lösung als Basis im Prompt.
- **Novel:** normale Verfeinerung wie bisher.
- **Build Standard:** `data.build_standard` auf der Wurzel, Default lokale Dev.

Netzwerkfrei: jeder KI-Call wird gemonkeypatcht, Storage läuft auf einem
Temp-Verzeichnis.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import generator, main, storage  # noqa: E402
from backend.generator import (STANDARD_BUILD_STANDARD,  # noqa: E402
                               _normalisiere_blueprint_match,
                               build_standard_fuer, generiere_blueprint_artefakte,
                               pruefe_blueprint_match, verfeinere_objekt,
                               verfeinern_vollstaendig)

# Marker im Prompt, an dem der gefälschte LLM die Aufruf-Art erkennt.
# WICHTIG: `blueprint_match` steht nach dem Check in `data` des Objekts und
# taucht damit auch im FOKUS-Block des Verfeinerungs-Prompts auf — als Marker
# unbrauchbar. Deshalb ein nur im Check-Prompt stehender Satz.
MARKER_CHECK = "Open-Source-Lösung (Foundation Architecture)"
MARKER_ARTEFAKTE = "Docker Build Standard (PFLICHT"
MARKER_VERFEINERUNG = "Erlaubte Kind-Typen"


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    return tmp_path


@pytest.fixture()
def client(temp_dir):
    with TestClient(main.app) as c:
        yield c


def _fake_llm(monkeypatch, blueprint: dict, composer: dict | None = None,
              kinder: list[dict] | None = None, gesehen: list | None = None):
    """Ein gefälschtes Modell, das nach Aufruf-Art antwortet.

    - Blueprint-Check -> `blueprint`
    - Artefakt-Generierung -> `composer` (oder {})
    - Verfeinerung -> {"kinder": `kinder`} (oder [])
    """
    def fake(nachrichten, *args, **kwargs):
        prompt = nachrichten[-1]["content"]
        if gesehen is not None:
            gesehen.append({"prompt": prompt, "model": kwargs.get("model"),
                            "max_tokens": kwargs.get("max_tokens")})
        if MARKER_CHECK in prompt:
            return dict(blueprint)
        if MARKER_ARTEFAKTE in prompt:
            return dict(composer or {})
        return {"kinder": [dict(k) for k in (kinder or [])]}

    monkeypatch.setattr(generator, "chat_json", fake)
    return gesehen


def _kinder_von(oid: str) -> list[dict]:
    return [storage.lade_objekt(k) for k in
            (storage.lade_objekt(oid).get("children") or [])]


# ------------------------------------------------------ Normalisierung

@pytest.mark.parametrize("roh, erwartet", [
    ("volltreffer", "volltreffer"),
    ("Foundation Architecture", "volltreffer"),
    ("teiltreffer", "teiltreffer"),
    ("Common Systems Architecture", "teiltreffer"),
    ("novel", "novel"),
    ("Organization-Specific", "novel"),
    # Unsicherheit/Unbekanntes -> Teiltreffer (§18.12.3, der sichere Pfad)
    ("", "teiltreffer"),
    ("irgendwas", "teiltreffer"),
])
def test_normalisiere_blueprint_match(roh, erwartet):
    assert _normalisiere_blueprint_match(roh) == erwartet


# ------------------------------------------------------ Open-Source-Check

def test_pruefe_blueprint_match_speichert_ergebnis(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki für das Team")
    _fake_llm(monkeypatch, {"blueprint_match": "volltreffer",
                            "loesung": "Wiki.js",
                            "begruendung": "Wiki.js deckt Team-Wikis ab."})

    erg = pruefe_blueprint_match(idee["id"])

    assert erg["blueprint_match"] == "volltreffer"
    assert erg["loesung"] == "Wiki.js"
    data = storage.lade_objekt(idee["id"])["data"]
    assert data["blueprint_match"] == "volltreffer"
    assert data["loesung"] == "Wiki.js"
    assert "Wiki.js" in data["blueprint_begruendung"]


def test_pruefe_blueprint_match_nutzt_fachliches_modell(temp_dir, monkeypatch):
    from backend import config
    monkeypatch.setattr(config, "LLM_MODEL_VERFEINERN", "fachlich-modell")
    idee = storage.neues_objekt("idee", "Irgendwas")
    gesehen = _fake_llm(monkeypatch, {"blueprint_match": "novel",
                                      "loesung": "", "begruendung": "x"},
                        gesehen=[])

    pruefe_blueprint_match(idee["id"])
    assert gesehen[0]["model"] == "fachlich-modell"


def test_pruefe_blueprint_match_faellt_bei_llm_fehler_auf_novel(
        temp_dir, monkeypatch):
    from backend.llm import LLMFehler
    idee = storage.neues_objekt("idee", "Kaputt")

    def fake(*args, **kwargs):
        raise LLMFehler("Modell nicht erreichbar")

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = pruefe_blueprint_match(idee["id"])

    # Der sichere Pfad: keine Lösung bekannt -> normale Verfeinerung
    assert erg["blueprint_match"] == "novel"
    assert storage.lade_objekt(idee["id"])["data"]["blueprint_match"] == "novel"


# ------------------------------------------------------ Build Standard

def test_build_standard_default_ist_lokale_dev(temp_dir):
    idee = storage.neues_objekt("idee", "Wurzel")
    standard = build_standard_fuer(idee["id"])

    assert standard == STANDARD_BUILD_STANDARD
    assert standard["reverse_proxy"] == "none"
    # Als Architecture-Repository-Metadatum am Wurzel-Objekt festgehalten
    assert storage.lade_objekt(idee["id"])["data"]["build_standard"] == standard


def test_build_standard_wird_aus_wurzel_gemergt_und_ueberschreibt_defaults(
        temp_dir):
    idee = storage.neues_objekt(
        "idee", "Wurzel", data={"build_standard": {"reverse_proxy": "traefik"}})
    standard = build_standard_fuer(idee["id"])

    assert standard["reverse_proxy"] == "traefik"       # Override gewinnt
    assert standard["healthcheck"] == "enabled"          # Default ergänzt
    assert standard["network_mode"] == "bridge"


# ------------------------------------------------------ Volltreffer-Kurzschluss

def test_volltreffer_erzeugt_artefakte_statt_hierarchie(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki für das Team")
    _fake_llm(
        monkeypatch,
        {"blueprint_match": "volltreffer", "loesung": "Wiki.js",
         "begruendung": "Wiki.js ist die etablierte Lösung."},
        composer={
            "compose": ("services:\n  wiki-app:\n    image: requarks/wiki:2.5\n"
                        "    restart: unless-stopped\n"),
            "env_example": "WIKI_DOMAIN=localhost:3000\n# @secret\nDB_PASSWORD=x\n",
            "variablen": [{"name": "WIKI_DOMAIN",
                           "beschreibung": "Domain", "secret": False},
                          {"name": "DB_PASSWORD",
                           "beschreibung": "DB-Passwort", "secret": True}],
        })

    erg = verfeinere_objekt(idee["id"])

    assert erg["blueprint_match"] == "volltreffer"
    assert erg["loesung"] == "Wiki.js"
    assert erg["modus"] == "llm"

    kinder = _kinder_von(idee["id"])
    typen = [k["type"] for k in kinder]
    # v009: Volltreffer erzeugt Pipeline-Artefakte (keine tiefe Hierarchie)
    assert "konzept" in typen  # v009 generiert konzept
    assert "design" in typen   # v009 generiert design (statt code SBBs)
    assert "attribut" in typen
    assert "prozess" not in typen  # keine Prozess-Hierarchie bei Volltreffer
    assert "code" not in typen    # SBBs sind in v009 tiefer geschachtelt

    # v009: docker-compose.yml und .env.example sind ueber komponenten erreichbar
    compose = storage.lade_objekt(erg["komponenten"]["docker-compose.yml"])
    assert compose["data"]["sprache"] == "yaml"
    assert "requarks/wiki:2.5" in compose["data"]["code"]
    assert compose["data"]["pfad"] == f"generiert/{compose['id']}/docker-compose.yml"
    # Die Datei liegt wirklich auf Disk
    assert (storage.DATA_DIR / compose["data"]["pfad"]).is_file()

    env = storage.lade_objekt(erg["komponenten"][".env.example"])
    assert env["data"]["sprache"] == "text"
    assert "WIKI_DOMAIN" in env["data"]["code"]

    attribut = next(k for k in kinder if k["title"] == "Umgebungsvariablen (Wiki.js)")
    assert attribut["data"]["ausfuellen"] is True
    assert [v["name"] for v in attribut["data"]["variablen"]] == \
        ["WIKI_DOMAIN", "DB_PASSWORD"]
    assert attribut["data"]["variablen"][1]["secret"] is True

    # Ergebnis am Wurzel-Objekt (§18.12.2 Architecture Repository)
    data = storage.lade_objekt(idee["id"])["data"]
    assert data["blueprint_match"] == "volltreffer"
    assert data["loesung"] == "Wiki.js"
    assert data["build_standard"]["reverse_proxy"] == "none"


def test_volltreffer_setzt_traceability_links(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki")
    _fake_llm(monkeypatch,
              {"blueprint_match": "volltreffer", "loesung": "Wiki.js",
               "begruendung": "x"},
              composer={"compose": "services: {}\n", "env_example": "A=1\n",
                        "variablen": []})

    erg = verfeinere_objekt(idee["id"])

    assert len(erg["traceability"]) == 2
    attribut_id = erg["komponenten"]["attribut"]
    links = storage.links_lesen(attribut_id)
    ziele = {l["ziel_id"] for l in links}
    assert erg["komponenten"]["docker-compose.yml"] in ziele
    assert erg["komponenten"][".env.example"] in ziele
    assert all(l["typ"] == "verweis" for l in links)


def test_volltreffer_fallback_wenn_modell_keine_compose_liefert(
        temp_dir, monkeypatch):
    """Ein unbrauchbares Modell erzeugt ein klar markiertes Gerüst — kein
    leeres Code-Objekt."""
    idee = storage.neues_objekt("idee", "Wiki")
    _fake_llm(monkeypatch,
              {"blueprint_match": "volltreffer", "loesung": "BookStack",
               "begruendung": "x"},
              composer={})

    erg = verfeinere_objekt(idee["id"])
    assert erg["modus"] == "fallback"

    compose = storage.lade_objekt(erg["komponenten"]["docker-compose.yml"])
    assert "bookstack-app" in compose["data"]["code"]
    assert "healthcheck" in compose["data"]["code"]
    assert compose["data"]["sprache"] == "yaml"


def test_generiere_blueprint_artefakte_direkt(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki")
    _fake_llm(monkeypatch, {},
              composer={"compose": "services:\n  a: {image: a:1}\n",
                        "env_example": "X=1\n", "variablen": ["X"]})

    erg = generiere_blueprint_artefakte(
        idee["id"], {"loesung": "Wiki.js", "begruendung": "b"})

    assert erg["blueprint_match"] == "volltreffer"
    assert len(erg["erzeugt"]) == 9
    assert erg["build_standard"]["log_rotation"] == "enabled"
    # attribut-Variable als reiner String wurde normalisiert
    attribut = storage.lade_objekt(erg["komponenten"]["attribut"])
    assert attribut["data"]["variablen"][0] == {
        "name": "X", "beschreibung": "", "secret": False}


# ------------------------------------------------------ Teiltreffer / Novel

def test_teiltreffer_verfeinert_normal_mit_oss_hinweis(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki am CRM")
    gesehen = _fake_llm(
        monkeypatch,
        {"blueprint_match": "teiltreffer", "loesung": "Wiki.js",
         "begruendung": "Basis Wiki.js, Integration nötig."},
        kinder=[{"type": "konzept", "title": "Was", "data": {}}],
        gesehen=[])

    erg = verfeinere_objekt(idee["id"])

    # Normale Verfeinerung, KEIN Kurzschluss
    assert "blueprint_match" not in erg
    assert [k["type"] for k in _kinder_von(idee["id"])] == ["konzept"]
    # Der Verfeinerungs-Prompt trägt den OSS-Hinweis
    verfeinerungs_prompt = next(g["prompt"] for g in gesehen
                                if MARKER_VERFEINERUNG in g["prompt"])
    assert "Wiki.js" in verfeinerungs_prompt
    assert "BLUEPRINT-BASIS" in verfeinerungs_prompt
    # Ergebnis am Objekt gespeichert (§18.12.1)
    assert storage.lade_objekt(idee["id"])["data"]["blueprint_match"] == \
        "teiltreffer"


def test_novel_verfeinert_wie_bisher_ohne_hinweis(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "KI-gestützte Objekt-Hierarchie")
    gesehen = _fake_llm(
        monkeypatch,
        {"blueprint_match": "novel", "loesung": "", "begruendung": "novel"},
        kinder=[{"type": "konzept", "title": "Was", "data": {}},
                {"type": "design", "title": "Wie", "data": {}}],
        gesehen=[])

    erg = verfeinere_objekt(idee["id"])

    assert [k["type"] for k in _kinder_von(idee["id"])] == ["konzept", "design"]
    verfeinerungs_prompt = next(g["prompt"] for g in gesehen
                                if MARKER_VERFEINERUNG in g["prompt"])
    assert "BLUEPRINT-BASIS" not in verfeinerungs_prompt
    assert storage.lade_objekt(idee["id"])["data"]["blueprint_match"] == "novel"


def test_blueprint_check_nur_fuer_die_idee(temp_dir, monkeypatch):
    """Ein Nicht-Wurzelobjekt (design) durchläuft keinen OSS-Check."""
    idee = storage.neues_objekt("idee", "Wurzel")
    design = storage.neues_objekt("design", "HLD", parent=idee["id"])
    gesehen = _fake_llm(monkeypatch, {"blueprint_match": "volltreffer",
                                      "loesung": "X", "begruendung": "x"},
                        kinder=[{"type": "modul", "title": "M", "data": {}}],
                        gesehen=[])

    verfeinere_objekt(design["id"])

    assert not any(MARKER_CHECK in g["prompt"] for g in gesehen)
    assert [k["type"] for k in _kinder_von(design["id"])] == ["modul"]


# ------------------------------------------------------ Vollständig verfeinern

def test_verfeinern_vollstaendig_reicht_volltreffer_durch(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Wiki für das Team")
    _fake_llm(monkeypatch,
              {"blueprint_match": "volltreffer", "loesung": "Wiki.js",
               "begruendung": "x"},
              composer={"compose": "services: {}\n", "env_example": "A=1\n",
                        "variablen": []})

    erg = verfeinern_vollstaendig(idee["id"])

    assert erg["blueprint_match"] == "volltreffer"
    assert erg["loesung"] == "Wiki.js"
    assert erg["build_standard"]["reverse_proxy"] == "none"
    assert erg["anzahl_erzeugt"] == 9
    # v009: Volltreffer erzeugt konzept als direkte Kinder der Wurzel
    assert erg["ebenen"]["konzept"]  # v009 generiert konzept-Kinder
    assert erg["ebenen"]["prozess"] == []
    assert len(erg["schritte"]) == 3  # v009: 3 Schritte (idee + verfeinerung + pipeline)
    assert erg["schritte"][0]["objekt_typ"] == "idee"
    assert erg["organisch_beendet"] is True


def test_verfeinern_vollstaendig_novel_bleibt_normal(temp_dir, monkeypatch):
    idee = storage.neues_objekt("idee", "Novel")
    # Ein Plan, der eine kleine Hierarchie baut
    def fake(nachrichten, *args, **kwargs):
        prompt = nachrichten[-1]["content"]
        if MARKER_CHECK in prompt:
            return {"blueprint_match": "novel", "loesung": "",
                    "begruendung": "n"}
        typ = prompt[prompt.index("vom Typ '") + len("vom Typ '"):]
        typ = typ[:typ.index("'")]
        plan = {"idee": [{"type": "konzept", "title": "K", "data": {}}],
                "konzept": []}
        return {"kinder": [dict(k) for k in plan.get(typ, [])]}

    monkeypatch.setattr(generator, "chat_json", fake)
    erg = verfeinern_vollstaendig(idee["id"])

    assert erg["blueprint_match"] == "novel"
    assert erg["ebenen"]["konzept"]
    assert erg["schritte"], "normale Verfeinerung hat Schritte protokolliert"


# ------------------------------------------------------ API-Endpoint

def test_api_verfeinern_volltreffer(client, monkeypatch):
    wurzel = client.post("/api/objekte", json={
        "type": "idee", "title": "Wiki für das Team"}).json()
    _fake_llm(monkeypatch,
              {"blueprint_match": "volltreffer", "loesung": "Wiki.js",
               "begruendung": "x"},
              composer={"compose": "services:\n  wiki-app: {image: x:1}\n",
                        "env_example": "A=1\n",
                        "variablen": [{"name": "A"}]})

    r = client.post(f"/api/objekte/{wurzel['id']}/verfeinern")
    assert r.status_code == 200
    daten = r.json()
    assert daten["blueprint_match"] == "volltreffer"
    assert daten["loesung"] == "Wiki.js"

    obj = client.get(f"/api/objekte/{wurzel['id']}").json()
    assert obj["data"]["blueprint_match"] == "volltreffer"
    assert len(obj["children"]) == 3

    # Der Code-Endpoint liefert die generierte Compose-Datei
    compose_id = daten["komponenten"]["docker-compose.yml"]
    code = client.get(f"/api/objekte/{compose_id}/code").json()
    assert code["sprache"] == "yaml"
    assert "wiki-app" in code["code"]


def test_api_verfeinern_vollstaendig_volltreffer(client, monkeypatch):
    wurzel = client.post("/api/objekte", json={
        "type": "idee", "title": "Wiki für das Team"}).json()
    _fake_llm(monkeypatch,
              {"blueprint_match": "volltreffer", "loesung": "Wiki.js",
               "begruendung": "x"},
              composer={"compose": "services: {}\n", "env_example": "A=1\n",
                        "variablen": []})

    r = client.post(f"/api/objekte/{wurzel['id']}/verfeinern_vollstaendig")
    assert r.status_code == 200
    daten = r.json()
    assert daten["blueprint_match"] == "volltreffer"
    assert daten["ebenen"]["konzept"]  # v009 generiert konzept-Kinder
