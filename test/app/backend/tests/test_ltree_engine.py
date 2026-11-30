# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Unit-Tests: Python-Dispatcher ltree_engine (Fallback-Semantik + Cache).

Laufen im Container: docker exec aistudio-test sh -c 'cd /app &&
python -m pytest backend/tests/test_ltree_engine.py -q'
"""
from __future__ import annotations

import sys
import unittest
from unittest import mock

from backend.ltree_engine import (
    ENGINE,
    _depth_sort_py,
    _is_descendant_py,
    _lca_py,
    _subtree_py,
    depth_sort_pfade,
    ist_nachfahre,
    lca,
    nlevel,
    parse_pfad,
    subtree_indices,
)


class TestParse(unittest.TestCase):
    def test_gueltig(self):
        self.assertEqual(parse_pfad("root.a1.b2"), ["root", "a1", "b2"])
        self.assertEqual(parse_pfad("A_b.9x"), ["A_b", "9x"])

    def test_ungueltig(self):
        for p in ("", "a..b", "a.b.", ".a", "a.ßb", "a b.c", "a.b c"):
            self.assertEqual(parse_pfad(p), [], p)

    def test_label_bindestrich(self):
        # ltree erlaubt Bindestriche (echter Bestand: "aistudio-prod")
        self.assertEqual(
            parse_pfad("root.ws_x.aistudio-prod"),
            ["root", "ws_x", "aistudio-prod"],
        )

    def test_nlevel(self):
        self.assertEqual(nlevel("a.b.c"), 3)
        self.assertEqual(nlevel("x"), 1)
        self.assertEqual(nlevel(""), 0)
        self.assertEqual(nlevel("a..b"), 0)


class TestSubtreePy(unittest.TestCase):
    def test_inkl_root_und_level_order(self):
        paths = ["w", "w.a", "w.a.b", "root"]
        erg = _subtree_py(paths, "w")
        self.assertEqual(erg["indices"], [0, 1, 2])
        self.assertEqual(erg["rel_depths"], [0, 1, 2])
        self.assertEqual(erg["count"], 3)

    def test_zweig_grenzen(self):
        paths = ["a", "ab", "ab.c", "a.c"]
        erg = _subtree_py(paths, "a")
        self.assertEqual(erg["indices"], [0, 3])  # "ab"-Familie raus

    def test_root_fehlt(self):
        paths = ["x.a", "x.a.b", "y"]
        erg = _subtree_py(paths, "x")
        self.assertEqual(erg["indices"], [0, 1])

    def test_anderes_root_format(self):
        self.assertEqual(_subtree_py(["a.b"], "gibtsnicht")["count"], 0)


class TestAncestryFns(unittest.TestCase):
    def test_lca(self):
        self.assertEqual(_lca_py("r.a.b", "r.a.x"), "r.a")
        self.assertEqual(_lca_py("r", "r.a"), "r")
        self.assertEqual(_lca_py("a.b", "a.b"), "a.b")
        self.assertEqual(_lca_py("x.y", "a.b"), "")

    def test_is_descendant(self):
        self.assertTrue(_is_descendant_py("a.b.c", "a"))
        self.assertTrue(_is_descendant_py("a.b.c", "a.b.c"))  # SQL-<@: selbst
        self.assertFalse(_is_descendant_py("ab.c", "a"))
        self.assertFalse(_is_descendant_py("a.b", "a.b.c"))

    def test_depth_sort(self):
        paths = ["b", "a.b.c", "a", "a.b", "a.a", "b.a"]
        erg = _depth_sort_py(paths)
        self.assertEqual(erg["items"], ["a", "b", "a.a", "a.b", "b.a", "a.b.c"])
        self.assertEqual(erg["depths"], [1, 1, 2, 2, 2, 3])
        self.assertEqual(erg["orig_indices"], [2, 0, 4, 3, 5, 1])


class TestDispatcher(unittest.TestCase):
    """cache_key-Pfad: Store-Cache bedient wiederholte Abfragen."""

    def test_fallback_ohne_rust(self):
        with mock.patch("backend.ltree_engine._RUST_OK", False):
            from backend import ltree_engine as le

            le.ltree_cache_leeren()
            erg = le.subtree_indices(["w", "w.a"], "w", cache_key="ws-1")
            self.assertEqual(erg["engine"], "python")
            self.assertEqual(erg["indices"], [0, 1])
            self.assertFalse(erg["cached"])
            # zweiter Aufruf: Cache-Treffer (Pfad-Liste gecacht)
            erg2 = le.subtree_indices(["w", "w.a"], "w", cache_key="ws-1")
            self.assertTrue(erg2["cached"])
            self.assertEqual(erg2["indices"], [0, 1])

    def test_stateless_ohne_cache_key(self):
        erg = subtree_indices(["w", "w.a", "w.a.b"], "w.a")
        # Engine egal (rust/python) — Semantik identisch
        self.assertEqual(erg["indices"], [1, 2])
        self.assertEqual(erg["rel_depths"], [0, 1])

    def test_depth_sort_und_lCA_dispatch(self):
        erg = depth_sort_pfade(["b", "a.b", "a"])
        self.assertEqual(erg["items"][0], "a")
        self.assertEqual(lca("a.b.c", "a.b.x"), "a.b")
        self.assertTrue(ist_nachfahre("a.b.c", "a.b.c"))


if __name__ == "__main__":
    unittest.main()
