# Breakup plan: the big fork features (hermes-agent, read-only scope)

> Superseded where they differ by the queue rows of `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` and the feature map (`docs/agent-runtime-harness/reference/fork-features.yaml`): work-runs, chat-actions and local-models are no longer features, tests are trimmed inside the landing that touches them, the 15k ceiling is dropped, and the whole deletes of `plan-sweep-2026-12-20.md` remove features before they move (note added 2026-12-20 by lane w1220zp-hmqueuefix).

Measured 2026-12-20 on `origin/main` `b10779d7cc` (after hmcuts serve_rpc `0bbc6c8bad`, hmrealms2 slots `85b3768c5d`,
hmdevices slices 1-2 `5837759e6c`, hmreds `c2fd132ebb`), in a detached worktree. Reads first:
`docs/agent-runtime-harness/planned/fork-extraction-review-2026-12-20.md` and `docs/agent-runtime-harness/reference/fork-extraction-runbook.md`.

The arms today (`tests/fixtures/import_layers_grandfathered.json`, live census equal): **against_order 33 pairs / 400
sites, sideways_cycles 108 / 1,673, inner_cycles 194 / 773, domain_upward 0**. The chat-core knot is 323 of the 400
(chats|chat-turn 126, agents|chats 59, agents|chat-turn 35, chat-turn|running-work 26, chat-tools|agents 24,
chats|running-work 20, chats|work 12, chat-tools|chat-turn 10, ...).

## Method (scripts, all in `(a scratch simulator, not kept)`)

- `breakup_sim.py <root> <scenario>...`: reads the map's homes, walks imports exactly as W0-G6 does (module-level and
  function-body, `TYPE_CHECKING` out), **resolves every door import to the module owning the name** (so an import of
  `agent_runtime.chat_turn` for a name that moves lands on the new feature, as it will after repointing), reassigns files
  to new features by path prefix, places each new feature in the `order:` list at its cheapest position within its
  layer band (existing features keep their relative order), and prints all four arms before and after, the
  pairs left, the importer sites that cross a new door, and each old door's names by new owner. Paths are not moved,
  so the inner arm is an approximation (only edges that become cross-feature drop out).
- `breakup_opt.py`: file-level local search for a split (which files minimise against-order sites); used to choose
  which `agents/identity` files go up into lifecycle.
- `order_eval.py`: against-order total for hand-written orders. `edge_targets.py <root> <from> <to>`: an edge's sites
  by owning target module and names (door imports resolved). `door_usage.py <root> <door> <home> [--list]`: who uses
  each door name. `test_repoints.py`: test import lines that must follow a moved name. `engine_parts.py`: chat-turn
  engine part graph and its cheapest part order (exact, permutations).
- Outputs kept: `combo_all.txt` (all splits together).

## Headline

All five splits together (items 1, 2, 4 plus the two carve-outs the code asked for, under the order below):

| arm | today | after | note |
|---|---:|---:|---|
| against_order | 33 / 400 | 53 / **232** | chat-core knot 323 -> ~150 |
| inner_cycles | 194 / 773 | 163 / **587** | all of the drop is the agents split |
| domain_upward | 0 | 0 | serve engine as its own L5 feature keeps it 0 (item 5) |
| sideways_cycles | 108 / 1,673 | 178 / **~2,440** | **rises**: the L2 knot stays one strongly connected group, so edges that were inside one feature become same-layer cycle edges. Needs a ruling (decisions, 2). |

Two findings change the shape the review guessed:

1. **chats -> chat-turn is not a views problem; it is turn records living in chat-turn.** The 126 sites (39 chats
   files) resolve to 33 chat-turn modules, and 100+ of them are turn records and words: `mission_chat_turns/states.py`
   19 (INFLIGHT/SETTLING/TERMINAL_TURN_STATES), `mission_chat_outcome.py` 16 (`ChatErrorKind`), `mission_chat_turns/reads.py`
   14, `clarify_waiting.py` 7, `record/turn_visibility.py` 7, `chat_turn_reservations.py` 5 (receipts), `reply_cut_off`,
   `journal_metadata`, `tool_call_outcome`, `run_budget`/`turn_budget` keys. Splitting views (console, live_log) off chats
   alone removes only 43 of the 126. Carving a **turn-records** feature out of chat-turn, below chats, removes 106.
2. **chat-turn -> running-work 26 is dispatch policy, not dispatch.** 15 of the 26 are `relay_policy.py` 7,
   `dispatch_session_policy.py` 5, `target_policy.py` 3: rules chat-turn consults. Dispatch itself imports chat-turn
   to run turns (36 sites), the right direction. A small **dispatch-policy** feature below chat-turn fixes it.

## Proposed feature order (new features in **bold**, ids kept for the side that keeps the folder and door)

`upstream-doors vocabulary install-roots store observability chat-media` **`characters`** `realm-kit office workspaces
board mcp skills agents chat-tools providers` **`turn-records dispatch-policy`** `chats devices console speech chat-turn`
**`chat-views agent-lifecycle dispatch`** `running-work discussions launcher-supervision lens work` **`course`**
`messaging phone realms doctor prompt-observability serve public-access peer-calls install-and-update`
**`serve-process`** `plugin-doors harness-cli test-quality`

(`order_eval.py`: 232 sites; the greedy placement put turn-records/dispatch-policy at the bottom of L2 for 235.)
Keeping `agents`, `chats`, `chat-turn`, `running-work` and `work` as the ids of the side that keeps the folder means
406 of the 511 outside import sites of `agents/__init__.py`, 428 of 478 of `chats`, 266 of 429 of `chat_turn` need no
change, and the fixture keys for the unchanged pairs survive. `agents` moves one slot (below chat-tools): agents|chat-tools
12 beats chat-tools|agents 24.

## 1. agents -> agents (records), agent-lifecycle, characters

**Where things go** (scenario `agents3`; chosen with `breakup_opt.py`, then rounded to folders):

| new feature | home | files / lines | modules |
|---|---|---:|---|
| `agents` (records) | `agent_runtime/agents/` (stays) | 84 / 13.8k | `identity/` store side (`agent_store`, `roster`, `personas`, `persona_assignments/` store, `targets`, `instance_selection`, `request_actor`, ...), `profiles/` (minus 2), `subagents/` (minus 2), `create/bundled_agents/` and `create/persona_seed_defaults.py` (the seed catalog the store reads), `create/agent_create/roster.py` and `outcome.py` (words chats and chat-turn read) |
| **`agent-lifecycle`** | `agent_runtime/agent_lifecycle/` | 47 / 10.4k | `create/` (rest: agent_create flows, `agent_copy_delete`, `agent_duplicate`, `agent_profile_create`, `fresh_install_seed`, staff/place), `agent_create_phases.py`, `identity/edits/`, `identity/actions.py`, `identity/impact.py`, `identity/harness_query/`, `identity/seat_follow.py`, `identity/progress*.py`, `identity/instance_catalog.py`, `persona_assignments/chat_binding.py` + `detail.py`, `persona_templates/listing.py` + `rows.py`, `subagents/operator.py` + `return_summary.py`, `profiles/agent_file_handles.py` |
| **`characters`** | `agent_runtime/characters/` | 48 / 10.9k | `characters/` (charsheet, draftsman, thumbs, pets), `profiles/profile_avatar.py` |
| `chat-turn` | `chat_turn/engine/` | 1 | `identity/persona_runtime.py` (it "runs an agent's chat turn": imports chat-turn 15, chat-turn imports it 6) |

Door names today 470: records keep 258, lifecycle takes 87, characters 115, chat-turn 9.

**Arms (agents3 alone):** against 400 -> 346, inner 773 -> **587** (agents scope 10 pairs / 179, identity 41 / 96, create 4 / 9
mostly become cross-feature), sideways 1,673 -> 1,983. Removes agents|chats 59, agents|chat-turn 35, chat-tools|agents 24,
agents|realms 7 (partly), agents|discussions 1. Pairs that stay and need a code cut, not a move: agents|agent-lifecycle 15
(`persona_assignments/independent.py` 6, `store.py` 4, `create/bundled_agents/sort_existing.py` 4: identity calls create;
hand the placer in), agents|chat-tools 12 (`persona_assignments/summary.py` 7), agents|chats 10, characters|agents 6,
agents|providers 8 (`profiles/provider_readiness.py` 5), agents|realms 6, chat-records->lifecycle 6 (`create/agent_create/staff.py`
`reuse_or_place` called from chat open: hand-in or event).

**Importer lines:** production: 281 sites in 37 lifecycle files that today import identity modules directly must go
through the `agents` door (most are relative imports); 105 outside sites repoint from the `agents` door to
`agent_lifecycle` (65) / `characters` (34) / `chat_turn` (6). Tests: 349 door-import lines follow a moved name
(characters 180, lifecycle 130, chat-turn 39) plus 90 test imports of inner `agent_runtime.agents.*` modules and 76
dotted monkeypatch strings.

**Risks:** ContextVars move whole with their modules (one object each): `agent_create_phases._ACTIVE`,
`characters/charsheet/draft_lock._HELD`, `identity/edits/receipts._PREIMAGE`; `profiles/profile_context._PROFILE_CONTEXT_ROWS`
stays. `"module:attr"` strings: the door's lazy table (`pet_thumbnail`, `agent_settings_summary`, `request_actor`),
`tests/hermes_cli/test_charsheet_payload_flag_admission.py:89,96` (`agents.characters.charsheet.pipeline:fits_*` predicates),
`chat_turn/engine/mission_chat_outcome.py:305` refusal map key `"agent_runtime.agents.create.agent_create"`.
Package data: `pyproject.toml:834` ships `agents/create/seed_souls/*.md`, read by `create/bundled_agents/catalog.py:46`
(`Path(__file__).parent.parent / "seed_souls"`) and `create/fresh_install_seed.py:50`: the folder moves with whichever
side keeps it, and package-data follows. `bundled-phone.yaml` names agents paths 4 times. No pickled class paths found.
Eternia: no RPC name or field changes; 57 calls and 38 commands re-home in `hermes-links.json`
(`runtime.characters.*`/`runtime.character.*` -> characters, `runtime.agent.create|delete|duplicate|place|retire|edit.preview`
-> agent-lifecycle), so Eternia's `capabilities.yaml` `hermes:` (9 entries name `agent_runtime.agents`) and its copy of
`hermes_links.json` need a paired map commit (the field is a list, so an entry can name two modules).

**Size:** L (about 96 files moved, ~830 import lines). **Waits on** w1219ba-hmpersona (identity seat store, finishing;
`chat_binding.py` is its file) and hmdevices slice 3 (providers/mcp -> agents hand-in; touches the `agents` door).

## 2. chats -> chats (records) below chat-turn, chat-views above; plus turn-records out of chat-turn

| new feature | home | files / lines | modules |
|---|---|---:|---|
| `chats` (records) | `agent_runtime/chats/` | 102 / 22.4k | `sessions/`, `history/`, `workspace_shared/` |
| **`chat-views`** | `agent_runtime/chat_views/` | 32 / 6.1k | `console/` (14), `live_log/` (18) |
| **`turn-records`** | `agent_runtime/turn_records/` | 28 / 6.9k | `chat_turn/record/`, `engine/mission_chat_turns/`, `mission_chat_outcome`, `clarify_waiting`, `chat_turn_reservations`, `reply_cut_off`, `tool_call_outcome`, `run_budget`, `turn_budget`, `operator_gateway_records`, `chat_turn_redo`, `provider_refusal_verdict` |

**Arms:** chats split alone 400 -> 358; with turn-records 400 -> **305**. chats|chat-turn 126 -> chats|chat-turn 20 +
turn-records|chats 6; chats|running-work 20 -> 2 (+ chats|dispatch 1); chats|console 2 and chat-tools|chats 4 shrink.
Inner arm unchanged (chats and chat_turn inner cycles were already cut by hmcuts).
**Left for code cuts** (chats|chat-turn 20, behaviour calls, not words): `warmup/persona_chat_actor_prewarm.request_chat_actor_prewarm`
3 (the prewarm hook hmcuts left for chat-core: chat-turn registers it), `mission_chat_door.run_chat_verb` 3,
`profile_runner/workdir` 4, `operator_images` 3, `gateway/session_attachments` 2, `operator_gateway_door` 2,
`chat_root_send_queue` 2: each either moves its chats caller to chat-views (it is a view) or is handed in. turn-records|chat-turn
11 (`mission_chat_turns/journal_metadata.py` 6, `chat_turn_reservations` 2, `record/patch_diff_artifacts` 2): move the
three nouns they read down with them. chats|work 12 (`workspace_chat_export/fold/turn_end` -> board rows) are the rows
hmrealmkit already filed DEFERRED.

**Importer lines:** 141 sites in 25 views files go through the `chats` door; 50 outside sites repoint to `chat_views`;
201 sites in 44 chat-turn files go through the new `turn_records` door; 163 outside sites repoint from `chat_turn` to
`turn_records`. Tests: 69 (chat-views) + 397 (turn-records) door lines; 174 + 281 inner-module imports; 46 + 80 dotted strings.

**Risks:** ContextVars that move whole: `record/turn_outcome._FOLD`, `record/usage_ledger._LEDGER`/`_LANE`,
`operator_gateway_records._building`. Dotted strings: `chat_turn/engine/first_turn_warmup.py:80-135` is a **preload
list of module paths** (`chat_turn.record.usage_ledger`, `chats.live_log.chat_live_log`, `chat_turn.record.summary_call_usage`,
...): a stale entry only loses warmup speed, silently; `chat_tools/long_tool_calls.py:91` holds `"agent_runtime.chat_turn.engine.live_turns"`;
lazy-table strings `reply_cut_off`, `turn_audit` (`chats.live_log.chat_verbs`), `operator_turn_changes`. `plugin_doors/harness.py:64`
`"agent_runtime.chat_turn:on_post_tool_call"` (door path, stays). Eternia: 11 + 6 capability entries name
`agent_runtime.chats` / `agent_runtime.chat_turn`; the operator conversation calls move to chat-views (map commit).

**Size:** L (60 files moved, ~555 production import lines, ~470 test lines). One lane: turn-records first (it is what
makes the chats split pay), then chats views.

## 3. chat-turn engine -> parts with doors; the 627-name door

After turn-records leaves, chat-turn is 152 files / 32.5k. The engine's 95 flat modules sort into parts by family
(`engine_parts.py`, rules in the script; every file assigned):

| part | files / lines | members |
|---|---:|---|
| records -> **turn-records** (item 2) | 31 / 7.3k | above |
| context | 27 / 5.4k | `mission_chat_{prompts,turn_context,turn_plan,turn_resolvers,turn_timing,workdir,workspace_context,tail_roster,persona,skill_preload,clarify,phases,phase_hooks,actor_reuse_key}`, `prompt_guidance`, `surface_prompt_note`, `voice_call_rules`, `volatile_tail`, `prewarmed_system_prompt`, `repo_context`, `default_scope`, `run_context`, `preparation_reads`, `first_turn_warmup`, `qa_turn_overrides`, `turn_secrets`, `turn_reasoning` |
| operator | 34 / 4.2k | `operator_*` (18), `gateway/` (14), `resident_chat_agent`, `persona_turn_binding`, `chat_actor_construction_spans` |
| sends | 16 / 2.8k | `chat_frame_*`, `chat_sends`, `chat_text`, `chat_root_send_*`, `first_send_start`, `user_row_marker`, `thinking_echo`, `title_upgrade_defer`, `chat_observation_policy`, `persona_chat_events`, `message_admission`, `agent_commit_attribution` |
| live | 13 / 3.2k | `live_turns`, `mission_chat_steer`, `turn_stop`, `turn_interruption_note`, `idle_turn_keeper`, `turn_lock_wait`, `chat_turn_presence`, `turn_activity`, `turn_attendance`, `tool_heartbeat`, `chat_goal*`, `background_completion` |
| pipeline | 28 / 8.6k | `turn_pipeline/`, `chat_turn.py`, `chat_turn_settles`, `mission_chat_door`, `mission_chat_finalization`, `turn_request` |
| profile_runner, warmup | 16 / 3.8k, 10 / 2.5k | as today |

Part graph: ~390 cross-part sites; the exact cheapest part order is **records < profile_runner < context < sends < live <
operator < pipeline < warmup** with **25 sites against it**: sends->pipeline 7 (`chat_root_send_runner`, `first_send_start`,
`persona_chat_events`: they run turns, so they belong in pipeline), profile_runner->operator 5 (`runner.py`), live->operator
3 (`mission_chat_steer`, `turn_stop`), sends->live 2, and 8 single sites. Cut those 25 first (moving the three send
runners into pipeline removes 8), then `git mv` each family into `chat_turn/<part>/` behind its own `__init__.py`.
Done in the other order, every part pair with a back edge becomes one inner cycle counting all its sites (pipeline<->sends
alone would count 47). Today's `chat_turn/engine` inner arm is 37 pairs / 73 sites (plus `chat_turn` 2 / 19); the residual
after the move is the old pairs whose two modules land in one part.

**Shrinking the door:** `door_usage.py`: of 627 names, **336 are used by no production code outside chat-turn**: 270
only by tests, 66 by nobody (e.g. `BUSY_RETRY_AFTER_MS`, `CHAT_TURN_RESERVATIONS_DIRNAME`, `MissionChatTurnPlan`,
`RetryAdvice`, `STATE_ALLOCATING`, `REPLY_RECOVERABLE_TURN_STATES`). The 66 go now. 170 more names leave with
turn-records. That leaves about 121 production names plus whatever the 270 test-only names become (decisions, 3).
Same pattern elsewhere: agents 251 of 469 unused outside (181 test-only, 69 nobody), chats 158 of 437 (129 / 29),
running-work 148 of 220 (137 / 11), work 164 of 250 (147 / 17).

**Risks:** 12 ContextVars in the engine (`run_context._TURN_AUTHORITY`/`_RUN_RUNTIME_ROOT`, `turn_activity._IN_TURN`/`_HOT_WINDOW`/`_CURRENT_ACCEPT`,
`operator_gateway_door._inline`/`_inline_turn`, `chat_turn_settles._TURN_PAYLOAD`, `turn_attendance._ATTENDED`,
`turn_secrets._CURRENT`, `gateway/recovery_history._WORKER_GENERATION`): moved whole they stay one object; never copy one.
`turn_secrets.py:41` `register_process_state("agent_runtime.chat_turn.engine.turn_secrets", ...)` is a dotted name that must
follow. `repo_context.py:364` `Path(__file__).parents[3]` counts folder depth: a move one level deeper breaks it.
`first_turn_warmup` preload list again. **Size:** L, mostly `git mv`; after item 2, same lane.

## 4. running-work -> dispatch, dispatch-policy, running now; work/course out of work

| new feature | home | files / lines |
|---|---|---:|
| `running-work` (running now) | `agent_runtime/running_work/` (`running/`) | 37 / 8.3k |
| **`dispatch`** | `agent_runtime/dispatch/` (`running_work/dispatch/` minus 4, `tools/agent_chat_tool.py`) | 33 / 8.6k |
| **`dispatch-policy`** | `agent_runtime/dispatch_policy/` (`relay_policy`, `dispatch_session_policy`, `target_policy`, `dispatch_delivery/vocabulary`) | 4 / 1.2k |
| **`course`** | `agent_runtime/course/` (`work/course/`, `tools/course_tool.py`) | 4 / 0.7k |

**Arms:** the plain dispatch/running split is size-only: 400 -> 400 (running imports dispatch 8 sites, dispatch never
imports running; the two parts are already one-way). With dispatch-policy: 400 -> **375** (chat-turn|running-work 26 ->
chat-turn|dispatch 6 + chat-turn|running-work 2; chats|running-work 20 -> 2). course: course->work 5 sites in one file,
no cycle. Inner arm unchanged (running_work/dispatch 2 / 4 is hmcuts's).
**Importer lines:** 98 sites in 8 dispatch files go through the `dispatch_policy` door; 8 running->dispatch; outside
production sites: running-work door names by new owner 46 / dispatch 21 / dispatch-policy 31. Tests: 252 + 63 door lines,
28 inner imports, 51 dotted strings; course 5.
**Risks:** `relay_policy.RELAY_CHAIN`/`RELAY_DEADLINE`/`RELAY_PARENT_TURN` ContextVars and `dispatch_delivery/accounting._LAST_IDLE_PROBE`
move whole. `running/cancel.py:253` `_module("agent_runtime.running_work.dispatch.agent_chat_dispatch")` and
`mission_chat_outcome.py:296-312` refusal-map keys (`running_work.dispatch.relay_policy`, `target_policy`, `dispatch_store`)
are dotted strings. Process globals `dispatch_delivery/drain._drain_thread` and `agent_chat_dispatch/cancel_watch._thread`
are the **claimed hmglobals2 row** (RT-PKG-THE-RUNNING-WORK-THREADS-...): moving them under that lane collides.
`process_state.py:9` registers `"agent_runtime.running_work.running.builds.detect"` (stays). `tools/agent_chat_tool.py` and
`tools/course_tool.py` are upstream discovery paths (fixed homes: they stay put; only their imports repoint).
`bundled-phone.yaml` lists work paths 25 times and running-work once. Eternia: `peer.agent_chat.*` move to dispatch,
`runtime.course.*` to course (4 + 6 entries).
**Size:** M (41 files moved). After hmglobals2's running-work slice.

## 5. The serve engine: `hermes_cli/harness_parts/serve/` -> its own feature

37 of the 40 files are the process engine (session, lanes, drain, request pool, queued turns, settle push, boot,
gateway listener, frames, subscriptions, ...); 3 are CLI verbs: `commands.py` (`_cmd_serve`, `_cmd_serve_connect`),
`settle_commands.py` (`harness serve settles` argv fallback), `recover_command.py`.

| option | against | upward | verdict |
|---|---:|---:|---|
| into `serve` (L4) | 400 -> 412 | 0 -> **7** (serve|install-and-update 4: `in_memory.py:118` `fork_install.env_updates/resolve_cli`, `boot.py:478` boot clock; serve|harness-cli 3) | breaks domain_upward |
| **new `serve-process` (L5), `agent_runtime/serve_process/`, between install-and-update and plugin-doors** | 400 -> 403 | 0 | recommended |

The 3 against sites are an inner cycle today: `serve/in_memory.py` -> `harness_parts/chat_turn_argv.py`, `serve/session.py`
-> `harness_parts/mission_chat_door_binding.py`, `serve/argv_lane.py` -> `harness_parts/errors.py`. Fix in the move: the
entry (`commands.py`) hands those in, or the two helpers move with the engine. Then against stays 400, and the
harness_parts inner pairs touching serve (part of 6 / 8 + parser 2 / 18) drop: inner 773 -> 765.
**What stays in the CLI:** `commands.py`, `settle_commands.py`, `recover_command.py` (verbs calling the `serve_process`
door), the parser, persona and doctor commands. `hermes harness serve` is unchanged.
**Importer lines:** inbound production is small (5 harness_parts files, 8 sites; the 3 kept verbs, 7 sites). Rewrites
are mostly text: tests 113 files / 246 lines (13 dotted monkeypatch strings), docs 82 files / 338 lines, Harness_Brain
10 files, agent_runtime 14 files / 18 lines (incl. `first_turn_warmup` preload `hermes_cli.harness_parts.serve.queued_turn_origin`),
scripts 3 (`scripts/bundles/serve_probe.py`, `refactor_reach_census.py`, `verify_harness_skill_install.py`),
`bundled-phone.yaml` 4.
**Risks:** `frames._request_id`/`_request_sink` ContextVars move whole; `recover_command.py:16` `Path(__file__).parents[3]`
(stays in CLI, unaffected); `in_memory._SERVING_NAMESPACE` and `start_time_setup._MIGRATED` are census globals in
hmglobals2's "hermes_cli fork parts" slice. The argv lane (`constants.py` docstring: "per-call CLI fallback") moves as is;
whether it is legacy is an open owner question from the review. Move-only: yes, apart from the 3 hand-ins.
**Size:** L by line count, S-M by risk. After hmglobals2's hermes_cli slice.

## 6. serve_rpc: methods only check, call one door and shape the answer

Row `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` (DEFERRED). Today: 42 serve_rpc functions over 40 raw
lines; 40 over 25 logic lines (docstring, comments and blanks out; `_runtime_agent_create` is 89 raw lines but 3 calls and 0
branches, all docstring); 233 method functions, **20 import two or more feature doors** (vocabulary/serve excluded), e.g.
`level_set`/`map_set`/`*_clear` (realms + realm_kit), `office_resolve_conflict` (office + realms), `_peer_media_get`
(chat_media + chats + devices), `realm_agent_rekeys_resolve` (agents + install_roots + realms).

The 10 worst by logic lines (branches), with where the logic goes:

| logic (br) | method | logic belongs in |
|---:|---|---|
| 90 (13) | `office_surface_writes._runtime_office_resolve_conflict` | `office` door: `resolve_conflict(...)` returning a typed result or refusal (store existence, review version, take, settle; realms `OfficeTakeSettle` handed in). Method keeps param checks + error translation. |
| 65 (10) | `office_actor_writes._runtime_office_remove` | `office`: `remove_actor` |
| 64 (12) | `events_after._runtime_events_after` | `store` (event log read) with lens/chats filters handed in; serve keeps the account fence |
| 62 (6) | `level._runtime_level_set` | `realm-kit` (level write) with the realms publish handed in |
| 59 (9) | `office_surface_writes._runtime_office_surface_update` | `office`: `update_surface` |
| 59 (6) | `map._runtime_map_set` | `realm-kit` (map write), as level |
| 50 (9) | `office_actor_writes._runtime_office_upsert` | `office`: `upsert_actor` |
| 46 / 44 | `level._runtime_level_clear` / `map._runtime_map_clear` | `realm-kit`, same doors as set |
| 45 (8) | `peer._peer_thread_read` | `devices` (peer thread read; running_work read handed in or via its door) |
| 42 (8) | `realm._runtime_realm_agent_rekeys_resolve` | `realms` (rekey) |

Not methods, leave out of this row: `registry.manifest` (64 logic lines; hmglobals2 owns the registry, doing it LAST),
`dispatch.handle_request` (the dispatcher), `discussion.register` (registration). Also in the >25 tail: `prefab._runtime_prefab_set`
(office), `list_watch._runtime_lists_subscribe` (serve socket), `agent_reads._runtime_persona_instance_resolve` (agents),
`chat_send_params.read_chat_message` (49 lines of field reading: input checks, may stay), `media._context_file_write_answer`.
**Arms:** none move (the logic moves down into features the method already imports); door names grow by ~10.
**Risks:** none Eternia-visible if every reply field and error code is byte-identical (each slice pins the method's answer
before moving). **Size:** M (about 20 methods worth moving). **Collides with** hmglobals2 (it is in `office` for globals,
and owns `registry.py`).

## Lanes and order

Running now (6 of the 7-lane cap): hmpersona (finishing), hmcuts, hmdevices, hmrealms2, hmglobals2, hmreds.

| lane | items | touches | can start | runs beside |
|---|---|---|---|---|
| **chat-core** | 2 (turn-records, then chat-views), then 3 (engine parts + door trim) | `chat_turn/**`, `chats/**`, importers of moved names | now (hmcuts already cut chats/chat_turn inner pairs; ask hmcuts which item-6 pairs remain in those folders) | serve-process, rpc-thin |
| **agents-split** | 1 | `agents/**`, importers of lifecycle/characters names (~65 sites in chats/chat_turn files) | after hmpersona lands its last slice and hmdevices slice 3 | chat-core (rebase on import lines; land one at a time) |
| **serve-process** | 5 | `hermes_cli/harness_parts/serve/**`, tests, docs | after hmglobals2's hermes_cli slice | everything else |
| **rpc-thin** | 6 | `serve/rpc/serve_rpc/{office_*,level,map,prefab,peer,events_after,realm}.py`, `office`, `realm_kit`, `realms`, `devices` doors | after hmglobals2 leaves `office`; skip `registry.py` | chat-core, agents-split |
| **dispatch-split** | 4 | `running_work/**`, `work/course/`, 26 chat-turn import lines | after hmglobals2's running-work threads slice | serve-process, rpc-thin; rebase against chat-core |

Every split edits the same four shared files: `fork-features.yaml` (`order:` and parts), `import_layers_grandfathered.json`,
`hermes-links.json`, the generated map. Land splits one at a time and regenerate (`--write`, `--write-fixtures`) on
rebase; never two order edits in flight unreconciled.

Recommended order: (a) chat-core slice 1, turn-records (biggest single drop: with chat-views, 400 -> 305) and
serve-process as soon as hmglobals2 frees `harness_parts`; (b) agents-split when hmpersona closes (inner 773 -> 587);
(c) chat-core slices 2-3; (d) dispatch-split and rpc-thin as hmglobals2 frees running-work and office. With the cap at 7,
only one new lane fits until hmpersona/hmreds finish.

## Owner decisions needed

1. **The new features and their order slots** (adding to and reordering `order:` is a ruling): turn-records,
   dispatch-policy, chat-views, agent-lifecycle, characters, dispatch, course, serve-process, as listed above, with
   `agents` moving below chat-tools.
2. **How the shrink-only arms take a split.** A split creates NEW pairs (e.g. `agents|agent-lifecycle`) in all three
   exact arms, so every split commit reds as written. Proposal: the split commit re-keys the arms, provided against_order
   and inner_cycles totals fall (they do: 400 -> 232, 773 -> 587). sideways_cycles **rises** 1,673 -> ~2,440 because the L2
   knot stays one strongly connected group; accept the rise as part of the re-key, or count sideways per old feature
   until the group breaks. (Related to the pending "split keeps parent slot / named moves" research decision.)
3. **Tests and the door trim.** 336 of chat-turn's 627 names (and 251 / 158 / 148 / 164 in agents, chats, running-work,
   work) are used only by tests or by nobody. The 66 + 69 + 29 + 11 + 17 "nobody" names can just go. For the test-only ones: may a
   test import a feature's inner module, or must it be rewritten against the door (the lean-consumption-tests rule)?
   That choice decides whether the trim is S or XL (1,135 test door-import lines follow moved names in the splits alone).
4. **serve-process as its own L5 feature** instead of inside `serve` (inside costs 7 upward + 12 against sites). And the
   argv lane: legacy or kept?
5. **Paired Eternia map commits.** No RPC names or fields change, but calls re-home in `hermes-links.json`, so Eternia's
   `capabilities.yaml` `hermes:` entries (9 agents, 11 chats, 6 chat-turn, 4 running-work, 6 work, 3 harness-cli) and its
   `hermes_links.json` copy need a map-only commit after each Hermes landing, during the Hermes-first pause.
6. **Still big after the splits:** chats (records) 22.4k (sessions alone 18.6k) and chat-turn 32.5k stay over 15k. Split
   `chats/sessions` and make operator turn (operator + gateway + profile_runner, ~8k) its own feature later, or accept them?
