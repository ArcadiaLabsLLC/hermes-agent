---
type: map
tags: [map, fork, upstream]
aliases: [Fork Boundary, Upstream Boundary]
---

# Fork Boundary Map

What is ours, what is upstream's, and where the two touch. Read it before you edit a file you did not write.

## The three kinds of file

| kind | how to tell | rule |
|---|---|---|
| **Ours** | not in `git ls-tree -r --name-only upstream/main` | Change it freely; it never conflicts at a merge. |
| **Upstream's, with a fork line** | a row in the [footprint ledger](../../docs/agent-runtime-harness/planned/upstream-footprint-ledger.md) | Every merge conflict comes from here. Add a line that calls a fork module; never replace or delete upstream's. |
| **Upstream's, untouched** | everything else | Never edit. |

`python scripts/upstream_footprint.py` prints today's size of the middle kind, `[up-fp] files= deleted_lines= heavy=`
(heavy: more than 200 changed lines in one file), against the base in `tests/fixtures/upstream_footprint.json`. On
2026-12-23: 219 files, 780 deleted lines, 1 heavy.

## Where the fork lives

`agent_runtime/` (the runtime; not in upstream at all), `hermes_cli/harness_parts/` and the `hermes_cli/fork_*` folders,
`plugins/eternia-harness/`, `plugins/eternia-lens/`, `plugins/model-providers/gemini-api/`, `tests/agent_runtime/`,
`tests/_downstream/`, `docs/agent-runtime-harness/`, this vault, `CLAUDE.md`. Single fork files stand beside upstream's in
`scripts/`, `tests/hermes_cli/`, `tests/gateway/` and other test folders. What each is for: [[Codebase Map]].

## Where the two touch

- **The good shape is one import and one call at a stable place.** An upstream file reaches a fork feature through its door,
  never one of its modules. In `hermes_cli/main.py` that door is `hermes_cli.fork_install`, and once
  `agent_runtime.build_identity`.
- **The plugin surface comes first**: `plugins/eternia-harness/__init__.py::register` registers the fork's command line,
  tools, hooks, middleware, prompt sections and calls on the session owner. An upstream edit is for what no hook can do.
- **A fork module that needs a private upstream name** gets it from `agent_runtime/upstream_doors/`, so a release merge has
  one place to check.
- **Why each edit exists** is its ledger row: `upstream` (a pull request), `hook` (goes behind the plugin surface), `carry`
  (ours, with a reason) or `carry-permanent` (ruled so).

## What keeps it so

- `tests/scripts/test_upstream_footprint.py` fails when the numbers rise without a ruling, and when they fall without the
  fixture following. A raise needs a row with `owner_ruling` (owner 2026-10-15).
- `tests/tooling/test_fork_import_layers.py` counts imports that go around a door or against the written order.
- `scripts/fork_upstream_copies.py` finds fork files that copy upstream code.
- New code goes into its feature's folder, never to the top of `hermes_cli/` or `tools/`.
- The history was rebuilt on 2026-09-15: `git log --follow` on a fork file stops there
  ([[0005 — Fork history reconstruction 2026-09-15]]).

How a merge treats these lines: [[Merging upstream]]. Why it is a merge at all:
[[0006 — Upstream sync is a real merge, per-file reconciliation retired]].
