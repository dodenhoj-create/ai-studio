# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Live-Verifikation des Kontrakts von `verfeinern_vollstaendig` (§10.1a).

Warum ein TEILBAUM und keine ganze Idee: mit einem echten Modell baut der Lauf
an einer `idee` einen Baum auf, der auch nach 90 Minuten nicht endet — die KI
zerlegt `prozess → prozess` (laut `models.VERFEINERUNG_ZIELE` erlaubt:
Teilabläufe) auf jeder Ebene weiter, der Tiefen-Notstopp bei 20 greift, aber
die BREITE wächst unbegrenzt. Ein solcher Lauf ist für eine Live-Prüfung
unbrauchbar (Client-Timeout, >180 KI-Calls).

Diese Prüfung startet deshalb auf einem Typ, dessen Zweig tatsächlich endet
(datenmodell → modul → code), und weist am echten HTTP/LLM-Pfad nach:

  * Varianten: Kinder mit `data.recommended` true/false + `begruendung`
  * Abstieg NUR in die empfohlene Variante (nicht-empfohlene bleiben kinderlos)
  * Organischer Stopp: `code`/`test`/`attribut` enden OHNE weiteren KI-Call
  * Die Antwort meldet `varianten`, `uebersprungen`, `organisch_beendet`
  * Zweiter Lauf ist idempotent

Aufruf:  LIVE_BASE=http://127.0.0.1:8091 python live_verfeinern_teilbaum.py
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("LIVE_BASE", "http://127.0.0.1:8081")
TIMEOUT = float(os.environ.get("LIVE_TIMEOUT", "1800"))
ENDTYPEN = {"code", "test", "attribut"}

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


def main() -> int:
    print(f"Teilbaum-Live-Test gegen {BASE}\n")

    # Startobjekt: 'datenmodell' → Kind 'modul' → Kind 'code' → Ende. Der Zweig
    # ist endlich, also terminiert der Lauf nach wenigen KI-Calls.
    start = api("POST", "/api/objekte", {
        "type": "datenmodell", "title": "Live-Test Teilbaum §10.1a",
        "beschreibung": "Wegwerf-Objekt (wird am Ende gelöscht). Fachdaten "
                        "einer kleinen Artikelverwaltung: Artikel, Bestand.",
    })
    wurzel_id = start["id"]
    print(f"Startobjekt: {wurzel_id} ({start['type']})\n")

    try:
        t0 = time.time()
        erg = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        dauer = time.time() - t0
        print(f"\nLauf beendet nach {dauer:.1f} s\n")

        # ------------------------------------------------------ Kontrakt
        ok(erg["modus"] == "varianten",
           f"Modus ist 'varianten' (kein Express): {erg['modus']}")
        ok(erg["anzahl_erzeugt"] > 0,
           f"{erg['anzahl_erzeugt']} Objekte in {len(erg['schritte'])} Schritten")
        ok(erg["organisch_beendet"] is True,
           "organischer Stopp hat den Zweig beendet")
        ok(erg["max_tiefe"] <= 20,
           f"Tiefe {erg['max_tiefe']} ≤ Notfall-Grenze 20")
        print(f"  i   Abschluss: organisch={erg['organisch_beendet']}, "
              f"Notfall-Stopp={erg['notfall_stopp']}, "
              f"max. Tiefe={erg['max_tiefe']}")

        print("\nSchritte:")
        for s in erg["schritte"]:
            if s.get("fehler"):
                print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene "
                      f"{s['ebene']} → FEHLER: {s['fehler']}")
                continue
            print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene {s['ebene']} "
                  f"→ {', '.join(s['typen']) or '— organischer Stopp'}  "
                  f"(Modell: {s['modell']})")

        # -------------------------------------------------- Baum auslesen
        alle = api("GET", "/api/objekte")
        nach_id = {o["id"]: o for o in alle}

        def im_baum(o: dict) -> bool:
            cur, n = o, 0
            while cur and n < 30:
                if cur["id"] == wurzel_id:
                    return True
                cur = nach_id.get(cur.get("parent") or "")
                n += 1
            return False

        baum = [o for o in alle if im_baum(o)]
        ok(len(baum) == erg["anzahl_erzeugt"] + 1,
           f"Antwort-Zahl ({erg['anzahl_erzeugt']}) passt zum Baum "
           f"({len(baum) - 1} + Wurzel)")

        # ---------------------------------------------- Endtypen/Baum
        # Ein Blatt kann JEDEN Typ haben: der organische Stopp endet dort, wo
        # die KI nichts mehr zerlegt. Invariant ist nur: ein Nicht-Endtyp-Blatt
        # muss in einem Schritt mit `erzeugt == []` (organischer Stopp) oder
        # eine nicht-empfohlene Variante sein.
        leer = {s["objekt"] for s in erg["schritte"] if s.get("erzeugt") == []}
        varianten_ids = {o["id"] for o in baum
                         if o["data"].get("recommended") is False}
        blaetter = [o for o in baum if not (o.get("children") or [])]
        unerklaert = [o for o in blaetter if o["type"] not in ENDTYPEN
                      and o["id"] not in leer and o["id"] not in varianten_ids]
        ok(not unerklaert,
           f"alle {len(blaetter)} Blätter sind Endtypen, organische Stopps oder "
           f"nicht-empfohlene Varianten "
           f"(Typen: {sorted({o['type'] for o in blaetter})})")
        ok(any(o["type"] == "code" for o in blaetter),
           "der Zweig endet beim 'code'-Blatt (organischer Stopp)")

        eltern = {o["id"]: o.get("parent") for o in baum}
        typ_von = {o["id"]: o["type"] for o in baum}

        def kette(oid):
            out, cur, n = [], oid, 0
            while cur and n < 30:
                out.append(typ_von.get(cur, cur))
                cur = eltern.get(cur)
                n += 1
            return out

        for b in blaetter:
            k = kette(b["id"])
            ok(k[-1] == "datenmodell" and len(k) <= 20,
               f"Blatt '{b['title'][:32]}' → {' > '.join(k)}")

        # --------------------------------------------------------- Varianten
        var = [o for o in baum if "recommended" in (o.get("data") or {})]
        ok(isinstance(erg["varianten"], list),
           f"varianten-Feld in der Antwort ({len(erg['varianten'])})")
        if var:
            ok(all((o["data"] or {}).get("begruendung") for o in var),
               f"alle {len(var)} Varianten tragen eine Begründung")
            falsch = [o for o in var if o["data"].get("recommended") is False]
            ok(all(not (o.get("children") or []) for o in falsch),
               f"keine der {len(falsch)} nicht-empfohlenen Varianten wurde "
               f"weiterverfeinert")
            ok({v["objekt"] for v in erg["varianten"]}
               == {o["id"] for o in falsch},
               "die Antwort listet genau die nicht-empfohlenen Varianten")
            wahr = [o for o in var
                    if o["data"].get("recommended") is True
                    and o["type"] not in ENDTYPEN]
            ok(all((o.get("children") or []) for o in wahr),
               f"alle {len(wahr)} empfohlenen Nicht-Endtyp-Varianten wurden "
               f"weiterverfeinert")
        else:
            print("  i   Das Modell hat für diesen Zweig keine Varianten "
                  "markiert (erlaubt: Varianten sind optional)")

        # ------------------------------------------------------ Wiederholbarkeit
        # Kontrakt: Knoten MIT Kindern werden nicht erneut zerlegt. Knoten, bei
        # denen die KI im ersten Lauf 0 Kinder lieferte (organischer Stopp),
        # haben keine Kinder und werden erneut gefragt — das Modell ist nicht
        # deterministisch und kann diesmal Kinder liefern. Beides ist korrekt;
        # geprüft wird, dass Bestehendes nicht doppelt aufgebaut wird.
        vorher = {o["id"]: set(o.get("children") or []) for o in baum}
        erg2 = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        nachher = {o["id"]: set(o.get("children") or [])
                   for o in api("GET", "/api/objekte")}
        mit_kindern = [oid for oid in vorher if vorher[oid]]
        ok(all(vorher[oid] <= nachher.get(oid, set()) for oid in mit_kindern),
           f"keine der {len(mit_kindern)} bereits verfeinerten Knoten verlor "
           f"oder verdoppelte Kinder")
        bereits = sum(1 for u in erg2["uebersprungen"]
                      if u["grund"] == "hat bereits Kinder")
        endtyp = sum(1 for u in erg2["uebersprungen"]
                     if u["grund"].startswith("Endtyp"))
        print(f"  i   2. Lauf: {erg2['anzahl_erzeugt']} neu, "
              f"{bereits}× 'hat bereits Kinder', {endtyp}× Endtyp übersprungen")
        ok(bereits > 0 and endtyp > 0,
           "der 2. Lauf überspringt bestehende Knoten und Endtypen")
        ok(bool(erg2["ebenen"]["code"]),
           "der aufgebaute Zweig steht nach dem 2. Lauf weiter")

    finally:
        try:
            api("DELETE", f"/api/objekte/{wurzel_id}")
            print("\nWegwerf-Objekt gelöscht.")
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
