# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Projekt-Chat (Konzept §18.7): die KI sieht das GESAMTE Projekt.

Unterschied zum Objekt-Chat (`generator.objekt_chat`): dort ist der Kontext ein
Objekt samt Vorfahren, hier ist es das komplette Projekt — alle Objekte rekursiv
plus die Kanban-Tasks. Damit kann die KI Zusammenhänge erklären, Empfehlungen
geben und neue Tasks vorschlagen, die der User im Board bestätigt.

Seit §18.5 Schritt 3 liefert der Chat zusätzlich **strukturierte Aktionen**
(`navigate`, `expand`, `collapse`, `create_child`, `create_task`, `highlight`),
die das Frontend ausführt und im Canvas visualisiert. Jede Aktion wird vor der
Auslieferung gegen den Projekt-Kontext validiert; eine ungültige Aktion wird
verworfen, nicht die ganze Antwort.
"""
import json
import logging

from . import a2a_client, config, storage
from .llm import LLMFehler, chat_json, chat_json_aus_text
from .models import TYPEN, ZEICHEN_JE_TOKEN

logger = logging.getLogger(__name__)

# Ab dieser Länge wird eine Beschreibung im Projekt-Kontext gekürzt — sonst
# sprengt ein großes Projekt das Prompt-Budget, ohne dass die KI mehr sieht.
BESCHREIBUNG_MAX = 400
# Obergrenze für die Zahl der Objekte im Prompt (Sicherheitsnetz bei Riesenprojekten).
OBJEKTE_MAX = 400

# Woher die Antwort kam: direkter LLM-Call oder A2A-Sidecar (Konzept §18.2).
QUELLE_LLM = "ollama-cloud"
QUELLE_A2A = "sidecar-a2a"

# Aktionen der KI (Konzept §18.5) — genau diese Arten darf der Chat liefern.
AKTION_ARTEN = ("navigate", "expand", "collapse", "create_child",
                "create_task", "highlight")
# Obergrenze: mehr Aktionen als das kann kein UI sinnvoll anzeigen.
AKTIONEN_MAX = 8
# Höchstzahl der Nodes in einer highlight-Aktion.
HIGHLIGHT_MAX = 20


def _kurz(text: str | None, max_len: int = BESCHREIBUNG_MAX) -> str:
    t = (text or "").strip()
    if len(t) <= max_len:
        return t
    return t[:max_len].rstrip() + " …"


def projekt_objekte(projekt_id: str) -> list[dict]:
    """Alle Objekte des Projekts flach, in Baum-Reihenfolge (Projekt zuerst)."""
    return storage.projekt_teilbaum(projekt_id)


def _objekt_eintrag(obj: dict) -> dict:
    return {
        "id": obj["id"],
        "typ": obj["type"],
        "titel": obj["title"],
        "status": obj["status"],
        "parent": obj.get("parent"),
        "links": obj.get("links") or [],
        "beschreibung": _kurz(obj.get("beschreibung")),
        "daten": obj.get("data") or {},
    }


def projekt_kontext(projekt_id: str) -> dict:
    """Kompakter Projekt-Snapshot für Prompt, API und Frontend-Anzeige.

    Rückgabe: {
      "projekt": {id,title,beschreibung},
      "objekte": [ ... ],            # flach, für den Prompt
      "anzahl_objekte": int,
      "tasks": [ ... ],
      "anzahl_tasks": int,
      "tokens": int,                 # geschätzte Prompt-/Verfeinerungs-Tokens
      "prompt_json": str             # fertig serialisierter Block für den Prompt
    }
    """
    projekt = storage.lade_objekt(projekt_id)          # ObjektNichtGefunden
    objekte = projekt_objekte(projekt_id)
    eintraege = [_objekt_eintrag(o) for o in objekte[:OBJEKTE_MAX]]
    tasks = storage.kanban_tasks(projekt_id)

    prompt_block = {
        "projekt": {
            "id": projekt["id"],
            "titel": projekt["title"],
            "status": projekt["status"],
            "beschreibung": _kurz(projekt.get("beschreibung"), 1200),
        },
        "objekte": eintraege,
        "kanban_tasks": [
            {"id": t["id"], "titel": t["titel"], "status": t["status"],
             "objekt_id": t.get("objekt_id"),
             "beschreibung": _kurz(t.get("beschreibung"))}
            for t in tasks
        ],
    }
    prompt_json = json.dumps(prompt_block, ensure_ascii=False, indent=1)

    # Token-Schätzung: Objekt-Subtree-Summe (models.TOKEN_KOSTEN je Typ) ist die
    # Untergrenze; der tatsächlich serialisierte Prompt-Block ist maßgeblich.
    geschaetzt = max(
        storage.schaetze_tokens(projekt_id)["tokens"],
        len(prompt_json) // ZEICHEN_JE_TOKEN,
    )
    return {
        "projekt": {k: projekt.get(k) for k in ("id", "type", "title", "status",
                                                "beschreibung")},
        "objekte": eintraege,
        "anzahl_objekte": len(objekte),
        "tasks": tasks,
        "anzahl_tasks": len(tasks),
        "tokens": geschaetzt,
        "prompt_json": prompt_json,
    }


SYSTEM_PROMPT = (
    "Du bist der Projekt-Manager im Tool 'KI-Entwicklung'. Du überblickst das "
    "gesamte Projekt: seine Objekte (Idee, Konzept, HLD, Prozesse, "
    "Entscheidungstabellen, Module, Code, Tests) und die Kanban-Tasks. "
    "Antworte auf Deutsch, präzise und konkret. Du kannst Tasks vorschlagen, "
    "Zusammenhänge erklären, Lücken und Widersprüche benennen und Empfehlungen "
    "für den nächsten Schritt geben. Zusätzlich kannst du dem Nutzer die "
    "Oberfläche steuern: Objekte im Canvas hervorheben, zu einem Objekt "
    "navigieren, Zweige auf-/zuklappen und Objekte anlegen — nutze das, wenn "
    "es deine Antwort greifbarer macht."
)

# Antwort-Format: Text + Task-Vorschläge (der User bestätigt sie im Board) +
# optionale Canvas-Aktionen (Konzept §18.5, Schritt 3).
ANTWORT_SCHEMA = """Antworte AUSSCHLIESSLICH mit validem JSON in genau dieser Form:
{
  "antwort": "<deine Antwort als Markdown-Text>",
  "vorgeschlagene_tasks": [
    {"titel": "<kurzer Task-Titel>",
     "beschreibung": "<1-3 Sätze, was zu tun ist>",
     "objekt_id": "<id des betroffenen Objekts oder null>"}
  ],
  "aktionen": [
    {"aktion": "navigate", "node": "<objekt-id>"},
    {"aktion": "expand", "node": "<objekt-id>"},
    {"aktion": "collapse", "node": "<objekt-id>"},
    {"aktion": "highlight", "nodes": ["<objekt-id>", "..."], "reason": "<warum>"},
    {"aktion": "create_child", "parent": "<objekt-id>", "type": "konzept",
     "title": "<Titel>", "beschreibung": "<optional>"},
    {"aktion": "create_task", "titel": "<Task-Titel>",
     "beschreibung": "<1-2 Sätze>", "objekt_id": "<id oder null>"}
  ]
}
Regeln für 'vorgeschlagene_tasks':
- 0 bis 4 Einträge. Nur wenn deine Antwort tatsächlich neue Arbeit vorschlägt.
- Bei reiner Erklärung/Frage bleibt die Liste leer ([]).
- 'objekt_id' MUSS eine der oben genannten Objekt-IDs sein (oder null).
- Keine Duplikate bereits vorhandener Tasks.
Regeln für 'aktionen':
- 0 bis 5 Einträge. Nutze Aktionen NUR, wenn sie dem User wirklich helfen —
  z. B. damit er das beschriebene Problem direkt sieht. Bei reiner Erklärung
  bleibt die Liste leer ([]).
- 'node'/'parent'/'nodes' MÜSSEN echte Objekt-IDs aus dem Projekt-JSON oben sein.
- Reihenfolge wird eingehalten: erst aufklappen, dann navigieren.
- 'create_child' nur, wenn der User ausdrücklich ein neues Objekt will.
- Bei 'highlight' immer ein kurzes 'reason' mitgeben (wird im UI angezeigt).
- Alle Aktions-Typen, die du nicht brauchst, lässt du weg (kein null-Platzhalter)."""


def _nutzer_prompt(kontext: dict, nachricht: str,
                   verlauf: list[dict] | None = None) -> str:
    """Der eigentliche User-Block: Projekt-JSON + Verlauf + Antwort-Schema."""
    letzte = (verlauf or [])[-8:]
    verlauf_text = "\n".join(
        f"{m.get('role', 'user')}: {str(m.get('text', ''))[:600]}"
        for m in letzte if isinstance(m, dict))
    return (
        f"Hier ist das gesamte Projekt (JSON):\n{kontext['prompt_json']}\n\n"
        + (f"Bisheriger Chat-Verlauf:\n{verlauf_text}\n\n" if verlauf_text else "")
        + f"{ANTWORT_SCHEMA}\n\n"
        f"Nachricht des Nutzers: {nachricht}"
    )


def _normalisiere(antwort: dict, kontext: dict) -> tuple[str, list[dict]]:
    """LLM-/Sidecar-JSON in (Antworttext, bereinigte Task-Vorschläge) überführen.

    Objekt-IDs werden gegen den Projekt-Kontext validiert, Duplikate zu
    bestehenden Tasks verworfen — egal, welche Quelle (LLM oder Sidecar) die
    Vorschläge geliefert hat.
    """
    text = str(antwort.get("antwort") or "").strip()
    if not text:
        # Kein Klartext-Feld: die Rohantwort als Text retten statt 502 zu werfen.
        text = json.dumps(antwort, ensure_ascii=False)

    gueltige_ids = {o["id"] for o in kontext["objekte"]}
    vorhandene_titel = {t["titel"].strip().lower() for t in kontext["tasks"]}
    vorschlaege = []
    for v in (antwort.get("vorgeschlagene_tasks") or [])[:4]:
        if not isinstance(v, dict):
            continue
        titel = str(v.get("titel") or "").strip()
        # Duplikate: gegen bestehende Kanban-Tasks UND gegen Vorschläge, die
        # dieselbe Antwort schon gemacht hat (sonst zwei identische Karten).
        if not titel or titel.lower() in vorhandene_titel:
            continue
        vorhandene_titel.add(titel.lower())
        oid = v.get("objekt_id")
        if not isinstance(oid, str) or oid not in gueltige_ids:
            oid = None
        vorschlaege.append({
            "titel": titel[:120],
            "beschreibung": str(v.get("beschreibung") or "").strip(),
            "objekt_id": oid,
        })
    return text, vorschlaege


def _aktion(art: str, quelle: str, **felder) -> dict:
    """Eine validierte Aktion in der Form, die das Frontend erwartet (§18.5).

    `bestaetigt=False` markiert Aktionen mit Seiteneffekt (create_child,
    create_task): sie werden im UI als Karte bestätigt oder — bei aktivem
    Auto-Execute — sofort ausgeführt. Nur-Lese-Aktionen (navigate, expand,
    collapse, highlight) sind gefahrlos und laufen ohne Bestätigung.
    """
    aktion = {"aktion": art, "quelle": quelle, "bestaetigt": False}
    aktion.update(felder)
    return aktion


def _aktionen(roh: dict, kontext: dict, vorschlaege: list[dict],
              quelle: str) -> tuple[list[dict], list[str]]:
    """Strukturierte Aktionen aus der KI-Antwort bauen und validieren (§18.5).

    Quelle der Aktionen sind zwei Stellen derselben Antwort:
    - `vorgeschlagene_tasks` → je Vorschlag eine 'create_task'-Aktion (das
      bestehende Verhalten: der User bestätigt den Vorschlag im Board).
    - `aktionen` → freie Canvas-Aktionen der KI (navigate/expand/collapse/
      create_child/create_task/highlight).

    Validierung (ungültige Aktionen werden **gefiltert, nicht blockiert**):
    - navigate/expand/collapse: `node` muss ein Objekt des Projekts sein
    - create_child: `parent` muss im Projekt liegen, `type` ein bekannter
      Objekt-Typ, `title` nicht leer
    - create_task: `titel` nicht leer (Duplikate bestehender Tasks fliegen raus)
    - highlight: `nodes` nicht leer, ungültige IDs einzeln entfernt
    Alles Unbekannte (fremde Aktionsnamen, falsche Typen) fällt weg.

    Rückgabe: (Aktionen, Liste der verworfenen Aktionen mit Grund)
    """
    gueltige_ids = {o["id"] for o in kontext["objekte"]}
    vorhandene_titel = {t["titel"].strip().lower() for t in kontext["tasks"]}

    aktionen: list[dict] = []
    verworfen: list[str] = []

    def _node_id(wert) -> str | None:
        """Node-ID prüfen: muss ein String sein und im Projekt existieren."""
        if not isinstance(wert, str) or wert not in gueltige_ids:
            return None
        return wert

    def _titel_bekannt(titel: str) -> bool:
        return titel.strip().lower() in vorhandene_titel

    # 1) Task-Vorschläge → create_task (Bestätigung im Board, wie bisher)
    for v in vorschlaege:
        vorhandene_titel.add(v["titel"].strip().lower())
        aktionen.append(_aktion("create_task", quelle, titel=v["titel"],
                                beschreibung=v["beschreibung"],
                                objekt_id=v["objekt_id"]))

    # 2) Freie Aktionen der KI
    for eintrag in (roh.get("aktionen") or []):
        if len(aktionen) >= AKTIONEN_MAX:
            verworfen.append(f"Obergrenze von {AKTIONEN_MAX} Aktionen erreicht")
            break
        if not isinstance(eintrag, dict):
            verworfen.append("Aktion ist kein Objekt")
            continue
        art = str(eintrag.get("aktion") or "").strip().lower()
        if art not in AKTION_ARTEN:
            verworfen.append(f"unbekannte Aktion: {art or '(leer)'}")
            continue

        if art in ("navigate", "expand", "collapse"):
            node = _node_id(eintrag.get("node"))
            if not node:
                verworfen.append(f"{art}: unbekannter node "
                                 f"{eintrag.get('node')!r}")
                continue
            aktionen.append(_aktion(art, quelle, node=node))

        elif art == "highlight":
            rohe = eintrag.get("nodes")
            if not isinstance(rohe, list):
                verworfen.append("highlight: 'nodes' ist kein Array")
                continue
            nodes = []
            for n in rohe[:HIGHLIGHT_MAX]:
                gid = _node_id(n)
                if gid and gid not in nodes:
                    nodes.append(gid)
            if not nodes:
                verworfen.append("highlight: kein gültiger Node")
                continue
            aktionen.append(_aktion(
                "highlight", quelle, nodes=nodes,
                reason=str(eintrag.get("reason") or "").strip()[:300]))

        elif art == "create_child":
            parent = _node_id(eintrag.get("parent"))
            typ = str(eintrag.get("type") or "").strip().lower()
            titel = str(eintrag.get("title") or "").strip()
            if not parent:
                verworfen.append(f"create_child: unbekannter parent "
                                 f"{eintrag.get('parent')!r}")
                continue
            if typ not in TYPEN:
                verworfen.append(f"create_child: unbekannter Typ {typ!r}")
                continue
            if not titel:
                verworfen.append("create_child: leerer Titel")
                continue
            aktionen.append(_aktion(
                "create_child", quelle, parent=parent, type=typ,
                titel=titel[:120],
                beschreibung=str(eintrag.get("beschreibung") or "").strip()))

        elif art == "create_task":
            titel = str(eintrag.get("titel") or eintrag.get("title") or "").strip()
            if not titel or _titel_bekannt(titel):
                verworfen.append(f"create_task: leerer oder doppelter Titel "
                                 f"{titel!r}")
                continue
            vorhandene_titel.add(titel.lower())
            objekt_id = _node_id(eintrag.get("objekt_id"))
            aktionen.append(_aktion(
                "create_task", quelle, titel=titel[:120],
                beschreibung=str(eintrag.get("beschreibung") or "").strip(),
                objekt_id=objekt_id))

    return aktionen[:AKTIONEN_MAX], verworfen


def _projekt_chat_a2a(kontext: dict, nachricht: str,
                      verlauf: list[dict] | None = None) -> dict:
    """Projekt-Chat über den Hermes-Sidecar (A2A/JSON-RPC, Konzept §18.6).

    Der kontextId wird bewusst pro Nachricht neu vergeben (im Client): der
    Sidecar zählt Turns je kontextId und lehnt nach A2A_MAX_PINGPONG_TURNS ab —
    der Verlauf steckt ohnehin vollständig im Prompt.
    """
    auftrag = (
        f"{SYSTEM_PROMPT}\n\n"
        f"Du erhältst unten das Projekt-JSON. Arbeite NUR mit diesem Kontext "
        f"(du musst nichts nachschlagen); ein Aufruf der App-API ist dafür nicht "
        f"nötig.\n\n{_nutzer_prompt(kontext, nachricht, verlauf)}"
    )
    ergebnis = a2a_client.sende(auftrag)
    return {"antwort": ergebnis["text"], "quelle": QUELLE_A2A,
            "sidecar": {"agent": ergebnis.get("agent"),
                        "task_id": ergebnis.get("task_id"),
                        "context_id": ergebnis.get("context_id")}}


def projekt_chat(projekt_id: str, nachricht: str,
                 verlauf: list[dict] | None = None) -> dict:
    """Projekt-Chat: Projekt-JSON in den Prompt, Antwort + Task-Vorschläge zurück.

    `verlauf` ist der bisherige Verlauf aus dem Frontend (Liste von
    {"role": "user"|"assistant", "text": "..."}) — wird auf die letzten 8
    Nachrichten begrenzt, damit der Prompt nicht unbegrenzt wächst.

    Routing (Konzept §18.2): Ist `A2A_SIDECAR_ENABLED` gesetzt, geht die Anfrage
    an den Hermes-Sidecar (A2A). Schlägt das fehl — Sidecar down, Timeout,
    Anti-Loop-Abbruch oder unparsebares Ergebnis —, fällt der Aufruf auf den
    direkten LLM-Call zurück; `quelle` und `warnung` benennen das im Response.
    """
    kontext = projekt_kontext(projekt_id)
    warnung: str | None = None
    roh: dict | None = None
    quelle = QUELLE_LLM
    sidecar_info: dict | None = None

    if config.A2A_SIDECAR_ENABLED:
        try:
            sidecar = _projekt_chat_a2a(kontext, nachricht, verlauf)
        except a2a_client.A2AFehler as e:
            warnung = f"Sidecar nicht verfügbar, direkter LLM-Call: {e}"
            logger.warning("Projekt-Chat %s: %s", projekt_id, warnung)
        else:
            try:
                roh = chat_json_aus_text(sidecar["antwort"])
                quelle = sidecar["quelle"]
                sidecar_info = sidecar.get("sidecar")
            except LLMFehler as e:
                warnung = (f"Sidecar-Antwort ohne verwertbares JSON, direkter "
                           f"LLM-Call: {e}")
                logger.warning("Projekt-Chat %s: %s", projekt_id, warnung)

    if roh is None:
        roh = chat_json([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _nutzer_prompt(kontext, nachricht, verlauf)},
        ], model=config.LLM_MODEL_CHAT)

    text, vorschlaege = _normalisiere(roh, kontext)
    aktionen, verworfene = _aktionen(roh, kontext, vorschlaege, quelle)
    if verworfene:
        logger.info("Projekt-Chat %s: %d ungültige Aktion(en) gefiltert: %s",
                    projekt_id, len(verworfene), "; ".join(verworfene[:5]))
    ergebnis = {
        "antwort": text,
        "vorgeschlagene_tasks": vorschlaege,
        # Konzept §18.5: strukturierte Aktionen — das Frontend führt sie aus
        # (navigate/expand/collapse/highlight sofort, create_* nach Bestätigung).
        "aktionen": aktionen,
        "quelle": quelle,
        "kontext": {
            "anzahl_objekte": kontext["anzahl_objekte"],
            "anzahl_tasks": kontext["anzahl_tasks"],
            "tokens": kontext["tokens"],
        },
    }
    if verworfene:
        # Kein Fehler, nur Diagnose: der Chat bleibt nutzbar, auch wenn die KI
        # eine Aktion auf ein fremdes Objekt gebaut hat.
        ergebnis["aktionen_verworfen"] = verworfene[:5]
    if sidecar_info:
        ergebnis["sidecar"] = sidecar_info
    if warnung:
        ergebnis["warnung"] = warnung
    return ergebnis


__all__ = ["projekt_chat", "projekt_kontext", "projekt_objekte",
           "SYSTEM_PROMPT", "ANTWORT_SCHEMA", "AKTION_ARTEN", "AKTIONEN_MAX",
           "LLMFehler", "chat_json_aus_text", "QUELLE_LLM", "QUELLE_A2A"]
