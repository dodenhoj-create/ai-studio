# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Template: parametrischer Reports-Router — PDF/CSV statt Access-Reports.

Entstand aus den AVS-Learnings (Konzept §18.9.2): AVS hatte 56 Access-Reports
(3 Varianten je Dimension × 13 Dimensionen). Statt 56 statische Reporte zu
portieren, wird ein parametrischer Endpoint generiert:

    GET /api/reports                    → Katalog aller Reports
    GET /api/reports/{id}?format=pdf    → PDF via reportlab
    GET /api/reports/{id}?format=csv    → CSV (Semikolon, Excel-freundlich)
    GET /api/reports/{id}/count         → Eintragsanzahl vorab (Vorschau)

**Instanziierung durch den Code-Generator (Access-Import, §18.9):**

Beim Import werden Access-Reports als `prozess`-Objekte importiert (§18.9.2-
Mapping: "Reports (rptKreditUebersicht) → prozess — Ausgabe-Workflow"). Der
Generator leitet aus den erkannten Report-`prozess`-Objekten eine Report-
Katalog-Definition ab und schreibt eine konkrete `reports.py` aus diesem
Template ab, in der nur `REPORT_CATALOG` und `_build_query()` gefüllt sind:

1. Je Report-`prozess` ein Katalog-Eintrag:

       ("rpt_kredit_uebersicht", "Kreditübersicht", "rpt_kredit_uebersicht",
        ["list", "short", "detail"])

   - `id`     = Objekt-ID (slugified), so bleibt die Traceability (§18.9.3)
     über `link: "ersetzt"` vom generierten Code zum Report-`prozess` erhalten.
   - `label`  = Objekt-Titel (menschenlesbar, für PDF-Titel und Katalog).
   - `dimension` = Objekt-ID (der Query-Builder schaltet darauf).

2. Je Dimension `_build_query()` um einen elif-Zweig erweitern, der die im
   `prozess`-Objekt erkannten Filterkriterien (`data.filterfelder` bzw. die im
   Beschreibungstext genannten Kriterien) in WHERE-Klauseln übersetzt:

       elif dimension == "rpt_kredit_uebersicht" and filter_value:
           where.append('"kunde_id" = ?')
           params.append(filter_value)

3. Spalten: die im `prozess` erkannten Ausgabefelder, in 3 Varianten
   (`list` = Basis, `short` = 3 Kernspalten, `detail` = Basis + Extra).
   Der Generator holt die Feldnamen aus dem verknüpften `datenmodell`-Objekt.

**Grenzen / Konventionen des Templates:**

- Report-Daten kommen via `database.query_all()` — beim Access-Import wird
  aus dem `datenmodell` eine echte DB erzeugt; dieses Template importiert
  das Modul lazy/fault-tolerant, damit die Template-Datei auch importierbar
  bleibt, ohne dass eine App-DB existiert.
- reportlab nur für PDF — Lazy-Import in `_generate_pdf`, damit CSV- und
  Katalog-Endpoints auch ohne reportlab funktionieren (requirements-Eintrag
  `reportlab>=4.0` kommt beim Generieren dazu).
- Keine Auth hier: der generierende Hauptrouter (auth_middleware) schützt
  /api/* zentral — siehe Konzept §19.1.
"""
from __future__ import annotations

import csv
import io
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/api/reports", tags=["reports"])


# ------------------------------------------------------------------ Katalog
# Der Generator ersetzt diesen Beispiel-Katalog durch den aus den Report-
# prozess-Objekten abgeleiteten (siehe Modul-Docstring, Schritt 1).

REPORT_CATALOG: list[tuple] = [
    # (id, label, dimension, varianten)
    ("beispiel_liste", "Beispiel-Liste", "beispiel_liste",
     ["list", "short", "detail"]),
]

# Spalten je Variante — der Generator füllt diese dicts aus dem verknüpften
# datenmodell-Objekt (siehe Modul-Docstring, Schritt 3).
_VARIANT_COLs: dict[str, dict[str, list[str]]] = {
    "beispiel_liste": {
        "list": ["id", "titel", "status"],
        "short": ["id", "titel", "status"],
        "detail": ["id", "titel", "status", "erstellt_am", "geaendert_am"],
    },
}

# Zieltabelle je Dimension — Generator ersetzt durch die aus dem datenmodell
# abgeleitete Tabelle.
_TABLES: dict[str, str] = {
    "beispiel_liste": "beispiel",
}


def _report_def(report_id: str) -> Optional[tuple]:
    for eintrag in REPORT_CATALOG:
        if eintrag[0] == report_id:
            return eintrag
    return None


# ------------------------------------------------------- Generierung CSV/PDF

def _generate_csv(rows: list[dict], filename: str) -> StreamingResponse:
    """CSV (Semikolon-getrennt, Excel-freundlich) als StreamingResponse."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    cols = list(rows[0].keys()) if rows else ["id", "titel"]
    writer.writerow(cols)
    for r in rows:
        writer.writerow([r.get(c, "") for c in cols])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _generate_pdf(rows: list[dict], title: str, filename: str) -> StreamingResponse:
    """PDF via reportlab (Lazy-Import — siehe Modul-Docstring)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle)

    import datetime

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=title)
    styles = getSampleStyleSheet()
    story = [Paragraph(f"<b>{title}</b>", styles["Title"]), Spacer(1, 0.5 * cm)]

    if not rows:
        story.append(Paragraph("<i>Keine Daten für diesen Bericht.</i>",
                               styles["Italic"]))
    else:
        cols = list(rows[0].keys())
        header = [c.replace("str", "").replace("date", "").replace("_", " ")
                  for c in cols]
        data = [header] + [[str(r.get(c, "") or "") for c in cols]
                           for r in rows]
        available = 17 * cm
        col_width = available / len(cols)
        t = Table(data, colWidths=[col_width] * len(cols), repeatRows=1)
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(t)

    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph(
        f"Erstellt: {datetime.datetime.now().strftime('%d.%m.%Y %H:%M')}",
        styles["Italic"]))

    doc.build(story)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# -------------------------------------------------------------------- SQL

def _build_query(dimension: str, variant: str, active_only: bool = True,
                 filter_value: str = None) -> tuple[str, tuple]:
    """SQL für eine Dimension × Variante bauen (Generator erweitert dies).

    Die Beispiel-Dimension fragt die Beispiel-Tabelle ab; beim konkreten
    Generat ersetzt der Generator diese Logik durch die aus den Report-
    prozessen abgeleiteten WHERE-Klauseln (siehe Modul-Docstring, Schritt 2).
    """
    cols_map = _VARIANT_COLs.get(dimension, {})
    cols = cols_map.get(variant) or cols_map.get("list") or ["id", "titel"]
    col_sql = ", ".join(f'"{c}"' for c in cols)

    where: list[str] = []
    params: list[str] = []

    if dimension == "beispiel_liste" and filter_value:
        where.append('"titel" LIKE ?')
        params.append(f"%{filter_value}%")

    where_clause = " AND ".join(where) if where else "1=1"
    table = _TABLES.get(dimension, "beispiel")
    return (f'SELECT {col_sql} FROM "{table}" WHERE {where_clause} '
            f'ORDER BY "{cols[0]}"'), tuple(params)


# --------------------------------------------------------------- Endpunkte

@router.get("")
def list_reports():
    """Katalog aller Reports mit Varianten (Katalog-Endpoint)."""
    return [
        {"id": rid, "label": label, "dimension": dim, "variants": variants}
        for rid, label, dim, variants in REPORT_CATALOG
    ]


@router.get("/{report_id}/count")
def count_report_entries(
    report_id: str,
    variant: str = Query("list"),
    active_only: bool = Query(True),
    filter_value: str = Query(None, description="Filterwert je Dimension"),
):
    """Eintragsanzahl vorab (Vorschau, bevor PDF/CSV generiert wird)."""
    report_def = _report_def(report_id)
    if not report_def:
        raise HTTPException(404, f"Unbekannter Report: {report_id}")

    rid, label, dim, variants = report_def
    sql, params = _build_query(dim, variant, active_only, filter_value)
    rows = _query_all(sql, params)
    return {"report_id": rid, "variant": variant,
            "count": len(rows)}


def _query_all(sql: str, params: tuple) -> list[dict]:
    """DB-Zugriff mit Fallback: konkrete Generat-DB oder leere Ergebnismenge.

    Die konkrete reports.py ersetzt diese Funktion durch
    `from database import query_all` — hier dient sie nur der Testbarkeit
    des Templates ohne App-DB.
    """
    try:
        from database import query_all  # noqa: PLC0415
        return query_all(sql, params)
    except ImportError:
        return []


@router.get("/{report_id}")
def generate_report(
    report_id: str,
    variant: str = Query("list", description="list, short oder detail"),
    format: str = Query("pdf", description="pdf oder csv"),
    active_only: bool = Query(True),
    filter_value: str = Query(None, description="Filterwert je Dimension"),
):
    """Report als PDF oder CSV generieren."""
    report_def = _report_def(report_id)
    if not report_def:
        raise HTTPException(404, f"Unbekannter Report: {report_id}")

    rid, label, dim, variants = report_def
    if variant not in variants:
        raise HTTPException(
            400, f"Variante '{variant}' nicht verfügbar für Report '{rid}'. "
                 f"Erlaubt: {', '.join(variants)}")

    sql, params = _build_query(dim, variant, active_only, filter_value)
    rows = _query_all(sql, params)

    safe_filter = filter_value.replace(" ", "_") if filter_value else "all"
    filename_base = f"report_{rid}_{variant}_{safe_filter}"

    if format == "csv":
        return _generate_csv(rows, f"{filename_base}.csv")
    elif format == "pdf":
        title = f"{label} — {variant.upper()}"
        if filter_value:
            title += f" ({filter_value})"
        return _generate_pdf(rows, title, f"{filename_base}.pdf")
    else:
        raise HTTPException(400, f"Unbekanntes Format: {format}. Erlaubt: pdf, csv")