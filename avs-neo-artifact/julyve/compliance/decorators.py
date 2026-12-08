"""audit_trail + pii_vault decorator hooks (host-runtime shim).

In the full julyve RunEnvironment these hooks are wired to the Layer-0
enforcement services. Standalone they delegate to the generated
``src/compliance`` modules (WORM audit buffer + vault classification) so
every call still leaves the konzept-conform audit trail (12.2.1).
"""
from __future__ import annotations

import functools

from src.compliance.audit_logger import emit_audit


def audit_trail(*, event: str | None = None):
    """Emit one WORM audit entry per wrapped call (Layer-0 hook)."""
    def _wrap(func):
        @functools.wraps(func)
        def _wrapped(*args, **kwargs):
            ergebnis = func(*args, **kwargs)
            emit_audit("runtime", event or func.__name__, func.__qualname__)
            return ergebnis
        return _wrapped
    return _wrap


def pii_vault(*, fields=(), classification: str = "none"):
    """Record the PII field contract per wrapped call (Layer-0 hook).

    The standalone shim keeps the field contract auditable; the host
    runtime replaces this hook with real vault sealing (konzept 12.2.1).
    """
    felder = tuple(fields)

    def _wrap(func):
        @functools.wraps(func)
        def _wrapped(*args, **kwargs):
            ergebnis = func(*args, **kwargs)
            emit_audit("runtime", "pii_vault.contract",
                       f"{func.__qualname__}:{','.join(felder)}")
            return ergebnis
        _wrapped.pii_fields = felder
        _wrapped.pii_classification = classification
        return _wrapped
    return _wrap


__all__ = ["audit_trail", "pii_vault"]
