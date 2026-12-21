# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Backend-Tests: Templates — wiederverwendbare Architektur-Pattern (Konzept §17).

Geprüft wird der komplette §17-Mechanismus rund um die API-Endpoints:

- `GET /api/templates` listet alle Template-Dateien unter `templates/`.
- `POST /api/templates/apply/{template_id}` erzeugt den Kind-Baum unter dem
  Ziel-Objekt: neue IDs, `parent` = Ziel, Kind-Beziehungen rekursiv (§17.5).
- Platzhalter-Ersetzung (§17.6): `{{projekt}}`/`{{name}}` aus dem Ziel-Titel,
  `{{slug}}` als Slug, Template-Defaults, API-Overrides; nicht auflösbare
  Platzhalter landen als `data.variablen_offen`.
- `data.herkunft = 'template'` + `data.template` für die Rückverfolgung (§17.7).
- Fehlerpfade: unbekanntes Template (404), ungültige Template-ID (404),
  kaputte Template-Datei (422), unbekanntes Ziel-Objekt (404).
- `templates.liste()` überspringt defekte Dateien, statt zu scheitern.

Netzwerkfrei: Templates kommen aus einem Temp-Verzeichnis, Storage läuft auf
einem Temp-Verzeichnis, kein LLM-Call (Templates sind statisch, §17.4).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import main, storage, templates  # noqa: E402


TEMPLATE_MIN = {
    "id": "mini",
    "name": "Mini-Template",
    "version": 1,
    "beschreibung": "Ein Template zum Testen.",
    "typen": ["idee"],
    "variablen": {"db_passwort": "default-passwort"},
    "objekte": [
        {
            "type": "modul",
            "title": "Modul {{projekt}}",
            "beschreibung": "Modul fuer {{projekt}} (slug {{slug}}).",
            "data": {"sprache": "python", "name": "{{name}}"},
            "kinder": [
                {
                    "type": "code",
                    "title": "main.py",
                    "beschreibung": "Einstiegspunkt.",
                    "data": {"code": "# {{projekt}}"},
                    "kinder": [
                        {"type": "test", "title": "test_main.py",
                         "beschreibung": "Test.", "data": {}},
                    ],
                },
                {
                    "type": "attribut",
                    "title": "Umgebungsvariablen",
                    "beschreibung": "Konfiguration.",
                    "data": {"variablen": [
                        {"name": "DB_PASSWORD", "secret": True,
                         "wert": "{{db_passwort}}"},
                        {"name": "UNBEKANNT", "wert": "{{gibt_es_nicht}}"},
                    ]},
                },
            ],
        },
    ],
}


def _schreibe_template(verzeichnis: Path, daten: dict, dateiname: str | None = None):
    verzeichnis.mkdir(parents=True, exist_ok=True)
    pfad = verzeichnis / f"{dateiname or daten['id']}.json"
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return pfad


@pytest.fixture()
def temp_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB", tmp_path / ".ki-dev" / "kanban.db")
    tpl = tmp_path / "templates"
    _schreibe_template(tpl, TEMPLATE_MIN)
    monkeypatch.setenv("KI_TEMPLATES_DIR", str(tpl))
    return tmp_path


@pytest.fixture()
def client(temp_dir):
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def idee(temp_dir):
    return storage.neues_objekt(type_="idee", title="Mein Testprojekt",
                                beschreibung="Testprojekt")


# --------------------------------------------------------- templates_dir/liste

def test_templates_dir_folgt_env_var(temp_dir, monkeypatch):
    monkeypatch.setenv("KI_TEMPLATES_DIR", str(temp_dir / "andere"))
    assert templates.templates_dir() == temp_dir / "andere"


def test_liste_liefert_kurzfassung(temp_dir):
    liste = templates.liste()
    assert len(liste) == 1
    t = liste[0]
    assert t["id"] == "mini"
    assert t["name"] == "Mini-Template"
    assert t["anzahl_objekte"] == 4      # modul + code + test + attribut
    assert t["typen"] == ["idee"]
    # Die Kurzfassung enthält den Baum NICHT (der kommt erst beim Anwenden).
    assert "objekte" not in t


def test_liste_ueberspringt_defekte_datei(temp_dir):
    """Ein kaputtes Template darf die Liste nicht unbrauchbar machen."""
    (temp_dir / "templates" / "kaputt.json").write_text("{nicht json",
                                                        encoding="utf-8")
    liste = templates.liste()
    ids = [t["id"] for t in liste]
    assert ids == ["mini"]


def test_liste_meldet_typfehler(temp_dir):
    _schreibe_template(temp_dir / "templates",
                       {"id": "falsch", "name": "Falsch",
                        "objekte": [{"type": "gibtsnicht", "title": "X"}]})
    assert [t["id"] for t in templates.liste()] == ["mini"]


def test_lade_validiert_baum(temp_dir):
    voll = templates.lade("mini")
    assert voll["anzahl_objekte"] == 4
    assert voll["version"] == 1


def test_lade_unbekannt_wirft(temp_dir):
    with pytest.raises(templates.TemplateNichtGefunden):
        templates.lade("gibt-es-nicht")


@pytest.mark.parametrize("boese", ["../secrets", "a/b", "..", ".", ""])
def test_lade_weist_pfadausbruch_ab(temp_dir, boese):
    with pytest.raises(templates.TemplateNichtGefunden):
        templates.lade(boese)


# --------------------------------------------------------------- GET /api/templates

def test_get_templates(client):
    r = client.get("/api/templates")
    assert r.status_code == 200
    koerper = r.json()
    assert "templates" in koerper
    assert [t["id"] for t in koerper["templates"]] == ["mini"]


# --------------------------------------------- POST /api/templates/apply/{id}

def test_apply_erzeugt_kindbaum(client, idee):
    r = client.post("/api/templates/apply/mini",
                    json={"objekt_id": idee["id"]})
    assert r.status_code == 201
    antwort = r.json()
    assert antwort["template"] == "mini"
    assert antwort["template_name"] == "Mini-Template"
    assert antwort["anzahl_erzeugt"] == 4
    assert antwort["offene_variablen"] == ["gibt_es_nicht"]

    erzeugt = antwort["erzeugt"]
    # Oberste Ebene ist Kind der Idee, der Rest haengt rekursiv darunter.
    assert erzeugt[0]["type"] == "modul"
    assert erzeugt[0]["parent"] == idee["id"]
    assert {o["type"] for o in erzeugt} == {"modul", "code", "test", "attribut"}
    # Neue IDs: keine doppelten, keine Template-Namen als IDs.
    ids = [o["id"] for o in erzeugt]
    assert len(set(ids)) == len(ids)
    assert all(i.startswith(f"{o['type']}-")
               for i, o in zip(ids, erzeugt))


def test_apply_haengt_baum_an_die_idee(client, idee):
    client.post("/api/templates/apply/mini", json={"objekt_id": idee["id"]})
    idee_neu = storage.lade_objekt(idee["id"])
    assert len(idee_neu["children"]) == 1          # nur die oberste Template-Ebene

    erzeugt = storage.alle_objekte()
    modul = next(o for o in erzeugt if o["type"] == "modul")
    assert len(modul["children"]) == 2             # code + attribut
    code = next(o for o in erzeugt if o["type"] == "code")
    assert len(code["children"]) == 1              # test
    test = next(o for o in erzeugt if o["type"] == "test")
    assert test["children"] == []


def test_apply_ersetzt_platzhalter(client, idee):
    r = client.post("/api/templates/apply/mini", json={"objekt_id": idee["id"]})
    erzeugt = r.json()["erzeugt"]
    modul = next(o for o in erzeugt if o["type"] == "modul")
    assert modul["title"] == "Modul Mein Testprojekt"
    assert "{{" not in modul["beschreibung"]
    assert "mein-testprojekt" in modul["beschreibung"]      # {{slug}}
    assert modul["data"]["name"] == "Mein Testprojekt"        # {{name}}
    code = next(o for o in erzeugt if o["type"] == "code")
    assert code["data"]["code"] == "# Mein Testprojekt"


def test_apply_fuellt_template_default_variable(client, idee):
    r = client.post("/api/templates/apply/mini", json={"objekt_id": idee["id"]})
    attribut = next(o for o in r.json()["erzeugt"] if o["type"] == "attribut")
    werte = {v["name"]: v["wert"] for v in attribut["data"]["variablen"]}
    assert werte["DB_PASSWORD"] == "default-passwort"     # Template-Default
    assert werte["UNBEKANNT"] == "{{gibt_es_nicht}}"      # bleibt offen


def test_apply_api_variablen_ueberschreiben_defaults(client, idee):
    r = client.post("/api/templates/apply/mini",
                    json={"objekt_id": idee["id"],
                          "variablen": {"db_passwort": "geheim-x",
                                        "gibt_es_nicht": "doch!"}})
    antwort = r.json()
    assert antwort["offene_variablen"] == []
    attribut = next(o for o in antwort["erzeugt"] if o["type"] == "attribut")
    werte = {v["name"]: v["wert"] for v in attribut["data"]["variablen"]}
    assert werte["DB_PASSWORD"] == "geheim-x"
    assert werte["UNBEKANNT"] == "doch!"


def test_apply_markiert_herkunft(client, idee):
    r = client.post("/api/templates/apply/mini", json={"objekt_id": idee["id"]})
    for o in r.json()["erzeugt"]:
        assert o["data"]["herkunft"] == "template"
        assert o["data"]["template"] == "mini"
        assert o["status"] == "entwurf"


def test_apply_ist_wiederholbar(client, idee):
    """Zweimal anwenden erzeugt zwei getrennte Teilbaeume (eigene IDs)."""
    a = client.post("/api/templates/apply/mini", json={"objekt_id": idee["id"]}).json()
    b = client.post("/api/templates/apply/mini", json={"objekt_id": idee["id"]}).json()
    ids_a = {o["id"] for o in a["erzeugt"]}
    ids_b = {o["id"] for o in b["erzeugt"]}
    assert ids_a.isdisjoint(ids_b)
    assert len(storage.lade_objekt(idee["id"])["children"]) == 2


def test_apply_unbekanntes_template_ist_404(client, idee):
    r = client.post("/api/templates/apply/gibt-es-nicht",
                    json={"objekt_id": idee["id"]})
    assert r.status_code == 404


def test_apply_ungueltige_template_id_ist_404(client, idee):
    """IDs, die die Zeichen-Regel verletzen (Großbuchstaben), liefern 404."""
    r = client.post("/api/templates/apply/OBEN", json={"objekt_id": idee["id"]})
    assert r.status_code == 404


def test_apply_unbekanntes_ziel_ist_404(client):
    r = client.post("/api/templates/apply/mini", json={"objekt_id": "idee-zzzzzz"})
    assert r.status_code == 404


def test_apply_defektes_template_ist_422(client, idee, temp_dir):
    _schreibe_template(temp_dir / "templates",
                       {"id": "kaputt", "name": "Kaputt",
                        "objekte": [{"type": "modul"}]})   # title fehlt
    r = client.post("/api/templates/apply/kaputt",
                    json={"objekt_id": idee["id"]})
    assert r.status_code == 422


def test_apply_ohne_objekt_id_ist_422(client):
    r = client.post("/api/templates/apply/mini", json={})
    assert r.status_code == 422


# ------------------------------------------------ Ausgelieferte Templates (§17)

AUSGELIEFERT = ["rest-api-postgres", "static-website", "n8n-workflow", "wiki-cms"]


@pytest.fixture()
def echte_templates():
    """Die mitgelieferten Templates im echten Projektverzeichnis (§17)."""
    verzeichnis = Path(__file__).resolve().parents[3] / "templates"
    if not verzeichnis.is_dir():
        pytest.skip(f"Template-Verzeichnis fehlt: {verzeichnis}")
    return verzeichnis


@pytest.mark.parametrize("template_id", AUSGELIEFERT)
def test_ausgelieferte_templates_sind_gueltig(echte_templates, monkeypatch,
                                              template_id):
    monkeypatch.setenv("KI_TEMPLATES_DIR", str(echte_templates))
    voll = templates.lade(template_id)
    assert voll["name"]
    assert voll["beschreibung"]
    assert voll["typen"]
    assert voll["anzahl_objekte"] >= 3
    # Jedes Template bringt Docker-Artefakte mit (Compose + .env.example).
    # Titel rekursiv aus dem verschachtelten Baum extrahieren.
    def _alle_titel(vorlagen):
        titel = []
        for v in vorlagen:
            titel.append(v["title"])
            titel.extend(_alle_titel(v.get("kinder") or []))
        return titel
    titel = _alle_titel(voll["objekte"])
    assert "docker-compose.yml" in titel
    assert ".env.example" in titel


@pytest.mark.parametrize("template_id", AUSGELIEFERT)
def test_ausgelieferte_compose_ist_lauffaehig(echte_templates, monkeypatch,
                                              temp_dir, template_id):
    """Nach dem Anwenden muss der Compose-Block valide YAML mit Services sein.

    Die Template-Datei selbst traegt noch `{{slug}}`-Platzhalter (§17.6) — erst
    das Anwenden setzt echte Werte ein. Deshalb wird hier angewendet und dann
    der erzeugte Code-Block geparst.
    """
    monkeypatch.setenv("KI_TEMPLATES_DIR", str(echte_templates))
    idee = storage.neues_objekt(type_="idee", title="Check Projekt")
    antwort = templates.anwenden(template_id, idee["id"])
    compose = next(o for o in antwort["erzeugt"]
                   if o["title"] == "docker-compose.yml")
    assert compose["data"]["sprache"] == "yaml"
    inhalt = compose["data"]["code"]
    # Nach dem Anwenden sind alle Platzhalter ersetzt — sonst waere die YAML
    # strukturell kaputt.
    assert "{{" not in inhalt
    assert "check-projekt" in inhalt
    import yaml
    geparst = yaml.safe_load(inhalt)
    assert isinstance(geparst.get("services"), dict) and geparst["services"]
    # Docker Build Standard (§18.12.2): restart + Log-Rotation + Volumes.
    for dienst in geparst["services"].values():
        assert dienst["restart"] == "unless-stopped"
        assert dienst["logging"]["options"]["max-size"] == "10m"


@pytest.mark.parametrize("template_id", AUSGELIEFERT)
def test_ausgelieferte_templates_haben_healthchecks(echte_templates,
                                                    monkeypatch, temp_dir,
                                                    template_id):
    """Jeder Service des Docker Build Standards traegt einen Healthcheck."""
    monkeypatch.setenv("KI_TEMPLATES_DIR", str(echte_templates))
    idee = storage.neues_objekt(type_="idee", title="Health Projekt")
    antwort = templates.anwenden(template_id, idee["id"])
    compose = next(o for o in antwort["erzeugt"]
                   if o["title"] == "docker-compose.yml")
    import yaml
    geparst = yaml.safe_load(compose["data"]["code"])
    for name, dienst in geparst["services"].items():
        assert "healthcheck" in dienst, f"{name} ohne Healthcheck"
        assert dienst["healthcheck"]["test"]


def test_echte_templates_anwenden_erzeugt_alle_objekte(echte_templates,
                                                       monkeypatch, temp_dir):
    monkeypatch.setenv("KI_TEMPLATES_DIR", str(echte_templates))
    idee = storage.neues_objekt(type_="idee", title="Testwiki")
    for template_id in AUSGELIEFERT:
        antwort = templates.anwenden(template_id, idee["id"])
        assert antwort["anzahl_erzeugt"] == antwort_erwartet(echte_templates,
                                                             template_id)
    # Alle Kinder haengen (direkt oder transitiv) unter der Idee.
    alle = {o["id"]: o for o in storage.alle_objekte()}
    for o in alle.values():
        if o["id"] == idee["id"]:
            continue
        gesehen = set()
        while o.get("parent") and o["id"] not in gesehen:
            gesehen.add(o["id"])
            if o["parent"] == idee["id"]:
                break
            o = alle[o["parent"]]
        assert o["parent"] == idee["id"], f"{o['id']} haengt nicht unter der Idee"


def antwort_erwartet(verzeichnis: Path, template_id: str) -> int:
    """Erwartete Objekt-Zahl eines ausgelieferten Templates (aus der Datei)."""
    daten = json.loads((verzeichnis / f"{template_id}.json").read_text(encoding="utf-8"))

    def zaehle(vorlagen):
        return sum(1 + zaehle(v.get("kinder") or []) for v in vorlagen)

    # Template-Format: "objekte" (Liste) oder "baum" (Dict oder Liste).
    objekte = daten.get("objekte") or daten.get("baum")
    if isinstance(objekte, dict):
        objekte = [objekte]
    return zaehle(objekte or [])
