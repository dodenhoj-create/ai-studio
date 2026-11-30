"""Benchmark: Python-SSE-Legacy vs Rust-Streamable-HTTP MCP (Task t_1f7b0875).

Lauf vom HOST gegen den Test-Stack (:8081):
  python rust-mcp-server/bench/bench_mcp.py
Ergebnis: rust-mcp-server/docs/benchmark_results.json (+ .md generiert).

Misst
  A) Persistenter Speicher: 200 offene SSE-Verbindungen vs. 200 parallele
     stateless-HTTP-Requests (Container-RSS via docker stats).
  B) Request-Latenz bei 1/10/50/100 gleichzeitigen Agenten:
     tools/list über POST /mcp/v1/http (Rust-Dispatcher) vs. POST
     /mcp/v1/messages (Python-SSE-Postback, je Thread eigene SSE-Session).
"""
from __future__ import annotations

import json
import re
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://localhost:8081"
WS = "00000000-0000-0000-0000-000000000001"
CONTAINER = "aistudio-test"


def login() -> dict:
    s = _session()
    r = s.post(f"{BASE}/api/auth/login", json={
        "email": "admin@test.com", "password": "test123"}, timeout=30)
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["token"]}


def _session() -> requests.Session:
    """Proxy-freie Keep-alive-Session (trust_env=False — sonst greifen
    evtl. HTTP_PROXY/Umgebung- proxys und verfaelschen die Messung)."""
    s = requests.Session()
    s.trust_env = False
    return s


def container_rss_mib(samples: int = 3, pause: float = 1.5) -> float:
    """Container-RSS medianueber N Samples (docker stats rundet/rauscht)."""
    werte: list[float] = []
    for _ in range(samples):
        out = subprocess.run(["docker", "stats", "--no-stream", "--format",
                              "{{.MemUsage}}", CONTAINER],
                             capture_output=True, text=True).stdout.strip()
        val = out.split("/")[0].strip()
        m = re.match(r"([\d.]+)([KMGT]?iB)", val)
        assert m, f"MemUsage unlesbar: {out!r}"
        fakt = {"KiB": 1 / 1024, "MiB": 1.0, "GiB": 1024.0}[m.group(2)]
        werte.append(float(m.group(1)) * fakt)
        time.sleep(pause)
    return statistics.median(werte)


def sse_session(H: dict) -> tuple[str, requests.Session, object]:
    """Eine SSE-Session öffnen (bleibt OFFEN — Legacy-Design)."""
    s = _session()
    resp = s.get(f"{BASE}/mcp/v1/sse", headers=H, stream=True, timeout=60)
    for line in resp.iter_lines(chunk_size=1, decode_unicode=True):
        m = re.search(r"session_id=([a-f0-9]+)", line or "")
        if m:
            return m.group(1), s, resp
    raise RuntimeError("keine Session")


# =============================================================================
# A) Persistenter Speicher pro Verbindung
# =============================================================================

def bench_memory(H: dict, n: int = 200) -> dict:
    out: dict = {}

    # -- Basis-RSS --
    base_rss = container_rss_mib()
    out["base_rss_mib"] = round(base_rss, 1)

    # -- SSE: n offene Verbindungen --
    sessions: list = []
    def open_sse(_i):
        return sse_session(H)
    with ThreadPoolExecutor(max_workers=50) as ex:
        sessions = list(ex.map(open_sse, range(n)))
    time.sleep(8)  # Keepalive-Loops aktiv + Page-In settle
    rss_sse = container_rss_mib()
    sse_per_conn_kib = max(0.0, (rss_sse - base_rss)) * 1024 / n
    out["sse_connections"] = n
    out["sse_rss_mib"] = round(rss_sse, 1)
    out["sse_per_conn_kib"] = round(sse_per_conn_kib, 1)
    for sid, s, resp in sessions:
        try:
            resp.close(); s.close()
        except Exception:
            pass
    time.sleep(8)

    # -- Streamable HTTP: n parallele Requests (keine persistente Verb.) --
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    def http_burst(_i):
        sh = _session()
        r = sh.post(f"{BASE}/mcp/v1/http", json=body, headers=H,
                    timeout=30)
        assert r.status_code == 200
        return True
    with ThreadPoolExecutor(max_workers=50) as ex:
        list(ex.map(http_burst, range(n * 5)))  # 5 Req je "Verbindung"
    time.sleep(8)  # GC/Settle: persistenter State ist, was UEBLEIBT
    rss_http_settle = container_rss_mib()
    out["http_requests"] = n * 5
    out["http_rss_settle_mib"] = round(rss_http_settle, 1)
    out["http_dauerhaft_mib_ueber_basis"] = round(
        max(0.0, rss_http_settle - base_rss), 2)
    out["http_per_conn_kib"] = round(
        max(0.0, (rss_http_settle - base_rss)) * 1024 / n, 1)
    out["faktor_sse_vs_http"] = round(
        sse_per_conn_kib / max(0.001, out["http_per_conn_kib"]), 1)
    return out


# =============================================================================
# B) Request-Latenz bei 1/10/50/100 gleichzeitigen Agenten
# =============================================================================

def _latenz_statliste(lat: list) -> dict:
    lat = sorted(lat)
    def pct(p):
        return round(lat[min(len(lat) - 1, int(len(lat) * p))] * 1000, 2)
    return {"n": len(lat), "mean_ms": round(statistics.mean(lat) * 1000, 2),
            "p50_ms": pct(0.50), "p95_ms": pct(0.95), "p99_ms": pct(0.99),
            "max_ms": round(lat[-1] * 1000, 2)}


def bench_latency(H: dict, conn_counts=(1, 10, 50, 100), pro_conn=20) -> dict:
    out: dict = {}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list",
            "params": {}}
    # Warmup: TCP-Routen auftauen (Docker-Port-Proxy-Kaltconnects dominieren
    # sonst die p95/p99, siehe p95~2s in der ersten Messung).
    sh_warm = _session()
    for _ in range(10):
        assert sh_warm.post(f"{BASE}/mcp/v1/http", json=body, headers=H,
                            timeout=30).status_code == 200
    sid_w, s_w, resp_w = sse_session(H)
    for _ in range(5):
        assert s_w.post(f"{BASE}/mcp/v1/messages?session_id={sid_w}",
                        json=body, timeout=30).status_code == 200
    try:
        resp_w.close()
        s_w.close()
    except Exception:
        pass

    for c in conn_counts:
        # ---- Rust-Streamable-HTTP (Keep-alive-Pool wie echte Clients) ----
        lat_http: list = []
        lock = threading.Lock()
        barrier = threading.Barrier(c)
        def run_http(_i):
            sh = _session()
            # Session-Warmup UNGETIMET vor der Barrier: erste Verbindung
            # zahlt Kalt-Connect (Docker-Port-Proxy), nicht die Messung —
            # methodisch identisch zur SSE-Messung (offene Conn).
            assert sh.post(f"{BASE}/mcp/v1/http", json=body, headers=H,
                           timeout=60).status_code == 200
            barrier.wait()
            for _ in range(pro_conn):
                t0 = time.perf_counter()
                r = sh.post(f"{BASE}/mcp/v1/http", json=body,
                            headers=H, timeout=60)
                dt = time.perf_counter() - t0
                assert r.status_code == 200
                with lock:
                    lat_http.append(dt)
        with ThreadPoolExecutor(max_workers=c) as ex:
            list(ex.map(run_http, range(c)))
        out[f"http_{c}_conn"] = _latenz_statliste(lat_http)
        print(f"[latenz] http {c:>3} conn: p50="
              f"{out[f'http_{c}_conn']['p50_ms']}ms p95="
              f"{out[f'http_{c}_conn']['p95_ms']}ms", flush=True)

        # ---- Python-SSE-Legacy (je Thread eigene SSE-Session) ----
        lat_sse: list = []
        errors_sse = 0
        barrier2 = threading.Barrier(c)
        def run_sse(_i):
            nonlocal errors_sse
            try:
                sid, s, resp = sse_session(H)
            except Exception:
                errors_sse += 1
                return
            try:
                barrier2.wait()
                for _ in range(pro_conn):
                    t0 = time.perf_counter()
                    r = s.post(
                        f"{BASE}/mcp/v1/messages?session_id={sid}",
                        json=body, timeout=60)
                    dt = time.perf_counter() - t0
                    if r.status_code == 200:
                        with lock:
                            lat_sse.append(dt)
                    else:
                        errors_sse += 1
            finally:
                try:
                    resp.close(); s.close()
                except Exception:
                    pass
        with ThreadPoolExecutor(max_workers=c) as ex:
            list(ex.map(run_sse, range(c)))
        out[f"sse_{c}_conn"] = _latenz_statliste(lat_sse) if lat_sse else \
            {"n": 0, "errors": errors_sse}
        out[f"sse_{c}_conn"]["errors"] = errors_sse
        out[f"faktor_p50_http_vs_sse_{c}_conn"] = (
            round(out[f"sse_{c}_conn"]["p50_ms"]
                  / max(0.01, out[f"http_{c}_conn"]["p50_ms"]), 1)
            if lat_sse else None)
        print(f"[latenz] sse  {c:>3} conn: p50="
              f"{out[f'sse_{c}_conn'].get('p50_ms')}ms errors={errors_sse}",
              flush=True)
    return out


# =============================================================================

def main() -> int:
    H = login()
    erg: dict = {"container": CONTAINER, "base": BASE,
                 "zeitstempel": time.strftime("%Y-%m-%dT%H:%M:%S"),
                 "request": "tools/list (7 Tools)"}
    print("[A] Memory-Verhalten ...", flush=True)
    erg["memory"] = bench_memory(H)
    print(json.dumps(erg["memory"], indent=1))
    print("[B] Latenz ...", flush=True)
    erg["latency"] = bench_latency(H)
    with open("docs/benchmark_results.json", "w", encoding="utf-8") as f:
        json.dump(erg, f, indent=2, ensure_ascii=False)
    print("OK -> docs/benchmark_results.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
