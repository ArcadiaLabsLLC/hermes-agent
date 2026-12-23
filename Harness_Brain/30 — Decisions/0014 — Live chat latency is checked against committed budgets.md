---
type: adr
id: 0014
status: accepted
date: 2026-10-07
tags: [adr, latency, observability, chat]
---

# 0014 — Live chat latency is checked against committed budgets

> [!summary]
> Owner ruling 2026-10-07: "make sure we don't regress". **Run `hermes harness observe turn-timing --check` after any rebuild that touches the chat path**, after a few live turns.

> [!warning] The check no longer exists
> The command, its budgets file (`turn_latency_budgets.json`) and the offline guard beside it were deleted 2026-12-22 with the old chat engine whose receipts they read: `hermes harness` has no `observe` verb (`tests/fixtures/hermes_cli_contract.json`). Nothing checks live chat latency today. What replaces the check is the owner's to rule.

## Context

Offline guards passed while live turns regressed: on 2026-10-06 the pre-request span went 0.4 → 1.2 s
on real data and the Launcher redrew. Nothing told the operator after a rebuild whether the live path
was still as fast as last time.

## Baseline (2026-10-07, the old chat engine, four turns on one chat)

Kept as the numbers a new check would be compared with; they were measured on code that is gone.

| span | baseline | budget |
| --- | --- | --- |
| accept → anchor (warm) | 27–73 ms | ≤ 150 ms |
| send_prep total (warm) | 460–780 ms | ≤ 900 ms |
| provider connection (warm) | reused 4/4 | = reused |
| launcher send → admit | 97–173 ms | ≤ 250 ms |
| launcher ui_build_max | 96–143 ms | ≤ 180 ms |
| launcher ui_build_sum | 954–1,162 ms | ≤ 1,500 ms |
| launcher ui_apply → paint | 21–55 ms | ≤ 100 ms |
| provider server_wait, first event → text | 658–920 ms, 110–209 ms | reported, never failed (not ours) |

## Decision

- Turns fall in three groups. **cold** (the first turn after a serve boot, a turn within 120 s
  of one, or a Launcher `send=first_in_process`): warm-only budgets are reported, not judged.
  **after-idle** (warm, but the previous turn on the same chat ended over 30 s earlier): judged
  with the same budgets, as its own group. **warm**: everything else.
- A budget changes only with a new measured baseline written beside it in the same commit.
  Loosening a budget to make a run pass is baselining to pass ([[0010 — Stale sweep and ratchets first, never baseline]]).
- Observability stays in logs and the CLI; no parity-envelope keys.

## What still measures a turn

Two receipts are still logged per provider request, on top of upstream's client: `send_window_receipt`
(send → first event) and `stream_gap_receipt` (first event → first text), in `agent_runtime/observability/`.
Their fields: `docs/agent-runtime-harness/07-observability.md`, "The receipt census". Nothing judges them.
