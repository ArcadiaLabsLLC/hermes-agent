# Hermes Agent — the fork's session rules

This file is fork-owned; upstream (`NousResearch/hermes-agent`) has none. Upstream's guide is
`AGENTS.md`; the fork's contract is `docs/downstream-development.md`; the runtime canon is
`docs/agent-runtime-harness/00-index.md`. This core holds only what a session needs every turn, one
line per rule, each stated in full once in the doc its line points at. A new rule goes into its doc;
at most a pointer comes here.

| Before you… | read |
|---|---|
| plan, review, QA or touch the brain | `docs/agent_context/BRAIN_NETWORK.md`, then `Harness_Brain/Brain Index.md` |
| claim, file, re-status or close a row | `docs/agent_context/WORK_TRACKING.md` |
| brief a subagent or run lanes | `docs/agent_context/BRIEFING_SUBAGENTS.md` |
| cut a worktree, commit, push or land | `docs/agent_context/GIT_DISCIPLINE.md` |
| run any test, gate or suite, or brief a lane that will | `Harness_Brain/50 — Agent Handoffs/Running the tests.md` |
| write or change a test | `tests/CLAUDE.md` |
| meet weak architecture | `docs/agent_context/WEAKNESS_ESCALATION.md` |
| move, add or delete fork code | `docs/agent-runtime-harness/reference/fork-extraction-runbook.md` |
| merge upstream | `Harness_Brain/50 — Agent Handoffs/Merging upstream.md` |

Cite another repository's file with its repo prefix in backticks (`EterniaLauncher/docs/…`,
`eternia-backend/…`); no personal machine paths in any committed note.

## Work tracking

- Claim before starting: `python scripts/work_row.py claim <ID> --who <lane>`; only a claim holds a row.
- File each finding the moment it arrives, as a row under a task; a report is evidence, never a backlog.
- **Before starting any row, check its premise and check it for churn** (owner 2026-12-24): is it still true on
  today's main, through the real path, and what does a person or a correct result gain? Rewrite a wrong row, close a
  done one, hand a churn one back with the reason. Only then claim and build: `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`,
  "Starting a row" (churn: its step 5, and the row kind `churn`).
- **Expect a row's premise to be wrong or stale**, your own verdict and a helper's included (owner 2026-12-24): try to
  refute it, say if you ran or only read it, and look again if main changed those files before you build.
- A task closes when what it specified works; anything else goes under the domain's follow-ups task.
- The lane that builds a change that shows in Eternia reads it live itself before it reports.

## Git

- Work in a worktree of your own on a branch from `origin/main`, cut from a neutral cwd; never
  `checkout`, `switch` or commit in the primary checkout (a live serve is built from it).
- **Never `git stash`**, never amend, never force-push; commit your own paths by pathspec.
- Every push to `main` is a landing and runs `bash scripts/prepush.sh <tests>` first.
- Push every branch with unmerged work to `origin` when its lane is done.
- Upstream files (present in `upstream/main`) are edited additively or not at all. `AGENTS.md` and every
  area `AGENTS.md` are upstream's: never edited, and `tests/AGENTS.md` is not read (owner 2026-10-16).
- Never develop for legacy (owner 2026-11-23): a retired way just stops working; an old value decodes
  as none.

## Tests

Never run bare `pytest` over a directory; one file is `scripts/run_tests.sh <file>`. A lane runs only the
test files that import a module it touched, every run under a memory cap
(`timeout 1200 systemd-run --user --scope -q -p MemoryMax=12G …`).

Which tests exist (owner 2026-12-20, carrying Eternia's IMPLEMENTATION_DISCIPLINE rules of 2026-11-28, 12-09,
12-10 and 12-11 into this repo):
- **Only consumer and security tests are kept.** A test drives what a consumer uses (a feature's door, an RPC,
  a CLI verb, a tool) and asserts what that consumer gets: one test for the intended effect plus a short
  matrix of the cases that should break it. A test imports an inner module directly only to check security
  (permissions, account or owner checks, secrets, access refusals) or timing a door cannot reach. Never pin
  private helpers or in-between steps; no test per file or per helper; no test-only names on a door.
- **A feature's tests are written once, at its close-out**, after the code, each watched red under a named
  mutation. A slice before the close-out lands on the existing tests.
- **Old tests that do not meet this are deleted, not repaired**: a step test, a per-file or helper test, a test
  that only pinned a removed path, or a broken test of frozen or moved code. Before deleting one, make sure a
  consumer or security test covers the effect it checked; if none does, write that one test.
- **Few test lines.** Breaking cases share one setup, no case another test already covers. A hand-back names,
  per new test file, the consumer use it covers and its line count.
- **Fast tests.** A new test takes at most 2 s, a new test file 15 s. Every new or changed test is timed and
  optimised hard before it lands, never by checking less
  or raising a limit; every run has a short cutoff, so a hang is stopped and named (`tests/CLAUDE.md`).

## Design rules (owner 2026-12-20)

- **Don't overcomplicate or over-engineer** (owner 2026-12-27): build the simplest thing that does the job. Use what the
  tool already does (a git commit is a save, `git push` sends it) before adding a queue, store, layer or setting.
- **No blind changes: test, then fix** (owner 2026-12-28). When something misbehaves, trace it with a test that fails
  the way the person saw it, through the real path, before changing any code.
- **Check for what is confusing and report it** (owner 2026-12-28): in the code you touch and the words on screen, such
  as a label that does not say what it does, or two ways to do one thing.
No state machine over what a turn or the store records; no fork daemons around a turn; legacy is deleted with no
converter; delete whole over chiseling; lines drop, never churn; near-duplicates fold; deletes before moves. In full:
`docs/agent-runtime-harness/reference/fork-extraction-runbook.md#the-owners-design-rules`.

## Repo facts a session must not re-learn

- `HERMES_HOME` is resolved at call time, never at module scope; read which home a serve runs under
  (`hermes_home` on its instance row), never assume one.
- A person's message, an agent's request, a Work row, a schedule and a discussion member each run as a turn of a
  chat on upstream's session authority (the session owner), under the agent's own profile. The serve and the chats
  run in one program, on a desktop as in the phone's app; only a process beside it is a client of that owner
  (`agent_runtime/turn_requests/authority_client.py`). They share the runtime, not a session.
- The profile declaration is the sole MCP admission authority.
- Every write verb is an RPC method; an argv path is a fallback marked for delete.
- Observability lands as log receipts, never as new keys on the parity envelope.
- Provider catalog, authentication, credentials and health are Hermes-owned; Eternia reads them through
  typed ports and never duplicates them.
- Fork code lives in per-feature folders behind facade doors (fork-extraction-runbook, owner 2026-12-11).
- The 800-code-line ceiling per file is flat; cite code by symbol and file, never by line number.
- A SHA from before the 2026-09-15 history reconstruction (`ed9ac406be`) is not in `main`.

## Commands

```bash
hermes harness serve                    # the runtime Eternia spawns
bash scripts/prepush.sh <tests>         # before every push to main
scripts/run_tests.sh <file>             # one test file
python scripts/work_row.py <op> <ID>    # append | claim | close | delete | handoff | release | set-status
```

`python` here is one with the repository's packages, such as `~/.venvs/hermes-test/bin/python`; a system Python
stops at the first import.
