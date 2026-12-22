# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Phase 7: §19.3-IDOR-Security-Tests — automatisierte Zugriffskontrolle.

Argon-Review-Anforderung: "User A darf nicht User B's Objekte lesen.
Automatisierter Test."

Abgedeckte Szenarien:
- User-Isolation: fremde Objekte/Projekte → 403/404 (GET/PATCH/DELETE/Chat/
  Verfeinern/Versionen/Rollback/Code/Links/Historie/Tokens)
- Kanban-IDOR: fremde Tasks unsichtbar/unveränderbar/unalöschbar,
  Board-Übersicht filtert fremde Projekte
- Chat-IDOR: fremder Objekt-Chat nicht lesbar
- Snapshot-IDOR: fremde Snapshots nicht lesbar/rollbar (Phase 6 §14)
- Projekt-Mitglieder: viewer liest aber schreibt nicht, editor schreibt
  aber löscht nicht, admin löscht; nach Entfernen wieder geschlossen

Hermatik: tmp-Storage, gemockter Mail-Versand, kein echter LLM (verfeinern
fake über generator.chat_json), Queue aus (conftest). Läuft identisch mit
PG_ENABLED=True (storage.hat_zugriff/_lade_projekt lesen Projekt-JSON-Dateien
und sind in beiden Spuren identisch; Kanban-Spur ist Backend-getestet).
"""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import storage  # noqa: E402
from tests.helpers.idor import (  # noqa: E402
    _erwartung_fremd,
    _erstelle_task,
    _h,
    _llm_fuer_verfeinern,
    idor,
    idor_env,
)

pytestmark = pytest.mark.usefixtures("idor_env")

# =================================================================
# User-Isolation: Root-Projekt + Kind-Objekt
# =================================================================


def test_b_kann_projekt_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_projekt} als B → 403 (Argon: Kernszenario)."""
    r = idor["client"].get(f"/api/objekte/{idor['projekt']['id']}",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_objekt_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt} als B → 403/404."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_objekt_von_a_nicht_aendern(idor):
    """PATCH /api/objekte/{A_objekt} als B → 403 (editor nötig)."""
    r = idor["client"].patch(f"/api/objekte/{idor['objekt']['id']}",
                             json={"title": "Umgenannt"},
                             headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_objekt_von_a_nicht_loeschen(idor):
    """DELETE /api/objekte/{A_objekt} als B → 403 (admin nötig)."""
    r = idor["client"].delete(f"/api/objekte/{idor['objekt']['id']}",
                              headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_objekt_von_a_nicht_verfeinern(idor, monkeypatch):
    """POST /api/objekte/{A_objekt}/verfeinern als B → 403.

    Der LLM-Fake ist bewusst NICHT aktiv beim Request — die Prüfung muss
    VOR jedem KI-Call greifen. Danach: A verfeinert denselben Objekt-Typ
    erfolgreich (Positive-Kontrolle, echter Fake aktiv).
    """
    client = idor["client"]
    oid = idor["objekt"]["id"]
    r = client.post(f"/api/objekte/{oid}/verfeinern", json={},
                    headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)
    # Positive-Kontrolle: A selbst kann (mit Fake-KI) verfeinern
    _llm_fuer_verfeinern(monkeypatch)
    r_a = client.post(f"/api/objekte/{oid}/verfeinern", json={},
                      headers=_h(idor["user_a"]["token"]))
    assert r_a.status_code in (200, 201), f"A sollte verfeinern können: {r_a.text}"


def test_b_kanna_objekt_chat_von_a_nicht_lesen(idor):
    """Chat-IDOR: GET /api/objekte/{A_objekt}/chat als B → 403."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}/chat",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_chat_von_a_nicht_schreiben(idor):
    """POST /api/objekte/{A_objekt}/chat als B → 403 (Chat schreibt JSONL)."""
    r = idor["client"].post(f"/api/objekte/{idor['objekt']['id']}/chat",
                            json={"text": "Fremde Frage"},
                            headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_historie_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt}/historie als B → 403."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}/historie",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_tokens_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt}/tokens als B → 403 (leaked Objektgröße)."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}/tokens",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_code_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt}/code als B → 403."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}/code",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_code_von_a_nicht_schreiben(idor):
    """PUT /api/objekte/{A_objekt}/code als B → 403."""
    r = idor["client"].put(f"/api/objekte/{idor['objekt']['id']}/code",
                           json={"code": "print('b')"},
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_links_von_a_nicht_lesen_und_schreiben(idor):
    """GET + POST /api/objekte/{A_objekt}/links als B → 403."""
    oid = idor["objekt"]["id"]
    r = idor["client"].get(f"/api/objekte/{oid}/links",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)
    # POST: ziel_id ist A's Projekt (existiert) → Prüfung muss oid fangen
    r2 = idor["client"].post(f"/api/objekte/{oid}/links", json={
        "ziel_id": idor["projekt"]["id"]},
        headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r2)


def test_b_kann_fork_von_a_nicht_erstellen(idor):
    """POST /api/objekte/{A_objekt}/fork als B → 403."""
    r = idor["client"].post(f"/api/objekte/{idor['objekt']['id']}/fork",
                            json={"name": "B-Fork"},
                            headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_varianten_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt}/varianten als B → 403."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}/varianten",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_vergleiche_mit_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt}/vergleiche/{A2} als B → 403."""
    oid = idor["objekt"]["id"]
    r = idor["client"].get(
        f"/api/objekte/{oid}/vergleiche/{idor['projekt']['id']}",
        headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


# =================================================================
# Snapshot-IDOR (Phase 6 §14)
# =================================================================


def test_b_kann_snapshots_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt}/versionen als B → 403 (SNAPSHOT-IDOR)."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}/versionen",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_snapshot_von_a_nicht_wiederherstellen(idor):
    """POST .../versionen/{vid}/rollback als B → 403 (SNAPSHOT-RESTORE-IDOR)."""
    client = idor["client"]
    oid = idor["objekt"]["id"]
    # Snapshot von A erzeugen (direkt über die Bibliothek — Endpoint-seitig
    # entsteht er nur im Zuge echter Aktionen)
    from backend import versionierung
    projekt = idor["projekt"]["id"]
    meta = versionierung.snapshot_speichern(projekt, "verfeinern",
                                            ausloeser_oid=oid)
    vid = meta["id"]
    r = client.post(f"/api/objekte/{oid}/versionen/{vid}/rollback", json={},
                    headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


# =================================================================
# Kanban-IDOR
# =================================================================


def test_b_sieht_task_von_a_nicht_im_board(idor):
    """GET /api/projekte/{A_pid}/kanban als B → 403; Board-Übersicht filtert."""
    client = idor["client"]
    pid = idor["projekt"]["id"]
    _erstelle_task(client, idor["user_a"]["token"], pid, "A's Task")

    # Direkter Board-Zugriff: 403
    r = client.get(f"/api/projekte/{pid}/kanban",
                   headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)

    # Globale Übersicht: B sieht A's Task nicht
    r2 = client.get("/api/kanban", headers=_h(idor["user_b"]["token"]))
    assert r2.status_code == 200
    ids = {t["id"] for t in r2.json()}
    task_ids_a = {t["id"] for t in
                  client.get(f"/api/projekte/{pid}/kanban",
                             headers=_h(idor["user_a"]["token"])).json()}
    assert task_ids_a, "Setup-Fehler: A sollte Tasks haben"
    assert ids.isdisjoint(task_ids_a), "IDOR: B sieht fremde Kanban-Tasks!"


def test_b_kann_task_von_a_nicht_aendern(idor):
    """PATCH /api/kanban/{A_task} als B → 403."""
    client = idor["client"]
    pid = idor["projekt"]["id"]
    task = _erstelle_task(client, idor["user_a"]["token"], pid)
    r = client.patch(f"/api/kanban/{task['id']}", json={"status": "done"},
                     headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)
    # Unverändert beweisen: A liest den Task, Status noch 'todo'
    t = client.get(f"/api/projekte/{pid}/kanban",
                   headers=_h(idor["user_a"]["token"])).json()
    assert any(x["status"] == "todo" for x in t if x["id"] == task["id"])


def test_b_kann_task_von_a_nicht_loeschen(idor):
    """DELETE /api/kanban/{A_task} als B → 403; Task bleibt für A."""
    client = idor["client"]
    pid = idor["projekt"]["id"]
    task = _erstelle_task(client, idor["user_a"]["token"], pid)
    r = client.delete(f"/api/kanban/{task['id']}",
                      headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)
    # Existiert weiterhin für A
    r_a = client.get(f"/api/projekte/{pid}/kanban",
                     headers=_h(idor["user_a"]["token"]))
    assert any(t["id"] == task["id"] for t in r_a.json())


def test_b_kann_keine_tasks_in_a_projekt_anlegen(idor):
    """POST /api/projekte/{pid}/kanban als B → 403 (editor nötig)."""
    r = idor["client"].post(
        f"/api/projekte/{idor['projekt']['id']}/kanban",
        json={"titel": "Infiltrierter Task"},
        headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_objekt_tasks_von_a_nicht_lesen(idor):
    """GET /api/objekte/{A_objekt}/kanban als B → 403."""
    r = idor["client"].get(f"/api/objekte/{idor['objekt']['id']}/kanban",
                           headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


# =================================================================
# Projekt-Kontext/Chat
# =================================================================


def test_b_kann_projekt_kontext_von_a_nicht_lesen(idor):
    """GET /api/projekte/{A_pid}/kontext als B → 403."""
    r = idor["client"].get(
        f"/api/projekte/{idor['projekt']['id']}/kontext",
        headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_projekt_mitglieder_von_a_nicht_lesen(idor):
    """GET /api/projekte/{A_pid}/mitglieder als B → 403."""
    r = idor["client"].get(
        f"/api/projekte/{idor['projekt']['id']}/mitglieder",
        headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


# =================================================================
# KI-Aktionen (destruktiv → editor nötig)
# =================================================================


def test_b_kann_generieren_an_a_nicht_starten(idor):
    """POST /api/objekte/{A_objekt}/generieren als B → 403 (vor LLM/Queue)."""
    r = idor["client"].post(f"/api/objekte/{idor['objekt']['id']}/generieren",
                            json={}, headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


def test_b_kann_version_rollback_an_a_nicht_starten(idor):
    """Rollback-Schreibseite: fremdes Objekt → 403 statt fremds Daten zerstören."""
    r = idor["client"].post(
        f"/api/objekte/{idor['objekt']['id']}/versionen/irgendwas/rollback",
        json={}, headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


# =================================================================
# Positive Kontrollen: Owner sieht alles (keine Over-Blocking-Regression)
# =================================================================


def test_a_sieht_alles_selbst(idor, monkeypatch):
    """Owner-Positive: GET-Objekt, Chat, Historie, Versionen, Board — 200."""
    client = idor["client"]
    tok = idor["user_a"]["token"]
    pid, oid = idor["projekt"]["id"], idor["objekt"]["id"]
    assert client.get(f"/api/objekte/{oid}", headers=_h(tok)).status_code == 200
    assert client.get(f"/api/objekte/{oid}/chat", headers=_h(tok)).status_code == 200
    assert client.get(f"/api/objekte/{oid}/historie", headers=_h(tok)).status_code == 200
    assert client.get(f"/api/objekte/{oid}/versionen", headers=_h(tok)).status_code == 200
    assert client.get(f"/api/projekte/{pid}/kanban", headers=_h(tok)).status_code == 200
    assert client.get(f"/api/projekte/{pid}/kontext", headers=_h(tok)).status_code == 200
    assert client.get("/api/kanban", headers=_h(tok)).status_code == 200
    assert client.get(f"/api/objekte/{oid}/tokens", headers=_h(tok)).status_code == 200


# =================================================================
# Projekt-Mitglieder-Rollen
# =================================================================


def _einladen(client, tok_a, pid, user_id, rolle):
    r = client.post(f"/api/projekte/{pid}/mitglied",
                    json={"user_id": user_id, "rolle": rolle},
                    headers=_h(tok_a))
    assert r.status_code == 201, r.text


def test_viewer_liest_aber_schreibt_nicht(idor):
    """B als viewer: KANN lesen (200), NICHT schreiben (403) — §19.3."""
    client = idor["client"]
    pid = idor["projekt"]["id"]
    oid = idor["objekt"]["id"]
    _einladen(client, idor["user_a"]["token"], pid,
              idor["user_b"]["user"]["id"], "viewer")
    # Lesen
    for url in (f"/api/objekte/{oid}", f"/api/objekte/{pid}/kanban"):
        r = client.get(url, headers=_h(idor["user_b"]["token"]))
        assert r.status_code == 200, f"viewer sollte lesen können: {r.status_code}"
    # Schreiben
    r = client.patch(f"/api/objekte/{oid}", json={"title": "x"},
                     headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 403
    r = client.post(f"/api/projekte/{pid}/kanban", json={"titel": "x"},
                    headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 403


def test_editor_schreibt_aber_loescht_nicht(idor):
    """B als editor: schreibt (200), löscht nicht (403) — §19.3."""
    client = idor["client"]
    pid = idor["projekt"]["id"]
    oid = idor["objekt"]["id"]
    _einladen(client, idor["user_a"]["token"], pid,
              idor["user_b"]["user"]["id"], "editor")
    r = client.patch(f"/api/objekte/{oid}", json={"title": "Editor-Titel"},
                     headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 200, r.text
    # Task anlegen: editor darf
    r = client.post(f"/api/projekte/{pid}/kanban", json={"titel": "E-Task"},
                    headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 201, r.text
    # Löschen: editor darf NICHT
    r = client.delete(f"/api/objekte/{oid}",
                      headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 403
    # Task löschen auch nicht (admin nötig)
    task_id = next(t["id"] for t in client.get(
        f"/api/projekte/{pid}/kanban",
        headers=_h(idor["user_a"]["token"])).json() if t["titel"] == "E-Task")
    r = client.delete(f"/api/kanban/{task_id}",
                      headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 403


def test_admin_laescht_aber_owner_kram_bleibt_geschuetzt(idor):
    """B als admin: kann löschen, aber Owner-Position bleibt bei A."""
    client = idor["client"]
    pid = idor["projekt"]["id"]
    oid = idor["objekt"]["id"]
    _einladen(client, idor["user_a"]["token"], pid,
              idor["user_b"]["user"]["id"], "admin")
    # admin darf löschen (Objekt)
    r = client.delete(f"/api/objekte/{oid}",
                      headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 200, r.text
    # Mitgliederliste zeigt A weiter als Owner
    ml = client.get(f"/api/projekte/{pid}/mitglieder",
                    headers=_h(idor["user_a"]["token"])).json()["mitglieder"]
    owner = next((m for m in ml if m["owner"]), None)
    assert owner and owner["user_id"] == idor["user_a"]["user"]["id"]
    # admin-B kann sich nicht selbst entfernen? Doch, darf — aber Owner
    # verwalten: admin-B darf NICHT A (Owner) entfernen → 403/422
    r = client.delete(f"/api/projekte/{pid}/mitglied/{idor['user_a']['user']['id']}",
                      headers=_h(idor["user_b"]["token"]))
    assert r.status_code in (403, 422)


def test_nach_entfernen_ist_zugriff_weg(idor):
    """B wird entfernt → sofort wieder 403 auf allem (Kanban inklusive)."""
    client = idor["client"]
    pid = idor["projekt"]["id"]
    oid = idor["objekt"]["id"]
    b_id = idor["user_b"]["user"]["id"]
    _einladen(client, idor["user_a"]["token"], pid, b_id, "editor")
    assert client.get(f"/api/objekte/{oid}",
                      headers=_h(idor["user_b"]["token"])).status_code == 200
    # Entfernen
    r = client.delete(f"/api/projekte/{pid}/mitglied/{b_id}",
                      headers=_h(idor["user_a"]["token"]))
    assert r.status_code == 200, r.text
    # Wieder 403
    r = client.get(f"/api/objekte/{oid}", headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)
    r = client.get(f"/api/projekte/{pid}/kanban",
                   headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)


# =================================================================
# PG_ENABLED=True (Gradual-Migration-Vertrag, Phase 2.6-Konvention)
# =================================================================


def test_idor_laeuft_mit_pg_flag_aktiv(idor, monkeypatch):
    """Phase-2-Vertrag: mit PG_ENABLED=True funktionieren die IDOR-Prüfungen.

    storage.kanban_* dispatcht bei PG_ENABLED=True auf die _pg_*-Coroutinen;
    ist PostgreSQL nicht erreichbar, wirft _pg_laeuft _PGNichtVerfuegbar ->
    sauberer SQLite-Fallback. Die Berechtigungsprüfung (projekt.json +
    hat_zugriff) ist spurenunabhängig eine Datei-Prüfung. Beweis: Flag an ->
    IDOR bleibt wirksam, Owner bleibt handlungsfähig.
    """
    from backend import config

    monkeypatch.setattr(config, "PG_ENABLED", True)
    client = idor["client"]
    pid = idor["projekt"]["id"]
    task = _erstelle_task(client, idor["user_a"]["token"], pid, "PG-Task")
    r = client.patch(f"/api/kanban/{task['id']}", json={"status": "done"},
                     headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)
    r = client.get(f"/api/projekte/{pid}/kanban",
                   headers=_h(idor["user_b"]["token"]))
    _erwartung_fremd(r)
    r = client.get("/api/kanban", headers=_h(idor["user_b"]["token"]))
    assert r.status_code == 200
    ids = {t["id"] for t in r.json()}
    assert task["id"] not in ids
    r = client.get(f"/api/projekte/{pid}/kanban",
                   headers=_h(idor["user_a"]["token"]))
    assert r.status_code == 200
    assert any(t["id"] == task["id"] for t in r.json())
    assert client.get(f"/api/objekte/{idor['objekt']['id']}",
                      headers=_h(idor["user_a"]["token"])).status_code == 200


# =================================================================
# Dev-Modus (Altbestand): keine Berechtigungsdatei → offen (Kompatibilität)
# =================================================================


def test_altbestand_ohne_berechtigungsdatei_bleibt_offen(idor_env, monkeypatch):
    """Projekt OHNE projekt.json (Altbestand) bleibt für alle offen —
    Absicherung der Kompatibilitätsregel aus _pruefe_zugriff."""
    from backend.main import app
    from backend import auth, storage

    monkeypatch.setattr(auth, "USERS_FILE", idor_env / "u2.json")
    monkeypatch.setattr(storage, "DATA_DIR", idor_env / "alt")
    monkeypatch.setattr(storage, "OBJEKTE_DIR", idor_env / "alt" / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB",
                        idor_env / "alt" / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "KANBAN_DB",
                        idor_env / "alt" / ".ki-dev" / "kanban.db")
    client = TestClient(app)
    # Storage direkt: Altbestand-Objekt OHNE Berechtigungsdatei.
    # (t_f793e903: seit dem Wurzel-Create-Fix legt JEDES parentless Objekt
    # eine projekt.json mit owner an — Altbestand wird simuliert, indem die
    # beim Create angelegte Datei entfernt wird, genau wie beim historischen
    # Bestand vor §19.3.)
    obj = storage.neues_objekt("konzept", "Legacy", user=None)
    (idor_env / "alt" / "projekte" / obj["id"] / "projekt.json").unlink()
    # projekt.json existiert nicht
    assert not (idor_env / "alt" / "projekte" / obj["id"] / "projekt.json").is_file()
    # Ohne Auth-Header (Dev-Modus, keine User) = offen
    r = client.get(f"/api/objekte/{obj['id']}")
    assert r.status_code == 200, r.text