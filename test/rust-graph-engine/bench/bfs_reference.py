"""Python-Referenz-BFS (Fallback + Benchmark-Baseline).

Semantik identisch zu julyve_graph (Rust): downstream-BFS mit visited-Set,
minimale Tiefe, Startknoten ausgeschlossen. Wird vom graph_engine-Dispatcher
als Fallback benutzt, wenn das Rust-Modul nicht kompiliert ist.
"""
from __future__ import annotations

from collections import deque


def blast_radius_py(edges, start_node: str, max_depth: int = 0) -> dict:
    """Downstream-BFS in Python (Referenz/Fallback).

    edges: Liste (source_id, target_id) — optional 3-Tupel mit edge_type.
    max_depth: 0 = unbegrenzt.
    """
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
