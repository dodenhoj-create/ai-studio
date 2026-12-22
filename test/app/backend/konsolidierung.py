# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Konsolidierung: RE-Analyse-Fragmente -> EIN Gesamtkonzept (Kanban t_2610834f).

Die RE-Pipeline erzeugt fragmentierte Analyse-Objekte unter der Wurzel
(Konzept-/Thema-Fragmente vom Typ 'konzept', Entitaeten vom Typ
'datenmodell', COM-Fundstuecke ...). Diese Datei liest ALLE Nachkommen der
Wurzel, gruppiert sie nach Typ, baut daraus EINEN LLM-Prompt und laesst
(Sidecar via A2A oder direktes LLM) ein konsolidiertes Architekturkonzept
(Gesamtkonzept) daraus erzeugen. Das Ergebnis wird deterministic als EIN
konzept-Knoten unter der Wurzel angelegt (DB-Index + Dateisystem via
storage.neues_objekt).

Fehlerbehandlung: bei malformed JSON (nicht parsebares/nicht validierbares
Ergebnis) wird mit dem naechsten Versuch neu gefragt: erster Versuch ueber
den Sidecar (falls aktiv), Fallback/Versuche 2..n direkt ueber das LLM.
"""
import json
import logging
import threading
import time

from . import storage
from . import snapshots as snapshot_mod

log = logging.getLogger(__name__)

# Wunschinhalte des Gesamtkonzepts (Kanban t_2610834f).
KONSOLIDIERUNG_FELDER = [
    "kern_entitaeten", "hauptbeziehungen", "workflows",
    "tech_stack", "forms", "architektur",
]

# data-Schluessel, die im Prompt NICHT landen (zu gross / Code-Body).
_AUSGESCHLOSSENE_DATA_SCHLUESSEL = {
    "vba_code", "code", "code_objekte", "generierter_code",
    "import_pfad", "pfad", "konsolidierung_status",
    "konsolidierung_fehler", "konsolidierung_konzept_id",
}

# Zeichen-Budget: Fragment-Summary und Gesamtprompt-Body kappen, damit der
# Prompt auch bei grossen Baeumen (viele COM-Objekte) handhabbar bleibt.
_MAX_FRAGMENT_ZEICHEN = 1500
_MAX_PROMPT_ZEICHEN = 60000

# Wie oft bei malformed JSON nachgefragt wird (inkl. erstem Versuch).
MAX_VERSUCHE = 3


class KonsolidierungsFehler(Exception):
    """Konsolidierung konnte kein valides Gesamtkonzept erzeugen."""


# ---------------------------------------------------------- Fragment-Sammlung

def sammle_fragmente(wurzel_id: str) -> dict[str, list[dict]]:
    """Alle Nachkommen der Wurzel lesen und nach Typ gruppieren.

    Die Wurzel selbst kommt nicht in die Gruppen - nur ihre Nachkommen
    (direkte Kinder UND deren Kinder). Reihenfolge der Typen: alphabetisch
    (deterministisch fuer Tests und Prompts).
    """
    try:
        wurzel = storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise

    gruppe: dict[str, list[dict]] = {}

    def _durchlaufen(oid: str) -> None:
        obj = None
        if oid != wurzel_id:
            try:
                obj = storage.lade_objekt(oid)
            except storage.ObjektNichtGefunden:
                return
        kinder = (obj or wurzel).get("children") or []
        for kid in kinder:
            try:
                kind = storage.lade_objekt(kid)
            except storage.ObjektNichtGefunden:
                continue
            gruppe.setdefault(kind.get("type") or "unbekannt", []).append(kind)
            _durchlaufen(kind["id"])

    _durchlaufen(wurzel_id)
    return {t: gruppe[t] for t in sorted(gruppe)}


def _kuerze_wert(wert, tiefe: int = 0):
    """Wert fuer den Prompt kuerzen (Strings/Listen/Dicts begrenzen)."""
    if isinstance(wert, str):
        return wert[:600]
    if isinstance(wert, (int, float, bool)) or wert is None:
        return wert
    if isinstance(wert, list):
        if tiefe >= 3:
            return f"[{len(wert)} Eintraege gekuerzt]"
        gek = [_kuerze_wert(w, tiefe + 1) for w in wert[:30]]
        if len(wert) > 30:
            gek.append(f"... {len(wert) - 30} weitere")
        return gek
    if isinstance(wert, dict):
        if tiefe >= 3:
            return f"[{len(wert)} Schluessel gekuerzt]"
        return {
            str(k)[:100]: _kuerze_wert(v, tiefe + 1)
            for k, v in list(wert.items())[:40]
        }
    return str(wert)[:600]


def _fragment_summary(obj: dict) -> str:
    """Kompakte Text-Zusammenfassung eines Fragment-Objekts."""
    data = obj.get("data") or {}
    kompakt = {
        str(k): _kuerze_wert(v)
        for k, v in data.items()
        if k not in _AUSGESCHLOSSENE_DATA_SCHLUESSEL
    }
    teile = [f"  - Titel: {obj.get('title', '')}"]
    if obj.get("beschreibung"):
        teile.append(f"    Beschreibung: {str(obj['beschreibung'])[:600]}")
    if kompakt:
        try:
            teile.append("    Daten: " + json.dumps(
                kompakt, ensure_ascii=False)[:_MAX_FRAGMENT_ZEICHEN])
        except (TypeError, ValueError):
            teile.append(f"    Daten: {str(kompakt)[:_MAX_FRAGMENT_ZEICHEN]}")
    return "\n".join(teile)


# ------------------------------------------------------------------- Prompt

def baue_prompt(wurzel: dict, gruppe: dict[str, list[dict]]) -> str:
    """Einen Konsolidierungs-Prompt aus allen Fragment-Gruppen bauen."""
    anzahl = sum(len(v) for v in gruppe.values())
    kopf = (
        "Du bist Software-Architekt bei der KI-gestuetzten Application-"
        f"Moderne. Erstelle aus {anzahl} Analyse-Fragmenten eines Reverse-"
        "Engineerings EIN konsolidiertes Architekturkonzept (Gesamtkonzept) "
        "fuer die Applikation. \n"
        f"Wurzel-Objekt: {wurzel.get('title', '')}\n\n"
        "Aufgabe: Verbinde die Erkenntnisse aus allen Fragmenten zu einem "
        "runden Ganzen. Verwende ALLE Fragmente (auch mehrere Fragmente des "
        "gleichen Typs) und vereine widersprechende Aussagen. Liefere: "
        "kern_entitaeten (Kern-Entitaet mit Rolle/Beschreibung), "
        "hauptbeziehungen (welche Entitaet wie mit welcher verwandt), "
        "workflows (Geschaeftsprozesse/Workflows mit Schritten), "
        "tech_stack (Technologien: Datenbank, Sprache, Framework, "
        "Integrationen), forms (Formulare/Oberflaechen mit Zweck) und "
        "architektur (Text: Architektur-Muster, Schichten, Module).\n\n"
        "Antworte NUR mit einem JSON-Objekt (kein Text sonst):\n"
        "{\n"
        '  "titel": "Gesamtkonzept: <Applikationsname>",\n'
        '  "beschreibung": "<2-5 Saetze: Was fuer eine Applikation ist es, '
        'wofuer steht die Architektur>",\n'
        '  "kern_entitaeten": [{"name": "...", "beschreibung": "..."}],\n'
        '  "hauptbeziehungen": [{"von": "...", "zu": "...", "art": "..."}],\n'
        '  "workflows": [{"name": "...", "schritte": ["...", "..."]}],\n'
        '  "tech_stack": ["..."],\n'
        '  "forms": [{"name": "...", "zweck": "..."}],\n'
        '  "architektur": "<Absatz zur Gesamt-Architektur>"\n'
        "}\n\n"
        "Die Analyse-Fragmente:\n"
    )
    teile: list[str] = []
    budget = _MAX_PROMPT_ZEICHEN - len(kopf)
    for typ, objekte in gruppe.items():
        block_kopf = f"\n## Typ {typ} ({len(objekte)} Fragmente)\n"
        if budget - len(block_kopf) <= 0:
            teile.append("\n[Weitere Fragment-Gruppen wegen Prompt-Groesse "
                         "gekuerzt]")
            break
        teile.append(block_kopf)
        budget -= len(block_kopf)
        for obj in objekte:
            summary = _fragment_summary(obj)
            if budget - len(summary) <= 0:
                teile.append("[Weitere Fragmente dieses Typs wegen "
                             "Prompt-Groesse gekuerzt]")
                break
            teile.append(summary)
            budget -= len(summary) + 1
    return kopf + "\n".join(teile)


# ------------------------------------------------------------ LLM / Sidecar

def _frage_sidecar(prompt: str) -> dict:
    """Gesamtkonzept ueber denSidecar (A2A) erfragen und JSON extrahieren."""
    from . import a2a_client
    if not a2a_client.aktiv():
        raise KonsolidierungsFehler("Sidecar deaktiviert")
    ergebnis = a2a_client.sende(prompt, meta={"import_typ": "konsolidierung"})
    return llm_antwort_aus_text(ergebnis["text"])


def _frage_llm(prompt: str) -> dict:
    """Gesamtkonzept direkt per LLM erfragen (JSON erzwungen)."""
    from . import config
    from . import llm as llm_mod
    inhalt = llm_mod.chat(
        [{"role": "user", "content": prompt}],
        max_tokens=llm_mod.LLM_MAX_TOKENS_GEN,
        model=config.LLM_MODEL_CHAT)
    return llm_antwort_aus_text(inhalt)


def llm_antwort_aus_text(text: str) -> dict:
    """JSON aus einer Antwort (LLM oder Sidecar) extrahieren."""
    from . import llm as llm_mod
    return llm_mod.chat_json_aus_text(text)


VALIDE_LISTENFELDER = {
    "kern_entitaeten", "hauptbeziehungen", "workflows",
    "tech_stack", "forms",
}


def validiere_konzept(daten: dict) -> dict:
    """Konsolidierungs-JSON validieren; wirft KonsolidierungsFehler bei
    malformed/inkompletten Antworten (loest den Retry aus).

    Pflicht: beschreibung (nicht leer) UND mindestens ein Eintrag in
    kern_entitaeten oder workflows. Listenfelder werden auf Listen
    normalisiert (einzelner Wert -> Liste).
    """
    if not isinstance(daten, dict):
        raise KonsolidierungsFehler(
            f"Antwort ist kein JSON-Objekt: {str(daten)[:200]!r}")
    beschreibung = str(daten.get("beschreibung") or "").strip()
    if not beschreibung:
        raise KonsolidierungsFehler("Antwort ohne beschreibung")
    felder: dict = {}
    for feld in KONSOLIDIERUNG_FELDER:
        wert = daten.get(feld)
        if feld in VALIDE_LISTENFELDER:
            if wert is None:
                wert = []
            elif not isinstance(wert, list):
                wert = [wert]
            wert = [e for e in wert if e]
            felder[feld] = wert
        else:
            felder[feld] = (
                str(wert).strip() if wert is not None else "")
    if not felder["kern_entitaeten"] and not felder["workflows"]:
        raise KonsolidierungsFehler(
            "Antwort ohne kern_entitaeten und ohne workflows")
    felder["titel"] = str(daten.get("titel") or "").strip()
    felder["beschreibung"] = beschreibung
    return felder


# ------------------------------------------------------------ Konsolidierung

def konsolidiere_objekte(wurzel_id: str, *, max_versuche: int = MAX_VERSUCHE,
                         user: str = "ki") -> dict:
    """Alle RE-Fragmente der Wurzel konsolidieren -> EIN Gesamtkonzept.

    Ablauf: Fragmente sammeln (nach Typ gruppiert) -> Prompt bauen ->
    Versuch 1 via Sidecar (falls aktiv), Retry-Versuche direkt per LLM ->
    JSON validieren (bei malformed JSON: Retry) -> konzept-Knoten via
    storage.neues_objekt() unter der Wurzel anlegen (DB-Index + Dateisystem).

    Returns: {"status", "konzept", "fragmente_pro_typ", "quellen",
              "versuche"}.
    Raises: KonsolidierungsFehler, wenn kein Versuch valides JSON lieferte;
            storage.ObjektNichtGefunden bei unbekannter Wurzel.
    """
    from . import a2a_client
    from . import llm as _llm

    wurzel = storage.lade_objekt(wurzel_id)
    gruppe = sammle_fragmente(wurzel_id)
    anzahl = sum(len(v) for v in gruppe.values())
    if anzahl == 0:
        raise KonsolidierungsFehler(
            "Keine Analyse-Fragmente unter der Wurzel: " + wurzel_id)
    log.info("[konsolidierung] %s: %d Fragmente in %d Typen",
             wurzel_id, anzahl, len(gruppe))

    # v010 §06: Metering-Context (workspace aus der Wurzel auflösen)
    _llm.set_metering_context(
        user_id=user, workspace_id=wurzel.get("workspace_id"),
        quelle="konsolidierung", referenz=wurzel_id)
    try:
        return _konsolidiere_body(wurzel_id, wurzel, gruppe,
                                  max_versuche=max_versuche)
    finally:
        _llm.clear_metering_context()


def _konsolidiere_body(wurzel_id: str, wurzel: dict, gruppe: dict, *,
                       max_versuche: int) -> dict:
    """Konsolidierungs-Loop (läuft im gesetzten Metering-Context)."""
    from . import a2a_client

    prompt = baue_prompt(wurzel, gruppe)
    sidecar_moeglich = bool(a2a_client.aktiv())

    letzter_fehler: Exception | None = None
    for versuch in range(1, max_versuche + 1):
        # Versuch 1: Sidecar (falls verfuegbar), danach direktes LLM.
        quelle = "sidecar" if (sidecar_moeglich and versuch == 1) else "llm"
        try:
            if quelle == "sidecar":
                felder = _frage_sidecar(prompt)
            else:
                felder = _frage_llm(prompt)
            felder = validiere_konzept(felder)
            break
        except Exception as e:  # noqa: BLE001 - Retry bei jedem Fehler-Art
            letzter_fehler = e
            log.warning("[konsolidierung] Versuch %d via %s fehlgeschlagen: "
                        "%s", versuch, quelle, e)
            continue
    else:
        raise KonsolidierungsFehler(
            f"Keine valide Konsolidierungs-Antwort nach {max_versuche} "
            f"Versuchen (letzter Fehler: {letzter_fehler})")

    titel = felder["titel"] or f"Gesamtkonzept: {wurzel.get('title', '')}"
    konzept = storage.neues_objekt(
        type_="konzept",
        title=titel[:120],
        parent=wurzel_id,
        beschreibung=felder["beschreibung"][:1000],
        data={
            **{f: felder[f] for f in KONSOLIDIERUNG_FELDER},
            "quelle": "konsolidierung",
            "import_status": "fertig",
            "fragmente_pro_typ": {t: len(v) for t, v in gruppe.items()},
            "fragment_anzahl": anzahl,
            "modell": quelle,
        },
        user=user,
    )
    log.info("[konsolidierung] %s: Gesamtkonzept %s angelegt (%d Fragmente, "
             "%d Versuche, Quelle=%s)", wurzel_id, konzept["id"], anzahl,
             versuch, quelle)
    return {
        "status": "fertig",
        "konzept": konzept,
        "fragmente_pro_typ": {t: len(v) for t, v in gruppe.items()},
        "quellen": anzahl,
        "versuche": versuch,
        "quelle": quelle,
    }


# ------------------------------------------------------- Hintergrund-Thread

def _status_setzen(wurzel_id: str, felder: dict) -> None:
    """Status-Felder am Wurzel-Objekt mergen (kein Snapshot-Fluten)."""
    obj = storage.lade_objekt(wurzel_id)
    data = dict(obj.get("data") or {})
    data.update(felder)
    storage.update_objekt(wurzel_id, {"data": data}, user="ki",
                          snapshot_action=snapshot_mod.AKTION_IMPORT)


def konsolidierung_hintergrund(wurzel_id: str) -> None:
    """konsolidiere_objekte im Hintergrund-Thread ausfuehren + Status am
    Wurzel-Objekt vermerken (konsolidierung_status)."""
    try:
        ergebnis = konsolidiere_objekte(wurzel_id)
        _status_setzen(wurzel_id, {
            "konsolidierung_status": "fertig",
            "konsolidierung_konzept_id": ergebnis["konzept"]["id"],
            "konsolidierung_fehler": None,
        })
    except Exception as e:  # noqa: BLE001 - Thread-Fehler nie weiterwerfen
        log.warning("[konsolidierung] Hintergrund-Konsolidierung fuer %s "
                    "fehlgeschlagen: %s", wurzel_id, e)
        try:
            _status_setzen(wurzel_id, {
                "konsolidierung_status": "fehler",
                "konsolidierung_fehler": str(e)[:500],
            })
        except Exception:  # noqa: BLE001
            log.exception("[konsolidierung] Fehler-Status nicht schreibbar "
                          "(%s)", wurzel_id)


def starte_konsolidierung(wurzel_id: str) -> dict:
    """Status am Wurzel-Objekt setzen + Hintergrund-Thread starten."""
    obj = storage.lade_objekt(wurzel_id)
    status = (obj.get("data") or {}).get("konsolidierung_status")
    if status == "gestartet":
        return {"wurzel_id": wurzel_id, "status": "laeuft_bereits"}
    _status_setzen(wurzel_id, {
        "konsolidierung_status": "gestartet",
        "konsolidierung_gestartet_am": time.strftime(
            "%Y-%m-%dT%H:%M:%S", time.localtime()),
    })
    thread = threading.Thread(
        target=konsolidierung_hintergrund, args=(wurzel_id,),
        name=f"konsolidierung-{wurzel_id}", daemon=True)
    thread.start()
    return {"wurzel_id": wurzel_id, "status": "gestartet"}
