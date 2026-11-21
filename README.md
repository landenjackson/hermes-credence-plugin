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
| 0 | **Stranger** | unknown platform user | read-only: web_search, web_extract, status |
| 1 | **Acquaintance** | seen before | general tools |
| 2 | **Verified** | promoted by Owner | effect-capable tools (write, exec, cron) |
| 3 | **Owner** | configured in config.yaml, or the local platform | everything + promote/demote |

Escalation is **Owner-only**. There is no self-service path to Verified.
Demotion: two denied approvals drop one level (never below Stranger).

---

## How identity works

Hermes tool hooks carry session coordinates but not platform users, so credence
bridges two hooks:

1. **`post_gateway_admission`** — fires on every admitted inbound message with
   `session_key` + `platform` + `source`. Credence records
   `session_key → (platform, user_key)`.
2. **`pre_tool_call`** — fires on every tool call with `session_id`. Credence
   resolves the calling session to its user, looks up the level, and gates.

The gateway `session_key` **is** the `session_id` tool hooks receive, so the two
compose without touching Hermes core.

---

## Setup

```bash
hermes plugins install credence
```

Set the Owner (the one identity that can promote):

```bash
hermes config set credence.owner_platform_user "telegram:12345678"
```

Users on the `local` platform (you at the keyboard) are always Owner.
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
- Local SQLite at `plugin-data/credence/credence.db`: identity levels, strike
  counts, and a `session_key → user_key` map. No network. No LLM calls. No
  telemetry. No prompt content is stored — only platform user keys and levels.
- Reads `config.yaml` only for `credence.owner_platform_user`.
- `credence_promote`/`credence_demote` resolve the caller through the same
  session mapping the gate uses; a Stranger cannot promote themselves by asking
  the model.

---

## Not covered (honest list)

- No per-tool fine-grained ACLs (four levels, not per-tool rules)
- Strikes on denied approvals are recorded only if the deployment surfaces
  `post_approval_response` to credence (not wired in MVP)
- No Desktop page or dashboard tab
- No multi-profile sync — one store per HERMES_HOME
- Platform adapters that populate neither `user_id` nor `chat_id` in `source`
  cannot be identified and stay Stranger (fail-closed by design)

---

## License

MIT
