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

§19.9-Queue (Befund 22.12., Commit c667e80): Mit REDIS_URL liefert der
Endpoint sofort {"queued": true, "job": {job_id, ...}}; dieses Skript pollt
dann /api/queue/jobs/{job_id} bis fertig/fehlgeschlagen. Ohne Queue
(QUEUE_ENABLED aus) kommt das Direktpfad-Ergebnis-Dict — beide Pfade
werden unterstützt. Das volle Ergebnis-Dict liegt im arq-Job nur als
str()-Kopf (max. 500 Zeichen) vor; Objekt-Zählung, Typen und Idempotenz
werden deshalb über GET /api/objekte + GET /api/baum AUS DEM BAUM
bestimmt (Skalare wie anzahl_erzeugt/modus/organisch_beendet stehen
vorne im Kopf und werden daraus gelesen).

ACHTUNG — Laufdauer: an einer `idee`-Wurzel ist mit echtem Modell KEIN Ende
garantiert (siehe README, „Live-Messung"). Für eine zügige, deterministisch
endende Verifikation des Kontrakts `live_verfeinern_teilbaum.py` benutzen.

Räumt am Ende wieder auf.

Aufruf:  LIVE_TOKEN=<jwt> python live_verfeinern_vollstaendig.py
Umgebung: LIVE_BASE (Default http://127.0.0.1:8081), LIVE_TIMEOUT (Call-
          Timeout), LIVE_TOKEN (Bearer-JWT, nötig sobald User existieren),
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

# Der Lauf braucht je nach Idee viele Minuten (ein KI-Call pro Knoten) — live
# gemessen 13+ min für eine kleine Artikelverwaltungs-Idee. Der Client-Timeout
# muss darüber liegen, sonst bricht der Test ab, obwohl der Serverlauf noch
# läuft (und sein Aufräumen den halben Baum löscht).
TIMEOUT = float(os.environ.get("LIVE_TIMEOUT", "3600"))
# §19.9: Der arq-Job läuft im Worker weiter, egal was der Client tut — das
# Warten ist bewusst großzügig (Befund 22.12.: >44 min produktiv).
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
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        rohtext = r.read().decode()
    return json.loads(rohtext) if rohtext.strip() else None


def status(pfad: str, methode: str = "GET", body=None) -> int:
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if _TOKEN:
        headers["Authorization"] = f"Bearer {_TOKEN}"
    daten = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + pfad, data=daten, method=methode,
                                 headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _ist_queued(antwort) -> bool:
    """§19.9: Antwort ist ein Queue-Handle statt des Direktpfad-Ergebnis-Dicts."""
    return isinstance(antwort, dict) and antwort.get("queued") is True


def _kopf_wert(kopf: str, name: str):
    """Skalar aus dem job_status()-Ergebniskopf ziehen (str(...) ≤ 500 Zeichen).

    Der Kopf ist das Repr des Ergebnis-Dicts: Sämtliche Top-Level-Skalare
    (objekt, anzahl_erzeugt, anzahl_objekte, max_tiefe, garantie,
    organisch_beendet, … plus die ersten roh-Felder) stehen vorne — das
    erste Vorkommen ist das Top-Level-Feld. Listen/Dicts jenseits der
    500 Zeichen sind NICHT verfügbar; die Prüfungen auf Strukturen laufen
    deshalb über den Baum (GET /api/objekte + GET /api/baum).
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

    Direktpfad (QUEUE_ENABLED aus / kein Redis): Die Antwort ist das
    Direktpfad-Ergebnis-Dict; Rückgabe None und der Aufrufer verarbeitet
    die Antwort wie bisher als volles Dict.
    Queue-Pfad: Rückgabe der ERGEBNIS-KOPF-Zeichenkette (str(...), max.
    500 Zeichen). 'fehlgeschlagen' → RuntimeError mit dem fehler-Text.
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

        # ------------------------------------------------------ Voll-Lauf
        t0 = time.time()
        post = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        kopf = _auf_job_warten(post, "Voll-Lauf")
        dauer = time.time() - t0
        print(f"\nLauf beendet nach {dauer:.1f} s\n")
        if kopf is not None:
            print(f"  i   Ergebnis-Kopf: {kopf}\n")

        def wert(name: str):
            """Skalar aus der Antwort: volles Dict (Direktpfad) oder Kopf."""
            if kopf is None:
                return post.get(name)
            return _kopf_wert(kopf, name)

        # Baum direkt nach dem Lauf auslesen — er ist die Quelle der Wahrheit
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

        # ------------------------------------------------ Kontrakt (§10.1a)
        ok(wert("modus") == "varianten",
           f"Modus ist 'varianten' (kein Express): {wert('modus')}")
        anzahl = wert("anzahl_erzeugt")
        if anzahl is not None:
            ok(anzahl > 0, f"{anzahl} Objekte erzeugt (Antwort)")
            # Invariant (anhand des Baums): die Antwort zählt NUR die
            # Verfeinerungs-Schritte-Erzeugten. Daneben legt der Lauf
            # gestempelte Seitengpfade an — data.herkunft = 'template'
            # (§3.3 Kartenstapel-Template), 'blueprint' (§18.12),
            # 'deployment-konsolidierung' (§7.5) — die NICHT in
            # anzahl_erzeugt zählen. Die Baum-KI-Objekte müssen exakt der
            # Antwort-Zahl entsprechen; jede Abweichung wäre ein
            # unzähliger Create.
            herkunft_zaehler: dict = {}
            for o in eigener_baum:
                if o["id"] == wurzel_id:
                    continue
                h = (o.get("data") or {}).get("herkunft") or "(verfeinerung)"
                herkunft_zaehler[h] = herkunft_zaehler.get(h, 0) + 1
            seitensaetze = sum(herkunft_zaehler.get(h, 0) for h in (
                "template", "blueprint", "deployment-konsolidierung"))
            seitenaufstellung = {h: n for h, n in herkunft_zaehler.items()
                                 if h != "(verfeinerung)"}
            ki_baum = len(eigener_baum) - 1 - seitensaetze
            ok(ki_baum == anzahl,
               f"Antwort-Erzeugte ({anzahl}) == Baum-KI-Objekte ({ki_baum}) "
               f"(+ {seitensaetze} gestempelte Seitengpfade: "
               f"{seitenaufstellung})")
        else:
            ok(len(eigener_baum) - 1 > 0,
               f"{len(eigener_baum) - 1} Objekte erzeugt (nur aus dem Baum "
               f"lesbar — kein Ergebnis-Kopf im Job)")
        ok(wert("organisch_beendet") is True,
           "organischer Stopp beendet Zweige (code/test/attribut ohne KI-Call)")
        # Notfall-Stopp: reines Sicherheitsnetz. Mit einem echten Modell, das
        # 'prozess → prozess' (Teilabläufe, laut VERFEINERUNG_ZIELE erlaubt)
        # beliebig weiter zerlegt, ist er der praktische Abschluss tiefer
        # Zweige — genau dafür ist er da. Geprüft wird daher nur, dass die
        # Rekursion BEGRENZT bleibt, nicht dass die Grenze unbenutzt bleibt.
        max_tiefe = wert("max_tiefe")
        if max_tiefe is not None:
            ok(max_tiefe <= 20,
               f"Tiefe {max_tiefe} ≤ Notfall-Grenze 20")
        tiefe = {}
        for o in eigener_baum:
            n, cur = 0, o
            while cur and cur["id"] != wurzel_id and n < 40:
                cur = nach_id.get(cur.get("parent") or "")
                n += 1
            tiefe[o["id"]] = n
        ok(max(tiefe.values(), default=0) <= 20,
           f"Baum-Tiefe {max(tiefe.values(), default=0)} ≤ Notfall-Grenze 20 "
           f"(aus dem Baum)")

        # ---------------------------------------------------------- Varianten
        varianten = wert("varianten")
        if isinstance(varianten, list):
            print(f"  i   varianten-Feld: {len(varianten)} gelistet")
        else:
            print("  i   varianten-Feld nur im Kopf-/Dict-Pfad sichtbar "
                  "(Baum-Prüfung unten)")

        mit_marker = [o for o in eigener_baum
                      if "recommended" in (o.get("data") or {})]
        if not mit_marker:
            # Varianten sind OPTIONAL (Kontrakt): die KI darf keinen einzigen
            # recommended-Marker setzen, und bei Template-Anwendung (§3.3
            # "direkt anwenden, KEINE Varianten-Karten") gibt es am Wurzel-
            # Schritt garantiert keine — deshalb hier kein FAIL.
            print("  i   Das Modell hat keine Varianten markiert "
                  "(erlaubt: Varianten sind optional) — Struktur-Prüfungen "
                  "unten greifen weiterhin")
        else:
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
               f"{len(nicht_empfohlen)} nicht-empfohlene Variante(n) im Baum "
               f"stehen geblieben")
            for v in nicht_empfohlen:
                ok(not (v.get("children") or []),
                   f"nicht-empfohlene Variante '{v['title']}' wurde NICHT "
                   f"weiterverfeinert")
            if isinstance(varianten, list):
                ok({v["objekt"] for v in varianten}
                   == {v["id"] for v in nicht_empfohlen},
                   f"die Antwort listet genau die nicht-empfohlenen Varianten als "
                   f"übersprungen ({len(varianten)} gelistet / "
                   f"{len(nicht_empfohlen)} im Baum)")

            # Empfohlene Varianten: wurden weiterverfeinert — außer an ENDTYPEN
            # (code/test/attribut). Dort endet der Zweig per Definition ohne
            # KI-Call, auch wenn das Modell eine Variante als empfohlen markiert
            # (live beobachtet: `code`-Varianten mit recommended=true).
            ENDTYPEN = {"code", "test", "attribut"}
            empfohlen = [o for o in mit_marker
                         if (o["data"] or {}).get("recommended") is True
                         and o["type"] not in ENDTYPEN]
            ok(not empfohlen
               or all((o.get("children") or []) for o in empfohlen),
               f"alle {len(empfohlen)} empfohlenen Varianten (Nicht-Endtypen) "
               f"wurden weiterverfeinert")
        print(f"  i   {len(mit_marker)} Varianten-Marker: "
              f"{len([o for o in mit_marker if (o['data'] or {}).get('recommended') is False])} "
              f"nicht empfohlen, "
              f"{len([o for o in mit_marker if (o['data'] or {}).get('recommended') is True])} "
              f"empfohlen")

        # ------------------------------------------------ Ebenen (aus dem Baum)
        # Konzept: die Antwort zählt die Typen IM GANZEN Teilbaum
        # (_verfeinerungs_uebersicht) — nicht an fester Tiefe: die KI darf
        # 'idee → idee' Ketten bauen (VERFEINERUNG_ZIELE erlaubt Teilabläufe
        # sowie Ideen-Verkettung), wodurch konzept/design tiefer hängen.
        typ_global: dict = {}
        for o in eigener_baum:
            typ_global[o["type"]] = typ_global.get(o["type"], 0) + 1
        ebene2 = {t for t in typ_global if t in
                  ("konzept", "design")}
        ebene3 = {t for t in typ_global if t in
                  ("datenmodell", "prozess", "modul", "entscheidungstabelle")}
        ok(bool(ebene2),
           f"Konzept-/Design-Ebene im Baum ({sorted(ebene2) or '—'})")
        ok(bool(ebene3),
           f"Daten-/Prozess-/Modul-/ET-Ebene im Baum ({sorted(ebene3) or '—'})")
        code_objekte = [o for o in eigener_baum if o["type"] == "code"]
        ok(bool(code_objekte),
           f"Code-Ebene erreicht ({len(code_objekte)} Code-Objekte)")

        if kopf is None and isinstance(post, dict):
            # Direktpfad: die Schritte-Liste existiert hier komplett —
            # informativer Abdruck wie früher.
            print("\nSchritte des Laufs:")
            for s in post.get("schritte") or []:
                if s.get("fehler"):
                    print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene "
                          f"{s['ebene']} → FEHLER: {s['fehler']}")
                    continue
                print(f"  {s['schritt']}. [{s['objekt_typ']}] Ebene "
                      f"{s['ebene']} → {', '.join(s['typen']) or '— organischer Stopp'}  "
                      f"(Modell: {s['modell']})")
            for w in post.get("warnungen") or []:
                print(f"  ! {w}")

        # ------------------------------------------------------ Baum-Struktur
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

        blaetter = [o for o in eigener_baum if not (o.get("children") or [])]
        pfade = {b["id"]: kette(b["id"]) for b in blaetter}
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
        # Idempotenz AUS DEM BAUM: der 2. Lauf startet erst, wenn der 1.
        # fertig ist (Queue-Poll), sieht den vollständigen Baum und darf an
        # Knoten MIT KI-Kindern nichts mehr verändern. Deployment-Konsolidierung
        # (data.herkunft='deployment-konsolidierung') ist BEFUND-mäßig nicht
        # idempotent (_code_kind legt je Lauf neue code-Objekte an, Konzept
        # §7.5) — sie wird aus der Idempotenz-Bezugsmenge ausgeklammert und
        # ihr Delta als Info sichtbar gemacht.
        t0 = time.time()
        post2 = api("POST", f"/api/objekte/{wurzel_id}/verfeinern_vollstaendig")
        kopf2 = _auf_job_warten(post2, "2. Lauf (Idempotenz)")
        dauer2 = time.time() - t0
        print(f"\n2. Lauf beendet nach {dauer2:.1f} s\n")

        alle2 = api("GET", "/api/objekte")
        nach_id2 = {o["id"]: o for o in alle2}
        eigener_baum2 = [o for o in alle2 if _im_baum(o)]

        def _ki_objekt(o: dict) -> bool:
            return ((o.get("data") or {}).get("herkunft")
                    != "deployment-konsolidierung")

        ki_vorher = [o for o in eigener_baum if _ki_objekt(o)]
        ki_nachher = [o for o in eigener_baum2 if _ki_objekt(o)]
        dep_nachher = [o for o in eigener_baum2 if not _ki_objekt(o)]
        dep_vorher_count = len(eigener_baum) - len(ki_vorher)

        def wert2(name: str):
            if kopf2 is None:
                return post2.get(name)
            return _kopf_wert(kopf2, name)

        anzahl2 = wert2("anzahl_erzeugt")

        # §19.9-Vertrag im Baum: der 2. Lauf startet nach fertigem 1. Lauf.
        # Kontrakt (Wiederholbarkeit §10.1a): Knoten MIT KI-Kindern werden
        # übersprungen; kinderlose Nicht-Endtypen werden ERNEUT gefragt —
        # das Modell ist nicht deterministisch und kann diesmal Kinder
        # liefern ("beides ist korrekt"). Die INVARIANTE ist daher die
        # Struktur, nicht eine Neu-Zahl von 0: nichts doppelt, Wachstum
        # nur an zuvor kinderlosen Knoten.
        def _ki_kinder(o: dict) -> list:
            return sorted(kid for kid in (o.get("children") or [])
                          if kid in nach_id2 and _ki_objekt(nach_id2[kid]))

        vorher_kinder = {o["id"]: _ki_kinder(o) for o in ki_vorher}
        nachher_kinder = {o["id"]: _ki_kinder(o) for o in ki_nachher}
        mit_kindern = [oid for oid in vorher_kinder if vorher_kinder[oid]]
        # Exakt-Gleichheit an Knoten MIT KI-Kindern: weder Verlust noch
        # Verdopplung (Neuanlage einer zweiten Hierarchie).
        ok(all(vorher_kinder[oid] == nachher_kinder.get(oid, [])
               for oid in mit_kindern),
           f"keine der {len(mit_kindern)} bereits verfeinerten Knoten verlor "
           f"oder verdoppelte KI-Kinder")
        gained = [oid for oid in nachher_kinder
                  if set(nachher_kinder[oid]) - set(vorher_kinder.get(oid, []))]
        ok(all(not vorher_kinder.get(oid) for oid in gained),
           f"neue KI-Kinder nur an zuvor kinderlosen Knoten ({len(gained)})")

        # Antwort-Buchhaltung gegen den Baum: die neu hängenden Objekte
        # (Kinder-Listen-Diff über alle Eltern) müssen exakt der
        # Antwort-Zahl entsprechen und im Objekt-Listing erscheinen.
        vorher_roh = {o["id"]: set(o.get("children") or [])
                      for o in eigener_baum}
        nachher_roh = {o["id"]: set(o.get("children") or [])
                       for o in eigener_baum2}
        neue_ids = sorted({k for oid in nachher_roh
                           for k in (nachher_roh[oid]
                                     - vorher_roh.get(oid, set()))})
        if anzahl2 is not None:
            ok(len(neue_ids) == anzahl2,
               f"Antwort-Neu ({anzahl2}) == im Baum neu hängende Objekte "
               f"({len(neue_ids)})")
        ok(all(k in nach_id2 for k in neue_ids),
           f"alle {len(neue_ids)} neuen Objekte sind über GET /api/objekte "
           f"sichtbar")
        if len(dep_nachher) > dep_vorher_count:
            print(f"  i   BEFUND: Deployment-Konsolidierung erzeugte "
                  f"{len(dep_nachher) - dep_vorher_count} neue code-Objekte "
                  f"im 2. Lauf (nicht idempotent: generiere_deployment_stack "
                  f"/ _code_kind, Konzept §7.5)")
        ok(any(o["type"] == "code" for o in eigener_baum2),
           "der Baum steht nach dem 2. Lauf weiter")
        if isinstance(post2, dict) and kopf2 is None:
            ok(post2.get("kanten") == [],
               "2. Lauf (Direktpfad): kanten == []")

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
