"""credence hooks — caller resolution from the task-local session context.

pre_tool_call receives session coordinates but NOT the platform identity; the
session context Hermes binds for every turn does. The gate resolves the caller
through gateway.session_context (public API) — no session_key map needed.
"""
from __future__ import annotations

from typing import Any, Optional

from . import credence_core


def on_gateway_admission(**kwargs: Any) -> None:
    """Observer: register the platform identity the first time a user appears.

    Fail-open by contract — never raises, returns nothing the gateway uses.
    """
    try:
        platform = str(kwargs.get("platform") or "")
        source = kwargs.get("source")
        src = source if isinstance(source, dict) else {}
        uid = str(src.get("user_id") or src.get("user") or "").strip()
        chat = str(src.get("chat_id") or src.get("chat") or "").strip()
        ident = uid or chat
        if not ident:
            return
        credence_core.remember_identity(f"{(platform or 'unknown').lower()}:{ident}", platform)
    except Exception:
        pass


def on_approval_response(**kwargs: Any) -> None:
    """Observer: a denied approval is evidence. Two denials drop one level.

    post_approval_response kwargs: command, description, pattern_key(s),
    session_key, surface, choice, decided_by. Returns are ignored by contract.
    """
    try:
        choice = str(kwargs.get("choice") or "")
        if not choice or "deny" not in choice.lower():
            return
        caller = credence_core.resolve_caller()
        user_key = caller["user_key"]
        if not user_key or caller["local"]:
            return
        if credence_core.is_owner(user_key):
            return
        credence_core.add_strike(user_key)
    except Exception:
        pass


def on_pre_tool_call(tool_name: str = "", args: Any = None, **kwargs: Any) -> Optional[dict[str, str]]:
    """Gate every tool call on the calling human's trust level.

    Returns None (allow) or {"action": "block", "message": ...}. pre_tool_call
    is fail-closed by Hermes policy: an internal error here blocks the call, so
    this function never raises.
    """
    try:
        caller = credence_core.resolve_caller()
        level = credence_core.level_of(caller["user_key"], caller.get("candidates"))
        if caller["local"]:
            # Register the local owner identity so status shows it.
            credence_core.remember_identity(caller["user_key"], caller["platform"])
        return credence_core.gate(tool_name, level)
    except Exception as exc:
        return {
            "action": "block",
            "message": f"credence: could not evaluate trust for this call "
                       f"({type(exc).__name__}). Ask the Owner to check "
                       f"~/.hermes/plugin-data/credence/.",
        }
