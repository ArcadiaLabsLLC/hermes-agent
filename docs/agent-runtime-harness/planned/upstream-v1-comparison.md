# The fork against upstream v1.0.7: stale code, double work and the merge's conflict list (2026-12-19)

Lane w1219an-hmupcmp, read-only. Owner 2026-12-19: "yes start the comparison now, i might have some files that are
really stale from a long time ago". The fork's last upstream merge was v0.23.6 (`a6d60eda2a`, 2026-12-02). Upstream
NousResearch/hermes-agent has since released v1.0.0 (12-08) through v1.0.7 (`364f658202`, 12-18): 10,751
commits, 4,120 files added, 448 deleted, 796 renamed and 6,494 changed. The fork is `origin/main` `e8172e5852`.

How it was read:
- `git diff --name-status v0.23.6 origin/main` gives the fork's footprint: 236 upstream files edited and 4,597
  fork-only files. There is no add/add clash with upstream's new files.
- `git merge-file --diff3` was run per fork-edited file, base v0.23.6, ours origin/main, theirs v1.0.7, with renames
  followed. It is a textual proxy for the real merge: 60 files conflict, 171 merge clean and 4 are deleted upstream.
- An AST import graph was built over every tracked `.py`, with lazy-door strings counted as edges.
- The doors' upstream names were checked against v1.0.7's AST.
- Every `does` line in `docs/agent-runtime-harness/reference/fork-features.yaml` was read against upstream's added
  modules and the commit subjects since v0.23.6.

Lanes: **mods3** = w1219aj-hmmods3 (harness-cli), **dom2** = w1219ak-hmdomain2 (chat-turn, discussions,
prompt-observability, providers, chats, devices, doctor), **serve2** = w1219al-hmserve2 (serve start-up),
**owners** = w1219am-hmowners (unowned files). A dash means no running lane.

## 1. Fork edits to upstream files that v1.0.7 rewrote, moved or deleted

| finding | path | evidence | date | lane | recommendation |
|---|---|---|---|---|---|
| The MCP package was rewritten. config/common/health were deleted, discovery became manager, lifecycle+loop became runtime, registration/scope/costs went into handlers+models, and `MCPRuntimeStore` replaces the module globals. The fork's 11+32+2 lines in the three deleted files (credential sources, `mcp_client_enabled` / `mcp_stdio_servers_allowed` / `mcp_server_enabled` gates, job-wake log hook) patch files that no longer exist. | `tools/mcp/config.py`, `common.py`, `health.py` (D); `transport.py` (3 conflicts), `handlers.py` (3), `oauth.py` → `tools/mcp/auth/flows.py` (1) | b0f050c201 "refactor(mcp): collapse auth (7->4) … fold osv_check and liveness"; upstream churn 2,021 / 1,505 / 1,139 lines | 2026-12-11 | - | rewrite at merge: re-seat each gate and hook on `tools/mcp/models.py` / `connection.py` / `handlers.py:727` |
| The fork's MCP importers keep a dead import that merges cleanly as text, then fails at run time | `hermes_cli/mcp_startup.py`, `tui_gateway/server.py`, `agent/tool_dispatch_helpers.py` (`tools.mcp.common`; `get_mcp_status` / `is_mcp_tool_parallel_safe` are now in `tools.mcp.manager`) | as above | 2026-12-03 | - | rewrite at merge |
| `"tools.mcp.client" in sys.modules` guard: that module is gone, so the guard is always False after the merge | `agent/turn_context.py:621` (fork +42 in the file) | `tools/mcp/client.py` deleted | 2026-12 | - | rewrite at merge (`tools.mcp.manager.has_registered_mcp_tools`) |
| Fork-only files reach gone MCP modules | `agent_runtime/mcp/admission/registration.py:98` (`common.mcp_client_enabled`), `admission/transport.py:72,211` (`discovery.register_mcp_servers` → `manager.py:547`; `loop.reconnect_mcp_server` → `runtime.py:202`), `agent_runtime/phone/spawn_stand_ins.py:237` (`tools.mcp.config._packaged_npx_entry` → `transport.py:1236`) | `up_gone_modules` scan | 2026-12 | - | rewrite at merge |
| `hermes_cli/mcp_catalog.py` (and `mcp_picker.py`, `optional-mcps/`) were deleted upstream; the fork's `mcp_config.py:691` still imports it | `hermes_cli/mcp_config.py` | a789234d31 "refactor!: delete the in-tree MCP catalog (#148223)" | 2026-12-19 | mods3 | take upstream's deletion; the fork's `agent_runtime/mcp/server_templates.py` is the one catalog |
| The file tools moved to `tools/builtin/files/` with no compatibility name left behind. The fork's read-tracking hunk (Windows path clock vs handle clock) patches a deleted file; staleness tracking is now `FileLedger` | `tools/file_tools_read_tracking.py` (D), `tools/file_tools.py` → `tools/builtin/files/tool.py` (R085), `file_tools_write_guards.py` → `guards.py` (R090, clean) | 0a6a349847 "move built-in file tools into tools/builtin/files/ (#167492)"; 1e8f3542ce "unify staleness state into pure FileLedger" | 2026-12-11 | - | rewrite at merge: re-seat `path_clock_before` in `tracking.py:287`. The rooted-target `is_blocked_device_path` hunk may now be redundant (`tool.py:216-242`); check it against PR #121645 |
| The phone path pins `tools.file_tools` / `tools.patch_parser` by name. After the merge its `import` fails inside an `except Exception`, so **the phone silently loses its file tools** | `agent_runtime/phone/file_tools.py:237,278,650,695`; `agent_runtime/chat_tools/loop_tool_lifecycles.py:64`; `chat_tools/generated_tree_teach.py`; `install_roots/namespace_config_guard.py` | as above (`patch_parser` → `tools/builtin/files/v4a.py`) | 2026-12 | - | rewrite at merge, and make a missing module raise instead of being swallowed |
| `agent/credential_pool.py` became a package. The fork's 11 hunks split three ways: 6 to `pool.py`, 1 to `providers.py`, 4 to `seeding.py`. The facade re-exports every name fork code imports | `agent/credential_pool.py` → `agent/credential_pool/pool.py` (R055, 4 conflicts) | b2e75613a6 "split entries, provider keys, live pool and seeding into a package" | 2026-12-12 | dom2 (providers seam) | rewrite at merge |
| The goals module became a package. The fork's stand-in patches the package attribute, which the code in `manager.py` no longer reads | `agent_runtime/phone/spawn_stand_ins.py:200` (`StandIn("hermes_cli.goals","run_gate")`) | 1e22223fe8 goals → `hermes_cli/goals/manager.py` | 2026-12 | - | rewrite at merge (target `hermes_cli.goals.manager`) |
| The fork pins upstream's "20 passes"; v1.0.7's default is 250 (now `session_rules.automation.DEFAULT_MAX_TURNS`) | `agent_runtime/chat_turn/engine/chat_goal.py:57`, `chat_goal_loop.py:58` | 096b8e7437 "raise the default /goal turn budget from 20 to 250" (2026-12-13) | 2026-12 | dom2 | rewrite at merge: decide whether the fork keeps 20 |
| Hosted rooms: the fork's room-history pins (+277) patch SQL that upstream moved to `persistence/`; the file also imports the deleted `gateway.hosted_rooms_legacy_import` | `gateway/hosted_rooms.py` (1 conflict) | b5a7f00a3d "remove remaining duplicate hosted-rooms raw SQL" (2026-12-10) | 2026-12 | - | rewrite at merge onto `persistence/sqlite/gateway/hosted_rooms.py` |
| `gateway.stream_events` was deleted; the fork's `base.py` still imports it | `gateway/platforms/base.py` | 5816e79b69 "remove dead stream_events" (2026-12-11) | 2026-12 | - | take upstream's deletion; drop the import |
| `.env` precedence and the per-profile secret snapshot replaced the fork's per-path `.env` memo (+93). The env-layer resolver was rewritten | `agent/secret_scope.py`, `hermes_cli/env_loader.py` | 0433f238a3, 1e6b4296b9, 126699a23e | 2026-12 | - | take upstream's, then re-seat the `secret_files` view |
| `load_config` was rebuilt around `HomeLayout` / `env_snapshot_current` | `hermes_cli/config.py` (11 conflicts, the most in any one file) | upstream churn 943 | 2026-12 | - | rewrite at merge |
| The CLI parser became a registry table (`hermes_cli/subcommands/_registry.py`). The fork's inline LSP block and `declared_command_parser` seam must move into it | `hermes_cli/main.py` (4 conflicts) | registry refactor | 2026-12 | mods3 | rewrite at merge |
| `SteerPart` dataclass replaces the steer tuples | `agent/interrupt_control.py` (5), `agent/agent_runtime_helpers.py` | 3f9bb112ff, 0811c8543d | 2026-12 | - | rewrite at merge |
| Gateway guide rows beside the fork's skill-surface arguments | `agent/prompt_builder.py` (7 conflicts) | upstream churn 138 | 2026-12 | - | rewrite at merge |
| Tool search ranking was rewritten (coverage ranking, connector rank) | `tools/deferral.py`, `tools/connectors/search.py` | 8dd0b8d93b (#170988), 3276cd5b54 (#171090) | 2026-12 | - | rewrite at merge |
| MoA preset now resolved upstream | `agent/conversation_loop.py` (4 conflicts) | 8c2ffb769b | 2026-12 | - | take upstream's resolver |
| Process completion rework (`publish_completion`) | `terminal_backends/process_registry.py` (fork +21 finish notice) | abb9d7a544, 26792e46ce | 2026-12 | - | rewrite at merge |
| Generated gateway contract | `apps/shared/src/gateway-contract.openrpc.json` (+811), `gateway-contract.generated.ts` (+119) | 0 textual conflicts; upstream 0aa5ca03ed, 71ee94d9a1, 78d70a1a1f | 2026-12-03 | - | regenerate with `scripts/gen_gateway_contracts.py`, never hand-merge |
| Smaller textual conflicts | `hermes_cli/gateway.py`, `hermes_constants.py`, `agent/auxiliary_client.py`, `agent/reasoning_effort.py`, `agent/anthropic_credentials.py`, `tui_gateway/methods_voice.py`, `terminal_backends/local.py` + `environment.py`, `tools/skills_tool.py`, `scripts/run_tests_parallel.py` | three-way merge | 2026-12 | - | resolve at merge |
| Ledger drift | `upstream-footprint-ledger.md`: 9 rows name paths v1.0.7 deleted or renamed (above); 14 rows no longer differ from base (e.g. `agent/account_usage.py`, `cron/scheduler.py`, `hermes_state.py`, `hermes_cli/profiles.py`); `tools/delegate_tool*.py` and `tools/mcp_tool*.py` exist at no ref | ledger vs `git diff v0.23.6 origin/main` (0 fork-edited files missing from it) | - | - | regenerate (`scripts/upstream_footprint.py --ledger`) now for the 14+2; the 9 at merge |

## 2. Fork features whose job v1.0.7 now does itself

### 2a. New "the fork does it twice beside upstream" groups

| finding | fork path | upstream v1.0.7 | date | lane | recommendation |
|---|---|---|---|---|---|
| Draft the user's next message after a turn. Same job, and upstream's version is cheaper: one request on the session's own model (warm prompt cache), drops a stale guess, has a `display.prompt_suggestions` switch, skips local models. The fork asks a plugin LLM with its own sqlite store | `agent_runtime/console/drafts/` (service, generation, next_message) | `agent/prompt_suggestion.py`, `gateway/session_prompt_suggestion.py`, `hermes_cli/prompt_suggestion.py`; 78d70a1a1f "suggest the next prompt as ghost text in the composer", 2637d51f55 | 2026-12-12..14 | - | rewrite at merge: keep the Console push and setting as a thin layer over `capture_after_turn` / `predict`; delete the next-prompt copy |
| Read another profile home's effective config with its secrets expanded. Same job; check that upstream binds with `hydrate_secrets=False` | `agent_runtime/providers/configuration.py::configuration_at` (plus ~42 calls in 18 files on the old readers) | `hermes_cli/config_store.py::ConfigStore.for_home(home).read(layer=EFFECTIVE, on_error=RAISE)`; f70e24f07c (#151791 Step 5) | 2026-12-11 | dom2 | rewrite at merge (one ConfigStore read); the other call sites can follow later |
| Tell a client which chats another process changed. Upstream watches SessionDB itself (trigger-written change journal, sequence per profile); the fork tails its own event log, so it sees only writes that announce themselves | `agent_runtime/serve/socket/list_changes.py::follow_list_moves` | `tui_gateway/change_notice_log.py`, `persistence/housekeeping/maintenance.py::SESSION_CHANGE_JOURNAL`; bed6fcbcee, 017e6b9d58 | 2026-12-19 | - | rewrite at merge, cross-process part only; keep the turn and question notices and the owner filter |
| Work out a profile's home path under a root | `agent_runtime/install_roots/namespace_layout.py::Layout.home` | `hermes_cli/home_layout.py::HomeLayout.for_profile`; 08675950d9 (#151791 Step 10) | 2026-12-19 | - | rewrite at merge (tiny); the namespace rules stay the fork's |
| Show a busy chat's waiting messages (`/queue-status`) | `agent_runtime/messaging/upstream_gateway/gateway_queue_status.py` | `/queue list` in `hermes_cli/commands.py` (already in v0.23.6) | 2026-12-12 | - | take upstream's; delete the fork verb |
| Per-chat send queue: upstream's queue gained "Stop pauses the queue" and "waiting prompts go together at turn end"; the fork's queue has neither | `agent_runtime/chat_turn/engine/chat_root_send_queue.py` | `gateway/session_queue_hold.py` (26f5606838), `session_queue_batch.py` (9936f2bec6) | 2026-12-19 | dom2 | keep for now; the queue-until-idle owner weighs the two rules |
| Headers and first-chunk timing | `agent_runtime/observability/transport_phase_trace.py` | `agent/stream_diag.py` (4c50a4d5e9) | 2026-12-12 | - | keep: the fork also splits TLS and upload time and feeds Eternia's turn marks |
| Far side dials in, near side sends requests | `agent_runtime/peer_calls/reverse_lane/`, `devices/peer_directory.py` | `tools/user_device/`, `gateway/user_device_bridge.py` (7887037d80), `hermes_cli/machines_cmd.py` (8c3de149ed) | 2026-12-14 | dom2 (devices) | keep: upstream runs single tool calls on a device; the fork drives a whole engine and pairs by account |

Opened and dropped as different jobs, or already in v0.23.6: `agent/prompt_cache_lifecycle` vs the keep-warm
socket, `hermes_cli/goals/` (the fork already builds on GoalManager), the `tui_gateway` subagent roster,
`persistence/sqlite` additions, `agent/allowance`, `tools/connectors`, `gateway/relay`, `hermes_cli/cloud_agents`,
`agent/lsp`, `hermes_cli/observability`, `bundle_migration`.

### 2b. The `side: upstream` groups in `fork-same-jobs.yaml`

| group | at v1.0.7 | recommendation |
|---|---|---|
| scheduler-on-cron | holds (croniter is still core). Kanban gained scheduled parks (c7ec353126) and a goal-mode loop (`hermes_cli/goals/kanban_loop.py`) | keep; tell the owner the board-on-kanban question now meets a kanban with scheduled tasks |
| git-on-upstream | holds (`utils/git.py` unchanged) | keep |
| speech-engines | holds (new cloud live engines, nothing onnx-only and GPL-free) | keep |
| mcp-templates | **changed**: its `keeps` path `hermes_cli/mcp_catalog.py` is deleted in v1.0.7 (a789234d31) | at merge: point `keeps` at `agent_runtime/mcp/server_templates.py` alone (`--check` goes red otherwise) |
| skill-search | holds | keep |

## 3. Stale fork files

Runtime code (`agent_runtime/`, `hermes_cli/`, `plugins/`, `tools/`) has **no unreached file**: all 1,749 fork-only
non-test `.py` files reach a root once lazy-door strings count. No fork-only `.py` was last touched before
2026-10-15. The staleness is in root leftovers, one-shot scripts, and legacy readers inside live files.

| finding | path | evidence | date | lane | recommendation |
|---|---|---|---|---|---|
| A tracked task-state dump: titles "T", June 2026 timestamps, nothing reads it | `htasks_open.json` | named only in docs | added 2026-09-15, last 10-15 | - | delete |
| A tracked Flutter Windows build log at the repo root | `.launcher_run.log` | no reader | 2026-09-15 | - | delete |
| Frozen QA logs from June and November; the live folder is `qa-artifacts/` | `qa_artifacts/` (5 tracked files) | only `scripts/backend_postgres_proof.py` writes there | 06-14 (contents), last 11-20 | - | delete; point the script at `qa-artifacts/` |
| An untracked log folder, not gitignored | `_lane_logs/` | shows as `??` | - | - | gitignore |
| One-shot or retired scripts that no code, CI or shell calls | `scripts/migrate_codex_scope_ids.py` (June ID migration), `legacy_route_census.py`, `remap_cited_shas.py`, `classify_reds_on_tag.py` (retired by "reds on main are not rows"), `check_carried_prs.py`, `worker_protocol.py`, `diff_run_records.py` | 0 code importers; 0–1 test importers | 09-15..11-21 (most last touched 10-16..10-27) | - | delete with their tests |
| Census scripts: each is only the other's importer | `scripts/refactor_census.py`, `refactor_reach_census.py`, `code_health/fork_lines.py` + `fork_scope.py`, `god_file_fences.py`, `fork_upstream_copies.py` | 0 code importers / 1–3 tests | 09-21..12-19 | - | keep while the god-file programme runs; delete when it ends |
| Legacy mission chat-turn monolith: a one-time split migration and the pre-journal state vocabulary | `agent_runtime/chat_turn/engine/mission_chat_turns/storage.py:6,44-62,165-216`, `states.py:50-64,198,308-321,350`, `rekey/realm_rekey.py:142,155` | "no migrations for legacy data" ruling | 2026-09-15 | dom2 | delete |
| Legacy persona-instance id fold (`personainst_operator_<hash>`, "phase 1: the legacy-id fold", legacy-role prune) | `agent_runtime/agents/identity/persona_instance_identity.py` (18 hits), `persona_assignments/identity.py:89-156`, `persona_assignments/store.py:134,151,560`, `chats/sessions/chat_heads.py:64,183` | same ruling | 09-15..12-11 | dom2 (chat_heads) / - | delete |
| Legacy context-store alias and glob fallback ("READ then retire") | `agent_runtime/prompt_observability/context_store.py:63-75,326-405,561-589,639-673` | same ruling | 2026-09-15 | dom2 | delete |
| Old-build readers | `workspace_chat_fold.py:12-17` (`_migrate_project_names`), `realm_rekey.py:257-260,429` (older-build team_baselines), `dispatch_store/db.py:107-108,229` (column migration), `workspace_slot_recipe_store.py:10,98-100` (legacy edited_at/by) | "no old-build support" ruling | 11-05..12-19 | - | delete |
| Plaintext-secret migration from an older bundled install | `hermes_cli/fork_install/desktop_secure_store.py:22,133-187` | same ruling | 09-28..10-19 | mods3 | delete |
| `hermes harness migrate` verb and its verify check | `hermes_cli/harness_parts/parser/machine.py:396-400,452`, `runtime_commands._cmd_migrate`, `verify_commands.py:53-61` | runtime migrations are retired (`start_time_setup.py` says so) | 09-15..09-24 | mods3 | delete |
| Snapshot-frame remnants: the frame was deleted (hmframe1); docstrings still describe it, and `FRAME_RECENT_CHATS = 10` is still used | `persona_chat_history/summary.py:49,329`, `vocabulary.py:392-397`, `chats/__init__.py:160`, `roster.py:3`, `listing.py:4`, `board/summary.py:4`, `operator_channels/listing.py:3`, `mission_chat_turns/records.py:716`, `turn_commit/stream.py:1`, `console/hud/__init__.py:53` | hmframe1 slices 1–3 | 09-15..12-11 | dom2 (chats, chat-turn) | rewrite the words; rename the constant |
| Desk-only paths in office code (office itself is live and sorted good) | `agent_runtime/office/models.py` (22 desk hits), `layout_policy.py:81-87` (`DESK_LANE_OFFSET`), `realms/sync/office_sync.py` (17), `persona_instance_sync/pull.py` (14), `flow_graph_sync.py` (13), `doctor/census.py` (28) | "desks are a skeleton" ruling | 09-15..12-18 | dom2 (doctor) / - | delete the desk-only paths; each must be read in place first, since some desk words name live office layout |
| Envelope "legacy" reason tables | `chat_tools/terminal_envelope/classes.py:4,39-169` | a live reason map, not a compatibility reader | 09-15..12-11 | - | keep; rename the word at the next touch |

Not stale: `hermes_constants_scratch*.py` are upstream files. The flat-file skills path is a live format.
`fork-feature-sort.yaml` holds no dead or legacy entry, so everything above is new input for the sort.

## 4. Upstream doors (`agent_runtime/upstream_doors/`)

| door | names | at v1.0.7 | recommendation |
|---|---|---|---|
| `mcp_client.py` | 7 | **all gone or moved**: `_MCP_AVAILABLE` → `tools/mcp/connection.py:1405`; `_servers` / `_lock` → `get_runtime_store().servers` (`models.py:30`), no lock; `_key_name`, `_resolve_server_key` → `models.py:297,311`; `_wait_for_server_session_ready` → `runtime.py:244`; `_register_server_tools` → `handlers.py:1368` | rewrite at merge |
| `tool_guards.py` | 11 | `tool_search_catalog._bm25_score` gone (ranking rewritten without BM25: 4b85a66100, 8dd0b8d93b); `_corpus_stats` now returns `Counter[str]`, so the door's `corpus_stats` shape breaks | rewrite at merge |
| `credentials.py` | 27 | all present. Signatures drifted: `account_usage._fetch_{anthropic,codex,openrouter}_account_usage` (+`attempt`), `anthropic_credentials._prefer_refreshable_claude_code_token` (new required 3rd argument), `_resolve_claude_code_token_from_credentials` (+`refresh`) | rewrite at merge (the required argument breaks) |
| `sessions.py`, `model_transports.py`, `skill_lookups.py` | 18 / 10 / 8 | present; keyword-only additions (`sort_positions`, `windows`, `excluded`) | keep; check the defaults at merge |
| `subagents.py`, `tui_sessions.py` | 18 / 11 | present; 5 names reached through `tui_gateway.server` that `register()` binds from `compute_host_bridge` / `session_*` modules (still bound at v1.0.7 `:1962-1981`) | keep; one live read after the merge |
| `agent_loop`, `checkpoints`, `cli_home`, `gateway_state`, `hosted_rooms`, `install_and_update`, `pet_art`, `plugins`, `sign_in`, `steering`, `transcription` | all | present | keep |

## 5. Merge risk

The v1.0.7 merge is about 60 textual conflicts in 236 fork-edited upstream files, plus 4 files upstream deleted. Most of
the risk is semantic, in code that merges clean as text and breaks at run time. In order:

1. **MCP**: 8 hunk conflicts, 4 deleted files, the `mcp_client` door fully broken, ~10 fork-only importers and a
   guard that turns silently False. The job-wake, stdio-allowlist and machine-root-token features all re-seat
   on a new package.
2. **Config and env layers**: `hermes_cli/config.py` (11), `env_loader.py`, `secret_scope.py`. Upstream now owns a home's
   layered config and secret snapshot (ConfigStore, HomeLayout). The fork's `secret_files` view and `configuration_at`
   move onto it.
3. **File tools on the phone**: the rename leaves no compatibility name, and the phone's swallowed import would drop
   its file tools without an error.
4. **Credential pool**: 4 conflicts, 11 hunks re-homed across three package modules, one door argument added.
5. **Smaller rewrites**: prompt builder (7), steer parts (5), CLI parser registry (4), conversation loop MoA (4), hosted-rooms SQL,
   tool-search ranking, the goal budget 20→250, and the regenerated gateway contract.

Fork features most in conflict: chat-tools (MCP admission, job wake, tool guards), providers (credential pool,
config reads), the phone stand-ins, harness-cli (parser, mcp_config), and console drafts (a whole upstream twin).

Rows: `FH-UP-THE-FORK-TAKES-UPSTREAM-V1-0-7` (the merge, READY), three READY cleanups and one BLOCKED rebuild-on-upstream row
in `Harness_Brain/20 — Active Initiatives/runtime-queue.md`, section "Filed on arrival — 2026-12-19 (lane
w1219an-hmupcmp: the upstream v1.0.7 comparison)".
