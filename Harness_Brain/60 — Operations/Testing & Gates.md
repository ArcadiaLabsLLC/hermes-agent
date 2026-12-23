---
type: operations
tags: [operations, testing, gates]
---

# Testing & Gates

What each check guarantees: the canon's [gate directory](../../docs/agent-runtime-harness/11-gate-directory.md). When and
how to run one, what CI runs, and how a new gate proves itself: [[Running the tests]]. Nothing gates a push
([[0002 — No push gates, checks are tests]]): a check is real only when someone runs it.

## Unattended

`scripts/unattended_suite_run.ps1` writes a dated report to `qa-artifacts/`: `tests/agent_runtime`, `tests/hermes_cli` and
`tests/hermes_state`; the mutation inventory (`--list`); and `tests/scripts`. It is a long run for an idle Windows
machine, a report and never a gate.

`scripts/hermes-unattended-suite-task.xml` is its Task Scheduler definition. The operator registers it by hand, after putting
the primary checkout's path where it says `REPLACE-ME`.
