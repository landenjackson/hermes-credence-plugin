# credence — per-human trust for multi-user Hermes deployments

**Trust is granted to a verified identity, never to a route or a feature.**

Every platform user who talks to a multi-user Hermes deployment starts as a
**Stranger** with read-only tools. Capability is granted to a *verified human*,
level by level, by the Owner. Two denied approvals drop a level.

Built after a prompt-routing incident (OpenRouter/MiniMax, Nov 2026) leaked client
financial data: an agent that cannot tell *who is asking* cannot protect *what it
serves*.

---

## Levels

| Level | Name | Who | Capability |
|---|---|---|---|
| 0 | **Stranger** | unknown platform user | read-only: web_search, web_extract, credence_status |
| 1 | **Acquaintance** | seen before | general tools |
| 2 | **Verified** | promoted by Owner | effect tools: `write_file`, `patch`, `execute_code`, `terminal`, `delegate_task`, `send_message`, `cronjob_manage`, `skill_manage`, `browser_*`, `mcp_*`, `kanban_*` — **unknown tools also default here** (fail-safe) |
| 3 | **Owner** | `credence.owner_platform_user` (comma-separated keys OK — hashed user id or numeric chat id), or the local keyboard | everything + promote/demote |

Escalation is **Owner-only**. There is no self-service path to Verified.
Demotion: two denied approvals drop one level (never below Stranger).

---

## How identity works

Hermes tool hooks carry session coordinates but not platform users, so credence
bridges two hooks:

1. **`pre_tool_call`** — reads the caller from the **task-local session
   context** (`gateway.session_context.get_session_env`): `HERMES_SESSION_KEY`,
   `HERMES_SESSION_PLATFORM`, `HERMES_SESSION_SOURCE`,
   `HERMES_SESSION_USER_ID`/`ACTOR_ID`/`CHAT_ID`.
2. **CLI/TUI/Desktop/api_server** surfaces are the machine **Owner** (the human
   at the keyboard). Messaging platforms resolve to `<platform>:<user_id>`
   (falling back to actor id, then chat id) and are gated by level from the
   store; every key the session offers is tried against the Owner config.
3. **`post_gateway_admission`** registers a messaging identity the first time
   it appears, so `credence_status` shows it before its first tool call.

The session context is bound per turn by Hermes core (`set_session_vars`);
`session_key` and `session_id` are different id spaces and credence never
compares them.

---

## Setup

```bash
hermes plugins install credence
```

Set the Owner (the one identity that can promote):

```bash
hermes config set plugins.entries.credence.settings.owner_platform_user "telegram:12345678"
# comma-separated keys are accepted — e.g. hashed user id AND numeric chat id:
# hermes config set plugins.entries.credence.settings.owner_platform_user "telegram:h:ab12cd34,telegram:12345678"
```

CLI/TUI/Desktop sessions (you at the keyboard) are always Owner.
Everyone else starts as a Stranger the first time they message the agent.

---

## Tools

| Tool | Access | Does |
|---|---|---|
| `credence_status` | everyone | identities, levels, strikes, caller's own level |
| `credence_promote` | **Owner** | raise a user to Acquaintance or Verified |
| `credence_demote` | **Owner** | drop a user to Stranger |

Owner level cannot be granted by the tool — it is configuration, because a
trust system that can promote itself is not a trust system.

---

## Disclosure

- Two hooks: `post_gateway_admission` (observer, fail-open) and `pre_tool_call`
  (gate — can block). `pre_tool_call` is fail-closed by Hermes policy: an internal
  credence error blocks the call with an explicit message rather than allowing it.
- Three tools: `credence_status` (read), `credence_promote` / `credence_demote`
  (Owner only).
- Local SQLite at `plugin-data/credence/credence.db`: identity levels and
  strike counts only. No network. No LLM calls. No telemetry. No prompt
  content is stored — only platform user keys and levels.
- Reads the Owner via `ctx.get_config("owner_platform_user")` only — the value stored at `plugins.entries.credence.settings.owner_platform_user` by `hermes config set credence.owner_platform_user <key>`.
- `credence_promote`/`credence_demote` resolve the caller through the same
  session context the gate uses; a Stranger cannot promote themselves by asking
  the model.

---

## Not covered (honest list)

- No per-tool fine-grained ACLs (four levels, not per-tool rules)
- No Desktop page or dashboard tab
- No multi-profile sync — one store per HERMES_HOME
- Platform adapters that populate neither `user_id` nor `chat_id` in `source`
  cannot be identified and stay Stranger (fail-closed by design)

---

## License

MIT
