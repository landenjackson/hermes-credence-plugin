"""credence tools — status, promote, demote.

promote/demote are Owner-only: the gate checks the CALLER's level through the
same session mapping the pre_tool_call hook uses, so a Stranger cannot raise
themselves by asking the model nicely.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from . import credence_core

_CTX: dict[str, Any] = {}


def set_ctx(ctx) -> None:
    _CTX["ctx"] = ctx


def _caller_user_key() -> Optional[str]:
    """Caller identity from the gateway's caller-context (owner credential)."""
    ctx = _CTX.get("ctx")
    resolver = getattr(ctx, "get_caller_identity", None)
    if callable(resolver):
        try:
            ident = resolver() or {}
            if isinstance(ident, dict) and ident.get("user_key"):
                return str(ident["user_key"])
        except Exception:
            pass
    # Fallback: the platform context of the current session, if exposed.
    getu = getattr(ctx, "get_current_user_key", None)
    if callable(getu):
        try:
            u = getu()
            return str(u) if u else None
        except Exception:
            return None
    return None


def _is_owner(user_key: Optional[str]) -> bool:
    if user_key and user_key in credence_core.owner_keys(_config_owner()):
        return True
    # platform=local is the machine owner
    if user_key and user_key.startswith("local:"):
        return True
    return False


def _config_owner() -> str:
    from . import credence_core

    return credence_core.config_owner_setting()


def _json(payload: dict) -> str:
    return json.dumps(payload, indent=1)


def credence_status(args: dict) -> str:
    snap = credence_core.snapshot()
    caller = _caller_user_key()
    snap["caller"] = {
        "user_key": caller,
        "level_name": credence_core.LEVEL_NAMES.get(
            credence_core.level_of(caller, _config_owner()), "Stranger"),
        "is_owner": _is_owner(caller),
    }
    snap["note"] = (
        "Levels: Stranger(0) < Acquaintance(1) < Verified(2) < Owner(3). "
        "Only the Owner can promote or demote. Two denied approvals drop a level."
    )
    return _json(snap)


def credence_promote(args: dict) -> str:
    user_key = str(args.get("user_key") or "").strip()
    level = args.get("level")
    if not user_key:
        return _json({"error": "user_key is required (e.g. 'telegram:12345678')"})
    caller = _caller_user_key()
    if not _is_owner(caller):
        return _json({"error": "credence: only the Owner can promote."})
    try:
        level = int(level)
    except (TypeError, ValueError):
        return _json({"error": "level must be 0-3"})
    if not 0 <= level <= 3:
        return _json({"error": "level must be 0-3"})
    if level == credence_core.OWNER and caller != user_key:
        return _json({"error": "credence: Owner cannot be granted — it is configured in "
                               "config.yaml (credence.owner_platform_user) or the local platform."})
    credence_core.set_level(user_key, level)
    return _json({"ok": True, "user_key": user_key,
                  "level": level, "level_name": credence_core.LEVEL_NAMES[level]})


def credence_demote(args: dict) -> str:
    user_key = str(args.get("user_key") or "").strip()
    if not user_key:
        return _json({"error": "user_key is required"})
    caller = _caller_user_key()
    if not _is_owner(caller):
        return _json({"error": "credence: only the Owner can demote."})
    if user_key in credence_core.owner_keys(_config_owner()):
        return _json({"error": "credence: cannot demote the Owner."})
    credence_core.set_level(user_key, credence_core.STRANGER)
    return _json({"ok": True, "user_key": user_key, "level": credence_core.STRANGER,
                  "level_name": "Stranger"})
