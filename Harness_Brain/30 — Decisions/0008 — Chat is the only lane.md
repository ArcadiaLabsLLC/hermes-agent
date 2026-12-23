---
type: adr
id: 0008
status: accepted
date: 2026-07-30
tags: [adr, runtime, architecture]
---

# 0008 — Chat is the only lane

> [!summary]
> The goal/task mission lane — daemon, stage graph, proof gates, role gating, blueprint graph, taskless runtime loops — was DELETED on 2026-07-30. An operator (or another agent) messages a placed persona's chat root; that is the whole product.

> [!note] Later rulings in the same direction (owner 2026-12-20)
> No state machine over what a turn or the store already records, and no fork poll loop, tick, sweep or supervisor around a turn: [the owner's design rules](../../docs/agent-runtime-harness/reference/fork-extraction-runbook.md#the-owners-design-rules).

## Context

The harness had over-built orchestration before chat worked: a hardcoded role-encoded TaskState machine, then a blueprint graph meant to replace it, then goals scaling as N operator chats with tasks as an advisory HUD (entity model locked 2026-06-22). The north star was always one-shot autonomy — a goal completed unattended — but the "remaster the cathedral" ruling put a chat-first foundation under it with the harness as an escalation layer. By July the mission lane was the thing in the way.

## Decision

Delete it, and keep it deleted. The canon's [00-index](../../docs/agent-runtime-harness/00-index.md) says the lane remains removed.

## Consequences

- What starts work without a person typing still rides a chat turn: a claimed board row queues its brief on the agent's chat (`agent_runtime/work/boards/work_store/engine.py`), and a schedule's fire is one turn of the agent's home chat (`agent_runtime/work_schedules/serve_scheduler.py`). The scheduler is the one ruled ticker of the two; nothing in it fires unless it was armed.
- A chat goal (`runtime.chat.goal.*`) is upstream's goal engine on one chat, not the deleted goal lane.
- Anything that looks like a new orchestration lane (a daemon, a task graph) is refused at planning unless it rides a chat turn.

## Alternatives

Keep the graph as data-only (rejected: it re-grew role gating within weeks).
