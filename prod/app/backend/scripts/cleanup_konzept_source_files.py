"""Entfernt tote `data.source_files`-Verweise auf geloeschte v009-Auto-Konzeptdateien.

Hintergrund: Die (entfernte) Verfeinerungs-Pipeline schrieb je Konzept-Objekt eine
Markdown-Datei `konzept/v009/<slug>.md` und trug sie in `data.source_files` ein.
Die Dateien wurden bereinigt (Liste: `konzept/_cleanup_v009_auto.txt`); dieses
Skript entfernt die zugehoerigen Verweise.

Idempotent: Objekte ohne passenden Eintrag werden nicht angefasst. Ohne --apply
laeuft ein Dry-Run (nur Zaehlung, keine Schreibzugriffe).

Aufruf im Container (Test oder Prod; DATA_DIR kommt aus KI_DATA_DIR/config):
    python -m backend.scripts.cleanup_konzept_source_files            # Dry-Run
    python -m backend.scripts.cleanup_konzept_source_files --apply    # anwenden

Optionen:
    --list PFAD   Liste (Default: /app/konzept/_cleanup_v009_auto.txt; Fallback
                  auf Host-Pfad). Format: `<datei.md>\t<objekt-id>`, `#` = Kommentar.
    --typ TYP     Objekttyp (Default: konzept)

Schreibt objekt.json + renderung.md direkt (ohne Historie/Snapshot/Stale-
Propagation, `modified` bleibt unveraendert) und aktualisiert den Index
(`storage._aktualisiere_index`, PG bzw. SQLite-Fallback).
Exit-Code: 0 = ok, 1 = Schreibfehler, 2 = Liste fehlt.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_LISTEN = [
    Path("/app/konzept/_cleanup_v009_auto.txt"),
    Path("C:/Data/privat/AI/projekte/AI-Studio/konzept/_cleanup_v009_auto.txt"),
]


def _norm(p: str) -> str:
    """`v009\\x.md`, `./v009/x.md`, `/app/konzept/v009/x.md` -> `v009/x.md`."""
    p = str(p).strip().replace("\\", "/")
    if "/konzept/" in p:
        p = p.split("/konzept/", 1)[1]
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def lade_liste(pfad: Path) -> set[str]:
    out: set[str] = set()
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        datei = zeile.split("\t")[0].strip()
        out.add(_norm(datei if "/" in datei else f"v009/{datei}"))
    return out


def bereinige(liste: set[str], typ: str = "konzept", apply: bool = False) -> dict:
    from backend import storage  # lazy: braucht DATA_DIR/Config

    stats = {"geprueft": 0, "betroffene_objekte": 0, "entfernte_verweise": 0,
             "geschrieben": 0, "fehler": 0, "objekte": []}
    if not storage.OBJEKTE_DIR.is_dir():
        return stats
    for objekt_json in sorted(storage.OBJEKTE_DIR.glob("*/objekt.json")):
        try:
            obj = json.loads(objekt_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stats["fehler"] += 1
            continue
        if obj.get("type") != typ:
            continue
        stats["geprueft"] += 1
        data = obj.get("data")
        sf = data.get("source_files") if isinstance(data, dict) else None
        if not isinstance(sf, list) or not sf:
            continue
        behalten = [p for p in sf if not (isinstance(p, str) and _norm(p) in liste)]
        entfernt = len(sf) - len(behalten)
        if not entfernt:
            continue
        stats["betroffene_objekte"] += 1
        stats["entfernte_verweise"] += entfernt
        stats["objekte"].append(obj["id"])
        if not apply:
            continue
        if behalten:
            data["source_files"] = behalten
        else:
            del data["source_files"]
        try:
            storage._schreibe_json(objekt_json, obj)
            storage._schreibe_renderung(obj)
            storage._aktualisiere_index(obj)
            stats["geschrieben"] += 1
        except Exception as e:  # noqa: BLE001
            stats["fehler"] += 1
            print(f"FEHLER {obj['id']}: {e}", file=sys.stderr)
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--list", dest="liste", default=None)
    ap.add_argument("--typ", default="konzept")
    ap.add_argument("--apply", action="store_true",
                    help="Aenderungen schreiben (sonst Dry-Run)")
    a = ap.parse_args(argv)
    kandidaten = [Path(a.liste)] if a.liste else DEFAULT_LISTEN
    pfad = next((p for p in kandidaten if p.is_file()), None)
    if pfad is None:
        print("Liste nicht gefunden: " + ", ".join(map(str, kandidaten)), file=sys.stderr)
        return 2
    liste = lade_liste(pfad)
    st = bereinige(liste, typ=a.typ, apply=a.apply)
    modus = "APPLY" if a.apply else "DRY-RUN"
    print(f"[{modus}] Liste: {pfad} ({len(liste)} Dateien)")
    print(f"[{modus}] Objekte vom Typ '{a.typ}' geprueft: {st['geprueft']}")
    print(f"[{modus}] Offene Verweise: {st['entfernte_verweise']} "
          f"in {st['betroffene_objekte']} Objekten")
    if a.apply:
        print(f"[{modus}] Objekte geschrieben: {st['geschrieben']}, Fehler: {st['fehler']}")
    return 1 if st["fehler"] else 0


if __name__ == "__main__":
    sys.exit(main())
