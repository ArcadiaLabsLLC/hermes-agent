---
type: adr
id: 0007
status: accepted
date: 2026-09-21
tags: [adr, refactor, process]
---

# 0007 — Flat 800-line ceiling and bulk mode

> [!summary]
> Adopted from the launcher's refactor program (owner amendments 2026-09-18 → 21): **every fork-owned production file ≤ 800 code lines, no exceptions list; split to a responsibility layout, never shave; MOVE and CHANGE never share a commit; one MOVE + one CHANGE commit per lane ("big moves, few commits"); LOC is not the objective — grandfathered units → 0 and one authority per helper are.**

## Context

The launcher measured its method over a whole program: per-file design notes with review loops retired 2 units/day; cluster sheets + bulk mode retired 17/day; SHA span receipts caught 0 defects while applied positive controls caught all of them. The reason of record for a flat number: this code is read and edited mostly by agents, whose cost scales with file size twice (a whole-file read per method; every lane that touches a big file collides with every other). The hermes tree had 41 production files over the ceiling when this was adopted; today it has none, and the grandfather list (`tests/fixtures/size_ceiling_grandfathered.json`) is empty.

## Decision

The plan is built and archived: `docs/agent-runtime-harness/archive/downstream-god-file-refactor.md`. Method: design sittings one at a time on the strongest model; review-and-fix lanes that RUN the named killing mutations; uncapped exec lanes on touched tests only; one batched landing; tool-call counts per lane; briefs ≤ 40 lines. How fork code moves today is the [fork extraction runbook](../../docs/agent-runtime-harness/reference/fork-extraction-runbook.md).

## What checks it

`python scripts/god_file_probe.py --check` counts code lines (non-blank, not opening with `#`; docstrings count) and compares every arm (size, function length and nesting, duplicate bodies, routing ladders, import layers) with its grandfather list. **Nothing runs it for you**: its size, length, duplicate and ladder tests were deleted 2026-12-22, and neither `scripts/prepush.sh` nor `scripts/daily_full_run.sh` calls it. Only the import layers still have a test, `tests/tooling/test_fork_import_layers.py`.

## Consequences

- Cites by symbol and file, never line number.
- The lists only shrink: a new site is NEW, a larger one GREW, a row that no longer violates STALE, each a red of `--check`; `--write-fixtures` lowers a row and refuses NEW and GREW.

## Alternatives

A 30 % LOC reduction target (the launcher retired it on 2026-09-20: decomposition RAISES the total by construction); a "one thing, not too long" exception tier (rejected: "one thing" cannot be measured).
