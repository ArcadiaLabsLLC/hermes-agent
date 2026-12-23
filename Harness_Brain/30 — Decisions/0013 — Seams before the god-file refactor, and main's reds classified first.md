---
type: adr
id: 0013
status: accepted
date: 2026-09-22
tags: [adr, fork, upstream, refactor, process]
---

# 0013 — Seams before the god-file refactor, and main's reds classified first

> [!summary]
> Two staged plans are ready. They run in this order: (0) classify `main`'s 194 pre-existing validated-scope reds so a landing can tell its own reds from the noise; (1) the seam plan's Stage 0b (the `[up-fp]` ratchet) and Stage 1 (the harness CLI registered as a plugin, measured first); (2) the god-file refactor from Wave 0 through H4; (3) the seam plan's Stage 2 onward. Owner ruling 2026-09-22.

> [!note] Carried out
> The ratchet (`scripts/upstream_footprint.py`), the harness CLI registered as a plugin (`plugins/eternia-harness/`) and the refactor are on `main`: no fork-owned production file is over 800 code lines ([[0007 — Flat 800-line ceiling and bulk mode]]). What still holds from this page is the rule in point 1: reds are classified, never baselined. The seam plan's later stages are its own page's and [[Upstream Sync]]'s.

## Context

Two implementation-ready plans waited on the 2026-09-21 upstream merge:

- the upstream seams plan (what holds of it: `docs/agent-runtime-harness/reference/fork-extraction-runbook.md` § Edits to upstream files) — shrink the fork's footprint in upstream files so weekly merges stop hurting; optionally detach. Program cursor: [[Upstream Sync]].
- `docs/agent-runtime-harness/archive/downstream-god-file-refactor.md` — 41 fork-owned files over 800 code lines, 13 lanes.

The refactor touches fork-owned files only, so it never changes the upstream footprint. The two programs shared exactly one file, `hermes_cli/harness.py` (now the package `hermes_cli/harness_parts/`): refactor lane H2 split it, and seam Stage 1 changed how its parser is registered. And both programs landed through the validated suite, which then read 194 reds on `main` that predated the merge.

## Decision

1. **Classify `main`'s reds first** (a read, not fixes): every red in the validated scope gets a cause and a class (product defect / Windows-only upstream test / environment), recorded in the row's evidence, so each later landing diffs against a known set. Never baselined ([[0010 — Stale sweep and ratchets first, never baseline]]).
2. **Seam Stage 0b + Stage 1 next.** The ratchet lands before any program that could move the footprint; Stage 1 lands before H2 so the refactor splits the plugin-shaped `harness.py`, not the old dispatch seam. Both are one-sitting lanes.
3. **Then the refactor**, Wave 0 → S1 → H1 → the parallel lanes → H4, one batched landing at a time ([[0007 — Flat 800-line ceiling and bulk mode]]).
4. **Then seam Stage 2 onward.** After H2 the programs are on disjoint files and could interleave, but one landing at a time and the owner's launcher focus rule out running them side by side.

## Consequences

- This ADR is the pointer [[TODO]] carries for program order; the queues carry the rows.
- 2026-09-23 owner: every seam stage precedes the refactor, not only 0b+1; the refactor's start is decided after the ratchet is re-measured.
