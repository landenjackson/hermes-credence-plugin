"""credence tests — unit + gateway-turn e2e (session_key != session_id).

Run from the plugin root with a Hermes-prepared venv:
    python3 -m pytest tests/test_credence.py -q
or directly:
    python3 tests/test_credence.py

The e2e case binds a REAL gateway session context via
gateway.session_context.set_session_vars — session_key and session_id are
different id spaces — then fires the pre_tool_call hook and asserts the gate
resolves the caller exactly as the reviewer's scenario requires.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT.parent))

import importlib  # noqa: E402

# The plugin root directory name contains a dash, so load it as a package by
# string name — relative imports inside hooks.py/core then resolve correctly.
cc = importlib.import_module("hermes-credence-plugin.credence_core")
credence_hooks = importlib.import_module("hermes-credence-plugin.hooks")

STRANGER, ACQUAINTANCE, VERIFIED, OWNER = cc.STRANGER, cc.ACQUAINTANCE, cc.VERIFIED, cc.OWNER
gate, level_of, required_level = cc.gate, cc.level_of, cc.required_level
remember_identity, set_db_path, set_level, snapshot = (
    cc.remember_identity, cc.set_db_path, cc.set_level, cc.snapshot)


def _fresh_store():
    set_db_path(Path(tempfile.mkdtemp()) / "credence-test.db")


class FakeCtx:
    """Minimal ctx: only get_config — the sanctioned Owner read."""

    def __init__(self, owner: str):
        self._owner = owner

    def get_config(self, key: str):
        return self._owner if key == "owner_platform_user" else None


class TestTiers(unittest.TestCase):
    def test_real_hermes_tool_names(self):
        set_db_path(Path(tempfile.mkdtemp()) / "t.db")
        self.assertEqual(required_level("web_search"), STRANGER)
        self.assertEqual(required_level("credence_status"), STRANGER)
        self.assertEqual(required_level("write_file"), VERIFIED)
        self.assertEqual(required_level("patch"), VERIFIED)
        self.assertEqual(required_level("execute_code"), VERIFIED)
        self.assertEqual(required_level("delegate_task"), VERIFIED)
        self.assertEqual(required_level("send_message"), VERIFIED)
        self.assertEqual(required_level("skill_manage"), OWNER + 1 if False else VERIFIED)
        self.assertEqual(required_level("cronjob_manage"), VERIFIED)
        self.assertEqual(required_level("browser_navigate"), VERIFIED)
        self.assertEqual(required_level("mcp_anything"), VERIFIED)
        self.assertEqual(required_level("credence_promote"), OWNER)
        self.assertEqual(required_level("credence_demote"), OWNER)

    def test_unknown_tools_default_to_verified(self):
        set_db_path(Path(tempfile.mkdtemp()) / "t.db")
        self.assertEqual(required_level("totally_unlisted_tool"), VERIFIED)
        self.assertIsNotNone(gate("totally_unlisted_tool", STRANGER))
        self.assertIsNone(gate("totally_unlisted_tool", VERIFIED))


class TestOwnerConfig(unittest.TestCase):
    def test_owner_via_ctx_get_config_only(self):
        _fresh_store()
        cc.set_ctx(FakeCtx("telegram:5393795759"))
        # unregistered identity, but it IS the configured owner
        self.assertEqual(level_of("telegram:5393795759"), OWNER)
        self.assertIsNone(gate("terminal", level_of("telegram:5393795759")))
        cc.set_ctx(FakeCtx(""))

    def test_no_owner_config(self):
        _fresh_store()
        cc.set_ctx(FakeCtx(""))
        remember_identity("telegram:111", "telegram")
        self.assertEqual(level_of("telegram:111"), STRANGER)


class TestGatewayTurnE2E(unittest.TestCase):
    """The reviewer's scenario: session_key != session_id, real core ids."""

    SESSION_KEY = "agent:main:telegram:dm:5393795759"   # gateway id space
    SESSION_ID = "20261121_140512_ab12cd34"             # task id space
    OWNER_CHAT = "5393795759"                           # configured owner (chat id)
    STRANGER_CHAT = "999888777"
    STRANGER_USER = "h:ffff1111"

    def setUp(self):
        _fresh_store()
        cc.set_ctx(FakeCtx(f"telegram:{self.OWNER_CHAT}"))

    def _bind_session(self, chat_id, user_id=None, platform="telegram"):
        """Bind a REAL gateway session context, the way gateway/run.py does."""
        try:
            from gateway.session_context import set_session_vars
        except ImportError:
            self.skipTest("gateway.session_context not importable here")
        return set_session_vars(
            platform=platform, source="", chat_id=chat_id,
            user_id=user_id if user_id is not None else self.STRANGER_USER,
            session_key=self.SESSION_KEY, session_id=self.SESSION_ID,
            actor_id=user_id, async_delivery=True,
        )

    def test_stranger_blocked_and_fail_closed(self):
        tokens = self._bind_session(self.STRANGER_CHAT)
        try:
            hook = credence_hooks.on_pre_tool_call
            block = hook("terminal", {})
            self.assertIsNotNone(block, "stranger terminal must be blocked")
            self.assertEqual(block["action"], "block")
            # read-only tool passes for a stranger
            self.assertIsNone(hook("web_search", {}))
            # the identity got registered by the gate's bookkeeping
            self.assertEqual(level_of(f"telegram:{self.STRANGER_USER}"), STRANGER)
        finally:
            from gateway.session_context import clear_session_vars
            clear_session_vars(tokens)

    def test_owner_chat_is_owner_even_with_hashed_user_id(self):
        """Same human: session carries hashed user id, config lists chat id."""
        tokens = self._bind_session(self.OWNER_CHAT, user_id="h:aacc558a48")
        try:
            hook = credence_hooks.on_pre_tool_call
            self.assertIsNone(hook("terminal", {}), "configured owner passes")
            self.assertIsNone(hook("credence_promote", {}))
        finally:
            from gateway.session_context import clear_session_vars
            clear_session_vars(tokens)

    def test_verified_promoted_user_allowed(self):
        set_level(f"telegram:{self.STRANGER_USER}", VERIFIED)
        tokens = self._bind_session(self.STRANGER_CHAT)
        try:
            hook = credence_hooks.on_pre_tool_call
            self.assertIsNone(hook("terminal", {}))
            self.assertIsNone(hook("write_file", {}))
        finally:
            from gateway.session_context import clear_session_vars
            clear_session_vars(tokens)

    def test_desktop_surface_is_local_owner(self):
        try:
            from gateway.session_context import set_session_vars
        except ImportError:
            self.skipTest("gateway.session_context not importable here")
        tokens = set_session_vars(
            platform="", source="desktop",
            session_key="agent:main:desktop:xyz", session_id=self.SESSION_ID,
        )
        try:
            hook = credence_hooks.on_pre_tool_call
            self.assertIsNone(hook("terminal", {}), "desktop = local owner")
            self.assertIsNone(hook("execute_code", {}))
        finally:
            from gateway.session_context import clear_session_vars
            clear_session_vars(tokens)

    def test_snapshot_shows_effective_level(self):
        # owner row stored at Stranger (misconfig) still displays as Owner
        set_level(f"telegram:{self.OWNER_CHAT}", STRANGER)
        snap = snapshot()
        me = [i for i in snap["identities"] if i["user_key"] == f"telegram:{self.OWNER_CHAT}"][0]
        self.assertEqual(me["stored_level"], STRANGER)
        self.assertEqual(me["effective_level"], OWNER)


if __name__ == "__main__":
    unittest.main(verbosity=2)
