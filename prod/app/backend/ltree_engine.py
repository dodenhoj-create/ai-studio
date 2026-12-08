# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""ltree_engine — Rust-beschleunigte ltree-Hierarchie-Operationen
(v005 Sprint, Task t_7327cf07).

Dispatcher-Layer wie graph_engine.py: nutzt das native Modul `julyve_ltree`
(Rust/PyO3), wenn verfuegbar; faellt sonst auf die Python-Referenz-
Implementierung zurueck (identische Semantik, hier inline).

Backend-Vertrag:
  ltree_engine.subtree_indices(paths, root, cache_key=None) -> dict
    paths: Liste hierarchy_path-Strings (z.B. aus architecture_nodes)
    root:  ltree-Pfad des Teilbaum-Wurzelknotens
    => {indices: [int], rel_depths: [int], count: int, engine, cached}

Semantik deckungsgleich zu SQL `hierarchy_path <@ root::ltree`:
- Root selbst ist im Ergebnis (ltree-`<@`-Konvention)
- Level-Order-Reihenfolge der Indices (strukturell deterministisch);
  fuer SQL-zeilengleiche Ausgabe sortiert der Aufrufer (ORDER BY im
  Detail-SELECT) bzw. nutzt depth_sort.
- Mehrfach-Parents (Diamanten): erste Ankunft = minimale relative Tiefe

Store-Cache: der gecachte LtreeStore baut die Hierarchie einmal pro
Cache-Generation (Key z.B. "{ws}:r{eam_cache.revision(ws)}") und bedient
weitere subtree()-Abfragen ohne Neuaufbau. Mutationen invalidieren via
neuer Revision — gleiches Muster wie graph_engine.py.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)

# ---- Rust-Modul laden (optional) -------------------------------------------

try:  # pragma: no cover — Import-Pfad haengt vom Build umgebungsabhaengig ab
    import julyve_ltree as _rust  # type: ignore[import-not-found]

    _RUST_OK = hasattr(_rust, "subtree")
except ImportError:
    _rust = None
    _RUST_OK = False

ENGINE = "rust" if _RUST_OK else "python"


def _engine_name() -> str:
    """Aktiver Engine-Name (dynamisch — Fallback-Tests patchen _RUST_OK)."""
    return "rust" if _RUST_OK else "python"


def engine_info() -> dict:
    """Diagnostik: welche Engine ist aktiv (/api/health, Responses)."""
    info: dict = {"engine": _engine_name()}
    if _RUST_OK:
        info["engine_version"] = getattr(_rust, "__version__", "?")
    return info


# ---- Python-Referenz (Fallback, identische Semantik) ------------------------

import re as _re

_LABEL_RE = _re.compile(r"[A-Za-z0-9_-]+\Z")


def parse_pfad(pfad: str) -> list[str]:
    """ltree-Pfad -> Label-Liste (leer = ungültig), wie Rust parse_ltree.

    Label-Syntax: [A-Za-z0-9_-] (ltree erlaubt Bindestriche — echter
    Bestand: "aistudio-prod"); Backend-Input-Regel ([A-Za-z0-9_], max.
    31 Ebenen) ist eine API-Ebene drüber und hier nicht wirksam.
    """
    if not pfad:
        return []
    teile = pfad.split(".")
    for t in teile:
        if not t or len(t) > 255 or not _LABEL_RE.match(t):
            return []
    return teile


def _subtree_py(paths: list[str], root: str) -> dict:
    ref = parse_pfad(root)
    if not ref:
        return {"indices": [], "rel_depths": [], "count": 0}
    rp = ".".join(ref) + "."
    indices: list[int] = []
    depths: list[int] = []
    tiefe_of: dict[int, int] = {}
    for i, p in enumerate(paths):
        lab = parse_pfad(p)
        if not lab:
            continue
        text = ".".join(lab)
        if text == ".".join(ref) or text.startswith(rp):
            tief = len(lab) - len(ref)
            indices.append(i)
            depths.append(tief)
            tiefe_of[i] = tief
    # Level-Order (Tiefe, Eingabe-Reihenfolge) — wie die Rust-Engine.
    reihen = sorted(range(len(indices)), key=lambda k: (depths[k], indices[k]))
    return {
        "indices": [indices[k] for k in reihen],
        "rel_depths": [depths[k] for k in reihen],
        "count": len(indices),
    }


def _depth_sort_py(paths: list[str]) -> dict:
    zeilen: list[tuple[int, list[str], int]] = []
    for i, p in enumerate(paths):
        lab = parse_pfad(p)
        zeilen.append((len(lab), lab, i))
    zeilen.sort(key=lambda z: (z[0], z[1], z[2]))
    return {
        "items": [paths[z[2]] for z in zeilen],
        "depths": [z[0] for z in zeilen],
        "orig_indices": [z[2] for z in zeilen],
    }


def _lca_py(a: str, b: str) -> str:
    aa = parse_pfad(a)
    bb = parse_pfad(b)
    if not aa or not bb:
        return ""
    n = min(len(aa), len(bb))
    i = 0
    while i < n and aa[i] == bb[i]:
        i += 1
    return ".".join(aa[:i]) if i else ""


def _is_descendant_py(path: str, ancestor: str) -> bool:
    p = parse_pfad(path)
    a = parse_pfad(ancestor)
    return bool(a) and len(p) >= len(a) and p[: len(a)] == a


# ---- Gecachter Store pro Cache-Generation -----------------------------------

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, object, list[str]]] = {}
_CACHE_TTL_SEC = 120.0
_CACHE_MAX = 16


def _cache_get(key: str):
    with _CACHE_LOCK:
        eintrag = _CACHE.get(key)
        if eintrag is None:
            return None
        alter, store, paths = eintrag
        if time.monotonic() - alter > _CACHE_TTL_SEC:
            _CACHE.pop(key, None)
            return None
        return store, paths


def _cache_put(key: str, store, paths: list[str]) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            aeltester = min(_CACHE, key=lambda k: _CACHE[k][0])
            _CACHE.pop(aeltester, None)
        _CACHE[key] = (time.monotonic(), store, paths)


def ltree_cache_leeren() -> int:
    """Cache invalidieren (kann von eam_cache.invalidate_workspace gezogen
    werden; produktiv reicht die Rev-Key-Invalidierung)."""
    with _CACHE_LOCK:
        n = len(_CACHE)
        _CACHE.clear()
        return n


def store_fuer(key: str, paths: list[str] | None):
    """Gecachten Store holen; bei Bedarf neu bauen.

    paths=None: Nur-Cache-Lookup (None ohne Treffer). Mit paths: baut den
    Store (Rust) bzw. merkt nur die Pfade (Fallback-Modus).
    """
    geholt = _cache_get(key)
    if geholt is not None:
        return geholt[0]
    if paths is None:
        return None
    store = _rust.LtreeStore(paths) if _RUST_OK else paths
    _cache_put(key, store, paths)
    return store


def subtree_indices(paths: list[str], root: str,
                    cache_key: str | None = None) -> dict:
    """Teilbaum-Indices via Rust (falls verfuegbar), sonst Python-Fallback.

    Mit cache_key wird der Store (bzw. Pfad-Liste im Fallback) gecacht;
    gleicher Key => keine Neuaufbau-Kosten (Response: cached=true).
    """
    if cache_key:
        geholt = _cache_get(cache_key)
        if geholt is not None:
            erg = _store_subtree(geholt[0], root)
            erg["cached"] = True
        else:
            store = _rust.LtreeStore(paths) if _RUST_OK else paths
            _cache_put(cache_key, store, paths)
            erg = _store_subtree(store, root)
            erg["cached"] = False
    else:
        erg = (
            _dict_aus_json(_rust.subtree_json(paths, root))
            if _RUST_OK
            else _subtree_py(paths, root)
        )
        erg["cached"] = False
    erg["engine"] = _engine_name()
    return erg


def _store_subtree(store, root: str) -> dict:
    """Store-Abfrage; JSON-Pfad (schnell) mit dict-Fallback."""
    if _RUST_OK and not isinstance(store, list):
        json_fn = getattr(store, "subtree_json", None)
        if json_fn is not None:
            return _dict_aus_json(json_fn(root))
        r = store.subtree(root)
        return {
            "indices": list(r["indices"]),
            "rel_depths": list(r["rel_depths"]),
            "count": r["count"],
        }
    return _subtree_py(store, root)


def _dict_aus_json(json_str: str) -> dict:
    try:
        import orjson as _orjson

        return _orjson.loads(json_str)
    except ImportError:
        import json

        return json.loads(json_str)


# ---- Oeffentliche API (Einzel-Operationen, stateless) -----------------------


def depth_sort_pfade(paths: list[str]) -> dict:
    """(nlevel, ltree-Ordnung)-sortierte Pfade; Rust falls verfuegbar."""
    if _RUST_OK:
        erg = _dict_aus_json(_rust.depth_sort_json(paths))
    else:
        erg = _depth_sort_py(paths)
    erg["engine"] = _engine_name()
    return erg


def lca(a: str, b: str) -> str:
    """Lowest Common Ancestor beider Pfade ('' ohne gemeinsames Label)."""
    if _RUST_OK:
        return _rust.lca(a, b)
    return _lca_py(a, b)


def ist_nachfahre(path: str, ancestor: str) -> bool:
    """`path <@ ancestor`-Semantik (Ancestor selbst zaehlt mit)."""
    if _RUST_OK:
        return _rust.is_descendant(path, ancestor)
    return _is_descendant_py(path, ancestor)


def nlevel(pfad: str) -> int:
    """Label-Anzahl (0 bei ungültigem/leerem Pfad)."""
    if _RUST_OK:
        return _rust.nlevel(pfad)
    return len(parse_pfad(pfad))
