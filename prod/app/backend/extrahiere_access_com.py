# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""COM-Extraktion für MS Access (§18.12): Forms, Reports, Macros, VBA-Module, Relations.

Dieses Script läuft NUR auf Windows mit installiertem MS Access und pywin32.
Es wird NICHT im Docker-Container verwendet (graceful degradation).
"""
import json
import sys
import argparse
from pathlib import Path


def extrahiere_com_objekte(accdb_pfad: str) -> dict:
    """Extrahiert Forms, Reports, Macros, VBA-Module und Relations via COM.

    Args:
        accdb_pfad: Absoluter Pfad zur .accdb/.mdb Datei

    Returns:
        dict mit Schlüsseln: forms, reports, macros, module, relations, vba_code

    Raises:
        ImportError: Wenn win32com nicht verfügbar ist.
        RuntimeError: Wenn Access nicht gestartet/geöffnet werden kann.
    """
    import win32com.client  # noqa: F401

    access = win32com.client.Dispatch("Access.Application")
    access.OpenCurrentDatabase(accdb_pfad)

    ergebnis = {
        "forms": [],
        "reports": [],
        "macros": [],
        "module": [],
        "relations": [],
        "vba_code": {},
    }

    # Forms
    for i in range(access.CurrentProject.AllForms.Count):
        form = access.CurrentProject.AllForms.Item(i)
        ergebnis["forms"].append({"name": form.Name, "type": "Form"})

    # Reports
    for i in range(access.CurrentProject.AllReports.Count):
        report = access.CurrentProject.AllReports.Item(i)
        ergebnis["reports"].append({"name": report.Name, "type": "Report"})

    # Macros
    for i in range(access.CurrentProject.AllMacros.Count):
        macro = access.CurrentProject.AllMacros.Item(i)
        ergebnis["macros"].append({"name": macro.Name, "type": "Macro"})

    # VBA-Module
    for i in range(access.CurrentProject.AllModules.Count):
        module = access.CurrentProject.AllModules.Item(i)
        ergebnis["module"].append({"name": module.Name, "type": "Module"})

    # Relations
    for i in range(access.CurrentDb.Relations.Count):
        rel = access.CurrentDb.Relations.Item(i)
        ergebnis["relations"].append({
            "name": rel.Name,
            "table": rel.Table,
            "foreignTable": rel.ForeignTable,
            "fields": [
                {"name": f.Name, "foreignName": f.ForeignName}
                for f in rel.Fields
            ]
        })

    # VBA-Code extrahieren (optional, tiefer)
    for mod_info in ergebnis["module"]:
        mod_name = mod_info["name"]
        try:
            mod = access.Modules(mod_name)
            if mod.CountOfLines > 0:
                vba_code = mod.Lines(1, mod.CountOfLines)
                ergebnis["vba_code"][mod_name] = vba_code
        except Exception:
            # Module kann nicht gelesen werden (z.B. geschützt)
            ergebnis["vba_code"][mod_name] = None

    # Form-Code (Event-Handler etc.) — Form öffnen und Module lesen
    for form_info in ergebnis["forms"]:
        form_name = form_info["name"]
        try:
            access.DoCmd.OpenForm(form_name, 0)  # acDesign = 0
            form = access.Forms(form_name)
            if form.HasModule:
                mod = form.Module
                if mod.CountOfLines > 0:
                    vba_code = mod.Lines(1, mod.CountOfLines)
                    ergebnis["vba_code"][f"Form_{form_name}"] = vba_code
            access.DoCmd.Close(1, form_name, 0)  # acForm = 1, acSaveNo = 0
        except Exception:
            # Form kann nicht geöffnet werden
            pass

    access.CloseCurrentDatabase()
    access.Quit()
    return ergebnis


def main():
    parser = argparse.ArgumentParser(description="Access COM-Extraktion (§18.12)")
    parser.add_argument("pfad", help="Pfad zur .accdb/.mdb Datei")
    parser.add_argument("-o", "--output", help="Ausgabe-Datei (JSON)", default=None)
    parser.add_argument("--vba", action="store_true",
                        help="VBA-Sourcecode mit extrahieren (kann groß sein)")
    args = parser.parse_args()

    pfad = Path(args.pfad).resolve()
    if not pfad.is_file():
        print(json.dumps({"error": f"Datei nicht gefunden: {pfad}"}))
        sys.exit(1)

    try:
        ergebnis = extrahiere_com_objekte(str(pfad))
    except ImportError:
        print(json.dumps({"error": "pywin32 nicht installiert"}))
        sys.exit(2)
    except Exception as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(3)

    # VBA-Code optional weglassen (kann sehr groß sein)
    if not args.vba:
        ergebnis["vba_code"] = {}

    out = json.dumps(ergebnis, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"Geschrieben: {args.output}")
    else:
        print(out)


if __name__ == "__main__":
    main()
