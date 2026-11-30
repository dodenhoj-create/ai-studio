#!/usr/bin/env python
"""Benchmark: Rust-PII-Scrubber (julyve_pii) vs Python-Engine (pii_tokenizer)
vs Legacy-Scrubber (pii_scrubber) — Scrubbing-Speed bei 10KB/100KB/1MB,
Pattern-Match-Count, Rehydrate. Output: docs/rust_pii_benchmark.md + JSON.

Lauf (Wheel instal­liert): python bench_pii.py [--out docs]
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "..", "app", "backend"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import julyve_pii as jp
except ImportError:
    print("julyve_pii nicht installiert — Wheel bauen: build-wheel.sh")
    sys.exit(1)

from pii_tokenizer import PiiTokenMap  # noqa: E402 (Backend-Pfad oben)
from pii_scrubber import scrub_text as legacy_scrub  # noqa: E402

SIZES = [10_000, 100_000, 1_000_000]
NAMES = ["Max Müller", "Anna Schmidt", "Julian Dodenhoff", "Harald Weber"]


def synth_text(size: int) -> str:
    """Text mit bekannten PII-/Secret-Mustern in realistischer Dichte."""
    seg = ("Der Server srv-app-{i} laeuft seit 2023 mit Version 4. Owner ist "
           "Max Müller, Kontakt max.mueller@firma.de, Tel +49 170 1234567. "
           "IBAN DE89 3704 0044 0532 0130 00, BIC COBADEFFXXX. "
           "Backup-Key sk-abcdEFGH12345678. Port 5432, Score 99.5, Jahr 2024. ")
    reps = max(1, size // len(seg) + 1)
    return (seg * reps)[:size]


def bench(fn, text: str, map_factory, repeats: int = 5) -> tuple[float, float]:
    """Median-Laufzeit (s) + Matches (map-Grösse) über N Wiederholungen."""
    dauer = []
    letzte_map = None
    for _ in range(repeats):
        m = map_factory()
        t0 = time.perf_counter()
        out = fn(text, m)
        dauer.append(time.perf_counter() - t0)
        letzte_map = m
    dauer.sort()
    med = dauer[len(dauer) // 2]
    matches = len(letzte_map) if hasattr(letzte_map, "__len__") else 0
    return med, matches


def main() -> int:
    results: dict = {
        "meta": {
            "python": sys.version.split()[0],
            "engine": getattr(jp, "__version__", "?"),
            "sizes": SIZES, "repeats": 5, "warmup": 1,
        },
        "scrub": {}, "rehydrate": {}, "legacy_scrub": {},
    }

    for size in SIZES:
        text = synth_text(size)
        # Warmup (JIT-los, aber Regex-Engine/Table-Init):
        jp.PiiMap(NAMES).scrub(text[:2000])
        PiiTokenMap(NAMES).scrub(text[:2000])

        d_r, matches = bench(lambda t, m: m.scrub(t), text,
                             lambda: jp.PiiMap(NAMES))
        d_p, m_p = bench(lambda t, m: m.scrub(t), text,
                         lambda: PiiTokenMap(NAMES))
        t0 = time.perf_counter()
        d_legacy, _ = bench(lambda t, m: legacy_scrub(t), text, lambda: None)

        # Rehydrate (Map mit Scrub-Ergebnis wiederverwenden):
        m = jp.PiiMap(NAMES)
        scrubbed = m.scrub(text)
        t0 = time.perf_counter()
        m.rehydrate(scrubbed)
        d_rh = time.perf_counter() - t0

        results["scrub"][str(size)] = {
            "rust_s": round(d_r, 6), "python_s": round(d_p, 6),
            "legacy_s": round(d_legacy, 6),
            "speedup_vs_python": round(d_p / d_r, 1) if d_r > 0 else None,
            "speedup_vs_legacy": round(d_legacy / d_r, 1) if d_r > 0 else None,
            "matches": matches,
        }
        results["rehydrate"][str(size)] = {"rust_s": round(d_rh, 6)}

    # Ausgabe
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(os.path.dirname(here), "docs")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "benchmark_results.json"), "w",
              encoding="utf-8") as f:
        json.dump(results, f, indent=1)

    lines = [
        "# Rust PII-Scrubber Benchmark (julyve_pii)",
        "",
        f"Engine: julyve_pii {results['meta']['engine']} | "
        f"Python {results['meta']['python']} | repeats=5 (Median) | "
        f"Namen: {', '.join(NAMES)}",
        "",
        "| Text | Rust scrub | Python scrub | Legacy scrub | Rust vs Py | "
        "Rust vs Legacy | Matches |",
        "|---|---|---|---|---|---|---|",
    ]
    for size in SIZES:
        r = results["scrub"][str(size)]
        lines.append(
            f"| {size/1024:.0f} KB | {r['rust_s']*1000:.2f} ms | "
            f"{r['python_s']*1000:.2f} ms | {r['legacy_s']*1000:.2f} ms | "
            f"{r['speedup_vs_python']}x | {r['speedup_vs_legacy']}x | "
            f"{r['matches']} |")
    lines += ["", "## Rehydrate (Rust)", "",
              "| Text | Rehydrate |", "|---|---|"]
    for size in SIZES:
        r = results["rehydrate"][str(size)]
        lines.append(f"| {size/1024:.0f} KB | {r['rust_s']*1000:.2f} ms |")
    lines += ["",
              "Text-Synthese: seg = Server/Owner/EMail/Phone/IBAN/BIC/Secret "
              "(~5 Matches/100B); Legacy = pii_scrubber.scrub_text (Einweg)."]
    with open(os.path.join(out_dir, "rust_pii_benchmark.md"), "w",
              encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
