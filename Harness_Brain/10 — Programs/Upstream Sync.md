---
type: program
program: upstream-sync
status: active
tags: [program/upstream-sync, program, upstream]
---

# Upstream Sync

Goal (owner, 2026-09-21): **easy upstream syncs without much conflict.** The fork tracks `NousResearch/hermes-agent`.
Conflicts come from one place, fork edits inside upstream's files, so there are two halves: merge the releases, and shrink
the edits. How to merge: [[Merging upstream]]. What is whose: [[Fork Boundary Map]]. This page holds the rulings and where
the state is read.

## Where the state is read

| question | answer |
|---|---|
| which release is in `main` | `git merge-base --is-ancestor <tag> origin/main`. On 2026-12-23: v1.0.7 is in, v1.0.8 is not |
| how much of upstream we edit | `python scripts/upstream_footprint.py` |
| why each edit exists and what ends it | the [footprint ledger](../../docs/agent-runtime-harness/planned/upstream-footprint-ledger.md) |
| our open pull requests | `gh pr list --repo NousResearch/hermes-agent --author @me --state open --limit 200` (58 on 2026-12-23) |
| which of them the fork carries, and at which commit | `tests/fixtures/carried_prs.json`, checked by `scripts/check_carried_prs.py` |
| prepared pull requests that wait | the ledger's "Held upstream PRs — one record"; bodies in `docs/agent-runtime-harness/upstream-prs/` |
| what the last merged release made superfluous | `python scripts/upstream_retirement_scan.py` |
| how an edit in an upstream file is kept small and taken out | [runbook, "Edits to upstream files"](../../docs/agent-runtime-harness/reference/fork-extraction-runbook.md#edits-to-upstream-files) |

## Rulings

- **Only a release tag lands**, never `upstream/main` (owner 2026-10-06).
- **Twice a week** (owner 2026-09-26): the merge runs Monday and Thursday, not weekly. Since only release tags land, a merge
  comes with a release.
- **A rolling release branch** (owner 2026-11-01: "we should have a rolling release branch"; "stable release is what matters"):
  `integration/upstream-release` takes each stable tag, `merge/upstream-<tag>` is kept as the record, and `main` takes it
  fast-forward only on the owner's word. The branch last moved on 2026-12-04, and v1.0.7 is in `main` without it.
- **Only defects the merge caused are fixed in the merge, on the fork's side**; upstream's code and tests are not touched
  (owner 2026-09-21).
- **Growth** (owner 2026-09-26): a new feature lands behind the plugin surface FIRST; it touches an upstream file only with a
  ledger row that names its retirement, in the same commit. A raised footprint cites its ruling (owner 2026-10-15).
- **Permanent carry is ruled per file** (owner 2026-09-24): only a file with no override point may be `carry-permanent`, and
  nothing under `agent/`, `tools/`, `gateway/` or `hermes_cli/`.
- **No duplicate authority** (owner 2026-09-23, 2026-09-24): nothing of ours is built beside a door upstream already has. A
  parallel that cannot be avoided is a ledger row with what retires it. An upstream test marked as failing beside our
  own opposite assertion is such a recorded parallel (ruled 2026-09-24).
- **Fork checks judge fork lines only** (owner 2026-09-24; `tests/_fork_scope.py::is_fork_authored`).
- **If upstream can hold our code, take it out and close the pull request without asking** (owner 2026-09-27: "if you can remove
  our code from their files just close the prs, dont have to keep asking").
- **Pull request branches stay idle** (owner 2026-10-16: "pr branches should remain idle"; the ledger's held record says what
  waits). One is cut from `upstream/main`, never from the fork.

## Each merge — the supersession pass

After the conflicts and before the tests: for each upstream commit in the merge that touches a file in the ledger or something
the fork carries, ask whether upstream now does what our edit does. All of it: take upstream's, delete ours, lower the
fixture. Part of it: file a row. `upstream_retirement_scan.py` lists candidates. Report rows retired and kept.
