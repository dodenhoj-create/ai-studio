# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""File-Storage: RE-Upload pro Workspace (Konzept v009 Kapitel 14a, AD-v009-07).

Projektbezogener RE-Upload via DetailPanel-Links-Tab.
Dateien werden als Blobs (SHA-256-Hash) gespeichert,
Metadaten in PG (file_storage-Tabelle), Objekt-Links
als Bindung. Analyse wird NICHT automatisch getriggert
(zwei-Phasen-Modell: Upload → User triggert Analyse).

Security:
- workspace_id aus authentifiziertem User (nicht aus Query-Parameter)
- Path-Sanitisierung (keine ../ Traversal)
- Zip-Slip-Schutz beim Entpacken
- RLS auf file_storage-Tabelle
"""
import hashlib
import logging
import os
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from . import config
from .config import DATA_DIR

log = logging.getLogger(__name__)

# Storage-Root: data/storage/ (pro Workspace-Schema als Unterordner)
STORAGE_ROOT = DATA_DIR / "storage"

# Max Upload-Größe (250 MB pro Datei, Konzept §10.2)
MAX_UPLOAD_BYTES = 250 * 1024 * 1024

# Max ZIP-Entpackung (1 GB unkomprimiert, Zip-Bomb-Schutz)
MAX_ZIP_UNCOMPRESSED = 1024 * 1024 * 1024

# Erlaubte Endungen (Konzept §5 + bestehend + t_7b194f1e: .svg/.html)
# .svg: Signavio-Baum enthaelt Diagramm-SVGs neben den BPMN-JSONs (266 von
#       549 Signavio-Dateien). .html: 1 Export-Deckblatt im Shared-Baum.
ERLAUBTE_ENDUNGEN = {
    ".nsp", ".nsm", ".nsa", ".nsd", ".nsl", ".nsh",  # Natural
    ".accdb", ".mdb",  # MS Access
    ".zip", ".tar", ".tar.gz", ".tgz", ".gz",  # Archive
    ".py", ".js", ".ts", ".nat", ".bas", ".java", ".cs",  # Code
    ".json", ".xml", ".csv", ".txt", ".md",  # Daten
    ".svg", ".html",  # Diagramme/Exporte (t_7b194f1e, Signavio-Baum)
    ".pdf", ".docx", ".doc",  # Spec
    ".sql",  # SQL
    ".png", ".jpg", ".jpeg", ".webp",  # Bilder
    # Natural-Erweiterungen (t_74dea73c, Konzept v010 14a): NSN (Subprogramme),
    # NSC (Copycode), NSS, NS7, NSG (Global Data Areas), NST, SAG (FILEDIR).
    ".nsn", ".nsc", ".nss", ".ns7", ".nsg", ".nst", ".sag",
}

# MIME-Overrides für Endungen, die mimetypes.guess_type nicht kennt.
# Natural-Sourcen sind Text; SAG-FILEDIRs sind binäre Steuerfiles.
MIME_OVERRIDES = {
    ".nsn": "text/plain", ".nsc": "text/plain", ".nss": "text/plain",
    ".ns7": "text/plain", ".nsg": "text/plain", ".nst": "text/plain",
    ".nsp": "text/plain", ".nsm": "text/plain", ".nsa": "text/plain",
    ".nsd": "text/plain", ".nsl": "text/plain", ".nsh": "text/plain",
    ".sag": "application/octet-stream",
}


def _storage_dir(workspace_schema: str) -> Path:
    """Storage-Verzeichnis für ein Workspace-Schema."""
    d = STORAGE_ROOT / workspace_schema / "blobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _blob_path(workspace_schema: str, sha256_hash: str) -> Path:
    """Physischer Pfad für einen Blob (Hash-basiert)."""
    return _storage_dir(workspace_schema) / sha256_hash


def _sanitize_path(path: str) -> str:
    """Path-Sanitisierung: entfernt ../ und absolute Pfade."""
    # Normalisiere und entferne ..
    parts = []
    for part in path.replace("\\", "/").split("/"):
        if part == ".." or part == "":
            continue
        if part == ".":
            continue
        parts.append(part)
    result = "/".join(parts) if parts else "input"
    return result


def _detect_type(filename: str) -> str:
    """Input-Typ aus Dateiname erkennen (Konzept §5)."""
    ext = "." + filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    type_map = {
        ".nsp": "natural_program", ".nsm": "natural_map",
        ".nsa": "natural_adapter", ".nsd": "natural_ddm",
        ".nsl": "natural_data_area", ".nsh": "natural_helproutine",
        ".accdb": "access_db", ".mdb": "access_db",
        ".zip": "archive", ".tar": "archive", ".gz": "archive",
        ".py": "source_code", ".js": "source_code", ".ts": "source_code",
        ".nat": "source_code", ".bas": "source_code",
        ".json": "data", ".xml": "data", ".csv": "data",
        ".svg": "diagramm", ".html": "dokument",  # t_7b194f1e (Signavio-Baum)
        ".pdf": "specification", ".docx": "specification",
        ".sql": "sql", ".md": "specification", ".txt": "specification",
        # Natural-Erweiterungen (t_74dea73c, Konzept v010 14a)
        ".nsn": "natural_subprogram", ".nsc": "natural_copycode",
        ".nss": "natural_subprogram_7", ".ns7": "natural_7",
        ".nsg": "natural_global", ".nst": "natural_text",
        ".sag": "natural_filedir",
    }
    return type_map.get(ext, "unknown")


def _is_signavio_json(content_bytes: bytes) -> bool:
    """JSON-Sniffing: erkennt Signavio-BPMN an Keys (Gemini-Punkt 5)."""
    try:
        import json
        data = json.loads(content_bytes[:4096].decode("utf-8", errors="replace"))
        if isinstance(data, dict):
            keys = set(data.keys())
            # Signavio-spezifische Keys
            signavio_markers = {"resourceId", "stencilset", "properties", "childShapes"}
            return len(keys & signavio_markers) >= 2
    except Exception:
        pass
    return False


async def upload_file(
    workspace_id: str,
    workspace_schema: str,
    objekt_id: str,
    file_content: bytes,
    filename: str,
    virtual_path: str = "input/",
    uploaded_by: str | None = None,
) -> dict:
    """Datei hochladen (Phase A: speichern, nicht analysieren).

    Returns: Metadaten-Dict mit id, filename, sha256_hash, analyse_status, etc.
    """
    from . import database

    # Validierung
    ext = "." + filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in ERLAUBTE_ENDUNGEN:
        raise ValueError(f"Dateityp nicht erlaubt: {ext}")

    if len(file_content) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Datei zu groß: {len(file_content)} > {MAX_UPLOAD_BYTES}")

    # SHA-256 Hash berechnen (Deduplizierung)
    sha256_hash = hashlib.sha256(file_content).hexdigest()

    # Path-Sanitisierung
    virtual_path = _sanitize_path(virtual_path)

    # Blob speichern (nur wenn noch nicht vorhanden — Deduplizierung)
    blob_path = _blob_path(workspace_schema, sha256_hash)
    if not blob_path.exists():
        blob_path.parent.mkdir(parents=True, exist_ok=True)
        blob_path.write_bytes(file_content)

    # Typ-Erkennung
    detected_type = _detect_type(filename)
    if ext == ".json" and _is_signavio_json(file_content):
        detected_type = "signavio_bpmn"

    # MIME-Type
    import mimetypes
    mime_type = MIME_OVERRIDES.get(ext) or \
        mimetypes.guess_type(filename)[0] or "application/octet-stream"

    # Metadaten in PG
    pool = await database.get_pool()
    if pool is None:
        raise RuntimeError("Datenbank-Pool nicht verfügbar")

    storage_key = f"{workspace_id}/blobs/{sha256_hash}"

    # RLS: workspace_id setzen
    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    row = await pool.fetchrow(
        f"""INSERT INTO {workspace_schema}.file_storage
           (workspace_id, objekt_id, storage_key, virtual_path, filename,
            sha256_hash, mime_type, detected_type, size_bytes,
            analyse_status, link_art, uploaded_by)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'bereit', 'source_document', $10)
           ON CONFLICT (workspace_id, objekt_id, virtual_path, filename)
           DO UPDATE SET sha256_hash = $6, size_bytes = $9, mime_type = $7,
                         detected_type = $8, analyse_status = 'bereit',
                         analyse_error = NULL, storage_key = $3
           RETURNING id::text, sha256_hash, analyse_status, size_bytes""",
        str(workspace_id), str(objekt_id), storage_key,
        virtual_path, filename, sha256_hash,
        mime_type, detected_type, len(file_content),
        str(uploaded_by) if uploaded_by else None,
    )

    if row is None:
        raise RuntimeError("INSERT fehlgeschlagen")

    log.info("File uploaded: %s (%d bytes, hash=%s...) -> objekt %s",
             filename, len(file_content), sha256_hash[:12], objekt_id[:8])

    return {
        "id": row["id"],
        "filename": filename,
        "sha256_hash": sha256_hash,
        "virtual_path": virtual_path,
        "detected_type": detected_type,
        "mime_type": mime_type,
        "size_bytes": row["size_bytes"],
        "analyse_status": row["analyse_status"],
        "link_art": "source_document",
    }


async def list_files(
    workspace_id: str,
    workspace_schema: str,
    objekt_id: str,
) -> list[dict]:
    """Dateien für ein EAM-Objekt auflisten (für Links-Tab)."""
    from . import database

    pool = await database.get_pool()
    if pool is None:
        return []

    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    rows = await pool.fetch(
        f"""SELECT id::text, filename, virtual_path, sha256_hash,
                  detected_type, mime_type, size_bytes,
                  analyse_status, analyse_error, link_art,
                  created_at, analysed_at
           FROM {workspace_schema}.file_storage
           WHERE objekt_id = $1
           ORDER BY created_at DESC""",
        str(objekt_id),
    )

    return [
        {
            "id": r["id"],
            "filename": r["filename"],
            "virtual_path": r["virtual_path"],
            "sha256_hash": r["sha256_hash"],
            "detected_type": r["detected_type"],
            "mime_type": r["mime_type"],
            "size_bytes": r["size_bytes"],
            "analyse_status": r["analyse_status"],
            "analyse_error": r["analyse_error"],
            "link_art": r["link_art"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "analysed_at": r["analysed_at"].isoformat() if r["analysed_at"] else None,
        }
        for r in rows
    ]


async def get_file_meta(
    workspace_id: str,
    workspace_schema: str,
    file_id: str,
) -> dict | None:
    """Objekt-Bezug einer Datei (Konzept 14a §12, t_7b194f1e).

    Liefert {objekt_id, filename} oder None. Dient den Endpoints
    als Basis für die §19.3-/EAM-Existenz-Zugriffsprüfung.
    """
    from . import database

    pool = await database.get_pool()
    if pool is None:
        return None

    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    row = await pool.fetchrow(
        f"""SELECT objekt_id, filename
            FROM {workspace_schema}.file_storage
            WHERE id = $1 AND workspace_id = $2""",
        str(file_id), str(workspace_id),
    )
    if row is None:
        return None
    return {"objekt_id": row["objekt_id"], "filename": row["filename"]}


async def download_file(
    workspace_id: str,
    workspace_schema: str,
    file_id: str,
) -> tuple[bytes, str, str] | None:
    """Datei herunterladen. Returns (content, filename, mime_type) oder None."""
    from . import database

    pool = await database.get_pool()
    if pool is None:
        return None

    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    row = await pool.fetchrow(
        f"""SELECT sha256_hash, filename, mime_type
           FROM {workspace_schema}.file_storage
           WHERE id = $1 AND workspace_id = $2""",
        str(file_id), str(workspace_id),
    )

    if row is None:
        return None

    blob_path = _blob_path(workspace_schema, row["sha256_hash"])
    if not blob_path.exists():
        return None

    return (
        blob_path.read_bytes(),
        row["filename"],
        row["mime_type"] or "application/octet-stream",
    )


async def view_file(
    workspace_id: str,
    workspace_schema: str,
    file_id: str,
) -> tuple[str, str] | None:
    """Datei-Inhalt als Text für Source-Code-Viewer (Read-Only).

    Returns (text_content, filename) oder None.
    """
    result = await download_file(workspace_id, workspace_schema, file_id)
    if result is None:
        return None

    content_bytes, filename, _ = result

    # Encoding-Detection (chardet, Konzept §5, Gemini-Punkt 5)
    try:
        import chardet
        detected = chardet.detect(content_bytes)
        encoding = detected.get("encoding", "utf-8") or "utf-8"
    except ImportError:
        encoding = "utf-8"

    try:
        text = content_bytes.decode(encoding, errors="replace")
    except (LookupError, TypeError):
        text = content_bytes.decode("utf-8", errors="replace")

    return text, filename


async def delete_file(
    workspace_id: str,
    workspace_schema: str,
    file_id: str,
) -> bool:
    """Datei löschen. Blob nur löschen wenn kein anderer Eintrag gleichen Hash
    (Deduplizierung, Gemini Implementation Note 1)."""
    from . import database

    pool = await database.get_pool()
    if pool is None:
        return False

    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    # Metadaten holen
    row = await pool.fetchrow(
        f"""SELECT sha256_hash FROM {workspace_schema}.file_storage
           WHERE id = $1 AND workspace_id = $2""",
        str(file_id), str(workspace_id),
    )

    if row is None:
        return False

    sha256_hash = row["sha256_hash"]

    # Eintrag löschen
    await pool.execute(
        f"""DELETE FROM {workspace_schema}.file_storage
         WHERE id = $1 AND workspace_id = $2""",
        str(file_id), str(workspace_id),
    )

    # Prüfen ob anderer Eintrag gleichen Hash referenziert (Deduplizierung)
    count = await pool.fetchval(
        f"""SELECT COUNT(*) FROM {workspace_schema}.file_storage
           WHERE sha256_hash = $1 AND workspace_id = $2""",
        sha256_hash, str(workspace_id),
    )

    if count == 0:
        # Blob physisch löschen
        blob_path = _blob_path(workspace_schema, sha256_hash)
        if blob_path.exists():
            blob_path.unlink()
        log.info("Blob gelöscht: %s", sha256_hash[:12])

    return True


async def upload_zip(
    workspace_id: str,
    workspace_schema: str,
    objekt_id: str,
    zip_content: bytes,
    virtual_path: str = "input/",
    uploaded_by: str | None = None,
) -> dict:
    """ZIP-Datei entpacken und alle Dateien hochladen (Phase A).

    Zip-Slip-Schutz: Pfade im ZIP werden sanitisiert.
    Zip-Bomb-Schutz: Limit auf MAX_ZIP_UNCOMPRESSED.

    Returns: {total, uploaded, skipped, errors}
    """
    import io

    total = 0
    uploaded = 0
    skipped = 0
    errors = []
    total_uncompressed = 0

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_content))
    except zipfile.BadZipFile:
        raise ValueError("Ungültige ZIP-Datei")

    for info in zf.infolist():
        if info.is_dir():
            continue

        total += 1
        total_uncompressed += info.file_size

        # Zip-Bomb-Schutz
        if total_uncompressed > MAX_ZIP_UNCOMPRESSED:
            errors.append(f"Zip-Bomb-Schutz: überschritten {MAX_ZIP_UNCOMPRESSED} bytes")
            break

        # Zip-Slip-Schutz: Pfad sanitieren
        safe_name = _sanitize_path(info.filename)
        if safe_name != info.filename.replace("\\", "/"):
            log.warning("Zip-Slip verhindert: %s -> %s", info.filename, safe_name)

        # Endung prüfen
        ext = "." + safe_name.lower().rsplit(".", 1)[-1] if "." in safe_name else ""
        if ext not in ERLAUBTE_ENDUNGEN:
            skipped += 1
            continue

        # Datei lesen
        try:
            file_content = zf.read(info)
        except Exception as e:
            errors.append(f"Lesefehler {safe_name}: {e}")
            continue

        if len(file_content) > MAX_UPLOAD_BYTES:
            skipped += 1
            continue

        # Virtual path aus ZIP-Struktur
        zip_dir = "/".join(safe_name.split("/")[:-1])
        file_virtual_path = _sanitize_path(f"{virtual_path}/{zip_dir}") if zip_dir else virtual_path

        # Upload
        try:
            await upload_file(
                workspace_id, workspace_schema, objekt_id,
                file_content, safe_name.split("/")[-1],
                file_virtual_path, uploaded_by,
            )
            uploaded += 1
        except Exception as e:
            errors.append(f"Upload {safe_name}: {e}")

    log.info("ZIP entpackt: %d Dateien, %d hochgeladen, %d übersprungen",
             total, uploaded, skipped)

    return {
        "total": total,
        "uploaded": uploaded,
        "skipped": skipped,
        "errors": errors,
    }


async def trigger_analyse(
    workspace_id: str,
    workspace_schema: str,
    file_id: str,
) -> bool:
    """Analyse für eine Datei triggern (Phase B: User-getriggert).

    Setzt analyse_status auf 'queued' — der eigentliche Sidecar-Job
    wird vom import_handler asynchron ausgeführt.
    """
    from . import database

    pool = await database.get_pool()
    if pool is None:
        return False

    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    result = await pool.execute(
        f"""UPDATE {workspace_schema}.file_storage
           SET analyse_status = 'queued', analyse_error = NULL
           WHERE id = $1 AND workspace_id = $2
           AND analyse_status IN ('bereit', 'fehler', 'abgebrochen')""",
        str(file_id), str(workspace_id),
    )

    # 'UPDATE 1' bedeutet 1 Zeile aktualisiert
    success = "1" in result
    if success:
        log.info("Analyse getriggert für file %s", file_id[:8])
    return success


async def trigger_batch_analyse(
    workspace_id: str,
    workspace_schema: str,
    objekt_id: str,
    file_types: list[str] | None = None,
) -> dict:
    """Batch-Analyse für alle Dateien eines Objekts triggern.

    file_types: optionaler Filter (z.B. [".nsp", ".nsm"])
    """
    from . import database

    pool = await database.get_pool()
    if pool is None:
        return {"triggered": 0}

    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    if file_types:
        # Nach Endung filtern
        rows = await pool.fetch(
            f"""SELECT id::text FROM {workspace_schema}.file_storage
               WHERE objekt_id = $1 AND workspace_id = $2
               AND analyse_status = 'bereit'""",
            str(objekt_id), str(workspace_id),
        )
        # Filter im Python (filename-basiert)
        triggered = 0
        for r in rows:
            meta = await pool.fetchrow(
                f"SELECT filename FROM {workspace_schema}.file_storage WHERE id = $1",
                r["id"])
            if meta:
                ext = "." + meta["filename"].lower().rsplit(".", 1)[-1]
                if ext in file_types:
                    await trigger_analyse(workspace_id, workspace_schema, r["id"])
                    triggered += 1
    else:
        result = await pool.execute(
            f"""UPDATE {workspace_schema}.file_storage
               SET analyse_status = 'queued', analyse_error = NULL
               WHERE objekt_id = $1 AND workspace_id = $2
               AND analyse_status = 'bereit'""",
            str(objekt_id), str(workspace_id),
        )
        # Count aus result extrahieren
        triggered = int(result.split()[-1]) if "UPDATE" in result else 0

    log.info("Batch-Analyse: %d Dateien getriggert für objekt %s",
             triggered, objekt_id[:8])
    return {"triggered": triggered}


async def cancel_analyse(
    workspace_id: str,
    workspace_schema: str,
    file_id: str,
) -> bool:
    """Laufende Analyse abbrechen (Konzept §10.4)."""
    from . import database

    pool = await database.get_pool()
    if pool is None:
        return False

    await pool.execute(
        f"SET LOCAL app.current_workspace_id = '{workspace_id}'")
    await pool.execute(
        f"SET LOCAL search_path TO {workspace_schema}, public")

    result = await pool.execute(
        f"""UPDATE {workspace_schema}.file_storage
           SET analyse_status = 'abgebrochen'
           WHERE id = $1 AND workspace_id = $2
           AND analyse_status IN ('queued', 'verarbeitung')""",
        str(file_id), str(workspace_id),
    )

    return "1" in result
