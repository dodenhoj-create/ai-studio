# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""GET /api/files/list: UUID-Validierung statt 500 bei Nicht-UUID-IDs.

file_storage.objekt_id ist UUID NOT NULL — kurze IDs wie 'idee-3d86be'
lösten früher einen PostgreSQL-Cast-Fehler → HTTP 500 aus.
Fix (t_7da85bc7): _validate_objekt_id_uuid gibt 400 zurück.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import storage  # noqa: E402


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as c:
        yield c


# ---------------------------------------------------------- /api/files/list

class TestFilesListUuidValidation:

    def test_nicht_uuid_id_gibt_400_nicht_500(self, client):
        """idee-3d86be → 400 mit klarer Fehlermeldung, nicht 500."""
        r = client.get("/api/files/list", params={"objekt_id": "idee-3d86be"})
        assert r.status_code == 400, f"Erwartet 400, erhalten {r.status_code}: {r.text}"
        assert "UUID" in r.json()["detail"]

    def test_gueltige_uuid_gibt_nicht_500(self, client):
        """Gültige UUID → 200 (leere Liste, kein DB-Pool) oder 404/400, nicht 500."""
        r = client.get("/api/files/list",
                       params={"objekt_id": "550e8400-e29b-41d4-a716-446655440000"})
        assert r.status_code != 500, f"500 bei gültiger UUID: {r.text}"
        # Ohne DB-Pool/Workspace → 400 "Kein aktiver Workspace" oder 404 oder 200
        assert r.status_code in (200, 400, 404), f"Unerwartet {r.status_code}: {r.text}"

    def test_leere_objekt_id_gibt_422(self, client):
        """FastAPI Query(...)=required → 422 bei fehlendem Parameter."""
        r = client.get("/api/files/list")
        assert r.status_code == 422

    def test_andere_nicht_uuid_ids_auch_400(self, client):
        """Auch andere kurze IDs wie 'entwurf-abc123' → 400."""
        for bad_id in ["entwurf-abc123", "design-xyz", "test", "123"]:
            r = client.get("/api/files/list", params={"objekt_id": bad_id})
            assert r.status_code == 400, (
                f"Erwartet 400 für '{bad_id}', erhalten {r.status_code}: {r.text}")


# -------------------------------------------------------- /api/files/upload

class TestFilesUploadUuidValidation:

    def test_upload_nicht_uuid_id_gibt_400(self, client):
        """Upload mit idee-3d86be → 400, nicht 500."""
        r = client.post("/api/files/upload",
                        params={"objekt_id": "idee-3d86be"},
                        files={"file": ("test.txt", b"hello", "text/plain")})
        assert r.status_code == 400, f"Erwartet 400, erhalten {r.status_code}: {r.text}"
        assert "UUID" in r.json()["detail"]


# -------------------------------------------------- /api/files/analyse-batch

class TestFilesAnalyseBatchUuidValidation:

    def test_batch_analyse_nicht_uuid_id_gibt_400(self, client):
        """Batch-Analyse mit idee-3d86be → 400, nicht 500."""
        r = client.post("/api/files/analyse-batch",
                        json={"objekt_id": "idee-3d86be"})
        assert r.status_code == 400, f"Erwartet 400, erhalten {r.status_code}: {r.text}"
        assert "UUID" in r.json()["detail"]
