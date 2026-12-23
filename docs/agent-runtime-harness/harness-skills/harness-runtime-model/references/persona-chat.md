# Agent chats: a person's chat, and one agent asking another

## A person's chat

A person writes in Eternia, on a computer or a phone. The turn runs on the chat's session owner, under
the agent's own profile, never under your shell's `HERMES_HOME`.

The agent answers like a teammate, uses real tools when asked (permission-gated), and **never fabricates**
tool output. Treat as a Harness gap, not a model quirk: decision JSON or planner scaffolding in the reply;
a claimed command with **no tool row in the chat** (fabrication); a chat that refuses a tool it has.

There is no heavier route. If a request exceeds one turn: bound the ask and send several turns, or hand
part of it to another agent with `agent_chat_send`. Do not invent an assignment surface, and do not tell
the operator one exists. On `persona instance steer`, `--goal` is a **correlation id** the Launcher groups
agent rooms by, not a mission goal.

### One-off QA requests over the Launcher QA server

A bounded QA action (one probe, one screenshot) is a chat turn on a QA instance, and nothing heavier.
**A FRESH instance per task** (operator ruling); the recipe is in `operations.md`.

1. `harness_query` `question=instance` for it: its `mcp` says which servers it is admitted to.
2. `agent_chat_send` to that instance: ask first for one non-mutating MCP call, and require its `mcp__*`
   tool row; a prose claim without it is not proof. Only then ask for the bounded action.

MCP admission is governed by **whether the profile declares the server** (operator ruling), behind one
switch in the root config; the codes are in `operations.md`, "MCP admission". A role is data and never
gates admission or tools.

## Identity

- Who may be addressed is decided by the harness ONLY; there is no client whitelist. An agent on this
  machine is an instance handle (`personainst_*`), or an agent id or name when it has exactly one
  instance in your workspace; one on a paired machine only by the `address` that
  `agent_chat_threads(machine=…)` shows.
- `session_id` is the stable root of a chat. Compression may rotate `active_session_id`; the root stays.
- `client_message_id` and `turn_id` name a turn everywhere; the live view and the stored chat are joined
  by them. A turn drawn twice is a regression of that join; do NOT add another body-matching dedup.

## One agent asking another (`agent_chat_send`)

Any agent can brief ANY other over the chat lane — "Alice, deploy Neko on X" is the core flow. The
message lands in the TARGET's own chat, and the call returns at once with a `dispatch_id`; the answer
comes later as a NEW message in your chat, once you are idle. Do not re-send because you saw none. It
does NOT assign or schedule anything — messaging IS the orchestration primitive, and it is the only one.

- Operator phrasing: "brief him in chat" — the source relays with provenance ("From <operator> via
  Alice: …") and reports the reply.
- When a relayed, quoted or summarized reply carries a MEDIA:<absolute image path> line (or a bare
  absolute screenshot path alone on its line), reproduce it VERBATIM on a line of its own — provenance
  prose goes AROUND the line, never inside it. The ONE canonical rule: `launcher-mcp-operations`
  SKILL.md, "Screenshot capture and delivery".
- A new request opens a NEW chat with the target; pass its `session_id` back to continue one.
  `new_session=false` goes on in the target's most recent chat instead.
- A teammate's question comes back in their reply with an id: answer with that id as `clarify_token`,
  and it lands in the chat that asked.
- `notify_operator=true` when the operator waits for the result: the reply then tells you to report it.
- A message holds 12,000 characters: a briefing, not a dump.
- `agent_chat_dispatches` lists what still waits or runs and stops one of yours (`cancel=<dispatch_id>`).
- A relayed-reply claim with no `agent_chat_send` row in your own chat is fabrication.
- A genuinely large ask must be bounded and split: there is no heavier lane to escalate into.
- Requests CHAIN (Alice → Neko → Dev): at most `HERMES_AGENT_CHAT_MAX_DEPTH` hops (default 3, clamped
  1..8), and never back to an agent already on the chain. Each request has its own time budget (30
  minutes, or your `max_seconds`).

### Refusals

A send that cannot work is refused at once, and nothing was sent. Read `error_kind`:

| `error_kind` | Do |
|---|---|
| `ambiguous_target` | the agent runs several instances: send to one of the `candidates` |
| `no_instance_in_scope` | it has none in your workspace: `agent_add_instance`, then send to what it returns |
| `not_here` / `unsupported_persona` | no such agent here; another machine's agent needs its `address` |
| `retired_persona_instance` | that instance was deleted: address a live one |
| `relay_cycle` / `relay_depth_limit` | answer your caller directly; `relay_chain` shows the way it came |
| `foreign_session` | that `session_id` is no thread of yours with this agent: leave it out |
| `contradictory_thread_target` | `new_session=true` together with `session_id` or `clarify_token`: keep one |
| `async_delivery_unavailable` | your lane has no chat the answer could come back to: finish your reply and tell the operator |

`HERMES_AGENT_CHAT_SCOPE=off` disables every `agent_chat_*` tool on a runtime.
