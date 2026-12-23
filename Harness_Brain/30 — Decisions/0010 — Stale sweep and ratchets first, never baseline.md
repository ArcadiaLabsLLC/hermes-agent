---
type: adr
id: 0010
status: accepted
date: 2026-09-02
tags: [adr, process, gates]
---

# 0010 — Stale sweep and ratchets first, never baseline

> [!summary]
> After a swarm lands: (1) re-derive every open queue row against the tree — delete a row only with the check named that proves it closed; (2) burn the ratchet lists BEFORE new feature rows; (3) **never baseline to pass** — a red gate is fixed or its row is filed, not added to an allowlist.

## Context

Early queue waves showed the failure modes: rows closed by a lane that never checked the tree, a queue that drifted to 137 stale rows before a sweep took it to 78, a CI that ran no tests while everyone assumed green, and two lanes picking the same row in one day (hence claim before start).

## Decision

The sweep is a lane of its own after every wave. Ratchets only shrink; the commit that shrinks one names the check. A gate that reds on `main` gets a row with the red quoted, never a widened baseline.

## Consequences

- The lists that only shrink today: the frozen-home ledger (`tests/test_no_frozen_hermes_home.py`), the import layers (`tests/fixtures/import_layers_grandfathered.json`), the upstream footprint (`tests/fixtures/upstream_footprint.json`; a rise needs an owner ruling in its `reasons`), the queue ceilings in `tests/tooling/test_work_queue_row_grammar.py`, and the `god_file_probe.py --check` lists ([[0007 — Flat 800-line ceiling and bulk mode]]), which no test holds.
- The one list of tests that are not run, `tests/fixtures/upstream_skip_list.txt`, takes upstream files only: a red of ours is fixed, never skipped (`tests/scripts/test_upstream_skip_list.py`).
- Re-measure before re-design: a filed row is often right that something is wrong and wrong about why.

## Alternatives

Baseline-and-move-on (rejected: every allowlist grew and nobody read it again).
