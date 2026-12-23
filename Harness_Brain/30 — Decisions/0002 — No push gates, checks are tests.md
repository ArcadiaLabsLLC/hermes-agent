---
type: adr
id: 0002
status: accepted
date: 2026-09-03
tags: [adr, process, gates]
---

# 0002 — No push gates, checks are tests

> [!summary]
> **No pre-push hooks in either repo.** The checks the hook ran (doc-cite adjacency, CLI contract, the validated suite) remain as commands and tests that someone runs.

## Context

A pre-push hook that costs a suite run (≥ 25 min for the validated scope) is not how the checks get value: it made landings serial, tempted bypasses, and still missed whole-program gates that only a full run reaches. Both hooks were removed 2026-09-03 by operator ruling.

## Decision

The one hook that stays is `post-merge` (`.githooks/post-merge` re-installs the canonical skill packages). Everything else is a test or a script. **Never run the tooling gate as a landing blocker.**

> [!note] Added later: one command before each push (owner 2026-10-29)
> Every push to `main` is a landing and runs `bash scripts/prepush.sh <tests>` first (`CLAUDE.md`, "Git"). It is a command, not a hook: nothing stops a push that skipped it. It runs the row grammar and three cheap whole-tree gates, `scripts/doc_cite_adjacency.py --exclude archive --exclude planned`, the blob-size check, the two recorded contracts when a `.py` file they cover changed (the serve-RPC manifest and `scripts/dump_cli_contract.py --check`) and the touched tests.

Not in it, run by hand or by their own tests: `scripts/dump_payload_contract.py --check`, `scripts/changed_line_mutation_check.py` (also `.github/workflows/fork-gates.yml`), `scripts/unattended_suite_run.ps1` (a REPORT the operator may schedule, not a gate).

## Consequences

- An unrun gate is indistinguishable from a passing one: the lander runs them. What runs when: [[Running the tests]].
- `scripts/daily_full_run.sh` runs the suite, the pre-push gates, doc-cite and `tests/tooling` once a day; it pushes nothing and blocks nothing.
- The fork's own CI, `.github/workflows/fork-gates.yml`, runs after a push to `main` that touches more than this vault: mutation claims, the blob-size check, the ripgrep matcher's tests when its files changed, and the validated suite (`tests/agent_runtime tests/hermes_cli tests/hermes_state`, then `tests/tooling tests/scripts`) on Linux and Windows. It reports after the push; it holds nothing back.

## Alternatives

Keep the hook for release branches only (tried first; retired with the rest).
