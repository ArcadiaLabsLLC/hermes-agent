---
type: handoff
tags: [handoff, process, agents]
---

# Dispatching a lane

What is different about running lanes in this repository. The method itself (one lane per task, the brief
template, how many lanes, who lands) is Eternia's: `EterniaLauncher/docs/agent_context/ORCHESTRATION.md`, first
"What keeps a wave fast", then `EterniaLauncher/docs/agent_context/BRIEFING_SUBAGENTS.md`. Tests:
[[Running the tests]]. Commits and pushes: `docs/agent_context/GIT_DISCIPLINE.md`.

## 1. Cut lanes thick, one per task

One lane per task, never one per queue row (owner 2026-12-09), on Opus at effort medium (owner 2026-12-05). Thin
lanes cost a worktree and a setup each, and under their load nobody can tell a slow machine from a real red.

## 2. The box is shared — budget the heavy work

- **Light lanes** (read, edit, run the tests of what they touched): as many as have separate work while the load is
  under a third of the cores and 25 GB are free (owner 2026-12-21).
- **Heavy work here** is a release merge, the daily branch, and `run_tests_bundled.sh`: one at a time, never beside
  a landing gate.
- **A lane that judges a timeout or a flake** needs a quiet box; look at `uptime` and `free -g` first.
- While other lanes run, `scripts/run_tests.sh -j 4` at most.
- Search with `git grep -n <pattern> -- <paths>`, never `grep -rn` over the tree.

## 3. Shared state a lane can break

| shared thing | rule |
|---|---|
| git stash, index, rerere answers | every worktree of the clone shares the stash and the rerere cache: never stash; read a rerere answer before you stage it; `--abort` a merge you stop |
| worktree paths | an ABSOLUTE path, `<parent of the clone>/.worktrees/<lane>` (owner 2026-10-18). A relative path lands inside the clone. Only under `.worktrees/` does pm reclaim a removed tree's install state at once |
| the test venv | never changed while any test runs |
| uv's cache | each lane sets `UV_CACHE_DIR=<scratch>/uv-cache` |
| scratch files | `<scratch>/<lane>/` only |
| `upstream/main` | any session's fetch moves it: read the SHA once and pin `--base <sha>` |
| the primary checkout | never edited, switched or committed in: live serves run from it |

## 4. Upstream files, the footprint, and the fixtures

- **Moving fork code out of an upstream file** is one MOVE commit (the move and its imports) and one CHANGE commit.
- **The footprint fixture must equal the tree, both ways**: `tests/scripts/test_upstream_footprint.py`, which
  prepush runs, reds when the fork's edits rose or fell. Change `tests/fixtures/upstream_footprint.json` in
  the commit that changes the upstream file. A new upstream file goes in with
  `python scripts/upstream_footprint.py --add-row <path> --reason … --change <row> --owner-ruling …`, which
  writes the ledger row and the fixture. `--ledger` redraws every row: revert those that are not yours.
- **After a merge of several branches** the numbers are taken from what `scripts/upstream_footprint.py` prints, not
  from either side.
- **A private upstream name** is reached through `agent_runtime/upstream_doors/`.
  `tests/fixtures/import_layers_grandfathered.json` only shrinks.
- **A lane that needs another lane's moves** is cut from that lane's branch, not from `main`.

## 5. Landing a batch

A lane pushes its branch and reports it ready; the coordinator lands the ready branches as one combined version (owner
2026-12-23). No red holds a landing (owner 2026-12-06): each is named with the lane that caused it, and
that lane mends it. What runs: [[Running the tests]] § "What a landing runs, once".

**Nothing reaches `main` without its checks.** A one-file fix runs `bash scripts/prepush.sh <tests>` too: one
push without it can red the import check for every lane.

Conflicts that come back at every batch: a sorted list with one entry a line takes both sides, sorted; the footprint
ledger takes, per row, the side that changed it. Files a generator writes are generated again
(`scripts/gen_gateway_contracts.py`), never merged by hand.

Close the landed rows with `python scripts/work_row.py close <ID> --who <lane> --done <sha>`. It pushes to `main` at once unless `--no-push` is given: before your work has landed, always give it.

## 6. Peer sessions

Before a batch, tell each live session (`ListAgents`) which files your lanes touch, and ask for theirs. Two lanes on
one file are put in order: the later one is cut after the earlier one landed.

## 7. Lane recipes

| lane kind | base | runs | lands |
|---|---|---|---|
| move / extraction | `origin/main`, or the branch it depends on | the touched files' tests, `tests/tooling/test_fork_import_layers.py`, `tests/scripts/test_upstream_footprint.py`; read `docs/agent-runtime-harness/reference/fork-extraction-runbook.md` | with the batch |
| red triage | `origin/main` | each file alone, quiet box, `--confirm-red` | with the batch |
| release merge | `origin/main`, merges the TAG | [[Merging upstream]], Steps | on its own; the owner approves the push |
| daily branch | `integration/upstream-daily` | [[Merging upstream]], "Daily integration branch" | never; pushes its branch |
| upstream pull request | a pinned SHA of `upstream/main` | `python scripts/check --base <sha>`, and the test red on the base | an idle branch and a body for the owner |
| design | `origin/main` | nothing | one doc commit, with the next landing |

A daily branch too far from `main` to repair may be rebuilt (owner 2026-10-16): tag the old tip
`archive/upstream-daily-<date>`, build from `origin/main` and `upstream/main`, replay the `fix(merge)` commits
that still apply, and move it with `--force-with-lease`.

## 8. The lane reads its own fix live

Owner 2026-11-12: "the same agent can open the qa to check too". A change that shows in Eternia is read there once,
on the one shared build that holds it (owner 2026-12-22; `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`).
What differs here:

- **The serve runs from the lane's own worktree**: `launch_or_attach` with `hermes_checkout` naming it. Publishing
  its launchers once, and what is refused: `EterniaLauncher/docs/agent_context/STAGEC_QA_RECIPES.md`, "Hermes lane
  checkout".
- **That QA copy's serve is the only serve a lane starts**, with the fake model, and it is stopped by pid at the end.
- **What it could not read is a `LIVE CHECK` row with the reason**: a worktree whose dependency files differ
  from the machine install's is refused, for one.
- A test that types the interrupted result by hand proves nothing about the console's Stop, which comes in another
  way: read the real path.

## The brief skeleton

Use Eternia's template. The lines this repository adds:

```
Setup: from <parent of the clone>: git -C <clone> worktree add <parent>/.worktrees/<lane> -b <branch> origin/main
Scratch <parent>/.worktrees/<lane>-scratch/, with UV_CACHE_DIR there.
Read: <one handoff of Harness_Brain/50, or the plan section>.
Run: Running the tests.md § "What a lane runs"; scripts/run_tests.sh -j 4 while other lanes are live.
Upstream files: Dispatching a lane.md § 4.   (only when it touches one)
Never: start a serve or gateway (a QA copy's own serve excepted), stash, amend, force, push main.
```

A brief names rows by ID and does not retell them.

## Never

Send follow-up work into another lane's worktree (message the lane); remove a worktree a lane could come back to;
change the test venv while tests run; paste this page into a brief.
