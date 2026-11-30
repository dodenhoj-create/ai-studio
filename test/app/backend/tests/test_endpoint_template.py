# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: generische Endpoint-Tests (Konzept §16.6).

Ergänzt `conftest_template.py` mit dem AVS-Testparcours pro Endpoint:
CRUD, Filter, Pagination, Sortierung und die Edge-Cases 404/422/409.

Konkretes Generat: Der Code-Generator schreibt daraus `tests/test_api.py`
und füllt den Platzhalter-Block (Endpoint + Beispiel-Payload + Felder). Die
generischen Testfunktionen bleiben projektneutral — alles Projekt-
spezifische steht in den Konstanten oben.
"""
from __future__ import annotations

from typing import Optional

import pytest

# -------------------------------------------------------- Platzhalter-Block
# Generator ersetzt je Projekt. DEFAULTS sind lauffähig gegen ein generisches
# CRUD-API (POST erzeugt → id im Response, GET /{id}, PATCH, DELETE).

ENDPOINT = "/api/beispiele"          # Basispfad des CRUD-Endpoints
LIST_KEY = "items"                    # Key im Listen-Response (oder None)
BEISPIEL = {"name": "Testobjekt", "status": "aktiv"}
TITELFELD = "name"                    # Feld für Filter-/Sort-Tests
ID_FELD = "id"                        # Name des Primärschlüssels im Response


# Roh-Template (Platzhalter nicht instanziiert) → alle Tests skippen statt
# auf ein nicht existierendes Backend zu treffen. Der Code-Generator setzt
# ENDPOINT/BEISPIEL real — dann laufen die Tests gegen das generierte Backend.
pytestmark = pytest.mark.skipif(
    ENDPOINT == "/api/beispiele",
    reason="Template-Zustand: Platzhalter nicht vom Generator instanziiert",
)


def _liste(client, params: Optional[dict] = None) -> list[dict]:
    r = client.get(ENDPOINT, params=params or {})
    assert r.status_code == 200, r.text
    data = r.json()
    return data.get(LIST_KEY, data) if LIST_KEY else data


# -------------------------------------------------------- generische Tests

def test_liste_antwortet_200(client):
    """GET-Basis: Liste antwortet 200 und ist eine Liste."""
    assert isinstance(_liste(client), list)


def test_erstellen_lesen(client):
    """POST → 201, Felder im Response; GET /{id} liefert dasselbe Objekt."""
    r = client.post(ENDPOINT, json=BEISPIEL)
    assert r.status_code == 201, r.text
    obj = r.json()
    oid = obj[ID_FELD]
    r2 = client.get(f"{ENDPOINT}/{oid}")
    assert r2.status_code == 200, r2.text
    assert r2.json()[TITELFELD] == BEISPIEL[TITELFELD]
    # Aufräumen, damit Folgetests deterministisch bleiben
    assert client.delete(f"{ENDPOINT}/{oid}").status_code in (200, 204)


def test_aktualisieren(client):
    """PATCH ändert das Titelfeld und ist im GET sichtbar."""
    r = client.post(ENDPOINT, json=BEISPIEL)
    oid = r.json()[ID_FELD]
    neu = {TITELFELD: BEISPIEL[TITELFELD] + "_geaendert"}
    r2 = client.patch(f"{ENDPOINT}/{oid}", json=neu)
    assert r2.status_code == 200, r2.text
    gelesen = client.get(f"{ENDPOINT}/{oid}").json()
    assert gelesen[TITELFELD] == neu[TITELFELD]
    assert client.delete(f"{ENDPOINT}/{oid}").status_code in (200, 204)


def test_loeschen_404(client):
    """DELETE unbekannter ID → 404 (und nicht 500)."""
    r = client.delete(f"{ENDPOINT}/existiert-nicht-9999")
    assert r.status_code == 404, r.text


def test_get_404(client):
    """GET unbekannter ID → 404."""
    assert client.get(f"{ENDPOINT}/existiert-nicht-9999").status_code == 404


def test_validierung_422(client):
    """POST mit ungültigem Payload → 422 oder tollierter 201 + Aufräumen."""
    r = client.post(ENDPOINT, json={"kein_erwartetes_feld": True})
    assert r.status_code in (201, 422), r.text
    if r.status_code == 201:
        client.delete(f"{ENDPOINT}/{r.json()[ID_FELD]}")


def test_filter_nach_titelfeld(client):
    """Filter-Parameter engt die Liste auf Treffer ein (falls unterstützt)."""
    r = client.post(ENDPOINT, json=BEISPIEL)
    oid = r.json()[ID_FELD]
    wert = BEISPIEL[TITELFELD]
    try:
        gefiltert = _liste(client, {TITELFELD: wert})
        assert isinstance(gefiltert, list)
        assert all(e.get(TITELFELD) == wert for e in gefiltert)
    finally:
        client.delete(f"{ENDPOINT}/{oid}")


def test_pagination(client):
    """page/page_size liefern eine (ggf. kürzere) Seite, Request bleibt 200."""
    seite = _liste(client, {"page": 1, "page_size": 1})
    assert isinstance(seite, list)
    assert len(seite) <= 1


def test_sortierung(client):
    """order_by=-feld kehrt die Reihenfolge um bzw. bleibt stabil."""
    auf = [e.get(ID_FELD) for e in _liste(client, {"order_by": TITELFELD})]
    ab = [e.get(ID_FELD) for e in _liste(client, {"order_by": "-" + TITELFELD})]
    if len(auf) > 1 and auf != ab:
        assert auf == list(reversed(ab))
