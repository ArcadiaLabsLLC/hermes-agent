# Target map: the L2 knot's end state, and one bottom-up extraction (hermes-agent, read-only)

> Replaced 2026-12-22 by `docs/agent-runtime-harness/planned/target-modules-2026-12-22.md`: the list of features, their homes, the cuts and
> the order of landings are there. Kept for its evidence.

> Superseded where they differ by the queue rows of `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` and the feature map (`docs/agent-runtime-harness/reference/fork-features.yaml`): work-runs, chat-actions and local-models are no longer features, tests are trimmed inside the landing that touches them, the 15k ceiling is dropped, and the whole deletes of `plan-sweep-2026-12-20.md` remove features before they move (note added 2026-12-20 by lane w1220zp-hmqueuefix).

Lane w1220q-hmtargetmap, 2026-12-20. Measured on `origin/main` `f90a9e5885`, which includes the pure deletions in
`23b3880e79` (repo_context / delivery_directive legacy worktree base, instance_history legacy route, the subagents
child.returned contract). Nothing was committed. Evidence, not design: `docs/agent-runtime-harness/planned/end-state-breakup-plan-2026-12-20.md`,
`docs/agent-runtime-harness/planned/fork-extraction-review-2026-12-20.md`. Rule references: `docs/agent-runtime-harness/reference/fork-extraction-runbook.md`
("No tangle between features or inside one", "A split's parts keep their parent's slot", "Move-only commits",
"No re-export shims", "Order and upward edges from the map").

## Headline

| arm (W0-G6 walk, door imports resolved, lazy imports in) | today | after this map (simulated) |
|---|---:|---:|
| against_order | 30 pairs / 384 sites | **0** |
| sideways_cycles | 102 / 1,605 | **0** |
| inner_cycles (every folder a scope, on the final folders) | 94 / 377 | **0** |
| domain_upward | 0 | **0** |
| biggest feature in scope | chat-turn 38.9k | **providers 14.6k** (rpc-methods 14.4k, agents 13.7k, chat-turn 13.4k) |
| files moved | | **557**, each once, straight to its final home |
| code cuts (edges no move can fix) | | **95 edges / 108 import sites** (73 sites inside the knot, 35 in lower features reaching up) |
| extraction | | wave 0 (cuts) + **14 move landings**, 14 lanes in 5 rounds, **no arm total or pair count rises at any landing** |

The baseline reproduces the gate exactly (my simulator on today's tree: 30/384, 102/1,605, 94/377, 0, the fixture's
numbers), so the after-numbers come from the same walk.

What the code taught (the design follows from these three facts, not from counts):

1. **The whole fork is almost a DAG already.** With every door import resolved to the module owning the name, the file
   graph has only 10 cycles (49, 44, 6 and seven 2-file ones). Cutting 40 sites makes it a DAG. Everything else in
   today's 384 / 1,605 / 377 is files sitting in the wrong feature or the wrong folder. So the design is: give every
   file the feature of its job, order the features, then fold files into folders that are themselves in order.
2. **Every big feature is records below, behaviour above.** agents, chats, chat-turn, running-work and work each hold
   a lower half other features read (store, words, journal, rows) and an upper half that acts (create, open, run,
   deliver). The knot is the two halves living under one id. Each splits along that line, and the half with most
   outside importers keeps the id and folder (fewest repoints).
3. **Strict lowest-first extraction raises counts.** Because the id stays with the low half, peeling a low part out
   first leaves a parent that spans both sides of it. The simulator found one sequence where every landing is
   monotone (below); it peels the periphery first, then the knot from its top, with one combined landing (L7).

## The written order (new or re-cut features in bold; the rest unchanged)

`upstream-doors vocabulary install-roots store observability chat-media realm-kit office workspaces board mcp skills`
**`chats`** `providers` **`chat-turn` `dispatch-records` `agents`** `chat-tools` **`characters` `chat-history`
`chat-actions`** `devices console speech` **`turn-context` `turn-engine` `dispatch` `operator-turn` `running-work`
`chat-warmup` `agent-lifecycle` `chat-open` `chat-views`** `discussions launcher-supervision lens` `work` **`course`
`work-runs`** `messaging phone realms doctor prompt-observability serve` **`rpc-methods`** `public-access peer-calls
install-and-update` **`serve-process`** `plugin-doors harness-cli test-quality`

Moves against today's slots (runbook "A split's parts keep their parent's slot" (b) asks each by name, owner
question 1): `chats` (store) and `chat-turn` (records) go below `agents`; `providers` goes below `chat-turn`; `agents`
goes below `chat-tools`; `characters`, `chat-history`, `chat-actions` sit between `chat-tools` and `devices`; the
`chat-turn` parts above `speech`; `running-work` above `operator-turn`; `serve-process` between `install-and-update`
and `plugin-doors`. Each one is what makes its edges legal; the simulator proves no edge runs against the list.

## The features (final)

Door = names other features import (production). The owner has not ruled whether a feature's own tests may import its
inner modules: I assume **A: they may** (door = production names) and count **B: they may not** (door = production
names plus every name its tests import) beside it. Lines are raw lines of production .py.

| slot | feature | its one job | home | files / lines | door A / B |
|---:|---|---|---|---:|---:|
| 13 | **chats** (keeps id, 196 of the old door's 489 outside sites) | Where saved chats are kept and who may read them: the session store, its scope, owners, continuity primitives | `agent_runtime/chats/` (paths unchanged) | 41 / 6,557 | 115 / 162 |
| 14 | providers | Model providers: sign-in, credentials, routing, local models (gains the refusal verdict) | `providers/` | 81 / 14,604 | 97 / 221 |
| 15 | **chat-turn** (keeps id, 259 of 435) | What a chat turn is: its words, records, journal, budgets, reservations, live-turn registry and outbox | `chat_turn/` (`record/`, `mission_chat_turns/`, words at the root) | 55 / 13,360 | 300 / 412 |
| 16 | **dispatch-records** | The dispatch rows and the rules a relay follows (store, relay / session / target policy, delivery words) | `dispatch_records/` | 11 / 3,223 | 86 / 128 |
| 17 | agents (keeps id, 381 of 499) | Who an agent is and which of its seats serve: identity store, roster, seats, profiles, subagent records, shipped catalog | `agents/` | 88 / 13,722 | 248 / 344 |
| 18 | chat-tools | Which tools a chat lane sees and may run | `chat_tools/` | 59 / 12,773 | 81 / 235 |
| 19 | **characters** | An agent's drawn character and pets: charsheet pipeline, draftsman, thumbs, pets | `characters/` | 47 / 10,653 | 25 / 88 |
| 20 | **chat-history** | A saved chat's rows: heads, session row, durability, transcript reads, checkpoints | `chat_history/` | 29 / 6,700 | 82 / 113 |
| 21 | **chat-actions** | Doing things with a chat: mint, move, goals, controls, live log, worker conversations, harness query | `chat_actions/` | 24 / 6,247 | 95 / 115 |
| 22 | devices | Paired devices and the gateway | `devices/` | 45 / 10,207 | 112 / 204 |
| 25 | **turn-context** | Builds what the model is told for one turn: prompts, plan, phases, workspace and repo context | `turn_context/` | 24 / 4,556 | 50 / 102 |
| 26 | **turn-engine** | Runs a chat turn: the pipeline, sends, frames, steer, stop, presence | `turn_engine/` | 54 / 12,876 | 48 / 139 |
| 27 | **dispatch** | Delivers a message to another agent's chat and drains deliveries | `dispatch/` | 27 / 7,025 | 14 / 61 |
| 28 | **operator-turn** | The operator chat's turn on the in-process gateway engine, and the profile runner | `operator_turn/` | 44 / 7,204 | 11 / 80 |
| 29 | running-work (keeps id; see question 1) | What is running now: lanes, builds, cancel, sweep | `running_work/running/` | 32 / 7,198 | 25 / 70 |
| 30 | **chat-warmup** | Prewarms a chat's actor before its first turn | `chat_warmup/` | 7 / 1,725 | 4 / 19 |
| 31 | **agent-lifecycle** | Creating, copying, editing, retiring and rebinding agents | `agent_lifecycle/` | 41 / 9,072 | 39 / 73 |
| 32 | **chat-open** | Opening a chat, Home's next chat and the first send | `chat_open/` | 5 / 1,929 | 25 / 32 |
| 33 | **chat-views** | The operator console, the live log verbs, undo/redo, the mission list | `chat_views/` | 33 / 5,582 | 55 / 83 |
| 34 | discussions | Discussion tables and runs | `discussions/` | 31 / 4,794 | 11 / 35 |
| 36 | lens | Eternia Lens | `lens/` | 60 / 11,522 | 73 / 222 |
| 37 | work (keeps id, 66 of 92) | Work boards: rows, store, engine contracts, schedules, chats shared into a workspace | `work/` | 66 / 12,665 | 129 / 229 |
| 38 | **course** | An agent authoring a git course | `course/` (+ `tools/course_tool.py` fixed home) | 4 / 713 | 7 / 9 |
| 39 | **work-runs** | Running claimed rows: batches, goal and persona turns, the serve scheduler | `work_runs/` | 18 / 3,574 | 12 / 45 |
| 45 | serve | Carries calls: socket, authorization, lifecycle, the method lane's protocol, registry, dispatcher, manifest | `serve/` | 60 / 10,447 | 119 / 200 |
| 46 | **rpc-methods** | Answers each Eternia call: checks params, calls one feature door, shapes the answer | `rpc_methods/` | 73 / 14,364 | 0 / 46 |
| 50 | **serve-process** | One serve process: boot, lanes, drain, request pool, queued turns, settle push, ServeScope | `serve_process/` | 37 / 8,878 | 8 / 73 |

Also receiving files: `vocabulary` (persona identity, instance kind, toolset names/manifest, harness toolset,
running-work words and rows, build words, Flutter argv, build unknowns; 9.6k after), `workspaces` (`default_scope`),
`realms` (`persona_assignments/replicate`). `realms` is 20.2k and over the ceiling; it is outside this scope and gets
its own row. No file is over the 800-code-line ceiling. Decided here, as asked: `chats/sessions` (18.6k) is cut by job
into `chats` (store), `chat-history`, `chat-actions` and `chat-open`; the operator turn (~8k) becomes `operator-turn`
(7.2k).

Ids kept by importers (rule in the brief): the old `chats` door's outside sites go 196 store / 93 history / 63 views /
53 actions, so the store keeps `chats` and its paths; the old `chat_turn` door's go 259 records / 59 engine, so the
records keep `chat-turn` and `chat_turn/`, and the engine becomes `turn-engine`. `running_work`: 37 dispatch-records /
34 running; I kept `running-work` on the running half (3 sites apart, and the name says its job): a deviation, question 1.

Folders inside each feature are part of the design (inner arm 0 at every depth). The non-obvious ones: agents keeps
`identity/` (store side, `persona_assignments/` with `persona_instance_identity`, `persona_instance_graph_prune` and
`request_actor` moved in), `profiles/`, `subagents/`, `create/` (create words and roster), `seats/staff.py`, and four
leaf words at its root (`character_assignment`, `catalog`, `coordinator_permissions`, `readiness_demand`);
agent-lifecycle has `agent_create/`, `edits/` (admission, settings, profile), `templates/`, `bundled_agents/`,
`profiles/`, `subagents/`, and at its root `perform`, `edit_apply`, `edit_copy`, `agent_duplicate`,
`agent_profile_create`, `independent`, `actions`, `impact`, `detail`, `agent_copy_delete`, `agent_retire`,
`fresh_install_seed`, `agent_create_phases`, `agent_create_reservations` (edits split by layer: admission < perform <
copy < apply). Every file's final path is in the appendix.

## The cuts (95 edges / 108 sites; no move can fix these)

Kinds: **hand-in** (the importer takes the value or function from its caller), **listener** (the lower side announces,
the upper side subscribes at start-up), **registration** (the serve registers families at start-up instead of the
registry importing them), **split** (the file is cut in two), **move** (a helper moves down). Untagged "cut" rows are
the 40 sites that make the file graph a DAG today; default shape hand-in. Everything else is a move. Grouped by the
final feature pair:

- **agent-lifecycle -> agent-lifecycle** (2; knot): `agents/create/agent_duplicate.py` -> `independent.py` _carried_model_config [cut, inner]; `agents/create/bundled_agents/sort_existing.py` -> `fresh_install_seed.py` stage_shipped_profile [cut, inner]
- **agent-lifecycle -> chat-views** (1; knot): `agents/subagents/operator.py` -> `operator_session_inspection.py` inspection_persona [cut]
- **agent-lifecycle -> realms** (4; knot): `agents/identity/impact.py` -> `realm_verbs.py` realm_agents_show [cut]; `agents/profiles/profile_rebind_report.py` -> `artifacts.py` resolve_realm_sync_artifacts [handin]; `agents/identity/persona_assignments/independent.py` -> `sync_admission.py` content_refusal,payload_refusal [handin]
- **agents -> agent-lifecycle** (4; knot): `agents/create/agent_create/staff.py` -> `perform.py` place_agent_seat [hand-in]; `agents/identity/persona_assignments/store.py` -> `agent_create_phases.py` timed_create_subphase [listener]; `agents/identity/persona_assignments/chat_binding.py` -> `agent_create_phases.py` timed_create_subphase [listener]
- **agents -> agents** (7; knot): `agents/identity/agent_store.py` -> `resolve.py` prepare_save,resolve_record [cut, inner]; `agents/identity/persona_assignments/store.py` -> `identity_lookup.py` instance_for_id [cut, inner]; `agents/identity/persona_assignments/store.py` -> `retire.py` retire [cut, inner]; `agents/identity/persona_assignments/identity_lookup.py` -> `roster.py` offered_persona_instances [cut, inner]; `agents/identity/roster.py` -> `agent_store.py` AgentStore [cut, inner]; `agents/identity/persona_assignments/store.py` -> `persona_instance_identity.py` load_persona_instance_aliases [cut, inner]
- **agents -> chat-history** (3; knot): `agents/identity/persona_assignments/chat_binding.py` -> `chat_heads.py` first_bind_chat_head [cut]; `agents/identity/persona_assignments/chat_binding.py` -> `persona_chat_durability.py` ensure_durable_persona_chat_root [cut]; `agents/identity/persona_assignments/summary.py` -> `persona_chat_session.py` next_turn_model_selection [handin]
- **agents -> chat-tools** (7; knot): `agents/identity/persona_assignments/summary.py` -> `chat_lane_scope.py` apply_chat_lane_tool_scope [handin]; `agents/identity/persona_assignments/summary.py` -> `permission_default.py` default_permission_mode [handin]; `agents/identity/persona_assignments/summary.py` -> `tool_permissions.py` permission_options_for_chat [handin]; `agents/identity/persona_assignments/summary.py` -> `tool_visibility.py` permission_state_for_persona,resolve_tool_visibility,turn_tool_context_for_persona [handin]
- **agents -> discussions** (1; knot): `agents/create/agent_create/staff.py` -> `run_store.py` running_room_seats [knot]
- **agents -> realms** (2; knot): `agents/identity/persona_assignments/store.py` -> `replicate.py` replicate [cut]; `agents/identity/persona_assignments/store.py` -> `contract.py` PERSONA_INSTANCE_TRAVEL_FIELDS [knot]
- **characters -> characters** (1; knot): `agents/characters/verbs/commands.py` -> `payload_contract.py` build_payload_contract [cut, inner]
- **chat-actions -> operator-turn** (1; knot): `chats/sessions/conversations/worker_permissions.py` -> `worker_app_functions.py` app_functions_enabled [move]
- **chat-actions -> running-work** (1; knot): `chats/sessions/session_controls.py` -> `approval_presence.py` approval_raised [cut]
- **chat-actions -> work** (3; knot): `chat_turn/engine/chat_goal.py` -> `reasons.py` Reason,WorkRefused [handin]; `chat_turn/engine/chat_goal_loop.py` -> `receipts.py` receipts [handin]
- **chat-history -> dispatch** (1; knot): `chats/sessions/operator_session_access.py` -> `lane.py` session_belongs_to_chat_lane [handin]
- **chat-history -> work** (1; knot): `chats/sessions/persona_chat_history/messages.py` -> `workspace_chat_export.py` workspace_chat_export [knot]
- **chat-tools -> console** (1; knot): `chat_tools/chat_lane_bundle.py` -> `capability_account.py` capability_block_for_persona [cut]
- **chats -> agents** (1; knot): `chats/sessions/chat_session_scope.py` -> `store.py` PersonaInstanceStore [cut]
- **chats -> chat-history** (1; knot): `chats/sessions/queue_skill.py` -> `messages.py` chat_owner_refusal [split]
- **devices -> messaging** (2; knot): `devices/serve_gateway_auth/store.py` -> `gateway_channel.py` clean_bound_instances [knot]; `devices/serve_gateway_auth/pairing.py` -> `gateway_channel.py` clean_bound_instances [knot]
- **dispatch -> dispatch** (2; knot): `running_work/dispatch/agent_chat_dispatch/cancel_watch.py` -> `local.py` _peek_cancel_mark,request_cancel [move, inner]
- **dispatch -> operator-turn** (1; knot): `running_work/dispatch/dispatch_delivery/completions.py` -> `operator_gateway_session.py` has_open_session [handin]
- **harness-cli -> harness-cli** (1; knot): `hermes_cli/harness_parts/parser/machine.py` -> `__init__.py` build_parser [cut, inner]
- **operator-turn -> work-runs** (1; knot): `chat_turn/engine/operator_execution.py` -> `goal_turns.py` stopping_pass [listener]
- **serve -> rpc-methods** (13; knot): `serve/rpc/serve_rpc/method_manifest.py` -> `agent_files.py` AGENT_FILES_METHOD_PARAMS [registration]; `serve/rpc/serve_rpc/method_manifest.py` -> `board.py` BOARD_METHOD_PARAMS [registration]; `serve/rpc/serve_rpc/method_manifest.py` -> `channel.py` CHANNEL_MESSAGE_METHOD_PARAMS [registration]; `serve/rpc/serve_rpc/method_manifest.py` -> `chat_send_params.py` CHAT_TURN_METHOD_PARAMS [registration]; `serve/rpc/serve_rpc/method_manifest.py` -> `home.py` ENSURE_PARAMS,GET_PARAMS [registration]; `serve/rpc/serve_rpc/method_manifest.py` -> `media.py` MEDIA_METHOD_PARAMS [registration]; `serve/rpc/serve_rpc/method_manifest.py` -> `read_frames.py` READ_METHOD_PARAMS [registration]; `serve/rpc/serve_rpc/method_manifest.py` -> `workspace_slots.py` WORKSPACE_CONTENT_METHOD_PARAMS [registration]; `serve/rpc/serve_rpc/registry.py` -> `batch.py` register [registration]; `serve/rpc/serve_rpc/registry.py` -> `discussion.py` register [registration]; `serve/rpc/serve_rpc/registry.py` -> `messaging.py` register [registration]; `serve/rpc/serve_rpc/registry.py` -> `work_tasks.py` register [registration]
- **serve-process -> harness-cli** (3; knot): `hermes_cli/harness_parts/serve/argv_lane.py` -> `errors.py` emit_harness_error [knot]; `hermes_cli/harness_parts/serve/in_memory.py` -> `chat_turn_argv.py` build_turn_parser [knot]; `hermes_cli/harness_parts/serve/session.py` -> `mission_chat_door_binding.py` bind_mission_chat_door [knot]
- **turn-engine -> chat-open** (2; knot): `chat_turn/engine/chat_turn.py` -> `first_send_start.py` admit_start [cut]; `chat_turn/engine/chat_turn.py` -> `home_next_chat.py` promote_on_send [listener]
- **turn-engine -> dispatch** (1; knot): `chat_turn/engine/turn_pipeline/chat_turn_setup.py` -> `drain.py` delivery_drain_is_live [cut]
- **turn-engine -> operator-turn** (1; knot): `agents/identity/persona_runtime.py` -> `runner.py` ProfileAgentRunner [cut]
- **turn-engine -> running-work** (1; knot): `chat_turn/engine/turn_stop.py` -> `cancel.py` cancel_work [cut]
- **turn-engine -> work** (1; knot): `chat_turn/engine/turn_pipeline/chat_turn_commit/run.py` -> `workspace_chat_turn_end.py` export_after_turn [listener]
- **turn-engine -> work-runs** (1; knot): `chat_turn/engine/turn_stop.py` -> `goal_turns.py` stop_from_conversation [listener]
- **work -> work-runs** (1; knot): `work/boards/work_store/engine.py` -> `persona_turn.py` PersonaTurnExecutor [cut]
- **board -> agents** (2; outside the knot): `board/flow_graph.py` -> `store.py` PersonaInstanceStore [cut]; `tools/board_tool.py` -> `store.py` PersonaInstanceStore [lowup]
- **board -> realms** (1; outside the knot): `board/summary.py` -> `board_sync.py` read_board_baseline [lowup]
- **console -> chat-views** (1; outside the knot): `console/drafts/service.py` -> `operator_conversation.py` validate_operator_conversation [handin]
- **office -> agents** (1; outside the knot): `office/archive.py` -> `request_actor.py` request_actor [cut]
- **skills -> agents** (2; outside the knot): `skills/install.py` -> `roster.py` ensure_persisted_personas [lowup]; `skills/inventory.py` -> `roster.py` ensure_persisted_personas [lowup]
- **skills -> realms** (7; outside the knot): `skills/pointers.py` -> `sync_repo.py` realm_skills_dir [lowup]; `skills/pointers.py` -> `sync_admission.py` refuse_package [lowup]; `skills/share.py` -> `drift.py` skill_store_drift_items [lowup]; `skills/share.py` -> `sync_repo.py` is_skill_folder_junk,realm_has_clone,realm_skills_dir [lowup]
- **workspaces -> agents** (3; outside the knot): `workspaces/manage/scope_activation.py` -> `store.py` PersonaInstanceStore [lowup]; `workspaces/slots/persona_slots.py` -> `store.py` PersonaInstanceStore [lowup]; `workspaces/manage/workspace_lists.py` -> `roster.py` offered_persona_instances [lowup]
- **workspaces -> board** (4; outside the knot): `workspaces/manage/workspace_manage.py` -> `store.py` BoardStore [lowup]; `workspaces/manage/workspace_manage.py` -> `locations.py` board_dir [lowup]; `workspaces/manage/workspace_template.py` -> `store.py` BoardStore [lowup]; `workspaces/manage/workspace_template.py` -> `defaults.py` defaults [lowup]
- **workspaces -> realms** (5; outside the knot): `workspaces/manage/workspace_create.py` -> `default_realm.py` default_realm_id [lowup]; `workspaces/manage/workspace_lists.py` -> `default_realm.py` default_realm_id [lowup]; `workspaces/manage/workspace_lists.py` -> `realm_manage.py` realm_actions [lowup]; `workspaces/manage/workspace_rows.py` -> `realm_rekey_journal.py` rekeyed_from [lowup]; `workspaces/manage/workspace_rows.py` -> `sidecar.py` read_realm_sync_sidecar [lowup]
- **workspaces -> work** (9; outside the knot): `workspaces/manage/workspace_categories.py` -> `workspace_chat_export.py` ChatHome [lowup]; `workspaces/manage/workspace_categories.py` -> `workspace_chat_fold.py` drop_chats [lowup]; `workspaces/slots/workspace_slot_here.py` -> `workspace_chat_export.py` ChatHome,shared_sessions_of [lowup]; `workspaces/manage/workspace_lists.py` -> `__init__.py` work [lowup]; `workspaces/manage/workspace_rows.py` -> `__init__.py` work [lowup]; `workspaces/slots/git_host_account.py` -> `reasons.py` Reason [lowup]; `workspaces/slots/git_remote_adopt.py` -> `receipts.py` emit [lowup]; `workspaces/slots/workspace_slot_declare.py` -> `worktrees.py` drop_worktrees [lowup]

## ServeScope (option B, owner 2026-12-20): where each piece lives

- **Defined in `vocabulary`** as `vocabulary/serve_scope.py`: `ServeScope` (owner class -> owner instance, built once,
  closed once), the ContextVar, `bound(scope)` (the binding context manager), `start_thread(target, ...)` (the one
  helper that binds the current scope in a new thread) and `owner_of(cls)`, which only a feature's own door calls with
  its own class. Why vocabulary: every feature from L1 up reads it and only L0 sits below them all; it holds no
  feature state, so it is plumbing, not a grab-bag.
- **Built by `serve-process`**: `serve_process/session.py` builds it at boot by calling each feature door's
  `new_owner()` in written order and closes it at stop in reverse order. **Bound** in `serve_process/lanes.py`
  `_run` around each method-lane request and in `request_dispatch` for the socket lane; every serve-owned thread starts
  through `vocabulary.start_thread` (delivery drain, cancel watch, background workers, gateway listener, settle push,
  queued turns). The CLI per-call path and the argv lane (kept, 12-20 ruling) build a one-call scope in their entry.
- **Each feature's owner object** lives at `<home>/owner.py` (`class <Feature>Owner`); its door exports `owner()`
  (reads only that class) and `new_owner()`. A feature never reads another feature's owner except through that
  feature's door functions.

What each owner holds (the 42 left by the hmglobals2 hand-back, by final feature; memos keyed by content, start-up
wiring and facts of the process stay write-once allowlist rows per the 12-20 ruling, marked "allowlist"):

| owner (final feature) | globals |
|---|---|
| `store` | the store bus `store/store_events._LISTENERS` |
| `install-roots` | `install_switches._install_switches`, `_overlays`, `contract_seam._catalog_forced` (switches); allowlist: `machine_identity._KNOWN`, `run_provenance._cached` (process facts), `home_env_freshness._seen`, `namespace._VERIFIED` (memos: the lane confirms they are content-keyed, else owner) |
| `chats` | `chat_activity._LISTENERS` (feature bus), `chat_activity._read_revision` |
| `chat-turn` | `record/turn_token_budget._ARMED` |
| `dispatch-records` | the dispatch supervisor (`store/supervision.py`) |
| `agents` | identity listeners `persona_instance_changes._LISTENERS`, `_LISTING_LISTENERS` (feature bus); caches `persona_assignments/chat_moves._CACHE`, `roster_reach._SAID` |
| `chat-tools` | `long_tool_calls._calls`, `_rows` |
| `characters` | `charsheet/draft_lock._RUNS` |
| `chat-actions` | `session_controls._dispatch_leads`, `_dispatched_turns` |
| `turn-context` | `operator_gateway_goal._unreleased` |
| `turn-engine` | the chat_turn engine's remaining turn-scoped state, and the fork's approval half (DEFERRED `RT-PKG-THE-FORKS-APPROVAL-HALF-IS-OWNED-BY-THE-SERVE`, bound at the handoff below) |
| `operator-turn` | `operator_gateway_session._actors`, `_peers`, `operator_harness_notice._recent_deliveries`, `profile_runner/workdir._ROOT_LOCKS` |
| `dispatch` | delivery drain `dispatch_delivery/drain._drain_thread`, `agent_chat_dispatch/cancel_watch._thread` |
| `running-work` | `approval_presence._roots`, `process_presence._installed` |
| `chat-views` | `mission_list._revision` |
| `providers` | `local_llama/binding._bindings`, `model_admission._admission` |
| `lens` | `act._ARMED`, `changes._LISTENERS` (feature bus), `store_schema._LOCKS` |
| `office`, `peer-calls` | `office/changes._LISTENERS`, `peer_calls/grants._listeners` (feature buses) |
| `messaging` | `platforms/serve_lane._current` |
| `realms` | rekey slots `realm_rekey_triggers._SERVE_HOME`, `_serve_liveness` |
| `workspaces` | `slots/git_host_account._connected`, `slots/workspace_slot_setup._IN_PROCESS_RUNS` |
| `serve` | `socket/instance_push._ANNOUNCED`, `socket/list_changes._follower`, the RPC registry `_METHODS` / `_METHOD_TIERS` (filled at start-up by serve-process from the rpc-methods door, the registration cut) |

The six feature buses (agents, chats, lens, office, peer-calls, and the realms/workspaces follower) move onto the
serve-built bus after the store bus, as the 12-20 ruling orders. Each owner lands in its feature's final home, so
an owner slice runs after its feature's move landing (table below), never before (one move per file).

## serve-process, serve and rpc-methods

- **serve-process** (L5, own top-level feature, recommended): the 37 engine files of `hermes_cli/harness_parts/serve/`
  move to `agent_runtime/serve_process/`; `commands.py`, `settle_commands.py`, `recover_command.py` stay in harness-cli
  as `harness_parts/serve_commands.py`, `serve_settle_commands.py`, `serve_recover_command.py`. Three hand-ins: the
  entry passes the CLI error renderer (`argv_lane` -> `errors.emit_harness_error`), the chat-turn argv parser
  (`in_memory` -> `chat_turn_argv.build_turn_parser`) and the mission-chat door binding (`session` ->
  `mission_chat_door_binding`). The argv lane and the CLI per-call path move as they are (12-20 ruling).
- **serve** keeps transport and the method lane's plumbing: `protocol`, `registry`, `reasons`, `twin_params`,
  `param_readers`, `request_origin`, `params`, `caller_scope`, `dispatch`, `method_manifest`, the door.
- **rpc-methods** (L4, above serve) holds the 71 method families plus their shared helpers (`account_fence`,
  `read_frames`, `office_errors`, `chat_send_params`, `chat_refusals`, ...). Its door exports the family table; the
  registry no longer imports families lazily and `method_manifest` reads params from the registry entries
  (registration cuts, 12 sites). Methods only check, call one door, shape the answer: the ~20 methods BREAKUP item 6
  lists (office writes, level/map set/clear, events_after, peer thread read, realm rekeys) push their logic into
  their feature's door; that shrinks rpc-methods below today's 14.4k and is the existing row
  `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER`, run after L4.

## Extraction plan

Every file moves once, straight to its final home (`git mv`, imports only: "Move-only commits", "No re-export
shims"). All cuts land first (wave 0), because each cut alone only lowers counts. Then 14 move landings in the only
order the simulator found where **no arm total and no pair count rises at any landing** (a strictly lowest-first
order raises sideways at the first knot split, because each kept id stays on its low half). Arms after each landing
(against / sideways / inner, sites):

| landing | moves (final features) | files / lines | against | sideways | inner | lane |
|---|---|---:|---:|---:|---:|---|
| W0 | the 95 cuts | 0 | 323 | 1,394 | 306 | C1-C4 |
| L1 | work split: `course`, `work-runs` out; `work/shared_chats/` in from chats; `replicate` to realms | 27 / 5.6k | 309 | 1,054 | 303 | M1 |
| L2 | `chat-views` (console, live log verbs, operator undo/redo, mission list) | 33 / 5.6k | 249 | 960 | 303 | M2 |
| L3 | words down: `vocabulary` (11 files), `workspaces` (`default_scope`) | 12 / 2.0k | 228 | 839 | 290 | M3 |
| L4 | `serve` / `rpc-methods` split, `serve-process` out of harness-cli | 113 / 23.9k | 228 | 839 | 290 | M4 |
| L5 | into `agents`: staff (seats), shipped catalog, coordinator permissions, character assignment, readiness demand | 11 / 2.4k | 220 | 833 | 251 | M3 |
| L6 | into `providers` / `chat-tools`: refusal verdict, plugin uses | 3 / 0.9k | 212 | 831 | 251 | M3 |
| L7 | chat-core A, one landing: `agent-lifecycle`, `dispatch-records`, `chat-open`, `chat-warmup`, words into `chat-turn` | 108 / 27.1k | 196 | 751 | 34 | M5 |
| L8 | `dispatch` | 26 / 6.8k | 195 | 710 | 34 | M6 |
| L9 | `operator-turn` | 44 / 7.2k | 179 | 481 | 3 | M7 |
| L10 | `turn-engine` (**the chat-core serve-to-turn handoff lands here**) | 55 / 13.5k | 66 | 337 | 3 | M7 |
| L11 | `turn-context` | 24 / 4.6k | 43 | 280 | 3 | M7 |
| L12 | `chat-actions` | 25 / 6.7k | 33 | 155 | 3 | M8 |
| L13 | `chat-history` | 29 / 6.7k | 0 | 0 | 3 | M8 |
| L14 | `characters` | 47 / 10.7k | 0 | 0 | 0 | M9 |

Lanes (14) and rounds (cap 7; no two lanes edit the `order:` list or the same folder at once: lanes prepare in
parallel, land one at a time, regenerating the map and fixtures on rebase):

- **Round 1** (4 lanes, disjoint folders, no order edits): C1 agents-side cuts (agents/identity, office, board,
  tools/board_tool, skills and workspaces into agents); C2 chat-core cuts (chats, chat_turn, running_work, work,
  console drafts, devices -> messaging); C3 lower features reaching up into realms / work / board / chats
  (workspaces, skills, board: 35 sites, outside the brief's folders, question 3); C4 serve registration and the three
  serve-process hand-ins.
- **Round 2** (4 lanes): M1 work (L1), M2 chat-views (L2), M3 words-down (L3, then L5, L6), M4 serve (L4). Land in
  that order. S1 ServeScope skeleton (vocabulary/serve_scope, binding in lanes._run, thread helper, the store bus
  owner) starts when L4 lands.
- **Round 3**: M5 chat-core A (L7: agents, chats, chat_turn, running_work/dispatch policies; the biggest; two helper
  slices, one landing); M6 dispatch prepares `running_work/dispatch/` beside it and lands L8 after L7.
- **Round 4**: M7 turn engine (L9 -> L10 -> L11, all in `chat_turn/engine/`, one lane, sequential). After L10 the two
  DEFERRED rows can start: `RT-PKG-THE-FORKS-APPROVAL-HALF-IS-OWNED-BY-THE-SERVE` (turn-engine owner bound at the
  handoff) and `RT-PKG-THE-SEAT-STORES-LAST-SEVENTEEN-VERBS-ARE-CALLED-AS-FUNCTIONS` (the agents door exists since L7,
  the serve calls it through the handoff).
- **Round 5**: M8 chats (L12 -> L13, `chats/sessions/`), M9 characters (prepares from round 3, lands L14 last).
  Owner slices (ServeScope per feature) follow each feature's landing.

Eternia map-only follow-up each landing owes (no RPC name or field changes; the `hermes:` field is a list, so an
entry names the kept door and the new one): after L1 the 6 `agent_runtime.work` entries (course, work-runs); L2 and
L12-L13 the 11 `agent_runtime.chats` entries; L4 the 6 `agent_runtime.serve` and 3 harness-cli entries
(serve_process, rpc_methods); L7 the 9 `agent_runtime.agents` (agent_lifecycle), 6 `agent_runtime.chat_turn` and 4
`agent_runtime.running_work` entries; L8 running_work (dispatch); L9-L11 chat_turn (operator_turn, turn_engine,
turn_context); L14 agents (characters). Each time: `capabilities.yaml` `hermes:` entries plus a fresh copy of
`hermes_links.json`.

## Repointing

| what | lines |
|---|---:|
| production import lines that change | **2,463** (2,164 in files that move anyway, 299 in files that stay) |
| test import lines, A (tests may import their own feature's inner modules) | **2,096** in 687 test files |
| test import lines, B (tests import doors only) | **3,423** |
| dotted-path strings in tests naming a moved module | 210 |

Risks the move lanes carry (from the BREAKUP read, still true on `f90a9e5885`): ContextVars move whole with their
module (one object each); dotted strings in production (`first_turn_warmup` preload list, `mission_chat_outcome`
refusal-map keys, `turn_secrets` `register_process_state` name, `long_tool_calls` live-turns string, `running/cancel`
`_module(...)`, `plugin_doors/harness.py`); `repo_context` `Path(__file__).parents[3]` counts folder depth (it moves
to `turn_context/`, one level shallower); package data `agents/create/seed_souls/*.md` moves with the shipped catalog
to `agents/seed_souls/` and `pyproject.toml` package-data follows (`fresh_install_seed` in agent-lifecycle reads it
through the agents door); `bundled-phone.yaml` paths; `tools/agent_chat_tool.py` and `tools/course_tool.py` stay at
their upstream discovery paths. 12 files are named only by their own door (appendix: dead candidates); each lane
confirms no reader before deleting.

## Owner questions

1. **Approve the written order above by name, with the ids it keeps.** The store half keeps `chats`, the records half
   keeps `chat-turn` (the importer rule in the brief); `running-work` stays on the running half though
   dispatch-records has 3 more importer sites. Recommendation: approve. Follows "A split's parts keep their parent's
   slot" (b): the parts that leave their slot are named above with the edges they make legal; the running-work id is
   the one deviation from the importer rule.
2. **May a feature's own tests import its inner modules?** A costs 2,096 test import lines and keeps doors at the
   production sizes in the feature table; B costs 3,423 and grows doors (chat-turn 300 -> 412, chat-tools 81 -> 235).
   Recommendation: A for the moves; trim to doors per feature later. The runbook rule "Other features reach only
   facades too" covers features, not tests; this is the gap it leaves.
3. **Include the 35 sites where lower features reach up (workspaces, skills, board, office, console into agents,
   realms, work, board, chats) as cut lane C3?** They sit outside the brief's folders; without them against_order ends
   at 35, not 0. Recommendation: include. Follows "No tangle between features or inside one".
4. **serve-process as its own L5 feature, and serve split into serve + rpc-methods with registration at start-up.**
   Recommendation: yes to both; serve stays 10.4k, rpc-methods 14.4k and shrinking as methods thin. Follows "RPC
   methods are the wiring" (methods stay wiring, in their own wiring feature).
5. **Accept the landing order: periphery first, then the knot from its top, with one combined landing L7 (108 files,
   five features).** Every smaller cut of L7 raises sideways or a pair count. Recommendation: accept. Deviation from
   the brief's "lowest new features first", for the reason in the headline (3); within the runbook, each landing is
   move-only after its cuts ("Move-only commits", "Order and upward edges from the map").

## How it was checked (scripts in `(a scratch simulator, not kept)`)

`tm_scc.py` (door-resolved file graph, its cycles), `tm_fas.py` (fewest cut sites per cycle), `tm_ish.py` (exact
fewest-moves feature assignment: Ishikawa min-cut with 0/1 move costs), `tm_order.py` (cheapest order),
`tm_layout.py` (fewest moves so each folder's modules are acyclic), `tm_sim.py` (all four arms on the final features
and folders, calibrated to the gate on today's tree), `tm_cutcheck.py` (every cut still needed: 95/95),
`tm_counts.py` (repoints, doors, old-door importer split), `tm_greedy.py` / `tm_seqcheck5.py` (monotone landing
order), `tm_doc_appendix.py` (the table below). Final design module: `tm_final6.py`. The simulator models a split
file (`messages.py`) as its importers losing the edge, and assumes each door re-exports only its own folder's names.


## Appendix: every production .py file in scope

One row per file: its job in its own docstring's words, its final feature and path, and what happens to it. 1,058 files: 550 move, 12 are dead candidates (7 of them would otherwise move), 496 stay.

| file today (agent_runtime/ dropped) | lines | its one job (module docstring, first sentence) | final feature | final path (blank: stays) | action |
|---|---:|---|---|---|---|
| `agents/__init__.py` | 517 | Creates, copies, places and retires your agents, and keeps who each agent is | agents |  | stays |
| `agents/agent_create_phases.py` | 208 | Sub-phase spans for ONE `runtime.agent.create`, as a LOG receipt | agent-lifecycle | `agent_lifecycle/agent_create_phases.py` | moves |
| `agents/characters/__init__.py` | 15 | The characters part of the agents feature | characters | `characters/__init__.py` | moves |
| `agents/characters/agent_portrait.py` | 70 | Exact-agent portrait assets over the existing profile artwork owner | characters | `characters/agent_portrait.py` | moves |
| `agents/characters/character_assignment.py` | 202 | Character assignment values on existing persona/instance records | agents | `agents/character_assignment.py` | moves |
| `agents/characters/character_assignment_service.py` | 55 | Runtime-owned character commands over the existing agent stores | characters | `characters/character_assignment_service.py` | moves |
| `agents/characters/charsheet/__init__.py` | 73 | Character sheets — multi-directional sprite sheets built on the pet pipeline | characters | `characters/charsheet/__init__.py` | moves |
| `agents/characters/charsheet/_support.py` | 78 | The charsheet package's one owner of the time stamp, the two atomic writers, the slug helpers, and its one reach into the install roots for the shared character library | characters | `characters/charsheet/_support.py` | moves |
| `agents/characters/charsheet/_upstream_doors.py` | 43 | The charsheet package's door onto upstream's PUBLIC pixel machinery (program ruling Q5 | characters | `characters/charsheet/_upstream_doors.py` | moves |
| `agents/characters/charsheet/draft/__init__.py` | 115 | Staged character drafts — the QA state machine, the install, the payload | characters | `characters/charsheet/draft/__init__.py` | moves |
| `agents/characters/charsheet/draft/cells.py` | 73 | An approved row's registered frameW×frameH cells, as one strip (`RowCells`, `characters cells`) | characters | `characters/charsheet/draft/cells.py` | moves |
| `agents/characters/charsheet/draft/compose.py` | 217 | Compose, validate and install the sheet; reopen a composed draft (`Composer`, as phases). | characters | `characters/charsheet/draft/compose.py` | moves |
| `agents/characters/charsheet/draft/directions.py` | 229 | The identity gate: base image, turnaround, per-direction re-roll and approval (`DirectionStage`). | characters | `characters/charsheet/draft/directions.py` | moves |
| `agents/characters/charsheet/draft/draft.py` | 497 | `CharacterDraft` — the QA state machine (moved whole for one commit, ruling Q8). | characters | `characters/charsheet/draft/draft.py` | moves |
| `agents/characters/charsheet/draft/installed.py` | 169 | The installed-sheet readers | characters | `characters/charsheet/draft/installed.py` | moves |
| `agents/characters/charsheet/draft/layout.py` | 267 | A draft's constants, its directories and its serialised spec | characters | `characters/charsheet/draft/layout.py` | moves |
| `agents/characters/charsheet/draft/payloads.py` | 166 | The read payloads the `characters` verbs and their method twins share | characters | `characters/charsheet/draft/payloads.py` | moves |
| `agents/characters/charsheet/draft/recolour.py` | 94 | The palette op log: record a swatch recolour as a draft step, and replay the log at compose (`PaletteOps`) | characters | `characters/charsheet/draft/recolour.py` | moves |
| `agents/characters/charsheet/draft/rows.py` | 235 | The animation rows: generate, re-roll, add a state (`RowStage`). | characters | `characters/charsheet/draft/rows.py` | moves |
| `agents/characters/charsheet/draft/status.py` | 142 | The status payload: every QA item's history, the stage and its order (`StatusReport`). | characters | `characters/charsheet/draft/status.py` | moves |
| `agents/characters/charsheet/draft/thumbs.py` | 345 | The QA crops an operator and a console card read (`Thumbs`). | characters | `characters/charsheet/draft/thumbs.py` | moves |
| `agents/characters/charsheet/draft_lock.py` | 299 | One writer per draft, across processes and across serve pool threads | characters | `characters/charsheet/draft_lock.py` | moves |
| `agents/characters/charsheet/encoding.py` | 10 | Lossless encoding shared by pet and character-sheet consumers. | characters | `characters/charsheet/encoding.py` | moves |
| `agents/characters/charsheet/errors.py` | 92 | The typed refusals the charsheet lane raises — the two a caller can act on | characters | `characters/charsheet/errors.py` | moves |
| `agents/characters/charsheet/fake_draftsman.py` | 383 | A deterministic Pillow draftsman, and the declared seam that reaches it | characters | `characters/charsheet/fake_draftsman.py` | moves |
| `agents/characters/charsheet/frame_bounds.py` | 95 | WHERE each frame of a row strip begins and ends — the charsheet's crop geometry | characters | `characters/charsheet/frame_bounds.py` | moves |
| `agents/characters/charsheet/palette.py` | 235 | Palette extraction + lock — the structural fix for cross-row colour drift | characters | `characters/charsheet/palette.py` | moves |
| `agents/characters/charsheet/pipeline/__init__.py` | 137 | The charsheet pixel pipeline | characters | `characters/charsheet/pipeline/__init__.py` | moves |
| `agents/characters/charsheet/pipeline/compose.py` | 473 | Palette and frame packing (the no-flip chokepoint) and `validate_sheet`. | characters | `characters/charsheet/pipeline/compose.py` | moves |
| `agents/characters/charsheet/pipeline/findings.py` | 90 | The handedness vocabulary | characters | `characters/charsheet/pipeline/findings.py` | moves |
| `agents/characters/charsheet/pipeline/generate.py` | 216 | Generation lanes: the base from the concept, the turnaround, a direction re-roll, and the row strips (reject-and-retry). | characters | `characters/charsheet/pipeline/generate.py` | moves |
| `agents/characters/charsheet/pipeline/geometry.py` | 224 | Charsheet geometry: the chroma field, the pixel budgets, the file prefixes, PNG/RGBA I/O. | characters | `characters/charsheet/geometry.py` | moves |
| `agents/characters/charsheet/pipeline/grounding.py` | 270 | Grounding pixel work: cutout onto magenta, cell framing, the face offset, upscale and pad. | characters | `characters/charsheet/pipeline/grounding.py` | moves |
| `agents/characters/charsheet/pipeline/handedness.py` | 563 | `detect_mirrored_art` — the handedness detector, as phases over one sheet. | characters | `characters/charsheet/pipeline/handedness.py` | moves |
| `agents/characters/charsheet/pipeline/handedness_report.py` | 427 | The operator-facing rendering of a handedness finding | characters | `characters/charsheet/pipeline/handedness_report.py` | moves |
| `agents/characters/charsheet/pipeline/provider.py` | 160 | The ONE provider seam | characters | `characters/charsheet/pipeline/provider.py` | moves |
| `agents/characters/charsheet/pipeline/registration.py` | 459 | Seam and registration arithmetic for the handedness detector, and its measured thresholds. | characters | `characters/charsheet/pipeline/registration.py` | moves |
| `agents/characters/charsheet/prompts.py` | 414 | Prompt builders for 8-way character sheets | characters | `characters/charsheet/prompts.py` | moves |
| `agents/characters/charsheet/revisions.py` | 329 | Generic, filesystem-backed image revision store | characters | `characters/charsheet/revisions.py` | moves |
| `agents/characters/charsheet/spec.py` | 468 | Character-sheet geometry as data — states, directions, rows, sheet size | characters | `characters/charsheet/spec.py` | moves |
| `agents/characters/pet_thumbnail.py` | 34 | A pet's idle-frame portrait for a remote reader | characters | `characters/pet_thumbnail.py` | moves |
| `agents/characters/pets.py` | 295 | `hermes harness pets` | characters | `characters/pets.py` | moves |
| `agents/characters/verbs/__init__.py` | 33 | The character verbs: character-sheet drafts and the installed library, one verb per call | characters | `characters/verbs/__init__.py` | moves |
| `agents/characters/verbs/auto.py` | 366 | `characters auto`: the one-shot autopilot that runs the pipeline steps in order. | characters | `characters/verbs/auto.py` | moves |
| `agents/characters/verbs/commands.py` | 361 | `characters` verbs outside the pipeline steps | characters | `characters/verbs/commands.py` | moves; cut: cut -> agents/characters/verbs/payload_contract.py |
| `agents/characters/verbs/operation.py` | 81 | The `harness characters` generation verbs as typed calls on the running Hermes | characters | `characters/verbs/operation.py` | moves |
| `agents/characters/verbs/payload_contract.py` | 643 | The character payload contract | characters | `characters/verbs/payload_contract.py` | moves |
| `agents/characters/verbs/payloads.py` | 205 | The payload shapes every `characters` verb emits | characters | `characters/verbs/payloads.py` | moves |
| `agents/characters/verbs/steps.py` | 249 | The four pipeline steps (turnaround, approve-direction, rows, compose) and their one-call verbs | characters | `characters/verbs/steps.py` | moves |
| `agents/create/__init__.py` | 17 | The create part of the agents feature | agent-lifecycle | `agent_lifecycle/__init__.py` | moves |
| `agents/create/agent_copy_delete.py` | 281 | Delete an agent copy you made, in one step | agent-lifecycle | `agent_lifecycle/agent_copy_delete.py` | moves |
| `agents/create/agent_create/__init__.py` | 146 | The ONE agent-create sequence, and the policy layer above its stores | agent-lifecycle | `agent_lifecycle/agent_create/__init__.py` | moves |
| `agents/create/agent_create/attempt.py` | 56 | One create attempt's working state, and the typed results its mint steps hand on | agent-lifecycle | `agent_lifecycle/agent_create/attempt.py` | moves |
| `agents/create/agent_create/display_name.py` | 159 | What a new seat is called when the client names none | agent-lifecycle | `agent_lifecycle/agent_create/display_name.py` | moves |
| `agents/create/agent_create/finish.py` | 193 | After the mint: the placement (the second durable write), the reply it shapes, the skills phase, and the `done` receipt and roster announce; or, for an unseated create, the template's answer | agent-lifecycle | `agent_lifecycle/agent_create/finish.py` | moves |
| `agents/create/agent_create/gates.py` | 117 | The refusals a create answers before it writes anything | agent-lifecycle | `agent_lifecycle/agent_create/gates.py` | moves |
| `agents/create/agent_create/mint.py` | 207 | The mint, the first durable write | agent-lifecycle | `agent_lifecycle/agent_create/mint.py` | moves |
| `agents/create/agent_create/outcome.py` | 304 | The create's VOCABULARY and errors (layout sheet agent_create.md §1) | agents |  | stays |
| `agents/create/agent_create/perform.py` | 414 | `perform_agent_create` — the ONE create sequence (`runtime.agent.create`, UC-H1; the argv `harness agent create` was deleted 2026-10-02), and `perform_agent_place` beside it, as :class:`AgentC | agent-lifecycle | `agent_lifecycle/perform.py` | moves |
| `agents/create/agent_create/phases.py` | 590 | The three durable phases one reservation covers, and their read-back | agent-lifecycle | `agent_lifecycle/agent_create/phases.py` | moves |
| `agents/create/agent_create/placement_faults.py` | 73 | The placement-fault table | agent-lifecycle | `agent_lifecycle/agent_create/placement_faults.py` | moves |
| `agents/create/agent_create/placement_id.py` | 78 | The seat's placement id | agent-lifecycle | `agent_lifecycle/agent_create/placement_id.py` | moves |
| `agents/create/agent_create/recovery.py` | 293 | One scoped intent and one owner for a placement across process death | agent-lifecycle | `agent_lifecycle/agent_create/recovery.py` | moves |
| `agents/create/agent_create/request.py` | 309 | What is being asked, and is it well-formed | agent-lifecycle | `agent_lifecycle/agent_create/request.py` | moves |
| `agents/create/agent_create/resume.py` | 144 | What a receipt already on disk means | agent-lifecycle | `agent_lifecycle/agent_create/resume.py` | moves |
| `agents/create/agent_create/roster.py` | 255 | Who may be created: the persona roster, its ids, and the roster check every create door asks before any write (UC-H2) | agents |  | stays |
| `agents/create/agent_create/seat.py` | 221 | An agent instance added to a workspace stands on that workspace's office level | agent-lifecycle | `agent_lifecycle/agent_create/seat.py` | moves |
| `agents/create/agent_create/staff.py` | 433 | Staff a workspace with instances of an agent | agents | `agents/seats/staff.py` | moves; cut: hand-in -> agents/create/agent_create/perform.py; knot -> discussions/run_store.py |
| `agents/create/agent_create_reservations.py` | 354 | Durable creation state for one key under a cross-process lock | agent-lifecycle | `agent_lifecycle/agent_create_reservations.py` | moves |
| `agents/create/agent_duplicate.py` | 209 | Duplicate an agent under a new name, in one step, memory included | agent-lifecycle | `agent_lifecycle/agent_duplicate.py` | moves; cut: cut -> agents/identity/persona_assignments/independent.py |
| `agents/create/agent_profile_create.py` | 100 | An agent's own profile home is made by upstream's one profile creator | agent-lifecycle | `agent_lifecycle/agent_profile_create.py` | moves |
| `agents/create/agent_retire.py` | 508 | The INVERSE of the placement verb | agent-lifecycle | `agent_lifecycle/agent_retire.py` | moves |
| `agents/create/bundled_agents/__init__.py` | 42 | Agents that ship with Eternia | agents |  | stays |
| `agents/create/bundled_agents/catalog.py` | 133 | The agents Eternia ships | agents | `agents/catalog.py` | moves |
| `agents/create/bundled_agents/fold_discovered.py` | 112 | Fold the agent profile discovery found on a shipped agent's profile into the shipped agent | agent-lifecycle | `agent_lifecycle/bundled_agents/fold_discovered.py` | moves |
| `agents/create/bundled_agents/realm.py` | 125 | How a realm carries a shipped agent | agent-lifecycle | `agent_lifecycle/bundled_agents/realm.py` | moves |
| `agents/create/bundled_agents/resolve.py` | 254 | How a record that references a shipped agent reads, saves and shows | agents |  | stays |
| `agents/create/bundled_agents/sort_existing.py` | 177 | Sort the records an install already holds under a shipped agent's id | agent-lifecycle | `agent_lifecycle/bundled_agents/sort_existing.py` | moves; cut: cut -> agents/create/fresh_install_seed.py |
| `agents/create/fresh_install_seed.py` | 127 | The shipped agents every harness root gets at init | agent-lifecycle | `agent_lifecycle/fresh_install_seed.py` | moves |
| `agents/create/persona_seed_defaults.py` | 255 | The `config.yaml` keys hermes seeds into every persona's bound profile | agents | `agents/identity/persona_seed_defaults.py` | moves |
| `agents/identity/__init__.py` | 42 | The identity part of the agents feature | agents |  | stays |
| `agents/identity/account_name.py` | 92 | The signed-in Eternia account's name, for the `{user}` placeholder in an agent's prompt text | agents |  | stays |
| `agents/identity/actions.py` | 390 | Agent Identity offers, their exact targets and their write-side checks | agent-lifecycle | `agent_lifecycle/actions.py` | moves |
| `agents/identity/agent_store.py` | 91 | The agent record's reader and its one writer, moved from the store so the store keeps only the file floor. | agents |  | stays; cut: cut -> agents/create/bundled_agents/resolve.py |
| `agents/identity/edits/__init__.py` | 21 | Identity edits. Contracts describe intents, admission checks them, apply commits them. Profile and instructions own the editor projection and persistent guidance. Settings, copy and receipts keep thei | agents |  | stays |
| `agents/identity/edits/admission.py` | 325 | One review and execution policy for profile changes, including definition file handles. | agent-lifecycle | `agent_lifecycle/edits/admission.py` | moves |
| `agents/identity/edits/apply.py` | 321 | Single checked mutation boundary | agent-lifecycle | `agent_lifecycle/edit_apply.py` | moves |
| `agents/identity/edits/contracts.py` | 80 | Wire vocabulary and the allowlist of reviewable edits | agents |  | stays |
| `agents/identity/edits/copy.py` | 43 | Apply a reviewed change to a full named duplicate without moving the source seat. | agent-lifecycle | `agent_lifecycle/edit_copy.py` | moves |
| `agents/identity/edits/instructions.py` | 48 | Local, version-bound operator guidance | agents |  | stays |
| `agents/identity/edits/profile.py` | 171 | Exact edit subjects and an editor-only projection | agent-lifecycle | `agent_lifecycle/edits/profile.py` | moves |
| `agents/identity/edits/receipts.py` | 125 | Signed short-lived reviews and durable, content-bound edit receipts | agents |  | stays |
| `agents/identity/edits/settings.py` | 493 | Exact-target persistence for agent settings after identity admission | agent-lifecycle | `agent_lifecycle/edits/settings.py` | moves |
| `agents/identity/harness_query/__init__.py` | 45 | The harness query package | chat-actions | `chat_actions/harness_query/__init__.py` | moves |
| `agents/identity/harness_query/core.py` | 326 | The harness query core | chat-actions | `chat_actions/harness_query/core.py` | moves |
| `agents/identity/impact.py` | 115 | Realm and shared profile references for the Agent Identity action decisions | agent-lifecycle | `agent_lifecycle/impact.py` | moves; cut: cut -> realms/membership/realm_verbs.py |
| `agents/identity/instance_catalog.py` | 85 | Client-neutral projection of the existing persona-instance directory | agents | `agents/profiles/instance_catalog.py` | moves |
| `agents/identity/instance_selection.py` | 27 | Verify the installation before opening an explicitly selected instance. | agents |  | stays |
| `agents/identity/instance_working.py` | 33 | Whether each agent is working, as Hermes judges it, read for one agent by its canonical id | agents |  | stays |
| `agents/identity/mission_chat_turn_inputs.py` | 133 | The typed shapes one Mission Control chat turn moves through in `persona_runtime` | agents |  | stays |
| `agents/identity/persona_assignments/__init__.py` | 142 | The persona-assignment package — the package map (program rule 16) | agents |  | stays |
| `agents/identity/persona_assignments/chat_binding.py` | 399 | The chat binding lane | agents |  | stays; cut: cut -> chats/sessions/chat_heads.py; cut -> chats/sessions/persona_chat_durability.py; listener -> agents/agent_create_phases.py |
| `agents/identity/persona_assignments/chat_moves.py` | 145 | Which instance a saved chat has MOVED to — the store-side record of a chat move | agents |  | stays |
| `agents/identity/persona_assignments/detail.py` | 135 | `runtime.persona.instance.detail` | agent-lifecycle | `agent_lifecycle/detail.py` | moves |
| `agents/identity/persona_assignments/errors.py` | 107 | The three refusals the persona-instance store raises | agents |  | stays |
| `agents/identity/persona_assignments/identity.py` | 259 | Persona and persona-instance identity | vocabulary | `vocabulary/persona_identity.py` | moves |
| `agents/identity/persona_assignments/identity_lookup.py` | 89 | The identity lookup: an agent instance id -> its canonical id, as the frame's `identity_map` says | agents |  | stays; cut: cut -> agents/identity/persona_assignments/roster.py |
| `agents/identity/persona_assignments/independent.py` | 419 | Provision the private identity of an explicitly authored agent. | agent-lifecycle | `agent_lifecycle/independent.py` | moves; cut: handin -> realms/sync/sync_admission.py |
| `agents/identity/persona_assignments/instance_kind.py` | 52 | What kind of seat an instance is, read from its id and its agent, never stored | vocabulary | `vocabulary/instance_kind.py` | moves |
| `agents/identity/persona_assignments/lookups.py` | 302 | Identity answers that READ the roster | agents |  | stays |
| `agents/identity/persona_assignments/profile.py` | 74 | Profile-override validation for `update_profile` | agents |  | stays |
| `agents/identity/persona_assignments/profile_writes.py` | 315 | The profile lane: the instance model/skills/effort override write (`update_profile`) and the backing-profile rebind | agents |  | stays |
| `agents/identity/persona_assignments/repair.py` | 255 | Roster repairs: steering edges that name a non-instance token or a missing instance, and chat bindings whose session no longer exists in the session DB | agents |  | stays |
| `agents/identity/persona_assignments/replicate.py` | 323 | The realm-sync replication door onto the roster | realms | `realms/sync/persona_instance_sync/replicate.py` | moves |
| `agents/identity/persona_assignments/retire.py` | 146 | The retire verb: instance end-of-life | agents |  | stays |
| `agents/identity/persona_assignments/retire_archive.py` | 92 | The retired-instance archive layout | agents |  | stays |
| `agents/identity/persona_assignments/retire_office.py` | 86 | The office half of a retire | agents |  | stays |
| `agents/identity/persona_assignments/retire_receipt.py` | 135 | The retire receipt: where a retire's outcome is persisted beside its tombstone, the best-effort write that puts it there, and the never-raising read that a replay answers from (H-H5). | agents |  | stays |
| `agents/identity/persona_assignments/retired_ids.py` | 175 | Which instance ids are retired | agents |  | stays |
| `agents/identity/persona_assignments/roster.py` | 223 | The agent roster as Eternia reads it | agents |  | stays |
| `agents/identity/persona_assignments/scan.py` | 170 | The decode of one stored instance row, and whole-roster reads that must say what they could not read | agents |  | stays |
| `agents/identity/persona_assignments/steering.py` | 366 | The living-graph steering lane | agents |  | stays |
| `agents/identity/persona_assignments/store.py` | 503 | `PersonaInstanceStore` — the persona-instance roster writer (one JSON row per instance under `persona_instances_dir()`) | agents |  | stays; cut: cut -> agents/identity/persona_assignments/identity_lookup.py; cut -> agents/identity/persona_assignments/replicate.py; cut -> agents/identity/persona_assignments/retire.py; cut -> agents/identity/persona_instance_identity.py; knot -> realms/sync/persona_instance_sync/contract.py; listener -> agents/agent_create_phases.py |
| `agents/identity/persona_assignments/summary.py` | 481 | The wire summaries of persona instances and assignments (the roster rows the snapshot and the status lanes ship), the tool-visibility detail, and the token sanitizers every summary field passes throug | agents |  | stays; its tool-visibility, model-selection and in-turn reads are handed in by its callers; cut: handin -> chat_tools/chat_lane_scope.py; handin -> chat_tools/permission_default.py; handin -> chat_tools/tool_permissions.py; handin -> chat_tools/tool_visibility.py; handin -> chats/sessions/persona_chat_session.py |
| `agents/identity/persona_assignments/visibility.py` | 67 | A complete instance roster for one sharing decision, including archived identities. | agents |  | stays |
| `agents/identity/persona_assignments/vocabulary.py` | 45 | The persona-assignment vocabulary | agents |  | stays |
| `agents/identity/persona_instance_changes.py` | 67 | Who hears that an agent's working state may have moved | agents |  | stays |
| `agents/identity/persona_instance_graph_prune.py` | 141 | The reconciler's phase 5 | agents | `agents/identity/persona_assignments/persona_instance_graph_prune.py` | moves |
| `agents/identity/persona_instance_identity.py` | 354 | Persona-instance identity aliases + store reconciliation | agents | `agents/identity/persona_assignments/persona_instance_identity.py` | moves |
| `agents/identity/persona_instance_prune_rules.py` | 489 | Which persona-instance rows are orphans or ghosts of a placement, and which are held | agents |  | stays |
| `agents/identity/persona_lifecycle.py` | 57 | (no docstring; job read from the name: persona lifecycle) | agents |  | stays |
| `agents/identity/persona_runtime.py` | 543 | (no docstring; job read from the name: persona runtime) | turn-engine | `turn_engine/persona_runtime.py` | moves; cut: cut -> chat_turn/engine/profile_runner/runner.py |
| `agents/identity/persona_templates/__init__.py` | 23 | The persona (agent template) rows — the package map (program rule 16) | agents |  | stays |
| `agents/identity/persona_templates/listing.py` | 250 | The agent templates as Eternia reads them | agent-lifecycle | `agent_lifecycle/templates/listing.py` | moves |
| `agents/identity/persona_templates/rows.py` | 262 | The persona (agent template) wire rows | agent-lifecycle | `agent_lifecycle/templates/rows.py` | moves |
| `agents/identity/personas.py` | 363 | (no docstring; job read from the name: personas) | agents |  | stays |
| `agents/identity/progress.py` | 402 | The chat progress sink | turn-engine | `turn_engine/progress.py` | moves |
| `agents/identity/progress_payload.py` | 391 | The progress payload sanitizer | turn-engine | `turn_engine/progress_payload.py` | moves |
| `agents/identity/request_actor.py` | 166 | Who asked for an agent-lifecycle write | agents | `agents/identity/persona_assignments/request_actor.py` | moves |
| `agents/identity/roster.py` | 43 | The persona roster READ | agents |  | stays; cut: cut -> agents/identity/agent_store.py |
| `agents/identity/roster_reach.py` | 61 | The roster offers only agents a message can reach (RT-RELAY-TO-ROSTER-AGENT-WITHOUT-PROFILE) | agents |  | stays |
| `agents/identity/seat_follow.py` | 215 | A seat's office placement and chats name the agent its instance record names | agents |  | stays |
| `agents/identity/skill_repoint.py` | 39 | When a skill moves, every agent that pointed at it follows | agents |  | stays |
| `agents/identity/targets.py` | 281 | Resolve typed agent targets on one install without electing a sibling or borrowing a chat | agents |  | stays |
| `agents/locations.py` | 81 | Where the agents feature keeps its files under the store root | agents |  | stays |
| `agents/profiles/__init__.py` | 22 | The profiles part of the agents feature | agents |  | stays |
| `agents/profiles/agent_file_handles.py` | 171 | Which files an agent wrote this engine names to a device driving it | agents |  | stays |
| `agents/profiles/agent_settings_summary.py` | 58 | An agent's safe settings | agents |  | stays |
| `agents/profiles/instance_busy.py` | 111 | Whether a persona instance is in flight | agents |  | stays |
| `agents/profiles/persona_profile_binding.py` | 330 | Persona ⇄ Hermes-profile binding | agent-lifecycle | `agent_lifecycle/profiles/persona_profile_binding.py` | moves |
| `agents/profiles/persona_profiles.py` | 325 | Persona <-> profile resolution that READS | agents | `agents/identity/persona_profiles.py` | moves |
| `agents/profiles/profile_avatar.py` | 159 | Profile artwork assets | characters | `characters/profile_avatar.py` | moves |
| `agents/profiles/profile_binding_index.py` | 125 | Which Hermes profile each persona is actually bound to, and which side decided | agents |  | stays |
| `agents/profiles/profile_context.py` | 268 | (no docstring; job read from the name: profile context) | agents |  | stays |
| `agents/profiles/profile_model.py` | 150 | An agent's model, held once by its Hermes profile | agents |  | stays |
| `agents/profiles/profile_persona_discovery.py` | 149 | Idempotent, local-only promotion of named Hermes profiles to Personas | agents |  | stays |
| `agents/profiles/profile_readiness.py` | 339 | Whether a profile is ready to run | agents |  | stays |
| `agents/profiles/profile_rebind_report.py` | 219 | What a persona's binding resolves to | agent-lifecycle | `agent_lifecycle/profiles/profile_rebind_report.py` | moves; cut: handin -> realms/sync/realm_sync/artifacts.py |
| `agents/profiles/provider_readiness.py` | 271 | Whether a persona's provider and runtime packages are ready here | agents |  | stays |
| `agents/profiles/readiness_words.py` | 39 | The readiness words: each `READINESS_*` code a readiness row can carry and the issue that pairs one with its line. | agents |  | stays |
| `agents/profiles/skill_readiness.py` | 116 | Whether a persona's skills resolve here | agents |  | stays |
| `agents/subagents/__init__.py` | 32 | Owned projections of Hermes children; the native registry remains the execution owner | agents |  | stays |
| `agents/subagents/child_events.py` | 26 | The bounds a child agent's returned summary and refs are cut to. | agents |  | stays |
| `agents/subagents/commands.py` | 138 | Idempotent receipts for native child commands, never child execution state | agents |  | stays |
| `agents/subagents/completion.py` | 41 | Read only the native missed-steer fact for a previously authorized child | agents |  | stays |
| `agents/subagents/compute.py` | 53 | Use the existing compute observation/control lanes without starting a host. | agents |  | stays |
| `agents/subagents/history.py` | 56 | One owned read projection for native/operator persisted child observations. | agents |  | stays |
| `agents/subagents/history_projection.py` | 89 | Bounded, redacted projections of native results; absent facts stay absent. | agents |  | stays |
| `agents/subagents/history_store.py` | 191 | Read existing native completion/transcript stores and saved trees, without DDL | agents |  | stays |
| `agents/subagents/model.py` | 85 | Subagent inspection protocol shared by native and operator conversations. | agents |  | stays |
| `agents/subagents/native.py` | 211 | Isolated compatibility bridge to upstream child records and owner predicates | agents |  | stays |
| `agents/subagents/operator.py` | 218 | Read children through the exact operator conversation and its recorded DB. | agent-lifecycle | `agent_lifecycle/subagents/operator.py` | moves; cut: cut -> chats/console/operator_session_inspection.py |
| `agents/subagents/output.py` | 35 | Permit complete public event lines from the native bounded live log. | agents |  | stays |
| `agents/subagents/params.py` | 27 | Honored parameter discovery for the operator conversation family | agents |  | stays |
| `agents/subagents/references.py` | 46 | Weak object generations, never a second registry of child execution state. | agents |  | stays |
| `agents/subagents/return_summary.py` | 163 | Return a child agent's distilled summary to the chat it was spawned from (the R3 continuity primitive) | agent-lifecycle | `agent_lifecycle/subagents/return_summary.py` | moves |
| `agents/subagents/settings.py` | 146 | Profile delegation defaults | agents |  | stays |
| `agents/subagents/skill_lends.py` | 124 | Skills lent to a WORKER (a live child agent) | agents |  | stays |
| `agents/subagents/spawning.py` | 97 | The spawning pause of ONE execution host process | agents |  | stays |
| `chat_tools/__init__.py` | 275 | What an agent's turn may use | chat-tools |  | stays |
| `chat_tools/app_functions/__init__.py` | 11 | Eternia's app functions offered to agents as tools, their answers, and who is calling | chat-tools |  | stays |
| `chat_tools/app_functions/launcher_app_function_answers.py` | 155 | What a Launcher app-function answer means to the model (Stage 7, harness half) | chat-tools |  | stays |
| `chat_tools/app_functions/launcher_app_functions.py` | 549 | The Launcher's app functions as agent tools (embedded Harness Stage 7, harness half) | chat-tools |  | stays |
| `chat_tools/app_functions/launcher_invocation.py` | 33 | Runtime-owned placement identity for app-function results; never model input. | chat-tools |  | stays |
| `chat_tools/approval_read_only_code.py` | 259 | Fork seam for `tools/approval_detection.py` | chat-tools |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chat_tools/approval_surface_policy.py` | 96 | Task-scoped approval policy for interactive surfaces (Mission Chat's operator root) | chat-tools |  | stays |
| `chat_tools/bash_resolution_memo.py` | 51 | Fork-owned: a bash that resolved once is not re-probed for every local-backend command | chat-tools |  | stays |
| `chat_tools/bridge_rebinds.py` | 164 | The fork's rebinds of upstream's tool-search bridge functions, each wrapping the upstream function it is handed | chat-tools |  | stays |
| `chat_tools/bundled_toolsets.py` | 232 | The bundled edition's toolset refusal, held at the request seam, and the per-agent opt-in record | chat-tools |  | stays |
| `chat_tools/chat_lane_bundle.py` | 663 | One chat-lane visibility resolve per turn, reused across turns by IDENTITY | chat-tools |  | stays; cut: cut -> console/hud/capability_account.py |
| `chat_tools/chat_lane_defer.py` | 41 | The chat lane's per-persona defer | chat-tools |  | stays |
| `chat_tools/chat_lane_scope.py` | 417 | The chat lane's tool scope | chat-tools |  | stays |
| `chat_tools/chat_lane_skill_index.py` | 51 | Category compaction for the skills lent to a worker. | chat-tools |  | stays |
| `chat_tools/chat_lane_tool_form.py` | 416 | The chat lane's tool form | chat-tools |  | stays |
| `chat_tools/chat_lane_toolsets.py` | 485 | Chat-lane toolset cost policy — the single place that decides which toolsets a conversational (operator-chat / mission-chat) lane is allowed to ship | chat-tools |  | stays |
| `chat_tools/coordinator_permissions.py` | 164 | A coordinator persona's SELF-DECLARED budget — advisory, never authorization | agents | `agents/coordinator_permissions.py` | moves |
| `chat_tools/downstream_schema.py` | 242 | Fork-owned one-line wire descriptions; the full documentation stays in the registry | chat-tools |  | stays |
| `chat_tools/file_version_clocks.py` | 34 | Fork-owned clock check for `tools/builtin/files/tracking.py::_file_version` | chat-tools |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chat_tools/flutter_build_guard.py` | 169 | Refuse an agent `flutter build` that would collide with the operator's live Launcher | chat-tools |  | stays |
| `chat_tools/foreground_watch.py` | 170 | Read-only observation of the foreground commands in flight in THIS process | chat-tools |  | stays |
| `chat_tools/fork_completion_events.py` | 80 | Fork-owned `completion_queue` event types | chat-tools |  | stays |
| `chat_tools/generated_tree_teach.py` | 186 | A generated-document path handed to a host file tool is taught, never routed | chat-tools |  | stays |
| `chat_tools/harness_toolset.py` | 45 | `harness_core` — the ONE toolset an Eternia persona profile declares, defined by the fork | vocabulary | `vocabulary/harness_toolset.py` | moves |
| `chat_tools/long_tool_calls.py` | 575 | Fork-owned long tool calls | chat-tools |  | stays |
| `chat_tools/loop_tool_lifecycles.py` | 287 | Stand-ins for the agent loop's desktop tool lifecycles when the installation does not ship them | chat-tools |  | stays |
| `chat_tools/mcp_job_wake.py` | 448 | Fork-owned MCP job wake | chat-tools |  | stays |
| `chat_tools/mcp_progress_relay.py` | 463 | Fork-owned MCP progress relay | chat-tools |  | stays |
| `chat_tools/never_defer.py` | 174 | The tools that never defer behind tool search | chat-tools |  | stays |
| `chat_tools/path_identity.py` | 281 | The one authority on how a filesystem path may be SPELLED, and on whether two spellings denote the same real file | chat-tools |  | stays |
| `chat_tools/permission_default.py` | 68 | The runtime-wide default chat permission mode | chat-tools |  | stays |
| `chat_tools/permission_operations.py` | 182 | An operator's permission verbs | chat-tools |  | stays |
| `chat_tools/profile_readiness_memo.py` | 103 | A persona's profile readiness, computed once per 15 s and shared by every reader of one build | chat-tools |  | stays |
| `chat_tools/registry_population.py` | 112 | The tool registry, populated on demand | chat-tools |  | stays |
| `chat_tools/registry_probe_accounting.py` | 61 | Availability-probe accounting for `tools.registry` (fork-owned) | chat-tools |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chat_tools/self_repo_guard_vars.py` | 151 | Fork seam for `tools/self_repo_guard.py` | chat-tools |  | stays |
| `chat_tools/terminal_block_class.py` | 95 | A blocked terminal result says which class it is (RT-SAFETY-BLOCK-CLASS-FIELD) | chat-tools |  | stays |
| `chat_tools/terminal_envelope/__init__.py` | 267 | One deterministic, operator-governed decision point for envelope-gated commands | chat-tools |  | stays |
| `chat_tools/terminal_envelope/classes.py` | 186 | The command-class taxonomy | chat-tools |  | stays |
| `chat_tools/terminal_envelope/decision.py` | 292 | The one answer per command | chat-tools |  | stays |
| `chat_tools/terminal_envelope/grants.py` | 152 | The ROOT-config grants table | chat-tools |  | stays |
| `chat_tools/terminal_envelope/receipts.py` | 353 | The receipts: where a governed decision is written, and what the tool result carries | chat-tools |  | stays |
| `chat_tools/terminal_envelope/records.py` | 253 | The typed records and their vocabulary | chat-tools |  | stays |
| `chat_tools/terminal_envelope_explain.py` | 192 | Operator-facing explanation of the terminal safety envelope for one persona | chat-tools |  | stays |
| `chat_tools/terminal_pinned_hermes.py` | 73 | Fork-owned: an agent's terminal runs the `hermes` of the code that is serving it | chat-tools |  | stays |
| `chat_tools/terminal_policy.py` | 238 | The terminal tool's gate | chat-tools |  | stays |
| `chat_tools/terminal_timeout.py` | 29 | Tell the agent when a local Windows terminal timeout leaves the outcome uncertain. | chat-tools |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chat_tools/terminal_wait_ceiling.py` | 63 | Downstream process-registry policy | chat-tools |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chat_tools/tool_blocks.py` | 207 | A run's blocked tools, enforced through upstream's plugin surface instead of core edits | chat-tools |  | stays |
| `chat_tools/tool_defs_observability.py` | 70 | Fork-owned half of `model_tools.get_tool_definitions` | chat-tools |  | stays |
| `chat_tools/tool_describe.py` | 99 | The always-present `tool_describe` tool, the in-session describe index and the top hits' parameters. | chat-tools |  | stays |
| `chat_tools/tool_full_descriptions.py` | 37 | The full descriptions `tool_describe` serves for the fork tools whose wire text is a brief | chat-tools |  | stays |
| `chat_tools/tool_names.py` | 132 | The tools of a set of toolsets, the tools that cross the mutation boundary, and the schema token estimate | chat-tools |  | stays |
| `chat_tools/tool_permissions.py` | 411 | Chat-scoped tool permissions | chat-tools |  | stays |
| `chat_tools/tool_surface.py` | 534 | The cost layer: which schemas RIDE a turn, and for every name that does not, the one rule that moved it | chat-tools |  | stays |
| `chat_tools/tool_visibility.py` | 543 | (no docstring; job read from the name: tool visibility) | chat-tools |  | stays |
| `chat_tools/toolset_census.py` | 111 | The census: toolsets a loaded PLUGIN registered that no persona's declaration names | chat-tools |  | stays |
| `chat_tools/toolset_manifest.py` | 139 | Answer toolset NAMES from the committed artifact — importing no registrar module | vocabulary | `vocabulary/toolset_manifest.py` | moves |
| `chat_tools/toolset_names.py` | 115 | Toolset NAMES of a declaration, composites expanded (moved out of `toolsets.py`, lane PF-3) | vocabulary | `vocabulary/toolset_names.py` | moves |
| `chat_tools/toolset_scan.py` | 194 | Read literal registration tables without importing or executing tool code. | chat-tools |  | stays |
| `chat_tools/turn_defer.py` | 42 | A turn's own defer set | chat-tools |  | stays |
| `chat_turn/__init__.py` | 666 | Runs one reply from an agent | chat-turn |  | stays |
| `chat_turn/engine/__init__.py` | 166 | The turn itself: accepts a message, runs the turn once, queues sends while a chat is busy, steers, stops and budgets it, and pushes when it settles | turn-engine | `turn_engine/__init__.py` | moves |
| `chat_turn/engine/agent_commit_attribution.py` | 64 | Name the agent and turn on every commit a persona turn makes (RT-AGENT-COMMIT-ATTRIBUTION) | turn-engine | `turn_engine/agent_commit_attribution.py` | moves |
| `chat_turn/engine/background_completion.py` | 31 | Background-process completion policy the eternia-harness plugin applies at spawn | turn-engine | `turn_engine/background_completion.py` | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chat_turn/engine/chat_actor_construction_spans.py` | 178 | The construction ledger | chat-turn | `chat_turn/chat_actor_construction_spans.py` | moves |
| `chat_turn/engine/chat_frame_emitter.py` | 321 | What a chat turn streams | turn-engine | `turn_engine/chat_frame_emitter.py` | moves |
| `chat_turn/engine/chat_frame_side_frames.py` | 98 | A chat turn's presentation-only side frames | turn-engine | `turn_engine/chat_frame_side_frames.py` | moves |
| `chat_turn/engine/chat_frame_text.py` | 139 | A chat turn's reply text | turn-engine | `turn_engine/chat_frame_text.py` | moves |
| `chat_turn/engine/chat_frame_tools.py` | 274 | A chat turn's tool elements | turn-engine | `turn_engine/chat_frame_tools.py` | moves |
| `chat_turn/engine/chat_goal.py` | 347 | The goal door — upstream's `GoalManager` on a persona chat root (dispatcher plan §5, stage B3) | chat-actions | `chat_actions/chat_goal.py` | moves; cut: handin -> work/boards/work_store/reasons.py |
| `chat_turn/engine/chat_goal_loop.py` | 204 | A chat's standing goal, continued turn by turn | chat-actions | `chat_actions/chat_goal_loop.py` | moves; cut: handin -> work/boards/work_store/receipts.py |
| `chat_turn/engine/chat_observation_policy.py` | 19 | Hermes-owned guidance for observing admitted work and retrying a busy root | chat-turn | `chat_turn/chat_observation_policy.py` | moves |
| `chat_turn/engine/chat_root_send_queue.py` | 335 | Operator sends accepted while their chat root was busy, run in arrival order | chat-turn | `chat_turn/chat_root_send_queue.py` | moves |
| `chat_turn/engine/chat_root_send_runner.py` | 438 | The serve's queued-send runner | dispatch | `dispatch/queued_send_runner.py` | moves |
| `chat_turn/engine/chat_sends.py` | 97 | The three chat sends as typed values | turn-engine | `turn_engine/chat_sends.py` | moves |
| `chat_turn/engine/chat_text.py` | 12 | Full-body text shared by spoken replies and persisted persona messages. | turn-engine | `turn_engine/chat_text.py` | moves |
| `chat_turn/engine/chat_turn.py` | 687 | The chat-turn SERVICE behind `runtime.chat.message` / `runtime.chat.steer` | turn-engine | `turn_engine/chat_turn.py` | moves; cut: cut -> chat_turn/engine/first_send_start.py; listener -> chats/sessions/home_next_chat.py |
| `chat_turn/engine/chat_turn_presence.py` | 283 | A chat turn publishes its own START and END on the stream lane | turn-engine | `turn_engine/chat_turn_presence.py` | moves |
| `chat_turn/engine/chat_turn_redo.py` | 48 | Redo a delivered reply on another model, once, without moving the chat's model (RT-CHAT-TURN-MODEL-AND-REDO) | chat-turn | `chat_turn/chat_turn_redo.py` | moves |
| `chat_turn/engine/chat_turn_reservations.py` | 579 | One durable accept decision per sender id, shared by every chat-turn RPC | chat-turn | `chat_turn/chat_turn_reservations.py` | moves |
| `chat_turn/engine/chat_turn_settles.py` | 635 | The settle-push outbox | chat-turn | `chat_turn/chat_turn_settles.py` | moves |
| `chat_turn/engine/chat_verb_names.py` | 51 | The chat-turn verbs' method names and the refusal a chat-turn request raises, spelled once | chat-turn | `chat_turn/chat_verb_names.py` | moves |
| `chat_turn/engine/clarify_waiting.py` | 103 | Whether a chat's open question still waits for the operator (MC-A-QUESTION-THE-CHAT-MOVED-PAST-STILL-WAITS-FOR-YOUR-ANSWER) | chat-actions | `chat_actions/clarify_waiting.py` | moves |
| `chat_turn/engine/default_scope.py` | 193 | The install's default scope | workspaces | `workspaces/manage/default_scope.py` | moves |
| `chat_turn/engine/first_send_start.py` | 451 | The first send's start | chat-open | `chat_open/first_send_start.py` | moves |
| `chat_turn/engine/first_turn_warmup.py` | 339 | Pay a chat actor's first-turn-only costs on the prewarm thread | turn-context | `turn_context/first_turn_warmup.py` | moves |
| `chat_turn/engine/gateway/__init__.py` | 21 | The turn engine's native-gateway modules, out of upstream's `tui_gateway/` | operator-turn | `operator_turn/gateway/__init__.py` | moves |
| `chat_turn/engine/gateway/answer_receipts.py` | 38 | Bounded acknowledgements; no answers or reusable secret hashes are retained. | operator-turn | `operator_turn/gateway/answer_receipts.py` | moves |
| `chat_turn/engine/gateway/compute_model_selection.py` | 33 | Apply idle model changes in the existing compute owner and return its receipt. | operator-turn | `operator_turn/gateway/compute_model_selection.py` | moves |
| `chat_turn/engine/gateway/contracts_recovery.py` | 107 | Observation-only recovery of a native execution and its replay position. | operator-turn | `operator_turn/gateway/contracts_recovery.py` | moves |
| `chat_turn/engine/gateway/execution_result.py` | 15 | Bounded public completion receipt, owned by the native execution journal. | operator-turn | `operator_turn/gateway/execution_result.py` | moves |
| `chat_turn/engine/gateway/inflight_recovery.py` | 41 | Segment boundaries on the existing inflight text, not another event history. | operator-turn | `operator_turn/gateway/inflight_recovery.py` | moves |
| `chat_turn/engine/gateway/recovery_history.py` | 116 | Bounded delivery of the native display projection, without a second history store. | operator-turn | `operator_turn/gateway/recovery_history.py` | moves |
| `chat_turn/engine/gateway/recovery_history_delivery.py` | 96 | Disposable, seekable delivery of an already projected native history. | operator-turn | `operator_turn/gateway/recovery_history_delivery.py` | moves |
| `chat_turn/engine/gateway/session_attachments.py` | 32 | The native gateway's session table, as an in-process peer reads and releases its attachments | operator-turn | `operator_turn/gateway/session_attachments.py` | moves |
| `chat_turn/engine/gateway/session_execution.py` | 230 | Execution evidence on native sessions; SessionDB remains the durable owner. | operator-turn | `operator_turn/gateway/session_execution.py` | moves |
| `chat_turn/engine/gateway/session_info_scope.py` | 34 | A chat's `session.info` is built under that chat's own profile scope, whoever asks for it | operator-turn | `operator_turn/gateway/session_info_scope.py` | moves |
| `chat_turn/engine/gateway/session_recovery.py` | 96 | Recovery reads the native session, history and requests under their existing owners. | operator-turn | `operator_turn/gateway/session_recovery.py` | moves |
| `chat_turn/engine/gateway/session_retirement.py` | 69 | Release a settled native session, never infer that uncertain work has ended. | operator-turn | `operator_turn/gateway/session_retirement.py` | moves |
| `chat_turn/engine/gateway/ssh_remote_cwd.py` | 29 | An ssh profile's REMOTE working directory is a POSIX path, whatever host the gateway runs on | operator-turn | `operator_turn/gateway/ssh_remote_cwd.py` | moves |
| `chat_turn/engine/idle_turn_keeper.py` | 286 | h-idle-turn: the first turn after an idle pause reads warm memos and rides a warm socket (2026-10-07) | chat-turn | `chat_turn/idle_turn_keeper.py` | moves |
| `chat_turn/engine/live_turns.py` | 541 | Live chat turns in THIS process | chat-turn | `chat_turn/live_turns.py` | moves |
| `chat_turn/engine/message_admission.py` | 53 | Admit a chat message id | turn-engine | `turn_engine/message_admission.py` | moves |
| `chat_turn/engine/mission_chat_actor_reuse_key.py` | 203 | The resident actor's reuse key | turn-context | `turn_context/mission_chat_actor_reuse_key.py` | moves |
| `chat_turn/engine/mission_chat_clarify.py` | 145 | Non-blocking `clarify` bridge for the Mission Control operator/relay lane | turn-context | `turn_context/mission_chat_clarify.py` | moves |
| `chat_turn/engine/mission_chat_door.py` | 120 | The runtime's door onto the mission-chat turn (program ruling Q10) | turn-engine | `turn_engine/mission_chat_door.py` | moves |
| `chat_turn/engine/mission_chat_finalization.py` | 165 | A mission-chat turn's bookkeeping after its reply | turn-engine | `turn_engine/mission_chat_finalization.py` | moves |
| `chat_turn/engine/mission_chat_outcome.py` | 587 | Mission-chat turn OUTCOME vocabulary — `execution_state` / `error_kind` | chat-turn | `chat_turn/mission_chat_outcome.py` | moves |
| `chat_turn/engine/mission_chat_persona.py` | 37 | Which persona a mission-chat target names — the runtime's own resolver | turn-context | `turn_context/mission_chat_persona.py` | moves |
| `chat_turn/engine/mission_chat_phase_hooks.py` | 127 | The phase marks' process-wide hooks | turn-context | `turn_context/mission_chat_phase_hooks.py` | moves |
| `chat_turn/engine/mission_chat_phase_vocabulary.py` | 232 | The `phases` block's closed vocabulary | chat-turn | `chat_turn/mission_chat_phase_vocabulary.py` | moves |
| `chat_turn/engine/mission_chat_phases.py` | 358 | Per-turn phase spans for one Mission Control chat turn (turn record v3) | turn-context | `turn_context/mission_chat_phases.py` | moves |
| `chat_turn/engine/mission_chat_prompts.py` | 307 | The Mission Control chat lane's system-prompt text | turn-context | `turn_context/mission_chat_prompts.py` | moves |
| `chat_turn/engine/mission_chat_skill_preload.py` | 154 | The turn's skill preload | turn-context | `turn_context/mission_chat_skill_preload.py` | moves |
| `chat_turn/engine/mission_chat_slots.py` | 91 | The handlers the CLI binds onto the mission-chat door, one table per process | turn-engine | `turn_engine/mission_chat_slots.py` | moves |
| `chat_turn/engine/mission_chat_steer.py` | 507 | (no docstring; job read from the name: mission chat steer) | turn-engine | `turn_engine/mission_chat_steer.py` | moves |
| `chat_turn/engine/mission_chat_tail_roster.py` | 137 | The volatile tail's roster | turn-context | `turn_context/mission_chat_tail_roster.py` | moves |
| `chat_turn/engine/mission_chat_turn_context.py` | 424 | Everything one mission-chat turn must KNOW, assembled in one testable place | turn-context | `turn_context/mission_chat_turn_context.py` | moves |
| `chat_turn/engine/mission_chat_turn_plan.py` | 105 | Everything a mission-chat turn resolved before it started writing | turn-context | `turn_context/mission_chat_turn_plan.py` | moves |
| `chat_turn/engine/mission_chat_turn_resolvers.py` | 242 | The impure seams one mission-chat turn's context is assembled through, each bound to its ONE authority | turn-context | `turn_context/mission_chat_turn_resolvers.py` | moves |
| `chat_turn/engine/mission_chat_turn_timing.py` | 232 | The turn's own timing split on the wire | chat-turn | `chat_turn/mission_chat_turn_timing.py` | moves |
| `chat_turn/engine/mission_chat_turns/__init__.py` | 100 | The chat-turn journal — one file per chat session (the package map, rule 16) | chat-turn | `chat_turn/mission_chat_turns/__init__.py` | moves |
| `chat_turn/engine/mission_chat_turns/journal.py` | 420 | The journal's five writes — persist, transition, resolve, stop, mark stale | chat-turn | `chat_turn/mission_chat_turns/journal.py` | moves |
| `chat_turn/engine/mission_chat_turns/journal_metadata.py` | 495 | The journal metadata whitelist | chat-turn | `chat_turn/mission_chat_turns/journal_metadata.py` | moves |
| `chat_turn/engine/mission_chat_turns/plan_fields.py` | 110 | The tool element's bounded scalars | chat-turn | `chat_turn/mission_chat_turns/plan_fields.py` | moves |
| `chat_turn/engine/mission_chat_turns/reads.py` | 291 | The journal's reads — one element list, one record, a session's records, the in-flight scans | chat-turn | `chat_turn/mission_chat_turns/reads.py` | moves |
| `chat_turn/engine/mission_chat_turns/records.py` | 257 | The durable record shape | chat-turn | `chat_turn/mission_chat_turns/records.py` | moves |
| `chat_turn/engine/mission_chat_turns/states.py` | 389 | The turn-lifecycle vocabulary | chat-turn | `chat_turn/states.py` | moves |
| `chat_turn/engine/mission_chat_turns/storage.py` | 344 | The turn store on disk | chat-turn | `chat_turn/mission_chat_turns/storage.py` | moves |
| `chat_turn/engine/mission_chat_workdir.py` | 385 | Repo grounding for a mission-chat turn — which directory the turn runs in | chat-turn | `chat_turn/mission_chat_workdir.py` | moves |
| `chat_turn/engine/mission_chat_workdir_words.py` | 52 | The words a mission-chat workdir receipt speaks | chat-turn | `chat_turn/mission_chat_workdir_words.py` | moves |
| `chat_turn/engine/mission_chat_workspace_context.py` | 128 | The turn's workspace facts | turn-context | `turn_context/mission_chat_workspace_context.py` | moves |
| `chat_turn/engine/operator_agent_build.py` | 60 | The one builder of an operator chat's agent | operator-turn | `operator_turn/operator_agent_build.py` | moves |
| `chat_turn/engine/operator_execution.py` | 150 | Execution-scoped control through the existing operator admission receipt. | operator-turn | `operator_turn/operator_execution.py` | moves; cut: listener -> work/boards/work_store/goal_turns.py |
| `chat_turn/engine/operator_files.py` | 230 | Reviewed files on the operator chat send | chat-turn | `chat_turn/operator_files.py` | moves |
| `chat_turn/engine/operator_gateway_door.py` | 262 | The fork seams the gateway calls on an operator chat | operator-turn | `operator_turn/operator_gateway_door.py` | moves |
| `chat_turn/engine/operator_gateway_goal.py` | 115 | The operator chat's goal on the turn engine | turn-context | `turn_context/operator_gateway_goal.py` | moves |
| `chat_turn/engine/operator_gateway_records.py` | 90 | The records an operator chat's gateway turn shares | chat-turn | `chat_turn/operator_gateway_records.py` | moves |
| `chat_turn/engine/operator_gateway_session.py` | 249 | An operator chat's gateway session | operator-turn | `operator_turn/operator_gateway_session.py` | moves |
| `chat_turn/engine/operator_gateway_turn.py` | 104 | The operator chat's turn, run on the serve's in-process gateway engine (one turn engine) | operator-turn | `operator_turn/operator_gateway_turn.py` | moves |
| `chat_turn/engine/operator_harness_notice.py` | 98 | Keep harness notices out of an operator chat's turns, and stop one delivery repeating into a chat | operator-turn | `operator_turn/operator_harness_notice.py` | moves |
| `chat_turn/engine/operator_images.py` | 212 | Pasted images on the operator chat send | chat-turn | `chat_turn/operator_images.py` | moves |
| `chat_turn/engine/operator_message.py` | 38 | Admission for operator-authored text, shared by RPC, CLI and steer. | chat-turn | `chat_turn/operator_message.py` | moves |
| `chat_turn/engine/operator_turn_actor.py` | 149 | The operator chat's actor (its gateway session) | operator-turn | `operator_turn/operator_turn_actor.py` | moves |
| `chat_turn/engine/operator_turn_agent.py` | 199 | The operator turn's agent | operator-turn | `operator_turn/operator_turn_agent.py` | moves |
| `chat_turn/engine/operator_turn_bounds.py` | 113 | The operator turn's declared bounds before its agent exists | operator-turn | `operator_turn/operator_turn_bounds.py` | moves |
| `chat_turn/engine/operator_turn_conversation.py` | 194 | The operator turn's conversation, unbounded or under the wall | operator-turn | `operator_turn/operator_turn_conversation.py` | moves |
| `chat_turn/engine/operator_turn_policy.py` | 283 | The operator chat's turn policy, run by the serve's one turn engine (`tui_gateway`) | operator-turn | `operator_turn/operator_turn_policy.py` | moves |
| `chat_turn/engine/operator_turn_runtime.py` | 403 | The operator chat's turn runtime on the gateway engine | operator-turn | `operator_turn/operator_turn_runtime.py` | moves |
| `chat_turn/engine/operator_turn_scopes.py` | 89 | The operator turn's whole-run scope stack | operator-turn | `operator_turn/operator_turn_scopes.py` | moves |
| `chat_turn/engine/peer_turn_cancel.py` | 78 | `peer.agent_chat.cancel`'s owner side | turn-engine | `turn_engine/peer_turn_cancel.py` | moves |
| `chat_turn/engine/persona_chat_events.py` | 249 | What a chat turn tells the outside besides its frames | turn-engine | `turn_engine/persona_chat_events.py` | moves |
| `chat_turn/engine/persona_prewarm_hook.py` | 41 | The persona prewarm a send asks for, as a hook the serve wires at start-up | turn-engine | `turn_engine/persona_prewarm_hook.py` | moves |
| `chat_turn/engine/persona_turn_binding.py` | 63 | The bound persona turn's wire-tool receipt | operator-turn | `operator_turn/persona_turn_binding.py` | moves |
| `chat_turn/engine/preparation_reads.py` | 84 | An explicit request-preparation snapshot of the persona instances; authority always uses fresh readers | turn-context | `turn_context/preparation_reads.py` | moves |
| `chat_turn/engine/prewarmed_system_prompt.py` | 243 | The system prompt a chat-actor prewarm builds, and the first turn that adopts it | turn-context | `turn_context/prewarmed_system_prompt.py` | moves |
| `chat_turn/engine/profile_runner/__init__.py` | 108 | The profile runner — one agent run under a profile's runtime (the package map, rule 16) | operator-turn | `operator_turn/profile_runner/__init__.py` | moves |
| `chat_turn/engine/profile_runner/budget.py` | 290 | Run budgets: the wall-budget checkpoint, the tool-call guard, result-budget enforcement and the budget-pressure warning. | operator-turn | `operator_turn/profile_runner/budget.py` | moves |
| `chat_turn/engine/profile_runner/chat_compaction_receipt.py` | 147 | When this chat root compacts | operator-turn | `operator_turn/profile_runner/chat_compaction_receipt.py` | moves |
| `chat_turn/engine/profile_runner/dispatch_payloads.py` | 68 | Agent-chat dispatch payload fields | operator-turn | `operator_turn/profile_runner/dispatch_payloads.py` | moves |
| `chat_turn/engine/profile_runner/errors.py` | 54 | Profile admission, native execution and budget failures. | chat-turn | `chat_turn/run_errors.py` | moves |
| `chat_turn/engine/profile_runner/mcp_lane.py` | 121 | The MCP admission lane's in-run notices | operator-turn | `operator_turn/profile_runner/mcp_lane.py` | moves |
| `chat_turn/engine/profile_runner/model_input_observability.py` | 282 | The model-input record | operator-turn | `operator_turn/profile_runner/model_input_observability.py` | moves |
| `chat_turn/engine/profile_runner/models.py` | 198 | `AgentRunRequest` and `AgentRunResult` — what a run is asked and what it answers. | chat-turn | `chat_turn/models.py` | moves |
| `chat_turn/engine/profile_runner/operator_redaction.py` | 396 | The operator-facing scrubbers | chat-turn | `chat_turn/operator_redaction.py` | moves |
| `chat_turn/engine/profile_runner/progress.py` | 291 | The progress adapter: agent callbacks -> progress payloads (the `callback_event` routing lives here). | operator-turn | `operator_turn/profile_runner/progress.py` | moves |
| `chat_turn/engine/profile_runner/prompt_surface_accounting.py` | 218 | What this turn's request is made of, measured | operator-turn | `operator_turn/profile_runner/prompt_surface_accounting.py` | moves |
| `chat_turn/engine/profile_runner/runner.py` | 403 | `ProfileAgentRunner` — the operator lane's caller of a Mission Control chat turn | operator-turn | `operator_turn/runner.py` | moves |
| `chat_turn/engine/profile_runner/status.py` | 147 | Request timing and the profile status callback, the profile binding lookup, and the small numeric coercions they use. | operator-turn | `operator_turn/profile_runner/status.py` | moves |
| `chat_turn/engine/profile_runner/system_prompt_sections.py` | 123 | System-prompt section receipts | operator-turn | `operator_turn/profile_runner/system_prompt_sections.py` | moves |
| `chat_turn/engine/profile_runner/tool_payloads.py` | 560 | Tool started/finished and dev-work payloads, patch-mode and file-label fields, the todo-state payload, and the safe label/exit-code/summary coercions. | operator-turn | `operator_turn/profile_runner/tool_payloads.py` | moves |
| `chat_turn/engine/profile_runner/workdir.py` | 378 | The run's working directory and the in-flight run census (one lock, one counter, one writer). | operator-turn | `operator_turn/profile_runner/workdir.py` | moves |
| `chat_turn/engine/prompt_guidance.py` | 177 | Stable downstream tool guidance, independent of upstream prompt layout | turn-context | `turn_context/prompt_guidance.py` | moves |
| `chat_turn/engine/provider_refusal_verdict.py` | 335 | A provider's own verdict on a request it declined to run, read off the typed error it left | providers | `providers/provider_refusal_verdict.py` | moves |
| `chat_turn/engine/qa_turn_overrides.py` | 120 | QA-only per-turn limit overrides (RT-QA-TURN-LIMIT-OVERRIDES) | turn-context | `turn_context/qa_turn_overrides.py` | moves |
| `chat_turn/engine/reply_cut_off.py` | 63 | Whether a reply stopped short, and why | chat-turn | `chat_turn/reply_cut_off.py` | moves |
| `chat_turn/engine/repo_context.py` | 417 | (no docstring; job read from the name: repo context) | turn-context | `turn_context/repo_context.py` | moves |
| `chat_turn/engine/resident_chat_agent.py` | 68 | Reset a resident persona chat agent's turn-local state between turns, keeping its conversation | operator-turn | `operator_turn/resident_chat_agent.py` | moves |
| `chat_turn/engine/run_budget.py` | 473 | ONE per-run budget authority — "what bounded this turn?", answered once | chat-turn | `chat_turn/run_budget.py` | moves |
| `chat_turn/engine/run_context.py` | 134 | The run's context-local process facts | chat-turn | `chat_turn/run_context.py` | moves |
| `chat_turn/engine/send_runner_wake.py` | 20 | The queued-send runner's wake | turn-engine | `turn_engine/send_runner_wake.py` | moves |
| `chat_turn/engine/surface_prompt_note.py` | 130 | A changed surface prompt reaches the model on its own turn (RT-SURFACE-INSTRUCTIONS-FROZEN-AT-A-CHATS-FIRST-TURN) | turn-context | `turn_context/surface_prompt_note.py` | moves |
| `chat_turn/engine/thinking_echo.py` | 62 | The reply echo: a thinking summary that only repeats the reply it came with is not reasoning | chat-turn | `chat_turn/thinking_echo.py` | moves |
| `chat_turn/engine/title_upgrade_defer.py` | 78 | h-title-defer: a turn's title upgrade starts at its `request_sent`, never before (2026-10-06) | turn-engine | `turn_engine/title_upgrade_defer.py` | moves |
| `chat_turn/engine/tool_call_outcome.py` | 31 | How a finished tool call ended, carried from one record of it to the next | chat-turn | `chat_turn/tool_call_outcome.py` | moves |
| `chat_turn/engine/tool_heartbeat.py` | 226 | The chat stream's `tool.progress` heartbeat | turn-engine | `turn_engine/tool_heartbeat.py` | moves |
| `chat_turn/engine/turn_activity.py` | 452 | Is a chat turn ADMITTED right now? One counter, one authority | turn-engine | `turn_engine/turn_activity.py` | moves |
| `chat_turn/engine/turn_attendance.py` | 59 | Whether a person is reading the Mission Control chat turn that is running (RT-MC-TURN-READS-UNATTENDED) | turn-engine | `turn_engine/turn_attendance.py` | moves |
| `chat_turn/engine/turn_budget.py` | 319 | Wall-clock turn budget — one authority for a mission-chat turn's time window | chat-turn | `chat_turn/turn_budget.py` | moves |
| `chat_turn/engine/turn_failure_classification.py` | 139 | Name a failed mission-chat turn | turn-engine | `turn_engine/turn_failure_classification.py` | moves |
| `chat_turn/engine/turn_interruption_note.py` | 41 | A message that cut off the agent's spoken reply tells the model so, on that turn only (RT-FU-ETERNIAS-AGENT-CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES) | turn-engine | `turn_engine/turn_interruption_note.py` | moves |
| `chat_turn/engine/turn_lock_wait.py` | 48 | The `turn_root_lock_wait` receipt | chat-turn | `chat_turn/turn_lock_wait.py` | moves |
| `chat_turn/engine/turn_pipeline/__init__.py` | 38 | The turn's admit, run and settle pipeline | turn-engine | `turn_engine/turn_pipeline/__init__.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_admission.py` | 365 | Answers a send that lost the chat-root lease | turn-engine | `turn_engine/turn_pipeline/chat_admission.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_history_writes.py` | 560 | The ONE write path for a persona chat row | turn-engine | `turn_engine/turn_pipeline/chat_history_writes.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_reply_stamps.py` | 106 | Stamps on a reply payload | turn-engine | `turn_engine/turn_pipeline/chat_reply_stamps.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_request.py` | 415 | Mission-chat request validation and refusal payloads | turn-engine | `turn_engine/turn_pipeline/chat_request.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_send_queue.py` | 146 | Accept and queue an operator send whose chat root is busy — never refuse it | turn-engine | `turn_engine/turn_pipeline/chat_send_queue.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_target.py` | 190 | Persona resolution and the mission-chat target decision; auto-title | turn-engine | `turn_engine/turn_pipeline/chat_target.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_anchor.py` | 323 | Which chat a `mission chat message` turn targets and who is asking | turn-engine | `turn_engine/turn_pipeline/chat_turn_anchor.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/__init__.py` | 250 | The run-and-commit half of a mission-chat turn | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/__init__.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/admit.py` | 689 | `TurnCommit` phases before the context is built | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/admit.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/context.py` | 319 | `TurnCommit` phases `context_built` and `observability_built` | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/context.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/leftover_steer.py` | 322 | A steer the turn finished before absorbing becomes this chat root's next turn | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/leftover_steer.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/run.py` | 391 | `TurnCommit` phases from `context_built` to `stream_done` | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/run.py` | moves; cut: listener -> chats/workspace_shared/workspace_chat_turn_end.py |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/settle.py` | 587 | `TurnCommit` phases after the model returns or raises | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/settle.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/settle_failure.py` | 292 | `TurnCommit` phases for a raised run | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/settle_failure.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/stopped.py` | 140 | `TurnCommit`'s settle for a run that RETURNED but is not a reply | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/stopped.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/stream.py` | 313 | `TurnCommit` phases `emitter_created` and `write_ahead` | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/stream.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_commit/turn_record.py` | 73 | A chat turn's admission record | turn-engine | `turn_engine/turn_pipeline/chat_turn_commit/turn_record.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_instruments.py` | 213 | Reads the turn's receipt instruments | turn-engine | `turn_engine/turn_pipeline/chat_turn_instruments.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_message.py` | 171 | `mission chat message` | turn-engine | `turn_engine/turn_pipeline/chat_turn_message.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_root.py` | 330 | The chat root a `mission chat message` turn writes | turn-engine | `turn_engine/turn_pipeline/chat_turn_root.py` | moves |
| `chat_turn/engine/turn_pipeline/chat_turn_setup.py` | 173 | Sets what one turn handler runs under | turn-engine | `turn_engine/turn_pipeline/chat_turn_setup.py` | moves; cut: cut -> running_work/dispatch/dispatch_delivery/drain.py |
| `chat_turn/engine/turn_pipeline/chat_turn_target.py` | 366 | Which persona and instance a mission-chat turn runs as, and whether its relay chain lets it run | turn-engine | `turn_engine/turn_pipeline/chat_turn_target.py` | moves |
| `chat_turn/engine/turn_reasoning.py` | 44 | The reasoning effort a chat turn's agent sends, and the receipt saying where it came from | turn-context | `turn_context/turn_reasoning.py` | moves |
| `chat_turn/engine/turn_request.py` | 78 | Who asked for one chat turn | turn-engine | `turn_engine/turn_request.py` | moves |
| `chat_turn/engine/turn_secrets.py` | 90 | Turn-scoped secrets held in the serve process, never in argv (RT-COURSE-TURN-SECRETS) | turn-context | `turn_context/turn_secrets.py` | moves |
| `chat_turn/engine/turn_stop.py` | 199 | Stop on a running reply, ONE function for every door and every starter (`RT-STOP-REACHES-EVERY-RUNNING-REPLY-THROUGH-ONE-SEAM`) | turn-engine | `turn_engine/turn_stop.py` | moves; cut: cut -> running_work/running/cancel.py; listener -> work/boards/work_store/goal_turns.py |
| `chat_turn/engine/user_row_marker.py` | 70 | Stage a turn's user message so the row the runtime writes for it carries the turn's marker | chat-turn | `chat_turn/user_row_marker.py` | moves |
| `chat_turn/engine/voice_call_rules.py` | 96 | Hermes's voice-call rules for a client that owns its own microphone (RT-FU-ETERNIAS-AGENT-CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES) | turn-context | `turn_context/voice_call_rules.py` | moves |
| `chat_turn/engine/volatile_tail.py` | 334 | The runtime-context envelope's VOLATILE TAIL, as a registered, budgeted value object | turn-context | `turn_context/volatile_tail.py` | moves |
| `chat_turn/locations.py` | 146 | Where a chat turn keeps its files under the store root | chat-turn |  | stays |
| `chat_turn/record/__init__.py` | 17 | What a turn left behind | chat-turn |  | stays |
| `chat_turn/record/patch_diff_artifacts.py` | 234 | Local diff artifacts for patch tool calls | chat-turn |  | stays |
| `chat_turn/record/summary_call_usage.py` | 194 | The iteration-summary call's usage, read at the HTTP client the fork already hooks | chat-turn |  | stays |
| `chat_turn/record/tool_turn_history.py` | 161 | (no docstring; job read from the name: tool turn history) | chat-turn |  | stays |
| `chat_turn/record/turn_outcome.py` | 214 | What one persona turn left behind | chat-turn |  | stays |
| `chat_turn/record/turn_outcome_hook.py` | 124 | The `post_tool_call` hook that folds a turn's terminal calls and file writes into its bound record | chat-turn |  | stays |
| `chat_turn/record/turn_token_budget.py` | 215 | A token and provider-call ceiling for ONE turn, checked between provider calls | chat-turn |  | stays |
| `chat_turn/record/turn_usage.py` | 146 | What one persona turn cost in provider tokens | chat-turn |  | stays |
| `chat_turn/record/turn_visibility.py` | 462 | Did this turn produce anything a human can SEE? — one typed answer | chat-turn | `chat_turn/turn_visibility.py` | moves |
| `chat_turn/record/usage_ledger.py` | 86 | Per-call usage ledger for one persona turn — Mission Control's context budget | chat-turn |  | stays |
| `chat_turn/warmup/__init__.py` | 20 | Warming a chat before its first message | chat-warmup | `chat_warmup/__init__.py` | moves |
| `chat_turn/warmup/chat_actor_boot_pass.py` | 128 | The boot pass: queue Home's agent's one chat for a chat-actor prewarm when the serve boots. | chat-open | `chat_open/chat_actor_boot_pass.py` | moves |
| `chat_turn/warmup/chat_actor_first_turn_request.py` | 324 | The first turn's request, assembled ahead of it | chat-warmup | `chat_warmup/chat_actor_first_turn_request.py` | moves |
| `chat_turn/warmup/chat_actor_prewarm_outcomes.py` | 62 | The words a chat-actor prewarm reports | chat-warmup | `chat_warmup/chat_actor_prewarm_outcomes.py` | moves |
| `chat_turn/warmup/launcher_link_prewarm.py` | 59 | Carry an opening Launcher's tools and connection into background construction | chat-warmup | `chat_warmup/launcher_link_prewarm.py` | moves |
| `chat_turn/warmup/persona_chat_actor_prewarm.py` | 535 | Build a chat's resident actor BEFORE its first message arrives | chat-warmup | `chat_warmup/persona_chat_actor_prewarm.py` | moves |
| `chat_turn/warmup/persona_prewarm.py` | 486 | Fill the per-persona memos an agent's first row read is about to hit | chat-warmup | `chat_warmup/persona_prewarm.py` | moves |
| `chat_turn/warmup/plugin_uses.py` | 516 | Which plugins a readied agent uses, so a process loads only those, each once | chat-tools | `chat_tools/plugin_uses.py` | moves |
| `chat_turn/warmup/prewarm_worker.py` | 239 | One background worker for prewarm work | chat-warmup | `chat_warmup/prewarm_worker.py` | moves |
| `chat_turn/warmup/readiness_demand.py` | 148 | Which agents a build readies | agents | `agents/readiness_demand.py` | moves |
| `chats/__init__.py` | 477 | Keeps every agent's chats | chats |  | stays |
| `chats/console/__init__.py` | 16 | The console part of the chats feature | chat-views | `chat_views/console/__init__.py` | moves |
| `chats/console/operator_channels/__init__.py` | 147 | The Agent Console projection | chat-views | `chat_views/console/operator_channels/__init__.py` | moves |
| `chats/console/operator_channels/conversation.py` | 421 | One channel's conversation contract | chat-views | `chat_views/console/operator_channels/conversation.py` | moves |
| `chats/console/operator_channels/history_messages.py` | 449 | A curated history row -> a conversation message | chat-views | `chat_views/console/operator_channels/history_messages.py` | moves |
| `chats/console/operator_channels/instances.py` | 400 | Which instance a channel is | chat-actions | `chat_actions/console/operator_channels/instances.py` | moves |
| `chats/console/operator_channels/listing.py` | 163 | The operator channels as Eternia reads them | chat-views | `chat_views/console/operator_channels/listing.py` | moves |
| `chats/console/operator_channels/summary.py` | 381 | operator_channel_summary and the per-channel builder | chat-views | `chat_views/console/operator_channels/summary.py` | moves |
| `chats/console/operator_channels/trace_messages.py` | 402 | A trace entry -> conversation messages | chat-views | `chat_views/console/operator_channels/trace_messages.py` | moves |
| `chats/console/operator_channels/turn_interleave.py` | 78 | Seat a turn's tool calls between the things it said, as its recorded elements ran | chat-views | `chat_views/console/operator_channels/turn_interleave.py` | moves |
| `chats/console/operator_channels/vocabulary.py` | 165 | The Agent Console projection's words and the safe coercions that read them. | chat-actions | `chat_actions/console/operator_channels/vocabulary.py` | moves |
| `chats/console/operator_conversation.py` | 84 | Exact operator-chat attachment; existing stores remain authoritative. | chat-views | `chat_views/console/operator_conversation.py` | moves |
| `chats/console/operator_session_controls.py` | 145 | Exact-owner reads and writes for a conversation's native execution settings. | chat-views | `chat_views/console/operator_session_controls.py` | moves |
| `chats/console/operator_session_inspection.py` | 171 | Session inspection through the native model, history and skill authorities. | chat-views | `chat_views/console/operator_session_inspection.py` | moves |
| `chats/console/operator_session_models.py` | 492 | Model controls on the existing instance and chat-session stores. | chat-views | `chat_views/console/operator_session_models.py` | moves |
| `chats/history/__init__.py` | 22 | The history part of the chats feature | chat-history | `chat_history/checkpoints/__init__.py` | moves |
| `chats/history/checkpoint_config.py` | 20 | Native checkpoint configuration under the caller's active profile. | chat-history | `chat_history/checkpoints/checkpoint_config.py` | moves |
| `chats/history/checkpoint_reviewed_restore.py` | 594 | Reviewed restore over the native checkpoint store (fork-owned) | chat-history | `chat_history/checkpoints/checkpoint_reviewed_restore.py` | moves |
| `chats/history/history_cancellation.py` | 14 | Durable refusal of an unapplied history request, serialized by its writer. | chat-history | `chat_history/checkpoints/history_cancellation.py` | moves |
| `chats/history/history_controls.py` | 327 | Native, revision-pinned history previews, the receipted undo, redo and atomic prefix branches | chat-history | `chat_history/checkpoints/history_controls.py` | moves |
| `chats/history/history_recovery.py` | 34 | Admission fence for a recoverable history operation, not its outcome store. | chats |  | stays |
| `chats/history/operator_checkpoints.py` | 169 | Profile-scoped workspace checkpoint inspection and reviewed restoration. | chat-views | `chat_views/history/operator_checkpoints.py` | moves |
| `chats/history/operator_history.py` | 327 | Preview/apply history controls on one explicitly addressed operator chat. | chat-views | `chat_views/history/operator_history.py` | moves |
| `chats/history/operator_history_recovery.py` | 60 | Discover an unfinished command by durable session, without client storage. | chat-views | `chat_views/history/operator_history_recovery.py` | moves |
| `chats/history/operator_redo.py` | 158 | One reversible Undo, owned by the existing history coordinator and stores | chat-views | `chat_views/history/operator_redo.py` | moves |
| `chats/history/operator_turn_changes.py` | 123 | Turn-attributed changes and an exact, read-only combined undo preview. | chat-views | `chat_views/history/operator_turn_changes.py` | moves |
| `chats/history/operator_undo.py` | 223 | One recoverable command coordinating native file restore and chat rewind | chat-views | `chat_views/history/operator_undo.py` | moves |
| `chats/history/turn_checkpoints.py` | 91 | Durable operator-turn provenance for native workspace checkpoints | chat-history | `chat_history/checkpoints/turn_checkpoints.py` | moves |
| `chats/history/undo_record.py` | 35 | The operator undo record's nouns | chat-views | `chat_views/history/undo_record.py` | moves |
| `chats/live_log/__init__.py` | 9 | The live-log part of the chats feature | chat-views | `chat_views/live_log/__init__.py` | moves |
| `chats/live_log/chat_live_log/__init__.py` | 177 | Live, greppable mirror of a persona-chat transcript | chats |  | stays |
| `chats/live_log/chat_live_log/backfill.py` | 272 | The tool lane's materialization, and the read-backs over the header it writes | chat-actions | `chat_actions/live_log/chat_live_log/backfill.py` | moves |
| `chats/live_log/chat_live_log/files.py` | 370 | The mirror on disk and the process state over it | chat-actions | `chat_actions/live_log/chat_live_log/files.py` | moves |
| `chats/live_log/chat_live_log/lines.py` | 237 | The shape of one mirror line | chat-actions | `chat_actions/live_log/chat_live_log/lines.py` | moves |
| `chats/live_log/chat_live_log/writes.py` | 225 | The hot lane: every mirror write, and the file's cheap-or-deliberate creation | chat-actions | `chat_actions/live_log/chat_live_log/writes.py` | moves |
| `chats/live_log/chat_verbs/__init__.py` | 37 | The chat verbs the launcher drives on every chat open and first send — ONE implementation, two doors | chat-views | `chat_views/live_log/chat_verbs/__init__.py` | moves |
| `chats/live_log/chat_verbs/archive.py` | 119 | `runtime.persona.chat.archive` / `.unarchive` — hide one saved agent chat from the Chat history, or bring it back | chat-views | `chat_views/live_log/chat_verbs/archive.py` | moves |
| `chats/live_log/chat_verbs/chat_delete.py` | 220 | Delete a persona chat | chat-views | `chat_views/live_log/chat_verbs/chat_delete.py` | moves |
| `chats/live_log/chat_verbs/clarify_dismiss.py` | 113 | `runtime.chat.clarify.dismiss` — the operator closes an agent's question without answering it | chat-views | `chat_views/live_log/chat_verbs/clarify_dismiss.py` | moves |
| `chats/live_log/chat_verbs/delete.py` | 46 | `runtime.persona.chat.delete` — retire one chat root and its bindings | chat-views | `chat_views/live_log/chat_verbs/delete.py` | moves |
| `chats/live_log/chat_verbs/door.py` | 51 | Run a CLI-owned chat verb through `mission_chat_door` and hand back its row | chat-views | `chat_views/live_log/chat_verbs/door.py` | moves |
| `chats/live_log/chat_verbs/history.py` | 122 | `persona chat history` / `runtime.persona.chat.history` — one transcript page | chat-views | `chat_views/live_log/chat_verbs/history.py` | moves |
| `chats/live_log/chat_verbs/instance_create.py` | 68 | `runtime.persona.instance.create` — mint an operator chat channel for a known agent | chat-views | `chat_views/live_log/chat_verbs/instance_create.py` | moves |
| `chats/live_log/chat_verbs/rename.py` | 58 | Set the user's title on one saved agent chat through SessionDB. | chat-views | `chat_views/live_log/chat_verbs/rename.py` | moves |
| `chats/live_log/chat_verbs/saved_chat.py` | 61 | Resolve a saved agent chat for a metadata write without opening the chat. | chat-views | `chat_views/live_log/chat_verbs/saved_chat.py` | moves |
| `chats/live_log/chat_verbs/turn_audit.py` | 287 | `mission-chat audit` / `runtime.chat.turn_audit` — what a persona's turns did, read from the turn journal | chat-views | `chat_views/live_log/chat_verbs/turn_audit.py` | moves |
| `chats/live_log/chat_verbs/turn_resolve.py` | 149 | `mission-chat turn-resolve` / `runtime.chat.turn.resolve` — dismiss one exact turn's notice | chat-views | `chat_views/live_log/chat_verbs/turn_resolve.py` | moves |
| `chats/locations.py` | 68 | Where the chats feature keeps its files under the store root | chats |  | stays |
| `chats/sessions/__init__.py` | 99 | The sessions part of the chats feature | chats |  | stays |
| `chats/sessions/auxiliary_chat.py` | 86 | Trusted auxiliary conversations share native admission, not the default pointer | chats |  | stays |
| `chats/sessions/chat_activity.py` | 142 | A chat's live activity, told to whoever listens in this process | chats |  | stays |
| `chats/sessions/chat_head_records.py` | 129 | The two recorded chat heads below the explicit ones | chats |  | stays |
| `chats/sessions/chat_heads.py` | 355 | Per-conversation and per-profile chat heads, over :mod:`agent_runtime.chats.sessions.chat_session_scope` | chat-history | `chat_history/chat_heads.py` | moves |
| `chats/sessions/chat_list_moves.py` | 149 | A listed chat's move, written once on the event log, from whichever process made it | chat-history | `chat_history/chat_list_moves.py` | moves |
| `chats/sessions/chat_model_override.py` | 52 | Validate a chat model request and construct its session override. | chats |  | stays |
| `chats/sessions/chat_owners.py` | 47 | Which of a set of chats an account may read, by each chat's recorded owner (one session-store read). | chats |  | stays |
| `chats/sessions/chat_scope_model.py` | 252 | The chat scope's types | chats |  | stays |
| `chats/sessions/chat_session_db.py` | 222 | Opening the operator-visible chat store for a declared READ or WRITE, and whether one exists | chats |  | stays |
| `chats/sessions/chat_session_policy.py` | 49 | Two read-policy answers on a chat store | chats |  | stays |
| `chats/sessions/chat_session_scope.py` | 478 | ONE authority for *which* chat `SessionDB` is the operator-visible one | chats |  | stays; cut: cut -> agents/identity/persona_assignments/store.py |
| `chats/sessions/chat_session_writer.py` | 141 | Request-owned canonical chat writers; no process-wide owner or cache. | chats |  | stays |
| `chats/sessions/chat_standing_rule.py` | 162 | A chat's standing rule | chat-actions | `chat_actions/chat_standing_rule.py` | moves |
| `chats/sessions/compression_metadata.py` | 30 | Keep persona ownership across native compression rotations. | chats |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chats/sessions/conversation_access.py` | 69 | Scoped console access through the native transcript reader. | chat-history | `chat_history/conversation_access.py` | moves |
| `chats/sessions/conversation_owner.py` | 187 | Opaque client ownership in native session metadata; no account directory. | chats |  | stays |
| `chats/sessions/conversations/__init__.py` | 20 | Independent native conversations on the authenticated Hermes service | chats |  | stays |
| `chats/sessions/conversations/in_process_peer.py` | 355 | The native gateway (`tui_gateway`) run inside this process, behind the peer seam | operator-turn | `operator_turn/gateway/in_process_peer.py` | moves |
| `chats/sessions/conversations/model.py` | 101 | Conversation ownership and dispatch evidence; no transport or agent engine. | chats |  | stays |
| `chats/sessions/conversations/native_peer.py` | 246 | Bounded JSON-RPC peer for a runtime-owned native conversation worker | chats |  | stays |
| `chats/sessions/conversations/process_evidence.py` | 161 | PID plus creation time | chats |  | stays |
| `chats/sessions/conversations/process_index.py` | 144 | The hermes half of the Launcher's machine-wide process index (D1.09) | chats |  | stays |
| `chats/sessions/conversations/prompt.py` | 34 | The reviewed-file limits a chat's attachments are held to; one table for server and Launcher | chats |  | stays |
| `chats/sessions/conversations/store.py` | 141 | Durable route and dispatch receipts, never a second transcript store. | chats |  | stays |
| `chats/sessions/conversations/worker_app_functions.py` | 272 | Native-worker transport for the Launcher's existing app-function tools. | operator-turn | `operator_turn/worker_app_functions.py` | moves |
| `chats/sessions/conversations/worker_permissions.py` | 155 | The native conversation turn's permission mode, bound per turn in the worker (design D2.07) | chat-actions | `chat_actions/conversations/worker_permissions.py` | moves; cut: move -> chats/sessions/conversations/worker_app_functions.py |
| `chats/sessions/conversations/worker_skills.py` | 334 | Native session binding for the existing read-only skills service, plus the worker half of lending | chat-actions | `chat_actions/conversations/worker_skills.py` | moves |
| `chats/sessions/conversations/worker_subagents.py` | 117 | Fork-owned child contracts and the single gateway registration point. | chat-actions | `chat_actions/conversations/worker_subagents.py` | moves |
| `chats/sessions/episode_marks.py` | 85 | A chat row as the owner check reads it | chats |  | stays |
| `chats/sessions/home_next_chat.py` | 295 | Home's one ready next chat (owner 2026-11-23, row RT-FU-THE-FIRST-MESSAGE-IN-A-NEW-CHAT-STARTS-WITHOUT-A-THREE-SECOND-WAIT) | chat-open | `chat_open/home_next_chat.py` | moves |
| `chats/sessions/instance_history.py` | 338 | Account-scoped pages over native persona-chat history, never a second catalog. | chat-actions | `chat_actions/instance_history.py` | moves |
| `chats/sessions/instance_sessions.py` | 50 | Which sessions in one chat store belong to one persona instance | chats |  | stays |
| `chats/sessions/mission_goals.py` | 200 | Root goals from the same heads as saved chats | chat-actions | `chat_actions/mission_goals.py` | moves |
| `chats/sessions/mission_list.py` | 198 | One live projection for the mission deck, attention list, exact navigation and list notices. | chat-views | `chat_views/mission_list.py` | moves |
| `chats/sessions/native_persistence.py` | 40 | Persona-chat live/persisted wire projection at the upstream database flush boundary. | chats |  | stays |
| `chats/sessions/open_chat.py` | 681 | Open a persona chat: the sequence behind `persona instance open-chat` and `runtime.persona.instance.open_chat` | chat-open | `chat_open/open_chat.py` | moves |
| `chats/sessions/operator_session_access.py` | 97 | Which operator chat a console call addresses, and the checked read and write handles on it | chat-history | `chat_history/operator_session_access.py` | moves; cut: handin -> running_work/dispatch/agent_chat/lane.py |
| `chats/sessions/persona_chat_continuity/__init__.py` | 158 | Native persona-chat continuity primitives | chats |  | stays |
| `chats/sessions/persona_chat_continuity/bounds.py` | 310 | The composed-user-content bound | chats |  | stays |
| `chats/sessions/persona_chat_continuity/clarify_index.py` | 442 | The clarify-ticket index | chats |  | stays |
| `chats/sessions/persona_chat_continuity/clarify_tickets.py` | 472 | Clarify tickets: bind a clarify ANSWER to the thread its QUESTION was asked in. | chats |  | stays |
| `chats/sessions/persona_chat_continuity/content.py` | 116 | Native content redaction preserves provider blocks and JSON value types. | chats |  | stays |
| `chats/sessions/persona_chat_continuity/lease.py` | 388 | The chat-root lease, and the scopes a native turn holds while it runs. | chat-turn | `chat_turn/mission_chat_turns/chat_root_lease.py` | moves |
| `chats/sessions/persona_chat_continuity/runtime_registry.py` | 606 | The bounded process-scoped one-resident-agent-per-root registry. | chat-turn | `chat_turn/runtime_registry.py` | moves |
| `chats/sessions/persona_chat_continuity/wire.py` | 370 | THE persona-chat wire boundary | chats |  | stays |
| `chats/sessions/persona_chat_durability.py` | 373 | Chat-root durability: the SessionDB row exists BEFORE the pointer is bound | chat-history | `chat_history/persona_chat_durability.py` | moves |
| `chats/sessions/persona_chat_history/__init__.py` | 108 | The persona-chat history package | chat-history | `chat_history/transcript/__init__.py` | moves |
| `chats/sessions/persona_chat_history/chat_list.py` | 191 | The chat list as Eternia reads it | chat-actions | `chat_actions/persona_chat_history/chat_list.py` | moves |
| `chats/sessions/persona_chat_history/content.py` | 112 | Windowed reads of displayed messages and native tool records; no second store. | chat-history | `chat_history/transcript/content.py` | moves |
| `chats/sessions/persona_chat_history/curation.py` | 222 | A session's persisted rows curated into the operator transcript, with its revision and cursor | chat-history | `chat_history/transcript/curation.py` | moves |
| `chats/sessions/persona_chat_history/curation_memo.py` | 113 | The per-chat curation memo | chat-history | `chat_history/transcript/curation_memo.py` | moves |
| `chats/sessions/persona_chat_history/curation_state.py` | 360 | What curating one chat accumulates across its rows, and the steps every row shares | chat-history | `chat_history/transcript/curation_state.py` | moves |
| `chats/sessions/persona_chat_history/deliveries.py` | 73 | A chat's dispatch deliveries, read off its stored rows' delivery markers, never off its transcript | chat-history | `chat_history/transcript/deliveries.py` | moves |
| `chats/sessions/persona_chat_history/history_evidence.py` | 56 | Retain journal evidence while projecting only a chat's native membership. | chat-history | `chat_history/transcript/history_evidence.py` | moves |
| `chats/sessions/persona_chat_history/history_rows.py` | 537 | SessionDB reads for the roster | chat-history | `chat_history/transcript/history_rows.py` | moves |
| `chats/sessions/persona_chat_history/markers.py` | 336 | The synthetic rows a transcript carries for a turn that ended without a reply, and their order | chat-history | `chat_history/transcript/markers.py` | moves |
| `chats/sessions/persona_chat_history/messages.py` | 592 | `persona_chat_session_messages` | chat-history | `chat_history/transcript/messages.py` | moves; split: existing_chat_session, ExistingChatSession, ChatSessionReadRefused, chat_owner_refusal go to chats (`chats/sessions/existing_session.py`), the transcript reads stay; cut: knot -> chats/workspace_shared/workspace_chat_export.py |
| `chats/sessions/persona_chat_history/operator_envelopes.py` | 59 | Display projection of composed operator text followed by native media markers. | chat-history | `chat_history/transcript/operator_envelopes.py` | moves |
| `chats/sessions/persona_chat_history/role_curators.py` | 327 | The role-specific steps of curating one stored row | chat-history | `chat_history/transcript/role_curators.py` | moves |
| `chats/sessions/persona_chat_history/search.py` | 121 | `runtime.persona.chat.history.search` | chat-history | `chat_history/transcript/search.py` | moves |
| `chats/sessions/persona_chat_history/summary.py` | 695 | `persona_chat_history_summary` | chat-actions | `chat_actions/persona_chat_history/summary.py` | moves |
| `chats/sessions/persona_chat_history/text.py` | 154 | Text curation for one chat message | chat-history | `chat_history/transcript/text.py` | moves |
| `chats/sessions/persona_chat_history/trace.py` | 315 | `persona_chat_trace_summary` | chat-history | `chat_history/transcript/trace.py` | moves |
| `chats/sessions/persona_chat_history/trace_journal.py` | 160 | The chat-turn trace, paged by TURN | chat-history | `chat_history/transcript/trace_journal.py` | moves |
| `chats/sessions/persona_chat_history/trace_rows.py` | 259 | One trace event projected to a redaction-safe operator row | chat-history | `chat_history/transcript/trace_rows.py` | moves |
| `chats/sessions/persona_chat_history/vocabulary.py` | 452 | The persona-chat projection's vocabulary | chat-turn | `chat_turn/transcript_words.py` | moves |
| `chats/sessions/persona_chat_identity.py` | 121 | Pure field projections for resident persona-chat identity. | chats |  | stays |
| `chats/sessions/persona_chat_mints.py` | 245 | (no docstring; job read from the name: persona chat mints) | chats |  | stays |
| `chats/sessions/persona_chat_move.py` | 251 | Moving a saved chat to another instance of its agent — THE one rebind owner | chat-actions | `chat_actions/persona_chat_move.py` | moves |
| `chats/sessions/persona_chat_root_mint.py` | 437 | The ONE idempotent chat-root mint, and the dispatch lineage it records | chat-actions | `chat_actions/persona_chat_root_mint.py` | moves |
| `chats/sessions/persona_chat_session.py` | 685 | The persona chat's session row | chat-history | `chat_history/persona_chat_session.py` | moves |
| `chats/sessions/persona_open_chat.py` | 374 | Opening a chat on the method lane — ONE implementation, two doors | chat-open | `chat_open/persona_open_chat.py` | moves |
| `chats/sessions/queue_skill.py` | 100 | `mission-chat queue-skill` / `runtime.chat.queue_skill` — load skills on the next turn only | chats |  | stays; cut: split -> chats/sessions/persona_chat_history/messages.py |
| `chats/sessions/session_control_store.py` | 38 | Conversation settings, independent of wholesale native session-meta writes. | chats |  | stays |
| `chats/sessions/session_controls.py` | 417 | Native approval and speed policy for the Mission Chat conversation owner | chat-actions | `chat_actions/session_controls.py` | moves; cut: cut -> running_work/running/approval_presence.py |
| `chats/sessions/session_extensions.py` | 116 | Fork-specific native compression lineage deletion for a SessionDB | chats |  | stays |
| `chats/sessions/session_lineage_stamp.py` | 188 | A cheap "has this chat's native history changed?" stamp over the session store | chats |  | stays |
| `chats/sessions/session_model_catalog.py` | 148 | Provider-owned model choices projected for native conversation clients. | chat-actions | `chat_actions/session_model_catalog.py` | moves |
| `chats/sessions/session_store_reads.py` | 51 | Reads on a chat's native session store | chats |  | stays |
| `chats/sessions/suggestion_context.py` | 108 | Whether a chat's latest turn may get a Console draft, and the bounded native revision that fences it | chat-actions | `chat_actions/suggestion_context.py` | moves |
| `chats/sessions/transcript_order.py` | 138 | One transcript ordering authority (console-chat C8, 2026-07-17) | chats |  | stays |
| `chats/workspace_shared/__init__.py` | 11 | The workspace-shared part of the chats feature | work | `work/shared_chats/__init__.py` | moves |
| `chats/workspace_shared/workspace_chat_export.py` | 408 | A chat shared into a workspace travels as append-only turn logs in the workspace's chats folder | work | `work/shared_chats/workspace_chat_export.py` | moves |
| `chats/workspace_shared/workspace_chat_fold.py` | 321 | One SHARED chat store per workspace per namespace, folded turn by turn from every writer's log (H-P6) | work | `work/shared_chats/workspace_chat_fold.py` | moves |
| `chats/workspace_shared/workspace_chat_recall.py` | 252 | Recall across the agent's own store and its workspace's shared chat store (H-P7, plan §6) | work | `work/shared_chats/workspace_chat_recall.py` | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `chats/workspace_shared/workspace_chat_turn_end.py` | 49 | The turn-end hook of a chat shared into workspaces | work | `work/shared_chats/workspace_chat_turn_end.py` | moves |
| `devices/__init__.py` | 194 | Your devices together | devices |  | stays |
| `devices/gateway_access.py` | 91 | This install's "Allow access" fact — whether your paired devices may USE it, read at call time | devices |  | stays |
| `devices/gateway_announce.py` | 284 | Telling paired installs what changed here | devices |  | stays |
| `devices/gateway_capabilities.py` | 103 | What THIS hermes build can do on the peer/gateway lane, as capability words | devices |  | stays |
| `devices/gateway_endpoints/__init__.py` | 94 | Where the other install should dial this one — the address & dial POLICY | devices |  | stays |
| `devices/gateway_endpoints/addresses.py` | 174 | Address arithmetic and the dial-failure vocabulary (R-D2, R-D20) — no I/O | devices |  | stays |
| `devices/gateway_endpoints/candidates.py` | 389 | Where should the OTHER side dial this install — and was a failed dial ours? The listener's endpoint (live sidecar, then config, then unknown), this machine's addresses in dial order, the candidate lis | devices |  | stays |
| `devices/gateway_endpoints/route_command.py` | 55 | The routing-table spawn of :mod:`agent_runtime.devices.gateway_endpoints.routes` (R-D8) | devices |  | stays |
| `devices/gateway_endpoints/routes.py` | 217 | The routing table's owner of `0.0.0.0/0` (R-D8), per platform | devices |  | stays |
| `devices/gateway_listen_setting.py` | 184 | The LAN gateway's listen pair and its "Allow access" flag — the narrow writes of the harness keys Eternia sets | devices |  | stays |
| `devices/gateway_pairing_codes.py` | 312 | The pairing-code DISCIPLINE, shared by both gateway ceremonies | devices |  | stays |
| `devices/gateway_peers/__init__.py` | 337 | Per-PEER credentials for the gateway listener | devices |  | stays |
| `devices/gateway_peers/cache.py` | 596 | `peers_cache.json` — what the NETWORK told us (S2c, R-IP12a) | devices |  | stays |
| `devices/gateway_peers/ceremony.py` | 290 | The two-operator pairing ceremony over `pairing.json` (R5) | devices |  | stays |
| `devices/gateway_peers/events.py` | 161 | Peer-store events: telling the event log and this process's listeners that the peer stores changed | devices |  | stays |
| `devices/gateway_peers/models.py` | 532 | The peer stores' VOCABULARY and row shapes (layout sheet gateway_peers.md §1) | devices |  | stays |
| `devices/gateway_peers/records.py` | 78 | Reading the trust file | devices |  | stays |
| `devices/gateway_peers/trust_store.py` | 401 | `peers.json` — what THIS install decided (the TRUST half, R-IP14) | devices |  | stays |
| `devices/gateway_report.py` | 80 | The same install and listener facts for the gateway identity RPC and CLI, and the greetings' `install` block. | devices |  | stays |
| `devices/gateway_targets.py` | 203 | Which paired install a ref names | devices |  | stays |
| `devices/gateway_tls.py` | 513 | The self-signed per-install certificate the gateway listener wraps itself in | devices |  | stays |
| `devices/gateway_verbs/__init__.py` | 17 | The gateway verbs both doors run | devices |  | stays |
| `devices/gateway_verbs/devices_list.py` | 24 | `harness gateway devices list` / `runtime.gateway.devices.list` | devices |  | stays |
| `devices/gateway_verbs/introduce.py` | 326 | `harness gateway introduce` / `runtime.gateway.introduce` (S2) | devices |  | stays |
| `devices/gateway_verbs/join.py` | 535 | `harness gateway peers join` / `runtime.gateway.peers.join` | devices |  | stays |
| `devices/gateway_verbs/join_payload.py` | 136 | The `peers join` payload grammar | devices |  | stays |
| `devices/gateway_verbs/peers_revoke.py` | 110 | `harness gateway peers revoke` / `runtime.gateway.peers.revoke` | devices |  | stays |
| `devices/gateway_verbs/refusals.py` | 385 | The gateway verbs' one refusal, its taxonomy, the operator sentences and the preconditions every verb refuses on | devices |  | stays |
| `devices/hello_address.py` | 137 | Which machine and namespace a hello comes from, and which a `hello_ok` answers from | devices |  | stays |
| `devices/locations.py` | 18 | Where the devices feature's stores live under a given store root | devices |  | stays |
| `devices/media_cache.py` | 135 | The proxy cache for cross-install media (Stage P4) | devices |  | stays |
| `devices/media_handles/__init__.py` | 129 | Chat media as CONTENT HANDLES, so a remote client stops needing our paths | devices |  | stays |
| `devices/media_handles/log_scan.py` | 48 | The declarations in one chat live-log mirror file, read from its tail. | devices |  | stays |
| `devices/media_handles/remote.py` | 106 | The remote half of a scope | devices |  | stays |
| `devices/media_handles/save.py` | 87 | Saving a person's edit to a context file back through the handle a device read it at. | devices |  | stays |
| `devices/media_handles/scope.py` | 315 | The scope: derive what a chat-reading caller may fetch, resolve a handle against it, read the bytes. | devices |  | stays |
| `devices/media_proxy.py` | 291 | Fetch ONE artifact's bytes from a paired install, verify them, cache them | devices |  | stays |
| `devices/peer_directory.py` | 463 | What a paired install may LOOK AT here | devices |  | stays |
| `devices/serve_gateway_auth/__init__.py` | 236 | Per-DEVICE credentials for the gateway listener | devices |  | stays |
| `devices/serve_gateway_auth/devices.py` | 243 | The paired-device rows | devices |  | stays |
| `devices/serve_gateway_auth/pairing.py` | 358 | The ceremony: mint a pairing code, redeem it for a device credential | devices |  | stays; cut: knot -> messaging/upstream_gateway/gateway_channel.py |
| `devices/serve_gateway_auth/proof.py` | 142 | The derivation: the stored verifier and the HMAC proof a device presents | devices |  | stays |
| `devices/serve_gateway_auth/records.py` | 274 | The gateway credential store's constants and typed results (rows, outcomes, refusals) | devices |  | stays |
| `devices/serve_gateway_auth/store.py` | 178 | The two gateway credential files | devices |  | stays; cut: knot -> messaging/upstream_gateway/gateway_channel.py |
| `devices/serve_gateway_peers_rpc.py` | 226 | The serve's peer-directory door for its OWN launcher (S2d, launcher S3-R13) | devices |  | stays |
| `discussions/__init__.py` | 111 | Several agents talk through a topic, with Hermes publishing participant state, progress and available recovery actions | discussions |  | stays |
| `discussions/app_functions.py` | 97 | Connection-bound app functions for admitted discussion runs. | discussions |  | stays |
| `discussions/attempt_store.py` | 150 | Native-turn joins and pending human input, not a second turn journal | discussions |  | stays |
| `discussions/contract.py` | 176 | The additive Discussion RPC contract | discussions |  | stays |
| `discussions/definition_rpc.py` | 66 | Account-bound table and preset reads, edits and commit notifications. | discussions |  | stays |
| `discussions/definition_store.py` | 344 | Revision-checked, install-local table/preset definitions in an explicit DB | discussions |  | stays |
| `discussions/definitions.py` | 321 | Immutable discussion-table and preset values, independent of live agents | discussions |  | stays |
| `discussions/executions.py` | 97 | The discussion execution adapter | discussions |  | stays |
| `discussions/hosted_room_driver_ext.py` | 76 | Group Chat independent-member observation for the hosted-room runtime — fork-owned | discussions |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `discussions/hosted_room_history_pins.py` | 151 | Group Chat meeting-transcript retention opt-ins — fork-owned, beside `gateway/hosted_rooms.py` | discussions |  | stays |
| `discussions/hosted_room_limits.py` | 154 | Group Chat host-declared Discussion limits — fork-owned, beside `gateway/hosted_room_discussion.py` | discussions |  | stays |
| `discussions/hosted_room_message_intent.py` | 83 | Explicit, per-message response policy | discussions |  | stays |
| `discussions/hosted_room_parallel_admission.py` | 22 | A batch may overlap only distinct members answering the same public message. | discussions |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `discussions/member_models.py` | 117 | Exact member controls | discussions |  | stays |
| `discussions/member_schema.py` | 23 | The discussion member table's columns and the record a member row reads as. | discussions |  | stays |
| `discussions/native.py` | 310 | Instance-bound turns over the native Mission Control execution lane. | discussions |  | stays |
| `discussions/native_context.py` | 248 | Host-selected runtime and Mission Control participant resolution. | discussions |  | stays |
| `discussions/room_commands.py` | 158 | Idempotent room commands; the run journal owns admission and completion. | discussions |  | stays |
| `discussions/room_definition.py` | 48 | Non-spatial discussion configuration and execution-only projections. | discussions |  | stays |
| `discussions/room_display.py` | 140 | Resolve the words and state codes every discussion surface reads. | discussions |  | stays |
| `discussions/room_owner.py` | 32 | Opaque account scope on the existing room admission record. | discussions |  | stays |
| `discussions/room_state.py` | 257 | Room policy and read projection over the existing hosted-room journal. | discussions |  | stays |
| `discussions/rpc.py` | 141 | What a `runtime.discussion.*` call does, behind the door | discussions |  | stays |
| `discussions/run_admission.py` | 85 | One atomic admission for spatial and non-spatial discussions. | discussions |  | stays |
| `discussions/run_records.py` | 59 | Atomic run and member records; callers own the transaction. | discussions |  | stays |
| `discussions/run_rpc.py` | 68 | Run projections and admissions over the existing discussion service. | discussions |  | stays |
| `discussions/run_schema.py` | 185 | Discussion run schema; initialized under one SQLite write transaction. | discussions |  | stays |
| `discussions/run_store.py` | 480 | Durable native room admission and command intents, beside hosted-room state | discussions |  | stays |
| `discussions/run_values.py` | 91 | Shared run identity and safe refusal values. | discussions |  | stays |
| `discussions/service.py` | 419 | Native discussion composition | discussions |  | stays |
| `discussions/session_rpc.py` | 85 | Exact room-task transport over either native execution adapter. | discussions |  | stays |
| `lens/__init__.py` | 223 | Watches what you point it at, folds it into episodes and proposals, and tells Eternia when the Lens moved | lens |  | stays |
| `lens/act.py` | 278 | Lens ACT: an `act` turn's mutating tool calls, each judged by the monitor's rules (design `planned/lens-act-and-safe-investigate.md` §4, row `RT-LENS-ACT-LEVEL`) | lens |  | stays |
| `lens/act_tools.py` | 72 | Which of an `act` monitor's listed actions its persona's chat cannot reach (row `RT-LENS-ACT-PERSONA-LACKS-LISTED-TOOLS`) | lens |  | stays |
| `lens/artifacts.py` | 189 | What an Episode's turn left behind | lens |  | stays |
| `lens/budget.py` | 295 | Lens's token budgets: the limits the owner edits, and what each Episode and day spent | lens |  | stays |
| `lens/calls.py` | 249 | What the `runtime.lens.*` calls do | lens |  | stays |
| `lens/changes.py` | 53 | Who hears that the Lens store moved | lens |  | stays |
| `lens/credentials.py` | 316 | Lens source credentials | lens |  | stays |
| `lens/episode.py` | 211 | Lens EPISODES: one per rule breach, and the pure transition that moves them | lens |  | stays |
| `lens/episode_owners.py` | 18 | The home store's owner read above :class:`~agent_runtime.lens.store.LensStore` | lens |  | stays |
| `lens/evidence.py` | 117 | Lens EVIDENCE: the bounded window an Episode's turn carries | lens |  | stays |
| `lens/feed.py` | 571 | A Lens FEED (what one source is asked) and an OBSERVATION (what it answered) | lens |  | stays |
| `lens/guardian.py` | 65 | Lens's own safety-check layer | lens |  | stays |
| `lens/guidance.py` | 111 | A monitor's plain-language RULES, and the workspace default a monitor without its own follows | lens |  | stays |
| `lens/host_budget.py` | 89 | W3: one read budget per HOST, shared by every monitor that reads it | lens |  | stays |
| `lens/ingress.py` | 509 | The Lens PUSH DOOR: an in-serve HTTP listener for signed alert and JSON POSTs | lens |  | stays |
| `lens/ingress_mappings.py` | 191 | Lens push-door MAPPINGS | lens |  | stays |
| `lens/ingress_routes.py` | 294 | Lens push-door ROUTES | lens |  | stays |
| `lens/locations.py` | 57 | Where the Lens recipe shelf keeps its files under the store root | lens |  | stays |
| `lens/manifest.py` | 256 | The Lens MONITOR manifest | lens |  | stays |
| `lens/missed_deadlines.py` | 102 | MISSED deadlines: an `ends_within` deadline that passed while the watcher was off (W8(a)) | lens |  | stays |
| `lens/poller.py` | 488 | The Lens poll door: a reader with a clock, under `harness serve` | lens |  | stays |
| `lens/provenance.py` | 53 | Lens PROVENANCE: who sent a forged Episode turn, as the chat lane's `requested_by` | chat-turn | `chat_turn/lens_provenance.py` | moves |
| `lens/recipe_shelf.py` | 547 | The Lens RECIPE shelf | lens |  | stays |
| `lens/retention.py` | 160 | Lens retention: 24 h of raw observations, 7 d of minute rollups — fixed, never shortened | lens |  | stays |
| `lens/revision.py` | 130 | The Lens store revision moves with changes visible to the reader | lens |  | stays |
| `lens/rules.py` | 527 | Lens RULES: the closed rule schema and the deterministic evaluator | lens |  | stays |
| `lens/rules_check.py` | 163 | The RULES CHECK before every investigate turn | lens |  | stays |
| `lens/seal.py` | 60 | A SEALED manifest: immutable canonical bytes + SHA-256 + revision | lens |  | stays |
| `lens/settings.py` | 82 | Lens's harness-wide knobs | lens |  | stays |
| `lens/shapes.py` | 145 | Lens SOURCE SHAPES: what a source's answer looked like, with every value taken out (W1) | lens |  | stays |
| `lens/snapshot_fold.py` | 100 | The Lens FOLD: what Mission Control paints — open Episodes, latest value per enabled feed, the watcher's state, and the exit door's newest receipt (`last_receipt`, stage L2; `None` until the first | lens |  | stays |
| `lens/sources/__init__.py` | 130 | Lens poll sources: feed kind -> its reader (the table, not a ladder) | lens |  | stays |
| `lens/sources/command.py` | 59 | The `command_allowlisted` source | lens |  | stays |
| `lens/sources/http_json.py` | 85 | The `http_json` poll source | lens |  | stays |
| `lens/sources/prometheus.py` | 69 | The `prometheus` poll source | lens |  | stays |
| `lens/sources/sql_readonly.py` | 72 | The `sql_readonly` source | lens |  | stays |
| `lens/sources/transport.py` | 268 | The HTTP read every Lens poll source shares | lens |  | stays |
| `lens/store.py` | 206 | The Lens store: one SQLite file per home, `<head home>/lens/lens.sqlite3` (WAL) | lens |  | stays |
| `lens/store_actions.py` | 303 | Lens ACTION receipts: one row per mutating tool call an `act` turn tried (design `planned/lens-act-and-safe-investigate.md` §4, row `RT-LENS-ACT-LEVEL`) | lens |  | stays |
| `lens/store_admission.py` | 56 | The exit door's admission reads over the receipts table (plan `LENS_EXTENSIONS_2026-10-27.md` §3) | lens |  | stays |
| `lens/store_decisions.py` | 80 | The operator's DECISION on an Episode — the one writer of `Episode.decision` — and the open Episodes the fold shows (row `RT-LENS-EPISODE-DECIDE-VERB`) | lens |  | stays |
| `lens/store_digests.py` | 58 | W6 digest windows: Episodes of one monitor owed inside one window share ONE turn | lens |  | stays |
| `lens/store_episode_rows.py` | 73 | One Episode row as the store holds it | lens |  | stays |
| `lens/store_episodes.py` | 94 | The episodes table: the Episode JSON by id | lens |  | stays |
| `lens/store_monitors.py` | 295 | The monitors table: drafts, seals, states, recipe marks and proposals | lens |  | stays |
| `lens/store_observations.py` | 141 | The observations and rollups tables | lens |  | stays |
| `lens/store_owner.py` | 70 | Lens principals and the single admission rule for monitor rows, children and pushes | lens |  | stays |
| `lens/store_proposals.py` | 107 | The `proposal_evidence` table | lens |  | stays |
| `lens/store_receipt_rows.py` | 90 | The receipts table's row shape and the receipt transaction's writes (row `RT-LENS-STORE-AT-CEILING`) | lens |  | stays |
| `lens/store_receipts.py` | 158 | The receipts and receipt_rollups tables | lens |  | stays |
| `lens/store_routes.py` | 67 | The ingress_routes table | lens |  | stays |
| `lens/store_schema.py` | 101 | The ONE open of the Lens store file | lens |  | stays |
| `lens/store_scope.py` | 184 | Lens workspace scope and ORPHANED Episodes (row `RT-LENS-WORKSPACE-SCOPE-AND-ORPHANS`) | lens |  | stays |
| `lens/store_shapes.py` | 116 | The `feed_shapes` table | lens |  | stays |
| `lens/store_values.py` | 205 | The values every Lens store module and its callers share | lens |  | stays |
| `lens/tool.py` | 465 | Lens's words to a persona | lens |  | stays |
| `lens/trigger.py` | 681 | The Lens EXIT DOOR: an Episode owed its turn gets ONE forged chat turn, or a notification | lens |  | stays |
| `lens/undo.py` | 170 | Undo an action Lens took (row `RT-LENS-UNDO-ACTION`, design `planned/lens-act-and-safe-investigate.md` §4 | lens |  | stays |
| `lens/wire_value.py` | 338 | Strict, bounded, canonical JSON — the wire floor every Lens contract stands on | lens |  | stays |
| `providers/__init__.py` | 318 | Model providers: sign-in, keys and credentials, usage, health, which model and reasoning a turn runs on, warm provider connections, and models that run on this device | providers |  | stays |
| `providers/account.py` | 386 | List, refresh, reset and sign-out for `runtime.provider.*` — upstream's code, projected | providers |  | stays |
| `providers/account_metadata.py` | 45 | Account display fields from existing provider reports; no new network surface. | providers |  | stays |
| `providers/account_render.py` | 18 | Pure account display projection; unknown fields stay null. | providers |  | stays |
| `providers/anthropic_keepalive.py` | 193 | The anthropic request client rides the process-shared keep-alive pool (RT-ANTHROPIC-CONN-PER-TURN, 2026-10-25) | providers |  | stays |
| `providers/anthropic_source.py` | 167 | Anthropic's two credential families | providers |  | stays |
| `providers/api_key_check.py` | 77 | The ONE check an API key passes before it is saved or leased | providers |  | stays |
| `providers/api_mode.py` | 78 | The `api_mode` a provider/model pair runs on — one rule for a persisted pick and a turn | providers |  | stays |
| `providers/auth_extensions.py` | 210 | Fork-owned credential selection state and read-only Codex readiness | providers |  | stays |
| `providers/auth_noninteractive.py` | 269 | Non-interactive credential verbs — the machine-drivable half of `hermes auth` | providers |  | stays |
| `providers/billed_lane.py` | 66 | Which account or plan lane a chat bills | providers |  | stays |
| `providers/browser_login.py` | 447 | Machine sign-in over Hermes's canonical account flows; no second OAuth engine | providers |  | stays |
| `providers/cache_policy.py` | 137 | Single authority for a session's prompt-cache policy at the snapshot boundary | providers |  | stays |
| `providers/cache_routing.py` | 229 | Persona cache routing and redaction-safe request evidence. | providers |  | stays |
| `providers/challenge.py` | 88 | A provider 403 whose body is a Cloudflare challenge page | providers |  | stays |
| `providers/configuration.py` | 35 | Read shared provider definitions without changing profile configuration. | providers |  | stays |
| `providers/connection_target.py` | 240 | Which connection a provider warm-up opens | providers |  | stays |
| `providers/credential_health.py` | 187 | Credential health and refusal | providers |  | stays |
| `providers/credential_source.py` | 424 | Which STORED credential a provider's turns spend | providers |  | stays |
| `providers/credentials.py` | 109 | Provider-only reads from an explicitly bound credential owner | providers |  | stays |
| `providers/default_model.py` | 412 | `runtime.default_model.set` / `.get` — the serve profile's `model.default` / `model.provider`, written by upstream; and an agent's model, the same block in its own profile's `config.yaml` (: | providers |  | stays |
| `providers/dependencies.py` | 219 | Missing provider SDKs | providers |  | stays |
| `providers/dependency_error.py` | 41 | The typed pre-token dependency refusal, below every layer that raises or reads it. | providers |  | stays |
| `providers/effort.py` | 54 | The reasoning effort an assembled provider request carries, as the one word a receipt logs | providers |  | stays |
| `providers/extra_install.py` | 45 | Fork-owned: extend the environment the runtime already runs from by one extra, in place | providers |  | stays |
| `providers/failure.py` | 88 | Carry native error classification on its terminal result, never on the agent. | providers |  | stays |
| `providers/health.py` | 94 | (no docstring; job read from the name: health) | providers |  | stays |
| `providers/idle_connection.py` | 149 | Between turns, keep the next turn's provider connection open | providers |  | stays |
| `providers/keep_warm.py` | 86 | Keep a freshly pre-connected actor's connections warm until its first request | providers |  | stays |
| `providers/local_inference/__init__.py` | 21 | Small local ONNX models on the speech pack's onnxruntime | providers |  | stays |
| `providers/local_inference/clip_bpe.py` | 97 | CLIP's byte-level BPE tokenizer (`vocab.json` + `merges.txt`), pure Python | providers |  | stays |
| `providers/local_inference/models.py` | 103 | The local-inference model table and model-folder inspection | providers |  | stays |
| `providers/local_inference/runners.py` | 125 | The onnxruntime sessions behind the local-inference seam (numpy and Pillow, imported lazily) | providers |  | stays |
| `providers/local_inference/service.py` | 339 | The local-inference service | providers |  | stays |
| `providers/local_inference/wordpiece.py` | 117 | BERT's uncased WordPiece tokenizer, the one bge-small-en-v1.5 reads (`vocab.txt`) | providers |  | stays |
| `providers/local_llama/__init__.py` | 50 | The launcher's `runtime.local_llama.*` contract, served over upstream's managed runtime | providers |  | stays |
| `providers/local_llama/binding.py` | 50 | The serve-owned local-llama manager binding | providers |  | stays |
| `providers/local_llama/config.py` | 273 | The adapter's settings document | providers |  | stays |
| `providers/local_llama/engine.py` | 307 | The adapter's only door into upstream's engine | providers |  | stays |
| `providers/local_llama/manager.py` | 564 | The guarded half of the contract | providers |  | stays |
| `providers/local_llama/provider.py` | 110 | Persona-facing half: the provider profile, the visibility block, and the turn route | providers |  | stays |
| `providers/local_llama/rpc.py` | 100 | JSON-RPC registration for `runtime.local_llama.*`; the manager binding is `binding.py` | providers |  | stays |
| `providers/local_llama/setup.py` | 466 | The setup verbs (`hermes.local_llama.setup/v1`) over upstream's installer | providers |  | stays |
| `providers/login_catalog.py` | 304 | Login-flow metadata over `hermes_cli.provider_catalog` — fork-owned | providers |  | stays |
| `providers/login_expiry.py` | 182 | A provider refusal that names its provider, and an expired sign-in as its reason | providers |  | stays |
| `providers/managed_local_floor.py` | 66 | The managed local llama context-floor exemption — the fork's one owner of both seams | providers |  | stays |
| `providers/model_admission.py` | 257 | The one memory admission authority for every local model this Hermes loads | providers |  | stays |
| `providers/model_route.py` | 34 | The bounded provider/model identity from one model execution. | chat-turn | `chat_turn/model_route.py` | moves |
| `providers/packs.py` | 181 | Provider packs: the provider SDKs the bundled Eternia Harness downloads instead of shipping | providers |  | stays |
| `providers/picker_policy.py` | 166 | Non-secret model-picker provenance for the harness provider descriptors | providers |  | stays |
| `providers/pool_rotation.py` | 244 | Typed downstream credential-selection state; credentials and priorities are never rotation cursors. | providers |  | stays |
| `providers/pool_snapshot.py` | 77 | A per-call credential-pool snapshot | providers |  | stays |
| `providers/pool_verify.py` | 37 | The `verify` a fork-built keep-alive client must pass to land in the TURN's pool (FH-CONN-POOL-TITLE-CALL-RED) | providers |  | stays |
| `providers/preconnect.py` | 81 | Open the provider connection on the prewarm thread, not on the first turn | providers |  | stays |
| `providers/probes.py` | 129 | Provider readiness and context-local non-persisting credential selection. | providers |  | stays |
| `providers/provider_access.py` | 124 | The readiness and access words | providers |  | stays |
| `providers/provider_lanes.py` | 159 | Lane building: one Connections row per provider lane, with its status, kind, add-on, spend choice and the active lane. | providers |  | stays |
| `providers/provider_refusal.py` | 19 | The providers feature's one refusal | providers |  | stays |
| `providers/qa_credential_marks.py` | 104 | QA equipment: a QA copy marks its own provider credential spent or refused, and clears the mark | providers |  | stays |
| `providers/reasoning.py` | 259 | Read-only, profile-scoped reasoning facts from existing provider authorities. | providers |  | stays |
| `providers/reasoning_control_catalog.py` | 169 | The scoped reasoning-control catalog | providers |  | stays |
| `providers/refusal_pool.py` | 139 | A provider refusal marks the credential that was refused (RT-SINGLE-CREDENTIAL-REFUSAL-NOT-POOLED) | providers |  | stays |
| `providers/retry_wait.py` | 178 | A chat turn sitting out a provider retry says so, typed | chat-turn | `chat_turn/mission_chat_turns/retry_wait.py` | moves |
| `providers/runtime_environment.py` | 267 | Typed runtime-dependency health for the interpreter Hermes is running on | providers |  | stays |
| `providers/sdk_free/__init__.py` | 11 | SDK-free provider clients | providers |  | stays |
| `providers/sdk_free/anthropic.py` | 436 | The `anthropic_messages` wire without the `anthropic` SDK | providers |  | stays |
| `providers/sdk_free/client.py` | 659 | SDK-free provider clients | providers |  | stays |
| `providers/sdk_free/partial_json.py` | 260 | Partial JSON the way the `anthropic` SDK reads a streamed tool input — without `jiter` | providers |  | stays |
| `providers/sdk_free/responses.py` | 36 | The `codex_responses` wire without the `openai` SDK | providers |  | stays |
| `providers/sdk_free/sdk_shapes.py` | 402 | Typed fields of the provider-SDK models the loop reads — GENERATED, do not edit | providers |  | stays |
| `providers/signin.py` | 435 | Provider sign-in as a pollable session, run inside this Hermes | providers |  | stays |
| `providers/source_card.py` | 70 | The dashboard's "Anthropic Account" card names the EFFECTIVE source, and what it benches | providers |  | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `providers/stream_reuse.py` | 71 | Hand a settled provider stream's connection back to the pool instead of dropping it | providers |  | stays |
| `providers/usage_lanes/__init__.py` | 13 | The one usage answer, for `runtime.provider.usage` and the command line's `hermes harness usage` | providers |  | stays |
| `providers/usage_lanes/detect.py` | 92 | The usage-lane vocabulary | providers |  | stays |
| `providers/usage_lanes/fetch.py` | 126 | The one usage answer: one provider's usage, and that answer mapped over every signed-in lane | providers |  | stays |
| `providers/usage_lanes/serialize.py` | 192 | Usage snapshots and envelopes as dicts | providers |  | stays |
| `providers/usage_lanes/table.py` | 68 | The usage-lane table: one strategy per provider, and the lane vocabulary it defines | providers |  | stays |
| `providers/usage_source.py` | 76 | The usage lane under `providers.<id>.credential_source` | providers |  | stays |
| `providers/venv_integrity.py` | 378 | Detects the venv-corruption shapes that a plain import probe reports only as a symptom | providers |  | stays |
| `providers/visibility.py` | 258 | `hermes harness providers` | providers |  | stays |
| `providers/visibility_probes.py` | 89 | The per-probe reads of the provider list | providers |  | stays |
| `running_work/__init__.py` | 251 | Work agents hand each other and what runs in the background | running-work |  | stays |
| `running_work/dispatch/__init__.py` | 19 | Work agents hand each other | dispatch | `dispatch/__init__.py` | moves |
| `running_work/dispatch/agent_chat/__init__.py` | 84 | The agent-chat tool's handlers — imported by `tools/agent_chat_tool.py`, which holds the eight `registry.register` calls and nothing else (upstream discovery imports a `tools/` module only if it | dispatch | `dispatch/agent_chat/__init__.py` | moves |
| `running_work/dispatch/agent_chat/addressing.py` | 210 | `agent_chat_send`'s local target, checked BEFORE the send is accepted | dispatch | `dispatch/agent_chat/addressing.py` | moves |
| `running_work/dispatch/agent_chat/detached.py` | 372 | The dispatch every agent request takes | dispatch | `dispatch/agent_chat/detached.py` | moves |
| `running_work/dispatch/agent_chat/instances.py` | 69 | `agent_add_instance` — a lead agent staffs a workspace with instances of an agent, in one call | dispatch | `dispatch/agent_chat/instances.py` | moves |
| `running_work/dispatch/agent_chat/lane.py` | 111 | The helpers every agent_chat handler shares | dispatch | `dispatch/agent_chat/lane.py` | moves |
| `running_work/dispatch/agent_chat/query.py` | 51 | `harness_query` — the in-turn, read-only harness lookup (HQ1) | dispatch | `dispatch/agent_chat/query.py` | moves |
| `running_work/dispatch/agent_chat/remote.py` | 326 | The far-machine reads | dispatch | `dispatch/agent_chat/remote.py` | moves |
| `running_work/dispatch/agent_chat/schemas.py` | 257 | The six `agent_chat_*` tool schemas and the relay's message limit (a TABLE module | dispatch | `dispatch/agent_chat/schemas.py` | moves |
| `running_work/dispatch/agent_chat/send.py` | 328 | `agent_chat_send` — validate, target, envelope, then dispatch | dispatch | `dispatch/agent_chat/send.py` | moves |
| `running_work/dispatch/agent_chat/threads.py` | 393 | The local roster and thread reads | dispatch | `dispatch/agent_chat/threads.py` | moves |
| `running_work/dispatch/agent_chat_dispatch/__init__.py` | 107 | Execution for every `agent_chat_send` — the target's turn runs natively in this Hermes | dispatch | `dispatch/agent_chat_dispatch/__init__.py` | moves |
| `running_work/dispatch/agent_chat_dispatch/cancel_watch.py` | 97 | The supervisor's cancel watch | dispatch | `dispatch/agent_chat_dispatch/cancel_watch.py` | moves; cut: move -> running_work/dispatch/agent_chat_dispatch/local.py |
| `running_work/dispatch/agent_chat_dispatch/local.py` | 530 | The supervisor pool and the local leg | dispatch | `dispatch/agent_chat_dispatch/local.py` | moves |
| `running_work/dispatch/agent_chat_dispatch/native.py` | 256 | ONE dispatched turn, run natively in this Hermes | dispatch | `dispatch/agent_chat_dispatch/native.py` | moves |
| `running_work/dispatch/agent_chat_dispatch/outcome.py` | 175 | What a dispatched turn's outcome becomes on its row | dispatch | `dispatch/agent_chat_dispatch/outcome.py` | moves |
| `running_work/dispatch/agent_chat_dispatch/remote.py` | 524 | The cross-install leg (Gateway Stage 7) | dispatch | `dispatch/agent_chat_dispatch/remote.py` | moves |
| `running_work/dispatch/agent_request_route.py` | 140 | Where an agent request goes | dispatch | `dispatch/agent_request_route.py` | moves |
| `running_work/dispatch/delivery_capability.py` | 40 | Explicit async-delivery declarations over upstream's session contextvar | dispatch-records | `dispatch_records/delivery_capability.py` | moves |
| `running_work/dispatch/delivery_directive.py` | 208 | Orphan-worktree janitor | dispatch | `dispatch/delivery_directive.py` | moves |
| `running_work/dispatch/delivery_feed.py` | 20 | The dispatch-delivery push feed | dispatch | `dispatch/delivery_feed.py` | moves |
| `running_work/dispatch/dispatch_delivery/__init__.py` | 216 | Serve-hosted delivery drain — the half that makes `wait | dispatch | `dispatch/dispatch_delivery/__init__.py` | moves |
| `running_work/dispatch/dispatch_delivery/accounting.py` | 475 | ACCOUNTING [A]: the typed idle probe, the bounded drain telemetry, and its cross-process mirror file. | dispatch | `dispatch/dispatch_delivery/accounting.py` | moves |
| `running_work/dispatch/dispatch_delivery/completions.py` | 599 | The background-completion lane | dispatch | `dispatch/dispatch_delivery/completions.py` | moves; cut: handin -> chat_turn/engine/operator_gateway_session.py |
| `running_work/dispatch/dispatch_delivery/drain.py` | 319 | The delivery drain's daemon thread (background completions, the sweeps, the drain-state mirror), its in-process liveness/status readers, and the chat send queue's lane for a finished dispatch's delive | dispatch | `dispatch/dispatch_delivery/drain.py` | moves |
| `running_work/dispatch/dispatch_delivery/forge.py` | 463 | The forge and the message it forges | dispatch | `dispatch/dispatch_delivery/forge.py` | moves |
| `running_work/dispatch/dispatch_delivery/vocabulary.py` | 384 | The delivery drain's vocabulary | dispatch-records | `dispatch_records/vocabulary.py` | moves |
| `running_work/dispatch/dispatch_session_policy.py` | 278 | Which chat session a dispatched agent→agent task lands in — ONE authority | dispatch-records | `dispatch_records/dispatch_session_policy.py` | moves |
| `running_work/dispatch/dispatch_store/__init__.py` | 220 | Durable store for DETACHED agent-to-agent dispatches (`wait | dispatch-records | `dispatch_records/store/__init__.py` | moves |
| `running_work/dispatch/dispatch_store/db.py` | 353 | The one database and everything that only reads it | dispatch-records | `dispatch_records/store/db.py` | moves |
| `running_work/dispatch/dispatch_store/delivery.py` | 412 | The delivery-state machine — begin / refund an attempt, mark_delivered, rearm, set_dispatch_owner — and the boot sweep that re-classifies orphaned `running` rows (settling them through `writes.reco | dispatch-records | `dispatch_records/store/delivery.py` | moves |
| `running_work/dispatch/dispatch_store/models.py` | 321 | The dispatch row's vocabulary and codec (a vocabulary/table module — floor-exempt) | dispatch-records | `dispatch_records/store/models.py` | moves |
| `running_work/dispatch/dispatch_store/supervision.py` | 75 | Which dispatches a live supervisor in THIS process still answers for | dispatch-records | `dispatch_records/store/supervision.py` | moves |
| `running_work/dispatch/dispatch_store/writes.py` | 570 | The two writes that CREATE and SETTLE a dispatch row — `record_dispatch` and `record_completion` — the housekeeping a settle triggers (`_prune`, the throttled backlog report), and what arming a  | dispatch-records | `dispatch_records/store/writes.py` | moves |
| `running_work/dispatch/relay_policy.py` | 450 | Relay policy for agent-to-agent chat orchestration | dispatch-records | `dispatch_records/relay_policy.py` | moves |
| `running_work/dispatch/target_policy.py` | 120 | Target-ambiguity policy for agent-chat / mission-chat targeting | dispatch-records | `dispatch_records/target_policy.py` | moves |
| `running_work/running/__init__.py` | 38 | What is running now: running work of every kind, its builds, and cancelling or restarting it | running-work |  | stays |
| `running_work/running/approval_presence.py` | 185 | A pending approval rides the `running_work` section, raised and settled as stream events | running-work |  | stays |
| `running_work/running/build_rows.py` | 329 | The `build` row: one shape for all three sources (plan `build-running-work-2026-10-04.md` §1) | running-work |  | stays |
| `running_work/running/builds/__init__.py` | 39 | Builds as a first-class `running_work` kind — the package map (program rule 16) | running-work |  | stays |
| `running_work/running/builds/control.py` | 280 | Stop and Restart for every build row (plan `build-running-work-2026-10-04.md` §7; OWNER calls 2, 3) | running-work |  | stays |
| `running_work/running/builds/detect.py` | 624 | The DETECTED build source | running-work |  | stays |
| `running_work/running/builds/flutter_argv.py` | 243 | The Flutter argv parser | vocabulary | `vocabulary/flutter_argv.py` | moves |
| `running_work/running/builds/history.py` | 80 | Build history and the ETA it buys (plan `build-running-work-2026-10-04.md` §6) | running-work |  | stays |
| `running_work/running/builds/liveness.py` | 69 | Progress across snapshots | running-work |  | stays |
| `running_work/running/builds/recognizer_flutter.py` | 170 | The Flutter build recognizer | running-work |  | stays |
| `running_work/running/builds/registry.py` | 320 | The announced-job registry | running-work |  | stays |
| `running_work/running/builds/unknowns.py` | 176 | The typed-unknown index | vocabulary | `vocabulary/build_unknowns.py` | moves |
| `running_work/running/builds/vocabulary.py` | 201 | The build vocabulary: the wire enums a `build` row carries, one tuple each, and the limits | vocabulary | `vocabulary/build_words.py` | moves |
| `running_work/running/cancel.py` | 307 | Route a cancel of one piece of running work to its owning subsystem's interrupt seam (`cancel_work`). | running-work |  | stays |
| `running_work/running/chat_turn_facts.py` | 156 | What a chat-turn row reads beside the journal, one fail-safe helper each | running-work |  | stays |
| `running_work/running/ended.py` | 129 | Agent work that ended a moment ago | running-work |  | stays |
| `running_work/running/lanes_build.py` | 432 | The `build` lane: agent-started, announced and detected builds as ONE row kind | running-work |  | stays |
| `running_work/running/lanes_chat_turn.py` | 385 | The in-flight mission-chat turn lane (live | running-work |  | stays |
| `running_work/running/lanes_cron_ledger.py` | 149 | The cron lane's DURABLE answer, for a process that is not the scheduler (RT-RUNNING-WORK-CRON-LANE-ALWAYS-UNAVAILABLE) | running-work |  | stays |
| `running_work/running/lanes_delegation.py` | 394 | The background-delegation lane, keyed on a chat session's durable store. | running-work |  | stays |
| `running_work/running/lanes_dispatch.py` | 287 | The detached-dispatch lane. | running-work |  | stays |
| `running_work/running/lanes_messaging.py` | 70 | The `messaging_turn` lane — a platform message from the moment it queues until its turn settles | running-work |  | stays |
| `running_work/running/lanes_process.py` | 640 | The lanes whose liveness is a PROCESS this runtime owns | running-work |  | stays |
| `running_work/running/lanes_schedule.py` | 76 | The `scheduled_turn` lane — a scheduler fire from the moment it queues until its turn settles | running-work |  | stays |
| `running_work/running/ownership.py` | 196 | Who owns what, honestly | running-work |  | stays |
| `running_work/running/peek.py` | 181 | A bounded read-only look at what one piece of running work is doing (`peek_work`), by kind. | running-work |  | stays |
| `running_work/running/process_presence.py` | 157 | A terminal background process publishes its own START and END on the stream lane | running-work |  | stays |
| `running_work/running/promote.py` | 33 | Send a running foreground tool call to the background (`promote_to_background`). | running-work |  | stays |
| `running_work/running/row_context.py` | 122 | Who asked for a piece of running work, the workspace it runs in, and its plan's steps | running-work |  | stays |
| `running_work/running/rows.py` | 354 | The row and source shape every lane emits | vocabulary | `vocabulary/running_rows.py` | moves |
| `running_work/running/scoped.py` | 205 | What is running now in ONE scope, lean | running-work |  | stays |
| `running_work/running/settled_dispatches.py` | 94 | An account's settled agent requests (dispatches) since a revision, lean | running-work |  | stays |
| `running_work/running/stop_restart.py` | 107 | The operator's Stop and Restart of a running row | running-work |  | stays |
| `running_work/running/surface.py` | 411 | The running-now projection and its row lookup | running-work |  | stays |
| `running_work/running/sweep.py` | 282 | The serve tick for builds | running-work |  | stays |
| `running_work/running/vocabulary.py` | 173 | The running_work vocabulary | vocabulary | `vocabulary/running_words.py` | moves |
| `serve/rpc/serve_rpc/__init__.py` | 313 | The METHOD lane — named JSON-RPC 2.0 methods on the serve transports (the package map, rule 16) | serve |  | stays |
| `serve/rpc/serve_rpc/account_fence.py` | 300 | Whose facts a read answers, declared for every read-tier method, and the workspace fence for the account-owned ones | rpc-methods | `rpc_methods/account_fence.py` | moves |
| `serve/rpc/serve_rpc/admission.py` | 92 | `runtime.admission.*` — the one local-model memory budget, for another Hermes process | rpc-methods | `rpc_methods/admission.py` | moves |
| `serve/rpc/serve_rpc/agent.py` | 335 | `runtime.agent.create` / `place` / `retire` / `duplicate` / `delete` — the agent lifecycle verbs | rpc-methods | `rpc_methods/agent.py` | moves |
| `serve/rpc/serve_rpc/agent_files.py` | 266 | `runtime.agent.files.tree` / `.read` / `.grep` — an agent's files, served by its engine as one tree | rpc-methods | `rpc_methods/agent_files.py` | moves |
| `serve/rpc/serve_rpc/agent_reads.py` | 209 | The agent reads: a workspace's agents as lean rows and their watch, agent templates, and alias resolution. | rpc-methods | `rpc_methods/agent_reads.py` | moves |
| `serve/rpc/serve_rpc/batch.py` | 52 | `runtime.batch.plan / start / status / stop / land / approve` — the dispatcher's console methods | rpc-methods | `rpc_methods/batch.py` | moves |
| `serve/rpc/serve_rpc/board.py` | 371 | `runtime.board.card.add/edit/move/archive/restore` and `runtime.board.resolve_conflict` — the board's console-tier write twins | rpc-methods | `rpc_methods/board.py` | moves |
| `serve/rpc/serve_rpc/build_status.py` | 43 | `runtime.build.status` — is this serve running the code that is installed? Tier read, no params, answered on the read lane; read-only (no write, no event) | rpc-methods | `rpc_methods/build_status.py` | moves |
| `serve/rpc/serve_rpc/caller_scope.py` | 52 | Which account a caller may act as on a request | serve |  | stays |
| `serve/rpc/serve_rpc/channel.py` | 138 | `runtime.channel.message` | rpc-methods | `rpc_methods/channel.py` | moves |
| `serve/rpc/serve_rpc/character_assignment.py` | 70 | Revision-checked agent character commands; independent of office/rendering | rpc-methods | `rpc_methods/character_assignment.py` | moves |
| `serve/rpc/serve_rpc/characters.py` | 420 | `runtime.characters.list/status/thumb/cells/sprite` — the character-sheet read twins; `recolour`, the first write | rpc-methods | `rpc_methods/characters.py` | moves |
| `serve/rpc/serve_rpc/chat.py` | 321 | The chat verbs: `runtime.persona_instance.open_chat`, `runtime.persona.prewarm`, `runtime.chat.message` and `runtime.chat.steer`. | rpc-methods | `rpc_methods/chat.py` | moves |
| `serve/rpc/serve_rpc/chat_goal.py` | 66 | `runtime.chat.goal.set / status / pause / resume / clear` — upstream's goal engine on a chat root | rpc-methods | `rpc_methods/chat_goal.py` | moves |
| `serve/rpc/serve_rpc/chat_prompt_context.py` | 130 | `runtime.prompt_context.chat` | rpc-methods | `rpc_methods/chat_prompt_context.py` | moves |
| `serve/rpc/serve_rpc/chat_reads.py` | 99 | The chat reads: an agent's chats as lean rows, one chat by id, and one agent's chat trace. | rpc-methods | `rpc_methods/chat_reads.py` | moves |
| `serve/rpc/serve_rpc/chat_refusals.py` | 106 | A chat turn's and a chat open's refusals on the wire | rpc-methods | `rpc_methods/chat_refusals.py` | moves |
| `serve/rpc/serve_rpc/chat_send_params.py` | 428 | The chat turn's wire params read into typed sends | rpc-methods | `rpc_methods/chat_send_params.py` | moves |
| `serve/rpc/serve_rpc/chat_verbs.py` | 378 | The chat-family method twins | rpc-methods | `rpc_methods/chat_verbs.py` | moves |
| `serve/rpc/serve_rpc/client.py` | 49 | `runtime.client.capabilities` — a client says which server→client requests it answers | rpc-methods | `rpc_methods/client.py` | moves |
| `serve/rpc/serve_rpc/console_operations.py` | 378 | Native twins of the Agent Console's local operations, behind existing owners. | rpc-methods | `rpc_methods/console_operations.py` | moves |
| `serve/rpc/serve_rpc/console_suggestions.py` | 34 | Authenticated Console suggestion settings and exact-conversation methods. | rpc-methods | `rpc_methods/console_suggestions.py` | moves |
| `serve/rpc/serve_rpc/course.py` | 141 | `runtime.course.*` — agent authoring on a git course, on the method lane (no argv twin) | rpc-methods | `rpc_methods/course.py` | moves |
| `serve/rpc/serve_rpc/default_model.py` | 121 | `runtime.default_model.set` / `.get` — the serve profile's runtime default pair | rpc-methods | `rpc_methods/default_model.py` | moves |
| `serve/rpc/serve_rpc/discussion.py` | 126 | `runtime.discussion.*` — the discussions feature's calls on the authenticated serve method lane | rpc-methods | `rpc_methods/discussion.py` | moves |
| `serve/rpc/serve_rpc/dispatch.py` | 262 | The one reader of `_METHODS` | serve |  | stays |
| `serve/rpc/serve_rpc/events_after.py` | 189 | `runtime.events.after` — Lens-episode and agent-turn events after a durable cursor | rpc-methods | `rpc_methods/events_after.py` | moves |
| `serve/rpc/serve_rpc/gateway_actions.py` | 191 | `runtime.gateway.id` / `.introduce` / `.peers.join` / `.peers.revoke` / `.devices.list` — the gateway verbs' own calls | rpc-methods | `rpc_methods/gateway_actions.py` | moves |
| `serve/rpc/serve_rpc/gateway_peers.py` | 279 | `runtime.gateway.peers.subscribe` / `list` / `roster` — the gateway peer directory verbs a local client calls — and `runtime.gateway.listen.set`, this machine's LAN listen pair (`agent_runtim | rpc-methods | `rpc_methods/gateway_peers.py` | moves |
| `serve/rpc/serve_rpc/health.py` | 48 | `runtime.health` — the `harness health` block on the method lane | rpc-methods | `rpc_methods/health.py` | moves |
| `serve/rpc/serve_rpc/home.py` | 53 | Home's ready next chat | rpc-methods | `rpc_methods/home.py` | moves |
| `serve/rpc/serve_rpc/identity.py` | 46 | Agent Identity transport | rpc-methods | `rpc_methods/identity.py` | moves |
| `serve/rpc/serve_rpc/instance_history.py` | 86 | The operator-authorized native conversation directory. | rpc-methods | `rpc_methods/instance_history.py` | moves |
| `serve/rpc/serve_rpc/lens.py` | 538 | `runtime.lens.*` — Eternia Lens on the method lane (plan `eternia-lens-in-hermes.md` §3) | rpc-methods | `rpc_methods/lens.py` | moves |
| `serve/rpc/serve_rpc/lens_recipes.py` | 106 | `runtime.lens.recipe.*` — a workspace's shared Lens recipes (tier `console`) | rpc-methods | `rpc_methods/lens_recipes.py` | moves |
| `serve/rpc/serve_rpc/level.py` | 286 | `runtime.level.get` / `set` / `clear` — the level document verbs. | rpc-methods | `rpc_methods/level.py` | moves |
| `serve/rpc/serve_rpc/list_watch.py` | 72 | `runtime.lists.subscribe` | rpc-methods | `rpc_methods/list_watch.py` | moves |
| `serve/rpc/serve_rpc/local_inference.py` | 66 | `runtime.embed.texts` and `runtime.vision.tag` — small local ONNX models on the speech pack | rpc-methods | `rpc_methods/local_inference.py` | moves |
| `serve/rpc/serve_rpc/map.py` | 310 | `runtime.map.list` / `get` / `set` / `clear` — the map document verbs. | rpc-methods | `rpc_methods/map.py` | moves |
| `serve/rpc/serve_rpc/media.py` | 517 | `runtime.media.index` / `runtime.media.get` — the media handle verbs and the chunk frame they share with the peer lane. | rpc-methods | `rpc_methods/media.py` | moves |
| `serve/rpc/serve_rpc/messaging.py` | 88 | `runtime.messaging.*` — the messaging verbs as named calls (p10-messaging §3 M1) | rpc-methods | `rpc_methods/messaging.py` | moves |
| `serve/rpc/serve_rpc/method_manifest.py` | 159 | The method lane's manifest | serve |  | stays; cut: registration -> serve/rpc/serve_rpc/agent_files.py; registration -> serve/rpc/serve_rpc/board.py; registration -> serve/rpc/serve_rpc/channel.py; registration -> serve/rpc/serve_rpc/chat_send_params.py; registration -> serve/rpc/serve_rpc/home.py; registration -> serve/rpc/serve_rpc/media.py; registration -> serve/rpc/serve_rpc/read_frames.py; registration -> serve/rpc/serve_rpc/workspace_slots.py |
| `serve/rpc/serve_rpc/office_actor_writes.py` | 388 | `runtime.office.upsert` / `remove` — the two actor-row writes (the prediction/reconciliation leg described in `protocol`'s docstring). | rpc-methods | `rpc_methods/office_actor_writes.py` | moves |
| `serve/rpc/serve_rpc/office_errors.py` | 104 | Store exceptions → JSON-RPC error frames, as data (rule 12) | rpc-methods | `rpc_methods/office_errors.py` | moves |
| `serve/rpc/serve_rpc/office_read.py` | 289 | `runtime.office.get` / `subscribe` / `unsubscribe` — the office READ verbs over the office's one projection (`office.project_office`), and `log_office_write` (the one log line every office w | rpc-methods | `rpc_methods/office_read.py` | moves |
| `serve/rpc/serve_rpc/office_surface_writes.py` | 349 | `runtime.office.surface_update` / `resolve_conflict` — the two surface-level office writes. | rpc-methods | `rpc_methods/office_surface_writes.py` | moves |
| `serve/rpc/serve_rpc/operator_conversation.py` | 78 | Observation and continuation of an existing operator conversation. | rpc-methods | `rpc_methods/operator_conversation.py` | moves |
| `serve/rpc/serve_rpc/operator_history.py` | 136 | Console history controls | rpc-methods | `rpc_methods/operator_history.py` | moves |
| `serve/rpc/serve_rpc/operator_inspection.py` | 147 | Native session capabilities; no session activation or execution. | rpc-methods | `rpc_methods/operator_inspection.py` | moves |
| `serve/rpc/serve_rpc/operator_subagents.py` | 37 | Console-private owned child inspection and commands on the existing lane. | rpc-methods | `rpc_methods/operator_subagents.py` | moves |
| `serve/rpc/serve_rpc/param_readers.py` | 74 | Refusing params readers | serve |  | stays |
| `serve/rpc/serve_rpc/params.py` | 247 | Typed parameter readers shared by the verb families | serve |  | stays |
| `serve/rpc/serve_rpc/peer.py` | 712 | The `peer.*` verbs one runtime serves to another | rpc-methods | `rpc_methods/peer.py` | moves |
| `serve/rpc/serve_rpc/peer_roster.py` | 76 | Who is on a paired install | rpc-methods | `rpc_methods/peer_roster.py` | moves |
| `serve/rpc/serve_rpc/pets.py` | 139 | `runtime.pets.thumb` — a pet's idle-frame portrait, bytes inline, for a remote reader | rpc-methods | `rpc_methods/pets.py` | moves |
| `serve/rpc/serve_rpc/prefab.py` | 202 | `runtime.prefab.list` / `get` / `set` / `clear` -- a profile's user prefab shelf | rpc-methods | `rpc_methods/prefab.py` | moves |
| `serve/rpc/serve_rpc/profile_identity.py` | 37 | `runtime.profile.identity.get` — the serve profile beside the terminal's sticky profile | rpc-methods | `rpc_methods/profile_identity.py` | moves |
| `serve/rpc/serve_rpc/profiles.py` | 66 | `runtime.profiles.avatar` — a profile's avatar image, bytes inline, for a remote reader | rpc-methods | `rpc_methods/profiles.py` | moves |
| `serve/rpc/serve_rpc/project_files.py` | 79 | `runtime.files.status` / `runtime.files.diff` — git status and one file's diff on this device's folder | rpc-methods | `rpc_methods/project_files.py` | moves |
| `serve/rpc/serve_rpc/prompt_reads.py` | 62 | The prompt observability reads | rpc-methods | `rpc_methods/prompt_reads.py` | moves |
| `serve/rpc/serve_rpc/protocol.py` | 571 | The JSON-RPC 2.0 frame vocabulary | serve |  | stays |
| `serve/rpc/serve_rpc/provider.py` | 467 | `runtime.provider.*` — provider catalog, sign-in, refresh, usage and sign-out | rpc-methods | `rpc_methods/provider.py` | moves |
| `serve/rpc/serve_rpc/provider_agent_scope.py` | 88 | Answer a provider read for ONE agent | rpc-methods | `rpc_methods/provider_agent_scope.py` | moves |
| `serve/rpc/serve_rpc/read_frames.py` | 388 | The read-tier calls' shared frame | rpc-methods | `rpc_methods/read_frames.py` | moves |
| `serve/rpc/serve_rpc/realm.py` | 316 | Console Realms routes | rpc-methods | `rpc_methods/realm.py` | moves |
| `serve/rpc/serve_rpc/reasons.py` | 66 | The `data.reason` vocabulary the METHOD lane's own guards spend (rule 14) | serve |  | stays |
| `serve/rpc/serve_rpc/registry.py` | 217 | The `@method` registry — the program's reference implementation of rule 12 | serve |  | stays; cut: registration -> serve/rpc/serve_rpc/batch.py; registration -> serve/rpc/serve_rpc/discussion.py; registration -> serve/rpc/serve_rpc/messaging.py; registration -> serve/rpc/serve_rpc/work_tasks.py |
| `serve/rpc/serve_rpc/request_origin.py` | 74 | Who in Eternia asked: a request's optional `origin`, carried onto the serve's lane receipts | serve |  | stays |
| `serve/rpc/serve_rpc/reverse_lane.py` | 545 | `runtime.gateway.reverse.*` — the phone's grant and outbound lane, the computer's offers and accepts | rpc-methods | `rpc_methods/reverse_lane.py` | moves |
| `serve/rpc/serve_rpc/running_work_scoped.py` | 121 | `runtime.work.running.scoped` | rpc-methods | `rpc_methods/running_work_scoped.py` | moves |
| `serve/rpc/serve_rpc/schedule.py` | 59 | `runtime.schedule.arm / disarm / list / pause / resume` — the desktop runtime's scheduler (`ServeTickScheduler`) | rpc-methods | `rpc_methods/schedule.py` | moves |
| `serve/rpc/serve_rpc/scope.py` | 265 | `runtime.workspace.use` / `runtime.realm.use` — scope activation verbs — and `runtime.realm.set_default`, the account's default-realm pointer, and `runtime.realm.archive` / `runtime.realm.una | rpc-methods | `rpc_methods/scope.py` | moves |
| `serve/rpc/serve_rpc/settles.py` | 81 | `runtime.settles.list` / `runtime.settles.rearm` — the settle outbox's operator verbs (D2.05) | rpc-methods | `rpc_methods/settles.py` | moves |
| `serve/rpc/serve_rpc/skill_grants.py` | 152 | A workspace's own skills and a realm's folder skills | rpc-methods | `rpc_methods/skill_grants.py` | moves |
| `serve/rpc/serve_rpc/skills_pending.py` | 123 | `runtime.skills.pending.list` / `.approve` / `.reject` — staged skill writes (RT-REVIEW-STAGED-SKILL-DOOR) | rpc-methods | `rpc_methods/skills_pending.py` | moves |
| `serve/rpc/serve_rpc/speech.py` | 191 | `runtime.speech.*` — status, load/unload, streaming recognize, synthesize, call settings | rpc-methods | `rpc_methods/speech.py` | moves |
| `serve/rpc/serve_rpc/text.py` | 51 | `runtime.text.summarize` — one auxiliary-task summary through the user's own model | rpc-methods | `rpc_methods/text.py` | moves |
| `serve/rpc/serve_rpc/twin_params.py` | 133 | The keys each argv-twin method honours, for the manifest `params` block (owner ruling L4.22) | serve |  | stays |
| `serve/rpc/serve_rpc/work.py` | 166 | `runtime.work.cancel` / `runtime.work.restart` — Stop and Restart as direct methods (OWNER call 3); `runtime.work.background.promote` — Send to background (RT-LONG-TOOL-CALLS-BACKGROUND) | rpc-methods | `rpc_methods/work.py` | moves |
| `serve/rpc/serve_rpc/work_tasks.py` | 44 | Console-private Task methods (`runtime.work.<operation>`); every board read and git write runs off the reader lane | rpc-methods | `rpc_methods/work_tasks.py` | moves |
| `serve/rpc/serve_rpc/workspace.py` | 175 | Workspace setup and management over the existing store | rpc-methods | `rpc_methods/workspace.py` | moves |
| `serve/rpc/serve_rpc/workspace_reads.py` | 313 | The reads about a workspace, a realm, a board, an operator channel and a workspace's steering | rpc-methods | `rpc_methods/workspace_reads.py` | moves |
| `serve/rpc/serve_rpc/workspace_slots.py` | 370 | `runtime.workspace.slots.*` / `.slot.*` and `runtime.persona.instance.slots.*` — the repo-slot doors (build plan §3.4) | rpc-methods | `rpc_methods/workspace_slots.py` | moves |
| `work/__init__.py` | 292 | Work on the workspace todo boards | work |  | stays |
| `work/boards/__init__.py` | 40 | The todo boards part of the `work` feature | work |  | stays |
| `work/boards/assignee.py` | 55 | Who a row names and who writes it (the operator, a paired device), and whether a named instance exists. | work |  | stays |
| `work/boards/batch/__init__.py` | 47 | The batch dispatcher — ready todo rows planned into thick lanes, run, landed once (dispatcher plan §3) | work-runs | `work_runs/batch/__init__.py` | moves |
| `work/boards/batch/board_source.py` | 109 | `BoardSource` — the production SOURCE (dispatcher plan §2.1) over the boards and the W2 writer | work-runs | `work_runs/batch/board_source.py` | moves |
| `work/boards/batch/dispatcher.py` | 602 | `BatchDispatcher` — plan, start, run, stop, land and approve a batch (dispatcher plan §3.1–§3.5) | work-runs | `work_runs/batch/dispatcher.py` | moves |
| `work/boards/batch/gate.py` | 173 | The landing gate, run by code (row RT-BATCH-GATE-RECEIPT, owner ruling 2026-10-18) | work-runs | `work_runs/batch/gate.py` | moves |
| `work/boards/batch/idle_box.py` | 17 | `idle_box` — whether this box is quiet enough for a quiet-box batch lane to start. | work-runs | `work_runs/batch/idle_box.py` | moves |
| `work/boards/batch/lander.py` | 72 | `GitLander` — `runtime.batch.approve`'s push (dispatcher plan §3.2 `LANDED`, §3.3) | work-runs | `work_runs/batch/lander.py` | moves |
| `work/boards/batch/lane_executor.py` | 277 | `BatchLaneExecutor` — a batch lane run the way the owner's lanes run (dispatcher plan §2.2 B5) | work-runs | `work_runs/batch/lane_executor.py` | moves |
| `work/boards/batch/lane_git.py` | 272 | Where a batch lane works, in git (dispatcher plan §2.2 B5, §3.4) | work-runs | `work_runs/batch/lane_git.py` | moves |
| `work/boards/batch/machine.py` | 383 | The batch → lane → landing state machine (dispatcher plan §3.2, §3.3), as tables | work |  | stays |
| `work/boards/batch/manifest.py` | 411 | The batch manifest — a batch IS this note plus its rows' claim marks (dispatcher plan §3.4) | work |  | stays |
| `work/boards/batch/planner.py` | 403 | The batching policy — ready rows into thick lanes by domain (dispatcher plan §3.1) | work |  | stays |
| `work/boards/batch/requests.py` | 109 | One console batch request | work-runs | `work_runs/batch/requests.py` | moves |
| `work/boards/batch/review.py` | 104 | Review the exact manifest and execution evidence | work-runs | `work_runs/batch/review.py` | moves |
| `work/boards/batch/row_endings.py` | 26 | `ROW_ENDINGS` — a batch lane row's ending, written to its board as the one source write it is. | work-runs | `work_runs/batch/row_endings.py` | moves |
| `work/boards/batch/serve_wiring.py` | 84 | `default_dispatcher` — the serve's `BatchDispatcher` wired over the boards, brains, workspaces and agents. | work-runs | `work_runs/batch/serve_wiring.py` | moves |
| `work/boards/batch/usage.py` | 49 | What a batch lane's run cost | work-runs | `work_runs/batch/usage.py` | moves |
| `work/boards/context.py` | 53 | Resolve chat identity at its existing owner; never persist another binding. | work |  | stays |
| `work/boards/copy_spec.py` | 53 | The editable board template contract | work |  | stays |
| `work/boards/links.py` | 101 | Workspace links refer to existing boards | work |  | stays |
| `work/boards/listing.py` | 143 | The list and inspect reads over a workspace's boards. | work |  | stays |
| `work/boards/model.py` | 103 | Immutable Work scope and bounded wire values | work |  | stays |
| `work/boards/row_facts.py` | 143 | One scoped row and archive index shared by list, inspect and mutation review. | work |  | stays |
| `work/boards/row_mutations.py` | 101 | Prepare exact edits after writer admission | work |  | stays |
| `work/boards/row_policy.py` | 153 | One decision for Work offers and admitted edits | work |  | stays |
| `work/boards/run_targets.py` | 51 | Join exact Work attempts to the existing running-work projection once per requested scope. | work |  | stays |
| `work/boards/serve_hooks.py` | 48 | What the serve hands the Work engine and the scheduler from the boards above their store | work |  | stays |
| `work/boards/service.py` | 295 | Resolve the current runtime's work authority on each call | work |  | stays |
| `work/boards/store.py` | 501 | The Work write operations over a workspace's todo boards and the writer (plan §6.2) | work |  | stays |
| `work/boards/sync.py` | 203 | A workspace's boards read after the writer's sync (steps 1–3 of §5 of the plan) or observed without one, and the board a slot-less start lands in | work |  | stays |
| `work/boards/sync_evidence.py` | 41 | Compare local content and the last known upstream independently | work |  | stays |
| `work/boards/targets.py` | 139 | Resolve opaque Work destinations against the current account's operator chat directory. | work |  | stays |
| `work/boards/wire.py` | 101 | A row's and a board's wire shape | work |  | stays |
| `work/boards/work_store/__init__.py` | 56 | Work on the workspace todo boards — the brain queue notes of every repo the workspace binds | work |  | stays |
| `work/boards/work_store/activity.py` | 169 | A workspace's task activity, kept as a sidecar the snapshot reads (RT-WORKSPACE-SUMMARY-ACTIVITY) | work |  | stays |
| `work/boards/work_store/board.py` | 317 | A workspace's todo boards | work |  | stays |
| `work/boards/work_store/brain_naming.py` | 84 | The brain repository's name | work |  | stays |
| `work/boards/work_store/brain_paths.py` | 237 | The brain-path list Eternia reads | work |  | stays |
| `work/boards/work_store/brain_promotion.py` | 216 | Promotion of the default brain to a remote, only when the person asks | work |  | stays |
| `work/boards/work_store/brain_remote.py` | 114 | What the default brain's remote looks like from here | work |  | stays |
| `work/boards/work_store/brain_skeleton.py` | 123 | The local brain on disk | work |  | stays |
| `work/boards/work_store/checked_out.py` | 137 | A local board's branch moves through the worktree that has it checked out, never under it | work |  | stays |
| `work/boards/work_store/checkout_remote.py` | 521 | The brains' remote check | work |  | stays |
| `work/boards/work_store/close_step.py` | 282 | What one close does to a brain | work |  | stays |
| `work/boards/work_store/commit_times.py` | 134 | A note's last commit time per worktree and tip | work |  | stays |
| `work/boards/work_store/default_brain.py` | 202 | The default brain — a workspace whose repos carry no brain still has a todo board (plan §4) | work |  | stays |
| `work/boards/work_store/engine.py` | 677 | The Work engine — hands each persona-claimed row to its executor, writes the ending back (W3) | work |  | stays; cut: cut -> work/boards/work_store/persona_turn.py |
| `work/boards/work_store/executor.py` | 157 | The EXECUTOR contract — who runs a claimed row (dispatcher plan §2.2; work plan §6.3, W3) | work |  | stays |
| `work/boards/work_store/goal_turns.py` | 401 | An `UNTIL_DONE` Work run | work-runs | `work_runs/goal_turns.py` | moves |
| `work/boards/work_store/grammar/__init__.py` | 127 | The work-queue row grammar — the Python twin of the launcher's `WorkQueueRowParser`; this package is its one door | work |  | stays |
| `work/boards/work_store/grammar/defects.py` | 189 | What is wrong with one row line | work |  | stays |
| `work/boards/work_store/grammar/edits.py` | 233 | `apply`, the pure one-line edit every write-back is (plan `work-on-markdown-2026-10-18.md` §5) | work |  | stays |
| `work/boards/work_store/grammar/notes.py` | 184 | A note's rows parsed, and the queue and archive notes | work |  | stays |
| `work/boards/work_store/grammar/rows.py` | 380 | The work-queue row grammar — the Python twin of the launcher's `WorkQueueRowParser` | work |  | stays |
| `work/boards/work_store/grammar/waits.py` | 67 | The `waits:` segment grammar (FH-QUEUE-WAITS-FIELD; launcher `tool/queue/queue_waits.dart`) | work |  | stays |
| `work/boards/work_store/links.py` | 76 | Single serving-install authority | work |  | stays |
| `work/boards/work_store/models.py` | 113 | Work's value types — the words the dispatcher's lower layers share (RT-BATCH-LAYER-TYPES) | work |  | stays |
| `work/boards/work_store/note_history.py` | 122 | Cold commit times for the notes of one Work board, using Git's path history simplification | work |  | stays |
| `work/boards/work_store/persona_turn.py` | 543 | `PersonaTurnExecutor` — a claimed row runs as one chat turn of the claiming persona instance | work-runs | `work_runs/persona_turn.py` | moves |
| `work/boards/work_store/queue_notes.py` | 71 | Queue notes at the board root or in one visible domain, the layout shared with Eternia. | work |  | stays |
| `work/boards/work_store/reasons.py` | 124 | Every Work refusal, one enum (plan `work-on-markdown-2026-10-18.md` §6.1, §8) | work |  | stays |
| `work/boards/work_store/receipts.py` | 27 | Work receipts — one JSON log line per write, read back from the serve log (plan §6.2) | work |  | stays |
| `work/boards/work_store/schedule_clock.py` | 131 | Our own schedule maths | work |  | stays |
| `work/boards/work_store/schedule_ops.py` | 105 | The schedule verbs — `arm / disarm / list / pause / resume` — shared by `runtime.schedule.*` and the `schedule_manage` tool | work-runs | `work_runs/schedule_ops.py` | moves |
| `work/boards/work_store/schedule_store.py` | 343 | Armed schedules on disk — `store/schedules/<key>.json`, one file per key (dispatcher plan §2.3, §3.4) | work |  | stays |
| `work/boards/work_store/schedule_tool.py` | 88 | `schedule_manage` — the one fork tool over the serve's scheduler (dispatcher plan §4, B4) | work-runs | `work_runs/schedule_tool.py` | dead candidate (only its own door names it; the lane confirms no reader, then deletes) |
| `work/boards/work_store/scheduler.py` | 235 | The SCHEDULER contract — when something fires (dispatcher plan §2.3, stage B1) | work |  | stays |
| `work/boards/work_store/serve_scheduler.py` | 496 | `ServeTickScheduler` — the desktop runtime's scheduler, ticked by the serve (dispatcher plan §2.3, §4; B4) | work-runs | `work_runs/serve_scheduler.py` | moves |
| `work/boards/work_store/sibling_queues.py` | 159 | Read sibling queues from their checkouts and origin, and verify landed commits. | work |  | stays |
| `work/boards/work_store/source.py` | 72 | The SOURCE contract — rows from the workspace's todo boards (dispatcher plan §2.1, stage B1) | work |  | stays |
| `work/boards/work_store/tasks.py` | 331 | Tasks and subtasks across the three brains — the hermes twin of the launcher's `taskDefects` | work |  | stays |
| `work/boards/work_store/until_done.py` | 127 | A persona claim that asks its run to keep going until the task is done (`RT-WORK-CLAIM-RUNS-UNTIL-DONE`) | work |  | stays |
| `work/boards/work_store/waits.py` | 91 | The `waits:` field (row FH-QUEUE-WAITS-FIELD, task TASK-WAITS-ARE-A-FIELD; the hermes twin of `EterniaLauncher/tool/queue/queue_waits.dart`, which sets the shape) | work |  | stays |
| `work/boards/work_store/wake.py` | 209 | Waking the rows a close unblocks (launcher row BRAIN-QUEUE-CLOSE-WAKES-DEPENDENTS, the hermes twin of `EterniaLauncher/tool/queue/queue_wake.dart`) | work |  | stays |
| `work/boards/work_store/worktrees.py` | 401 | Hermes's own worktree of a Work board's checkout | work |  | stays |
| `work/boards/work_store/writer.py` | 482 | The Work writer — one reviewed operation set per commit, in hermes's own worktree, pushed fast-forward (plan §5) | work |  | stays |
| `work/course/__init__.py` | 9 | The course part of the `work` feature | course | `course/__init__.py` | moves |
| `work/course/course_authoring.py` | 473 | Agent authoring on a git course | course | `course/course_authoring.py` | moves |
| `work/course/course_tool.py` | 191 | `course_checkout` / `course_commit` / `course_pull_request` — a persona authors a git course | course | `course/course_tool.py` | moves |
| `work/locations.py` | 91 | Where work keeps its machine-local files under the store root | work |  | stays |
| `hermes_cli/harness_parts/serve/__init__.py` | 244 | `hermes harness serve` — the package map (program rule 16) | serve-process | `serve_process/__init__.py` | moves |
| `hermes_cli/harness_parts/serve/argv_lane.py` | 273 | The argv lane: one request's record, and :class:`ArgvLane` — the harness parser tree its serve was handed and `dispatch` with its three typed exits (RL-24). | serve-process | `serve_process/argv_lane.py` | moves; cut: knot -> hermes_cli/harness_parts/errors.py |
| `hermes_cli/harness_parts/serve/background_workers.py` | 192 | The workers a serve runs beside its request lanes, started after `ready` and joined at its end | serve-process | `serve_process/background_workers.py` | moves |
| `hermes_cli/harness_parts/serve/boot.py` | 487 | Boot-time helpers the loop and `_cmd_serve` call once | serve-process | `serve_process/boot.py` | moves |
| `hermes_cli/harness_parts/serve/boot_greeting.py` | 96 | The store root and the three greeting blocks a serve reads before `ready` | serve-process | `serve_process/boot_greeting.py` | moves |
| `hermes_cli/harness_parts/serve/boot_records.py` | 172 | The serve's records on disk | serve-process | `serve_process/boot_records.py` | moves |
| `hermes_cli/harness_parts/serve/boot_sockets.py` | 350 | The serve's sockets at boot | serve-process | `serve_process/boot_sockets.py` | moves |
| `hermes_cli/harness_parts/serve/boot_steps.py` | 42 | The serve boot's one rule for its bookkeeping steps | serve-process | `serve_process/boot_steps.py` | moves |
| `hermes_cli/harness_parts/serve/boot_sweeps.py` | 122 | The boot sweeps a serve runs before `ready`, in order, each fail-open and timed | serve-process | `serve_process/boot_sweeps.py` | moves |
| `hermes_cli/harness_parts/serve/commands.py` | 487 | The two CLI entry points, `_cmd_serve` and `_cmd_serve_connect`, and the stdio pipe claim. | harness-cli | `hermes_cli/harness_parts/serve_commands.py` | moves |
| `hermes_cli/harness_parts/serve/constants.py` | 632 | `hermes harness serve --ndjson` — persistent stdio bridge (schema v1) | serve-process | `serve_process/constants.py` | moves |
| `hermes_cli/harness_parts/serve/daemon_shell.py` | 71 | The desktop serve's daemon shell | serve-process | `serve_process/daemon_shell.py` | moves |
| `hermes_cli/harness_parts/serve/drain.py` | 418 | The drain: the `_DrainState` record, the deadline policy, and the session's drain lane (the monitor thread, the ONE terminal frame, the exit watchdog). | serve-process | `serve_process/drain.py` | moves |
| `hermes_cli/harness_parts/serve/drain_ops.py` | 233 | The serve's lifecycle ops | serve-process | `serve_process/drain_ops.py` | moves |
| `hermes_cli/harness_parts/serve/end_reason.py` | 357 | Why a serve process ended | serve-process | `serve_process/end_reason.py` | moves |
| `hermes_cli/harness_parts/serve/frames.py` | 329 | The frame lane's I/O primitives | serve-process | `serve_process/frames.py` | moves |
| `hermes_cli/harness_parts/serve/gateway_listener.py` | 95 | Describe a gateway setting on a serve that does not own the desktop socket. | serve-process | `serve_process/gateway_listener.py` | moves |
| `hermes_cli/harness_parts/serve/handle_message.py` | 167 | The shared dispatcher | serve-process | `serve_process/handle_message.py` | moves |
| `hermes_cli/harness_parts/serve/handshake.py` | 309 | The serve's handshake and identity ops | serve-process | `serve_process/handshake.py` | moves |
| `hermes_cli/harness_parts/serve/in_memory.py` | 396 | The serve loop's third transport | serve-process | `serve_process/in_memory.py` | moves; cut: knot -> hermes_cli/harness_parts/chat_turn_argv.py |
| `hermes_cli/harness_parts/serve/lanes.py` | 683 | The pool lanes: one argv request run end to end, and the two seams the METHOD lane uses to put work on the same pool (a whole chat turn; a deferred reply) | serve-process | `serve_process/lanes.py` | moves |
| `hermes_cli/harness_parts/serve/launcher_supervision.py` | 173 | The serve's half of launcher supervision | serve-process | `serve_process/launcher_supervision.py` | moves |
| `hermes_cli/harness_parts/serve/liveness.py` | 85 | The serve's liveness wiring | serve-process | `serve_process/liveness.py` | moves |
| `hermes_cli/harness_parts/serve/manifest.py` | 191 | The ops manifest and the gateway pairing/credential classifiers — the op and credential vocabularies `serve` advertises on its greeting, read by the loop and the gateway listener. | serve-process | `serve_process/manifest.py` | moves |
| `hermes_cli/harness_parts/serve/operator_interrupt.py` | 27 | Exact operator interruption on the existing serve inflight table. | serve-process | `serve_process/operator_interrupt.py` | moves |
| `hermes_cli/harness_parts/serve/queued_turn_origin.py` | 179 | Who sent a queued chat send, and where its turn answers when it runs | serve-process | `serve_process/queued_turn_origin.py` | moves |
| `hermes_cli/harness_parts/serve/queued_turns.py` | 260 | The serve's half of the busy-root send queue | serve-process | `serve_process/queued_turns.py` | moves |
| `hermes_cli/harness_parts/serve/ready_frame.py` | 80 | The `ready` frame a serve announces, and the prewarm thread started just before it | serve-process | `serve_process/ready_frame.py` | moves |
| `hermes_cli/harness_parts/serve/recover_command.py` | 47 | The local command's argument and result boundary. | harness-cli | `hermes_cli/harness_parts/serve_recover_command.py` | moves |
| `hermes_cli/harness_parts/serve/request_dispatch.py` | 319 | The serve's request dispatch | serve-process | `serve_process/request_dispatch.py` | moves |
| `hermes_cli/harness_parts/serve/request_pool.py` | 260 | The serve's request workers, and the one-handler rule for a chat turn (lane h-pool-starve) | serve-process | `serve_process/request_pool.py` | moves |
| `hermes_cli/harness_parts/serve/reverse_lanes.py` | 91 | The serve's reverse lanes | serve-process | `serve_process/reverse_lanes.py` | moves |
| `hermes_cli/harness_parts/serve/serve_ending.py` | 236 | How a serve ends: the stdio reader's loop, the drain's terminal, the plain shutdown, the stdio owner | serve-process | `serve_process/serve_ending.py` | moves |
| `hermes_cli/harness_parts/serve/serve_homes.py` | 119 | The homes a serve captures at boot, the chat registry it opens, and the machine declarations it makes | serve-process | `serve_process/serve_homes.py` | moves |
| `hermes_cli/harness_parts/serve/session.py` | 506 | `ServeSession` — one serve process's state and its boot order | serve-process | `serve_process/session.py` | moves; cut: knot -> hermes_cli/harness_parts/mission_chat_door_binding.py |
| `hermes_cli/harness_parts/serve/settle_commands.py` | 133 | `harness serve settles` / `harness serve settles rearm` — the argv fallback (D2.05) | harness-cli | `hermes_cli/harness_parts/serve_settle_commands.py` | moves |
| `hermes_cli/harness_parts/serve/settle_push.py` | 288 | The settle push: every chat-turn settle, pushed to the launcher until it acks | serve-process | `serve_process/settle_push.py` | moves |
| `hermes_cli/harness_parts/serve/shell.py` | 149 | The serve's PROCESS shell, apart from its dispatch | serve-process | `serve_process/shell.py` | moves |
| `hermes_cli/harness_parts/serve/subscriptions.py` | 218 | The socket lanes' plumbing | serve-process | `serve_process/subscriptions.py` | moves |
| `hermes_cli/harness_parts/serve/suggestion_wiring.py` | 29 | What the serve hands console drafts | serve-process | `serve_process/suggestion_wiring.py` | moves |
| `tools/agent_chat_tool.py` | 238 | Agent chat tool — agent-to-agent orchestration over the canonical chat lane | dispatch |  | stays |
| `tools/course_tool.py` | 40 | Course authoring persona tools — the registrar for `agent_runtime.work.course.course_tool` (RT-COURSE-PERSONA-TOOLS) | course |  | stays |
