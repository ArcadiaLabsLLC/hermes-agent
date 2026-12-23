# Weakness escalation in the fork

Eternia's `EterniaLauncher/docs/agent_context/WEAKNESS_ESCALATION.md` holds here as written: a bug or
security hole is fixed through the interface, never patched onto an architectural flaw (owner
2026-11-29); a bug found during extraction is recorded and checked after it (owner 2026-12-09); the
weakness is recorded as a row in the same commit as the work that revealed it; a gate proves a positive
guarantee at runtime or through the AST and import graph, and lands with its killing mutation named and
its red recorded. The fork's bar is the fork-extraction runbook
(`docs/agent-runtime-harness/reference/fork-extraction-runbook.md`). What differs here:

- **Signals:** a ladder of `if x == "…"` on an op, kind or mode; a `str` reason where an Enum belongs;
  one state written from two sites; one helper name in two modules; a closure reading more than three
  enclosing locals; a function over 100 lines; a fork module importing a `_private` upstream name.

## The domains

| the weakness is in | queue (`Harness_Brain/20 — Active Initiatives/`) | section |
|---|---|---|
| fork-owned runtime code (`agent_runtime/`, `hermes_cli/harness_parts/`, `plugins/eternia-harness/`) | `runtime-queue.md` | Fork-owned |
| a fork edit inside an upstream file, or a reach into upstream internals that wants a door | `runtime-queue.md` | Seams (additive only; a widening is a held PR row in `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md`) |
| upstream code the fork does not touch | `runtime-queue.md` | Upstream-owned (a marker, a caller-side memo or an upstream issue, never an edit) |
| the repository as a fork: sync, CI, the suite and its gates, docs, this vault | `fork-hygiene-queue.md` | the lane's dated "Filed on arrival" heading |
| a symbol nothing calls, a test-only production function | `dead-code-burn-down-queue.md` | the current instalment |

Eternia's half of a Mission Control finding goes to `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md`.
