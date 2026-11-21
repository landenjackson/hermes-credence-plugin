"""credence core — levels, SQLite store, identity resolution, gate decision.

No network. No LLM calls. One SQLite file under plugin-data/credence/.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

# ---------------------------------------------------------------- levels

STRANGER, ACQUAINTANCE, VERIFIED, OWNER = 0, 1, 2, 3
LEVEL_NAMES = {0: "Stranger", 1: "Acquaintance", 2: "Verified", 3: "Owner"}

# ------------------------------------------------------- tool tier tables

# Tools any Stranger may use: pure reads with no side effects on the machine.
READ_ONLY_TOOLS: frozenset[str] = frozenset({
    "web_search", "web_extract",
    "credence_status",
    # memory reads are reads of the agent's own notes, not the machine
    "memory_search", "memory_read", "session_search",
})

# Tools that change the machine, the world, or spend money: Verified and up.
EFFECT_TOOLS: tuple[str, ...] = (
    "write", "edit", "multi_edit",
    "terminal", "exec",
    "image_generate", "text_to_speech",
    "browser", "computer_use",
    "kanban_create", "kanban_complete", "kanban_block",
    "cronjob_manage",
    "kaggle_watch", "kaggle_list_submissions", "kaggle_score_history",
    "kaggle_leaderboard",
)

# Anything not listed defaults to this level: safe default for a stranger-facing
# deployment is Acquaintance — a repeat user gets general tools, an unknown one
# does not. Unknown EFFECT-shaped tools are caught by the prefix check below.
UNKNOWN_TOOL_MIN_LEVEL = ACQUAINTANCE

_EFFECT_PREFIXES: tuple[str, ...] = (
    "write_", "edit_", "delete_", "create_", "remove_", "send_", "post_",
    "run_", "exec_", "install_", "deploy_", "push_", "publish_",
)


def required_level(tool_name: str) -> int:
    """Minimum trust level the caller needs for this tool."""
    if tool_name in READ_ONLY_TOOLS:
        return STRANGER
    if tool_name.startswith("credence_"):
        # promote/demote are owner-only; status is a read
        return OWNER if tool_name in ("credence_promote", "credence_demote") else STRANGER
    if tool_name in EFFECT_TOOLS or tool_name.startswith(_EFFECT_PREFIXES):
        return VERIFIED
    return UNKNOWN_TOOL_MIN_LEVEL


# ------------------------------------------------------------------ store

_DB_PATH: Optional[Path] = None
_CTX: dict[str, Any] = {"ctx": None}


def set_ctx(ctx: Any) -> None:
    """Called from register() so hooks/tools can read plugin config the sanctioned way."""
    _CTX["ctx"] = ctx


def get_ctx() -> Any:
    return _CTX["ctx"]


def config_owner_setting() -> str:
    """Owner identity key — via ctx.get_config (sanctioned), then raw yaml fallback.

    ctx.get_config reads the plugin's own config section, which is what
    `hermes config set credence.owner_platform_user …` populates.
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
    try:
        from hermes_cli.config import load_config

        cfg = load_config() or {}
        if isinstance(cfg, dict):
            c = cfg.get("credence")
            if isinstance(c, dict) and c.get("owner_platform_user"):
                return str(c["owner_platform_user"])
    except Exception:
        pass
    return ""


def data_dir() -> Path:
    """plugin-data/credence under the active Hermes home (review-feedback shape)."""
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home()) / "plugin-data" / "credence"


def set_db_path(p: Path) -> None:
    """Test hook: point the store at a specific file."""
    global _DB_PATH
    _DB_PATH = p


def _db() -> sqlite3.Connection:
    global _DB_PATH
    if _DB_PATH is None:
        d = data_dir()
        d.mkdir(parents=True, exist_ok=True)
        _DB_PATH = d / "credence.db"
    conn = sqlite3.connect(str(_DB_PATH))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS identities ("
        " user_key TEXT PRIMARY KEY, platform TEXT NOT NULL,"
        " level INTEGER NOT NULL, strikes INTEGER NOT NULL DEFAULT 0,"
        " first_seen TEXT NOT NULL, updated TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS session_map ("
        " session_key TEXT PRIMARY KEY, user_key TEXT NOT NULL,"
        " platform TEXT NOT NULL, seen TEXT NOT NULL)"
    )
    return conn


def init_db() -> None:
    _db().close()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# -------------------------------------------------------------- identity

def owner_keys(config_owner: str) -> frozenset[str]:
    """Identities that are always Owner. Local platform = the human at the keyboard."""
    keys = {"local"}
    cfg = (config_owner or "").strip()
    if cfg:
        keys.add(cfg)
    return frozenset(keys)


def remember_session(session_key: str, platform: str, source: dict[str, Any]) -> Optional[str]:
    """Map a gateway session_key to a stable platform user key.

    The user key is `<platform>:<user_id|chat_id>` — built defensively because
    platform adapters differ in which of the two they populate.
    """
    src = source if isinstance(source, dict) else {}
    uid = str(src.get("user_id") or src.get("user") or "").strip()
    chat = str(src.get("chat_id") or src.get("chat") or "").strip()
    ident = uid or chat
    if not ident:
        return None
    user_key = f"{(platform or 'unknown').lower()}:{ident}"

    with _db() as conn:
        conn.execute(
            "INSERT INTO session_map (session_key, user_key, platform, seen)"
            " VALUES (?,?,?,?) ON CONFLICT(session_key) DO UPDATE SET"
            " user_key=excluded.user_key, platform=excluded.platform, seen=excluded.seen",
            (session_key, user_key, platform, _now()),
        )
        conn.execute(
            "INSERT INTO identities (user_key, platform, level, strikes, first_seen, updated)"
            " VALUES (?, ?, 0, 0, ?, ?)"
            " ON CONFLICT(user_key) DO NOTHING",
            (user_key, (platform or "unknown").lower(), _now(), _now()),
        )
        conn.commit()
    return user_key


def user_for_session(session_key: str) -> Optional[str]:
    with _db() as conn:
        row = conn.execute(
            "SELECT user_key FROM session_map WHERE session_key = ?", (session_key,)
        ).fetchone()
    return row[0] if row else None


def level_of(user_key: Optional[str], config_owner: Optional[str] = None) -> int:
    if config_owner is None:
        config_owner = config_owner_setting()
    if not user_key:
        # No identity known (CLI without a gateway session): fail closed to
        # Stranger unless this is the local platform, handled by the caller.
        return STRANGER
    if user_key in owner_keys(config_owner):
        return OWNER
    if user_key.startswith("local:"):
        return OWNER
    with _db() as conn:
        row = conn.execute(
            "SELECT level FROM identities WHERE user_key = ?", (user_key,)
        ).fetchone()
    return int(row[0]) if row else STRANGER


def set_level(user_key: str, level: int, platform: str = "unknown") -> None:
    with _db() as conn:
        conn.execute(
            "INSERT INTO identities (user_key, platform, level, strikes, first_seen, updated)"
            " VALUES (?, ?, ?, 0, ?, ?)"
            " ON CONFLICT(user_key) DO UPDATE SET level=excluded.level,"
            " strikes=0, updated=excluded.updated",
            (user_key, platform, int(level), _now(), _now()),
        )
        conn.commit()


def add_strike(user_key: str) -> int:
    """A denied approval is evidence. Two strikes drop one level (never below 0)."""
    with _db() as conn:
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
    with _db() as conn:
        ident = conn.execute(
            "SELECT user_key, platform, level, strikes, first_seen, updated"
            " FROM identities ORDER BY level DESC, user_key"
        ).fetchall()
        sessions = conn.execute("SELECT COUNT(*) FROM session_map").fetchone()[0]
    identities = []
    for r in ident:
        # Effective level is owner-aware: the stored row is the granted level,
        # but a config Owner reads as Owner regardless (and local platform too).
        eff = level_of(r[0])
        identities.append({
            "user_key": r[0], "platform": r[1],
            "stored_level": int(r[2]),
            "effective_level": eff,
            "level_name": LEVEL_NAMES.get(eff, str(eff)),
            "strikes": int(r[3]),
            "first_seen": r[4], "updated": r[5],
        })
    return {
        "levels": LEVEL_NAMES,
        "identities": identities,
        "mapped_sessions": int(sessions),
    }
