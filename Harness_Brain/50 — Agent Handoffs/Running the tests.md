---
type: handoff
tags: [handoff, process, tests]
---

# Running the tests

Read this before you run any test, gate or suite in this repository, and before you brief a lane that will.
`CLAUDE.md` holds the test rules every session follows, `tests/CLAUDE.md` what a new test may cost and what
is worth a test; `docs/downstream-development.md` § "The fork landing gate" defines the gate.

## The commands

```bash
scripts/run_tests.sh <file> [<file> …]                   # the authority: one pytest process per file
scripts/run_tests_bundled.sh --affected [--fail-fast]    # fast loop: what your uncommitted edits can break; never a gate
scripts/run_tests_bundled.sh tests                       # THE LANDING GATE (--scope fork)
scripts/run_tests_bundled.sh --since-merge <sha> tests   # a release merge's gate (Merging upstream, step 7)
scripts/run_tests_bundled.sh --confirm-red <file>        # one red: caused / pre-existing / load
bash scripts/prepush.sh <tests>                          # before every push to main
python scripts/dump_cli_contract.py --check              # after an argparse change
python scripts/dump_payload_contract.py --check          # after a character payload change
python scripts/doc_cite_adjacency.py --exclude archive --exclude planned
python scripts/changed_line_mutation_check.py --list --base origin/main   # inventory only
```

`python` here is the test venv's (`~/.venvs/hermes-test`, or `HERMES_TEST_VENV`); a system Python gives
import errors that are no reds.

**Every run is capped**: `timeout 1200 systemd-run --user --scope -q -p MemoryMax=12G <command>`, prepush
included.

**Never:**

- bare `pytest` over a directory: the updater tests then run `git branch -f main origin/main` in your
  checkout and detach unpushed commits;
- every file of the tree ([[0016 — No whole-tree run, ever]], owner 2026-10-17). `run_tests.sh` with no path is
  that run. `--scope full` exits 2 unless every path is a file;
- `changed_line_mutation_check.py` without `--list` while a test runs in the same tree: it rewrites the
  sources in place.

### When each run happens

| moment | command | covers |
|---|---|---|
| writing code | `scripts/run_tests.sh <file>` or `--affected` | the one file; what your edits can break |
| end of a lane | `scripts/run_tests.sh -j 4 <files>`, once | the test files that import a module you touched |
| push to `main` | `bash scripts/prepush.sh <tests>` | the small gates and the tests you name |
| landing a batch | `scripts/run_tests_bundled.sh tests`, once | fork files and the upstream files the change reaches, less the skip list |
| release merge | `--since-merge <sha> tests` | the same, for what the merge itself produced |
| judging a red | `--confirm-red <file>` | that file alone, on HEAD and on `origin/main` |
| once a day | `bash scripts/daily_full_run.sh` | every file not on the skip list |
| measuring the suite | `--scope features tests`, quiet box | the daily run's files, as it runs them; never a gate |

## run_tests.sh, the per-file runner

- `-j` defaults to the core count, at most 8. There is no `-n`: the test venv has no pytest-xdist.
- A file named by node id runs those nodes; a file named beside it runs whole.
- A file has 300 s and one retry; green on the retry is printed as flaky.
- It takes `HERMES_PYTHON` when that has pytest, else the shared venv, and refuses one that is missing, older
  than Python 3.14, or without `ruamel.yaml`, `anthropic`, `aiohttp` or `acp`. It refuses an interpreter
  inside the live Hermes home (owner ruling 2026-10-15).
- The environment is scrubbed. A variable a test needs is named in `scripts/fork_test_env.txt`.
- It sets `PYTHONUTF8=1`, which hides an `open` or `write_text` without `encoding=`: such a file is red only
  under the venv's own pytest.
- pm's managed Node and pnpm go first on PATH (owner ruling 2026-11-21, `scripts/_managed_node_path.sh`); one
  start line says so, or that none is recorded.
- Scratch goes to `HERMES_TEST_TMP_ROOT`, else to `test-tmp` beside the checkout or beside its primary. Keep
  that root short on POSIX: over 40 bytes, socket paths can pass the system's limit, and the run warns.
- **A test has 30 s** (`tests/_downstream/conftest_plugin.py`). One whose own wait is longer declares
  `@pytest.mark.timeout(N)`; otherwise it is killed before it can say what failed.

## run_tests_bundled.sh, the landing gate

It packs up to 20 files in one process, runs 12 processes (`DEFAULT_JOBS`, measured on a 16-thread box; do not raise it) and gives a slow file
its own. It refuses node ids. Exit 0: every file passed; 1: a red; 2: usage, or the scope cannot be known.

**Give it `tests`, never three directories**: it searches only what it is given, so the short form misses the
upstream tests of an upstream file you changed.

**What `--scope fork` selects:** every fork-owned test file, plus each upstream test file the change touches or
reaches by name, import or conftest. A named file always runs.

**A session-chain edit** runs `tests/tooling/test_session_chain_contract*.py`, every fork `pytest.mark.gate`
file, what the rest of the change reaches, and the smallest file of each folder nothing else reached (owner
rulings 2026-10-16 and 2026-10-17). It prints `chain: contract + gates + sample`. The chain is `conftest.py`,
`tests/conftest.py`, `tests/_downstream/`, `tests/_fixtures/`, `scripts/_bundle_plugin/`, `pyproject.toml` and
`requirements-fork-dev.txt`. A new promise those files make gets its test in the contract. This is the one
case where such an edit needs more than its own tests, and it runs at the landing, not in the lane.

**The skip list**, `tests/fixtures/upstream_skip_list.txt`: a node row deselects one test, a file row keeps a file
out of every scope unless it is named. Classes: `P0` (can freeze the machine: only under the watchdog or VM),
`env`, `upstream`, `unused` ([[0015 — Upstream features the fork does not ship leave the suite and the boot path]]).
Only upstream files; the file's header has the format, `tests/scripts/test_upstream_skip_list.py` holds it.

**The green cache.** A file is skipped when nothing it depended on changed since its last green on this machine
(`<primary checkout>/.pytest_cache/hermes_gate/`, shared by the clone's worktrees). Never skipped: a named
file, a red, a flaky one until two greens in a row, a green over 14 days old, a run with a pytest argument other than
`-q` or `-v`. `--no-cache` turns it off for one run, `--cache-reset` makes every green miss.
Each run re-runs a sample of its hits. `=== ✗ CACHE AUDIT …` means the key missed a dependency: exit 1, and a
row in `fork-hygiene-queue.md` with that block; never clear the store and go on.

**A known red** (red in the last recorded run) runs once, alone, under a short cap: twice its last green, 60 s at
least, 120 s when it was never green. One that last timed out keeps the full limit. When nothing it depends
on changed it does not run and still counts red (`known-red, skipped`). `--rerun-known-reds` runs them all.

**A new red** is run again alone. Red in the bundle and green alone is an isolation leak: the run names it for
`scripts/test_bundles_unbundled.txt`. A file sharded to shorten the run that is red in shards and green whole
belongs in `scripts/test_files_unsharded.txt`.

**Numbers for a report:** the `=== Run cost (Stage 0) ===` block, and the run's line in the store's `runs.jsonl`
(failing ids, timeouts, what each abnormal bundle did). A green after retries is no clean first run; the line says so.

**The heavy slot.** The bundled runner takes one of the machine's heavy-run slots, shared with Eternia's tools
(owner ruling 2026-10-21; two by default). When they are taken it waits and names the holders every 20 s: that is
no hang. `run_tests.sh` and prepush take none.

**`--affected`** compares the working tree with HEAD, untracked files included (`--since REF` adds
`REF...HEAD`), and writes no result to the store. `--fail-fast` runs the edited tests and their direct
importers first, then the rest. `--cache-dry-run` with it lists and runs nothing; on any other run
`--cache-dry-run` lists what it would skip and runs everything. It does not follow a session-chain edit or a
dynamic import: the gate does.

## What a lane runs, and what it never runs

- **At the end, once:** the test files that import a module you touched (`git grep -l <module> -- tests`), with
  `scripts/run_tests.sh -j 4 <files>`. No landing gate, tooling gates, docs gates or contract dumps: those run once,
  at the landing.
- **You touched an upstream-owned file:** add `tests/scripts/test_upstream_footprint.py`. It reads the diff against
  upstream, so no importer search finds it.
- **You changed a producer of a pinned contract** (an envelope, an event count, an argv): run the tests its
  docstring names, and name them there when it does not (owner ruling 2026-10-10, convention, no gate).
- **A fork test never goes inside an upstream test file**; it goes in a fork-owned file that imports upstream's
  fixtures (`*_downstream.py`). The other way enlarges the upstream footprint.
- **A raise of the upstream footprint cites an owner ruling** in its `reasons` row
  (`test_every_raise_cites_an_owner_ruling`; owner, 2026-10-15), or the edit moves to a fork module.
- **A new gate lands with its killing mutation**: plant the defect, see the red, paste it in the commit body,
  revert.
- **In Eternia, pass only `*_test.dart` files** to `flutter test`; a helper among them can hang the run.

## prepush: budgets, deadlines, the whole-run cap and the overrun ledger

`bash scripts/prepush.sh <tests>`; `--plan` shows what would run, `--list-gates` the gate files. It needs
`origin/main` fetched.

| step | runs | budget | deadline |
|---|---|---|---|
| gates | queue-row grammar, machine paths, `/tmp` literals, upstream footprint | 10 s | 20 s |
| doc-cite | `scripts/doc_cite_adjacency.py` | 4 s | 10 s, tried again once |
| blob-size | `scripts/ci/fork_blob_size.py`: no binary, no new file over 500 KiB | 4 s | 20 s |
| contracts | RPC manifest and CLI dump, when `agent_runtime/` or `hermes_cli/` Python or their records changed | 6 s | 20 s |
| touched | the test files the change edits and those you name | 60 s | 120 s |
| **whole run** | | | **240 s** |

- **Exit 0** is green, or `no red — OWED …`: a step the cap or its deadline stopped is owed, and the landing note
  says so (owner 2026-11-15, "3 yes agreed"). **Exit 1** is a red, or a step that did more work than its
  ceiling. 2 is usage.
- **A step that only ran long owes no row** (owner 2026-11-22). A step over its work ceiling does; the last lines
  name where. Slow and stopped steps are recorded in `_lane_logs/prepush_overruns.jsonl`.
- A stale contract prints the command that regenerates it.
- A named directory runs; a named file that is not `test_*.py` is skipped with a line. A test file that last took 20 s
  or more runs in up to four shards.
- The budgets, deadlines and ceilings have `PREPUSH_*` variables, listed in the script's header.

## The daily full run

`bash scripts/daily_full_run.sh --out=<dir>` (owner 2026-11-08); Eternia's daily run calls it. Steps: `suite` (every
file less the skip list), `gates` (prepush's list), `doc-cite`, `tooling` (`tests/tooling`). Every step runs
after a red. `--dry-run` prints the plan, `--only=<step>,…` runs a part.

`suite` runs grouped, through `run_tests_bundled.sh --scope features --no-cache` (owner 2026-12-31). It takes a
heavy slot and can wait for one. Its workers are counted once, when the run starts: one per idle processor and
GB of free memory, less 4 processors and 8 GB, at least 4; `DAILY_JOBS` overrides. On the 52-core Linux box, busy with
other work (2027-01-01, 300 files): one process per file 622 s with 12 workers; grouped 292 s with 12 (4.4 GB at
most) and 223 s with 24 (8.3 GB). A file that fails only in
its group is no red; `summary.txt` names it (`in a group:`) for `scripts/test_bundles_unbundled.txt`. The run
never activates an environment: without a usable Python (`HERMES_PYTHON`, else the shared venv) it refuses.

Read `<dir>/summary.txt`: each red and the row it owes, each test that started and never finished, each test
of 10 s or more, and the ten slowest (owner 2026-11-20). Times per test are in `<dir>/<step>.timings.json`.

## How to run a heavy command

- **Give every test, build or search call an explicit `timeout`**, longer than the run.
- **Run a long command in the background and wait for its completion notice.** No `sleep`, no `until … grep`, no
  `tail -f`.
- **Write to a log and keep the exit code** (`> log 2>&1; echo "EXIT=$?" >> log`). A pipe through `tail` or
  `head` hides the red.
- **Never run the same heavy command again with no edit in between.**
- **Every watcher has a bound** (owner ruling 2026-10-21): the Monitor tool, or `timeout <seconds>` no longer than
  what it watches. A search names a directory, never `/`.
- **One heavy run at a time**, and a timing or a flake is judged only on a quiet box.

## What a landing runs, once

**One landing gate per BATCH, never per lane** (owner ruling 2026-10-06), after the last branch is merged (owner
2026-10-16: "best to only run it at the end"). A push that lands meanwhile never restarts it: the next batch
picks that up. Who lands, and what a red means: `docs/agent_context/GIT_DISCIPLINE.md`.

1. Merge every ready branch, then `origin/main`, once.
2. `scripts/run_tests_bundled.sh tests`, and beside it the two contract dumps `--check` and the doc-cite walk.
3. `changed_line_mutation_check.py` for a new gate, after the tests, in a tree where nothing else runs.
4. `bash scripts/prepush.sh`, then push.

After another merge of `main`, only the small gates run again, unless it changed a file the batch
changed.

**A contract dump is red: read the diff before you regenerate.** A removed command, flag or payload key is an Eternia
button that now fails; renew Eternia's copy in the same wave.

## Calling a red pre-existing

Only one file at a time, never by the suite (owner ruling 2026-10-16):
`scripts/run_tests_bundled.sh --confirm-red <file>` runs it alone on HEAD and in a detached worktree of
`origin/main` it removes after. It prints `caused` with the nodes red only on the branch (exit 1),
`pre-existing`, or `load` (green alone: the bundle or the machine).

- Do it when you cannot tell. A red you know is main's is named in the report, not run again to prove it.
- A gate that lists violations (doc-cite, footprint) can be red on `main` and hide yours: compare the two lists,
  not the verdicts.
- A pre-existing red is never baselined ([[0010 — Stale sweep and ratchets first, never baseline]]).

## The gates are tests, not hooks

No push hook exists; nothing gates a push, and each check above is something someone runs.

`.github/workflows/fork-gates.yml` runs on a push to `main` (not for `Harness_Brain/` alone) and on pull requests:
selected mutation claims, file sizes, and that the native project files match. On a push it also runs `tests/agent_runtime
tests/hermes_cli tests/hermes_state`, then `tests/tooling tests/scripts`, on Linux and Windows.
`fork-ci-red-notify.yml` keeps one issue open while that is red. It comes after the push, and is not the landing
gate: it runs none of the upstream tests a change elsewhere reaches. Before you quote a green run, check its workflow
and commit.

`python scripts/check` is the lint: it judges fork lines, and `--judge-all` every line. A branch for an upstream pull
request pins the base (`--base <sha>`, read once): the default base is far behind upstream, and `upstream/main` moves
when anyone fetches.

`scripts/unattended_suite_run.ps1` writes a report, never a gate.

## Traps

- **`index.lock` left by a killed run** (zero bytes, no git alive): read the log's last lines, then remove it. To
  find the test that runs git on the checkout, add `--git-audit` and read `.pytest_cache/hermes_git_in_checkout.jsonl`.
- **A bare `bash` started from Python on Windows is WSL, not Git Bash**: the system folder is searched before PATH. Name
  Git Bash by its absolute path.
- **uv's cache can lock when lanes share it**: each lane sets its own `UV_CACHE_DIR`.
- **A `monkeypatch` made in a test's body is undone before its fixtures tear down.** A file that needs the other
  order is marked `body_patch_undo("off")`.

## The Launcher QA MCP from a session in this repo

`scripts/launcher_qa_mcp.py` starts Eternia's `launcher_qa` server from the environment: `STAGEC_QA_REPO_ROOT` (or
`ETERNIA_LAUNCHER_ROOT`) names the Eternia checkout and is required, `STAGEC_LAUNCH_HELPER` its launch helper. It
prefers the prebuilt server, else `dart run`. Register it once with
`claude mcp add launcher_qa -- python scripts/launcher_qa_mcp.py`; `--print` shows what it resolved. A lane reads
its own fix live with it (owner 2026-11-12; [[Dispatching a lane]] § 8).
