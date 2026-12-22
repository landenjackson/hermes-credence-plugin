"""credence core — levels, SQLite store, caller resolution, gate decision.

Identity comes from the task-local session context (gateway.session_context),
which Hermes binds for every turn: HERMES_SESSION_KEY/PLATFORM/SOURCE/USER_ID.
No network. No LLM calls. One SQLite file under plugin-data/credence/.
"""
from __future__ import annotations

import contextlib
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

from gateway.session_context import (
    get_session_env,
)

# ---------------------------------------------------------------- levels

STRANGER, ACQUAINTANCE, VERIFIED, OWNER = 0, 1, 2, 3
LEVEL_NAMES = {0: "Stranger", 1: "Acquaintance", 2: "Verified", 3: "Owner"}

# ------------------------------------------------------- tool tier tables
# Real Hermes tool names. Unknown tools default to VERIFIED (fail-safe: a
# Stranger can never touch a tool this plugin has not classified).

READ_ONLY_TOOLS: frozenset[str] = frozenset({
    "web_search", "web_extract", "credence_status",
})

EFFECT_TOOLS: frozenset[str] = frozenset({
    "write_file", "patch", "execute_code", "terminal", "delegate_task",
    "send_message", "image_generate", "text_to_speech", "skill_manage",
    "cronjob_manage", "process_manage", "computer_use",
    "kaggle_list_submissions", "kaggle_score_history", "kaggle_watch",
    "kaggle_leaderboard",
})

_EFFECT_PREFIXES: tuple[str, ...] = ("browser_", "mcp_", "kanban_", "delete_", "install_")


def required_level(tool_name: str) -> int:
    """Minimum trust level the caller needs for this tool."""
    if tool_name in READ_ONLY_TOOLS:
        return STRANGER
    if tool_name.startswith("credence_"):
        return OWNER if tool_name in ("credence_promote", "credence_demote") else STRANGER
    if tool_name in EFFECT_TOOLS or tool_name.startswith(_EFFECT_PREFIXES):
        return VERIFIED
    # Unknown tools default to Verified — fail-safe for an unclassified surface.
    return VERIFIED


# ------------------------------------------------------------------ store

_DB_PATH: Optional[Path] = None
_CTX: dict[str, Any] = {"ctx": None}


def set_ctx(ctx: Any) -> None:
    _CTX["ctx"] = ctx


def get_ctx() -> Any:
    return _CTX["ctx"]


def data_dir() -> Path:
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home()) / "plugin-data" / "credence"


def set_db_path(p: Path) -> None:
    global _DB_PATH
    _DB_PATH = p


def _db() -> sqlite3.Connection:
    global _DB_PATH
    if _DB_PATH is None:
        d = data_dir()
        d.mkdir(parents=True, exist_ok=True)
        _DB_PATH = d / "credence.db"
    conn = sqlite3.connect(str(_DB_PATH))
    # Self-initializing: every process (gateway, dashboard, tests) can open the
    # store without a prior init_db() — CREATE IF NOT EXISTS is idempotent.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS identities ("
        " user_key TEXT PRIMARY KEY, platform TEXT NOT NULL,"
        " level INTEGER NOT NULL, strikes INTEGER NOT NULL DEFAULT 0,"
        " first_seen TEXT NOT NULL, updated TEXT NOT NULL)"
    )
    return conn


def init_db() -> None:
    with contextlib.closing(_db()) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS identities ("
            " user_key TEXT PRIMARY KEY, platform TEXT NOT NULL,"
            " level INTEGER NOT NULL, strikes INTEGER NOT NULL DEFAULT 0,"
            " first_seen TEXT NOT NULL, updated TEXT NOT NULL)"
        )


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# -------------------------------------------------------------- owner

def owner_platform_user() -> str:
    """Owner identity key via ctx.get_config ONLY (the sanctioned read).

    Stored by `hermes config set plugins.entries.credence.settings.owner_platform_user <key>`
    under plugins.entries.credence.settings.owner_platform_user.
    In the dashboard process there is no plugin ctx, so the same value is read
    from config.yaml directly (the raw-yaml fallback the trust page relies on).
    """
    ctx = get_ctx()
    if ctx is not None:
        get = getattr(ctx, "get_config", None)
        if callable(get):
            try:
                v = get("owner_platform_user")
                if v:
                    return str(v)
            except Exception:
                pass
    # Raw-yaml fallback (dashboard process: no plugin ctx). Reads the same
    # settings key the gateway's ctx.get_config resolves, nothing else.
    try:
        from hermes_constants import get_hermes_home
        import hermes_yaml

        cfg_path = Path(get_hermes_home()) / "config.yaml"
        if cfg_path.is_file():
            cfg = hermes_yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            v = (((cfg.get("plugins") or {}).get("entries") or {})
                 .get("credence") or {}).get("settings", {}).get("owner_platform_user")
            if v:
                return str(v)
    except Exception:
        pass
    return ""


def owner_keys() -> frozenset[str]:
    """Owner identity keys. `owner_platform_user` accepts a comma-separated list,
    because a platform session may identify the same human by hashed user id or
    by numeric chat id (e.g. 'telegram:h:aacc558a48,telegram:5393795759')."""
    cfg = owner_platform_user()
    if not cfg:
        return frozenset()
    return frozenset(k.strip() for k in cfg.split(",") if k.strip())


def is_owner(user_key: Optional[str], candidates: Optional[list[str]] = None) -> bool:
    cands = set(candidates or [])
    if user_key:
        cands.add(user_key)
    if "local" in cands:
        return True  # the machine's own keyboard
    return bool(cands & owner_keys())


# ------------------------------------------------------- caller resolution

# Owner-by-keyboard surfaces: a human physically sits at these. Everything
# else (webhook, cron, api_server, gateway relay, the Bighelp local surface)
# is a platform caller and is gated by level — never the machine Owner.
# (Review 2026-12-22, item 2.)
_OWNER_LOCAL_SURFACES = frozenset({"cli", "tui", "desktop"})
# The chat ID counts as an Owner coordinate only in direct messages: in a
# group chat a listed group ID would make every member the Owner.
# (Review 2026-12-22, item 3.)
_DM_CHAT_TYPES = frozenset({"dm", "direct", "direct_message", "direct_messages"})


def resolve_caller() -> dict[str, Any]:
    """Who is calling, from the task-local session context.

    Returns {user_key, platform, source, local, candidates}.
    Only CLI, TUI and Desktop surfaces resolve to the machine Owner ("local")
    — the surfaces a human physically sits at. Webhooks, scheduled jobs,
    api_server, the gateway relay and the Bighelp local surface are platform
    callers: they resolve as messaging identities or fail closed to Stranger,
    and they can never promote or demote. (Review 2026-12-22, item 2.)
    Messaging platforms resolve to <platform>:<user_id> with a fallback chain
    (actor id, then chat id — the chat ID only in direct messages, so a
    listed group ID can never make a group's members the owner; review
    2026-12-22, item 3). `candidates` lists every key the session offers for
    the same human so Owner matching can accept any of them. Unresolvable
    messaging callers get user_key=None — fail closed to Stranger.
    """
    platform = (get_session_env("HERMES_SESSION_PLATFORM") or "").strip().lower()
    source = (get_session_env("HERMES_SESSION_SOURCE") or "").strip().lower()
    uid = (get_session_env("HERMES_SESSION_USER_ID")
           or get_session_env("HERMES_SESSION_ACTOR_ID") or "").strip()
    chat = get_session_env("HERMES_SESSION_CHAT_ID").strip()
    chat_type = (get_session_env("HERMES_SESSION_CHAT_TYPE") or "").strip().lower()

    surface = source or platform
    if surface in _OWNER_LOCAL_SURFACES:
        return {"user_key": "local", "platform": platform or source or "local",
                "source": source or "local", "local": True, "candidates": ["local"]}

    candidates: list[str] = []
    if uid and platform:
        k = f"{platform}:{uid}"
        if k not in candidates:
            candidates.append(k)
    # The chat ID is a DM coordinate: in a group chat a listed group ID would
    # make every member the Owner, so it counts only in direct messages.
    if chat and platform and chat_type in _DM_CHAT_TYPES:
        k = f"{platform}:{chat}"
        if k not in candidates:
            candidates.append(k)
    if candidates:
        return {"user_key": candidates[0], "platform": platform,
                "source": source, "local": False, "candidates": candidates}

    # Non-owner surface with no resolvable identity: fail closed.
    return {"user_key": None, "platform": platform, "source": source,
            "local": False, "candidates": []}


def level_of(user_key: Optional[str], candidates: Optional[list[str]] = None) -> int:
    if is_owner(user_key, candidates):
        return OWNER
    if not user_key:
        return STRANGER
    with contextlib.closing(_db()) as conn:
        row = conn.execute(
            "SELECT level FROM identities WHERE user_key = ?", (user_key,)
        ).fetchone()
    return int(row[0]) if row else STRANGER


def set_level(user_key: str, level: int, platform: str = "unknown") -> None:
    with contextlib.closing(_db()) as conn:
        conn.execute(
            "INSERT INTO identities (user_key, platform, level, strikes, first_seen, updated)"
            " VALUES (?, ?, ?, 0, ?, ?)"
            " ON CONFLICT(user_key) DO UPDATE SET level=excluded.level,"
            " strikes=0, updated=excluded.updated",
            (user_key, platform, int(level), _now(), _now()),
        )
        conn.commit()


def remember_identity(user_key: str, platform: str) -> None:
    """Registrar: record a platform identity at Stranger so status shows it."""
    with contextlib.closing(_db()) as conn:
        conn.execute(
            "INSERT INTO identities (user_key, platform, level, strikes, first_seen, updated)"
            " VALUES (?, ?, 0, 0, ?, ?) ON CONFLICT(user_key) DO NOTHING",
            (user_key, (platform or "unknown").lower(), _now(), _now()),
        )
        conn.commit()


def add_strike(user_key: str) -> int:
    """A denied approval is evidence. Two strikes drop one level (never below 0)."""
    with contextlib.closing(_db()) as conn:
        row = conn.execute(
            "SELECT level, strikes FROM identities WHERE user_key = ?", (user_key,)
        ).fetchone()
        if not row:
            return 0
        level, strikes = int(row[0]), int(row[1]) + 1
        if strikes >= 2 and level > STRANGER:
            level -= 1
            strikes = 0
        conn.execute(
            "UPDATE identities SET level=?, strikes=?, updated=? WHERE user_key=?",
            (level, strikes, _now(), user_key),
        )
        conn.commit()
        return level


# ------------------------------------------------------------------ gate

def gate(tool_name: str, level: int) -> Optional[dict[str, str]]:
    """None = allow. Otherwise a pre_tool_call block payload."""
    need = required_level(tool_name)
    if level >= need:
        return None
    have = LEVEL_NAMES.get(level, str(level))
    want = LEVEL_NAMES.get(need, str(need))
    return {
        "action": "block",
        "message": (
            f"credence: blocked '{tool_name}' for this user.\n"
            f"Trust level: {have} ({level}); this tool needs {want} ({need}).\n"
            f"Only the Owner can raise a user's level (credence_promote)."
        ),
    }


# -------------------------------------------------------------- reporting

def snapshot() -> dict[str, Any]:
    with contextlib.closing(_db()) as conn:
        ident = conn.execute(
            "SELECT user_key, platform, level, strikes, first_seen, updated"
            " FROM identities ORDER BY level DESC, user_key"
        ).fetchall()
    owner_cfg = owner_platform_user()
    okeys = owner_keys()
    identities = []
    for r in ident:
        eff = OWNER if r[0] in okeys else int(r[2])
        identities.append({
            "user_key": r[0], "platform": r[1],
            "stored_level": int(r[2]), "effective_level": eff,
            "level_name": LEVEL_NAMES.get(eff, str(eff)),
            "strikes": int(r[3]), "first_seen": r[4], "updated": r[5],
        })
    return {
        "levels": LEVEL_NAMES,
        "identities": identities,
        "owner_configured": bool(owner_cfg),
    }
