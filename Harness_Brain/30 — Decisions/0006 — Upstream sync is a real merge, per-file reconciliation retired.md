---
type: adr
id: 0006
status: accepted
date: 2026-09-21
tags: [adr, upstream, process]
---

# 0006 — Upstream sync is a real merge, per-file reconciliation retired

> [!summary]
> The scheduled Codex job's method — copy single upstream files into a persistent branch (`sync: reconcile X with upstream <sha>`), tests NOT RUN, never advancing the merge base — is retired. Its branches were deleted. **Upstream is integrated by a history-preserving `git merge upstream/main`, weekly, in a worktree, tested on the validated scope, landed fast-forward by the operator.** The goal of record: easy syncs without much conflict.

> [!note] Later rulings that change the target and the cadence
> - The merge that lands takes the latest upstream RELEASE tag, never `upstream/main` (owner 2026-10-06). `upstream/main` is merged only into `integration/upstream-daily`, which never lands.
> - The cadence was raised to twice a week (owner 2026-09-26); since the ruling above the landing merge follows upstream's releases, through the rolling branch `integration/upstream-release` (owner 2026-11-01).
>
> Method: [[Merging upstream]]. State and rulings: [[Upstream Sync]].

## Context

Upstream moved about 850 commits a day. The job had reconciled six files in three days, all verbatim upstream copies and none of the 40 files a real merge conflicted on, while `main` fell 3,002 commits behind. A trial merge read 40 conflicted files: half a day for one lane.

## Decision

Cadence: weekly merge, or sooner when a needed upstream fix lands. The scheduled job is retargeted to produce the merge CANDIDATE (merge, resolve by the rules in [[Upstream Sync]], test it, push the candidate branch, report), never per-file copies. The conflict count is driven to zero by the seam program, not by more careful copying.

## Consequences

- The merge candidate is tested with `scripts/run_tests_bundled.sh --since-merge <merge> tests` ([[0016 — No whole-tree run, ever]]).
- The fork's footprint in upstream files is a ratchet: `scripts/upstream_footprint.py` prints it, `tests/scripts/test_upstream_footprint.py` holds it to `tests/fixtures/upstream_footprint.json`.

## Alternatives

Rebase the fork onto upstream (rejected: published history, and [[0005 — Fork history reconstruction 2026-09-15]] already rewrote it once); keep per-file reconciliation for "safe" files (rejected: it buys nothing a merge does not bring, and it is untested).
