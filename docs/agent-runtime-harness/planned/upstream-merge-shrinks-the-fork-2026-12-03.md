# Planned — the v0.23.6 release merge also shrinks the fork's footprint (2026-12-03)

**Status:** PLAN 2026-12-03 (lane w1127m-hmfoot, wave w1127m). Analysis only: nothing here is
built. The owner asked (2026-12-03): "on upstream merge, we should try to reduce our code foot
print yes? plan out how we can do so safely, do check if they added more surfaces or fixed what we
tried patching". The rows are subtasks of `TASK-UPSTREAM-FOOTPRINT-LEDGER` in
`Harness_Brain/20 — Active Initiatives/fork-hygiene-queue.md` (§6 lists them).

**Where it sits.** The owner's 2026-12-03 ruling on `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`
(`hermes-knots-and-layered-packages-2026-12-03.md` §8) is to run the v0.23.6 release merge before any
fork packaging of state, and to take upstream's `persistence_assembly` as the fork's state door. This
plan adds to that merge and does not reorder it. First the merge, resolved by the rules in
`Harness_Brain/50 — Agent Handoffs/Merging upstream.md` step 3. Then the drops below land as
separate commits once the merge is green. The seams package (`RT-PKG-UPSTREAM-CODE-REACHES-THE-RUNTIME-THROUGH-ONE-SEAM-PACKAGE`)
comes after both.

**How it was read.** Fork `origin/main` `3d10da942e`, merge base `3b42157858` (v0.23.1), tag
`v0.23.6` `a6d60eda2a` (14,794 upstream commits past the base; 12,722 files changed). A file is
upstream-owned when it is in `git ls-tree -r 3b42157858`. The supersession read covered every
fork-edited upstream file: the fork's diff, upstream's diff of the same region at v0.23.6 (or of the
file's new home), and a line match of the fork's added lines against v0.23.6. Four read-only lanes
split the files by area, and the parent lane read the focus areas (§2.1-2.4) itself. The coordinator
relayed a `gh` check of the open PRs, re-read here against the tag. Labels: **read** = seen in code or
counted; **guessed** = inferred.

## 1. The census at fork main

`git diff --numstat --no-renames 3b42157858 origin/main`, limited to upstream-owned paths (**read**;
it matches `[up-fp] files=234 deleted_lines=1017 heavy=2`):

| | files | added | deleted |
|---|---:|---:|---:|
| all | 234 | 4,804 | 1,017 |
| production | 218 | 4,160 | 921 |
| tests (incl. `conftest.py`) | 16 | 644 | 96 |

By ledger disposition: `upstream` 92, `hook` 76, `carry` 63, `carry-permanent` 2, no row 1
(`tests/tools/test_checkpoint_manager.py`, +194/−2: a ledger gap, fixed by
`FH-UPSTREAM-FILE-LINE-COUNTS-UPDATED-IN-THE-SAME-COMMIT`). By size: 80 files have ≤ 5 changed lines,
127 have 6-50, 25 have 51-200, and 2 have more than 200.

**The heavy tail** (added + deleted, top of the list):

| file | +/− | prod/test | disposition | supersession verdict |
|---|---|---|---|---|
| `apps/shared/src/gateway-contract.openrpc.json` | +806/−0 | P (generated) | carry | N: regenerated after each merge; it is the fork's RPC methods in upstream's generated contract |
| `tools/checkpoint_manager.py` | +156/−161 | P | upstream | N, moved: v0.23.6 makes it a shim over `agent/checkpoints/manager.py` (458a0046ad); re-seat everything there (**read**) |
| `tests/tools/test_checkpoint_manager.py` | +194/−2 | T | (no row) | moved to `tests/agent/checkpoints/` (**read**) |
| `gateway/hosted_room_discussion.py` | +118/−55 | P | hook | N: upstream only renamed the identity type (e09f4b7c47) (**read**) |
| `scripts/run_tests_parallel.py` | +124/−14 | P | upstream | N: upstream changed one docstring line (**read**) |
| `agent/pet/generate/atlas.py` | +116/−14 | P | upstream | N: no upstream commits (**read**); PR #128650 |
| `tests/scripts/test_run_tests_parallel.py` | +123/−3 | T | upstream | N (**read**) |
| `apps/shared/src/gateway-contract.generated.ts` | +118/−0 | P (generated) | carry | as the openrpc file |
| `tools/skills_tool.py` | +51/−66 | P | hook | N: upstream added only the `_host_skills` gate (**read**); the fork diff holds no underscore-alias shim, because #129698's public names are in the base (93fafc4d6f) (**read**) |
| `pyproject.toml` | +104/−2 | P | carry | N: conflicts (5 units), keep the fork's pins plus upstream's new rows |
| `tests/tui_gateway/test_serve_exit_flush.py` | +68/−37 | T | upstream | N (**read**) |
| `tools/registry.py` | +67/−36 | P | upstream | N: no grace caching, no public generation (**read**) |
| `tui_gateway/host_supervisor.py` | +82/−10 | P | upstream | N: still `os.kill(pid, 0)` (**read**) |
| `hermes_cli/main.py` | +63/−26 | P | hook | N + one dead hunk: `_scan_profile_flag` moved to `hermes_cli/_parser.py` (**read**) |
| `uv.lock` | +85/−1 | P (generated) | carry | regenerated |
| `agent/conversation_loop.py` | +81/−1 | P | hook | N (**read**) |
| `hermes_cli/auth_nous.py` | +59/−9 | P | upstream | **S, partly**: upstream #155411 (6ac1445adc, merged fedc4e6eb0) ships the device-login URL check (**read**) |
| `hermes_cli/plugins.py` | +63/−2 | P | hook | **F** for the home-key hunk (6d7dd05798, 490db5fd6b); N for the rest (**read**) |

The two generated contract files and `uv.lock` are 1,009 of the 4,804 added lines. They are
regenerated, so they never conflict by hand. They only shrink when fork RPC methods stop going into
upstream's contract (§7, question 3).

The four `conftest.py` files that the Fork Boundary Map lists as "the single largest conflict
surface" are no longer that. Only `tests/conftest.py` still differs from upstream (+10/−10), and
`scripts/run_tests_parallel.py` + `scripts/run_tests.sh` carry +153/−15 (**read**). The 2026-09-27
FOOTPRINT-DROP moved the rest out.

## 2. The supersession read against v0.23.6

### 2.1 Storage: `persistence/` + `persistence_assembly.py` against the fork's `hermes_state*`

At v0.23.6, `persistence/` (170 files) holds the contracts (`core`, `conversation`, `authority`,
`gateway`, `workers`, `housekeeping`) and the `sqlite` backend. `persistence_assembly.py` is the one
door to it: `open_persistence`, `open_persistence_reader`, `profile_scope`, `storage_health`,
`store_location`. `hermes_state.py` is a forwarding module that warns on use and is "removed in
v0.27.0". `hermes_state_messages.py`, `_rewind.py`, `_sessions.py` and `_repair.py` are gone (**read**).

| fork edit | verdict | evidence | action |
|---|---|---|---|
| `hermes_state_sessions.py` `ORDER BY s.started_at DESC, s.id DESC` (+2/−2; the `fix/state-db-small-fixes` hunk, ≡ upstream #53811) | **F, read** | `persistence/sqlite/conversation/_store/sessions.py` and `_store/portability.py` order by `started_at DESC, s.id DESC` | drop at the merge (take the delete) |
| `hermes_state_repair.py` vanished-sidecar `continue` (+2) | **F, guessed** | `persistence/sqlite/_state/repair.py::_rw_or_vanished` already treats a vanished file as fine, and so did the base | drop at the merge if `tests/hermes_state/test_preflight_vanished_wal_downstream.py` (which moves to `tests/persistence_sqlite/core/`) passes on upstream's code; else re-seat the one line |
| `hermes_state_messages.py` `finish_reason` on every role (+9/−2) | **N, read** | `persistence/sqlite/conversation/_store/messages.py` still limits `finish_reason` to assistant rows | re-seat in `_store/messages.py` at the merge; an upstream PR candidate (ledger row) |
| `hermes_state_messages.py` + `_rewind.py` digest pin + operation receipt on rewind, and `hermes_state.py`'s `SessionHistoryControlsMixin` (fork file `hermes_state_history_controls.py`, 249 lines) | **partly F, read** | `persistence.conversation.messages.MessagesRepository.rewind_user_turn` now "pins the planned active ids and target content (`RewindRefused` on a change)". There is no payload digest, no operation receipt and no prefix-branch verb | merge-time re-seat (below); the undo path adopts upstream's pin |
| `hermes_state.py` `snapshot_when_unwritable(read_only_db_uri)` (fork file `hermes_state_ro_snapshot.py`) | **N, read** | `persistence/sqlite/_state/holders.py::read_only_db_uri` has no `immutable=1` branch; `open_persistence_reader` does not open a WAL store from an unwritable directory | re-seat the one-line rebind on `persistence.sqlite._state.holders`; it stays an upstream PR candidate |

**What the merge must do for state.** `SessionDB` mixins can no longer be injected, because
`hermes_state.SessionDB` is now a forwarder. The fork's two state files become fork modules that work
through the door:

- The history previews and the prefix branch read and write through the store handle that
  `persistence_assembly.open_persistence(profile_scope())` returns. `agent_runtime/operator_history.py`
  and `operator_redo.py` adopt upstream's pinned `rewind_user_turn` for undo, and keep the digest only
  for redo and branch.
- The one place that needs a raw connection (the receipt row written inside the rewind transaction)
  becomes one additive call inside `persistence/sqlite/conversation/_store/rewind.py`. That call gets a
  ledger row and is an upstream PR candidate ("a receipt and a payload pin on `rewind_user_turn`").

This is `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE`'s work
(it repoints all 128 fork modules that import moved paths). It is noted on that row and not filed
again here.

The trial merge also moved the fork's three `tests/hermes_state/*_downstream.py` tests into
`tests/persistence_sqlite/core/` (a directory rename). Take the move.

### 2.2 Tools: `tools/schemas.py`, `tools/calls.py`, `tools/toolsets.py`

`model_tools.py` and `toolsets.py` are shims. The code is now `tools/schemas.py` (the tool list,
`get_tool_definitions` and its cache key), `tools/calls.py` (one tool call) and `tools/toolsets.py`
(**read**, c81362cc59, f76a32ed2c).

- `model_tools.py` (+12, hook): the tool-defs counter, plugin discovery and `with_tool_describe`, plus
  `app_function_tool_scope()` in the cache key. **N, read**: `tools/schemas.py::_tool_defs_cache_key`
  has no extension point. The hunks move to `tools/schemas.py` at the merge, with the same line count.
  The trial merge conflicts here (1 unit).
- `hermes_cli/tools_config.py` (+2, carry): **dead, read**. `_DEFAULT_OFF_TOOLSETS` and
  `_get_platform_tools` moved to `tools/toolsets.py`. Re-seat both lines there.
- **Risk, read (3bb8a40b45):** `tools/registry.py::discover_builtin_tools` now imports an explicit
  `_TOOL_MODULES` list instead of scanning `tools/`. Fork-owned `tools/*.py` modules that register
  themselves (`agent_chat_tool`, `board_tool`, …) are no longer imported. They must register through
  `plugins/eternia-harness` (`ctx.register_tool`, which exists at base), or the merge loses the fork's
  tools. Registering from the plugin is the footprint-neutral fix; adding names to `_TOOL_MODULES`
  would be a new upstream-file edit.
- About 30 `tools/*` files are now 34-line `sys.modules` alias shims: `checkpoint_*`,
  `process_registry*`, `environments/{base,local}`, `approval_*`, `credential_files`,
  `file_tools_paths`, `mcp_oauth`, `mcp_tool_*`, `self_repo_guard`, `terminal_tool_backends`,
  `tool_search`, `tts_tool_{delivery,local}`, `async_delegation`, `delegate_tool_registry`. A fork edit
  left on a shim path is dead code (**read**). Every one must be re-seated in its new home: `tools/mcp/`,
  `approval/`, `speech/synthesis/`, `terminal_backends/`, `agent/checkpoints/`, `agent/subagents/`,
  `agent/completion_notices/`, `tools/deferral.py`. Re-seating moves the edit without removing it.

### 2.3 The plugin surface

From the base to v0.23.6 (**read**):

- `VALID_HOOKS` gained `on_session_prompt` and `on_session_prompt_settled`. They only observe
  approval/clarify prompts in the gateway (`gateway/session_prompt_hooks.py`).
- `PluginContext` gained `turn_client`, `turn_origin`, `session_source`, `session_viewers`,
  `in_delegated_child`, `fork_origin`, `cron_delivery_platforms`, `redact_text` and
  `register_idle_task`.
- `ctx.register_rpc` (`plugin-rpc-v1`) was already at the base. It is limited to the `plugin.<id>.*`
  namespace, so it cannot wrap `prompt.submit` (**read**).

**None of these lets a hook or carry row leave its upstream file** (**read**, across all four areas):
not attendance (`agent/session_source.py`), row reuse (`agent/turn_context.py`), turn or init timing,
skill visibility, MCP child env, or the tui_gateway admission seams. None of the held door-PR names
exists at v0.23.6: `register_toolset`, manifest `cli_commands`, `on_turn_phase`,
`filter_skill_visible`, `current_mcp_servers`, `terminate_host_pid`, `drain_fd`, `delegation_settings`,
`compression_threshold_for_model`, `is_manual_source`, `declared_reasoning_efforts`, `read_gguf_part`,
`declare_async_delivery_channel`, `should_stream`, `fit_to_cell`, `AGENT_PENDING_SENTINEL` (**read**,
`git grep -w` at the tag). The held PRs therefore stay held, and their rows stay carried.

Two non-plugin surfaces do fit:

- `agent/credential_pool_selection.py`'s overridable `_strategy_pick` / `_record_pick` (8826839020,
  3c94e174df) is what the fork's PR #124193 (`_pick_and_rotate`) asked for (**read**).
- `HERMES_INSTALL_STATE_DIR` + `refuse_dependency_change()` (4f676af2cf) could carry the fork's
  dependency-root borrow in `pm/environments.py` and `pm/install.py` (**read**, partial: it does not
  cover the borrowed-home lookup or the `.hermes` sibling).

### 2.4 Tests and the runner

- `tests/conftest.py` (+10/−10): **N, read**. v0.23.6 still sweeps lock dirs with `os.kill(pid, 0)`,
  which on Windows sends a console interrupt (PR #131905). The `real_hermes_root_candidates()` door is
  still needed: upstream's `_REAL_HERMES_ROOT_CANDIDATES` is a private name.
- `scripts/run_tests_parallel.py`, `scripts/run_tests.sh`, `tests/scripts/test_run_tests_parallel.py`:
  **N, read**. Upstream's runner has no timeout retry, worker cap or Windows path translation. The
  runner series (#125263) stays held. Neither file conflicted in the trial merge.
- The other test rows (`test_ssl_verify`, `test_auth_nous_provider`, `test_backup`, `test_win_pty_bridge`,
  `test_file_tools_live`, `test_ws_orphan_races`, `test_run_agent_codex_responses`): **N, read**.
  `test_ws_orphan_races.py` has a trivial both-sides conflict (keep both fields).

### 2.5 Every other row

The four area reads give one verdict per file (F/S/H/N/dead, each **read** unless marked). Totals
over 234 files:

- **S (upstream shipped the same):** `gateway/platforms/base.py` (89ac20e412 / #155424) and
  `pm/plugins_state.py` (0db846d3fe, the content-keyed `read_home_selection` memo). Partly S:
  `hermes_cli/auth_nous.py` (#155411) and `hermes_cli/_subprocess_compat.py` (4440b3e345
  `popen_detached` uses the same breakaway-then-retry rule).
- **F (upstream fixed it its own way):** `hermes_cli/plugins.py`'s home-key cache (upstream now caches
  `hermes_home_key`), the state ORDER BY, the state sidecar (guessed), and `cron/worker_bootstrap.py`
  (025bfd4b00…0100043876: PM skips a foreign-Python generation instead of refusing it). Partly F:
  `hermes_cli/auth_codex.py` (401f6bac40 skips DEAD pool rows; the exhausted-TTL rule stays ours).
- **H (a surface the fork can sit behind):** `agent/credential_pool.py` (selection mixin) and
  `pm/environments.py` + `pm/install.py` (install-state dir, partly).
- **Dead seams (the code they hook moved; re-seat or drop):** `providers/__init__.py` (6f1f08ef38
  imports `hermes_cli.plugins` at module top, so the fork's one-line deferral no longer defers
  anything), `pm/environment.py` (`_sync_attempt` gone), `hermes_cli/tools_config.py`,
  `agent/tool_dispatch_helpers.py`, the `hermes_state*` four, the hosted-room set
  (`gateway/hosted_room_policy_checkpoint.py`, `hosted_rooms.py`, `hosted_rooms_common.py`,
  `hosted_room_driver.py` → `persistence/sqlite/gateway/*`), `tools/file_tools.py` →
  `agent/file_safety`, and the ~30 shim paths in §2.2.
- **N (keep):** the rest, about 190 files. A mechanical line match found no other file whose added
  lines all appear at v0.23.6 (**read**). The tui_gateway set (30 files) has no new method registry,
  turn middleware or session-construction hook (**read**).

**Seams the merge can silently break (read).** Phone-wheel guards key on module names that moved:
`runs_here("tools.process_registry")` (`agent/client_lifecycle.py`, `tui_gateway/prompt_turn.py`,
`session_notifications.py`), `runs_here("tools.bot_desktop")` (`agent/prompt_builder.py`, now
`bots.desktop`), and the `tools.terminal_tool` / `tools.environments.local` guards (now
`terminal_backends.*`). Fork imports of moved modules fail at import time: `hermes_cli/mcp_startup.py`
(`tools.mcp_tool_common`), `hermes_cli/sqlite_util.py` (`hermes_state_wal` → `sqlite_support`),
`hermes_cli/web_server_config.py` (`tools.wake_word` → `speech.wake_word.listener`). Upstream's
`env_loader.py` gained `home/.env` readers that bypass the host_store view, and `secret_scope.load_env_file`
gained a `for_overwrite_check` keyword. These are merge work under the existing rules, and the reason
the merge's touched-test run must include the phone-wheel tests.

**Coordinator relay, checked here (read at v0.23.6):** #155424 supersedes our #125264 (base.py, above).
#155411 supersedes most of #121642 (the device-login URL check; `_heal_persisted_nous_inference_urls`
stays ours). #148129 has been in the base since v0.23.0, and the fork's `tools/mcp_tool_config.py` diff
no longer carries a child `HERMES_HOME` line, so that ledger text was stale (corrected in this landing).
#140978 / #133159 are in the base.

## 3. The trial merge (measure only)

In a throwaway worktree cut from `origin/main` `3d10da942e`, `git -c rerere.enabled=false merge
--no-commit --no-ff v0.23.6`, then aborted and the worktree removed (**read**):

- **83 conflicted files, 126 conflict units**: 76 content, 3 modify/delete (`hermes_state_messages.py`,
  `_rewind.py`, `_sessions.py`), 1 add/add (`tests/gateway/test_media_path_hardening.py`, 8 units: the
  fork's twin of #155424's test), 3 directory-rename file locations (`tests/hermes_state/*_downstream.py`).
- **71 of the 83 are footprint files conflicting in place.** The rest are footprint files upstream
  renamed (`tools/mcp/*`, `approval/detection/patterns.py`, `speech/synthesis/*`,
  `agent/subagents/background.py`).
- **Largest:** `test_media_path_hardening.py` 8, `pyproject.toml` 5, `test_serve_exit_flush.py` 5,
  `agent/credential_pool.py` 4, then 3 each in `tools/registry.py`, `tools/mcp/handlers.py`,
  `tools/environments/local.py`, `hermes_cli/plugins.py`, `hermes_cli/config.py` and
  `approval/detection/patterns.py`.
- `uv.lock`, both `gateway-contract` files, `tests/conftest.py` and the runner merged clean. The clone
  has `merge.regen` configured but no `info/attributes` lines; the merge lane adds them per the
  handoff's step 1.

For scale: v0.23.1 cost 66 files / 110 units.

## 4. The order

1. **The release merge** (step 3 of `Merging upstream.md`, on `merge/upstream-v0.23.6` cut from
   `origin/main`), resolved by the existing rules. The drop-first verdict already applies inside
   conflicted hunks. These are its merge-time verdicts:
   - `gateway/platforms/base.py`: take upstream's (#155424). The fork's add/add twin test is resolved
     to upstream's file plus any fork-only cases. If the fork's quoted Windows-path case goes red (§5,
     slice 1), keep only the regex residual.
   - The `hermes_state*` modify/deletes: take the deletes. The ORDER BY is dropped; `finish_reason` and
     the rewind pin/receipt are re-seated (§2.1).
   - Every shim path in §2.2 and every dead seam in §2.5 is re-seated at its new home, in place, or
     dropped where marked.
   - The fork's self-registering tools move to plugin registration (§2.2 risk).
   - The phone-wheel guard names are re-keyed.
   - The repointing is `FH-PKG-…`.
   - The ledger is regenerated in the merge commit (step 4a).
2. **The merge goes green** on the gate in step 7 (`--since-merge`), with the touched tests and the
   phone-wheel and import-deferral tests named.
3. **The drop slices** (§6), one area per commit on the merge branch or on `main` after it lands,
   each with its tests. A slice never mixes MOVE and CHANGE.
4. **Live reads wait for the fast-forward.** The QA serve runs from the hermes primary, so a slice that
   Eternia reads (§5) gets its live check only after the coordinator fast-forwards the primary to the
   landed merge. Until then the row carries the outstanding read.
5. **Later:** the seams package (`RT-PKG-UPSTREAM-CODE-REACHES-THE-RUNTIME-THROUGH-ONE-SEAM-PACKAGE`)
   rewrites the fork lines that remain, one upstream area per slice, on the post-merge tree.

## 5. What proves each drop safe

- **The fork test of the behaviour passes on upstream's code.** That is the drop rule's proof
  (`Merging upstream.md` step 3). No such test means writing one first, red on a reverted line.
- **The fork gates on fork-authored lines** (`tests/_fork_scope.is_fork_authored`):
  `python scripts/check --only footguns,no-tmp,ruff`, `tests/scripts/test_upstream_footprint.py` (the
  fixture follows down in the same commit; the ledger row leaves or is re-dispositioned), and
  `tests/tooling/test_fork_import_layers.py` where a fork module is deleted.
- **Touched tests**, plus `grep -rl <symbol> tests/` for each removed name.
- **A live serve check** only where Eternia reads the behaviour: the Nous login (Settings → Providers),
  plugin warmth (first chat after launch), the credential-pool pick (a pooled provider chat), detached
  processes on Windows (`REQUIRES windows`). These run after the primary is fast-forwarded.

## 6. The slices (rows filed under `TASK-UPSTREAM-FOOTPRINT-LEDGER`)

| row | drop | proof | footprint change |
|---|---|---|---|
| `FH-FOOT-MEDIA-DELIVERY-HARDENING-IS-UPSTREAMS` | `gateway/platforms/base.py` → upstream's; twin test reconciled | the fork's media tests on upstream's code; quoted Windows-path case named | −1 file, −22/−6 (residual +2-4 guessed) |
| `FH-FOOT-NOUS-LOGIN-URL-CHECK-IS-UPSTREAMS` | `auth_nous.py` resolved-URL hunk; `test_auth_commands.py` literals if upstream's tests now cover them | `tests/hermes_cli/test_auth_nous*.py` on upstream's check; live Nous login | −~20 added lines (guessed); test file −1 if its 3/3 go |
| `FH-FOOT-PLUGIN-HOME-KEY-IS-UPSTREAMS` | `hermes_cli/plugins.py` home-key hunk + `agent_runtime/plugin_manager_home.py` | the warm provider-lookup test on upstream's cached `hermes_home_key` | −2 lines in an upstream file, −23-line fork module |
| `FH-FOOT-CREDENTIAL-PICK-OVERRIDES-UPSTREAMS-SELECTION` | `agent/credential_pool.py` strategy hunk → override `_strategy_pick` / `_record_pick` from the fork's `PoolRotationMixin` | pool rotation tests; a pooled chat live | −~18 deleted lines (the largest deleted-line drop) |
| `FH-FOOT-DETACHED-SPAWN-USES-UPSTREAMS-POPEN` | `hermes_cli/_subprocess_compat.py` `popen_breaking_away` → `popen_detached` (a fork wrapper if `on_refused` / `broke_away` are needed) | detached-spawn tests; Windows live | −~15 added lines (guessed); the `git_line_endings` half stays |
| `FH-FOOT-SMALL-ROWS-UPSTREAM-FIXED` | `pm/plugins_state.py` (0db846d3fe), `cron/worker_bootstrap.py` (skip-and-warn), `providers/__init__.py` (dead), `tools/file_tools_paths.py` helper into fork-owned `agent_runtime/chat_tools/path_identity.py` | each row's fork test on upstream's code; `test_tool_visibility_import_deferral` re-pointed or retired | −4 files, −17/−1 |
| `FH-FOOT-INSTALL-BORROW-BEHIND-INSTALL-STATE-DIR` (NEEDS PLAN) | `pm/environments.py` borrow arm + `pm/install.py` sync refusal → `HERMES_INSTALL_STATE_DIR` / `refuse_dependency_change()` | pm tests; a QA launch from a lane tree | −8 lines in `install.py`, part of the +65 in `environments.py` (guessed) |

## 7. Footprint before and after

| | files | added | deleted | heavy |
|---|---:|---:|---:|---:|
| `origin/main` today (**read**) | 234 | 4,804 | 1,017 | 2 |
| after the merge, before drops (**guessed**: modify/deletes and shims re-seat one-for-one; ORDER BY, sidecar and base.py go at the merge) | ~231 | ~4,780 | ~1,009 | 2 |
| after the §6 slices (**guessed**) | ~226 | ~4,690 | ~985 | 2 |

**The honest number: about −8 files and −3% of lines.** Upstream fixed or shipped very little of what
the fork carries (2 S, 4 F, 2 H out of 234). The v0.23.6 merge is mostly a re-seating job: about 40
fork edits move to the new homes upstream gave the code, with the same line count. The plugin surface
did not grow anywhere the fork's seams sit. The large shrink remains the seams package (one door, same
lines) and the held door PRs, which no upstream release has taken.

## 8. Risks

- **Silent loss, not conflicts, is the main risk.** Shim paths make a fork edit merge cleanly and do
  nothing. The explicit `_TOOL_MODULES` list drops self-registering fork tools. Phone-wheel guards
  keyed on old module names let the phone import modules it must not. Each needs a named test in the
  merge's touched run. Grep the merged tree for fork lines on the shim paths before calling it green.
- **State is behaviour, not text.** Re-homing history controls onto the store handle changes how
  undo/redo/branch reach SQLite. The redo and branch tests (`tests/agent_runtime/test_operator_redo.py`,
  `test_operator_history_controls.py`) and a live undo/redo in Eternia are the proof.
- **`cron/worker_bootstrap.py`:** upstream's skip-and-warn replaces the fork's refusal. That is a
  behaviour change (§9, question 2).
- **Size:** 14,794 commits in one merge. The 2026-09-26 ruling was "twice a week" for exactly this
  reason. The daily branch has been idle since 2026-10-24.
- **Held PRs:** after the merge, the coordinator's count is 41 of 61 open PRs conflicting with
  upstream `main`. The drops above retire #125264 (closed upstream) and most of #121642, and
  #124193 once its slice lands. The rest stay held by the owner's no-force-push rule.

## 9. Owner questions

1. **Drop slices on the merge branch or on `main` after it?** Recommend on the merge branch after it
   is green, so `main` takes one fast-forward and the ledger falls in the same landing. A slice that
   needs a live read lands with that read owed on its row.
2. **`cron/worker_bootstrap.py`: accept upstream's skip-and-warn for a foreign-Python generation in
   place of the fork's refusal?** Recommend yes. It is the same guard, upstream maintains it, and the
   refusal had no Eternia surface (guessed).
3. **The generated contract files (+924 lines, the largest single block):** plan a fork-owned contract
   file for the fork's RPC methods so `apps/shared/src/gateway-contract.*` return to upstream bytes?
   Recommend yes, as its own plan after the seams package. It is fork-side work, not an upstream
   surface.
4. **Close #124193 after its slice lands** (upstream shipped the selection override)? Recommend yes.
   Under the no-posting rule the owner does it, or rules that the lane may.

**Owner ruling (2026-12-03):** all four questions as recommended: drops land on the merge branch once green; upstream's skip-and-warn in `cron/worker_bootstrap.py`; the fork-owned RPC contract file as its own plan after the seams package; #124193 closed once its slice lands.
