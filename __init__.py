"""credence — per-human trust for multi-user Hermes deployments.

Trust is granted to a verified identity, never to a route or a feature.

Levels
  0 STRANGER      unknown platform user. Read-only tools only.
  1 ACQUAINTANCE  seen before. Adds general tools.
  2 VERIFIED      promoted by the Owner. Adds effect-capable tools.
  3 OWNER         configured in config.yaml (`owner_platform_user`) or the
                  local platform. Everything, and the only identity that can
                  promote or demote.

Identity is resolved in two steps, because Hermes tool hooks carry session
coordinates but not platform users:

  post_gateway_admission(session_key, platform, source, ...)
      -> records session_key -> (platform, user_key) in a session map
  pre_tool_call(tool_name, args, session_id=..., ...)
      -> session_id IS the gateway session_key; resolve -> user -> level -> gate

Storage: SQLite under plugin-data/credence/. No network, no LLM calls.
Disclosure is in README.md — read it before submitting anywhere.
"""
from __future__ import annotations

from . import credence_core, hooks, schemas, tools


def register(ctx) -> None:
    tools.set_ctx(ctx)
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
