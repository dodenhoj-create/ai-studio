# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""GET /api/konzept-datei: Zugriffsschutz + kein Konzept-Datei-Hook mehr.

Datenleck-Fix (t_89798582): objekt_id ist Pflicht, Zugriff aufs Objekt
(viewer) nötig, und `pfad` muss in data.source_files DIESES Objekts stehen.
Außerdem schreibt die Verfeinerungs-Pipeline (neues_objekt/update_objekt)
nicht mehr in das Konzept-Verzeichnis.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config  # noqa: E402
from tests.helpers.idor import _h, _objekt_anlegen, idor, idor_env  # noqa: E402,F401

pytestmark = pytest.mark.usefixtures("idor_env")

PFAD = "v009/geheim.md"
GEHEIM = "# Interne Preise\nnicht fuer jeden\n"


@pytest.fixture()
def konzept_dir(tmp_path, monkeypatch):
    d = tmp_path / "konzept_mount"
    (d / "v009").mkdir(parents=True)
    (d / "v009" / "geheim.md").write_text(GEHEIM, encoding="utf-8")
    (d / "v009" / "andere.md").write_text("# andere\n", encoding="utf-8")
    monkeypatch.setattr(config, "KI_KONZEPT_DIR", str(d))
    return d


def _konzept_mit_quelldatei(idor):
    c, tok = idor["client"], idor["user_a"]["token"]
    r = c.post("/api/objekte", json={
        "type": "konzept", "title": "Mit Quelle",
        "parent": idor["projekt"]["id"],
        "data": {"source_files": [PFAD]}}, headers=_h(tok))
    assert r.status_code == 201, r.text
    return r.json()


def test_ohne_objekt_id_422(idor, konzept_dir):
    r = idor["client"].get("/api/konzept-datei", params={"pfad": PFAD},
                           headers=_h(idor["user_a"]["token"]))
    assert r.status_code == 422


def test_owner_mit_source_files_200(idor, konzept_dir):
    k = _konzept_mit_quelldatei(idor)
    r = idor["client"].get("/api/konzept-datei",
                           params={"pfad": PFAD, "objekt_id": k["id"]},
                           headers=_h(idor["user_a"]["token"]))
    assert r.status_code == 200, r.text
    assert r.text == GEHEIM


def test_pfad_nicht_in_source_files_404(idor, konzept_dir):
    k = _konzept_mit_quelldatei(idor)
    r = idor["client"].get("/api/konzept-datei",
                           params={"pfad": "v009/andere.md",
                                   "objekt_id": k["id"]},
                           headers=_h(idor["user_a"]["token"]))
    assert r.status_code == 404


def test_fremder_user_403_oder_404(idor, konzept_dir):
    k = _konzept_mit_quelldatei(idor)
    r = idor["client"].get("/api/konzept-datei",
                           params={"pfad": PFAD, "objekt_id": k["id"]},
                           headers=_h(idor["user_b"]["token"]))
    assert r.status_code in (403, 404)
    assert GEHEIM not in r.text


def test_unbekanntes_objekt_404(idor, konzept_dir):
    r = idor["client"].get("/api/konzept-datei",
                           params={"pfad": PFAD, "objekt_id": "gibtsnicht"},
                           headers=_h(idor["user_a"]["token"]))
    assert r.status_code == 404


def test_path_traversal_bleibt_abgelehnt(idor, konzept_dir):
    c, tok = idor["client"], idor["user_a"]["token"]
    r = c.post("/api/objekte", json={
        "type": "konzept", "title": "Traversal",
        "parent": idor["projekt"]["id"],
        "data": {"source_files": ["../secret.md"]}}, headers=_h(tok))
    assert r.status_code == 201, r.text
    (konzept_dir.parent / "secret.md").write_text("x", encoding="utf-8")
    r = c.get("/api/konzept-datei",
              params={"pfad": "../secret.md", "objekt_id": r.json()["id"]},
              headers=_h(tok))
    assert r.status_code == 404


def test_kein_konzept_datei_hook(idor, konzept_dir):
    """Anlegen + Bearbeiten eines Konzepts schreibt NICHTS ins Konzept-Verzeichnis."""
    c, tok = idor["client"], idor["user_a"]["token"]
    vorher = sorted(p.relative_to(konzept_dir).as_posix()
                    for p in konzept_dir.rglob("*"))
    r = c.post("/api/objekte", json={
        "type": "konzept", "title": "Hook Test Konzept",
        "parent": idor["projekt"]["id"], "beschreibung": "a"},
        headers=_h(tok))
    assert r.status_code == 201, r.text
    k = r.json()
    assert not (k.get("data") or {}).get("source_files")
    r = c.patch(f"/api/objekte/{k['id']}",
                json={"beschreibung": "b", "data": {"renderung_full": "# x"}},
                headers=_h(tok))
    assert r.status_code == 200, r.text
    nachher = sorted(p.relative_to(konzept_dir).as_posix()
                     for p in konzept_dir.rglob("*"))
    assert vorher == nachher
