---
type: handoff
program: upstream-sync
tags: [handoff, program/upstream-sync]
---

# Merging upstream

How the latest stable `NousResearch/hermes-agent` RELEASE tag comes into the fork; never `upstream/main` (owner,
2026-10-06). Rule: [[0006 — Upstream sync is a real merge, per-file reconciliation retired]]. How often, the rolling
release branch, open pull requests and the state: [[Upstream Sync]].

> [!important] Never in the primary checkout, never a rebase, never `main` from a lane
> Merge in a worktree, push the candidate branch, report. The landing follows step 7, on the owner's word.

`python` is the test venv's. Long runs go in the background with a log and their exit code ([[Running the tests]]).

## Steps

0. **Pick the tag**: `gh release view --repo NousResearch/hermes-agent --json tagName -q .tagName`; never a `canary` or
   `rc`. If `git merge-base --is-ancestor <tag> origin/main` exits 0, stop: nothing to merge.
1. **Set up**, from the folder beside the clone:
   ```sh
   git -C <clone> fetch upstream --tags
   git -C <clone> fetch origin refs/heads/main:refs/remotes/origin/main \
     refs/heads/integration/upstream-daily:refs/remotes/origin/integration/upstream-daily
   git -C <clone> worktree add <absolute parent>/.worktrees/merge-upstream-<tag> -b merge/upstream-<tag> origin/main
   ```
   Name both sides of each refspec: a clone that tracks only `main` leaves the daily branch's ref old on a bare fetch.
   Then, in the worktree, let generated files take upstream's side (owner, 2026-10-06). The settings stay in the
   clone and may be set again:
   ```sh
   git config merge.regen.name "take upstream, regenerate after merge"
   git config merge.regen.driver "cp %B %A"
   attrs="$(git rev-parse --git-common-dir)/info/attributes"; mkdir -p "$(dirname "$attrs")"
   for f in uv.lock apps/shared/src/gateway-contract.generated.ts apps/shared/src/gateway-contract.openrpc.json; do
     grep -qxF "$f merge=regen" "$attrs" 2>/dev/null || echo "$f merge=regen" >> "$attrs"
   done
   ```
2. **Size it**: `git merge-tree --write-tree origin/main <tag>` lists the conflicts and changes nothing.
   2b. **Replay the daily branch's answers**, when that branch has merges `main` lacks:
   `git config rerere.autoUpdate false`, then
   `sh scripts/rerere_train.sh origin/main..origin/integration/upstream-daily`. Read each prefilled conflict (`git rerere
   diff`) before you stage it.
3. **Merge**: `git merge <tag> --no-ff --no-commit`, and resolve by these rules.
   - **Every fork addition in a conflicted hunk gets a verdict (owner, 2026-10-07), asked in this order:**
     1. **drop**: upstream's code now does it. Proof: the fork's test of that behaviour passes on upstream's code
        (no such test: write it first). Partly covered: keep only the missing part.
     2. **extract**: still needed and more than a couple of lines. Move it to a fork-owned module and leave one call
        line. A MOVE commit apart from the merge, the same tests green.
     3. **upstream it**: a bug fix, a missing hook or a public name upstream would take. Keep it and give its row in
        `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md` the disposition `upstream`. No pull request
        from the merge.

     Never put a fork addition back only because the conflict showed it.
   - Both sides added: keep both. Upstream changed its logic: upstream's version, the fork's addition on top.
   - The fork's seams in `hermes_cli/main.py` survive: through `hermes_cli.fork_install` the boot clock, the namespace, the
     entrypoint check around `_apply_profile_override`, the desktop's secure store, the plugin commands and
     `declared_command_parser`; and one `carry_install_identity` line. `git grep -n fork_install hermes_cli/main.py` lists them.
   - Never drop a fork test; move it when upstream deleted what it hung on. `AGENTS.md` carries no fork edit.
   - Generated files: resolve `pyproject.toml`, run `uv lock` with the uv version in `pm/lock.json` (another one
     rewrites the whole lock), then `python scripts/gen_gateway_contracts.py`, then the same with `--check`, and
     stage the three files.
4. **Commit** `merge: upstream <tag> into main (<date>)`; the body names each conflicted file, the rule and the
   verdict (`drop` / `extract` / `upstream` / `kept (reason)`).
   4a. **The ledger, in the merge commit**: `python scripts/upstream_footprint.py --refresh-manifest --base <tag>`, then `--ledger`;
   give every new row a reason and a disposition, and a `tests/fixtures/carried_prs.json` entry where a pull request
   carries the hunk. A raised `tests/fixtures/upstream_footprint.json` needs a `reasons` row with `owner_ruling` (owner,
   2026-10-15), or the edit moves to a fork module. `tests/scripts/test_upstream_footprint.py` checks all of it.
   4b. **The daily branch's own repairs**: list the `fix(merge)` and `refactor(merge)` commits `main` does not have and
   that touch more than generated files:
   ```sh
   git log origin/main --format=%B | sed -n 's/^(cherry picked from commit \([0-9a-f]*\))$/\1/p' > carried.txt
   git rev-list --reverse --grep='^fix(merge)' --grep='^refactor(merge)' origin/main..origin/integration/upstream-daily | while read c; do
     grep -qx "$c" carried.txt && continue
     git cherry origin/main "$c" "$c~1" | grep -q '^-' && continue
     git diff-tree --no-commit-id --name-only -r "$c" | grep -qvxE 'uv\.lock|apps/shared/src/gateway-contract\.(generated\.ts|openrpc\.json)|agent_runtime/chat_tools/toolset_manifest\.json' || continue
     git log -1 --format='%h %s' "$c"
   done
   ```
   `git cherry-pick -x` those whose code exists at the tag; name the others in the report.
5. **Test** the files that import a conflicted module. A red the merge caused is a `fix(merge): …` commit; every other
   red is judged before a row is written: `--confirm-red` says whether it is `main`'s, and a detached worktree at the
   tag, with that tag's own `scripts/run_tests.sh`, says whether it is upstream's.
   5b. **The skip list** (`tests/fixtures/upstream_skip_list.txt`): name every `env` and `upstream` row's file on one
   `scripts/run_tests_bundled.sh <file> …` run. Green: its row goes, in the merge commit. Red: the row stays, with
   upstream's new SHA. `P0` rows are not run here.
   5c. **The upstream-red marks**: run every file the `tests/_downstream/id_markers/upstream_reds*.py` tables name in
   one `scripts/run_tests.sh <file> …` run. `XPASS(strict)`: upstream fixed it, delete the row (or make it
   `_up_red_when(<condition>)`). A row whose test is gone or no longer runs: delete it. Still `xfailed`: it stays; then
   move `upstream_reds.QUALIFIED` to this interpreter and date. A new red joins only after it was red on the pure
   tag, in a new `upstream_reds_<tag>.py` registered in `hooks.py`.
   5d. **The recorded profile shapes**: the operator runs `python scripts/sanitize_profile_config.py --root <their hermes
   root> --out tests/fixtures/profile_roots/live-<yyyy-mm> <profile> …`. Read every line before you commit it: no
   secret, path, address or free text. Point `tests/agent_runtime/test_root_only_knob_issues.py` at it, delete the old
   folder, run that file.
   5e. **The measured time limits** (owner 2026-11-21): `_MEASURED_E2E_WALLS` in
   `tests/_downstream/id_markers/measured_walls.py` pairs a slow upstream file with its blob. Run the files whose blob
   moved, `scripts/run_tests.sh <files> -- --timeout=600 -p scripts.daily_test_timings --daily-test-timings=<dir>`, and
   write the slowest test and the new blob on the row. Never move a blob without the run.
   Then `python scripts/memory_report.py` (a minute and a half): what changed in memory by 1 MB or more goes into the report,
   and with `--save` the new figures go into the commit.
6. **Push** `merge/upstream-<tag>` and report in 30 lines: the tag, conflicts and rules, the verdict counts, what
   [[Upstream Sync]]'s supersession pass retired, the `[up-fp]` line before and after, the reds and whose they are.
7. **Landing.**
   - The gate is `scripts/run_tests_bundled.sh --since-merge <merge-sha> tests`: every fork file, and the upstream files
     reached by what the merge itself produced and by the commits after it. Never `--since <main>` or `--since
     <tag>`: both select nearly every file.
   - `python scripts/upstream_sync_gate.py --base-ref upstream/main --launcher-root <Eternia worktree>` ends in `UPSTREAM_SYNC_GATE PASS` or `FAIL`; its own
     test lane is the ordinary landing gate (`agent_runtime/upstream_doors/docs/upstream_sync_workflow.md`).
   - The two contract dumps `--check`, and the doc-cite walk.
   - Lint: `python scripts/check --only footguns,no-tmp,ruff` is green (fork lines). Then once
     `python scripts/check --only footguns,ruff --judge-all`: what it adds is upstream's, filed as one row
     `FORK-UPSTREAM-LINT-<tag>`.
   - Push fast-forward, close the row, remove the worktree.

## Daily integration branch (owner, 2026-10-06)

`integration/upstream-daily` takes in `upstream/main` a day at a time, so that a release merge replays known answers. It is
never landed: it is ahead of the release. In a worktree on that branch:

1. `git merge origin/main --no-ff`, then merge `upstream/main` with the step 1 driver and **a base you choose, never the
   computed one**:
   - the first time after `main` took a release tag: that tag. A tag is cut from a `release/*` branch that deletes files
     `upstream/main` keeps, and the computed base reads those as the fork's deletions;
   - every later time: the upstream parent of the last `integrate:` commit,
     `git log -1 --grep='^integrate:' --format=%P HEAD | cut -d' ' -f2`.

   `git merge` cannot take a base, so build the commit:
   ```sh
   tree=$(git merge-tree --write-tree --merge-base=<base> HEAD upstream/main | head -1)
   git read-tree -u --reset "$tree"      # conflicted files arrive with markers: resolve, git add
   new=$(git commit-tree "$(git write-tree)" -p HEAD -p upstream/main -F <message file>)
   git merge --ff-only "$new"
   ```
   Before you commit, `git diff --diff-filter=D --name-only upstream/main` names no file the fork did not delete on
   purpose; many of them mean the base was wrong.
2. Resolve by step 3; regenerate the generated files; commit `integrate: upstream/main <sha> (<date>)`.
3. A repair is its own commit, `fix(merge): …`; an extraction is `refactor(merge): …`. Step 4b looks for those words.
4. Run the tests that import a conflicted module, push the branch, report.

## Known shapes

- **Upstream replaces a standard-library class for the whole process.** `agent.ssl_verify.install_truststore()` swaps
  `ssl.SSLContext` for a client-only class, which breaks the fork's own server side.
  `agent_runtime/devices/gateway_tls.py::stdlib_ssl_context` builds from the interpreter's class. At each merge, look
  for a new `ssl.SSLContext(` in fork code.
- **A renamed upstream tool** reds the fork's manifest check: read the diff, then
  `python scripts/dump_toolset_manifest.py --write`.
- **Windows: "unable to write file .git/objects/…: Permission denied" in a merge** is the virus scanner. Run it again;
  never change the scanner's settings.
