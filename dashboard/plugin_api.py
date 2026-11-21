"""Dashboard API — mounted under /api/plugins/credence/ by the web server.

Exposes a FastAPI ``router`` (the contract the web server's importer expects).
GET /trust returns the trust snapshot: identities, effective levels, strikes,
and mapped session count. Read-only. Auth is enforced by the server's auth wall
before this router runs. Never logs secrets.

Note: the dashboard process has no plugin ctx, so the Owner setting resolves
through credence_core's raw-yaml fallback (config.yaml) — the same value the
gateway reads via ctx.get_config.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_PLUGIN_ROOT = _HERE.parent
for _p in (str(_HERE), str(_PLUGIN_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fastapi import APIRouter  # noqa: E402

from credence_core import snapshot  # noqa: E402

router = APIRouter()


@router.get("/trust")
def trust_snapshot() -> dict:
    """Effective trust levels for every known identity, plus session count."""
    snap = snapshot()
    snap["owner_configured"] = bool(_owner_setting())
    return snap


def _owner_setting() -> str:
    from credence_core import config_owner_setting

    return config_owner_setting()
