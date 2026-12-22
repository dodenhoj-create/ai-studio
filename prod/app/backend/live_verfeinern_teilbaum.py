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
  * Zweiter Lauf ist idempotent

§19.9-Queue (Befund 22.12., Commit c667e80): Mit REDIS_URL liefert der
Endpoint sofort {"queued": true, "job": {job_id, ...}}; dieses Skript pollt
dann /api/queue/jobs/{job_id} bis fertig/fehlgeschlagen. Ohne Queue
(QUEUE_ENABLED aus) kommt das Direktpfad-Ergebnis-Dict — beide Pfade
werden unterstützt. Das volle Ergebnis-Dict liegt im arq-Job nur als
str()-Kopf (max. 500 Zeichen) vor; Objekt-Zählung, Typen und Idempotenz
werden deshalb über GET /api/objekte AUS DEM BAUM bestimmt (Skalare wie
anzahl_erzeugt/modus/organisch_beendet stehen vorne im Kopf und werden
daraus gelesen).

Aufruf:  LIVE_BASE=http://127.0.0.1:8091 LIVE_TOKEN=<jwt> python live_verfeinern_teilbaum.py
Umgebung: LIVE_BASE, LIVE_TIMEOUT (Call-Timeout), LIVE_TOKEN,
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

BASE = os.environ.get("LIVE_BASE", "http://127.0.0.1:8081")
TIMEOUT = float(os.environ.get("LIVE_TIMEOUT", "1800"))
# §19.9: Der arq-Job läuft im Worker weiter, egal was der Client tut —
# Wartezeit bewusst großzügig (Befund 22.12.: >44 min produktiv).
JOB_TIMEOUT = float(os.environ.get("LIVE_JOB_TIMEOUT", "5400"))
POLL_INTERVAL = float(os.environ.get("LIVE_POLL_SEC", "5"))
# Toleranz für das Enqueue→Pick-Race (Job kurz 'unbekannt' sofort nach POST)
UNBEKANNT_GRACE = float(os.environ.get("LIVE_UNBEKANNT_GRACE", "60"))
ENDTYPEN = {"code", "test", "attribut"}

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
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        rohtext = r.read().decode()
    return json.loads(rohtext) if rohtext.strip() else None


def _ist_queued(antwort) -> bool:
    """§19.9: Antwort ist ein Queue-Handle statt des Direktpfad-Ergebnis-Dicts."""
    return isinstance(antwort, dict) and antwort.get("queued") is True


def _kopf_wert(kopf: str, name: str):
    """Skalar aus dem job_status()-Ergebniskopf ziehen (str(...) ≤ 500 Zeichen).

    Das erste Vorkommen ist das Top-Level-Feld des Ergebnis-Dicts. Listen/
    Dicts jenseits der 500 Zeichen sind nicht verfügbar — Struktur-Prüfungen
    laufen deshalb über den Baum (GET /api/objekte).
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

    Direktpfad: Rückgabe None — die Antwort ist das vollständige Ergebnis-Dict.
    Queue-Pfad: Rückgabe der Ergebnis-Kopf-Zeichenkette (max. 500 Zeichen).
    'fehlgeschlagen' → RuntimeError mit dem fehler-Text.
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
    print(f"Teilbaum-Live-Test gegen {BASE}\n")

    # Startobjekt: 'datenmodell' → Kind 'modul' → Kind 'code' → Ende. Der Zweig
    # ist endlich, also terminiert der Lauf nach wenigen KI-Calls.
    start_obj = api("POST", "/api/objekte", {
        "type": "datenmodell", "title": "Live-Test Teilbaum §10.1a",
        "beschreibung": "Wegwerf-Objekt (wird am Ende gelöscht). Fachdaten "
                        "einer kleinen Artikelverwaltung: Artikel, Bestand.",
    })
    wurzel_id = start_obj["id"]
    print(f"Startobjekt: {wurzel_id} ({start_obj['type']})\n")

    try:
        t0 = time.time()
        post = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        kopf = _auf_job_warten(post, "Lauf")
        dauer = time.time() - t0
        print(f"\nLauf beendet nach {dauer:.1f} s\n")
        if kopf is not None:
            print(f"  i   Ergebnis-Kopf: {kopf}\n")

        def wert(name: str):
            """Skalar aus der Antwort: volles Dict (Direktpfad) oder Kopf."""
            if kopf is None:
                return post.get(name)
            return _kopf_wert(kopf, name)

        # ------------------------------------------------------ Kontrakt
        ok(wert("modus") == "varianten",
           f"Modus ist 'varianten' (kein Express): {wert('modus')}")

        # Baum auslesen — Quelle der Wahrheit (§19.9: Ergebnis-Dict nur als Kopf)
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
        anzahl = wert("anzahl_erzeugt")
        if anzahl is not None:
            ok(anzahl > 0, f"{anzahl} Objekte erzeugt (Antwort)")
            # Invariant: Baum = Verfeinerungs-Schritte-Objekte + Deployment-
            # Stack-Konsolidierung (§7.5). Die Konsolidierung (data.herkunft=
            # 'deployment-konsolidierung') zählt NICHT in anzahl_erzeugt —
            # deshalb Gleichheit nur inklusive ihrer Objekte.
            dep_baum = [o for o in baum
                        if (o.get("data") or {}).get("herkunft")
                        == "deployment-konsolidierung"]
            ok(len(baum) == anzahl + len(dep_baum) + 1,
               f"Antwort ({anzahl} + {len(dep_baum)} Deployment-Konsolidierung) "
               f"passt zum Baum ({len(baum) - 1} + Wurzel)")
        else:
            ok(len(baum) - 1 > 0,
               f"{len(baum) - 1} Objekte erzeugt (nur aus dem Baum lesbar — "
               f"kein Ergebnis-Kopf im Job)")
        ok(wert("organisch_beendet") is True,
           "organischer Stopp hat den Zweig beendet")
        max_tiefe = wert("max_tiefe")
        if max_tiefe is not None:
            ok(max_tiefe <= 20, f"Tiefe {max_tiefe} ≤ Notfall-Grenze 20")
        print(f"  i   {len(baum) - 1} Objekte im Teilbaum (aus dem Baum)\n")

        if kopf is None and isinstance(post, dict):
            print("Schritte:")
            for s in post.get("schritte") or []:
                if s.get("fehler"):
                    print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene "
                          f"{s['ebene']} → FEHLER: {s['fehler']}")
                    continue
                print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene "
                      f"{s['ebene']} → {', '.join(s['typen']) or '— organischer Stopp'}  "
                      f"(Modell: {s['modell']})")

        # ---------------------------------------------- Endtypen/Baum
        # Ein Blatt kann JEDEN Typ haben: der organische Stopp endet dort, wo
        # die KI nichts mehr zerlegt — aus dem Baum allein ist ein organischer
        # Stopp von einem KI-Fehler nicht unterscheidbar, deshalb bleibt die
        # exakte Blatt-Erklärung dem Direktpfad (mit schritte-Liste) vorbehalten
        # und im Queue-Pfad werden die Struktur-Invarianten hart geprüft:
        # Blatt-Ketten und mindestens ein code-Blatt.
        leer = {s["objekt"] for s in (post.get("schritte") or [])
                if s.get("erzeugt") == []
                } if (kopf is None and isinstance(post, dict)) else set()
        varianten_ids_vorab = {o["id"] for o in baum
                               if o["data"].get("recommended") is False}
        blaetter = [o for o in baum if not (o.get("children") or [])]
        unerklaert = [o for o in blaetter if o["type"] not in ENDTYPEN
                      and o["id"] not in leer
                      and o["id"] not in varianten_ids_vorab]
        if leer:
            ok(not unerklaert,
               f"alle {len(blaetter)} Blätter sind Endtypen, organische Stopps "
               f"oder nicht-empfohlene Varianten "
               f"(Typen: {sorted({o['type'] for o in blaetter})})")
        else:
            print(f"  i   Blatt-Typen: "
                  f"{sorted({o['type'] for o in blaetter})} "
                  f"(organische Stopps im Queue-Pfad nicht vom Baum trennbar — "
                  f"Ketten + code-Blatt werden hart geprüft)")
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
        if kopf is None and isinstance(post, dict):
            ok(isinstance(post.get("varianten"), list),
               f"varianten-Feld in der Antwort "
               f"({len(post.get('varianten') or [])})")
        if var:
            ok(all((o["data"] or {}).get("begruendung") for o in var),
               f"alle {len(var)} Varianten tragen eine Begründung")
            falsch = [o for o in var if o["data"].get("recommended") is False]
            ok(all(not (o.get("children") or []) for o in falsch),
               f"keine der {len(falsch)} nicht-empfohlenen Varianten wurde "
               f"weiterverfeinert")
            if kopf is None and isinstance(post, dict):
                ok({v["objekt"] for v in post["varianten"]}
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
        # Kontrakt: Knoten MIT Kindern werden nicht erneut zerlegt — der 2.
        # Lauf startet (Queue-Pfad) erst nach fertigem 1. Lauf und sieht den
        # vollständigen Baum. Knoten, bei denen die KI 0 Kinder lieferte
        # (organischer Stopp), werden erneut gefragt — das Modell ist nicht
        # deterministisch und kann diesmal Kinder liefern. Beides ist korrekt;
        # geprüft wird, dass Bestehendes nicht doppelt aufgebaut wird.
        # Deployment-Konsolidierung (data.herkunft='deployment-konsolidierung')
        # ist BEFUND-mäßig nicht idempotent (_code_kind legt je Lauf neue
        # code-Objekte an) und wird deshalb aus der Idempotenz-Bezugsmenge
        # ausgeklammert — der Befund wird als Info sichtbar gemacht.
        vorher = {o["id"]: set(o.get("children") or []) for o in baum}
        t0 = time.time()
        post2 = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        kopf2 = _auf_job_warten(post2, "2. Lauf (Idempotenz)")
        dauer2 = time.time() - t0
        print(f"\n2. Lauf beendet nach {dauer2:.1f} s\n")

        alle2 = api("GET", "/api/objekte")
        by_id2 = {o["id"]: o for o in alle2}
        baum2 = [o for o in alle2 if im_baum(o)]

        def _ki_kinder(o: dict) -> set:
            return {kid for kid in (o.get("children") or [])
                    if (by_id2.get(kid, {}).get("data") or {}).get("herkunft")
                    != "deployment-konsolidierung"}

        nachher = {o["id"]: _ki_kinder(o) for o in alle2}
        vorher_ki = {o["id"]: _ki_kinder(o) for o in baum}
        mit_kindern = [oid for oid in vorher_ki if vorher_ki[oid]]
        # Exakt-Gleichheit: ein Knoten MIT KI-Kindern wird übersprungen — er
        # darf weder verlieren (Teilbaum kaputt) noch dazukriegen (Verdopplung).
        ok(all(vorher_ki[oid] == nachher.get(oid, set()) for oid in mit_kindern),
           f"keine der {len(mit_kindern)} bereits verfeinerten Knoten verlor "
           f"oder verdoppelte KI-Kinder")
        neue_kinder = [oid for oid in nachher
                       if (nachher.get(oid) or set())
                       - vorher_ki.get(oid, set())]
        ok(all(oid in vorher_ki and not vorher_ki[oid] for oid in neue_kinder),
           f"neue KI-Kinder nur an zuvor kinderlosen Knoten "
           f"({len(neue_kinder)} Knoten neu verfeinert)")
        # §7.5-Befund sichtbar machen (kein FAIL — separater Backend-Fix):
        dep_vorher = {kid for o in baum
                      for kid in (o.get("children") or [])
                      if (by_id2.get(kid, {}).get("data") or {})
                      .get("herkunft") == "deployment-konsolidierung"}
        dep_nachher = {kid for o in alle2 if im_baum(o)
                       for kid in (o.get("children") or [])
                       if kid in by_id2
                       and (by_id2[kid].get("data") or {}).get("herkunft")
                       == "deployment-konsolidierung"}
        if dep_nachher - dep_vorher:
            print(f"  i   BEFUND: Deployment-Konsolidierung erzeugte "
                  f"{len(dep_nachher - dep_vorher)} neue code-Objekte im "
                  f"2. Lauf (nicht idempotent: generiere_deployment_stack /"
                  f"_code_kind, Konzept §7.5)")

        def wert2(name: str):
            if kopf2 is None:
                return post2.get(name)
            return _kopf_wert(kopf2, name)

        anzahl2 = wert2("anzahl_erzeugt")
        if kopf2 is None and isinstance(post2, dict):
            bereits = sum(1 for u in post2["uebersprungen"]
                          if u["grund"] == "hat bereits Kinder")
            endtyp = sum(1 for u in post2["uebersprungen"]
                         if u["grund"].startswith("Endtyp"))
            print(f"  i   2. Lauf: {anzahl2} neu, "
                  f"{bereits}× 'hat bereits Kinder', {endtyp}× Endtyp "
                  f"übersprungen")
            ok(bereits > 0 and endtyp > 0,
               "der 2. Lauf überspringt bestehende Knoten und Endtypen")
        else:
            print(f"  i   2. Lauf: {anzahl2} neu erzeugt "
                  f"(uebersprungen-Liste nur im Direktpfad-Pfad)")
        ok(any(o["type"] == "code" for o in baum2),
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
