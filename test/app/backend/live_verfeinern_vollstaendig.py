# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-Verifikation 'Vollständig verfeinern' (§10.1a) im TEST-Container (:8081).

Legt ein Wegwerf-Projekt an, ruft den Endpoint und prüft danach den echten
Baum über die API:

  * Varianten: nicht-empfohlene Geschwister bleiben stehen und wurden NICHT
    weiterverfeinert (Kartenstapel); geprüft wird nur an Nicht-Endtypen, weil
    die KI auch `code`-Varianten als empfohlen markieren kann — die werden per
    Definition nicht weiterverfeinert.
  * Organischer Stopp: Zweige enden dort, wo die KI nichts mehr zerlegt. Der
    Notfall-Stopp bei 20 Ebenen ist als Sicherheitsnetz erlaubt (mit einem
    echten Modell greift er: `prozess → prozess` wächst unbegrenzt in die
    Breite).
  * Baum zusammenhängend, Varianten-Marker erhalten.

ACHTUNG — Laufdauer: an einer `idee`-Wurzel ist mit echtem Modell KEIN Ende
garantiert (siehe README, „Live-Messung"). Für eine zügige, deterministisch
endende Verifikation des Kontrakts `live_verfeinern_teilbaum.py` benutzen.

Räumt am Ende wieder auf.

Aufruf:  python live_verfeinern_vollstaendig.py
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("LIVE_BASE", "http://127.0.0.1:8081")

# Der Lauf braucht je nach Idee viele Minuten (ein KI-Call pro Knoten) — live
# gemessen 13+ min für eine kleine Artikelverwaltungs-Idee. Der Client-Timeout
# muss darüber liegen, sonst bricht der Test ab, obwohl der Serverlauf noch
# läuft (und sein Aufräumen den halben Baum löscht).
TIMEOUT = float(os.environ.get("LIVE_TIMEOUT", "3600"))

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
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        rohtext = r.read().decode()
    return json.loads(rohtext) if rohtext.strip() else None


def status(pfad: str, methode: str = "GET", body=None) -> int:
    daten = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + pfad, data=daten, method=methode,
        headers={"Content-Type": "application/json"} if daten else {})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def main() -> int:
    print(f"Live-Test gegen {BASE}\n")

    # ---------------------------------------------------------------- Setup
    idee = api("POST", "/api/objekte", {
        "type": "idee", "title": "Live-Test Artikelverwaltung §10.1a",
        "beschreibung": "Wegwerf-Projekt der Live-Verifikation "
                        "(wird am Ende gelöscht). Klein: Artikel anlegen, "
                        "suchen, Bestand pflegen.",
    })
    print(f"Wurzel angelegt: {idee['id']} ({idee['title']})\n")
    wurzel_id = idee["id"]

    try:
        # ------------------------------------------------------- Endpoint
        ok(status("/api/objekte/gibts-nicht-999/verfeinern_vollstaendig",
                  "POST") == 404,
           "unbekanntes Objekt → HTTP 404")

        t0 = time.time()
        erg = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        dauer = time.time() - t0
        print(f"\nLauf beendet nach {dauer:.1f} s\n")

        # ------------------------------------------------ Kontrakt (§10.1a)
        ok(erg["modus"] == "varianten",
           f"Modus ist 'varianten' (kein Express): {erg['modus']}")
        ok(erg["anzahl_erzeugt"] > 0,
           f"{erg['anzahl_erzeugt']} Objekte erzeugt")
        ok(erg["organisch_beendet"] is True,
           "organischer Stopp beendet Zweige (code/test/attribut ohne KI-Call)")
        # Notfall-Stopp: reines Sicherheitsnetz. Mit einem echten Modell, das
        # 'prozess → prozess' (Teilabläufe, laut VERFEINERUNG_ZIELE erlaubt)
        # beliebig weiter zerlegt, ist er der praktische Abschluss tiefer
        # Zweige — genau dafür ist er da. Geprüft wird daher nur, dass die
        # Rekursion BEGRENZT bleibt, nicht dass die Grenze unbenutzt bleibt.
        ok(erg["max_tiefe"] <= 20,
           f"Tiefe {erg['max_tiefe']} ≤ Notfall-Grenze 20")
        print(f"  i   Abschluss: organisch={erg['organisch_beendet']}, "
              f"Notfall-Stopp={erg['notfall_stopp']}, "
              f"max. Tiefe={erg['max_tiefe']}")
        ok("max_ebenen" not in erg and "max_objekte" not in erg,
           "keine künstliche Tiefen-/Budgetgrenze mehr in der Antwort")

        # ---------------------------------------------------------- Varianten
        varianten = erg["varianten"]
        ok(isinstance(varianten, list), f"varianten-Feld vorhanden ({len(varianten)})")

        alle = api("GET", "/api/objekte")
        nach_id = {o["id"]: o for o in alle}
        # Nur der Teilbaum dieses Wegwerf-Projekts zählt: die Datenbank enthält
        # Altbestand aus früheren Läufen/Projekten (u.a. Objekte mit
        # recommended-Marker), der sonst die Prüfungen verfälscht.
        def _im_baum(o: dict) -> bool:
            cur, n = o, 0
            while cur and n < 40:
                if cur["id"] == wurzel_id:
                    return True
                cur = nach_id.get(cur.get("parent") or "")
                n += 1
            return False

        eigener_baum = [o for o in alle if _im_baum(o)]
        ok(len(eigener_baum) > 1,
           f"Teilbaum dieses Projekts: {len(eigener_baum)} Objekte")
        mit_marker = [o for o in eigener_baum
                      if "recommended" in (o.get("data") or {})]
        ok(bool(mit_marker),
           f"Varianten-Marker überlebt im Baum ({len(mit_marker)} Objekte "
           f"mit recommended)")
        ok(all((o["data"] or {}).get("begruendung")
               for o in mit_marker),
           "jede Variante trägt eine Begründung")

        # Nicht-empfohlene Varianten: stehen im Baum, haben aber KEINE Kinder
        nicht_empfohlen = [o for o in mit_marker
                           if (o["data"] or {}).get("recommended") is False]
        ok(bool(nicht_empfohlen),
           f"{len(nicht_empfohlen)} nicht-empfohlene Variante(n) als "
           f"Geschwister stehen geblieben")
        for v in nicht_empfohlen:
            ok(not (v.get("children") or []),
               f"nicht-empfohlene Variante '{v['title']}' wurde NICHT "
               f"weiterverfeinert")
        ok({v["objekt"] for v in varianten} == {v["id"] for v in nicht_empfohlen},
           f"die Antwort listet genau die nicht-empfohlenen Varianten als "
           f"übersprungen ({len(varianten)} gelistet / {len(nicht_empfohlen)} "
           f"im Baum)")

        # Empfohlene Varianten: wurden weiterverfeinert — außer an ENDTYPEN
        # (code/test/attribut). Dort endet der Zweig per Definition ohne
        # KI-Call, auch wenn das Modell eine Variante als empfohlen markiert
        # (live beobachtet: `code`-Varianten mit recommended=true).
        ENDTYPEN = {"code", "test", "attribut"}
        empfohlen = [o for o in mit_marker
                     if (o["data"] or {}).get("recommended") is True
                     and o["type"] not in ENDTYPEN]
        ok(not empfohlen or all((o.get("children") or []) for o in empfohlen),
           f"alle {len(empfohlen)} empfohlenen Varianten (Nicht-Endtypen) "
           f"wurden weiterverfeinert")
        print(f"  i   {len(mit_marker)} Varianten-Marker: "
              f"{len(nicht_empfohlen)} nicht empfohlen, "
              f"{len([o for o in mit_marker if (o['data'] or {}).get('recommended') is True])} "
              f"empfohlen")

        # ------------------------------------------------ Ebenen & Baum
        e = erg["ebenen"]
        ok(bool(e["konzept"]) or bool(e["design"]),
           f"Ebene 2 vorhanden (konzept {len(e['konzept'])}, "
           f"design {len(e['design'])})")
        ok(bool(e["datenmodell"] or e["prozess"] or e["modul"]
                or e["entscheidungstabelle"]),
           f"Ebene 3 vorhanden (datenmodell {len(e['datenmodell'])}, "
           f"prozess {len(e['prozess'])}, modul {len(e['modul'])})")
        ok(bool(e["code"]), f"Code-Ebene erreicht ({len(e['code'])} Blätter)")

        print("\nSchritte des Laufs:")
        for s in erg["schritte"]:
            if s.get("fehler"):
                print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene "
                      f"{s['ebene']} → FEHLER: {s['fehler']}")
                continue
            print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene {s['ebene']} "
                  f"→ {', '.join(s['typen']) or '— organischer Stopp'}  "
                  f"(Modell: {s['modell']})")
        if erg["warnungen"]:
            print("Warnungen:")
            for w in erg["warnungen"]:
                print(f"  ! {w}")

        baum = api("GET", "/api/baum")
        knoten = next((w for w in baum["wurzeln"] if w["id"] == wurzel_id), None)
        ok(knoten is not None, "Die Wurzel steht im Baum")
        kid_typen = [k["type"] for k in (knoten["children"] if knoten else [])]
        ok(bool(kid_typen), f"Die Wurzel hat Kinder: {kid_typen}")

        # Jedes Blatt hängt über eine durchgehende parent-Kette an der idee
        eltern = {o["id"]: o.get("parent") for o in alle}
        typen_map = {o["id"]: o["type"] for o in alle}

        def kette(oid):
            out, cur, n = [], oid, 0
            while cur and n < 60:
                out.append(typen_map.get(cur, cur))
                cur = eltern.get(cur)
                n += 1
            return out

        pfade = {b: kette(b) for b in erg["blaetter"]}
        # Organischer Stopp: Blätter können 'code', 'attribut', 'prozess' … sein
        # — je nach Projekt. Nur die Wurzel-Kette und die Tiefe sind invariant.
        ok(all(p[-1] == "idee" for p in pfade.values()),
           f"alle {len(pfade)} Blätter enden in der idee-Wurzel")
        ok(all(len(p) <= 20 for p in pfade.values()),
           "kein Pfad länger als die Notfall-Tiefe 20")
        if pfade:
            print(f"  Beispielpfad: {' → '.join(next(iter(pfade.values())))}")

        # ------------------------------- Selbst-Reproduktion (live gemessen)
        # Vor dem Fix zerlegte sich 'attribut' endlos in weitere Attribute:
        # 662 Attribut-Objekte, Tiefen bis 20, >900 s pro Lauf. Jetzt bricht
        # der Abstieg beim ersten Kind mit Parent-Typ ab.
        attribut_ids = {o["id"] for o in eigener_baum if o["type"] == "attribut"}
        att_ketten = [p for p in pfade.values()
                      if p[0] == "attribut" and p[1:2] == ["attribut"]]
        ok(not att_ketten,
           f"keine attribut → attribut-Blätter ({len(att_ketten)} gefunden)")
        tiefe_att = {o["id"]: len(kette(o["id"])) for o in eigener_baum
                     if o["type"] == "attribut"}
        ok(all(t <= 20 for t in tiefe_att.values()),
           f"Attribut-Tiefen begrenzt (max {max(tiefe_att.values(), default=0)})")
        ok(len(attribut_ids) < 200,
           f"Attribut-Anzahl bleibt klein ({len(attribut_ids)}, vorher 662)")

        # ---------------------------------------------- Endpoint-Stabilität
        erg2 = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        ok(erg2["anzahl_erzeugt"] == 0,
           f"zweiter Lauf ist idempotent ({erg2['anzahl_erzeugt']} neu)")
        ok(erg2["kanten"] == [], "zweiter Lauf erzeugt keine neuen Kanten")
        ok(bool(erg2["ebenen"]["code"]), "der Baum steht nach dem 2. Lauf weiter")

    finally:
        # --------------------------------------------------------- Aufräumen
        try:
            api("DELETE", f"/api/objekte/{wurzel_id}")
            print("\nWegwerf-Projekt gelöscht.")
        except Exception as e:  # noqa: BLE001
            print(f"\nAufräumen fehlgeschlagen: {e}")

    print(f"\n{'=' * 60}")
    if fehler:
        print(f"{len(fehler)} von {schritt} Prüfungen FEHLGESCHLAGEN:")
        for f in fehler:
            print(f"  - {f}")
        return 1
    print(f"ALLE {schritt} Prüfungen grün.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
