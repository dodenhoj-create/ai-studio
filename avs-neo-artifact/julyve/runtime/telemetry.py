"""telemetry_hook (host-runtime shim, Layer-3 hook konzept 12.2.4).

Standalone the hook records metrics in-memory; inside the RunEnvironment
the hook forwards to the FinOps telemetry pipeline (konzept 12.6).
"""
from __future__ import annotations

import time

_METRICS = []


def telemetry_hook(metric, value, tags=None):
    """Record one metric event (Layer-3 hook)."""
    _METRICS.append({
        "metric": str(metric),
        "value": value,
        "tags": dict(tags or {}),
        "recorded_at": time.time(),
    })
    return None


def snapshot():
    """Return the recorded in-process metrics (read-only)."""
    return tuple(_METRICS)


__all__ = ["telemetry_hook", "snapshot"]
