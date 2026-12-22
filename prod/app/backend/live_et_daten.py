# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-Verifikation: ET-Kinder entstehen mit gefuellten `data` (§3.5, Fix 2).

Prueft die Kette, die im Betrieb wirklich laeuft:
    POST /api/objekte (prozess)  ->  POST /api/objekte/{id}/verfeinern
und danach den ECHTEN Baum: jede so entstandene Entscheidungstabelle muss
Bedingungen, Aktionen, Regeln und else_aktion tragen (kein data={} mehr).
Zusaetzlich: das erzeugte Tabellen-Objekt muss sich in Code uebersetzen lassen.

§19.9-Queue (Befund 22.12., Commit c667e80): Mit REDIS_URL liefern
/verfeinern UND /generieren sofort {"queued": true, "job": {job_id, ...}};
dieses Skript pollt /api/queue/jobs/{job_id} bis fertig/fehlgeschlagen.
Ohne Queue (QUEUE_ENABLED aus) kommen die Direktpfad-Ergebnis-Dicts —
beide Pfade werden unterstuetzt. Die erzeugten Kinder werden (beide Pfade)
aus dem Baum gelesen (GET /api/objekte: Objekte mit parent=prozess); der
generierte Code wird via GET /api/objekte/{id}/code aus data.pfad gelesen.

Kostet echte LLM-Aufrufe (deepseek-v4.1-flash / kimi-k3), deshalb bewusst klein
gehalten: EIN Prozess, EIN vollstaendiger Lauf. Raeumt am Ende auf.

Aufruf:  LIVE_TOKEN=<jwt> python live_et_daten.py
Umgebung: LIVE_TOKEN (Bearer-JWT, noetig sobald User existieren),
          LIVE_POLL_SEC (Poll-Intervall, Default 5), LIVE_JOB_TIMEOUT
          (Queue-Wartezeit, Default 5400 s = 90 min).
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8081"
# Typ-Pruefungen auf die KI-Antwort. Nur die Struktur wird erzwungen, nicht der
# Wortlaut — der Inhalt stammt aus dem Modell.
PFLICHT_KEYS = {"bedingungen", "aktionen", "regeln", "else_aktion"}

# §19.9: Job läuft im Worker weiter — Wartezeit großzügig (Befund 22.12.).
JOB_TIMEOUT = float(os.environ.get("LIVE_JOB_TIMEOUT", "5400"))
POLL_INTERVAL = float(os.environ.get("LIVE_POLL_SEC", "5"))
# Toleranz für das Enqueue→Pick-Race (Job kurz 'unbekannt' sofort nach POST)
UNBEKANNT_GRACE = float(os.environ.get("LIVE_UNBEKANNT_GRACE", "60"))

_TOKEN = os.environ.get("LIVE_TOKEN", "").strip()

fehler: list[str] = []
schritt = 0


def ok(bedingung: bool, text: str) -> None:
    global schritt
    schritt += 1
    print(f"{'  ok  ' if bedingung else ' FAIL '} {schritt}. {text}")
    if not bedingung:
        fehler.append(text)


def api(methode: str, pfad: str, body=None):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if _TOKEN:
        headers["Authorization"] = f"Bearer {_TOKEN}"
    daten = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + pfad, data=daten, method=methode,
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=1800) as r:
        rohtext = r.read().decode()
    return json.loads(rohtext) if rohtext.strip() else None


def _ist_queued(antwort) -> bool:
    """§19.9: Antwort ist ein Queue-Handle statt des Direktpfad-Ergebnis-Dicts."""
    return isinstance(antwort, dict) and antwort.get("queued") is True


def _kopf_wert(kopf: str, name: str):
    """Skalar aus dem job_status()-Ergebniskopf ziehen (str(...) ≤ 500 Zeichen).

    Das erste Vorkommen ist das Top-Level-Feld des Ergebnis-Dicts.
    """
    m = re.search(rf"'{re.escape(name)}': ([^,}}]+)", kopf or "")
    if not m:
        return None
    text = m.group(1).strip()
    if text in ("True", "False"):
        return text == "True"
    if text == "None" or text == "":
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1]
    return text


def _auf_job_warten(antwort, was: str) -> "str | None":
    """Bei {"queued": true} gegen /api/queue/jobs/{job_id} pollen (§19.9).

    Direktpfad (QUEUE_ENABLED aus): Rückgabe None — die Antwort ist das
    vollständige Ergebnis-Dict. Queue-Pfad: Rückgabe des Ergebnis-Kopfs
    (str(...), max. 500 Zeichen). 'fehlgeschlagen' → RuntimeError mit dem
    fehler-Text.
    """
    if not _ist_queued(antwort):
        return None
    job_id = (antwort.get("job") or {}).get("job_id")
    if not job_id:
        raise RuntimeError(f"Queue-Antwort ohne job_id: {antwort}")
    start = time.time()
    unbekannt_seit = None
    while True:
        z = api("GET", f"/api/queue/jobs/{job_id}")
        st = z.get("status")
        if st == "fertig":
            print(f"\n{was}: Job {job_id} fertig nach "
                  f"{time.time() - start:.0f} s\n")
            return z.get("ergebnis") or ""
        if st == "fehlgeschlagen":
            raise RuntimeError(
                f"{was}: Job fehlgeschlagen: {z.get('fehler') or z}")
        if st not in ("wartet", "laufend", "unbekannt"):
            raise RuntimeError(
                f"{was}: Job {job_id}: unerwarteter Status {st!r} ({z})")
        if st == "unbekannt":
            # Enqueue→Pick-Race (ms-Fenster): direkt nach dem POST kann der
            # Job kurz 'unbekannt' sein — tolerieren mit Grace-Fenster, dann
            # echter Fehler (Job wirklich verschwunden).
            now = time.time()
            if unbekannt_seit is None:
                unbekannt_seit = now
            elif now - unbekannt_seit > UNBEKANNT_GRACE:
                raise RuntimeError(
                    f"{was}: Job {job_id} verschwunden (Status 'unbekannt' "
                    f"seit {UNBEKANNT_GRACE:.0f} s): {z}")
        else:
            unbekannt_seit = None
        if time.time() - start > JOB_TIMEOUT:
            raise RuntimeError(
                f"{was}: Job {job_id} läuft nach {JOB_TIMEOUT:.0f} s noch "
                f"(Status {st}) — LIVE_JOB_TIMEOUT erhöhen")
        print(".", end="", flush=True)
        time.sleep(POLL_INTERVAL)


def main() -> int:
    print(f"Live-Test gegen {BASE}\n")

    prozess = api("POST", "/api/objekte", {
        "type": "prozess", "title": "Artikelstammdaten validieren",
        "beschreibung": "Bei der Artikelanlage werden Pflichtfelder geprueft, "
                        "der Preis gegen einen Rahmen abgeglichen und der "
                        "Bestand auf Plausibilitaet kontrolliert. Jede Pruefung "
                        "wird als Entscheidungstabelle aus Bedingungen und "
                        "Aktionen abgebildet.",
    })
    print(f"Prozess angelegt: {prozess['id']}\n")
    pid = prozess["id"]

    try:
        # ------------------------------------------------ Ein KI-Schritt
        # Ein Modell liefert gelegentlich 0 Kinder (organischer Stopp) — dann
        # wird der Schritt wiederholt, statt den Nachweis zu verwerfen. Die
        # erzeugten Kinder werden AUS DEM BAUM gelesen: /verfeinern erzeugt
        # ausschließlich direkte Kinder des Prozesses.
        alle = api("GET", "/api/objekte")
        by_id = {o["id"]: o for o in alle}
        kinder, modell = [], None
        for versuch in range(3):
            t0 = time.time()
            try:
                post = api("POST", f"/api/objekte/{pid}/verfeinern")
            except Exception as e:  # noqa: BLE001
                # 502 (LLMFehler) bzw. §19.9: Job 'fehlgeschlagen' — kein
                # Grund, den Nachweis zu verwerfen.
                print(f"\nVerfeinerung {versuch + 1}/3 fehlgeschlagen: {e}\n")
                continue
            kopf = _auf_job_warten(post, "Verfeinerung")

            def wert(name: str):
                if kopf is None:
                    return post.get(name)
                return _kopf_wert(kopf, name)

            alle = api("GET", "/api/objekte")
            by_id = {o["id"]: o for o in alle}
            kinder = [o for o in alle if o.get("parent") == pid]
            modell = wert("modell")
            print(f"\nVerfeinerung {versuch + 1}/3 beendet nach "
                  f"{time.time() - t0:.1f} s (Modell: {modell}), "
                  f"{len(kinder)} Kinder\n")
            if kinder:
                for k in kinder:
                    print(f"    - {k['id']}: {k['type']} — {k['title']}")
                break

        # Alle Entscheidungstabellen, die in diesem Lauf unter dem Prozess
        # entstanden sind (der Prozess selbst ist die Wurzel des Teilbaums).
        def im_teilbaum(oid: str) -> bool:
            cur, n = oid, 0
            while cur and n < 30:
                if cur == pid:
                    return True
                cur = by_id[cur]["parent"] if cur in by_id else None
                n += 1
            return False

        ets = [o for o in alle if o["type"] == "entscheidungstabelle"
               and im_teilbaum(o["id"])]
        ok(bool(ets),
           f"{len(ets)}/{len(kinder)} Kinder sind Entscheidungstabellen "
           f"(Typen: {[k['type'] for k in kinder]})")

        gefuellt = [et for et in ets if (et.get("data") or {}).get("regeln")]
        ok(bool(gefuellt), f"{len(gefuellt)}/{len(ets)} Tabellen tragen Regeln "
                           f"(kein data={{}} mehr)")
        if not gefuellt:
            print("      ! alle Tabellen sind leer — Prompt/Normalisierung greift nicht")

        for et in gefuellt:
            d = et["data"]
            fehlend = PFLICHT_KEYS - set(d)
            ok(not fehlend,
               f"{et['id']}: vollstaendiges Schema (fehlend: {sorted(fehlend) or '—'})")
            ok(bool(d.get("bedingungen")) and bool(d.get("aktionen")),
               f"{et['id']}: {len(d.get('bedingungen') or [])} Bedingung(en), "
               f"{len(d.get('aktionen') or [])} Aktion(en)")
            regeln = d.get("regeln") or []
            ok(all(isinstance(r, dict) and "bedingungen" in r and "aktionen" in r
                   for r in regeln),
               f"{et['id']}: {len(regeln)} Regeln im Format "
               f"{{id,bedingungen,aktionen}}")
            ok(all(r.get("id") for r in regeln), f"{et['id']}: jede Regel hat eine id")
            ok(len(regeln) >= 2, f"{et['id']}: {len(regeln)} Regeln (>= 2 gefordert)")
            print(f"      erste Regel: {json.dumps(regeln[0], ensure_ascii=False)[:200]}")
            print(f"      else_aktion: {json.dumps(d.get('else_aktion'), ensure_ascii=False)[:120]}")

            # 1 Regel = 1 Zweig: der deterministische Tabellen->Code-Fallback muss
            # aus genau diesen Daten Code bauen koennen (Konzept §5.3).
            # §19.9: /generieren ist gequeued — der generierte Code steht danach
            # in data.pfad und wird via GET /code gelesen (beide Pfade gleich).
            t0 = time.time()
            code_post = api("POST", f"/api/objekte/{et['id']}/generieren")
            _auf_job_warten(code_post, f"Code-Gen {et['id']}")
            code_erg = api("GET", f"/api/objekte/{et['id']}/code")
            code = code_erg.get("code") or ""
            print(f"      Code-Gen beendet nach {time.time() - t0:.1f} s "
                  f"(pfad: {code_erg.get('pfad') or '—'})")
            ok("def entscheide" in code,
               f"{et['id']}: Code aus der Tabelle generiert "
               f"({len(code)} Zeichen)")
            ok(all(str(r["id"]) in code for r in regeln),
               f"{et['id']}: jede Regel-ID steht als Kommentar im generierten Code")

            # 1 Regel = 1 Testfall (§16.1) — deterministisch, kein LLM nötig
            tests = api("POST", f"/api/objekte/{et['id']}/tests")
            ok(tests.get("anzahl_tests") == len(regeln),
               f"{et['id']}: {tests.get('anzahl_tests')} Testfälle für "
               f"{len(regeln)} Regeln (1 Regel = 1 Test)")

        ok(bool(kinder),
           f"{len(kinder)} Objekte im Verfeinerungsschritt erzeugt "
           f"(aus dem Baum)")

    finally:
        try:
            # Der Verfeinerungsschritt kann Kinder-Kinder erzeugt haben — den
            # ganzen Teilbaum abräumen (Blätter zuerst, dann den Prozess).
            alle = api("GET", "/api/objekte")
            byid = {o["id"]: o for o in alle}
            seen, stack = set(), [pid]
            while stack:
                cur = stack.pop()
                for kid in byid.get(cur, {}).get("children") or []:
                    if kid in byid and kid not in seen:
                        seen.add(kid)
                        stack.append(kid)
            for oid in sorted(seen, key=lambda x: -len(
                    (byid[x].get("children") or []))):
                api("DELETE", f"/api/objekte/{oid}")
            api("DELETE", f"/api/objekte/{pid}")
            print(f"\nWegwerf-Objekte geloescht ({len(seen) + 1}).")
        except Exception as e:  # noqa: BLE001
            print(f"\nAufraeumen fehlgeschlagen: {e}")

    print(f"\n{'=' * 60}")
    if fehler:
        print(f"{len(fehler)} von {schritt} Pruefungen FEHLGESCHLAGEN:")
        for f in fehler:
            print(f"  - {f}")
        return 1
    print(f"ALLE {schritt} Pruefungen gruen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
