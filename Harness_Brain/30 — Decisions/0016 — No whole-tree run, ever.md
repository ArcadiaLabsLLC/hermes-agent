---
type: adr
id: 0016
status: accepted
date: 2026-10-17
tags: [adr, tests, gate]
---

# 0016 — No whole-tree run, ever

> [!summary]
> Owner ruling 2026-10-17: "we don't need the full runner at all". **Nothing runs the whole tree** —
> not a landing, not a release merge, not a weekly lane. A landing runs `--scope fork`; a release merge
> runs `--since-merge`; both run every fork file plus the upstream files the change reaches, never the
> features ADR 0015 marks unused (their files are on the skip list, and reaching a listed file by import,
> source or conftest never selects it). A session-chain edit runs the chain contract + one sample per folder at a release merge
> too. `--scope full` is retired.

> [!note] One later ruling runs more (owner 2026-11-08)
> The once-a-day run, `scripts/daily_full_run.sh`, runs every test file except the skip list's (`run_tests_bundled.sh --scope features`): upstream's files too. It is no landing gate and pushes nothing.

## Context

The last whole-tree run (v0.22.2 release gate, 2026-10-16) took 9,657 s at 8 workers; upstream test
files are 31,504 of the gate store's 38,887 serial seconds. The fork does not ship much of what those
files test ([[0015 — Upstream features the fork does not ship leave the suite and the boot path]]),
and a whole-tree pass re-proves upstream code the change did not touch. Upstream tests its own code at every release; the fork proves only what it changes and what it ships (owner).

## Consequences

- A gap a whole-tree backstop used to catch is closed by a new chain-contract promise or a reach rule,
  added when it is found, with its killing mutation.
- `scripts/run_tests_bundled.sh` holds this: `--scope full` exits 2 unless every path given is a file, and
  `--since-merge` never widens to every file on a chain path (`scripts/run_tests_bundled_scope.py`).
- Upstream files still run when a change reaches them, and when named on the command line.
- `--scope features` runs every fork file plus every upstream file not on the skip list (so
  [[0015 — Upstream features the fork does not ship leave the suite and the boot path]]'s unused files
  stay out): the daily run's suite step and an on-demand measurement on a quiet box, never a gate (owner 2026-10-17).
