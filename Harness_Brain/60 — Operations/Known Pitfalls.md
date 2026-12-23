---
type: operations
tags: [operations, pitfalls]
aliases: [Gotchas, Traps]
---

# Known Pitfalls

Each entry happened. It stays until a gate makes it impossible.

## Repository

| pitfall | why | rule |
|---|---|---|
| **Bare `pytest` over a directory detaches commits** | the updater tests run `git branch -f main origin/main` | `scripts/run_tests.sh` |
| **A worktree cut from inside the primary checkout** | a relative path lands inside the clone, and a setup step there has moved `main` | cut it from the folder beside the clone, with an absolute path |
| **Two sessions, one index** | a staged file goes into the other session's commit | your own worktree; stage and commit together, by path |
| **A SHA from before 2026-09-15 is not in `main`'s history** | [[0005 — Fork history reconstruction 2026-09-15]] | cite the archived branch or the reconstruction |
| **An upstream file changed by replacing its lines conflicts at every merge** | both sides own the same lines | add a line that calls a fork module ([[Fork Boundary Map]]) |

## Runtime and tests

| pitfall | why | rule |
|---|---|---|
| **A module-level `get_hermes_home()` writes test data into the real `state.db`** | pytest imports the module before the fixture moves the home | read it inside the function; the list in `tests/test_no_frozen_hermes_home.py` only shrinks |
| **`os.kill(pid, 0)` on Windows sends Ctrl+C** | there signal 0 is `CTRL_C_EVENT` | [[Windows console signal safety]] |
| **A test that waits longer than 30 s is killed without its message** | the fork's test limit | `@pytest.mark.timeout(N)` above its own wait |
| **A test patches a name and nothing changes** | the name is read in another module | patch it where it is read |
| **You measure another runtime than the one Eternia uses** | several homes and namespaces on one machine | read `hermes_home` in `serve_instances/<pid>.json` first |
| **A killing mutation that empties the test guard's refusal list** | the guard is what keeps a test off the real machine | never mutate the guard's list; test it on a pid you made up |

## Tooling

| pitfall | why | rule |
|---|---|---|
| **`\| tail` on a gate hides the red** | the pipe's exit code is `tail`'s | write to a log, keep the exit code |
| **Polling a background run** | each look costs a call and tells nothing | wait for the completion notice |
