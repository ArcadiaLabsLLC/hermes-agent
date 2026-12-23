---
type: handoff
program: agent-runtime-harness
tags: [handoff, program/agent-runtime-harness]
---

# Touching a chat turn

For any change between a message reaching a chat and its reply leaving, a run a schedule or Work sends included.

> [!important] Every chat's turn runs on upstream's session owner, and ours meets it at one door
> The owner is upstream's gateway, sessions only: one process per runtime root, serving every agent's profile.
> `gateway/run_turn_runner.py` enters `agent_runtime/turn_run/authority_policy.py::authority_turn`, which puts the agent's
> tools, tool servers, approvals, prompt, folders, credentials and limits around upstream's turn. What it cannot hold
> refuses the turn before a model call. There is no turn engine of our own: do not build one beside it.

## Read order

1. [`05-chat-turn-lane.md`](../../docs/agent-runtime-harness/05-chat-turn-lane.md): one turn, end to end.
2. `authority_policy.py`: `authority_turn`, then `_policy` and `_policy_from_persona`.
3. [`07-observability.md`](../../docs/agent-runtime-harness/07-observability.md): what a turn leaves and who reads it.

## Hard rules

- **A rule about a turn goes in the policy door**, or in the feature the door asks; never in the serve and never in
  upstream's runner.
- **A refusal says why**: a notice with `code`, `title` and `text`, set before the error is raised, so the chat shows
  the reason.
- **What a turn leaves is one line** in `<profile home>/turn_facts/<chat root>.jsonl`
  (`authority_turn_facts.py::record_turn_facts`), written for a refused turn too and sent live before
  `message.complete`. It joins its history row on `display_metadata.submission_id`. It is a record of facts: nothing
  decides from it whether a turn runs.
- **One submission id is one turn.** A sender that is not a person (Work, a schedule, Lens, another agent) goes through
  `agent_runtime/turn_requests/authority_client.py::AuthorityClient`, and what it lends the run (folder, skills, wall)
  through `turn_requests/run_record.py`. What the app lends one message goes through `turn_run/submission_lends.py`.
- **The eternia-harness plugin guards the tools.** When its guard is not loaded, the turn is refused.
- **The profile's declaration is the only authority for tool servers**
  ([[0009 — Profile declaration is the sole MCP admission authority]]; `agent_runtime/mcp/admission/`). At the owner's
  start they are looked up beside the start, not before it: a turn waits for a slow one, but not past its own bound
  (`SERVERS_START_WITHIN_S`, `TURN_WAITS_S` in `start_search.py`).
- **A private upstream name** is reached through `agent_runtime/upstream_doors/`.
- **A receipt is a log line**, never a new key in an answer the app reads.
- **The phone runs the same turn**: `agent_runtime/serve_process/embedded_authority.py` runs the owner inside the app. Do
  not assume a second process.

## Where things are

| what | where, under `agent_runtime/` |
|---|---|
| the policy, the facts, the budgets | `turn_run/` |
| what the model is told | `turn_context/` |
| asking for a turn, its Stop, its background work | `turn_requests/` |
| which session a chat is, and whose | `chats/`, `chat_binding/` |
| reading a chat back; undo | `chat_history/`; `chat_undo/` |
| the owner's start, change and health | `serve/lifecycle/` ([[Touching serve and boot]]) |
| Eternia's own calls on the owner | `plugins/eternia-harness/__init__.py`, `register_rpc` |

## Tests

`tests/agent_runtime/test_authority_*.py` and `test_*_owner*.py`; `test_tool_servers_beside_the_start.py` and
`test_mcp_servers_on_the_owner.py` for tool servers. `session_owner.py` there gives a test a real owner and a scripted
model; `one_owner.py` shares one owner across a file, and is the one to use when a file has more than one test (an
owner takes seconds to start). Read the door's `# MUTATION:` lines first: each names the test that fails without the line.
