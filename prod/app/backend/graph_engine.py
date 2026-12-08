# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""graph_engine — Rust-Beschleunigte Blast-Radius-Analyse (v005 Sprint, Task t_fb6bb9f2).

 Dispatcher-Layer: nutzt das native Modul `julyve_graph` (Rust/PyO3), wenn
 verfuegbar; faellt sonst auf die Python-Referenz-BFS zurueck
 (bench/bfs_reference.py-Semantik, hier inline).

 Backend-Vertrag (vom MCP-Tool eam_calculate_blast_radius gerufen):
   result = berechne_blast_radius(edges, start_node, max_depth)
   edges: Liste (source_id, target_id[, edge_type]) — UUID-Strings
   start_node: UUID-String
   max_depth: 1..=6 (0 wird hier auf unbegrenzt abgebildet)
   => dict {affected_count, items: [{id, depth, via}], by_depth: {...},
            edge_count, max_depth_reached, engine: "rust"|"python"}

 Der gecachte Store (GraphStore) baut die Adjazenzliste einmal (O(E)) und
 bedient jede Abfrage in O(V+E): Fuer wiederholte Abfragen (MCP, Dashboards)
 amortisiert sich der Aufbau sofort.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

log = logging.getLogger(__name__)

# ---- Rust-Modul laden (optional) -------------------------------------------

try:  # pragma: no cover — Import-Pfad hängt vom Build umgebungsabhängig ab
    import julyve_graph as _rust  # type: ignore[import-not-found]

    _RUST_OK = hasattr(_rust, "blast_radius")
except ImportError:
    _rust = None
    _RUST_OK = False

ENGINE = "rust" if _RUST_OK else "python"


def engine_info() -> dict:
    """Diagnostik: welche Engine ist aktiv (MCP-Response, /api/health)."""
    info: dict = {"engine": ENGINE}
    if _RUST_OK:
        info["engine_version"] = getattr(_rust, "__version__", "?")
    return info


# ---- Python-Referenz-BFS (Fallback, identische Semantik) -------------------

def _blast_radius_py(edges, start_node: str, max_depth: int) -> dict:
    adj: dict[str, list[tuple[str, str | None]]] = {}
    for edge in edges:
        s, t = edge[0], edge[1]
        et = edge[2] if len(edge) > 2 else None
        adj.setdefault(s, []).append((t, et))

    visited = {start_node}
    queue: deque[tuple[str, int]] = deque([(start_node, 0)])
    parent: dict[str, tuple[str, str | None]] = {}
    items: list[dict] = []
    edge_count = 0
    max_reached = 0
    by_depth: dict[int, list[str]] = {}

    while queue:
        node, depth = queue.popleft()
        for t, et in adj.get(node, ()):  # noqa: B007
            edge_count += 1
            if t in visited:
                continue
            nd = depth + 1
            if max_depth > 0 and nd > max_depth:
                continue
            visited.add(t)
            parent[t] = (node, et)
            by_depth.setdefault(nd, []).append(t)
            items.append({"id": t, "depth": nd, "via": []})
            max_reached = max(max_reached, nd)
            queue.append((t, nd))

    if parent:
        for it in items:
            via: list[str] = []
            cur: str | None = it["id"]
            while cur is not None and cur in parent:
                p, et = parent[cur]
                via.append(et if et is not None else "")
                cur = p
            via.reverse()
            it["via"] = via

    items.sort(key=lambda i: (i["depth"], i["id"]))
    for ids in by_depth.values():
        ids.sort()
    return {
        "affected_count": len(items),
        "items": items,
        "by_depth": {str(d): ids for d, ids in sorted(by_depth.items())},
        "edge_count": edge_count,
        "max_depth_reached": max_reached,
        "engine": "python",
    }


# ---- Gecachter Graph pro Workspace/Edges-Set -------------------------------

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple, tuple[float, object, dict]] = {}
_CACHE_TTL_SEC = 120.0  # Edge-Sets ändern sich selten; DB-Layer invalidiert via Cache-Rev
_CACHE_MAX = 16         # bis 16 Workspace-Graphen gehalten (LRU-artig per Alter)


def _cache_get(schluessel: tuple):
    with _CACHE_LOCK:
        eintrag = _CACHE.get(schluessel)
        if eintrag is None:
            return None
        alter, store, meta = eintrag
        if time.monotonic() - alter > _CACHE_TTL_SEC:
            _CACHE.pop(schluessel, None)
            return None
        return store, meta


def _cache_put(schluessel: tuple, store, meta: dict) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            aeltester = min(_CACHE, key=lambda k: _CACHE[k][0])
            _CACHE.pop(aeltester, None)
        _CACHE[schluessel] = (time.monotonic(), store, meta)


def graph_cache_leeren() -> int:
    """Cache invalidieren (von eam_cache.invalidate_workspace nachziehbar)."""
    with _CACHE_LOCK:
        n = len(_CACHE)
        _CACHE.clear()
        return n


# ---- Oeffentliche API ----------------------------------------------------------

def berechne_blast_radius(edges, start_node: str, max_depth: int = 3,
                          cache_key: str | None = None) -> dict:
    """Blast-Radius via Rust (falls verfuegbar), sonst Python-Fallback.

    edges: Liste (source, target[, edge_type]); cache_key identifiziert das
    Edge-Set (z.B. "{workspace_id}:rev") — gleicher Key => gecachter Store.
    """
    if not edges:
        return _blast_radius_py(edges, start_node, max_depth)

    if max_depth <= 0:
        max_depth = 0  # 0 = unbegrenzt (Rust- und Python-Semantik)

    if _RUST_OK:
        try:
            return _rust_blast(edges, start_node, max_depth, cache_key)
        except Exception as e:  # noqa: BLE001 — Rust-Fehler => Fallback
            log.warning("julyve_graph-Fehler (%s) — Python-Fallback", e)

    return _blast_radius_py(edges, start_node, max_depth)


def _rust_blast(edges, start_node: str, max_depth: int,
                cache_key: str | None) -> dict:
    """Rust-Pfad: mit Store-Cache, sonst stateless. Produktivpfad ist
    blast_radius_json (ein String über die FFI-Grenze) + orjson-Decode."""
    try:
        import orjson as _orjson
    except ImportError:
        import json as _orjson  # stdlib-Fallback (decode-only)

    if cache_key:
        geholt = _cache_get(("rust", cache_key))
        if geholt is not None:
            store, meta = geholt
            return _store_result(_orjson, store, start_node, max_depth,
                                 meta, cached=True)

    edges2: list[tuple[str, str]]
    types2: list[str] | None
    hat_types = any(len(e) > 2 for e in edges)
    if hat_types:
        edges2 = [(e[0], e[1]) for e in edges]
        types2 = [(e[2] if len(e) > 2 else "") for e in edges]
    else:
        edges2 = [(e[0], e[1]) for e in edges]
        types2 = None

    if cache_key is not None:
        store = _rust.GraphStore(edges2, types2)
        meta = {"knoten": store.stats()[0], "kanten": len(edges2)}
        _cache_put(("rust", cache_key), store, meta)
        return _store_result(_orjson, store, start_node, max_depth,
                             meta, cached=False)

    r = _rust.blast_radius(edges2, start_node, max_depth, types2)
    return r


def _store_result(orjson_mod, store, start_node: str, max_depth: int,
                  meta: dict, cached: bool) -> dict:
    """Store-Abfrage via JSON-Pfad (Falls das Wheel älter ist: dict-Pfad)."""
    json_fn = getattr(store, "blast_radius_json", None)
    if json_fn is not None:
        r = orjson_mod.loads(json_fn(start_node, max_depth))
    else:
        r = store.blast_radius(start_node, max_depth)
    r["engine"] = "rust"
    r["cached"] = cached
    r["cache_meta"] = meta
    return r
