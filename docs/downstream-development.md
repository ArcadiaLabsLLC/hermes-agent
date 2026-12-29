# Downstream development instructions

The fork's working contract. It supplements upstream's `AGENTS.md` and its area guides.

## Paths and `HERMES_HOME`

- **State files** (caches, logs, checkpoints) live under `get_hermes_home()`, never
  `Path.home() / ".hermes"`, so each profile gets its own state.
- **A path shown to a reader**, a tool schema's description included, uses `display_hermes_home()`.
- **Resolve `get_hermes_home()` at CALL time, never at module scope.** A module-level
  `X = get_hermes_home() / "..."` is right only in a process started as a hermes command, where
  `hermes_cli/main.py::_apply_profile_override` has set `HERMES_HOME` before the import. Under pytest
  `hermes_cli/fork_install/profile_bootstrap.py::is_hermes_cli_entrypoint` keeps that override off, the
  module is imported at collection, and the autouse fixture in `tests/conftest.py` moves `HERMES_HOME`
  afterwards: the constant stays on the operator's real store while every caller believes it moved.

  ```python
  # GOOD: asked at each call (the chat store's file)
  from persistence_assembly import profile_scope, store_location
  path = store_location(profile_scope())

  # BAD: frozen at import
  DB_PATH = get_hermes_home() / "state.db"
  ```

  A module that must keep serving an old constant's name answers it live from a module
  `__getattr__` (`hermes_cli/doctor.py`). A frozen name is defensible only as a LABEL, never for a
  filesystem read.

  `tests/test_no_frozen_hermes_home.py` is the gate: it imports every module that mentions
  `get_hermes_home()` under a fresh `HERMES_HOME` and fails on a fork-owned module attribute that still
  holds that path. Its `FROZEN_LEDGER` lists the tolerated names, nearly all upstream's. Do not add to
  it; when you convert a module, delete its entry yourself (the test does not notice a stale one).

## Cut your worktree from a NEUTRAL cwd

`git fetch` and `git worktree add` are commands about the CLONE, not about the directory you stand in.
Run them from outside the primary checkout (a scratch directory, or an existing worktree) and pass every
path explicitly. A `fetch` + `worktree add` run from the primary checkout once moved `main` back
to its tip before another agent's landing, with the merge left staged; the reflog still held the merge
and `push` said "up-to-date", so the usual checks do not show it. For whoever lands: do the merge and the
push in one breath, and start no setup step in between. No hook enforces this. The rest of the git rules:
[`agent_context/GIT_DISCIPLINE.md`](agent_context/GIT_DISCIPLINE.md).

## There is no push gate: install the one hook there is

```bash
git config core.hooksPath .githooks
```

`.githooks/` holds exactly one hook, `post-merge`: after a pull it re-installs the canonical shared skill
packages (it needs `HERMES_HOME` set; in a linked worktree it only compares and writes nothing). Git config is
per clone and shared by its worktrees, so one command covers them all. It does not fire on
`git pull --rebase`; a serve's start does the same repair. The setting also means git runs none of
the hooks upstream's `lefthook.yml` installs into `.git/hooks`.

There is no `pre-push` hook (operator ruling: a landing blocker that costs a suite run is not how checks get
value). Every check below is one someone runs. **Every push to `main` runs `bash scripts/prepush.sh <tests>`
by hand first**: the queue and text gates, the doc-cite check, the blob-size guard, the recorded contracts
when runtime or CLI code changed, and your touched tests; `--plan` prints the steps without running them.

## The fork landing gate

When each run happens, and how to read a red, is
`Harness_Brain/50 — Agent Handoffs/Running the tests.md`'s. The definitions:

- **`scripts/run_tests_bundled.sh tests`**, once per batch, at its landing. Always over `tests`: a list of
  directories misses the upstream tests of an upstream file the change edits. `--scope fork` (the default)
  runs the files absent from `tests/fixtures/upstream_manifest.txt` plus the inherited files the change
  (`git diff origin/main...HEAD`, or `--since <ref>`) reaches by name, import or conftest. A release merge
  runs `--since-merge <merge>`. `--scope full` is retired and exits 2 unless every path is a file
  (`Harness_Brain/30 — Decisions/0016 — No whole-tree run, ever.md`).
- It puts up to 20 files in one pytest process (`--bundle-size`). A red bundle re-runs its red members one
  file per process and names any ISOLATION LEAK (red bundled, green alone): that file goes into
  `scripts/test_bundles_unbundled.txt` with the observed diff.
- **`scripts/run_tests.sh <file>`** is the per-file authority: a single file, a leak, or any disagreement
  between the two is settled there.
- **`python scripts/check`** judges ruff and Windows-footgun reds on FORK lines only: a fork-owned file, or a
  line added to an upstream file since the upstream base (`scripts/code_health/fork_lines.py`: the
  merge-base with `upstream/main`, else the manifest's `# base` header). A red on an upstream line is
  printed as `upstream (not judged): N` with the first five places and never fails the check, because the
  fork may not edit that line. `--judge-all` judges every line; a release merge runs it once
  (`Harness_Brain/50 — Agent Handoffs/Merging upstream.md`, step 7).

Architecture below the bar that your work reveals: [`agent_context/WEAKNESS_ESCALATION.md`](agent_context/WEAKNESS_ESCALATION.md).

## Running tests

**Always `scripts/run_tests.sh`, never `pytest` over a directory.** It runs each file in its own process with a
clean environment. Updater tests move branches with `git branch -f main origin/main`; a plain `pytest` over
`tests/hermes_cli` in a primary checkout once detached unpushed commits.

**Workers.** The per-file runner defaults to `min(cpu count, 8)` workers. Do NOT raise `HERMES_TEST_WORKERS`
past 8: 12 measured slower and made serially green tests fail under load. (The bundled runner has its own
default, `min(cpu count, 12)`.) A failure seen only in a parallel
run is compared as a SET against a serial run of just that file before it is believed. `tests/integration`,
`tests/e2e` and `tests/docker` are skipped unless you name them; they need real outside services.

**The validated suite** is these three directories, the scope the 8-worker default was proven on:

```
tests/agent_runtime tests/hermes_cli tests/hermes_state
```

Widening it is a scope decision, not a doc edit.

**A wait bound above 30 seconds MUST declare its own `pytest.mark.timeout`.** The fork gives every test a
30-second limit with the `thread` method (`tests/_downstream/conftest_plugin.py::FORK_TEST_TIMEOUT_SECONDS`). A
longer wait never reports: pytest-timeout kills the process first and prints a thread dump where the test's
own message would have been. So whoever raises a wait bound also adds `@pytest.mark.timeout(N)`, or
`pytestmark = pytest.mark.timeout(N)` for the module, with `N` comfortably above it. No gate checks this: a
scan cannot tell a bound the test expects to reach from a safety valve such as `subprocess.run(..., timeout=60)`.

**`HERMES_TEST_TMP_ROOT`** is where the runner's and every child's temp files go. Unset, it is a `test-tmp`
directory beside the checkout or beside a worktree's primary checkout, when one exists. On Windows point it
at a folder Defender does not scan. Never name the Hermes home or a dot-dir: that hides every fixture from the
hidden-directory search tests. On POSIX keep it at most 40 bytes, else socket tests can fail with "AF_UNIX path
too long"; `run_tests.sh` warns and still uses it.

### The shared test venv

`scripts/run_tests.sh` uses `$HERMES_PYTHON` when it has pytest, else `$HERMES_TEST_VENV`, else
`~/.venvs/hermes-test`; a worktree needs no venv of its own. Build it from the lock on CPython 3.14, without
installing the project (the runner puts the worktree on the path):

```bash
UV_PROJECT_ENVIRONMENT=~/.venvs/hermes-test-314 uv sync --locked --python 3.14 \
  --no-install-project --extra all --group dev --group test --extra anthropic --extra bedrock \
  --extra mistral --extra fal --extra modal --extra parallel-web --extra telegram --extra discord --extra slack --extra keychain
uv pip install --python ~/.venvs/hermes-test-314/bin/python -r requirements-fork-dev.txt
ln -sfn ~/.venvs/hermes-test-314 ~/.venvs/hermes-test
```

On Windows the interpreter is `Scripts/python.exe` and `~/.venvs/hermes-test` is a junction.
Build a replacement beside the live one and move the link only once `tests/tooling` passes on it.

- These are upstream's CI test extras without `daytona` and `vercel`, plus the fork's `telegram`: without
  python-telegram-bot the tests of the real Telegram adapter skip, and with `HERMES_REQUIRE_TELEGRAM_EXTRA=1`
  (`fork-gates.yml`) they fail (`tests/agent_runtime/telegram_extra.py`).
- To add one missing package without a re-sync: `uv pip install --python <venv python> "<name>==<pin>"`, with
  the pin `pyproject.toml` gives that extra.
- `run_tests.sh` refuses a shared venv below Python 3.14 or without `ruamel.yaml`, `anthropic`, `aiohttp` or
  `acp`, and names what is missing (`scripts/_fork_test_env.sh::fork_refuse_unbuilt_shared_venv`). It also
  refuses an interpreter inside the live Hermes home.

## Runs nobody has to start by hand

- **Fork CI**, `.github/workflows/fork-gates.yml`: on a push to `main` that touches more than `Harness_Brain/`
  it checks the changed lines' mutation claims and blob sizes, tests the ripgrep matcher crate when the diff
  reaches it, and runs the validated suite plus `tests/tooling` and `tests/scripts` on Linux and Windows; a pull
  request gets all but the suite. It never runs the landing gate. Look for a finished run of your commit before
  you rely on it (`gh run list -R ArcadiaLabsLLC/hermes-agent --workflow fork-gates.yml`; without `-R`, `gh` may
  ask upstream's repository): on 2026-12-23 the newest one listed was from 2026-11-06, and red.
- **`scripts/daily_full_run.sh`**: every test file once except the upstream skip list, the prepush gates, the
  doc-cite check and `tests/tooling`, each with a log and a summary under `_lane_logs/daily-<date>/`. Eternia's
  `dart tool/daily/full_run.dart` calls it; `--dry-run` lists the steps.
- **`scripts/unattended_suite_run.ps1`** (Windows): the validated suite, the mutation-claim inventory
  (`scripts/changed_line_mutation_check.py --list --base origin/main`, which never changes the tree) and
  `tests/scripts`. It writes one dated report and the raw logs to `qa-artifacts/` (git-ignored). It is a REPORT,
  not a gate, and a long run: only on an idle box, never beside other work.
  `scripts/hermes-unattended-suite-task.xml` is a Scheduled Task for it that **nothing here registers**; its
  header says how the operator does.

## The contract dumps Eternia reads

Eternia checks its own copy of two documents that this repo produces, so a change here leaves Eternia's tests green
while its copy lies. Each dump is therefore committed here too, and the repo that moved goes red.

| dump | committed here | Eternia's copy |
|---|---|---|
| `scripts/dump_cli_contract.py`: every `hermes` command and flag | `tests/fixtures/hermes_cli_contract.json` | `test/features/mission_control/fixtures/hermes_cli_contract.json` |
| `scripts/dump_payload_contract.py`: the key paths the `harness characters` producers emit | `tests/fixtures/charsheet_payload_contract.json` | `test/fixtures/charsheet/payload_contract.json` |

```bash
python scripts/dump_cli_contract.py --check       # after any argparse change; --write regenerates
python scripts/dump_payload_contract.py --check   # after any character payload change; --write regenerates
```

`scripts/prepush.sh` runs the first one, beside the serve-RPC manifest's, when runtime or CLI code changed; the
second you run yourself.

**When one reds, read the diff before regenerating.** A removed command or flag is an Eternia button that
now exits 2. An added payload key Eternia does not know throws; a removed one leaves it acting on a stale
default. Update Eternia's copy in the same wave and record the sync in its
`tool/hermes_cli_contract/README.md` or `tool/charsheet_payload_contract/README.md`.
