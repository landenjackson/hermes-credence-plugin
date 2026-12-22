"""credence tools — status, promote, demote.

promote/demote are Owner-only. The caller resolves through the same
task-local session context the gate uses, so a Stranger cannot promote
themselves by asking the model nicely.
"""
from __future__ import annotations

import json
from typing import Any

from . import credence_core

_CTX: dict[str, Any] = {}


def set_ctx(ctx) -> None:
    _CTX["ctx"] = ctx


def _json(payload: dict) -> str:
    return json.dumps(payload, indent=1)


def credence_status(args: dict) -> str:
    snap = credence_core.snapshot()
    caller = credence_core.resolve_caller()
    own_keys = {caller["user_key"]} | set(caller.get("candidates") or [])
    # Privacy (review 2026-12-22, item 5): a caller sees only their own entry
    # — never another user's ID, level or strikes. The Owner reads the store
    # directly (plugin-data/credence/credence.db) when they need the roster.
    snap["identities"] = [
        i for i in snap.get("identities", []) if i.get("user_key") in own_keys
    ] if caller.get("user_key") else []
    snap["caller"] = {
        "user_key": caller["user_key"],
        "local": caller["local"],
        "level_name": credence_core.LEVEL_NAMES.get(
            credence_core.level_of(caller["user_key"], caller.get("candidates")), "Stranger"),
        "is_owner": credence_core.is_owner(caller["user_key"], caller.get("candidates")),
    }
    snap["note"] = (
        "Levels: Stranger(0) < Acquaintance(1) < Verified(2) < Owner(3). "
        "Owner is configuration-only (credence.owner_platform_user). "
        "Only the Owner can promote or demote. Two denied approvals drop a level."
    )
    return _json(snap)


def credence_promote(args: dict) -> str:
    user_key = str(args.get("user_key") or "").strip()
    try:
        level = int(args.get("level"))
    except (TypeError, ValueError):
        return _json({"error": "level must be 0-2 (Owner is configuration-only)"})
    if not user_key:
        return _json({"error": "user_key is required (e.g. 'telegram:12345678'); "
                               "run credence_status to see known keys"})
    caller = credence_core.resolve_caller()
    if not credence_core.is_owner(caller["user_key"], caller.get("candidates")):
        return _json({"error": "credence: only the Owner can promote."})
    if not 0 <= level <= 2:
        return _json({"error": "level must be 0-2; Owner (3) is configuration-only"})
    credence_core.set_level(user_key, level)
    return _json({"ok": True, "user_key": user_key, "level": level,
                  "level_name": credence_core.LEVEL_NAMES[level]})


def credence_demote(args: dict) -> str:
    user_key = str(args.get("user_key") or "").strip()
    if not user_key:
        return _json({"error": "user_key is required"})
    caller = credence_core.resolve_caller()
    if not credence_core.is_owner(caller["user_key"], caller.get("candidates")):
        return _json({"error": "credence: only the Owner can demote."})
    if credence_core.is_owner(user_key):
        return _json({"error": "credence: cannot demote the Owner."})
    credence_core.set_level(user_key, credence_core.STRANGER)
    return _json({"ok": True, "user_key": user_key, "level": credence_core.STRANGER,
                  "level_name": "Stranger"})
