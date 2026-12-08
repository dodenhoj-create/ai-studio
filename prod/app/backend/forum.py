# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Forum: Kategorien, Threads, Posts mit Volltextsuche (Konzept §20).

Speicherung als Flat-Files unter data/forum/ — gleiches Muster wie storage.py:
- data/forum/kategorien.json           → {"kategorien": [...]}
- data/forum/threads/<id>/thread.json  → Thread-Metadaten
- data/forum/threads/<id>/posts.json   → {"posts": [...]}

Lesen (GET) ist öffentlich, Schreiben (POST) erfordert JWT.
Volltextsuche: einfacher Python-Substring-Scan über Threads + Posts
(case-insensitive). Kein externes FTS-Backend nötig.
"""
import json
import time
import uuid
from pathlib import Path

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, auth_middleware
from .config import DATA_DIR

FORUM_DIR = DATA_DIR / "forum"
THREADS_DIR = FORUM_DIR / "threads"


# ---------------------------------------------------------------- Helpers

def _schreibe_json(pfad: Path, daten) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def _lade_json(pfad: Path, default):
    if not pfad.is_file():
        return default
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, KeyError):
        return default


def _lade_kategorien() -> list[dict]:
    daten = _lade_json(FORUM_DIR / "kategorien.json", {"kategorien": []})
    return daten.get("kategorien", [])


def _schreibe_kategorien(kategorien: list[dict]) -> None:
    _schreibe_json(FORUM_DIR / "kategorien.json", {"kategorien": kategorien})


def _lade_thread(tid: str) -> dict:
    p = THREADS_DIR / tid / "thread.json"
    if not p.is_file():
        raise ForumNichtGefunden(f"Thread nicht gefunden: {tid}")
    return json.loads(p.read_text(encoding="utf-8"))


def _schreibe_thread(thread: dict) -> None:
    _schreibe_json(THREADS_DIR / thread["id"] / "thread.json", thread)


def _lade_posts(tid: str) -> list[dict]:
    daten = _lade_json(THREADS_DIR / tid / "posts.json", {"posts": []})
    return daten.get("posts", [])


def _schreibe_posts(tid: str, posts: list[dict]) -> None:
    _schreibe_json(THREADS_DIR / tid / "posts.json", {"posts": posts})


def _alle_threads() -> list[dict]:
    """Alle Thread-Metadaten laden (ohne Posts)."""
    if not THREADS_DIR.is_dir():
        return []
    out = []
    for verz in sorted(THREADS_DIR.iterdir()):
        p = verz / "thread.json"
        if verz.is_dir() and p.is_file():
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
    return out


def _thread_mit_posts(tid: str) -> dict:
    thread = _lade_thread(tid)
    thread["posts"] = _lade_posts(tid)
    return thread


def _kategorie_oder_fehler(kategorie_id: str) -> dict:
    for k in _lade_kategorien():
        if k["id"] == kategorie_id:
            return k
    raise ForumNichtGefunden(f"Kategorie nicht gefunden: {kategorie_id}")


def _anzahl_posts(tid: str) -> int:
    return len(_lade_posts(tid))


def _letzter_post(tid: str) -> dict | None:
    posts = _lade_posts(tid)
    return posts[-1] if posts else None


async def _user_name(user_id: str) -> str:
    """User-Name auflösen (für Anzeige). Fallback: 'Unbekannt'."""
    u = await auth.get_user_by_id(user_id)
    return u["name"] if u else "Unbekannt"


# ---------------------------------------------------------------- Exceptions

class ForumNichtGefunden(Exception):
    pass


# ---------------------------------------------------------------- Models

class KategorieCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    beschreibung: str = ""


class ThreadCreate(BaseModel):
    titel: str = Field(..., min_length=1, max_length=200)
    inhalt: str = Field(..., min_length=1)


class PostCreate(BaseModel):
    inhalt: str = Field(..., min_length=1)


# ---------------------------------------------------------------- Seed-Daten

_SEED_KATEGORIEN = [
    {"name": "Allgemein", "beschreibung": "Allgemeine Diskussionen"},
    {"name": "Projekte", "beschreibung": "Projekt-Vorstellungen und Feedback"},
    {"name": "Support", "beschreibung": "Hilfe und Fehlerberichte"},
    {"name": "Feature Requests", "beschreibung": "Wünsche und Ideen für neue Features"},
]


def _seed_kategorien() -> None:
    """Standard-Kategorien anlegen, wenn noch keine existieren."""
    if not _lade_kategorien():
        kategorien = [
            {
                "id": f"kat-{uuid.uuid4().hex[:6]}",
                "name": k["name"],
                "beschreibung": k["beschreibung"],
                "created": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
            }
            for k in _SEED_KATEGORIEN
        ]
        _schreibe_kategorien(kategorien)


# ---------------------------------------------------------------- CRUD

def kategorien() -> list[dict]:
    """Alle Kategorien mit Thread-Anzahl und letztem Post."""
    _seed_kategorien()
    out = []
    for k in _lade_kategorien():
        threads = [t for t in _alle_threads() if t["kategorie_id"] == k["id"]]
        letzter = None
        if threads:
            neueste = sorted(threads, key=lambda t: t["modified"])[-1]
            letzter_post = _letzter_post(neueste["id"])
            if letzter_post:
                letzter = {
                    "thread_id": neueste["id"],
                    "titel": neueste["titel"],
                    "autor": letzter_post["autor_name"],
                    "ts": letzter_post["ts"],
                }
        out.append({**k, "anzahl_threads": len(threads), "letzter_post": letzter})
    return out


def kategorie_erstellen(name: str, beschreibung: str = "") -> dict:
    kid = f"kat-{uuid.uuid4().hex[:6]}"
    kategorie = {
        "id": kid,
        "name": name,
        "beschreibung": beschreibung,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
    }
    kategorien_liste = _lade_kategorien()
    kategorien_liste.append(kategorie)
    _schreibe_kategorien(kategorien_liste)
    return kategorie


def threads(kategorie_id: str) -> list[dict]:
    """Alle Threads einer Kategorie, neueste zuerst."""
    _kategorie_oder_fehler(kategorie_id)
    out = []
    for t in _alle_threads():
        if t["kategorie_id"] != kategorie_id:
            continue
        anzahl = _anzahl_posts(t["id"])
        letzter = _letzter_post(t["id"])
        out.append({
            **t,
            "anzahl_posts": anzahl,
            "letzter_post": letzter,
        })
    # Neueste zuerst
    out.sort(key=lambda t: t["modified"], reverse=True)
    return out


def thread_erstellen(kategorie_id: str, titel: str, inhalt: str,
                     user: dict) -> dict:
    kategorie = _kategorie_oder_fehler(kategorie_id)
    tid = f"thread-{uuid.uuid4().hex[:8]}"
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    thread = {
        "id": tid,
        "kategorie_id": kategorie_id,
        "kategorie_name": kategorie["name"],
        "titel": titel,
        "autor_id": user["id"],
        "autor_name": user["name"],
        "created": jetzt,
        "modified": jetzt,
    }
    _schreibe_thread(thread)

    # Erster Post
    post = {
        "id": f"post-{uuid.uuid4().hex[:8]}",
        "thread_id": tid,
        "autor_id": user["id"],
        "autor_name": user["name"],
        "inhalt": inhalt,
        "created": jetzt,
        "ts": jetzt,
    }
    _schreibe_posts(tid, [post])
    return {**thread, "posts": [post]}


def thread(tid: str) -> dict:
    """Thread mit allen Posts."""
    return _thread_mit_posts(tid)


def post_erstellen(thread_id: str, inhalt: str, user: dict) -> dict:
    thread = _lade_thread(thread_id)
    pid = f"post-{uuid.uuid4().hex[:8]}"
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    post = {
        "id": pid,
        "thread_id": thread_id,
        "autor_id": user["id"],
        "autor_name": user["name"],
        "inhalt": inhalt,
        "created": jetzt,
        "ts": jetzt,
    }
    posts = _lade_posts(thread_id)
    posts.append(post)
    _schreibe_posts(thread_id, posts)

    # Thread modified aktualisieren
    thread["modified"] = jetzt
    _schreibe_thread(thread)
    return post


def post_loeschen(thread_id: str, post_id: str, user: dict) -> int:
    posts = _lade_posts(thread_id)
    vorher = len(posts)
    posts = [p for p in posts if p["id"] != post_id]
    if len(posts) == vorher:
        raise ForumNichtGefunden(f"Post nicht gefunden: {post_id}")
    # Nur eigene Posts löschen (oder Admin)
    p = next((p for p in _lade_posts(thread_id) if p["id"] == post_id), None)
    if p and p["autor_id"] != user["id"] and user.get("rolle") != "admin":
        raise HTTPException(403, "Nur eigene Posts löschbar")
    _schreibe_posts(thread_id, posts)
    return 1


def thread_loeschen(thread_id: str, user: dict) -> int:
    """Thread löschen — nur eigener Thread oder Admin."""
    thread = _lade_thread(thread_id)
    if thread["autor_id"] != user["id"] and user.get("rolle") != "admin":
        raise HTTPException(403, "Nur eigene Threads löschbar")
    posts = _lade_posts(thread_id)
    # Verzeichnis löschen
    import shutil
    shutil.rmtree(THREADS_DIR / thread_id, ignore_errors=True)
    return 1 + len(posts)


# ---------------------------------------------------------------- Suche

def suche(q: str) -> list[dict]:
    """Volltextsuche über Thread-Titel und Post-Inhalte (case-insensitive).

    Scannt alle Threads + Posts. Einfacher Python-Substring-Scan —
    kein externes FTS-Backend nötig.
    """
    begriff = q.lower().strip()
    if not begriff:
        return []
    treffer = []
    for t in _alle_threads():
        # Thread-Titel treffen?
        if begriff in t["titel"].lower():
            treffer.append({
                "typ": "thread",
                "thread_id": t["id"],
                "titel": t["titel"],
                "kategorie_name": t.get("kategorie_name", ""),
                "autor": t["autor_name"],
                "created": t["created"],
            })
            continue  # Thread-Titel-Match: Posts nicht mehr einzeln listen
        # Post-Inhalte treffen?
        for p in _lade_posts(t["id"]):
            if begriff in p["inhalt"].lower():
                treffer.append({
                    "typ": "post",
                    "thread_id": t["id"],
                    "titel": t["titel"],
                    "kategorie_name": t.get("kategorie_name", ""),
                    "post_id": p["id"],
                    "autor": p["autor_name"],
                    "created": p["created"],
                    "snippet": _snippet(p["inhalt"], begriff),
                })
    return treffer


def _snippet(text: str, begriff: str, laenge: int = 80) -> str:
    """Kurzes Snippet um den Treffer herum."""
    i = text.lower().find(begriff)
    if i < 0:
        return text[:laenge] + "…" if len(text) > laenge else text
    start = max(0, i - 20)
    end = min(len(text), i + laenge)
    s = text[start:end]
    if start > 0:
        s = "…" + s
    if end < len(text):
        s += "…"
    return s
