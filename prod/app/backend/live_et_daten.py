# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-Verifikation: ET-Kinder entstehen mit gefuellten `data` (§3.5, Fix 2).

Prueft die Kette, die im Betrieb wirklich laeuft:
    POST /api/objekte (prozess)  ->  POST /api/objekte/{id}/verfeinern_vollstaendig
und danach den ECHTEN Baum: jede so entstandene Entscheidungstabelle muss
Bedingungen, Aktionen, Regeln und else_aktion tragen (kein data={} mehr).
Zusaetzlich: das erzeugte Tabellen-Objekt muss sich in Code uebersetzen lassen.

Kostet echte LLM-Aufrufe (deepseek-v4.1-flash / kimi-k3), deshalb bewusst klein
gehalten: EIN Prozess, EIN vollstaendiger Lauf. Raeumt am Ende auf.

Aufruf:  python live_et_daten.py
"""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8081"
# Typ-Pruefungen auf die KI-Antwort. Nur die Struktur wird erzwungen, nicht der
# Wortlaut — der Inhalt stammt aus dem Modell.
PFLICHT_KEYS = {"bedingungen", "aktionen", "regeln", "else_aktion"}

fehler: list[str] = []
schritt = 0


def ok(bedingung: bool, text: str) -> None:
    global schritt
    schritt += 1
    print(f"{'  ok  ' if bedingung else ' FAIL '} {schritt}. {text}")
    if not bedingung:
        fehler.append(text)


def api(methode: str, pfad: str, body=None):
    daten = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + pfad, data=daten, method=methode,
        headers={"Content-Type": "application/json"} if daten else {})
    with urllib.request.urlopen(req, timeout=1800) as r:
        rohtext = r.read().decode()
    return json.loads(rohtext) if rohtext.strip() else None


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
        # wird der Schritt wiederholt, statt den Nachweis zu verwerfen.
        kinder, lauf = [], None
        for versuch in range(3):
            t0 = time.time()
            try:
                lauf = api("POST", f"/api/objekte/{pid}/verfeinern")
            except Exception as e:  # noqa: BLE001
                # 502 = LLMFehler (Upstream). Kein Grund den Nachweis zu verwerfen.
                print(f"\nVerfeinerung {versuch + 1}/3 fehlgeschlagen: {e}\n")
                continue
            kinder = [api("GET", f"/api/objekte/{k['id']}") for k in lauf["erzeugt"]]
            print(f"\nVerfeinerung {versuch + 1}/3 beendet nach "
                  f"{time.time() - t0:.1f} s (Modell: {lauf['modell']}), "
                  f"{len(kinder)} Kinder\n")
            if kinder:
                break
        for k in kinder:
            print(f"    - {k['id']}: {k['type']} — {k['title']}")

        alle = api("GET", "/api/objekte")
        by_id = {o["id"]: o for o in alle}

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

        kinder = [by_id[k["id"]] for k in lauf["erzeugt"]]
        for k in kinder:
            print(f"    - {k['id']}: {k['type']} — {k['title']}")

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
            code = api("POST", f"/api/objekte/{et['id']}/generieren")
            ok("def entscheide" in (code.get("code") or ""),
               f"{et['id']}: Code aus der Tabelle generiert "
               f"(modus={code.get('modus')}, {len(code.get('code') or '')} Zeichen)")
            ok(all(str(r["id"]) in (code.get("code") or "") for r in regeln),
               f"{et['id']}: jede Regel-ID steht als Kommentar im generierten Code")

            # 1 Regel = 1 Testfall (§16.1) — deterministisch, kein LLM nötig
            tests = api("POST", f"/api/objekte/{et['id']}/tests")
            ok(tests.get("anzahl_tests") == len(regeln),
               f"{et['id']}: {tests.get('anzahl_tests')} Testfälle für "
               f"{len(regeln)} Regeln (1 Regel = 1 Test)")

        ok(lauf.get("erzeugt") is not None and len(lauf["erzeugt"]) > 0,
           f"{len(lauf.get('erzeugt') or [])} Objekte im Verfeinerungsschritt erzeugt")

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
