"""credence — per-human trust for multi-user Hermes deployments.

Trust is granted to a verified identity, never to a route or a feature.

Levels
  0 STRANGER      unknown platform user. Read-only tools only.
  1 ACQUAINTANCE  seen before. Adds general tools.
  2 VERIFIED      promoted by the Owner. Adds effect-capable tools.
  3 OWNER         configured in config.yaml (`owner_platform_user`) or at the
                  keyboard on a local surface (CLI/TUI/Desktop). Everything,
                  and the only identity that can promote or demote.

Identity is resolved from the task-local session context
(gateway.session_context): only CLI, TUI and Desktop surfaces resolve to the
machine Owner — webhooks, scheduled jobs, api_server and the Bighelp local
surface resolve as platform callers and are gated by level from the store
(they can never promote or demote). Messaging platforms resolve to
<platform>:<user_id>, with the chat ID accepted only in direct messages, and
are gated by level from the store. post_gateway_admission registers new
identities so credence_status shows them before their first tool call.

Storage: SQLite under plugin-data/credence/. No network, no LLM calls.
Disclosure is in README.md — read it before submitting anywhere.
"""
from __future__ import annotations

from . import credence_core, hooks, schemas, tools


def register(ctx) -> None:
    # BOTH context holders must see the same ctx: tools.set_ctx feeds the
    # tool handlers, credence_core.set_ctx feeds owner_platform_user()'s
    # sanctioned config read. Setting only one made the configured Owner
    # resolve as a Stranger. (Review 2026-12-22, item 1.)
    tools.set_ctx(ctx)
    credence_core.set_ctx(ctx)
    ctx.register_hook("post_gateway_admission", hooks.on_gateway_admission)
    ctx.register_hook("pre_tool_call", hooks.on_pre_tool_call)
    ctx.register_hook("post_approval_response", hooks.on_approval_response)
    ctx.register_tool(
        name="credence_status", toolset="credence",
        schema=schemas.CREDENCE_STATUS, handler=tools.credence_status,
    )
    ctx.register_tool(
        name="credence_promote", toolset="credence",
        schema=schemas.CREDENCE_PROMOTE, handler=tools.credence_promote,
    )
    ctx.register_tool(
        name="credence_demote", toolset="credence",
        schema=schemas.CREDENCE_DEMOTE, handler=tools.credence_demote,
    )
    credence_core.init_db()
    import logging

    logging.getLogger(__name__).info("credence: hooks + 3 tools registered")
