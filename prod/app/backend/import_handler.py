# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Import-Handler: Datei-Upload, Sidecar-Beauftragung (Konzept §18.9.1).

Der App-Backend macht NICHT die Datei-Analyse — das macht der Hermes-Sidecar
(Container `sidecar-prod`, A2A 1.0). Hier nur:
1. Datei speichern (data/uploads/)
2. Wurzel-Objekt vom Typ 'idee' anlegen (Reverse-Engineering-Projekt)
3. Sidecar beauftragen, die Datei zu analysieren und code-Objekte als Kinder
   der Wurzel über die App-REST-API anzulegen.

Der Import darf nie am Sidecar scheitern: schlägt die Beauftragung fehl (oder
ist A2A deaktiviert), bleibt die Datei gespeichert und die Wurzel samt
`import_status='fehler'/'verarbeitung'` erhalten — der User sieht sie im
Dashboard und kann sie später erneut verarbeiten.
"""
import json
import logging
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from . import config
from . import storage
from . import snapshots as snapshot_mod  # Phase 6: action-Labels
from .config import DATA_DIR

log = logging.getLogger(__name__)

UPLOADS_DIR = DATA_DIR / "uploads"

# Dateitypen, die der Import annimmt (Konzept §18.9.2/§18.9.6/§18.11):
# Archive, MS-Access, SQL/VBA, Office, flache Quellen, REA-spezifisch.
ERLAUBTE_ENDUNGEN = {
    # Archive
    ".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".gz",
    # MS-Access
    ".accdb", ".mdb",
    # SQL / VBA
    ".sql", ".bas",
    # Code
    ".py",
    # Natural (v009 Kapitel 14a, AD-v009-07)
    ".nsp", ".nsm", ".nsa", ".nsd", ".nsl", ".nsh",
    # Daten
    ".csv", ".txt", ".json", ".md",
    # Excel
    ".xlsm", ".xlsx", ".xls",
    # Word / PDF / Doku (§18.13 Spec-Inputs)
    ".docx", ".doc", ".pdf",
    # §18.11: REA-spezifische Typen
    ".exe", ".dll", ".asar", ".js", ".har",
    # §18.13: Bilder (Screenshots, Design-Vorlagen)
    ".png", ".jpg", ".jpeg", ".webp",
    # §18.13: strukturierte Daten
    ".xml", ".ts", ".nat", ".java", ".cs", ".go", ".rb",
    ".so", ".dylib",
}

# Upload-Obergrenze (Schutz vor Riesen-Uploads in den Container-Speicher).
MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB

# §18.11: REA-Endungen — Dateien, die der Sidecar mit REA-Tools analysiert
# (nicht mit mdbtools). Die App-Backend baut nur die A2A-Nachricht.
REA_ENDUNGEN = {".exe", ".dll", ".asar", ".js", ".har"}

# §18.11: Mapping Datei-Endung → REA-Tool-Name (Command-Name, nicht MCP-Tool)
REA_TOOL_MAP = {
    ".exe":  "binary_session",      # Native Binaries (optional Ghidra)
    ".dll":  "binary_session",      # Native oder .NET (Sidecar erkennt)
    ".asar": "analyze_javascript_application",
    ".js":   "analyze_javascript_application",
    ".har":  "inspect_web_network_capture",
}


# ---------------------------------------------------------------- §18.13
# Unified Multi-Input: Typ-Erkennung, Strategie-Ableitung, 1-Wurzel-Import

# §18.13: Endung → Input-Typ. Mehrfach-Zuordnungen möglich (z. B. .dll kann
# binary ODER dotnet sein — dotnet erkennt der Sidecar am Header, hier gilt
# die generische Regel "binary").
INPUT_TYP_ENDUNGEN: dict[str, str] = {
    # Primär: Datenbanken
    ".accdb": "access_db",
    ".mdb":   "access_db",
    # Primär: Quellcode
    ".py":   "source_code",
    ".js":   "source_code",
    ".ts":   "source_code",
    ".nat":  "source_code",
    ".bas":  "source_code",
    ".java": "source_code",
    ".cs":   "source_code",
    ".go":   "source_code",
    ".rb":   "source_code",
    # Natural (v009 Kapitel 14a)
    ".nsp":  "natural_program",
    ".nsm":  "natural_map",
    ".nsa":  "natural_adapter",
    ".nsd":  "natural_ddm",
    ".nsl":  "natural_data_area",
    ".nsh":  "natural_helproutine",
    # Natural-Erweiterungen (t_74dea73c, Konzept v010 14a)
    ".nsn":  "natural_subprogram",
    ".nsc":  "natural_copycode",
    ".nss":  "natural_subprogram_7",
    ".ns7":  "natural_7",
    ".nsg":  "natural_global",
    ".nst":  "natural_text",
    ".sag":  "natural_filedir",
    # Sekundär: Spezifikation
    ".pdf":  "specification",
    ".docx": "specification",
    ".md":   "specification",
    ".txt":  "specification",
    # Container
    ".zip":     "archive",
    ".tar":     "archive",
    ".tar.gz":  "archive",
    ".tgz":     "archive",
    ".tar.bz2": "archive",
    ".tbz2":    "archive",
    ".gz":      "archive",
    # Binär
    ".exe":   "binary",
    ".dll":   "binary",
    ".so":    "binary",
    ".dylib": "binary",
    # Electron (Sonderfall von binary)
    ".asar": "electron",
    # Daten-Kontext
    ".csv":  "data",
    ".json": "data",
    ".xlsx": "data",
    ".xls":  "data",
    ".xlsm": "data",
    ".xml":  "data",
    # SQL-Schema
    ".sql": "sql",
    # Bilder (UI-Screenshots, Design)
    ".png":  "image",
    ".jpg":  "image",
    ".jpeg": "image",
    ".webp": "image",
}

# §18.13: Welche Typen zählen als "primär" (bestimmen die Analyse-Strategie
# stark) und welche als "sekundär" (Kontext, z. B. Spec-Abgleich).
PRIMAER_TYPEN = {"access_db", "source_code", "url", "binary", "electron",
                 "archive"}


def erkenne_input_typ(datei_name: str) -> str:
    """Aus Dateiname den Input-Typ ableiten (§18.13).

    Behandelt doppelte Endungen (.tar.gz) korrekt.
    Returns: einer der Typen aus INPUT_TYP_ENDUNGEN oder 'sonstiges'.
    """
    n = datei_name.lower()
    # Doppel-Endungen zuerst
    if n.endswith(".tar.gz") or n.endswith(".tar.bz2"):
        return "archive"
    suffix = Path(n).suffix
    return INPUT_TYP_ENDUNGEN.get(suffix, "sonstiges")


def bestimme_strategie(typ_zaehlung: dict[str, int]) -> dict:
    """Aus der Typ-Häufigkeit die Analyse-Strategie ableiten (§18.13).

    Returns:
        {"name": str,           # z. B. 'phasiert_mit_spec'
         "primär": str | None,  # Haupt-Input-Typ, der die Analyse treibt
         "spec_abgleich": bool, # Spec vs. Implementation-Kind nötig?
         "typen": dict}         # die ursprüngliche Zählung (zur Anzeige)
    """
    spec_vorhanden = typ_zaehlung.get("specification", 0) > 0
    # Primär-Typ ermitteln (Priorität: access_db > url > source_code >
    # binary > electron > archive ; danach 'generisch')
    # Sonderregel: access_db + source_code → full_stack (§18.13 Tabelle)
    if typ_zaehlung.get("access_db") and typ_zaehlung.get("source_code"):
        return {
            "name": "full_stack_mit_spec" if spec_vorhanden else "full_stack",
            "primär": "access_db",
            "sekundär_primaer": "source_code",
            "spec_abgleich": spec_vorhanden,
            "typen": dict(typ_zaehlung),
        }
    for p in ("access_db", "url", "source_code", "binary", "electron",
              "archive"):
        if typ_zaehlung.get(p):
            name_basis = {
                "access_db":   "phasiert",
                "url":         "website",
                "source_code": "source_code",
                "binary":      "binary",
                "electron":    "electron",
                "archive":     "archive",
            }[p]
            return {
                "name": f"{name_basis}_mit_spec" if spec_vorhanden
                        else name_basis,
                "primär": p,
                "spec_abgleich": spec_vorhanden,
                "typen": dict(typ_zaehlung),
            }
    return {
        "name": "generisch_mit_spec" if spec_vorhanden else "generisch",
        "primär": None,
        "spec_abgleich": spec_vorhanden,
        "typen": dict(typ_zaehlung),
    }


def wurzel_titel_ableiten(dateien: list[dict], urls: list[str],
                          name_override: str | None = None) -> str:
    """Wurzel-Titel bestimmen (§18.13).

    Priorität:
    1. name_override (User-Eingabe)
    2. Erste access_db-Datei (Stamm) — z. B. 'AVS.accdb' → 'AVS'
    3. Erste URL (Host)
    4. Erste source_code-Datei (Stamm)
    5. Erste beliebige Datei
    6. Generisch
    """
    if name_override and name_override.strip():
        return name_override.strip()

    def _stamm(name: str) -> str:
        s = Path(name).stem
        return s[:50] if s else name[:50]

    for d in dateien:
        if d.get("typ") == "access_db":
            return f"Reverse Engineering: {_stamm(d['name'])}"
    if urls:
        from urllib.parse import urlparse
        host = urlparse(urls[0]).netloc or urls[0]
        return f"Reverse Engineering: {host}"
    for d in dateien:
        if d.get("typ") == "source_code":
            return f"Reverse Engineering: {_stamm(d['name'])}"
    if dateien:
        return f"Reverse Engineering: {_stamm(dateien[0]['name'])}"
    return "Reverse Engineering: Import"


def unified_import(dateien: list[tuple[str, bytes]],
                   urls: list[str] | None = None,
                   name_override: str | None = None,
                   analyse_starten: bool = True,
                   user: str | None = None,
                   workspace_id: str | None = None) -> dict:
    """§18.13: Multi-Input Import — mehrere Dateien + URLs → EIN Wurzel-Objekt.

    analyse_starten=False (Phase 3.2): Steps 1-4 + Rueckgabe, aber KEIN
    Analyse-Flow (Step 5) — der Endpoint queued ihn dann selbst (Queue §19.9)
    oder startet ihn via starte_import_analyse() nach.

    user (Phase 3.3-Fix): echte User-ID des Import-Endpunkts — wird als
    §19.3-Owner der Import-Wurzel eingetragen. None = alter "user"-Default
    (Dev/Altbestand, wie vor dem Fix).

    workspace_id (Task t_f0528629): Ziel-Workspace fuer den DB-Sync der
    Import-Objekte nach architecture_nodes. None -> Aufloesung via
    User-Membership; keine Moeglichkeit -> kein DB-Sync (FS-Import laeuft
    trotzdem).

    Ersetzt import_verarbeiten() als Haupteinstieg. Der Flow:
      1. Alle Dateien speichern (eindeutige Dateinamen)
      2. Input-Typen erkennen
      3. Strategie ableiten
      4. Wurzel-Objekt anlegen
      5. Nach Strategie den passenden Analyse-Thread starten

    Returns: {"wurzel_id": str, "status": "processing",
              "strategie": str, "inputs": int}
    """
    urls = urls or []
    if not dateien and not urls:
        raise ValueError("Weder Dateien noch URLs angegeben")

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())

    # 1. Dateien speichern + Typen erkennen
    inputs: list[dict] = []
    typ_zaehlung: dict[str, int] = {}
    for datei_name, datei_inhalt in dateien:
        # Doppel-Endungen korrekt erhalten (.tar.gz)
        n_lower = datei_name.lower()
        if n_lower.endswith(".tar.gz"):
            suffix = ".tar.gz"
            stem = datei_name[:-7][:50]
        elif n_lower.endswith(".tar.bz2"):
            suffix = ".tar.bz2"
            stem = datei_name[:-8][:50]
        else:
            suffix = Path(datei_name).suffix
            stem = Path(datei_name).stem[:50]
        safe_name = f"{stem}_{uuid.uuid4().hex[:8]}{suffix}"
        ziel = UPLOADS_DIR / safe_name
        ziel.write_bytes(datei_inhalt)
        typ = erkenne_input_typ(datei_name)
        typ_zaehlung[typ] = typ_zaehlung.get(typ, 0) + 1
        inputs.append({
            "name": datei_name,
            "typ": typ,
            "gespeichert_pfad": str(ziel),
            "size": len(datei_inhalt),
        })
    for url in urls:
        typ_zaehlung["url"] = typ_zaehlung.get("url", 0) + 1
        inputs.append({"name": url, "typ": "url",
                       "gespeichert_pfad": None, "size": 0})

    # 2. Strategie ableiten
    strategie = bestimme_strategie(typ_zaehlung)
    titel = wurzel_titel_ableiten(
        dateien=[i for i in inputs if i["typ"] != "url"],
        urls=urls, name_override=name_override)

    # 3. Wurzel-Objekt anlegen (eines für alle Inputs)
    beschreibung = (
        f"Importiert am {jetzt}. {len(dateien)} Datei(en) + "
        f"{len(urls)} URL(s). Strategie: {strategie['name']}.")
    wurzel = storage.neues_objekt(
        type_="idee",
        title=titel,
        beschreibung=beschreibung,
        user=user or "user",
        data={
            "import_quelle": (dateien[0][0] if dateien else urls[0]),
            "import_datum": jetzt,
            "import_status": "verarbeitung",
            "import_inputs": inputs,
            "import_strategie": strategie,
            "import_typ": "unified",
            # Task t_f0528629: DB-Sync-Ziel (architecture_nodes) fuer Teilbaum
            "import_workspace_id": workspace_id,
            # import_pfad direkt setzen, damit COM-Extraktion und Datei-Download
            # ohne manuellen Fix funktionieren (früher nur in import_inputs[0])
            "import_pfad": next((i["gespeichert_pfad"] for i in inputs
                                if i["gespeichert_pfad"]), None),
        },
    )

    # 4. Spec-Abgleich-Kind anlegen (wenn Strategie das vorsieht)
    if strategie["spec_abgleich"]:
        spec_dateien = [i["name"] for i in inputs
                        if i["typ"] == "specification"]
        storage.neues_objekt(
            type_="konzept",
            title="Spec vs. Implementation",
            parent=wurzel["id"],
            beschreibung=(
                "Abgleich der Spezifikation(en) mit der implementierten "
                "Lösung. Spec-Dateien: " + ", ".join(spec_dateien)),
            data={
                "spec_dateien": spec_dateien,
                "import_status": "bereit",
            },
        )

    # 4.5 DB-Sync (Task t_f0528629): Wurzel + Angelegte Kinder in
    # architecture_nodes spiegeln. Idempotent, fehlerisoliert - der Import
    # laeuft immer weiter, auch wenn PG nicht verfuegbar ist.
    _db_sync_versuchen(wurzel["id"], workspace_id=workspace_id, user_id=user)

    # 5. Analyse-Thread starten (je nach Strategie) — aussetzbar fuer Queue
    # (Phase 3.2: analyse_starten=False unterdrueckt NUR den phasierten
    # Access-Flow — der wird als arq-Job gequeued. Sidecar-Strategien
    # (url/binary/…/generisch) starten weiterhin sofort unveraendert.)
    if analyse_starten or strategie.get("primär") != "access_db":
        starte_import_analyse(wurzel["id"], strategie, inputs, dateien, urls)

    return {
        "wurzel_id": wurzel["id"],
        "status": "processing",
        "strategie": strategie["name"],
        "inputs": len(inputs),
        "pfad": next((i["gespeichert_pfad"] for i in inputs
                       if i["typ"] == "access_db" and i["gespeichert_pfad"]),
                      None),
    }


def starte_import_analyse(wurzel_id: str, strategie: dict, inputs: list,
                          dateien: list, urls: list) -> None:
    """Step 5 des Imports: passenden Analyse-Flow starten (§18.13).

    Von unified_import genutzt; mit Phase 3.2 rufen auch die Upload-Endpoints
    diese Funktion direkt auf, wenn sie die Analyse NACH dem Enqueue starten.
    """
    primaer = strategie.get("primär")
    access_dateien = [Path(i["gespeichert_pfad"]) for i in inputs
                      if i["typ"] == "access_db"]
    rea_dateien = [i for i in inputs
                   if Path(i["name"].lower()).suffix in REA_ENDUNGEN
                   and i["gespeichert_pfad"]]

    if primaer == "access_db" and access_dateien:
        _phasiert_import_starten(wurzel_id, access_dateien[0])
    elif primaer == "url" and urls:
        _sidecar_beauftragen_url(wurzel_id, urls[0])
    elif rea_dateien:
        # REA-Datei vorhanden (binary/electron/source mit .js/.har)
        _sidecar_beauftragen_rea(wurzel_id,
                                 Path(rea_dateien[0]["gespeichert_pfad"]))
    elif dateien:
        # Generischer Fallback: erste Datei an den Sidecar
        _sidecar_beauftragen(wurzel_id, Path(inputs[0]["gespeichert_pfad"]))


def _phasiert_import_starten(wurzel_id: str, datei_pfad: Path) -> None:
    """Startet den §18.10-phasierten Import als Hintergrund-Thread (§18.13)."""
    thread = threading.Thread(
        target=_phasiert_import_laufen, args=(wurzel_id, datei_pfad),
        name=f"import-phasiert-{wurzel_id}", daemon=True)
    thread.start()


def import_verarbeiten(datei_name: str, datei_inhalt: bytes,
                       user: str | None = None,
                       workspace_id: str | None = None) -> dict:
    """Datei speichern + Wurzel-Objekt erstellen + Sidecar beauftragen.

    user/workspace_id (Task t_f0528629): Projekt-Owner (S19.3) + DB-Sync-Ziel
    der Wurzel; None = altes Verhalten (dev 'user', kein Workspace).

    Returns: {"wurzel_id": str, "status": "processing", "pfad": str}
    """
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    # Eindeutiger Dateiname zur Vermeidung von Kollisionen
    stem = Path(datei_name).stem[:50]
    suffix = Path(datei_name).suffix
    safe_name = f"{stem}_{uuid.uuid4().hex[:8]}{suffix}"
    ziel = UPLOADS_DIR / safe_name
    ziel.write_bytes(datei_inhalt)

    # Wurzel-Objekt erstellen
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    wurzel = storage.neues_objekt(
        type_="idee",
        title=f"Reverse Engineering: {datei_name}",
        beschreibung=f"Importiert von {datei_name} am {jetzt}. "
                     f"Datei: {ziel.name}",
        data={
            "import_quelle": datei_name,
            "import_pfad": str(ziel),
            "import_datum": jetzt,
            "import_status": "verarbeitung",  # verarbeitung | fertig | fehler
            "import_workspace_id": workspace_id,
        },
        user=user or "user",
    )

    # DB-Sync (Task t_f0528629) — idempotent, fehlerisoliert
    _db_sync_versuchen(wurzel["id"], workspace_id=workspace_id, user_id=user)

    # Sidecar beauftragen (async — wir warten nicht auf das Ergebnis)
    # §18.10: Bei .accdb/.mdb wird vorher lokal das Schema extrahiert;
    # §18.11: Bei REA-Typen (.exe/.dll/.asar/.js/.har) wird eine spezifische
    # REA-Analyse-Nachricht gebaut, sonst der generische Fallback.
    suffix = Path(datei_name).suffix.lower()
    if suffix in (".accdb", ".mdb"):
        thread = threading.Thread(
            target=_phasiert_import_laufen, args=(wurzel["id"], ziel),
            name=f"import-phasiert-{wurzel['id']}", daemon=True)
        thread.start()
    elif suffix in REA_ENDUNGEN:
        _sidecar_beauftragen_rea(wurzel["id"], ziel)
    else:
        _sidecar_beauftragen(wurzel["id"], ziel)

    return {
        "wurzel_id": wurzel["id"],
        "status": "processing",
        "pfad": str(ziel),
    }


def _sidecar_beauftragen(wurzel_id: str, datei_pfad: Path) -> None:
    """A2A-Task an Hermes Sidecar senden — im Hintergrund-Thread.

    Der Upload-Endpoint darf NICHT auf den Agenten warten: die Analyse dauert
    Minuten (A2A-Reply-Timeout 310s) und ein synchroner Call würde jeden
    Upload in einen Timeout laufen lassen. Der Import ist deshalb sofort fertig;
    der Fortschritt ist über `GET /api/import/{wurzel_id}/status` sichtbar.

    Fehler werden protokolliert und am Wurzel-Objekt vermerkt, aber nie
    weitergeworfen — der Import soll auch ohne Sidecar funktionieren.
    """
    from . import a2a_client
    if not a2a_client.aktiv():
        log.info("[import] Sidecar deaktiviert — Datei %s wurde nur "
                 "gespeichert, keine Verarbeitung.", datei_pfad.name)
        return
    thread = threading.Thread(
        target=_sidecar_auftrag_laufen, args=(wurzel_id, datei_pfad),
        name=f"import-sidecar-{wurzel_id}", daemon=True)
    thread.start()


def _sidecar_beauftragen_rea(wurzel_id: str, datei_pfad: Path) -> None:
    """A2A-Task für REA-Analyse an den Sidecar senden (§18.11).

    Der Sidecar nutzt REA-Tools (MCP) um die Datei zu analysieren.
    Die Nachricht enthält den spezifischen REA-Befehl für den Dateityp.
    """
    from . import a2a_client
    if not a2a_client.aktiv():
        log.info("[import] Sidecar deaktiviert — REA-Datei %s wurde nur "
                 "gespeichert, keine Verarbeitung.", datei_pfad.name)
        return
    thread = threading.Thread(
        target=_sidecar_auftrag_laufen_rea, args=(wurzel_id, datei_pfad),
        name=f"import-rea-{wurzel_id}", daemon=True)
    thread.start()


def _sidecar_auftrag_laufen_rea(wurzel_id: str, datei_pfad: Path) -> None:
    """REA-Sidecar-Aufruf (läuft im Hintergrund-Thread, §18.11).

    Baut die A2A-Nachricht mit REA-spezifischen Anweisungen und ruft
    den Sidecar auf. Fehler werden am Wurzel-Objekt vermerkt.
    """
    from . import a2a_client
    url = datei_url(wurzel_id)
    nachricht = _baue_rea_nachricht(wurzel_id, datei_pfad, url)
    try:
        a2a_client.sende(nachricht, meta={
            "wurzel_id": wurzel_id,
            "datei_url": url,
            "datei_name": datei_pfad.name,
            "app_url": app_url(),
            "import_typ": "rea",
        })
        log.info("[import] REA-Sidecar für Wurzel %s beauftragt (%s)",
                 wurzel_id, datei_pfad.name)
    except Exception as e:  # noqa: BLE001
        log.warning("[import] REA-Sidecar-Beauftragung fehlgeschlagen: %s", e)
        _setze_status(wurzel_id, "fehler",
                      fehler=f"REA-Sidecar-Beauftragung fehlgeschlagen: {e}")


def _baue_rea_nachricht(wurzel_id: str, datei_pfad: Path, datei_url: str) -> str:
    """A2A-Nachricht für den REA-Import bauen (§18.11).

    Die Nachricht enthält:
    - Rolle: Reverse-Engineering-Analyst
    - Download-URL + curl-Kommando
    - REA-Tool-Name für den Dateityp
    - Aufgabe: REA ausführen, Ergebnisse als code-Objekte anlegen
    - JWT für die App-API
    """
    suffix = datei_pfad.suffix.lower()
    tool_name = REA_TOOL_MAP.get(suffix, "binary_session")
    jwt_token = _generiere_jwt_token()
    datei_name = datei_pfad.name

    # Tool-spezifische Anweisungen
    tool_anweisungen = {
        "binary_session": f"""
REA-ANALYSE (Native Binary):
1. Lade die Datei herunter:
   curl -sL -o /tmp/{datei_name} {datei_url}
2. Starte REA Binary-Session:
   rea binary_session /tmp/{datei_name}
3. Analysiere mit REA-Tools:
   - rea binary_overview
   - rea list_procedures
   - rea list_strings
   - rea search "interesting"
4. Für .NET-Assemblies zusätzlich:
   - rea inspect_managed_artifact /tmp/{datei_name}
   - rea inspect_managed_members /tmp/{datei_name}
""",
        "analyze_javascript_application": f"""
REA-ANALYSE (JavaScript/Electron):
1. Lade die Datei herunter:
   curl -sL -o /tmp/{datei_name} {datei_url}
2. Analysiere mit REA:
   rea analyze_javascript_application /tmp/{datei_name} --format json
3. Für ASAR-Archive zusätzlich:
   - rea extract_artifact /tmp/{datei_name} /tmp/extracted_{datei_name}
   - rea analyze_javascript_application /tmp/extracted_{datei_name}
""",
        "inspect_web_network_capture": f"""
REA-ANALYSE (Network Capture / HAR):
1. Lade die Datei herunter:
   curl -sL -o /tmp/{datei_name} {datei_url}
2. Analysiere mit REA:
   rea inspect_web_network_capture /tmp/{datei_name} --format json
3. Extrahiere API-Endpoints, Request/Response-Schemas, Auth-Mechanismen.
""",
    }

    anweisung = tool_anweisungen.get(tool_name, tool_anweisungen["binary_session"])

    nachricht = f"""Du bist der Reverse-Engineering-Analyst der KI-Entwicklungs-App.
Analysiere die hochgeladene Datei mit REA-Tools (Reverse Engineer Anything).

DATEI: {datei_name}
TYP: {suffix} (REA-Tool: {tool_name})
DOWNLOAD-URL: {datei_url}

{anweisung}

AUFGABE:
1. Führe die REA-Analyse wie oben beschrieben durch.
2. Erstelle Kind-Objekte unter der Wurzel {wurzel_id} in der KI-Entwicklungs-App:
   - POST {app_url()}/api/objekte mit parent={wurzel_id}
   - Typ: "code" für analysierte Module/Funktionen/Endpoints
   - Typ: "konzept" für Architektur- und Struktur-Erkenntnisse
   - data.import_status: "fertig" am Ende setzen
3. Aktualisiere die Wurzel:
   PATCH {app_url()}/api/objekte/{wurzel_id}
   Authorization: Bearer {jwt_token}
   Body: {{"data": {{"import_status": "fertig", "rea_ergebnis": "..."}}}}

JWT-TOKEN: {jwt_token}

WICHTIG:
- Nutze die REA-Tools, die dir als MCP-Server zur Verfügung stehen.
- Jede gefundene Komponente (Modul, Funktion, Endpoint, Struktur) wird
  ein eigenes code- oder konzept-Objekt.
- Antworte mit einer kurzen Zusammenfassung der gefundenen Strukturen.

Wurzel-ID: {wurzel_id}
"""
    return nachricht


def _sidecar_auftrag_laufen(wurzel_id: str, datei_pfad: Path) -> None:
    """Der eigentliche Sidecar-Aufruf (läuft im Hintergrund-Thread).

    Wichtig: der Sidecar ist ein EIGENER Container. Der Pfad `/app/data/...`
    existiert nur im App-Container (Docker-Volume) — der Agent kann ihn nicht
    öffnen. Er bekommt deshalb eine Download-URL, über die er die Datei selbst
    mit `curl -o` holt.
    """
    from . import a2a_client
    url = datei_url(wurzel_id)
    nachricht = (
        f"Reverse Engineering (Konzept §18.9). Lade die hochgeladene Datei "
        f"mit `curl -sL -o /tmp/{datei_pfad.name} {url}` herunter — der Pfad "
        f"{datei_pfad} existiert NUR im App-Container, du erreichst die Datei "
        f"ausschließlich über diese URL. "
        f"Extrahiere anschließend alle Elemente (Code, Tabellen, Forms, "
        f"Queries, Reports, VBA-Module) und erstelle je Element ein code-Objekt "
        f"als Kind der Wurzel {wurzel_id} in der KI-Entwicklung-App. "
        f"Nutze die App REST API (POST {app_url()}/api/objekte mit "
        f"parent={wurzel_id}). Setze danach den import_status der Wurzel "
        f"auf 'fertig' (PATCH /api/objekte/{wurzel_id} mit "
        f"data.import_status='fertig')."
    )
    try:
        a2a_client.sende(nachricht, meta={
            "wurzel_id": wurzel_id,
            "datei_url": url,
            "datei_name": datei_pfad.name,
            "app_url": app_url(),
        })
        log.info("[import] Sidecar für Wurzel %s beauftragt (%s)",
                 wurzel_id, datei_pfad.name)
    except Exception as e:  # noqa: BLE001
        log.warning("[import] Sidecar-Beauftragung fehlgeschlagen: %s", e)
        _setze_status(wurzel_id, "fehler",
                      fehler=f"Sidecar-Beauftragung fehlgeschlagen: {e}")


def app_url() -> str:
    """Basis-URL, unter der der Sidecar die App-REST-API erreicht.

    Aus ENV `AISTUDIO_APP_URL` (im Container gesetzt), sonst der
    Standard-Port dieses Containers — der Sidecar läuft als eigener Container
    und erreicht die App über `host.docker.internal` (Prod-Compose mappt
    127.0.0.1:8080 auf den Container).
    """
    import os
    return os.environ.get(
        "AISTUDIO_APP_URL", "http://host.docker.internal:8080").rstrip("/")


def datei_url(wurzel_id: str) -> str:
    """Download-URL der importierten Datei für den Sidecar.

    Der Sidecar ist ein eigener Container und kann den Docker-Volume-Pfad
    der App nicht öffnen — er holt die Datei über diese URL.
    """
    return f"{app_url()}/api/import/{wurzel_id}/datei"


def datei_holen(wurzel_id: str) -> tuple[Path, str] | None:
    """Hochgeladene Datei zu einer Wurzel-ID finden (für den Download).

    Returns: (Pfad, ursprünglicher Dateiname) oder None.
    """
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        return None
    data = obj.get("data") or {}
    pfad = data.get("import_pfad")
    if not pfad:
        return None
    p = Path(pfad)
    # Nur Dateien aus dem eigenen Upload-Verzeichnis ausliefern (kein Traversal).
    try:
        p = p.resolve()
        basis = UPLOADS_DIR.resolve()
    except OSError:
        return None
    if not p.is_file() or basis not in p.parents:
        return None
    return p, str(data.get("import_quelle") or p.name)


def _setze_status(wurzel_id: str, status: str, fehler: str = "") -> None:
    """import_status (+ optional Fehlertext) am Wurzel-Objekt fortschreiben."""
    try:
        obj = storage.lade_objekt(wurzel_id)
        data = dict(obj.get("data") or {})
        data["import_status"] = status
        if fehler:
            data["import_fehler"] = fehler
        storage.update_objekt(wurzel_id, {"data": data}, user="ki",
                              snapshot_action=snapshot_mod.AKTION_IMPORT)
    except storage.ObjektNichtGefunden:
        pass


def import_status(wurzel_id: str) -> dict:
    """Status eines Imports abfragen (für Frontend-Polling)."""
    try:
        obj = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        return {"status": "nicht_gefunden"}
    data = obj.get("data") or {}
    return {
        "wurzel_id": wurzel_id,
        "status": data.get("import_status", "unbekannt"),
        "import_pfad": data.get("import_pfad"),
        "import_quelle": data.get("import_quelle"),
        "import_fehler": data.get("import_fehler"),
        "kinder_anzahl": len(obj.get("children") or []),
    }

# ---------------------------------------------------------------- §18.10 Phasen


def _mdbtools_call(cmd: list[str], **kw) -> str:
    """mdbtools-Subprocess aufrufen (mdb-tables, mdb-schema, mdb-export).

    Gibt stdout als String zurueck. Wirft CalledProcessError bei Fehlern.
    """
    result = subprocess.run(cmd, capture_output=True, text=True, check=True, **kw)
    return result.stdout


def extrahiere_schema(datei_pfad: Path) -> dict | None:
    """Access-Datenbank-Schema via mdbtools extrahieren (§18.10).

    Läuft lokal im App-Container, kein LLM nötig.
    Returns: {"tabellen": [...], "spalten": {name: [...]}, "zeilenzahlen": {...}, "queries": [...]}
    oder None, wenn die Datei keine Access-Datei ist.
    """
    if datei_pfad.suffix.lower() not in (".accdb", ".mdb"):
        return None

    # 1. Tabellen auflisten
    roh = _mdbtools_call(["mdb-tables", "-1", str(datei_pfad)])
    tabellen = [t.strip() for t in roh.splitlines() if t.strip()]

    # 2. Queries identifizieren (qry*)
    queries = [t for t in tabellen if t.startswith("qry")]

    # 3. Spalten je Tabelle via mdb-schema parsen
    spalten: dict[str, list[dict]] = {}
    zeilenzahlen: dict[str, int] = {}
    schema_text = _mdbtools_call(["mdb-schema", str(datei_pfad)])
    # CREATE TABLE [name] ( \n [col] type, ... ) ;
    for match in re.finditer(
        r"CREATE\s+TABLE\s+\[([^\]]+)\]\s*\((.*?)\);",
        schema_text, re.IGNORECASE | re.DOTALL
    ):
        tname = match.group(1)
        body = match.group(2)
        cols: list[dict] = []
        for col_match in re.finditer(
            r"\[([^\]]+)\]\s+(.*?)(?:,|\s*$)",
            body
        ):
            cols.append({
                "name": col_match.group(1),
                "typ": col_match.group(2).strip(),
            })
        spalten[tname] = cols
        # Zeilenzahl via mdb-export (nur für Tabellen, nicht Queries)
        if tname not in queries:
            try:
                out = _mdbtools_call(
                    ["mdb-export", "-D", "%Y-%m-%d", str(datei_pfad), tname])
                # Wenn die Ausgabe eine einzelne Zahl ist (Mock), direkt nutzen
                stripped = out.strip()
                if stripped.isdigit():
                    zeilenzahlen[tname] = int(stripped)
                else:
                    # Zeilenzahl = Anzahl Zeilen minus Header
                    zeilen = [z for z in out.splitlines() if z.strip()]
                    zeilenzahlen[tname] = max(0, len(zeilen) - 1)
            except subprocess.CalledProcessError:
                zeilenzahlen[tname] = 0

    return {
        "tabellen": tabellen,
        "spalten": spalten,
        "zeilenzahlen": zeilenzahlen,
        "queries": queries,
    }


def gruppiere_nach_thema(schema: dict) -> list[dict]:
    """Tabellen in Theme-Gruppen einteilen (generisch, nicht AVS-spezifisch).

    Regeln:
    - Immer ein Theme "Datenbankschema" (das komplette Schema als Data)
    - tblSelection* → "Stammdaten & Domänenmodell"
    - *History* → wird dem zugehörigen Haupt-Theme zugeordnet
    - qry* → "Auswertungen & Reporting"
    - Rest → "Kern-Entitäten" (ggf. nach Fremdschlüssel-Beziehungen gruppiert)
    """
    tabellen = list(schema.get("tabellen", []))
    queries = set(schema.get("queries", []))
    themes: list[dict] = []

    # Theme 0: Datenbankschema (immer dabei)
    themes.append({
        "name": "Datenbankschema",
        "tabellen": tabellen,
        "data": {"schema": schema},
    })

    if not tabellen:
        return themes

    # Kategorisieren
    stammdaten: list[str] = []
    auswertungen: list[str] = []
    kern: list[str] = []
    history_map: dict[str, str] = {}  # History-Tabelle -> Haupttabelle

    for t in tabellen:
        if t.startswith("tblSelection"):
            stammdaten.append(t)
        elif t in queries or t.startswith("qry"):
            auswertungen.append(t)
        elif "History" in t or t.endswith("_hist"):
            # Zugehörige Haupttabelle finden (Prefix-Match)
            basis = t.replace("History", "").replace("_hist", "")
            history_map[t] = basis
            # Wird später in das Theme der Haupttabelle einsortiert
        else:
            kern.append(t)

    # History-Tabellen ihren Haupttabellen zuordnen (wenn möglich)
    for hist_t, basis_t in history_map.items():
        if basis_t in kern:
            kern.append(hist_t)
        elif basis_t in stammdaten:
            stammdaten.append(hist_t)
        elif basis_t in auswertungen:
            auswertungen.append(hist_t)
        else:
            kern.append(hist_t)  # Fallback

    if stammdaten:
        themes.append({"name": "Stammdaten & Domänenmodell", "tabellen": stammdaten})
    if auswertungen:
        themes.append({"name": "Auswertungen & Reporting", "tabellen": auswertungen})
    if kern:
        # Kern-Entitäten nach Prefix gruppieren (tblRequest* → "Request")
        # Bekannte Entitäts-Prefixe bekommen eigene Themes, Rest landet in
        # "Kern-Entitäten" als Sammelbecken (generisch, nicht AVS-spezifisch).
        BEKANNTE_ENTITAETEN = {
            "Request", "Realisation", "Application", "Afo", "Country",
            "Responsibility", "DocumentationLink", "Vcl", "AvsMetric",
        }
        prefix_gruppen: dict[str, list[str]] = {}
        rest: list[str] = []
        for t in kern:
            if t.startswith("tbl"):
                rest_name = t[3:]
                # Erster PascalCase-Block, dann ggf. Effort/History/etc.
                m = re.match(r"([A-Z][a-zA-Z0-9]*?)(?=(?:Effort|History|Part|Link|Application|Status|$))", rest_name)
                prefix = m.group(1) if m else rest_name
            else:
                prefix = t
            if prefix in BEKANNTE_ENTITAETEN:
                prefix_gruppen.setdefault(prefix, []).append(t)
            else:
                rest.append(t)

        for prefix, tab_liste in sorted(prefix_gruppen.items()):
            themes.append({"name": f"Entität: {prefix}", "tabellen": tab_liste})
        if rest:
            themes.append({"name": "Kern-Entitäten", "tabellen": rest})

    return themes


def erstelle_phase_kinder(wurzel_id: str, schema: dict) -> list[dict]:
    """Kind-Objekte pro Theme-Gruppe anlegen (§18.10).

    Returns: Liste der angelegten Kind-Objekte.
    """
    themes = gruppiere_nach_thema(schema)
    kinder: list[dict] = []
    for theme in themes:
        data = {
            "tabellen": theme["tabellen"],
            "import_status": "bereit",  # bereit | verarbeitung | fertig | fehler
        }
        if theme["name"] == "Datenbankschema":
            data["schema"] = theme["data"]["schema"]
        kind = storage.neues_objekt(
            type_="konzept",
            title=theme["name"],
            parent=wurzel_id,
            beschreibung=f"Phase: {theme['name']} — Tabellen: {', '.join(theme['tabellen'])}",
            data=data,
        )
        kinder.append(kind)
    # DB-Sync (Task t_f0528629): Phasen-Kinder in architecture_nodes spiegeln
    _db_sync_versuchen(wurzel_id)
    return kinder


def sequenzielle_sidecar_calls(wurzel_id: str, kinder: list[dict],
                                datei_pfad: Path) -> None:
    """Pro Kind-Objekt die Analyse via Sidecar-JSON-Response durchführen (§18.16).

    Statt JWT-Callback in die App-API (§18.10.1) oder rein lokaler Analyse
    (§18.10.2) ruft das Backend den Sidecar per A2A auf. Der Sidecar analysiert
    die Tabellen und gibt ein striktes JSON-Objekt zurück:

        {
          "beschreibung": "...",
          "datenmodell_kinder": [{"title": "...", "data": {...}}, ...],
          "entscheidungstabellen": [{"title": "...", "data": {...}}, ...]
        }

    Das Backend validiert das JSON und legt die Objekte deterministisch an
    (kein PATCH über die API, kein JWT-Callback). Bei ungültigem JSON oder
    A2A-Fehler wird das Kind als 'fehler' markiert.

    Ist A2A deaktiviert oder der Sidecar nicht erreichbar, fällt der
    Import auf die lokale Analyse (§18.10.2) zurück.
    """
    from . import a2a_client
    from .a2a_client import A2AFehler

    if not a2a_client.aktiv():
        log.info("[import] Sidecar deaktiviert — lokale Analyse (§18.10.2).")
        _sequenzielle_analyse_lokal(wurzel_id, kinder, datei_pfad)
        return

    url = datei_url(wurzel_id)

    for kind in kinder:
        tabellen = kind["data"].get("tabellen", [])
        if not tabellen:
            tabellen = kind["data"].get("schema", {}).get("tabellen", [])

        try:
            nachricht = _baue_sidecar_nachricht(
                wurzel_id, kind["id"], kind["title"], tabellen,
                schema=kind["data"].get("schema"),
                datei_url=url, datei_name=datei_pfad.name)

            ergebnis = a2a_client.sende(nachricht, meta={
                "wurzel_id": wurzel_id,
                "kind_id": kind["id"],
                "datei_url": url,
                "import_typ": "phasiert",
            })
            rohtext = ergebnis["text"]

            # JSON aus der Antwort extrahieren (Fences, Prosa-Wrapper)
            daten = _extrahiere_json_aus_antwort(rohtext)

            # Validierung: Pflichtfelder
            _validiere_sidecar_json(daten, kind["title"])

            # Deterministisch anlegen: Beschreibung + Datenmodell/ET-Kinder
            _schreibe_sidecar_ergebnis(wurzel_id, kind, daten, tabellen)

            log.info("[import] Sidecar-Analyse für Phase %s abgeschlossen (%s)",
                     kind["id"], kind["title"])
        except A2AFehler as e:
            log.warning("[import] Sidecar für %s nicht erreichbar: %s — "
                        "Fallback auf lokale Analyse", kind["id"], e)
            _fallback_lokale_analyse(wurzel_id, kind, tabellen, datei_pfad)
        except (ValueError, json.JSONDecodeError) as e:
            log.warning("[import] Ungültiges JSON vom Sidecar für %s: %s",
                        kind["id"], e)
            _setze_status(kind["id"], "fehler",
                          fehler=f"Sidecar lieferte ungültiges JSON: {e}")
        except Exception as e:  # noqa: BLE001
            log.warning("[import] Analyse für Phase %s fehlgeschlagen: %s",
                        kind["id"], e)
            _setze_status(kind["id"], "fehler",
                          fehler=f"Analyse fehlgeschlagen: {e}")


def _sequenzielle_analyse_lokal(wurzel_id: str, kinder: list[dict],
                                 datei_pfad: Path) -> None:
    """Lokale Analyse ohne Sidecar (§18.10.2) — Fallback.

    Mdbtools + LLM-Zusammenfassung direkt im App-Container.
    Bei Fehler: Kind als 'fehler' markieren, weiter mit nächstem.
    """
    for kind in kinder:
        tabellen = kind["data"].get("tabellen", [])
        if not tabellen:
            tabellen = kind["data"].get("schema", {}).get("tabellen", [])

        try:
            analyse = _analysiere_tabellen_lokal(datei_pfad, tabellen)
            beschreibung = _generiere_llm_zusammenfassung(
                kind["title"], tabellen, analyse)
            data = dict(kind["data"] or {})
            data.update({
                "tabellen": tabellen,
                "analyse_ergebnis": analyse,
                "import_status": "fertig",
            })
            storage.update_objekt(
                kind["id"],
                {"beschreibung": beschreibung, "data": data},
                user="ki", snapshot_action=snapshot_mod.AKTION_IMPORT,
            )
            log.info("[import] Lokale Analyse für Phase %s abgeschlossen (%s)",
                     kind["id"], kind["title"])
        except Exception as e:  # noqa: BLE001
            log.warning("[import] Analyse für Phase %s fehlgeschlagen: %s",
                        kind["id"], e)
            _setze_status(kind["id"], "fehler",
                          fehler=f"Lokale Analyse fehlgeschlagen: {e}")


def _analysiere_tabellen_lokal(datei_pfad: Path, tabellen: list[str]) -> dict:
    """Access-Tabelle mit mdbtools analysieren (lokal, kein Sidecar nötig).

    Returns: {"spalten": {...}, "zeilenzahlen": {...}, "beispieldaten": {...}}
    """
    ergebnis: dict = {"spalten": {}, "zeilenzahlen": {},
                       "beispieldaten": {}}

    if not tabellen or datei_pfad.suffix.lower() not in (".accdb", ".mdb"):
        return ergebnis

    for tab in tabellen[:20]:  # Max 20 Tabellen pro Kind (Performance)
        try:
            # Spalten via mdb-schema
            schema_text = _mdbtools_call(["mdb-schema", str(datei_pfad)])
            spalten = _parse_mdb_schema_tabelle(schema_text, tab)
            ergebnis["spalten"][tab] = spalten

            # Zeilenzahl via mdb-export
            out = _mdbtools_call(
                ["mdb-export", "-D", "%Y-%m-%d", str(datei_pfad), tab])
            zeilen = [z for z in out.splitlines() if z.strip()]
            ergebnis["zeilenzahlen"][tab] = max(0, len(zeilen) - 1)

            # Beispieldaten (erste 5 Zeilen)
            if len(zeilen) > 1:
                ergebnis["beispieldaten"][tab] = zeilen[:6]  # Header + 5 Zeilen
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            log.warning("[import] mdb-Analyse für %s fehlgeschlagen: %s",
                        tab, e)
            ergebnis["spalten"][tab] = []
            ergebnis["zeilenzahlen"][tab] = 0

    return ergebnis


def _parse_mdb_schema_tabelle(schema_text: str, tabelle: str) -> list[dict]:
    """Spalten einer Tabelle aus mdb-schema-Text extrahieren."""
    spalten: list[dict] = []
    # CREATE TABLE [name] ( ... );
    pattern = rf"CREATE\s+TABLE\s+\[{re.escape(tabelle)}\]\s*\((.*?)\);"
    match = re.search(pattern, schema_text, re.IGNORECASE | re.DOTALL)
    if not match:
        return spalten
    body = match.group(1)
    for col_match in re.finditer(
        r"\[([^\]]+)\]\s+(.*?)(?:,|\s*$)",
        body
    ):
        spalten.append({
            "name": col_match.group(1),
            "typ": col_match.group(2).strip(),
        })
    return spalten


def _extrahiere_json_aus_antwort(text: str) -> dict:
    """JSON-Objekt aus einer Sidecar-Antwort extrahieren (§18.16).

    Entfernt Markdown-Fences und findet das erste gültige JSON-Objekt.
    Wirft ValueError, wenn kein JSON gefunden wird.
    """
    text = text.strip()
    # Markdown-Fence entfernen: ```json ... ``` oder ``` ... ```
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    # Direkt parsen
    try:
        daten = json.loads(text)
        if isinstance(daten, dict):
            return daten
    except json.JSONDecodeError:
        pass
    # Erstes balanciertes {}-Objekt suchen
    start = text.find("{")
    while start != -1:
        tiefe = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                tiefe += 1
            elif text[i] == "}":
                tiefe -= 1
                if tiefe == 0:
                    try:
                        daten = json.loads(text[start:i + 1])
                        if isinstance(daten, dict):
                            return daten
                    except json.JSONDecodeError:
                        break
                    break
        start = text.find("{", start + 1)
    raise ValueError(f"Konnte kein JSON aus der Antwort extrahieren: "
                     f"{text[:200]!r}")


def _validiere_sidecar_json(daten: dict, theme_name: str) -> None:
    """Sidecar-JSON validieren (§18.16).

    Erwartete Struktur:
        {
          "beschreibung": str,
          "datenmodell_kinder": [{"title": str, "data": dict}, ...],
          "entscheidungstabellen": [{"title": str, "data": dict}, ...]
        }

    Wirft ValueError bei fehlenden Pflichtfeldern oder falschen Typen.
    """
    if "beschreibung" not in daten:
        raise ValueError(f"Sidecar-JSON für '{theme_name}' fehlt 'beschreibung'")
    if not isinstance(daten["beschreibung"], str):
        raise ValueError(f"Sidecar-JSON für '{theme_name}': "
                         f"'beschreibung' muss str sein, ist {type(daten['beschreibung']).__name__}")

    dm = daten.get("datenmodell_kinder", [])
    et = daten.get("entscheidungstabellen", [])
    if not isinstance(dm, list):
        raise ValueError(f"Sidecar-JSON für '{theme_name}': "
                         f"'datenmodell_kinder' muss list sein")
    if not isinstance(et, list):
        raise ValueError(f"Sidecar-JSON für '{theme_name}': "
                         f"'entscheidungstabellen' muss list sein")

    for i, kind in enumerate(dm):
        if not isinstance(kind, dict):
            raise ValueError(f"datenmodell_kinder[{i}] für '{theme_name}' "
                             f"ist kein dict: {type(kind).__name__}")
        if "title" not in kind:
            raise ValueError(f"datenmodell_kinder[{i}] für '{theme_name}' "
                             f"fehlt 'title'")
        if "data" not in kind:
            kind["data"] = {}  # Auto-Fix: leeres data-Dict

    for i, kind in enumerate(et):
        if not isinstance(kind, dict):
            raise ValueError(f"entscheidungstabellen[{i}] für '{theme_name}' "
                             f"ist kein dict: {type(kind).__name__}")
        if "title" not in kind:
            raise ValueError(f"entscheidungstabellen[{i}] für '{theme_name}' "
                             f"fehlt 'title'")
        if "data" not in kind:
            kind["data"] = {}  # Auto-Fix: leeres data-Dict


def _schreibe_sidecar_ergebnis(wurzel_id: str, kind: dict,
                                daten: dict, tabellen: list[str]) -> None:
    """Sidecar-JSON deterministisch in Objekte schreiben (§18.16).

    1. Kind-Objekt (konzept) mit neuer Beschreibung + import_status='fertig'
    2. datenmodell-Kinder unter dem konzept-Objekt anlegen
    3. entscheidungstabellen-Kinder unter dem konzept-Objekt anlegen
    """
    beschreibung = daten["beschreibung"].strip()[:500]

    # 1. Bestehendes Kind-Objekt aktualisieren
    data = dict(kind["data"] or {})
    data.update({
        "tabellen": tabellen,
        "import_status": "fertig",
        "analyse_ergebnis": {
            "datenmodell_kinder": len(daten.get("datenmodell_kinder", [])),
            "entscheidungstabellen": len(daten.get("entscheidungstabellen", [])),
        },
    })
    storage.update_objekt(
        kind["id"],
        {"beschreibung": beschreibung, "data": data},
        user="ki", snapshot_action=snapshot_mod.AKTION_IMPORT,
    )

    # 2. datenmodell-Kinder anlegen
    for dm_kind in daten.get("datenmodell_kinder", []):
        storage.neues_objekt(
            type_="datenmodell",
            title=dm_kind["title"][:100],
            parent=kind["id"],
            beschreibung=dm_kind.get("beschreibung", "")[:500],
            data={
                **(dm_kind.get("data") or {}),
                "import_status": "fertig",
                "quelle": "sidecar_json",
            },
        )

    # 3. entscheidungstabellen-Kinder anlegen
    for et_kind in daten.get("entscheidungstabellen", []):
        storage.neues_objekt(
            type_="entscheidungstabelle",
            title=et_kind["title"][:100],
            parent=kind["id"],
            beschreibung=et_kind.get("beschreibung", "")[:500],
            data={
                **(et_kind.get("data") or {}),
                "import_status": "fertig",
                "quelle": "sidecar_json",
            },
        )

    # DB-Sync (Task t_f0528629): Sidecar-Kinder in architecture_nodes spiegeln
    _db_sync_versuchen(wurzel_id)


def _fallback_lokale_analyse(wurzel_id: str, kind: dict,
                              tabellen: list[str], datei_pfad: Path) -> None:
    """Lokale Analyse für ein einzelnes Kind (wenn Sidecar ausfällt)."""
    try:
        analyse = _analysiere_tabellen_lokal(datei_pfad, tabellen)
        beschreibung = _generiere_llm_zusammenfassung(
            kind["title"], tabellen, analyse)
        data = dict(kind["data"] or {})
        data.update({
            "tabellen": tabellen,
            "analyse_ergebnis": analyse,
            "import_status": "fertig",
        })
        storage.update_objekt(
            kind["id"],
            {"beschreibung": beschreibung, "data": data},
            user="ki",
        )
        log.info("[import] Fallback-Analyse für %s erfolgreich", kind["id"])
    except Exception as e:  # noqa: BLE001
        log.warning("[import] Fallback-Analyse für %s fehlgeschlagen: %s",
                    kind["id"], e)
        _setze_status(kind["id"], "fehler",
                      fehler=f"Sidecar nicht erreichbar, lokale Analyse "
                             f"fehlgeschlagen: {e}")


def _generiere_llm_zusammenfassung(theme_name: str, tabellen: list[str],
                                    analyse: dict) -> str:
    """LLM-generierte semantische Zusammenfassung der Analyse.

    Nutzt den LLM-Call der App (nicht den Sidecar) für die Analyse.
    """
    from . import llm

    # Kompaktes Schema für den Prompt
    schema_kompakt = []
    for tab in tabellen[:10]:  # Max 10 Tabellen
        spalten = analyse.get("spalten", {}).get(tab, [])
        zeilen = analyse.get("zeilenzahlen", {}).get(tab, 0)
        col_names = [s["name"] for s in spalten[:8]]  # Max 8 Spalten
        schema_kompakt.append(f"- {tab} ({zeilen} Zeilen): {', '.join(col_names)}")

    prompt = f"""Analysiere die Access-Datenbank-Tabelle(n) für das Thema "{theme_name}".

Tabellen: {', '.join(tabellen)}

Schema-Übersicht:
{chr(10).join(schema_kompakt)}

Aufgabe: Schreibe eine kurze Analyse (2-4 Sätze) der Datenbankstruktur für "{theme_name}".
Fokussiere auf: Zweck der Tabelle(n), wichtige Felder, erkennbare Beziehungen/Workflows."""

    try:
        antwort = llm.chat([{"role": "user", "content": prompt}],
                           max_tokens=200)
        return antwort.strip()[:500]  # Max 500 Zeichen
    except llm.LLMFehler as e:
        log.warning("[import] LLM-Zusammenfassung fehlgeschlagen: %s", e)
        raise RuntimeError(
            f"LLM-Zusammenfassung fehlgeschlagen: {e}") from e


def _baue_sidecar_nachricht(wurzel_id: str, kind_id: str, theme_name: str,
                            tabellen: list[str], schema: dict | None,
                            datei_url: str, datei_name: str) -> str:
    """A2A-Nachricht für den Sidecar bauen (§18.16 — JSON-Response).

    Der Sidecar analysiert die angegebenen Tabellen und gibt das Ergebnis
    als STRIKTES JSON-Objekt im A2A-Response zurück — er schreibt NICHT
    selbst in die App-API (kein JWT-Callback). Das Backend validiert und
    legt die Objekte deterministisch an.

    Erwartetes JSON-Format im A2A-Response:
        {
          "beschreibung": "2–4 Sätze semantische Analyse des Themas",
          "datenmodell_kinder": [
            {"title": "Entität X", "beschreibung": "...",
             "data": {"spalten": [...], "beziehungen": [...]}},
            ...
          ],
          "entscheidungstabellen": [
            {"title": "Regel Y", "beschreibung": "...",
             "data": {"bedingungen": [...], "aktionen": [...]}},
            ...
          ]
        }
    """
    # Schema-Info als kompaktes JSON (nur relevante Tabellen)
    schema_info: dict = {}
    if schema:
        spalten = {t: schema.get("spalten", {}).get(t, [])
                   for t in tabellen if t in schema.get("spalten", {})}
        zeilenzahlen = {t: schema.get("zeilenzahlen", {}).get(t, 0)
                        for t in tabellen
                        if t in schema.get("zeilenzahlen", {})}
        schema_info = {"spalten": spalten, "zeilenzahlen": zeilenzahlen}
    schema_json = json.dumps(schema_info, ensure_ascii=False, indent=1)

    nachricht = f"""Du bist der Projekt-Analyst der KI-Entwicklungs-App.
Analysiere die Access-Datenbank für das Thema "{theme_name}".

TABELLEN FÜR DIESES THEMA: {', '.join(tabellen)}

SCHEMA DIESER TABELLEN:
{schema_json}

Falls du Beispieldaten brauchst, lade die Datei herunter:
  curl -sL -o /tmp/{datei_name} {datei_url}
und nutze mdbtools:
  mdb-export -D "%Y-%m-%d" /tmp/{datei_name} <tabellenname>

AUFGABE:
Analysiere Struktur, Felder, Status-Workflow und Beziehungen der Tabellen.
Antworte AUSSCHLIESSLICH mit einem JSON-Objekt im folgenden Format —
KEIN Text vor oder nach dem JSON, KEINE Markdown-Fences nötig:

{{
  "beschreibung": "2–4 Sätze semantische Analyse des Themas '{theme_name}': Zweck der Tabelle(n), wichtige Felder, erkennbare Beziehungen/Workflows.",
  "datenmodell_kinder": [
    {{
      "title": "Name der Entität oder des Datenmodells",
      "beschreibung": "Was ist das für eine Entität, ihre Rolle im System",
      "data": {{
        "spalten": [{{"name": "...", "typ": "..."}}],
        "zeilenzahl": 0,
        "beziehungen": ["Tabelle A → Tabelle B via Feld C"]
      }}
    }}
  ],
  "entscheidungstabellen": [
    {{
      "title": "Name der Regel oder Entscheidung",
      "beschreibung": "Welche Logik steckt dahinter",
      "data": {{
        "bedingungen": ["Feld X = Wert Y"],
        "aktionen": ["Status-Übergang Z"]
      }}
    }}
  ]
}}

REGELN:
- "beschreibung" ist PFLICHT (string, nicht leer).
- "datenmodell_kinder" und "entscheidungstabellen" sind Arrays, können leer sein ([]).
- Jedes Element braucht mindestens "title" (string); "beschreibung" und "data" sind optional.
- Erfinde KEINE datenmodell_kinder oder entscheidungstabellen, wenn die Tabellen keine hergeben.
- Lege KEINE Objekte in der App-API an — das Backend übernimmt das.
- Antworte NUR mit dem JSON-Objekt.

Thema: {theme_name}
Kind-Objekt-ID (Kontext): {kind_id}
Wurzel-ID (Kontext): {wurzel_id}
"""
    return nachricht


def _generiere_jwt_token() -> str:
    """JWT für den Sidecar generieren (24h gültig, System-User)."""
    import time
    import uuid
    from jose import jwt as jose_jwt
    from .auth import JWT_SECRET, JWT_ALGORITHM

    payload = {
        "sub": f"sidecar-{uuid.uuid4().hex[:8]}",
        "email": "sidecar@aistudio-prod.local",
        "name": "Sidecar-Import-Agent",
        "rolle": "admin",
        "exp": time.time() + 24 * 3600,
        "iat": time.time(),
    }
    return jose_jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


# ---------------------------------------------------------------- §18.12 COM

def extrahiere_com_objekte(datei_pfad: Path, *,
                           wurzel_id: str | None = None) -> dict | None:
    """Access-RE-Objekte extrahieren (§18.12, §18.22) — jetdb FIRST.

    Drei Ausführungspfade (§18.21 Phase 4, jetdb ist seit Umschicht der
    DEFAULT, COM ist der FALLBACK):

    0. **jetdb-Pfad (Primär, im Container):** Das Rust-CLI
       `/app/data/tools/jetdb/jetdb` parsed .accdb/.mdb nativ — kein Access,
       kein Windows nötig, läuft direkt im Linux-Container
       (`extrahiere_access_jetdb.extrahiere_alles`). Fallback-Trigger:
       ImportError (Binary fehlt) und RuntimeError/Verbindungs-ähnliche
       Fehler (jetdb exit != 0, Timeout).
    1. **A2A-Pfad (Docker-Container, COM):** Ist `A2A_EXEC_ENABLED` gesetzt
       UND `wurzel_id` bekannt, wird HermesLokal (A2A Port 9900) beauftragt,
       die Datei per COM zu öffnen und das JSON zurückzusenden.
    2. **Lokaler Subprocess-Pfad (Windows-Host, COM):** Direkter Aufruf von
       `extrahiere_access_com.py` via pywin32. Läuft NUR auf Windows mit
       installiertem MS Access. Im Docker-Container (Linux) wird graceful
       degradation praktiziert: None zurück, kein Fehler.

    Returns: {"forms": [...], "reports": [...], "macros": [...],
              "module": [...], "relations": [...], "vba_code": {...}}
    plus jetdb-Extras (tables, tables_schema, queries) oder None, wenn
    weder jetdb noch COM verfügbar oder Datei keine Access-DB.
    """
    if datei_pfad.suffix.lower() not in (".accdb", ".mdb"):
        return None

    # --- Pfad 0: jetdb im Container (DEFAULT) ---
    try:
        from .extrahiere_access_jetdb import extrahiere_alles
        ergebnis = extrahiere_alles(str(datei_pfad))
        log.info("[import] RE via jetdb: %d tabellen, %d forms, %d module "
                 "(%s)", len(ergebnis.get("tables", [])),
                 len(ergebnis.get("forms", [])),
                 len(ergebnis.get("module", [])), datei_pfad.name)
        return ergebnis
    except (ImportError, FileNotFoundError, Exception) as e:  # noqa: BLE001 - Fallback-Trigger
        log.warning("[import] jetdb-Extraktion fehlgeschlagen, Fallback COM: "
                    "%s: %s", type(e).__name__, e)

    # --- Pfad 1: A2A-Delegation an HermesLokal (§18.22, COM-Fallback) ---
    if wurzel_id:
        com_daten = _extrahiere_com_objekte_via_a2a(datei_pfad, wurzel_id)
        if com_daten is not None:
            return com_daten

    # --- Pfad 2: lokaler COM-Subprocess (§18.12, Windows-Host) ---
    return _extrahiere_com_objekte_lokal(datei_pfad)


def _extrahiere_com_objekte_via_a2a(datei_pfad: Path,
                                    wurzel_id: str) -> dict | None:
    """A2A-Task an HermesLokal: COM-Extraktion aus Docker heraus (§18.22)."""
    from . import a2a_client
    if not a2a_client.execution_aktiv():
        return None
    try:
        accdb_url = f"{app_url()}/api/import/{wurzel_id}/datei"
        jwt_token = _generiere_jwt_token()
        return_to = f"{app_url()}/api/import/{wurzel_id}/com-extras"
        return a2a_client.com_extract_via_hermeslokal(
            accdb_url=accdb_url,
            accdb_name=datei_pfad.name,
            jwt_token=jwt_token,
            return_to=return_to,
        )
    except Exception as e:  # noqa: BLE001
        log.info("[import] COM-A2A nicht verfügbar, fallback lokal: %s", e)
        return None


def _extrahiere_com_objekte_lokal(datei_pfad: Path) -> dict | None:
    """Lokale COM-Extraktion via pywin32 Subprocess (§18.12, Windows-Host)."""
    # COM läuft nur auf Windows — prüfe ob win32com importierbar ist
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        log.info("[import] COM-Extraktion übersprungen: pywin32 nicht installiert")
        return None

    # Extraktion im eigenen Prozess, um Access-COM sauber zu halten
    script = Path(__file__).resolve().parent / "extrahiere_access_com.py"
    cmd = [sys.executable, str(script), str(datei_pfad), "--vba"]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=300, check=True
        )
        return json.loads(result.stdout)
    except subprocess.CalledProcessError as e:
        log.warning("[import] COM-Extraktion fehlgeschlagen (exit %d): %s",
                    e.returncode, e.stderr[:200])
        return None
    except subprocess.TimeoutExpired:
        log.warning("[import] COM-Extraktion Timeout nach 300s")
        return None
    except json.JSONDecodeError as e:
        log.warning("[import] COM-Extraktion lieferte kein JSON: %s", e)
        return None
    except Exception as e:  # noqa: BLE001
        log.warning("[import] COM-Extraktion unerwartet fehlgeschlagen: %s", e)
        return None


def erstelle_com_kinder(wurzel_id: str, com_daten: dict) -> list[dict]:
    """Kind-Objekte aus COM-Extraktions-Ergebnis anlegen (§18.12).

    Legt folgende Kinder unter der Wurzel an:
    - "Forms & VBA-Logic" (Typ: konzept) — mit allen Forms + VBA-Code als Data
    - "Reports" (Typ: konzept) — mit allen Reports
    - "Macros" (Typ: konzept) — mit allen Macros
    - "VBA-Module" (Typ: konzept) — mit allen Modulen + Code
    - "Beziehungen (Relations)" (Typ: datenmodell) — mit allen Relations

    Returns: Liste der angelegten Kind-Objekte.
    """
    kinder: list[dict] = []

    if com_daten.get("forms"):
        kind = storage.neues_objekt(
            type_="konzept",
            title="Forms & VBA-Logic",
            parent=wurzel_id,
            beschreibung=f"COM-extrahierte Forms ({len(com_daten['forms'])})",
            data={
                "com_objekte": {"forms": com_daten["forms"]},
                "vba_code": {
                    k: v for k, v in com_daten.get("vba_code", {}).items()
                    if k.startswith("Form_")
                },
                "import_status": "fertig",
                "quelle": "win32com",
            },
        )
        kinder.append(kind)

    if com_daten.get("reports"):
        kind = storage.neues_objekt(
            type_="konzept",
            title="Reports",
            parent=wurzel_id,
            beschreibung=f"COM-extrahierte Reports ({len(com_daten['reports'])})",
            data={
                "com_objekte": {"reports": com_daten["reports"]},
                "import_status": "fertig",
                "quelle": "win32com",
            },
        )
        kinder.append(kind)

    if com_daten.get("macros"):
        kind = storage.neues_objekt(
            type_="konzept",
            title="Macros",
            parent=wurzel_id,
            beschreibung=f"COM-extrahierte Macros ({len(com_daten['macros'])})",
            data={
                "com_objekte": {"macros": com_daten["macros"]},
                "import_status": "fertig",
                "quelle": "win32com",
            },
        )
        kinder.append(kind)

    if com_daten.get("module"):
        kind = storage.neues_objekt(
            type_="konzept",
            title="VBA-Module",
            parent=wurzel_id,
            beschreibung=f"COM-extrahierte VBA-Module ({len(com_daten['module'])})",
            data={
                "com_objekte": {"module": com_daten["module"]},
                "vba_code": {
                    k: v for k, v in com_daten.get("vba_code", {}).items()
                    if not k.startswith("Form_")
                },
                "import_status": "fertig",
                "quelle": "win32com",
            },
        )
        kinder.append(kind)

    if com_daten.get("relations"):
        kind = storage.neues_objekt(
            type_="datenmodell",
            title="Beziehungen (Relations)",
            parent=wurzel_id,
            beschreibung=(
                f"COM-extrahierte Relations ({len(com_daten['relations'])})"
            ),
            data={
                "com_objekte": {"relations": com_daten["relations"]},
                "import_status": "fertig",
                "quelle": "win32com",
            },
        )
        kinder.append(kind)

    # DB-Sync (Task t_f0528629): COM-Kinder in architecture_nodes spiegeln
    _db_sync_versuchen(wurzel_id)
    return kinder


def _phasiert_import_laufen(wurzel_id: str, datei_pfad: Path) -> None:
    """Der phasierte Import-Flow (§18.10): Schema → Kinder → Sidecar-Calls.

    Läuft im Hintergrund-Thread (nicht blockierend für den Upload-Response).
    """
    try:
        # 1. Schema extrahieren
        schema = extrahiere_schema(datei_pfad)
        if schema is None:
            _setze_status(wurzel_id, "fehler",
                          fehler=f"Keine Access-Datei: {datei_pfad.name}")
            return

        # Schema am Wurzel-Objekt speichern
        try:
            obj = storage.lade_objekt(wurzel_id)
            data = dict(obj.get("data") or {})
            data["schema"] = schema
            storage.update_objekt(wurzel_id, {"data": data}, user="ki",
                              snapshot_action=snapshot_mod.AKTION_IMPORT)
        except storage.ObjektNichtGefunden:
            pass

        # 2. Kind-Objekte anlegen
        kinder = erstelle_phase_kinder(wurzel_id, schema)
        log.info("[import] Phasen-Kinder angelegt für Wurzel %s: %d Kinder",
                 wurzel_id, len(kinder))

        # 3. Lokale Analyse (§18.10.2) — statt A2A-Sidecar-Calls
        sequenzielle_sidecar_calls(wurzel_id, kinder, datei_pfad)

        # 4. COM-Extraktion (§18.12 + §18.22 A2A) — nach den Schema-Phasen
        com_daten = extrahiere_com_objekte(datei_pfad, wurzel_id=wurzel_id)
        if com_daten:
            com_kinder = erstelle_com_kinder(wurzel_id, com_daten)
            log.info("[import] COM-Kinder angelegt für Wurzel %s: %d Kinder",
                     wurzel_id, len(com_kinder))
            # COM-Daten auch am Wurzel-Objekt speichern
            try:
                obj = storage.lade_objekt(wurzel_id)
                data = dict(obj.get("data") or {})
                data["com_objekte"] = {
                    k: v for k, v in com_daten.items() if k != "vba_code"
                }
                data["vba_code_vorhanden"] = bool(com_daten.get("vba_code"))
                storage.update_objekt(wurzel_id, {"data": data}, user="ki",
                              snapshot_action=snapshot_mod.AKTION_IMPORT)
            except storage.ObjektNichtGefunden:
                pass
        else:
            log.info("[import] COM-Extraktion nicht verfügbar (Linux/Docker "
                     "oder kein Access) — nur mdbtools-Schema für %s",
                     wurzel_id)

        # 5. Wurzel-Status: verarbeitung (wird durch Sidecar-Calls aktualisiert).
        # Abschluss im Queue-Task (_import_laufen_body): setzt 'fertig', wenn
        # alle Phasen ohne import_fehler durchgelaufen sind. Direkt hier
        # 'fertig' waere zu frueh — die Analyse-Calls laufen asynchron weiter.

    except Exception as e:  # noqa: BLE001
        log.warning("[import] Phasierter Import fehlgeschlagen: %s", e)
        _setze_status(wurzel_id, "fehler",
                      fehler=f"Phasierter Import fehlgeschlagen: {e}")


# ---------------------------------------------------------------- §18.11 REA

def url_import_verarbeiten(url: str, user: str | None = None,
                           workspace_id: str | None = None) -> dict:
    """URL-Import (§18.11): Sidecar analysiert eine Website mit REA.

    Erstellt ein Wurzel-Objekt vom Typ 'idee' und beauftragt den Sidecar,
    die Website mit REA-Tools zu analysieren (Page-Structure, Scripts,
    Network, API-Endpoints).

    user/workspace_id (Task t_f0528629): Projekt-Owner + DB-Sync-Ziel.

    Returns: {"wurzel_id": str, "status": "processing", "url": str}
    """
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    wurzel = storage.neues_objekt(
        type_="idee",
        title=f"Website Reverse Engineering: {url}",
        beschreibung=f"URL-Import von {url} am {jetzt}. "
                     f"Analyse mit REA (Reverse Engineer Anything).",
        user=user or "user",
        data={
            "import_quelle": url,
            "import_url": url,  # Für den Download-Endpoint
            "import_datum": jetzt,
            "import_status": "verarbeitung",
            "import_typ": "url",
            "import_workspace_id": workspace_id,
        },
    )

    # DB-Sync (Task t_f0528629) — idempotent, fehlerisoliert
    _db_sync_versuchen(wurzel["id"], workspace_id=workspace_id, user_id=user)

    _sidecar_beauftragen_url(wurzel["id"], url)

    return {
        "wurzel_id": wurzel["id"],
        "status": "processing",
        "url": url,
    }


def quellcode_import_verarbeiten(pfad: str, user: str | None = None,
                                 workspace_id: str | None = None) -> dict:
    """Quellcode-Import (§18.11): Sidecar analysiert ein Quellcode-Verzeichnis.

    Erstellt ein Wurzel-Objekt vom Typ 'idee' und beauftragt den Sidecar,
    das Verzeichnis mit REA-Tools zu analysieren (Module, Copy-Books,
    Programme, Dependencies).

    user/workspace_id (Task t_f0528629): Projekt-Owner + DB-Sync-Ziel.

    Returns: {"wurzel_id": str, "status": "processing", "pfad": str}
    """
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    pfad_obj = Path(pfad)
    wurzel = storage.neues_objekt(
        type_="idee",
        title=f"Quellcode Reverse Engineering: {pfad_obj.name}",
        beschreibung=f"Quellcode-Import von {pfad} am {jetzt}. "
                     f"Analyse mit REA (Reverse Engineer Anything).",
        user=user or "user",
        data={
            "import_quelle": str(pfad),
            "import_pfad": str(pfad_obj),
            "import_datum": jetzt,
            "import_status": "verarbeitung",
            "import_typ": "quellcode",
            "import_workspace_id": workspace_id,
        },
    )

    # DB-Sync (Task t_f0528629) — idempotent, fehlerisoliert
    _db_sync_versuchen(wurzel["id"], workspace_id=workspace_id, user_id=user)

    _sidecar_beauftragen_quellcode(wurzel["id"], pfad_obj)

    return {
        "wurzel_id": wurzel["id"],
        "status": "processing",
        "pfad": str(pfad_obj),
    }


def _sidecar_beauftragen_url(wurzel_id: str, url: str) -> None:
    """A2A-Task für URL-Analyse an den Sidecar senden (§18.11)."""
    from . import a2a_client
    if not a2a_client.aktiv():
        log.info("[import] Sidecar deaktiviert — URL %s wurde nur "
                 "registriert, keine Verarbeitung.", url)
        return
    thread = threading.Thread(
        target=_sidecar_auftrag_laufen_url, args=(wurzel_id, url),
        name=f"import-url-{wurzel_id}", daemon=True)
    thread.start()


def _sidecar_auftrag_laufen_url(wurzel_id: str, url: str) -> None:
    """URL-Analyse-Aufruf an den Sidecar (§18.11).

    Der Sidecar nutzt REA `inspect_web_page` oder `analyze_web_bundle`
    um die Website zu analysieren. Die Nachricht enthält die URL und
    die notwendigen REA-Befehle.
    """
    from . import a2a_client
    jwt_token = _generiere_jwt_token()

    nachricht = f"""Du bist der Reverse-Engineering-Analyst der KI-Entwicklungs-App.
Analysiere die Website {url} mit REA-Tools (Reverse Engineer Anything).

URL: {url}

REA-ANALYSE (Website):
1. Starte einen Browser und navigiere zur URL (Playwright/CDP).
2. Erfasse die Page-Structure:
   rea inspect_web_page <endpoint> <targetId>
3. Erfasse Scripts und Module:
   rea analyze_web_bundle <endpoint> <targetId>
4. Erfasse Network-Traffic:
   rea inspect_web_network_capture <har_file>
5. Extrahiere API-Endpoints aus den JavaScript-Quellen.

AUFGABE:
1. Führe die REA-Analyse für die Website durch.
2. Erstelle Kind-Objekte unter der Wurzel {wurzel_id} in der KI-Entwicklungs-App:
   - "Frontend-Struktur" (konzept): DOM-Struktur, Komponenten, Routing
   - "JavaScript-Module" (code): Gefundene JS-Module mit Imports/Exports
   - "API-Endpoints" (code): Alle gefundenen REST/GraphQL-Endpoints
   - "Network-Capture" (datenmodell): Request/Response-Schemas
   - data.import_status: "fertig" am Ende setzen
3. Aktualisiere die Wurzel:
   PATCH {app_url()}/api/objekte/{wurzel_id}
   Authorization: Bearer {jwt_token}
   Body: {{"data": {{"import_status": "fertig", "rea_ergebnis": "..."}}}}

JWT-TOKEN: {jwt_token}

WICHTIG:
- Nutze die REA-Tools, die dir als MCP-Server zur Verfügung stehen.
- Wenn kein Browser verfügbar ist, dokumentiere das in der Analyse.
- Jede gefundene Komponente wird ein eigenes code- oder konzept-Objekt.

Wurzel-ID: {wurzel_id}
"""

    try:
        a2a_client.sende(nachricht, meta={
            "wurzel_id": wurzel_id,
            "url": url,
            "app_url": app_url(),
            "import_typ": "url",
        })
        log.info("[import] URL-Sidecar für Wurzel %s beauftragt (%s)",
                 wurzel_id, url)
    except Exception as e:  # noqa: BLE001
        log.warning("[import] URL-Sidecar-Beauftragung fehlgeschlagen: %s", e)
        _setze_status(wurzel_id, "fehler",
                      fehler=f"URL-Sidecar-Beauftragung fehlgeschlagen: {e}")


def _sidecar_beauftragen_quellcode(wurzel_id: str, pfad: Path) -> None:
    """A2A-Task für Quellcode-Analyse an den Sidecar senden (§18.11)."""
    from . import a2a_client
    if not a2a_client.aktiv():
        log.info("[import] Sidecar deaktiviert — Quellcode %s wurde nur "
                 "registriert, keine Verarbeitung.", pfad)
        return
    thread = threading.Thread(
        target=_sidecar_auftrag_laufen_quellcode, args=(wurzel_id, pfad),
        name=f"import-quellcode-{wurzel_id}", daemon=True)
    thread.start()


def _sidecar_auftrag_laufen_quellcode(wurzel_id: str, pfad: Path) -> None:
    """Quellcode-Analyse-Aufruf an den Sidecar (§18.11).

    Der Sidecar analysiert das Quellcode-Verzeichnis mit REA-Tools.
    Für Natural-Quellcode: statische Analyse der Module, Copy-Books, Programme.
    """
    from . import a2a_client
    jwt_token = _generiere_jwt_token()

    nachricht = f"""Du bist der Reverse-Engineering-Analyst der KI-Entwicklungs-App.
Analysiere das Quellcode-Verzeichnis {pfad} mit REA-Tools.

PFAD: {pfad}

REA-ANALYSE (Quellcode):
1. Für JavaScript/TypeScript-Projekte:
   rea analyze_javascript_application {pfad} --format json
2. Für Natural-Quellcode (Software AG):
   - Liste alle *.NS* Dateien (Programme, Subroutinen, Copy-Books)
   - Analysiere die Modul-Struktur und Abhängigkeiten
   - Extrahiere Datendefinitionen (Data-Areas, Parameters)
3. Für generische Verzeichnisse:
   rea extract_artifact {pfad} /tmp/extracted_{pfad.name}
   rea analyze_javascript_application /tmp/extracted_{pfad.name}

AUFGABE:
1. Führe die REA-Analyse für das Quellcode-Verzeichnis durch.
2. Erstelle Kind-Objekte unter der Wurzel {wurzel_id}:
   - "Module & Programme" (code): Alle gefundenen Module/Programme
   - "Copy-Books & Includes" (code): Wiederverwendbare Code-Teile
   - "Datendefinitionen" (datenmodell): Record-Layouts, Data-Areas
   - "Abhängigkeiten" (konzept): Aufruf-Graph, Import-Beziehungen
   - data.import_status: "fertig" am Ende setzen
3. Aktualisiere die Wurzel:
   PATCH {app_url()}/api/objekte/{wurzel_id}
   Authorization: Bearer {jwt_token}
   Body: {{"data": {{"import_status": "fertig", "rea_ergebnis": "..."}}}}

JWT-TOKEN: {jwt_token}

WICHTIG:
- Nutze die REA-Tools, die dir als MCP-Server zur Verfügung stehen.
- Für Natural-Quellcode: nutze REA-Tools soweit möglich, ergänze mit
  manueller Analyse der Dateien wenn nötig.
- Jede gefundene Komponente wird ein eigenes code- oder konzept-Objekt.

Wurzel-ID: {wurzel_id}
"""

    try:
        a2a_client.sende(nachricht, meta={
            "wurzel_id": wurzel_id,
            "pfad": str(pfad),
            "app_url": app_url(),
            "import_typ": "quellcode",
        })
        log.info("[import] Quellcode-Sidecar für Wurzel %s beauftragt (%s)",
                 wurzel_id, pfad)
    except Exception as e:  # noqa: BLE001
        log.warning("[import] Quellcode-Sidecar-Beauftragung fehlgeschlagen: %s", e)
        _setze_status(wurzel_id, "fehler",
                      fehler=f"Quellcode-Sidecar-Beauftragung fehlgeschlagen: {e}")


# ---------------------------------------------------------------- Queue (Phase 3.1)


def _phasiert_import_synchron(datei_pfad: Path) -> str:
    """Queue-Variante des phasierten Imports (Phase 3.1): läuft als arq-Job
    im Worker (Konzept §19.9) statt als Daemon-Thread im API-Prozess.

    Nimmt die bereits gespeicherte Datei, legt das Wurzel-Objekt an und
    durchläuft den phasierten Flow (§18.10) synchron. Returns: wurzel_id.
    """
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    wurzel = storage.neues_objekt(
        type_="idee",
        title=f"Reverse Engineering: {datei_pfad.name}",
        beschreibung=f"Importiert von {datei_pfad.name} am {jetzt}. "
                     f"Datei: {datei_pfad.name}",
        data={
            "import_quelle": datei_pfad.name,
            "import_pfad": str(datei_pfad),
            "import_datum": jetzt,
            "import_status": "verarbeitung",
        },
    )
    _phasiert_import_laufen(wurzel["id"], datei_pfad)
    return wurzel["id"]


async def queue_import_bei_uploads(datei_name: str, user_id: str) -> dict:
    """Upload-Endpoint-Helfer: .accdb/.mdb-Import in die arq-Queue stellen.

    Falls REDIS_URL nicht gesetzt ist (Gradual Migration), wird der alte
    Thread-Pfad genutzt (None zurückgegeben).
    """
    from . import queue as queue_mod

    if not queue_mod.QUEUE_ENABLED:
        return None
    ergebnis = await queue_mod.queue_import(str(UPLOADS_DIR / datei_name),
                                            user_id, ".accdb")
    return ergebnis


async def queue_import_laufen(wurzel_id: str, dateipfad: str, user_id: str,
                              prio: str | None = None) -> dict:
    """Upload-Endpoint-Helfer (Phase 3.2): phasierten Analyse-Flow auf einer
    bereits angelegten Wurzel in die arq-Queue stellen (§18.10/§19.9).

    Falls REDIS_URL nicht gesetzt ist (Gradual Migration), wird NICHS gequeued
    (None zurueckgegeben) — der Endpoint startet die Analyse dann direkt.
    """
    from . import queue as queue_mod

    if not queue_mod.QUEUE_ENABLED:
        return None
    return await queue_mod.queue_import_laufen(
        wurzel_id, dateipfad, user_id, prio=prio)


# ==============================================================================
# Re-Import -> EAM DB-Sync (Task t_f0528629)
#
# Der Re-Import legte bisher NUR Dateisystem-Objekte (objekt.json +
# objekte_index) an - die zugehoerigen DB-Knoten in architecture_nodes fehlten,
# weshalb importierte Projekte in EAM-Inventory/Diagrams unsichtbar waren.
# Diese Sektion spiegel jeden Import-Teilbaum in den Workspace-Datenspeicher:
#
# - 1:1 Objekt-Typ -> node_type, Layer LAYER_2_EXECUTION (Klasse D, 'PLAN')
# - deterministische DB-IDs: uuid5(Namespace, workspace_id + Objekt-ID) ->
#   Idempotenz via PK-Konflikt (ON CONFLICT DO NOTHING)
# - hierarchy_path = root.{ws_short}.reimport.{node_id.hex}[.child.hex...]
# - Fehler isolation: ein DB-Ausfall stoppt den Import NIE (wie Sidecar-Ausfall);
#   der FS-Teil des Imports bleibt in jedem Fall voll funktionsfaehig
# ==============================================================================

# Namespace fuer deterministische DB-IDs (task t_f0528629).
_RE_SYNC_NAMESPACE = uuid.UUID("c1a7bf0e-70b3-4f52-9ad4-8f1a9d76b1ea")

# Objekt-Typen, die als LAYER_2_EXECUTION-Knoten gespiegelt werden
# (identisch zur chk_layer_type_consistency-Whitelist / layer_map in eam.py).
_E2_NODE_TYPES = frozenset({
    "idee", "attribut", "konzept", "design", "prozess",
    "entscheidungstabelle", "datenmodell", "modul", "code", "test",
})


def _ist_uuid(wert: object) -> bool:
    if not isinstance(wert, str):
        return False
    try:
        uuid.UUID(wert)
    except ValueError:
        return False
    return True


def _db_node_id(workspace_id: str, objekt_id: str) -> uuid.UUID:
    """Deterministische DB-ID eines FS-Objekts im Workspace (idempotent)."""
    return uuid.uuid5(_RE_SYNC_NAMESPACE, f"{workspace_id}:{objekt_id}")


def _ltree_kuerzel(schema_name: str) -> str:
    """Workspace-Kurzname aus dem Schema-Namen (julyve_ws_xxx -> xxx)."""
    kurz = (schema_name or "").removeprefix("julyve_ws_") or "ws"
    return "".join(c if (c.isalnum() or c == "_") else "_" for c in kurz)


async def _sync_verbindung():
    """Eigene asyncpg-Connection (NICHT der globale Pool - fremde Loops!).

    Der Sync laeuft via storage._pg_laeuft in einem eigenen Loop/Executor-
    Thread. Der globale database._pool ist an den Loop des Servers gebunden -
    wer ihn aus einem fremden Loop benutzt, baut den Pool kaputt ("bound to
    a different event loop"). Konvention wie storage._pg_verbindung.
    """
    import asyncpg

    from . import database

    con = await asyncpg.connect(dsn=database._dsn(), timeout=3)
    try:
        if database.PG_SCHEMA and database._gueltiges_schema(database.PG_SCHEMA):
            await con.execute(
                f'SET search_path TO "{database.PG_SCHEMA}", public')
    except Exception:  # noqa: BLE001 - Connection sauber schliessen
        await con.close()
        raise
    return con


async def _ws_schema_lesen(con, ws_id: str) -> str | None:
    """Schema-Name fuer einen Workspace (Registry-Lookup OHNE globalen Pool).

    None = Workspace existiert nicht in der Registry (kein Fallback in das
    Shared-Schema - der Import-Datensatz soll nie versehentlich wandern).
    Bekannter Workspace ohne schema_name -> julyve_enterprise (Phase-1-Regel).
    """
    from . import database

    row = await con.fetchrow(
        "SELECT COALESCE(schema_name, '') AS schema_name "
        "FROM julyve_enterprise.workspaces "
        "WHERE id = $1::uuid AND deleted_at IS NULL", ws_id)
    name = (row["schema_name"] if row else "").strip()
    if not name:
        return database._SHARED_DATA_SCHEMA if row else None
    if not database.workspace_schema_gueltig(name):
        return database._SHARED_DATA_SCHEMA if row else None
    return name


async def _ws_fuer_user_lesen(con, user_id: str) -> str | None:
    """Ersten (aesten) nicht-oeffentlichen Workspace des Users ermitteln.

    Der Import-Endpoint kennt den Frontend-Aktiv-Workspace nicht - wir
    nehmen die aelteste nicht-public-Membership als Ziel. Explizite
    workspace_id-Parameter haben immer Vorrang.
    """
    import asyncpg

    rows = await con.fetch(
        "SELECT wm.workspace_id::text AS wid "
        "FROM julyve_enterprise.workspace_memberships wm "
        "JOIN julyve_enterprise.workspaces w ON w.id = wm.workspace_id "
        "WHERE wm.user_id = $1 AND w.deleted_at IS NULL "
        "AND COALESCE(w.tier, '') <> 'public' "
        "ORDER BY w.created_at LIMIT 1", user_id)
    return rows[0]["wid"] if rows else None


async def _node_anlegen(con, schema: str, ws_id: str, ws_uuid: uuid.UUID,
                        db_id: uuid.UUID, pfad: str, typ: str, name: str,
                        beschreibung: str, props: dict,
                        user_uuid: uuid.UUID | None) -> bool:
    """Einen DB-Knoten anlegen. False = existierte schon (skip)."""
    import json as _json

    row = await con.fetchrow(
        f'SELECT hierarchy_path::text AS pfad '
        f'FROM "{schema}".architecture_nodes '
        "WHERE workspace_id = $1 AND id = $2", ws_uuid, db_id)
    if row is not None:
        return False
    await con.execute(
        f'INSERT INTO "{schema}".architecture_nodes '
        "  (id, workspace_id, node_type, layer, name, description, "
        "   hierarchy_path, status, lx_state, properties, "
        "   created_by, updated_by) "
        "VALUES ($1, $2, $3, 'LAYER_2_EXECUTION', $4, $5, "
        "        $6::ltree, 'PLAN', 'DRAFT', $7::jsonb, $8, $8) "
        "ON CONFLICT (workspace_id, id) DO NOTHING",
        db_id, ws_uuid, typ, name, beschreibung, pfad,
        _json.dumps(props), user_uuid)
    return True


async def _sync_teilbaum(con, schema: str, ws_id: str, ws_uuid: uuid.UUID,
                         kurz: str, objekt: dict, parent_pfad: str | None,
                         stats: dict, user_uuid: uuid.UUID | None,
                         tiefe: int = 0) -> None:
    """FS-Objekt (+ Teilbaum) nach architecture_nodes spiegeln (idempotent)."""
    if tiefe > 24:
        stats["gescheitert"] += 1
        stats["fehler"].append("Baumtiefe > 24 abgebrochen")
        return
    oid = str(objekt.get("id") or "")
    if not oid:
        return
    typ = str(objekt.get("type") or "").strip().lower()
    if typ not in _E2_NODE_TYPES:
        # Kein E2-Typ (z. B. EAM-Typen) -> kein DB-Knoten (bewusst kein Fehler)
        stats["uebersprungen"] += 1
        return

    data = objekt.get("data") or {}
    props = {"import_objekt_id": oid, "import_source": "re_import"}
    if data.get("import_status"):
        props["import_status"] = str(data["import_status"])
    if data.get("import_quelle"):
        props["import_quelle"] = str(data["import_quelle"])
    if data.get("import_typ"):
        props["import_typ"] = str(data["import_typ"])

    db_id = _db_node_id(ws_id, oid)
    pfad = (f"{parent_pfad}.{db_id.hex}" if parent_pfad
            else f"root.{kurz}.reimport.{db_id.hex}")
    titel = str(objekt.get("title") or oid)[:200]
    beschreibung = str(objekt.get("beschreibung") or "")[:500]

    try:
        neu = await _node_anlegen(con, schema, ws_id, ws_uuid, db_id,
                                  pfad, typ, titel, beschreibung,
                                  props, user_uuid)
    except Exception as e:  # noqa: BLE001 - ein Knoten stoppt nie den Rest
        stats["gescheitert"] += 1
        stats["fehler"].append(f"{oid}: {type(e).__name__}: {e}")
        log.warning("[import] DB-Knoten fuer %s fehlgeschlagen: %s", oid, e)
        return
    if neu:
        stats["erstellt"] += 1
    else:
        stats["uebersprungen"] += 1

    for kid in objekt.get("children") or []:
        try:
            kind_obj = storage.lade_objekt(kid)
        except storage.ObjektNichtGefunden:
            continue
        await _sync_teilbaum(con, schema, ws_id, ws_uuid, kurz, kind_obj,
                             pfad, stats, user_uuid, tiefe + 1)


async def _sync_lauf(root_id: str, ws_id: str, user_id: str | None) -> dict:
    """Async-Kern von sync_filesystem_to_db (eigene Connection)."""
    con = await _sync_verbindung()
    try:
        schema = await _ws_schema_lesen(con, ws_id)
        if schema is None:
            return {"status": "workspace_unbekannt", "workspace_id": ws_id}
        ws_uuid = uuid.UUID(ws_id)
        kurz = _ltree_kuerzel(schema)
        user_uuid = uuid.UUID(user_id) if _ist_uuid(user_id or "") else None

        # RLS-GUCs (Belt-and-Braces; die Sync-Connection ist DB-Owner/BYPASSRLS)
        await con.execute(
            "SELECT set_config('app.current_workspace_id', $1, false)", ws_id)
        await con.execute(
            "SELECT set_config('app.is_agentic_session', $1, false)", "true")

        wurzel = storage.lade_objekt(root_id)
        stats: dict = {"gescannt": 0, "erstellt": 0, "uebersprungen": 0,
                       "gescheitert": 0, "fehler": []}
        await _sync_teilbaum(con, schema, ws_id, ws_uuid, kurz, wurzel,
                             None, stats, user_uuid)
        stats["gescannt"] = (stats["erstellt"] + stats["uebersprungen"]
                             + stats["gescheitert"])
        return {
            "status": "ok", "workspace_id": ws_id, "schema": schema,
            **stats,
        }
    finally:
        await con.close()


def _sync_ziel_aufloesen(root_id: str, workspace_id: str | None,
                         user_id: str | None) -> tuple[str | None,
                                                       str | None, dict | None]:
    """Workspace + User fuer den DB-Sync aufloesen.

    Workspace-Aufloesung (Vorrang nach oben):
      1. Parameter workspace_id
      2. data.import_workspace_id am Wurzel-Objekt (vom Import gesetzt)
      3. Membership des Users (aeltester nicht-public Workspace)

    Returns: (workspace_id | None, user_id | None, status-dict | None).
    status-dict ist gesetzt, wenn der Sync nicht laufen kann/soll.
    """
    if not (config.PG_ENABLED and storage._pg_bereit()):
        return None, None, {"status": "ohne_pg", "erstellt": 0,
                            "uebersprungen": 0}
    try:
        wurzel = storage.lade_objekt(root_id)
    except storage.ObjektNichtGefunden:
        return None, None, {"status": "wurzel_fehlt", "root_id": root_id}

    data = wurzel.get("data") or {}
    ws = (str(workspace_id or "").strip()
          or str(data.get("import_workspace_id") or "").strip())
    uid = (str(user_id or "").strip() or str(wurzel.get("user") or "").strip())
    if not ws and _ist_uuid(uid):
        ws = _ws_aus_membership(uid) or ""

    if not ws:
        return None, None, {"status": "kein_workspace", "root_id": root_id,
                            "hint": "workspace_id angeben oder "
                                    "User-Membership anlegen"}
    if not _ist_uuid(ws):
        return None, None, {"status": "ungueltiges_workspace",
                            "workspace_id": ws}
    return ws, (uid or None), None


def sync_filesystem_to_db(root_id: str, workspace_id: str | None = None,
                          user_id: str | None = None) -> dict:
    """FS-Teilbaum eines Re-Imports nach architecture_nodes spiegeln.

    Task t_f0528629: idempotent - bereits vorhandene Knoten (deterministische
    uuid5-ID aus workspace_id + Objekt-ID) werden uebersprungen. Der Aufruf
    ist immer gefahrlos: kein PG, unbekannter Workspace oder Ausfaelle
    liefern einen Status-Report statt Exceptions.

    Returns: {"status": "ok|ohne_pg|kein_workspace|wurzel_fehlt|...",
              "workspace_id", "schema", "gescannt", "erstellt",
              "uebersprungen", "gescheitert", "fehler"}
    """
    ws, uid, status = _sync_ziel_aufloesen(root_id, workspace_id, user_id)
    if status is not None:
        return status
    try:
        return _db_sync_ausfuehren(root_id, ws, uid)
    except storage._PGNichtVerfuegbar as e:
        return {"status": "pg_fehler", "workspace_id": ws, "fehler": str(e)}


def _ws_aus_membership(user_id: str) -> str | None:
    """Ersten nicht-public Workspace des Users via DB ermitteln (oder None)."""
    if not (config.PG_ENABLED and storage._pg_bereit()):
        return None

    async def _lauf() -> str | None:
        con = await _sync_verbindung()
        try:
            return await _ws_fuer_user_lesen(con, user_id)
        finally:
            await con.close()

    try:
        return storage._pg_laeuft(_lauf)
    except storage._PGNichtVerfuegbar:
        return None


def _db_sync_ausfuehren(root_id: str, workspace_id: str,
                        user_id: str | None) -> dict:
    """Sync-Lauf ausfuehren (wartet auf das Ergebnis, kann raisen)."""
    erg = storage._pg_laeuft(_sync_lauf, root_id, workspace_id, user_id)
    if erg.get("status") == "ok":
        log.info("[import] DB-Sync %s: %d erstellt / %d geskippt (%s)",
                 root_id, erg["erstellt"], erg["uebersprungen"],
                 erg.get("schema"))
    return erg


def _db_sync_versuchen(wurzel_id: str, workspace_id: str | None = None,
                       user_id: str | None = None) -> dict | None:
    """DB-Sync mit der vollen Workspace-Aufloesung anstossen - NIEMALS raisen.

    Wird nach jedem FS-Objekt-Anlegen im Import aufgerufen (Wurzel, Phasen,
    Sidecar-/COM-Kinder). Alle Fehler -> Log-Warning + None. Ohne
    aufloesbaren Workspace wird bewusst NICHTS geschrieben (kein Raten).
    """
    try:
        erg = sync_filesystem_to_db(wurzel_id, workspace_id, user_id)
        if isinstance(erg, dict) and erg.get("status") not in (
                "ok", "ohne_pg", "kein_workspace"):
            log.info("[import] DB-Sync %s: %s", wurzel_id,
                     json.dumps(erg, default=str)[:300])
        return erg if isinstance(erg, dict) else None
    except Exception as e:  # noqa: BLE001 - DB-Sync darf nie fehlschlagen
        log.warning("[import] DB-Sync fuer %s fehlgeschlagen: %s",
                    wurzel_id, e)
        return None
