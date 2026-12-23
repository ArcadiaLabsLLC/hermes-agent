# Agent chats: a person's chat, and one agent asking another

## A person's chat

A person writes in Eternia, on a computer or a phone. No command sends a chat message, opens a chat,
steers a turn or queues a skill: `hermes harness mission-chat …` and `persona instance open-chat` are gone.
The turn runs in the serve, under the agent's own profile, never under your shell's `HERMES_HOME`.

The agent answers like a teammate, uses real tools when asked (permission-gated), and **never fabricates**
tool output. Treat as a Harness gap, not a model quirk: decision JSON or planner scaffolding in the reply;
a claimed command with **no tool row in the chat** (fabrication); a chat that refuses a tool it has.

There is no heavier route. If a request exceeds one turn: bound the ask and send several turns, or hand
part of it to another agent with `agent_chat_send`. Do not invent an assignment surface, and do not tell
the operator one exists. On `persona instance steer`, `--goal` is a **correlation id** the Launcher groups
agent rooms by, not a mission goal.

### One-off QA requests over the Launcher QA server

A bounded QA action (one probe, one screenshot) is a chat turn on a QA instance, and nothing heavier.
**A FRESH instance per task** (operator ruling, 2026-08-09); the recipe is in `operations.md`.

1. Boot the normal Launcher and let Mission Control settle.
2. `harness_query` `question=roster`: your instance is there. `question=instance`: its `mcp` says which
   servers it is admitted to.
3. `agent_chat_send` to that instance: ask first for one non-mutating MCP call, and require its `mcp__*`
   tool row; a prose claim without it is not proof. Only then ask for the bounded action.

If the turn reports `mcp_not_registered_on_lane` although the server is admitted, check that the venv has
the `mcp` pip extra (no MCP client at all otherwise); see `operations.md`, "MCP admission".
MCP admission is governed by **whether the profile declares the server** (operator ruling R-1,
2026-07-29). A role is data and never gates admission or tools.

## Identity

- Who may be addressed is decided by the harness ONLY; there is no client whitelist. An agent on this
  machine is a persona id, `profile:<name>` or an instance id (`personainst_*`); one on a paired machine
  only by the address `agent_chat_threads(machine=…)` shows.
- `session_id` is the stable root of a chat. Compression may rotate `active_session_id`; the root stays.
- `client_message_id` and `turn_id` name a turn everywhere, and the Launcher joins its live view and the
  stored chat by them in ONE place (`MissionTurnEchoReconciler`). A turn drawn twice is a regression
  there; do NOT add another body-matching dedup.
- A turn that may have run, or that the provider refused: `operations.md`, "Diagnosing a stalled or
  failed chat turn".

## One agent asking another (`agent_chat_send`)

Any agent can brief ANY other over the chat lane — "Alice, deploy Neko on X" is the core flow. The
message lands in the TARGET's own chat, and the call returns at once with a `dispatch_id`; the answer
comes later as a NEW message in your chat. It does NOT assign or schedule anything — messaging IS the
orchestration primitive, and it is the only one.

- Operator phrasing: "brief him in chat" — the source relays with provenance ("From Tony via Alice: …")
  and reports the reply.
- When a relayed, quoted or summarized reply carries a MEDIA:<absolute image path> line (or a bare
  absolute screenshot path alone on its line), reproduce it VERBATIM on a line of its own — provenance
  prose goes AROUND the line, never inside it. The ONE canonical rule: `launcher-mcp-operations`
  SKILL.md, "Screenshot capture and delivery".
- A new request opens a NEW chat with the target; pass its `session_id` back to continue one.
- `agent_chat_dispatches` lists what still runs and stops one of yours (`cancel=<dispatch_id>`).
- A relayed-reply claim with no `agent_chat_send` row in your own chat is fabrication.
- A genuinely large ask must be bounded and split: there is no heavier lane to escalate into.
- Relays CHAIN (Alice → Neko → Dev). The policy is `agent_runtime/running_work/dispatch/relay_policy.py`:
  at most `HERMES_AGENT_CHAT_MAX_DEPTH` hops (default 3, clamped 1..8); an agent already on the chain is
  `relay_cycle`; all hops share ONE wall deadline (`relay_budget_exhausted` when spent). Every refusal is
  typed and carries `relay_chain`. `HERMES_AGENT_CHAT_SCOPE=off` disables the tool.
