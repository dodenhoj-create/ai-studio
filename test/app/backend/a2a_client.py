# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""A2A-Client: App-Backend → Hermes-Sidecar (Konzept §18.2, §18.6).

Reine Transport-Schicht für A2A 1.0 über JSON-RPC/HTTP. Der Sidecar
(Container `sidecar-prod`, Port 9903) veröffentlicht seinen
Agent-Card unter `/.well-known/agent-card.json` und nimmt `message/send`
auf der Basis-URL entgegen (`{"jsonrpc":"2.0","id":1,"method":"message/send",
"params":{"message":{...}}}`).

Auth: Bearer-Token — im Sidecar `A2A_BEARER_TOKEN`, hier `A2A_SIDECAR_TOKEN`
(müssen identisch sein, sonst antwortet der Sidecar mit HTTP 401).

Threading: Der Sidecar begrenzt die Zahl der Turns je `contextId`
(`A2A_MAX_PINGPONG_TURNS`, Default 5) als Loop-Schutz. Jeder Aufruf dieser
Schicht erzeugt standardmäßig eine **frische** contextId — der App-Chat
schickt seinen Verlauf ohnehin im Prompt mit, und so kann der Anti-Loop-Schutz
nie greifen (siehe `sende(..., kontext_id=...)` zum Überschreiben).
"""
import json
import os
import uuid

import httpx

from . import config

# Ein Aufruf darf länger dauern als der Reply-Timeout des Sidecars
# (A2A_REPLY_TIMEOUT, Default 300s) — erst danach bricht der Client selbst ab.
A2A_ZEICHEN_LIMIT = 400  # nur für Fehlermeldungen


class A2AFehler(Exception):
    """Fehler auf dem Weg zum/vom Sidecar (Netz, Auth, Zustand, Protokoll)."""


def _env(name: str, default: str = "") -> str:
    """ENV-Wert, sonst config.py — hält die Defaults an einer Stelle."""
    return (os.environ.get(name)
            or str(getattr(config, name, "") or "")
            or default).strip()


def aktiv() -> bool:
    """Ist das A2A-Routing aktiviert? (`A2A_SIDECAR_ENABLED=true`)

    OS-ENV geht vor config; ein EXPLIZIT leerer Wert (`A2A_SIDECAR_ENABLED=`)
    bedeutet "aus" — kein Durchfallen auf den config-Wert über _env() (dessen
    Stringform `True` truthig wäre, wenn config die ENV beim Import gelesen
    hat). Ohne ENV-Fallback-Loch verhält sich der ausgeschaltete Sidecar
    vorhersehbar: Tests ohne A2A-Fixture laufen so immer auf dem Direktpfad.
    """
    roh = os.environ.get("A2A_SIDECAR_ENABLED")
    if roh is not None:
        return roh.strip().lower() in ("1", "true", "yes", "on")
    return bool(getattr(config, "A2A_SIDECAR_ENABLED", False))


def basis_url() -> str:
    """Basis-URL des Sidecars, ohne abschließenden Slash."""
    return _env("A2A_SIDECAR_URL", "http://host.docker.internal:9903").rstrip("/")


def token() -> str:
    return _env("A2A_SIDECAR_TOKEN", "")


def timeout() -> float:
    """Wartezeit des Clients — immer über dem Reply-Timeout des Sidecars."""
    if (roh := _env("A2A_TIMEOUT")):
        try:
            return float(roh)
        except ValueError:
            pass
    try:
        return float(config.A2A_SIDECAR_TIMEOUT)
    except (TypeError, ValueError):
        return 310.0


def agent_slug() -> str:
    """Projekt-Kennung für die contextId (z.B. 'kreditvergabe-app')."""
    return _env("A2A_SIDECAR_CONTEXT", "aistudio-prod") or "aistudio-prod"


# ------------------------------------------------ Execution Layer (§18.15)
# Die App bleibt Planning Agent; Hermes Desktop (Port 9900) ist Execution Agent.
# ACHTUNG: das ist ein ANDERER Endpunkt als der Sidecar (9903) — der Sidecar
# beantwortet Projekt-Chats, Hermes Desktop führt docker compose / pytest aus.
# Ohne `A2A_EXEC_ENABLED=true` bleibt der Execution Layer aus und die Aufrufer
# fallen auf den lokalen Prüfpfad zurück (kein Netzwerk, kein Docker).
# Test-Repo: Projekte/Port-Bereich 3020+ (source=aistudio-test).

def execution_aktiv() -> bool:
    """Ist der Execution Layer (Hermes Desktop) aktiviert?"""
    return _env("A2A_EXEC_ENABLED", "false").lower() in ("1", "true", "yes", "on")


def execution_url() -> str:
    """Basis-URL des Hermes-Desktop-A2A-Servers (Default Port 9900)."""
    return _env("A2A_EXEC_URL", "http://host.docker.internal:9900").rstrip("/")


def execution_token() -> str:
    """Bearer-Token des Hermes-Desktop-A2A-Servers."""
    return _env("A2A_EXEC_TOKEN", "")


def execution_source() -> str:
    """Herkunfts-Kennung der Execution-Tasks: prod | test (§18.15).

    Test-Container: Default `aistudio-test`. Der Wert ist zugleich der
    QUELLE-Container für `docker cp` beim Deploy (generator.deploye_code_objekt)
    — er muss den realen Containernamen treffen.

    t_f793e903: Falsch gebildete Werte mit bekanntem Präfix — v.a. der
    Doppelsuffix 'aistudio-prod-prod' (war live in prod/.env) — werden
    bereichsgetreu auf den realen Container normalisiert ('aistudio-prod'),
    sonst liefert der docker-cp-Zweig "No such container". Bewusst andere
    Namen (andere Container-Umgebungen) bleiben unverändert konfigurierbar.
    """
    roh = (_env("A2A_EXEC_SOURCE", "aistudio-test") or "aistudio-test").strip()
    if roh in ("aistudio-test", "aistudio-prod"):
        return roh
    if roh.lower().startswith("aistudio-"):
        bereich = "test" if "test" in roh.lower() else "prod"
        return f"aistudio-{bereich}"
    return roh


def execution_timeout() -> float:
    """Wartezeit je Execution-Task (Konzept §18.15: 60s Timeout)."""
    if (roh := _env("A2A_EXEC_TIMEOUT")):
        try:
            return float(roh)
        except ValueError:
            pass
    return 60.0


# Name des Sidecar-Agenten aus dem Agent-Card — einmal je Prozess gelesen
# (rein informativ für den Response, darf den Chat nie blockieren).
_card_name: str | None = None


def agent_name() -> str | None:
    """Agent-Card-Name des Sidecars (best effort, gecacht)."""
    global _card_name
    if _card_name:
        return _card_name
    try:
        _card_name = str(agent_card(zeitlimit=5.0).get("name") or "") or None
    except A2AFehler:
        return None
    return _card_name


# ------------------------------------------------------------------ Bausteine

def _rpc(methode: str, params: dict, *, zeitlimit: float | None = None) -> dict:
    """JSON-RPC-Aufruf an den Sidecar; liefert den `result`-Block."""
    return _rpc_basis(basis_url(), token(), methode, params, zeitlimit=zeitlimit)


def _rpc_basis(url: str, bearer: str, methode: str, params: dict, *,
               zeitlimit: float | None = None) -> dict:
    """JSON-RPC-Aufruf an einen beliebigen A2A-Endpunkt (§18.6/§18.15).

    Gemeinsame Transport-Schicht für Sidecar (9903) UND Hermes-Desktop-
    Execution-Agent (9900) — beide sprechen dasselbe Protokoll.
    """
    limit = zeitlimit or timeout()
    kopf = {"Content-Type": "application/json"}
    if bearer:
        kopf["Authorization"] = f"Bearer {bearer}"
    anfrage = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8],
               "method": methode, "params": params}
    try:
        r = httpx.post(url, headers=kopf, json=anfrage, timeout=limit)
    except httpx.HTTPError as e:
        raise A2AFehler(f"A2A-Netzwerkfehler ({url}): {e}") from e
    if r.status_code == 401:
        raise A2AFehler(f"A2A-Endpunkt {url}: 401 Unauthorized — "
                        "Bearer-Token passt nicht zum A2A_BEARER_TOKEN "
                        "des Agenten")
    if r.status_code != 200:
        raise A2AFehler(f"A2A-HTTP {r.status_code}: {r.text[:A2A_ZEICHEN_LIMIT]}")
    try:
        daten = r.json()
    except ValueError as e:
        raise A2AFehler(f"A2A-Antwort ist kein JSON: {r.text[:A2A_ZEICHEN_LIMIT]}") from e
    if isinstance(daten, dict) and daten.get("error"):
        fehler = daten["error"]
        text = fehler.get("message") if isinstance(fehler, dict) else str(fehler)
        raise A2AFehler(f"A2A-JSON-RPC-Fehler: {str(text)[:A2A_ZEICHEN_LIMIT]}")
    if not isinstance(daten, dict) or "result" not in daten:
        raise A2AFehler(f"A2A-Antwort ohne 'result': "
                        f"{json.dumps(daten, ensure_ascii=False)[:A2A_ZEICHEN_LIMIT]}")
    return daten["result"]


def _entpacke(result) -> dict:
    """SendMessageResponse (v1.0) auf den Task bzw. die Message reduzieren.

    A2A 1.0 antwortet mit `{"task": {...}}` oder `{"message": {...}}`;
    ältere Peers liefern den Task direkt.
    """
    if not isinstance(result, dict):
        raise A2AFehler(f"Unerwartetes A2A-result: {str(result)[:A2A_ZEICHEN_LIMIT]}")
    for schluessel in ("task", "message"):
        if isinstance(result.get(schluessel), dict):
            return result[schluessel]
    return result


def _part_texts(behaelter) -> list[str]:
    """Alle Text-Parts eines Message-/Artifact-Objekts (v1.0 `kind`, v0.3 `type`)."""
    if not isinstance(behaelter, dict):
        return []
    out = []
    for part in behaelter.get("parts") or []:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            out.append(part["text"])
    return out


def antwort_text(task: dict) -> str:
    """Text der Agent-Antwort: zuerst status.message, sonst die Artifacts."""
    status = task.get("status") if isinstance(task.get("status"), dict) else {}
    teile = _part_texts(status.get("message"))
    if not teile:
        for artifact in task.get("artifacts") or []:
            teile.extend(_part_texts(artifact))
    if not teile:  # v1.0 `{"message": {...}}`-Antwort ohne Task-Hülle
        teile = _part_texts(task)
    return "\n".join(t.strip() for t in teile if t and t.strip()).strip()


def zustand(task: dict) -> str:
    status = task.get("status") if isinstance(task.get("status"), dict) else {}
    return str(status.get("state") or "")


# ------------------------------------------------------------------ Öffentlich

def erreichbar(zeitlimit: float = 3.0) -> bool:
    """Kurzer Erreichbarkeits-Check über den Agent-Card (Diagnose)."""
    try:
        agent_card(zeitlimit)
        return True
    except A2AFehler:
        return False


def agent_card(zeitlimit: float = 10.0) -> dict:
    """Agent-Card des Sidecars lesen (`/.well-known/agent-card.json`)."""
    return agent_card_an(basis_url(), token(), zeitlimit)


def agent_card_an(url: str, bearer: str = "", zeitlimit: float = 10.0) -> dict:
    """Agent-Card eines beliebigen A2A-Endpunkts lesen (§18.6/§18.15)."""
    kopf = {"Accept": "application/json"}
    if bearer:
        kopf["Authorization"] = f"Bearer {bearer}"
    card_url = f"{url.rstrip('/')}/.well-known/agent-card.json"
    try:
        r = httpx.get(card_url, headers=kopf, timeout=zeitlimit)
    except httpx.HTTPError as e:
        raise A2AFehler(f"A2A-Netzwerkfehler ({card_url}): {e}") from e
    if r.status_code != 200:
        raise A2AFehler(f"A2A-HTTP {r.status_code} bei {card_url}")
    try:
        return r.json()
    except ValueError as e:
        raise A2AFehler(f"Agent-Card ist kein JSON: {r.text[:A2A_ZEICHEN_LIMIT]}") from e


def sende(nachricht: str, *, kontext_id: str | None = None,
          zeitlimit: float | None = None, meta: dict | None = None) -> dict:
    """Task an den Sidecar schicken und die fertige Antwort abwarten.

    Rückgabe: {"text", "zustand", "task_id", "context_id", "agent"}
    Wirft `A2AFehler`, wenn der Sidecar nicht `TASK_STATE_COMPLETED` liefert —
    der Aufrufer (Projekt-Chat) fällt dann auf den direkten LLM-Call zurück.
    """
    # `rpc` bewusst als Modul-Attribut auflösen (nicht `_rpc_basis` direkt), damit
    # Tests den Sidecar-Transport weiterhin über `a2a_client._rpc` fälschen können.
    return _sende_basis(basis_url(), token(), nachricht, kontext_id=kontext_id,
                        zeitlimit=zeitlimit, meta=meta, agent=agent_name,
                        rpc=lambda m, p, *, zeitlimit=None: _rpc(
                            m, p, zeitlimit=zeitlimit))


def _sende_basis(url: str, bearer: str, nachricht: str, *,
                 kontext_id: str | None = None, zeitlimit: float | None = None,
                 meta: dict | None = None, agent=None, rpc=None) -> dict:
    """Task an einen A2A-Endpunkt schicken und die fertige Antwort abwarten.

    `rpc` ist die Transport-Funktion `(methode, params, *, zeitlimit) -> result`;
    Default ist `_rpc_basis` für den jeweiligen Endpunkt.
    """
    if rpc is None:
        rpc = lambda m, p, *, zeitlimit=None: _rpc_basis(          # noqa: E731
            url, bearer, m, p, zeitlimit=zeitlimit)
    text = (nachricht or "").strip()
    if not text:
        raise A2AFehler("Leere A2A-Nachricht")
    kontext = (kontext_id or "").strip() or f"{agent_slug()}-{uuid.uuid4().hex[:12]}"
    message: dict = {
        "role": "user",
        "parts": [{"kind": "text", "text": text}],
        "messageId": uuid.uuid4().hex,
        "contextId": kontext,
    }
    if meta:
        message["metadata"] = meta
    # blocking=true: der Agent antwortet erst, wenn er fertig ist.
    params = {"message": message, "configuration": {"blocking": True}}
    ergebnis = _entpacke(rpc("message/send", params, zeitlimit=zeitlimit))

    zust = zustand(ergebnis)
    antwort = antwort_text(ergebnis)
    if zust != "TASK_STATE_COMPLETED":
        raise A2AFehler(f"Agent-Zustand {zust or 'unbekannt'}: "
                        f"{antwort[:A2A_ZEICHEN_LIMIT] or '(keine Antwort)'}")
    if not antwort:
        raise A2AFehler("Agent lieferte eine leere Antwort")
    return {
        "text": antwort,
        "zustand": zust,
        "task_id": str(ergebnis.get("id") or ""),
        "context_id": str(ergebnis.get("contextId") or kontext),
        "agent": agent() if callable(agent) else agent,
    }


# ------------------------------------------------ Execution-Tasks (§18.15)

def _json_aus_text(text: str) -> dict | None:
    """Erstes JSON-Objekt aus einem Antworttext ziehen (Hermes antwortet frei).

    Der Execution-Agent liefert reines JSON, ein LLM-Agent kann den Auftrag
    aber in Prosa einbetten — dann wird das erste {...}-Objekt extrahiert.
    """
    roh = (text or "").strip()
    if not roh:
        return None
    if roh.startswith("```"):
        roh = roh.strip("`")
        roh = roh.split("\n", 1)[1] if "\n" in roh else roh
    try:
        daten = json.loads(roh)
        return daten if isinstance(daten, dict) else None
    except ValueError:
        pass
    start, tiefe = roh.find("{"), 0
    if start < 0:
        return None
    for i in range(start, len(roh)):
        if roh[i] == "{":
            tiefe += 1
        elif roh[i] == "}":
            tiefe -= 1
            if tiefe == 0:
                try:
                    daten = json.loads(roh[start:i + 1])
                except ValueError:
                    return None
                return daten if isinstance(daten, dict) else None
    return None


def _execution_task(task: str, felder: dict,
                    anleitung: list[str] | None = None) -> dict:
    """Einen Execution-Task an Hermes Desktop schicken (§18.15).

    Der Task-Typ steht im Text (der A2A-Adapter reicht nur Text an den Agenten
    durch); die Nutzlast zusätzlich als `metadata.execution`, damit ein
    strukturierter Handler sie ohne Text-Parsing lesen kann. Jeder Auftrag
    trägt `source` (`aistudio-prod-prod` | `aistudio-test`). Optionale
    `anleitung`-Zeilen werden als verbindliche Ausführungsregeln angehängt
    (C2/C7-Fix: deterministische Schritte statt freier Interpretation).
    """
    auftrag = {"task": task, **felder, "source": execution_source()}
    text = (
        "EXECUTION-TASK (KI-Entwicklung §18.15) - fuehre den Task und antworte "
        "AUSSCHLIESSLICH mit einem JSON-Objekt, ohne Text davor oder danach:\n"
        + json.dumps(auftrag, ensure_ascii=False, indent=1)
    )
    if anleitung:
        text += "\nAUSFUEHRUNGS-REGELN (verbindlich):\n" + "\n".join(
            f"- {zeile}" for zeile in anleitung)
    ergebnis = _sende_basis(
        execution_url(), execution_token(), text,
        zeitlimit=execution_timeout(),
        meta={"execution": auftrag},
        agent="hermes-desktop",
    )
    daten = _json_aus_text(ergebnis["text"])
    if daten is None:
        # Kein JSON: die Rohantwort mitgeben, damit der Aufrufer den Fehlertext
        # anzeigen kann statt „unbekannter Fehler".
        daten = {"rohtext": ergebnis["text"][:2000]}
    daten.setdefault("task", task)
    daten["a2a"] = {"task_id": ergebnis.get("task_id"),
                    "context_id": ergebnis.get("context_id"),
                    "agent": ergebnis.get("agent"),
                    "source": execution_source()}
    return daten


def validate_docker_compose(compose_content: str, project: str) -> dict:
    """Flow 1 (§18.15): compose-Inhalt von Hermes validieren lassen.

    Vor dem Versand an Hermes wird die :?-Syntax (${VAR:?Fehler})
    durch :-dummy ersetzt — die :?-Syntax blockiert `docker compose config`
    wenn die .env noch nicht existiert (nur .env.example). Das ist korrekt
    fuer die Produktion aber nicht fuer die Validierung.

    Rückgabe (Hermes-Antwort): {"valid": bool, "errors": [...], "warnings": [...]}
    """
    import re as _re
    safe_content = _re.sub(
        r"\$\{(\w+):\?[^}]*\}", r"${\1:-dummy}", compose_content)
    return _execution_task("validate_docker_compose", {
        "compose_content": safe_content,
        "project": project,
    })


def deploy_docker_compose(project_path: str, *,
                          source_path: str | None = None,
                          container: str | None = None,
                          files: dict[str, str] | None = None) -> dict:
    """Flow 2 (§18.15): Projekt von Hermes deployen lassen (`up -d` + Health).

    C2-Fix: die Compose-Dateien leben im App-Container (`/app/data/generiert/…`)
    — der Execution-Layer auf dem Host sieht sie NICHT. Deshalb schickt der
    Task die Quelle mit: `container` + `source_path` (Dateien per `docker cp`
    aus dem App-Container auf den Host holen) oder direkt `files`
    (Name -> Inhalt). `project_path` ist der Host-Ziel-Pfad — keine
    /opt/data-Annahmen mehr, die auf dem Hermes-Host nie existierten.

    Rückgabe: {"deployed": bool, "container_id": ..., "health": ...,
    "port": int, "errors": [...]}
    """
    auftrag: dict = {"task": "deploy_docker_compose", "project_path": project_path}
    if container and source_path:
        auftrag["container"] = container
        auftrag["source_path"] = source_path
    if files:
        auftrag["files"] = files
    if container and source_path:
        quell_schritt = (
            f"Kopiere die Projektdateien per `docker cp {container}:{source_path}/. "
            "project_path` aus dem App-Container in das Verzeichnis (Containername "
            "exakt wie angegeben; bei 'No such container' als Fehler berichten).")
    else:
        quell_schritt = (
            "Schreibe für jeden Eintrag aus `files` eine Datei (Schlüssel = "
            "relativer Pfad) in das Verzeichnis.")
    return _execution_task("deploy_docker_compose", auftrag, anleitung=[
        "Lege das Projektverzeichnis project_path auf dem HOST an.",
        quell_schritt,
        "Führe dort aus: `docker compose up -d --wait` — falls --wait nicht "
        "unterstützt wird: `docker compose up -d`, 5-10 Sekunden warten, dann "
        "`docker compose ps` auswerten (State/Health).",
        "container_id = Name/ID des primären Containers, port = der gemappte "
        "Host-Port im JSON (sonst null).",
        "health = PFLICHT-Feld im Antwort-JSON: 'healthy' bei definiertem "
        "Healthcheck mit Status healthy; 'running (compose --wait bestanden, "
        "kein Healthcheck definiert)' wenn up --wait ohne definierten "
        "Healthcheck durchlief; sonst der State aus `docker compose ps` "
        "(z.B. 'Up 45 seconds', 'unhealthy'). Nie weglassen.",
        "Bei JEDEM Fehler: deployed=false und errors=KLARE Ursache (z.B. "
        "'docker cp: no such container', Build-/Konfig-Fehler mit stderr-"
        "Ausschnitt, 'compose-Datei fehlt'). Nie ein vages deployed:false ohne Grund.",
    ])


def run_tests(test_files: list, code_files: list, language: str,
              project: str, timeout_s: int = 120) -> dict:
    """Flow 3 (§18.15): Tests von Hermes ausführen lassen (pytest/npm test).

    C7-Fix: der Lauf bekommt ein verbindliches GESAMT-Timeout (`timeout_s`,
    Default 120 s) in den Auftrag — der Agent muss `timeout <N> pytest/npm
    test` verwenden und bei Überschreitung sauber mit einer klaren Meldung
    antworten, statt den A2A-Call in den Wartezeit-Tod der 180-s-Grenze
    laufen zu lassen.

    Rückgabe: {"passed": int, "failed": int, "output": "...", "timeout": bool}
    """
    return _execution_task("run_tests", {
        "test_files": test_files,
        "code_files": code_files,
        "language": language,
        "project": project,
        "timeout_s": timeout_s,
    }, anleitung=[
        f"Führe die Tests mit einem GESAMT-Hard-Timeout von exakt {timeout_s} "
        f"Sekunden aus (z.B. `timeout {timeout_s} python -m pytest -q` bzw. "
        f"`timeout {timeout_s} npm test`).",
        f"Bei Timeout: alle Test-Prozesse hart abbrechen und antworte mit "
        f'{{"passed": 0, "failed": 0, "timeout": true, "output": "Abgebrochen '
        f'nach {timeout_s}s — <Ausgabe-Ausschnitt bis zum Abbruch>"}}.',
        "Nur EIN Test-Run — keine Retries, keine parallelen Suites, kein "
        "interaktives Nachfragen.",
    ])


def build_and_publish(project_path: str, image_name: str | None = None,
                             tag: str | None = None) -> dict:
    """Flow 4 (§18.15): Projekt bauen und auf DockerHub veröffentlichen.

    Hermes Desktop führt `setup-and-push.ps1` im Projekt-Verzeichnis aus.
    Das Skript übernimmt Docker-Login, docker compose build, docker push
    und das automatische latest-Tag.

    Rückgabe: {"built": bool, "pushed": bool, "image": str,
                "size_mb": int, "digest": str, "errors": [...]}
    """
    auftrag = {"task": "build_and_publish",
               "project_path": project_path}
    if image_name:
        auftrag["image_name"] = image_name
    if tag:
        auftrag["tag"] = tag
    return _execution_task("build_and_publish", auftrag)


def com_extract_via_hermeslokal(accdb_url: str, accdb_name: str,
                                jwt_token: str,
                                return_to: str | None = None) -> dict | None:
    """A2A-Task an HermesLokal (Port 9900): Access-COM-Objekte extrahieren.

    Phase 4 des Reverse-Engineering-Workflows (§18.21/§18.22).
    Schickt einen `com_extract`-Task an HermesLokal (denselben A2A-Endpunkt
    wie der Execution Layer §18.15). HermesLokal lädt die Access-Datei,
    öffnet sie via pywin32 + win32com (`extrahiere_access_com.py`) und
    antwortet mit einem JSON-Objekt.

    Der Aufruf ist best-effort: bei Netzwerkfehler, Timeout, Agent-Fehler
    oder nicht auswertbarer Antwort wird `None` zurückgegeben, damit der
    Aufrufer auf den lokalen COM-Pfad (direkter Subprocess, Windows-Host)
    zurückfallen kann.

    Returns: {"forms": [...], "reports": [...], "macros": [...],
              "module": [...], "relations": [...], "vba_code": {...}}
    oder None bei Nichterreichbarkeit/Fehler.
    """
    if not execution_aktiv():
        return None
    auftrag = {
        "task": "com_extract",
        "accdb_url": accdb_url,
        "accdb_name": accdb_name,
        "extract": ["forms", "reports", "macros", "modules", "relations"],
        "vba_source": True,
        "jwt_token": jwt_token,
        "source": execution_source(),
    }
    if return_to:
        auftrag["return_to"] = return_to
    text = (
        "COM-EXTRACT-TASK (KI-Entwicklung §18.21/§18.22) - lade die Access-Datei\n"
        "von accdb_url herunter, oeffne sie via pywin32/win32com\n"
        "(`extrahiere_access_com.py --vba`) und antworte AUSSCHLIESSLICH mit\n"
        "einem JSON-Objekt im Format:\n"
        '{"forms": [...], "reports": [...], "macros": [...], "module": [...],\n'
        ' "relations": [...], "vba_code": {...}}\n'
        "ohne Text davor oder danach.\n"
        + json.dumps(auftrag, ensure_ascii=False, indent=1)
    )
    try:
        ergebnis = _sende_basis(
            execution_url(), execution_token(), text,
            zeitlimit=execution_timeout(),
            meta={"execution": auftrag},
            agent="hermes-lokal",
        )
    except A2AFehler:
        return None
    daten = _json_aus_text(ergebnis["text"])
    if not isinstance(daten, dict):
        return None
    # Mindest-Signal: mindestens eine der erwarteten Schluessel-Listen
    # vorhanden — sonst gilt es als "keine COM-Daten erhalten".
    if not any(k in daten for k in ("forms", "reports", "macros",
                                    "module", "relations")):
        return None
    return daten


__all__ = ["A2AFehler", "aktiv", "basis_url", "token", "timeout", "agent_slug",
           "agent_name", "agent_card", "erreichbar", "sende", "antwort_text",
           "zustand", "execution_aktiv", "execution_url", "execution_token",
           "execution_source", "execution_timeout", "agent_card_an",
           "validate_docker_compose", "deploy_docker_compose", "run_tests",
           "build_and_publish", "com_extract_via_hermeslokal"]
