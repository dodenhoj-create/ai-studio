# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Files-Endpoints: ID-Validierung fuer BEIDE Welten + §19.3 (t_7b194f1e).

Historie:
- frueher: file_storage.objekt_id UUID → kurze KI-IDs ('idee-3d86be')
  loesten einen PG-Cast-Fehler → 500 (Fix t_7da85bc7: 400).
- seit t_7b194f1e (Konzept 14a §12 + Migration 0028): objekt_id ist TEXT,
  KI-Objekt-String-IDs ('idee-cb75c4', 'prozess-b00525') sind ZULAESSIG.
  Zugriffsregeln (§19.3 auf die Projekt-Wurzel):
    Lesen (list/download/view): min_rolle 'viewer'
    Mutieren (upload/delete/analyse/cancel): min_rolle 'editor'
  EAM-UUIDs: Workspace-Existenz-Check (App-Level statt DB-FK).

Der TestClient laeuft ohne DB-Pool: database.workspace_schema_name wird
gepatcht (liefert ein Fake-Schema) und file_storage.* werden je Test
gestubbt, wo ein Pool noetig waere. Der Dev-Fallback-User des
auth_middleware hat die ID 'user'.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import database, file_storage, storage  # noqa: E402

UUID_ID = "550e8400-e29b-41d4-a716-446655440000"
KI_ID = "idee-cb75c4"
FAKE_SCHEMA = "julyve_ws_test"
PROJEKT_OWNER_FREMD = "alice-test-user"  # §19.3-Fremd-Owner
PROJEKT_OWNER_TEST = "user"  # Dev-Fallback-Identität des TestClients


async def _fake_schema(ws_id):
    return FAKE_SCHEMA


class _FakeExistenzPool:
    """Pool-Stummel für die EAM-Existenzprüfung (fetchval)."""

    def __init__(self, vorhanden: bool):
        self._vorhanden = vorhanden

    async def fetchval(self, *args, **kwargs):
        return 1 if self._vorhanden else None


class _FakeMetaPool:
    """Pool-Stummel für get_file_meta (fetchrow -> KI-ID)."""

    async def fetchrow(self, *args, **kwargs):
        return {"objekt_id": KI_ID, "filename": "a.json"}


def _lege_projekt_an(data_dir: Path, projekt_id: str, owner: str,
                     mitglieder=None):
    """projekt.json (§19.3) im gemockten DATA_DIR anlegen."""
    d = data_dir / "projekte" / projekt_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "projekt.json").write_text(json.dumps({
        "id": projekt_id,
        "owner": owner,
        "mitglieder": mitglieder or [],
    }), encoding="utf-8")


def _lege_objekt_an(data_dir: Path, objekt_id: str):
    """Objekt-Baum-Knoten (KI-Welt) im gemockten OBJEKTE_DIR anlegen."""
    d = data_dir / "objekte" / objekt_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "objekt.json").write_text(json.dumps({
        "id": objekt_id,
        "type": "idee",
        "title": "Test-Idee",
        "parent": None,
    }), encoding="utf-8")


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "OBJEKTE_DIR", tmp_path / "objekte")
    monkeypatch.setattr(storage, "INDEX_DB", tmp_path / ".ki-dev" / "index.db")
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(database, "workspace_schema_name", _fake_schema)
    from fastapi.testclient import TestClient
    from backend import main
    with TestClient(main.app) as c:
        yield c


# --------------------------------------------- reine ID-Validierung (Funktion)

class TestValidiereObjektId:

    def test_eam_uuid_gueltig(self):
        from backend.main import _validiere_objekt_id
        assert _validiere_objekt_id(UUID_ID) == UUID_ID

    def test_ki_string_id_gueltig(self):
        from backend.main import _validiere_objekt_id
        for oid in ("idee-cb75c4", "prozess-b00525", "modul-1a2b3c"):
            assert _validiere_objekt_id(oid) == oid, oid

    def test_muell_gibt_400(self):
        from fastapi import HTTPException
        from backend.main import _validiere_objekt_id
        for bad in ("test", "123", "design-xyz", "idee-CB75C4",
                    "idee-cb75c", "idee-cb75c40"):
            with pytest.raises(HTTPException) as exc:
                _validiere_objekt_id(bad)
            assert exc.value.status_code == 400, bad

    def test_leere_id_gibt_400(self):
        from fastapi import HTTPException
        from backend.main import _validiere_objekt_id
        with pytest.raises(HTTPException) as exc:
            _validiere_objekt_id("   ")
        assert exc.value.status_code == 400


# ------------------------------------------------- /api/files/list (Lesen)

class TestFilesList:

    def test_muell_id_gibt_400_nicht_500(self, client):
        """Regression t_7da85bc7: Müll-IDs → 400, nicht 500."""
        r = client.get("/api/files/list", params={"objekt_id": "test"})
        assert r.status_code == 400, r.text
        assert "objekt_id" in r.json()["detail"]

    def test_ki_string_id_liste_200_ohne_berechtigungsdatei(self, client,
                                                            tmp_path):
        """KI-ID ohne projekt.json (Altbestand) → freier Zugriff → 200/leer."""
        _lege_objekt_an(tmp_path, KI_ID)
        r = client.get("/api/files/list",
                       params={"objekt_id": KI_ID, "workspace_id": "ws-x"})
        assert r.status_code == 200, r.text
        assert r.json() == {"files": [], "count": 0}

    def test_eam_uuid_liste_weiter_200(self, client):
        """Regression: EAM-UUID bleibt gültig (Dev: keine Pool-Prüfung)."""
        r = client.get("/api/files/list",
                       params={"objekt_id": UUID_ID, "workspace_id": "ws-x"})
        assert r.status_code == 200, r.text

    def test_fremder_user_sieht_dateien_nicht_403(self, client, tmp_path):
        """§19.3: fremder User (kein Mitglied) → 403 am List-Endpoint."""
        _lege_objekt_an(tmp_path, KI_ID)
        _lege_projekt_an(tmp_path, KI_ID, PROJEKT_OWNER_FREMD)
        r = client.get("/api/files/list",
                       params={"objekt_id": KI_ID, "workspace_id": "ws-x"})
        assert r.status_code == 403, r.text

    def test_owner_sieht_dateien_200(self, client, tmp_path):
        """§19.3: Owner (Dev-User) → 200 am List-Endpoint."""
        _lege_objekt_an(tmp_path, KI_ID)
        _lege_projekt_an(tmp_path, KI_ID, "user")
        r = client.get("/api/files/list",
                       params={"objekt_id": KI_ID, "workspace_id": "ws-x"})
        assert r.status_code == 200, r.text

    def test_eam_uuid_nicht_im_schema_gibt_404(self, client, monkeypatch):
        """EAM-Existenzprüfung: fehlende Node → 404 (statt FK-500 früher)."""
        async def _pool_ohne_node():
            return _FakeExistenzPool(vorhanden=False)
        monkeypatch.setattr(database, "get_pool", _pool_ohne_node)
        r = client.get("/api/files/list",
                       params={"objekt_id": UUID_ID, "workspace_id": "ws-x"})
        assert r.status_code == 404, r.text
        assert "EAM-Objekt" in r.json()["detail"]


# ----------------------------------------------- upload / analyse-batch (Muten)

class TestMutierendeEndpoints:

    def test_upload_ki_string_id_ohne_berechtigungsdatei_200(
            self, client, monkeypatch, tmp_path):
        """KI-ID-Upload (Altbestand, kein projekt.json) → 200."""
        _lege_objekt_an(tmp_path, KI_ID)
        async def fake_upload(*args, **kwargs):
            return {"id": "f1", "filename": "a.json", "analyse_status": "bereit"}
        monkeypatch.setattr(file_storage, "upload_file", fake_upload)
        r = client.post("/api/files/upload",
                        params={"objekt_id": KI_ID, "workspace_id": "ws-x"},
                        files={"file": ("a.json", b"{}", "application/json")})
        assert r.status_code == 200, r.text

    def test_upload_fremder_user_ohne_editor_403(self, client, tmp_path):
        """§19.3: fremder User ohne editor-Rolle → 403, kein Upload."""
        _lege_objekt_an(tmp_path, KI_ID)
        _lege_projekt_an(tmp_path, KI_ID, PROJEKT_OWNER_FREMD)
        r = client.post("/api/files/upload",
                        params={"objekt_id": KI_ID, "workspace_id": "ws-x"},
                        files={"file": ("a.json", b"{}", "application/json")})
        assert r.status_code == 403, r.text

    def test_upload_viewer_nur_lesend_403(self, client, tmp_path):
        """§19.3: viewer-Rolle darf NICHT uploaden (editor nötig)."""
        _lege_objekt_an(tmp_path, KI_ID)
        _lege_projekt_an(tmp_path, KI_ID, "user-alice",
                         mitglieder=[{"user_id": "user", "rolle": "viewer"}])
        r = client.post("/api/files/upload",
                        params={"objekt_id": KI_ID, "workspace_id": "ws-x"},
                        files={"file": ("a.json", b"{}", "application/json")})
        assert r.status_code == 403, r.text

    def test_upload_eam_uuid_weiter_funktionsfaehig(
            self, client, monkeypatch):
        """Regression: EAM-UUID-Upload läuft weiter (Dev: ohne Pool-Prüfung)."""
        async def fake_upload(*args, **kwargs):
            return {"id": "f2", "filename": "n.nsp", "analyse_status": "bereit"}
        monkeypatch.setattr(file_storage, "upload_file", fake_upload)
        r = client.post("/api/files/upload",
                        params={"objekt_id": UUID_ID, "workspace_id": "ws-x"},
                        files={"file": ("n.nsp", b"DATA", "text/plain")})
        assert r.status_code == 200, r.text

    def test_sofort_analysieren_triggert_weiter(
            self, client, monkeypatch, tmp_path):
        """Regression: sofort_analysieren=true → trigger_batch_analyse
        (upload-zip) läuft (Stub zählt Aufrufe)."""
        _lege_objekt_an(tmp_path, KI_ID)
        calls = []

        async def fake_zip(*args, **kwargs):
            return {"total": 1, "uploaded": 1, "skipped": 0, "errors": []}

        async def fake_batch(*args, **kwargs):
            calls.append(args)
            return {"triggered": 1}

        monkeypatch.setattr(file_storage, "upload_zip", fake_zip)
        monkeypatch.setattr(file_storage, "trigger_batch_analyse", fake_batch)
        r = client.post(
            "/api/files/upload-zip",
            params={"objekt_id": KI_ID, "workspace_id": "ws-x",
                    "sofort_analysieren": "true"},
            files={"file": ("p.zip", b"PK\x03\x04", "application/zip")})
        assert r.status_code == 200, r.text
        assert len(calls) == 1

    def test_ohne_sofort_analysieren_wird_nicht_getriggert(
            self, client, monkeypatch, tmp_path):
        """t_7b194f1e-Kernfall: sofort_analysieren=false (Default) → KEIN
        Analyse-Trigger."""
        _lege_objekt_an(tmp_path, KI_ID)
        called = []

        async def fake_zip(*args, **kwargs):
            return {"total": 1, "uploaded": 1, "skipped": 0, "errors": []}

        async def fake_batch(*args, **kwargs):
            called.append(args)
            return {"triggered": 1}

        monkeypatch.setattr(file_storage, "upload_zip", fake_zip)
        monkeypatch.setattr(file_storage, "trigger_batch_analyse", fake_batch)
        r = client.post(
            "/api/files/upload-zip",
            params={"objekt_id": KI_ID, "workspace_id": "ws-x",
                    "sofort_analysieren": "false"},
            files={"file": ("p.zip", b"PK\x03\x04", "application/zip")})
        assert r.status_code == 200, r.text
        assert called == []

    def test_analyse_batch_ki_id_owner_200(self, client, tmp_path,
                                           monkeypatch):
        async def fake_batch(*args, **kwargs):
            return {"triggered": 0}

        _lege_objekt_an(tmp_path, KI_ID)
        _lege_projekt_an(tmp_path, KI_ID, "user")
        monkeypatch.setattr(file_storage, "trigger_batch_analyse", fake_batch)
        r = client.post("/api/files/analyse-batch",
                        params={"workspace_id": "ws-x"},
                        json={"objekt_id": KI_ID})
        assert r.status_code == 200, r.text

    def test_analyse_batch_fremder_user_403(self, client, tmp_path):
        _lege_objekt_an(tmp_path, KI_ID)
        _lege_projekt_an(tmp_path, KI_ID, PROJEKT_OWNER_FREMD)
        r = client.post("/api/files/analyse-batch",
                        params={"workspace_id": "ws-x"},
                        json={"objekt_id": KI_ID})
        assert r.status_code == 403, r.text
