"""credence hooks — the identity bridge and the gate.

post_gateway_admission carries the platform identity (session_key + source);
pre_tool_call carries the session the tool runs in. The session_key IS the
session_id the tool hook receives, so the two hooks compose into a user key.
"""
from __future__ import annotations

from typing import Any, Optional

from . import credence_core


def _config_owner() -> str:
    from . import credence_core

    return credence_core.config_owner_setting()


def on_approval_response(**kwargs: Any) -> None:
    """Observer: a denied approval is evidence. Two denials drop one level.

    post_approval_response kwargs: command, description, pattern_key(s),
    session_key, surface, choice, decided_by. Returns are ignored by contract.
    """
    try:
        choice = str(kwargs.get("choice") or "")
        if not choice or "deny" not in choice.lower():
            return
        session_key = str(kwargs.get("session_key") or "")
        if not session_key:
            return
        user_key = credence_core.user_for_session(session_key)
        if not user_key:
            return
        if user_key in credence_core.owner_keys(_config_owner()):
            return
        credence_core.add_strike(user_key)
    except Exception:
        pass


def on_gateway_admission(**kwargs: Any) -> None:
    """Observer: record which platform user owns this session.

    Fail-open by contract — never raises, returns nothing the gateway uses.
    """
    try:
        session_key = str(kwargs.get("session_key") or "")
        if not session_key:
            return
        platform = str(kwargs.get("platform") or "")
        source = kwargs.get("source")
        credence_core.remember_session(session_key, platform, source)
    except Exception:
        pass


def on_pre_tool_call(tool_name: str = "", args: Any = None, **kwargs: Any) -> Optional[dict[str, str]]:
    """Gate every tool call on the calling human's trust level.

    Returns None (allow) or {"action": "block", "message": ...}. The dispatch
    treats pre_tool_call as fail-closed: a raise here blocks the tool, so this
    function swallows nothing it cannot answer for — but it must not raise on
    a missing identity (a CLI session with no gateway user is Stranger).
    """
    try:
        session_key = str(
            kwargs.get("session_id") or kwargs.get("conversation_id") or ""
        )
        user_key = credence_core.user_for_session(session_key) if session_key else None
        if user_key is None and session_key.startswith("local"):
            # Local platform sessions are the machine owner's own keyboard.
            user_key = "local"
        level = credence_core.level_of(user_key, _config_owner())
        return credence_core.gate(tool_name, level)
    except Exception:
        # Fail closed with an honest message rather than raising into the
        # tool loop — but never silently allow.
        return {
            "action": "block",
            "message": "credence: could not evaluate trust for this call (internal error). "
                       "Ask the Owner to check ~/.hermes/plugin-data/credence/.",
        }
