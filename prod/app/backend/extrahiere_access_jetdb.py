# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Access reverse-engineering via the jetdb CLI (PRIMARY path, §18.12).

jetdb (https://.../jetdb, Rust) parses .accdb/.mdb files directly -- it needs
no MS Access and no Windows, so it runs inside the Linux aistudio-test
container at /app/data/tools/jetdb/jetdb. This module is the DEFAULT
extraction backend; `extrahiere_access_com.py` (win32com) remains the
FALLBACK for Windows hosts / exotic cases jetdb cannot handle.

Return format mirrors extrahiere_access_com.extrahiere_com_objekte():
    {"forms", "reports", "macros", "module", "relations", "vba_code"}
plus jetdb-only extras: {"tables", "tables_schema", "queries", "extraction"}.

All extraction functions raise ImportError when the jetdb binary is missing
(the caller interprets that as "fall back to COM") and RuntimeError when
jetdb returns a nonzero exit or cannot be spawned.
"""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

# Binary location inside the aistudio-test container. Override with
# JETDB_PATH when jetdb is installed elsewhere (e.g. on a Windows host).
_JETDB_PFAD = os.environ.get("JETDB_PATH") or "/app/data/tools/jetdb/jetdb"

# Per-subprocess timeout (seconds).
_TIMEOUT_S = int(os.environ.get("JETDB_TIMEOUT", "120"))

# jetdb needs no network and no host state; run it with a scrubbed
# environment so a hypothetical jetdb build cannot leak variables.
_LAUFT_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}


def _jetdb_bin() -> str:
    """Resolve the jetdb binary path; raise ImportError if not usable."""
    pfad = Path(_JETDB_PFAD)
    if not pfad.is_file():
        raise ImportError(
            f"jetdb binary not found at {_JETDB_PFAD} "
            "(fall back to Access COM extraction)")
    return str(pfad)


def _lauf(*args: str, timeout: int | None = None) -> str:
    """Run jetdb and return stdout (UTF-8). Raise RuntimeError on failure."""
    cmd = [_jetdb_bin(), *args]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout or _TIMEOUT_S,
            check=True, env=_LAUFT_ENV)
    except FileNotFoundError as e:
        raise ImportError(f"jetdb binary vanished/spawn failed: {e}") from e
    except subprocess.CalledProcessError as e:
        stderr = (e.stderr or "").strip()[-400:]
        raise RuntimeError(
            f"jetdb {' '.join(args[:2])} failed (exit {e.returncode}): "
            f"{stderr or 'no stderr'}") from e
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(
            f"jetdb {' '.join(args[:2])} timed out after {timeout or _TIMEOUT_S}s"
        ) from e
    return result.stdout


def _namen(nachricht: str) -> list[str]:
    """Split a jetdb list output into non-empty lines."""
    return [zeile.strip() for zeile in nachricht.splitlines() if zeile.strip()]


def extrahiere_tabellen(accdb_pfad: str) -> list[str]:
    """List all table names (`jetdb tables`)."""
    return _namen(_lauf("tables", accdb_pfad))


# Column type tokens jetdb emits (kept for reference/parser sanity).
_TYPOLOGIE = r"(?:Text|Long|Integer|Byte|Double|Single|Boolean|Date|Memo|" \
             r"Currency|ReplicationID|Binary|GUID|Attachment|OLE|Hyperlink|" \
             r"Calculated|Decimal|LongBinary|Char|VarChar)"

_ZEILE_SPALTE = re.compile(r"^(?P<name>.*?)\s{2,}(?P<typ>\S.*)$")
_ZEILE_INDEX = re.compile(r"^(?P<name>\S+)\s{2,}(?P<def>\[.*\]|\S.*)$")
_ZEILE_RELATION = re.compile(
    r"^(?P<name>\S+)\s{2,}"
    r"(?P<foreign_table>.+?)\.(?P<foreign_col>.+?)\s+->\s+"
    r"(?P<primary_table>.+?)\.(?P<primary_col>.+?)"
    r"(?:\s{2,}(?P<flags>\S.*))?$"
)

# Access convention: Relation.Table = primary (one) side, Relation.ForeignTable
# = FK-holding (many) side. jetdb prints "<FK table>.<FK col> -> <primary>".
# COM parity mapping: table=primary, foreignTable=FK side,
# fields[].name=FK-side column, fields[].foreignName=primary-side column.


def _parse_schema_text(text: str) -> dict[str, dict]:
    """Parse `jetdb schema` output into {table: {columns, indexes, relations}}.

    Both the per-table (`-T`) and the all-tables variant use the same layout:
    "Table: <name>" headers followed by "Columns:", "Indexes:" and
    "Relationships:" blocks (any of which may be absent).
    """
    tabellen: dict[str, dict] = {}
    aktuell: dict | None = None
    sektion: str | None = None

    for zeile in text.splitlines():
        kopf = re.match(r"^Table:\s+(?P<name>.*\S)\s*$", zeile)
        if kopf:
            aktuell = {
                "table": kopf.group("name").strip(),
                "columns": [], "indexes": [], "relations": [],
            }
            tabellen[aktuell["table"]] = aktuell
            sektion = None
            continue
        if aktuell is None:
            continue
        sektionskopf = re.match(r"^\s{2}(Columns|Indexes|Relationships):\s*$",
                                zeile)
        if sektionskopf:
            sektion = sektionskopf.group(1).lower()
            continue
        kategorie = {
            "Columns": "columns", "Indexes": "indexes",
            "Relationships": "relations",
        }.get((sektion or "").capitalize())
        inhalt = zeile[4:] if zeile.startswith("    ") else None
        if not kategorie or inhalt is None or not inhalt.strip():
            continue
        if kategorie == "columns":
            m = _ZEILE_SPALTE.match(inhalt)
            if m:
                aktuell["columns"].append(
                    {"name": m.group("name").strip(), "type": m.group("typ").strip()})
        elif kategorie == "indexes":
            m = _ZEILE_INDEX.match(inhalt)
            if m:
                aktuell["indexes"].append(
                    {"name": m.group("name"), "definition": m.group("def")})
        elif kategorie == "relations":
            m = _ZEILE_RELATION.match(inhalt)
            if m:
                aktuell["relations"].append({
                    "name": m.group("name"),
                    "table": m.group("primary_table"),
                    "foreignTable": m.group("foreign_table"),
                    "fields": [{"name": m.group("foreign_col"),
                                "foreignName": m.group("primary_col")}],
                    "flags": (m.group("flags") or "").strip(),
                })
    return tabellen


def extrahiere_schema(accdb_pfad: str, tabelle: str) -> dict:
    """Extract one table's schema (`jetdb schema -T <table>`).

    Returns: {"table", "columns": [{"name", "type"}],
              "indexes": [{"name", "definition"}],
              "relations": [<COM-parity relation dicts>]}
    Raises RuntimeError for an unknown table (jetdb exits nonzero).
    """
    text = _lauf("schema", accdb_pfad, "-T", tabelle)
    tabellen = _parse_schema_text(text)
    if tabelle in tabellen:
        return tabellen[tabelle]
    for schluessel, wert in tabellen.items():
        if schluessel.lower() == tabelle.lower():
            return wert
    raise RuntimeError(f"jetdb schema: table {tabelle!r} not found in output")


def extrahiere_relationen(accdb_pfad: str) -> list[dict]:
    """Extract all relationship definitions (deduplicated, COM parity).

    Relationships appear in the schema output of every involved table; the
    same relation (same name) yields one entry with merged fields.
    """
    text = _lauf("schema", accdb_pfad)
    alle: dict[str, dict] = {}
    for tabelle in _parse_schema_text(text).values():
        for rel in tabelle["relations"]:
            bekannt = alle.setdefault(
                rel["name"],
                {"name": rel["name"], "table": rel["table"],
                 "foreignTable": rel["foreignTable"], "fields": []})
            bekannt["fields"].append(rel["fields"][0])
            if rel.get("flags"):
                bekannt["flags"] = rel["flags"]
    return list(alle.values())


def extrahiere_queries(accdb_pfad: str) -> list[dict]:
    """Extract saved queries incl. their SQL (`queries list` + `queries show`)."""
    namen = _namen(_lauf("queries", "list", accdb_pfad))
    ergebnis: list[dict] = []
    for name in namen:
        sql = _lauf("queries", "show", accdb_pfad, name)
        ergebnis.append({"name": name, "sql": sql.strip()})
    return ergebnis


def extrahiere_vba(accdb_pfad: str) -> list[dict]:
    """List VBA modules (`jetdb vba list`) as COM-parity dicts."""
    return [{"name": name, "type": "Module"}
            for name in _namen(_lauf("vba", "list", accdb_pfad))]


def extrahiere_vba_code(accdb_pfad: str, modul_namen: list[str]) -> dict:
    """Dump VBA source per module (`vba show`); unreadable modules get None."""
    code: dict[str, str | None] = {}
    for name in modul_namen:
        try:
            code[name] = _lauf("vba", "show", accdb_pfad, name)
        except (RuntimeError, ImportError):  # noqa: PERF203 - keep going
            code[name] = None
    return code


def _form_liste(accdb_pfad: str, *extra_flags: str, typ: str) -> list[dict]:
    namen = _namen(_lauf("form", "list", accdb_pfad, *extra_flags))
    return [{"name": name, "type": typ} for name in namen]


def extrahiere_forms(accdb_pfad: str) -> list[dict]:
    """List forms (`jetdb form list --forms-only`)."""
    return _form_liste(accdb_pfad, "--forms-only", typ="Form")


def extrahiere_reports(accdb_pfad: str) -> list[dict]:
    """List reports (`jetdb form list --reports-only` — same store as forms)."""
    return _form_liste(accdb_pfad, "--reports-only", typ="Report")


def extrahiere_macros(accdb_pfad: str) -> list[dict]:
    """List macros (`jetdb macro list`)."""
    return [{"name": name, "type": "Macro"}
            for name in _namen(_lauf("macro", "list", accdb_pfad))]


def extrahiere_alles(accdb_pfad: str) -> dict:
    """Full extraction — COM-parity dict plus jetdb extras.

    Returns the same keys as extrahiere_access_com.extrahiere_com_objekte()
    (forms, reports, macros, module, relations, vba_code) and adds the
    jetdb-native views (tables, tables_schema, queries, extraction).
    """
    tabellen = extrahiere_tabellen(accdb_pfad)
    schema_text = _lauf("schema", accdb_pfad)          # one call for all tables
    schema_map = _parse_schema_text(schema_text)

    modul_liste = extrahiere_vba(accdb_pfad)
    modul_namen = [m["name"] for m in modul_liste]

    ergebnis = {
        # COM-parity keys (same shape as extrahiere_access_com.py)
        "forms": extrahiere_forms(accdb_pfad),
        "reports": extrahiere_reports(accdb_pfad),
        "macros": extrahiere_macros(accdb_pfad),
        "module": modul_liste,
        "relations": [],
        "vba_code": extrahiere_vba_code(accdb_pfad, modul_namen),
        # jetdb-native extras
        "tables": tabellen,
        "tables_schema": {name: schema_map.get(name)
                          for name in tabellen if schema_map.get(name)},
        "queries": extrahiere_queries(accdb_pfad),
        "extraction": {
            "backend": "jetdb",
            "pfad": _jetdb_bin(),
            "tabellen_anzahl": len(tabellen),
        },
    }

    # Relations: grouped + deduplicated from the parsed all-tables schema.
    alle: dict[str, dict] = {}
    for tabelle in schema_map.values():
        for rel in tabelle["relations"]:
            bekannt = alle.setdefault(
                rel["name"],
                {"name": rel["name"], "table": rel["table"],
                 "foreignTable": rel["foreignTable"], "fields": []})
            bekannt["fields"].append(rel["fields"][0])
            if rel.get("flags"):
                bekannt["flags"] = rel["flags"]
    ergebnis["relations"] = list(alle.values())
    return ergebnis


def starte_re_sandbox(accdb_pfad: str) -> dict:
    """Run the full extraction in an isolated temp-directory sandbox.

    Current state: the sandbox isolates the DB COPY (immutable input) and the
    subprocess process (own working dir, scrubbed env, hard timeout). It does
    NOT yet provide network isolation — the container cannot spawn sibling
    containers (no docker-in-docker), so no netns/sibling is possible here.

    Planned hardening (host-level, later): an ephemeral one-shot container
    started by the HOST with `--network=none --read-only --rm` receives only
    the copied .accdb via a bind mount and hands back the JSON result file.
    The call signature of this function stays identical, so switching is a
    host-side change only. jetdb itself performs no network I/O.
    """
    quelle = Path(accdb_pfad)
    if not quelle.is_file():
        raise FileNotFoundError(f"Access file not found: {accdb_pfad}")
    arbeite = tempfile.mkdtemp(prefix="re_sandbox_")
    kopie = Path(arbeite) / quelle.name
    try:
        shutil.copy2(quelle, kopie)
        ergebnis = extrahiere_alles(str(kopie))
        # Provenance: extraction was run against the sandbox copy.
        ergebnis["extraction"]["sandbox"] = {
            "modus": "prozess+tempdir",   # network isolation comes later
            "pfad": str(kopie),
            "isolation": "none",          # TODO: host container --network=none
        }
        return ergebnis
    finally:
        shutil.rmtree(arbeite, ignore_errors=True)


def main() -> None:
    """Standalone CLI: print the extrahiere_alles() JSON."""
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(
        description="Access RE extraction via jetdb CLI")
    parser.add_argument("pfad", help="Path to the .accdb/.mdb file")
    parser.add_argument("--ohne-vba", action="store_true",
                        help="Skip VBA source dump (large output)")
    parser.add_argument("-o", "--output", help="Write JSON to file")
    args = parser.parse_args()

    if not Path(args.pfad).is_file():
        print(json.dumps({"error": f"File not found: {args.pfad}"}))
        sys.exit(1)
    try:
        ergebnis = extrahiere_alles(args.pfad)
    except ImportError as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(2)
    except (RuntimeError, FileNotFoundError) as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(3)

    if args.ohne_vba:
        ergebnis["vba_code"] = {}
    out = json.dumps(ergebnis, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"Written: {args.output}")
    else:
        print(out)


if __name__ == "__main__":
    main()
