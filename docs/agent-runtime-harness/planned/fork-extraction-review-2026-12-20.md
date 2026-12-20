# Fork extraction and split review (hermes-agent, read-only)

Measured 2026-12-20 on `origin/main` `f4e09513b2` (after `land(w1219ba-hmpersona): create phases move up`), in a detached
worktree. Tools: `scripts/upstream_footprint.py`, `scripts/fork_feature_map.py --check`, `scripts/god_file_probe.py --check`
and `--counter code`, `tests/tooling/test_process_globals_declared.census()`, plus ast/wc counts over
`git ls-files` minus `tests/fixtures/upstream_manifest.txt` (base `364f658202`). Lane scopes read from
the coordinator's lane briefs and holding notes (not kept).

## Headline

- **Extracted: yes, nearly all of it.** Every mapped fork file (1,760 files / 348,353 lines) belongs to a feature; 0 unowned,
  0 dead, 0 copy; 2 files still "needs rewrite" (persona seat store, in flight), 2 unsorted. Every private upstream reach
  (117 imports + 36 attributes) sits inside `agent_runtime/upstream_doors/`. What is left outside features is the
  footprint in upstream files (236 files, +4,594 / -934 lines) and one wrong-place block: the serve process engine in
  `hermes_cli/harness_parts/serve/` (40 files / 9,516 lines).
- **Split well enough: no, not yet.** All size and legibility gates are at zero, but the features are too big and too
  tangled: 7 features exceed 15k lines, the three biggest doors export 627 / 469 / 437 names, W0-G6 still holds
  298 inner-cycle pairs (1,057 sites), 39 against-order edges (431 sites) and 119 sideways cycles (1,720 sites), and
  63 production module globals are outside the process-globals allowlist (the census runs in report mode, `ENFORCE = False`).
  Most of the inner cycles are in flight today; the against-order "chat-core knot" (328 of the 431 sites) and the
  feature splits are not.

## 1. Extraction

### 1a. Fork code outside `agent_runtime/`

| area | files | lines | belongs there? |
|---|---:|---:|---|
| `agent_runtime/` (reference) | 1,569 .py | 317,845 | the target |
| Fork lines in upstream files | 236 files | +4,594 / -934 | footprint; see below |
| `hermes_cli/harness_parts/` (feature `harness-cli`) | 112 .py | 21,061 | CLI verbs yes; **`serve/` subfolder (40 files / 9,516) no** |
| `hermes_cli/fork_install/` (feature `install-and-update`) | 38 | 4,354 | yes: boot/install/update entry, upstream CLI start-up |
| `hermes_cli/namespace_cmd.py` | 1 | 172 | yes (CLI entry, owned on the map) |
| `tools/{agent_chat,board,course}_tool.py` | 3 | 466 | yes: upstream discovery path (fixed home) |
| `plugins/eternia-harness`, `plugins/eternia-lens` | 3 | 589 | yes: plugin discovery path |
| `scripts/` | 113 | 29,066 | yes: gates, runners, packaging; nothing in production imports them |
| `tests/_downstream/` | 80 | 13,650 | yes: pytest plugins and harness |
| `evals/genui_first_response_ab.py` | 1 | 816 | yes (eval); not mapped |

Upstream footprint (`[up-fp] files=236 deleted_lines=934 heavy=2`, equal to `tests/fixtures/upstream_footprint.json`,
measured 2026-12-19, so flat). By area (files / added+deleted): agent 51 / 1,105; apps 2 / 930 (generated contract
`gateway-contract.openrpc.json` +811, `.generated.ts` +119); hermes_cli 54 / 725; tests 17 / 675; tui_gateway 30 / 627;
tools 22 / 412; gateway 11 / 250; scripts 7 / 206; root 7 / 189; pm 9 / 105. Ledger dispositions (235 rows): 87 upstream
(PR-bound), 86 hook, 60 carry, 2 carry-permanent. Heaviest code edits: `agent/checkpoints/manager.py` +158/-164 (heavy),
`gateway/hosted_room_discussion.py` +118/-55, `agent/pet/generate/atlas.py` +116/-14, `agent/prompt_builder.py` +108/-10,
`tools/skills_tool.py` +56/-66, `hermes_cli/main.py` +65/-29, `tools/registry.py` +54/-23, `tui_gateway/rpc_dispatch.py` +40/-30.
122 upstream .py files import a fork feature (door-only, `door_only=0`).

`hermes_cli/harness_parts/serve/` is not a CLI command: `session.py` ("one serve process's state and its boot order"),
`lanes.py` (pool lanes, ADMIT/EXECUTE/REPLY), `drain.py`, `drain_ops.py` (`_request_drain` 143 lines), `request_pool.py`,
`queued_turns.py`, `settle_push.py`, `operator_interrupt.py`, `reverse_lanes.py`, `in_memory.py`. It is the serve's runtime,
and its siblings sit in `agent_runtime/serve/lifecycle/`. `serve/constants.py`'s docstring still describes the argv lane as
"the per-call CLI fallback stay byte-identical", worth a legacy check.

### 1b. Unowned files under `agent_runtime/`

`fork_feature_map.py --check`: EXIT 0. Map totals: 1,760 mapped / 1,760 owned / 0 unowned; 473 calls all claimed; 176
commands all owned. **Done.**

### 1c. `fork-feature-sort.yaml` entries not "good"

- needs rewrite (2 files, 1,174 lines): `agents/identity/persona_assignments/store.py`, `.../chat_binding.py`: "a god
  class with about 40 lane functions bound on as attributes reaching its private writer, two near-duplicate stale-copy
  clock rules, a legacy task_bound decode, and instance modes as raw strings". **In flight** (w1219ba-hmpersona; slice 3
  typed InstanceKind landed 8045ff55ee, slice 4 e48b43749a).
- not sorted (2 files, 226 lines): `agent_runtime/vocabulary/operator_view.py` (204), `agent_runtime/install_roots/namespace_seed/readers.py` (22).
- dead / copy / extract / delete: 0.

But "legacy: no" for every feature is not what the code says (see 2f).

### 1d. Upstream doors

`private_upstream_imports` 117, `private_upstream_attributes` 36, all 153 under `agent_runtime/upstream_doors/` (22 files /
2,537 lines, door exports 195 names). `harness_imports` 0, `undeclared` 0. **Done.** The FH-UP-* rows (upstream PRs to
make the names public) are DEFERRED.

## 2. Split

### 2a. Biggest files and functions

W0-G1: 0 files over the 800-code-line ceiling (`raw-over=8`, not bound). 35 fork files at 500-800 code lines, 21 of them in
`agent_runtime/`. Top 25 by code lines:

| code | file | longest function |
|---:|---|---|
| 784 | tests/_downstream/conftest_plugin.py | pytest_configure 127 |
| 770 | scripts/doc_cite_adjacency.py | run 133 |
| 766 | scripts/god_file_probe.py | layer_census 36 |
| 753 | tests/_downstream/id_markers/fork_marks.py | (data, ~180 fork marks) |
| 742 | scripts/bundle_profile_closure.py | closure 69 |
| 720 | scripts/run_tests_bundled.py | main 98 |
| 682 | scripts/run_tests_bundled_cache.py | decide 48 |
| 664 | evals/genui_first_response_ab.py | report 49 |
| 653 | agent_runtime/chat_turn/__init__.py | (door: 627-name lazy table) |
| 588 | tests/_downstream/id_markers/upstream_reds.py | (data) |
| 587 | scripts/bundle_profile_gate.py | gate 62 |
| 587 | agent_runtime/chat_turn/engine/turn_pipeline/chat_turn_commit/admit.py | _read_prior_attempt 76 |
| 574 | scripts/work_row.py | _apply_close 40 |
| 573 | scripts/fork_feature_map.py | draw 49 |
| 567 | agent_runtime/board/flow_graph.py | parse_flow_graph_doc 72 |
| 562 | agent_runtime/prompt_observability/mission_chat.py | _persona_layers 58 |
| 561 | agent_runtime/lens/trigger.py | LensForge._forge 78 |
| 552 | agent_runtime/work/boards/work_store/engine.py | start_work_engine 36 |
| 549 | agent_runtime/chats/sessions/persona_chat_session.py | _chat_effective_model_payload 92 |
| 542 | scripts/upstream_retirement_scan.py | main 23 |
| 542 | agent_runtime/prompt_observability/context_store.py | _backfill_derived_fields 82 |
| 542 | agent_runtime/chats/sessions/open_chat.py | _bind_saved_chat 81 |
| 541 | agent_runtime/phone/file_tools.py | _apply_v4a 50 |
| 522 | agent_runtime/running_work/running/lanes_process.py | _collect_cron 69 |
| 517 | agent_runtime/realms/sync/flow_graph_sync.py | apply_flow_graph_pull 105 |

Also 500-517: realms/sync/realm_sync/publish.py, chats/sessions/persona_chat_history/summary.py, chats/history/checkpoint_reviewed_restore.py,
chat_turn/engine/chat_turn.py, tests/_downstream/live_guard_classify.py, agents/characters/verbs/payload_contract.py,
work/boards/batch/dispatcher.py, providers/sdk_free/client.py, providers/local_llama/manager.py, agents/__init__.py (door).

Biggest functions (raw lines; the W0-G7 ceiling is 150 lines / depth 4 and its baseline is empty): `harness_parts/doctor_commands._cmd_doctor` 150,
`devices/gateway_peers/ceremony.redeem_peer_code` 147, `chats/sessions/persona_chat_history/history_rows._history_row` 147,
`serve/authorization/decision.authorize_call` 144, `devices/peer_directory.read_chat_lane_tail` 144,
`chat_turn/engine/mission_chat_turn_context.build_mission_chat_turn_context` 144, `chat_turn/engine/mission_chat_prompts.mission_chat_operative_rules` 144,
`harness_parts/serve/drain_ops._request_drain` 143, `serve_rpc/office_surface_writes._runtime_office_resolve_conflict` 143,
`chat_turn/engine/turn_pipeline/chat_turn_commit/context._build_context` 143, `serve_rpc/registry.manifest` 142,
`chat_tools/tool_visibility.resolve_tool_visibility` 141. 84 fork functions are at 100+ lines and 198 at 80+, so the
150-line floor holds a cluster just under it.

### 2b. Feature sizes (production .py; raw / code lines; door `__all__` size)

| feature | files | raw | code | door names | parts |
|---|---:|---:|---:|---:|---|
| chat-turn | 178 | 38,772 | 29,002 | 627 | engine 156 files / 33,592 (95 flat modules / 19,667 + turn_pipeline 23 / 6,778, profile_runner 16 / 3,784, mission_chat_turns 8 / 2,406, gateway 14 / 957), warmup 10 / 2,516, record |
| agents | 180 | 35,938 | 27,549 | 469 | identity 64 / 12,901, characters 47 / 10,696, create 31 / 6,697, profiles 17 / 3,005, subagents 18 / 1,834 |
| chats | 133 | 28,504 | 22,257 | 437 | sessions 81 / 18,605, console 14 / 3,512, live_log 18 / 2,622, history 14 / 2,194, workspace_shared 4 / 1,027 |
| serve | 130 | 24,765 | 18,434 | 173 | rpc/serve_rpc 80 / 16,363, socket 20 / 4,847, authorization 8 / 1,142, lifecycle |
| harness-cli (`harness_parts/`) | 112 | 21,061 | | (lazy) | serve 40 / 9,516, parser 11 / 2,505, persona 13 / 2,154 |
| realms | 78 | 19,895 | 15,006 | 206 | sync 47 / 13,979 |
| running-work | 75 | 18,187 | 13,979 | 220 | dispatch 38 / 9,835, running 36 / 8,094 |
| work | 81 | 15,797 | 12,353 | 250 | boards 76 / 14,743, course 3 / 673 |
| providers | 83 | 14,569 | 11,479 | 162 | local_llama 8 / 1,920, sdk_free 6 / 1,804 |
| chat-tools | 61 | 12,746 | 9,718 | 173 | terminal_envelope 6 / 1,503 |
| lens | 60 | 11,572 | 8,882 | 84 | |
| devices | 52 | 11,287 | 8,443 | 162 | gateway_peers 7 / 2,404 |
| install-roots | 54 | 8,821 | 6,786 | 260 | |
| vocabulary | 46 | 7,476 | 5,164 | 357 | |
| store | 35 | 7,008 | 5,198 | 183 | |

Remaining 17 features are 203-5,423 lines each (prompt-observability 5,423, skills 5,187, discussions 4,794, realm-kit 4,749,
office 4,134, peer-calls 3,807, mcp 3,803, observability 3,762, board 2,937, messaging 2,850, console 2,605, upstream-doors
2,503, speech 2,285, phone 1,757, doctor 1,397, launcher-supervision 1,358, plugin-doors 203).

Over 60 files or 15k lines: chat-turn, agents, chats, serve, harness-cli, realms, running-work, work, providers, chat-tools,
lens. Ones that hold more than one job, from their door docstrings and `does` lines:

- **agents** does three jobs: who an agent is (identity + profiles, ~16k), creating, copying, retiring and seeding agents
  (create + `agent_create_phases.py`, ~7k), and drawing its character and pets (characters: charsheet pipeline,
  draftsman, thumbs, pets; 10.7k). The earlier scan's split (identity/records below, lifecycle above) plus characters as
  its own feature.
- **chat-turn** holds one job, but its one engine folder has 95 flat modules in visible families: `mission_chat_*` 21
  (turn context, prompts, phases, workdir), `operator_*` 18 (operator/gateway turn), `chat_*` 17 (frames, goal, sends,
  queue), `turn_*` 11. The door exports 627 names.
- **chats**: saved sessions and history (records) next to the operator console and live log (views). It sits on both
  sides of chat-turn: chat-turn imports chats at 160 sites, and chats imports chat-turn at 126 sites against the order.
- **running-work**: its `does` line names two jobs (dispatch and delivery; what is running now). Its two parts are evenly
  sized and separate.
- **work**: todo boards plus "an agent authoring a git course" (course/, 3 files / 673 lines).
- **serve**: `serve_rpc` is wiring (80 files / 16,363 lines) with 44 method functions of 40+ lines, so logic sits in
  the wiring. Examples: `office_surface_writes._runtime_office_resolve_conflict` 143, `level._runtime_level_set` 113,
  `office_actor_writes._runtime_office_remove` 106 and `_runtime_office_upsert` 105, `map._runtime_map_set` 99. Row
  `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` is DEFERRED.

### 2c. W0-G6 arms on main (`god_file_probe.py --check`: all arms 0 NEW / 0 GREW / 0 STALE, EXIT 0)

| arm | entries | sites |
|---|---:|---:|
| inner_cycles | 298 pairs | 1,057 (it was 444 / 1,868 when hmtanglecheck landed 1597412b4e) |
| against_order | 39 edges | 431 |
| sideways_cycles | 119 edges | 1,720 |
| domain_upward | 0 | |
| door_only | 0 | |
| private_upstream_imports / attributes | 117 / 36 | |

Inner cycles by feature (pairs / sites): work 84 / 355 (boards 77 pairs), agents 59 / 293 (identity 33,
persona_assignments 8), chat_turn 39 / 92 (engine 37), lens 31 / 50, workspaces 27 / 52 (slots 27), serve 25 / 29
(serve_rpc 25), chats 14 / 25, realms 9 / 131, harness_parts 8 / 26, running_work 2 / 4. **All of these are in flight**:
work, workspaces/slots and realms in w1220m-hmrealms2; chat_turn, lens, chats, serve_rpc, running_work, harness_parts
(item 6) in w1220j-hmcuts; agents/identity in w1219ba-hmpersona. The rest of agents waits on the agents split.

against_order (431 sites):
- **chat-core knot, 328 sites, nobody on it:** chats|chat-turn 126, agents|chats 59, agents|chat-turn 35,
  chat-turn|running-work 26, chat-tools|agents 24, chats|running-work 20, chats|work 12, chat-tools|chat-turn 10,
  chat-turn|work 5, chat-tools|chats 4, then 1-2 each. The "chat-core knot lane" is planned after hmcuts and hmpersona.
  `RT-PKG-CHATS-CHAT-TURN-AND-WORKSPACES-READ-WORKS-RECEIPTS-AND-REFUSALS-FROM-BELOW-IT` is DEFERRED.
- devices group, 45 sites, **in flight** (w1220k-hmdevices): agents|devices 11, chats|devices 6, devices|chat-turn 6,
  devices|running-work 6, providers|agents 6, mcp|agents 6, devices|messaging 2, providers|devices 1, workspaces|devices 1.
- workspaces, skills, board and office reaching up, 45 sites: skills|realms 7, office|agents 5, workspaces|realms 5,
  workspaces|work 5, workspaces|{agents,board,chats,running-work} 4 each, board|agents 2, skills|agents 2,
  workspaces|chat-turn 2, board|realms 1. No brief names these edges; hmrealms2 covers only the inner cycles.
- other, 13 sites: agents|realms 7, providers|chat-turn 5, mcp|chat-tools 1.

Biggest sideways cycles: chat-turn|chats 160, chats|chat-turn 126, chats|agents 117, chat-turn|agents 65, realms|agents 64,
running-work|chat-turn 64, agents|chats 59, work|workspaces 56, realms|workspaces 43. Map: 309 feature edges carry 6,683 links.

### 2d. Process globals

- `tests/fixtures/process_globals_allowlist.json`: 9 rows. 5 still say "seeded 2026-10-16 ... reason owed":
  `running_work/dispatch/dispatch_delivery/drain.py|_drain_thread`, `running_work/dispatch/agent_chat_dispatch/cancel_watch.py|_thread`,
  `providers/local_llama/binding.py|_bindings`, `providers/model_admission.py|_admission`, `serve/rpc/serve_rpc/registry.py|_METHODS`
  and `|_METHOD_TIERS`. The 3 `fork_install/boot_clock.py` rows are reasoned "write-once, recorded at start-up" (DECISION
  pending). Three READY rows for them have no claim: `RT-PKG-THE-PROVIDERS-KEEP-THEIR-BINDINGS-ADMISSION-AND-WARNINGS-WITH-AN-OWNER`,
  `RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` and `RT-PKG-THE-SERVE-RPC-REGISTRY-IS-OWNED-NOT-A-MODULE-DICT`
  (released by w1220e-hmglobals).
- **The census gate is not enforcing:** `tests/tooling/test_process_globals_declared.py:41 ENFORCE = False`. Live census:
  111 undeclared, **102 outside the allowlist**, 0 stale. 63 of those 102 are production code (agents 8, install_roots 7,
  chat_tools 6, chat_turn 6, serve 6, chats 5, workspaces 4, lens 3, store 3, realms 2, running_work 2, and one each in
  messaging, office, peer_calls, phone, skills, vocabulary, work, plus harness_parts 2 and fork_install 2). The other 17
  are in scripts and 22 in tests/_downstream. Examples: `chat_turn/engine/operator_gateway_session.py|_actors,_peers`,
  `chats/sessions/session_controls.py|_dispatch_leads,_dispatched_turns`, `chat_tools/long_tool_calls.py|_calls,_rows`,
  `serve/socket/serve_socket/admit.py|_connection_count`, `install_roots/install_switches.py|_install_switches,_overlays`,
  `realms/rekey/realm_rekey_triggers.py|_SERVE_HOME`, `harness_parts/start_time_setup.py|_MIGRATED`,
  `harness_parts/serve/in_memory.py|_SERVING_NAMESPACE`. The census over-counts: listener lists (`*/changes.py|_LISTENERS`)
  and method-param tables are in it. Full list: `(a scratch simulator, not kept)` (temporary), reproducible with `census()`.
- 62 more globals are declared with `register_process_state` (process-wide, but resettable).
- The chat_tools globals went to w1220c-hmauthz with the hmglobals handoff, so those 6 are **in flight**.

### 2e. Duplicate bodies, ladder routing, legibility

`duplicate_bodies_grandfathered.json`: 0 body groups, 0 name groups. `ladder_routing_grandfathered.json`: 0 sites.
`legibility_grandfathered.json`: 0 functions over max_lines 150 / max_depth 4. The gates are clean. The thresholds are
loose (see 2a). Same-job map (`fork-same-jobs.yaml`, 106 groups): about 50 still list a losing side inside Hermes
(about 34 "twice", 20 "overlap", 3 "legacy"). This is my parse; groups whose `rec:` spans several lines may be
miscounted. 13 of them were found by w1219au-hmsplit and wait on the "fixes after everything is split" ruling.
`fork_upstream_copies`: 1 real copy (baseline 1).

### 2f. Legacy the sort does not show

The map says "legacy: no" for every feature, but these are in the code:
- `lens/store_owner.py:80 migrate_episode_chat_owners` (same-jobs group `lens-episode-owner-migration`): kept because
  deleting it would let old episode chats read as untagged.
- `chat_turn/engine/repo_context.py:221 legacy_harness_worktree_base_dir` ("pre-short-root fallback used by older Harness
  releases"; group `orphan-worktree-janitor`).
- `chat_tools/terminal_envelope/classes.py:67 LEGACY_REASON_BY_CLASS` and `receipts.record_legacy_block`.
- `chats/sessions/instance_history.py:81 legacy_route_id` parameter.
- same-jobs group `child-returned-event`: "Delete once Eternia is confirmed not to tail child.returned".
- `harness_parts/serve/constants.py` docstring: the argv lane kept for "the per-call CLI fallback".

342 lines in 148 fork production files mention legacy, compat or migrate. Only the items above were read.

## 3. Verdicts

| area | verdict | in flight | next cut nobody is on |
|---|---|---|---|
| 1a upstream footprint | nearly done | - | retire the 60 `carry` rows, starting with the 934 deleted lines (checkpoints/manager.py -164, skills_tool.py -66, hosted_room_discussion.py -55); M |
| 1a harness_parts | needs work | harness_parts inner cycles (hmcuts) | move the `serve/` engine (40 files / 9.5k) into `agent_runtime/serve/` (lifecycle) or a serve-process feature, leaving `hermes harness serve` as an entry; L, move-only |
| 1a fork_install, scripts, tests/_downstream, tools, plugins | done (belong outside) | hmglobals did plugin state | scripts and _downstream hold 39 census globals; S-M, tooling only |
| 1b unowned | done | - | - |
| 1c sort | nearly done | persona store and chat_binding (hmpersona) | sort `vocabulary/operator_view.py` and `install_roots/namespace_seed/readers.py`; S |
| 1d upstream doors | done | - | FH-UP-* upstream PRs (owner opens them) |
| 2a file size | done at gate level | - | 21 agent_runtime files at 500-800; split as their features move |
| 2b feature size and jobs | **needs work** | - | the splits below |
| 2c inner_cycles | in flight | hmrealms2, hmcuts, hmpersona | agents beyond identity, after the split |
| 2c against_order | **needs work** | devices group (45, hmdevices) | chat-core knot 328 sites; workspaces/skills/board/office up 45; agents|realms and providers|chat-turn 13 |
| 2d process globals | **needs work** | chat_tools (hmauthz) | 3 unclaimed READY rows plus 57 other undeclared production globals; then flip `ENFORCE` |
| 2e dup / ladder / legibility | done at gate level | - | about 50 same-job leftovers; loose legibility thresholds |
| 2f legacy | needs work | - | 5-6 legacy paths listed in 2f; S each, lens needs an owner call |

### Top remaining cuts nobody is on (rough size)

1. **Chat-core knot**: 328 against-order sites (chats→chat-turn 126, agents→chats 59, agents→chat-turn 35,
   chat-turn→running-work 26, chat-tools→agents 24, chats→running-work 20, chats→work 12). It likely needs chats split
   into chat records below chat-turn and chat views (console, live log) above it. XL; one lane, after hmcuts and hmpersona.
2. **Split agents into three features**: agent records (identity + profiles, about 81 files / 16k), agent lifecycle
   (create, agent_create_phases, seeds, maybe subagents; about 50 files / 8.5k) and characters (charsheet and pets,
   47 files / 10.7k). L; waits on hmpersona. Clears the 59 agents inner pairs.
3. **Split chat-turn's engine** (95 flat modules / 19.7k; door 627 names) into parts with their own doors: turn context
   and prompts (`mission_chat_*`, 21 modules), operator/gateway turn (`operator_*` 18 + `gateway/`), chat frames and sends
   (`chat_*` 17); then trim the door. L, mostly moves; after hmcuts.
4. **Move the serve engine out of `hermes_cli/harness_parts/serve/`** (40 files / 9.5k) into the serve feature. L, move-only.
5. **Thin the RPC methods**: 44 serve_rpc functions of 40+ lines move into their features (office writes, level, map,
   prefab, peer, media). Row `RT-PKG-RPC-METHODS-ONLY-...` DEFERRED. M (about 23 methods hold more than 25 lines of logic).
6. **Process globals**: claim the 3 READY rows (providers bindings/admission, running-work threads, serve_rpc registry),
   give the 57 non-chat_tools undeclared production globals an owner or a declaration, then set `ENFORCE = True`. M-L.
7. **Workspaces/skills/board/office reaching up**: 45 sites (skills→realms 7, office→agents 5, workspaces→{realms,work,
   agents,board,chats,running-work} 26). M.
8. **Split running-work** into dispatch (38 files / 9.8k) and running now (36 / 8.1k); and move `work/course` (673 lines)
   out of work. M, moves.
9. **Same-job leftovers**: about 50 groups (about 34 fork-twice, for example agent-working-verdict, chat-model-override-builder,
   first-turn-request-fields, skill-package-walk, refusing-param-readers; about 16 upstream-twice or overlap, for example
   raw-config-yaml-read, lenient-json-object-read, compression-lineage-delete, path-on-user-path at about 430 lines).
   M total, mostly S each; 13 wait on the fixes-after ruling.
10. **Legacy paths** in 2f (worktree legacy base, terminal-envelope legacy reasons, `legacy_route_id`, child.returned,
    argv CLI fallback); and correct the sort's "legacy: no". S-M.

Also: about 4.6k fork lines in upstream files. 60 `carry` rows have no retirement path; the openrpc and generated
contracts (930 lines) are generated, so they are cheap to carry.

## Owner decisions needed

- **Feature order and splits**: splitting chats (records below chat-turn, views above), agents (three features) and
  running-work changes the `order:` list in `fork-features.yaml`. The runbook calls reordering a ruling.
- **Process-globals census**: flip `ENFORCE` to True once the population is owned? Do the 62 `register_process_state`
  globals count as acceptable state? Should listener lists and frozen tables be left out of the census? Also the
  boot_clock DECISION.
- **Lens episode owner migration**: the no-legacy rule says delete it; its same-jobs note says deleting it exposes old
  episode transcripts to every scoped account.
- **Legibility thresholds**: 150 lines / depth 4 leaves 84 functions at 100+ lines. Lowering the threshold is a gate change,
  so it needs your ask.
- **Argv serve lane**: is the per-call CLI fallback the serve still carries (`harness_parts/serve/constants.py`) a retired
  way that should stop working?
