# The mid-size upper features: is each one job, and does each split keep imports pointing down (hermes-agent, read-only)

Lane w1220zi-hmmidupper, 2026-12-20. Measured on `origin/main` `a03e851e31` (LL lower and B serve landed; the ten
features below have not moved). Nothing committed. Built on `docs/agent-runtime-harness/planned/end-state-target-map-2026-12-20.md` with `docs/agent-runtime-harness/planned/end-state-target-map-review-2026-12-20.md` accepted on
top (final feature per file from the appendix; `live-turn`, `chat-start`, running-work words at home, `operator-turn`
below `turn-engine`). Scope is the owner's two questions only: the jobs inside each feature, and whether every split
keeps imports pointing down the feature order. No upstream-duplication or bloat read.

How it was done. Ten Sonnet helpers listed jobs per feature from the code (their listings, each claim marked READ or
LISTING, are `mu/h_<feature>.md`). The verdicts are mine. Every split and every re-homed file below was then checked
by my own import walk, not the helpers': `mu/finalsim.py` gives each file its proposed feature, inserts the new
features into the order, resolves lazy door names to the module owning the name, and lists every production import
site that points up the order, before and after. Scripts and listings:
`(a scratch simulator, not kept)` (`lib.py`, `split.py`, `fb.py`, `finalsim.py`, `an_<feature>.txt`,
`h_<feature>.md`).

Not checked: the design lanes' four-arm `tl2/` simulator was not re-run end to end (it needs the new parts added to
its design table, which is each split lane's first step); I checked the against-order arm and, because the order is
total, any cycle between two of the new features (it would show as an upward site). Inner-folder layout of the new
features is not designed here. Door lists are the names outside callers import today (helpers' section D), not a
designed surface. Tests were not read.

## Headline

| feature (raw lines) | jobs found | verdict | downward only |
|---|---|---|---|
| operator-turn (7.2k) | 2 + riders | split out `session-recovery` (0.8k); receives 1.8k that is its job | holds, 0 new upward sites |
| running-work (7.8k with its words) | 2 | split out `builds` (2.0k) | holds with 1 cut (`builds/control.py:68`) |
| dispatch (7.0k) | 2 + 2 strays | split into `dispatch` (send, 4.3k) and `dispatch-delivery` (2.5k) | holds, 0 new upward sites; the two halves share no import |
| chat-history (6.7k) | 4 | split into `chat-heads`, `workspace-checkpoints`, `chat-history` (reads) | holds, 0 new; the undo part needs 1 cut to leave |
| chats (6.6k) | 3 + strays | split out `chat-wire` and `chat-questions` | holds, 0 new; removes 2 of today's upward sites |
| chat-actions (6.2k) | 8, sharing 2 import sites | not a feature: dissolves into 5 named features, 0.7k to operator-turn | holds, 0 new |
| chat-views (5.6k) | 3 | split into `chat-views` (show), `chat-verbs`, `chat-undo` | holds, 0 new |
| discussions (4.8k) | 1 | no split | n/a |
| turn-context (4.6k) | 1 + 2.2k of strays | no split; strays go to six existing or new features | holds, 0 new; chat-warmup as a home does NOT hold |
| work-runs (3.6k) | 3 | split into `row-turns`, `work-batches`, `work-schedules` | holds, 0 new |

Whole proposal simulated at once: today's 26 upward sites among final features (not checked one by one against the plan's cut list)
become 28: two removed (`agents -> turn-context` clarify bridge, `chats -> chat-history` owner refusal), four added,
and the four are exactly the two cuts named below (3 sites in `history_controls.py`, 1 in `builds/control.py`). With
those two cuts: 24. No other new against-order edge, no cycle between any two of the new features.

**Lines that re-home against end-state-target-map-2026-12-20 + review: 26.4k in 126 files** (21.3k stay together as a named part of
their parent, 5.1k go to a different feature). Every one of these files has not moved yet, so each
still moves once.

Correction to main's two glances:

- **work-runs: confirmed, three jobs** (batch 1,941 / claimed row as a turn 945 / scheduler 690), no cycle, 5 import
  sites between them, all into `persona_turn.py`.
- **turn-context: one job, confirmed, but the strays are 2.2k not 1.7k, and chat-warmup is the wrong home for the
  warmup files.** `operator_turn_policy.py:34,37` and `operator_turn_runtime.py:26` import them, and operator-turn
  sits below chat-start; `mission_chat_actor_reuse_key.py` is imported by `mission_chat_turn_context.py:75` itself.
  Sending the three to chat-start adds 8 upward sites. The two warmup files go to operator-turn instead (0 new
  sites); the reuse key stays.

## The order with the new features (new in bold)

`... skills chats` **`chat-wire chat-questions`** `providers chat-turn live-turn dispatch-records agents board`
*(option: **`builds`** here)* `chat-tools characters` **`chat-heads workspace-checkpoints`** `chat-history`
**`chat-live-log chat-settings chat-mint chat-goals chat-lists`** `devices console speech turn-context`
**`session-recovery`** `operator-turn turn-engine dispatch` **`dispatch-delivery builds`** `running-work
agent-lifecycle chat-start chat-views` **`chat-verbs chat-undo`** `discussions launcher-supervision lens work course`
**`row-turns work-batches work-schedules`** `workspace-admin messaging ...`

Every new feature sits in its parent's slot, in the internal order the imports give (runbook "A split's parts keep
their parent's slot" (a)). Two leave the parent's slot and need approval by name (b): `chat-wire` and
`chat-questions` stay in `chats`' slot, so they are (a); the (b) cases are `builds` if the owner takes the lower
slot (question 2), and the single files sent to another existing feature, each listed with its bounds below.

## Per feature

Lines are raw production .py lines. "Bounds" for a file sent elsewhere = the highest-ordered feature it imports and
the lowest-ordered feature importing it (`mu/fb.py`); a file may live anywhere between the two.

### work-runs (18 files / 3,576): three jobs. Split in three.

| new feature | its one job | files / lines | door (names outside callers use) |
|---|---|---:|---|
| `row-turns` | Runs one claimed board row as a chat turn of the agent that claimed it | `work_store/persona_turn.py` 544, `goal_turns.py` 401 = 2 / 945 | `PersonaTurnExecutor`, `OriginKind`, `ORIGIN_KIND_KEY`, `instance_runs_here`, `stop_with_goal` |
| `work-batches` | Plans ready rows into a batch of lanes, runs them, gates and lands the batch once | `work/boards/batch/*` 13 / 1,941 | `BATCH_OPERATIONS`, `batch_request`, `default_dispatcher` |
| `work-schedules` | Fires scheduled work on the serve's tick | `serve_scheduler.py` 497, `schedule_ops.py` 105, `schedule_tool.py` 88 = 3 / 690 | `ServeTickScheduler`, `start_schedule_ticker`, `OPS`, `execute`, `handle_schedule_manage` |

- **Edges between them (checked, `split.py`):** batch -> row-turns 4 sites (`dispatcher.py:306`,
  `lane_executor.py:38` x2, `serve_wiring.py:71`), schedules -> row-turns 1 (`serve_scheduler.py:444`, lazy). Nothing
  the other way, nothing between batch and schedules (a schedule fire starts a batch through a callback,
  `serve_scheduler.py:466-470`).
- **Downward only: holds.** Order `row-turns < work-batches < work-schedules` in work-runs' slot. Highest imports:
  row-turns chat-start (`persona_turn.py:239`), batches chat-views (`dispatcher.py:135`, `price_turn_usage`),
  schedules dispatch (`serve_scheduler.py:131`). Lowest importers: messaging, rpc-methods, rpc-methods.
- The schedule records, clock and trigger contract (`schedule_store`, `scheduler`, `schedule_clock`, 709 lines)
  stay in `work`: `work_store/engine.py:63,578` imports them, so they cannot follow the scheduler up.
- `row-turns` is the part the daemon-delete lane is cutting; if that lane removes it, the split is two features.
- **Landing:** A (the work split). The three folders are created there instead of one `work_runs/`.

### turn-context (24 files / 4,556): one job, with 2.2k that is not it.

- **The job (stays, 11 files / 2,341):** what the model is told for one turn: `mission_chat_prompts` 307,
  `mission_chat_turn_context` 424, `mission_chat_turn_resolvers` 242, `mission_chat_turn_plan` 105,
  `mission_chat_skill_preload` 154, `mission_chat_tail_roster` 137, `mission_chat_workspace_context` 128,
  `volatile_tail` 334, `surface_prompt_note` 130, `prompt_guidance` 177, and `mission_chat_actor_reuse_key` 203 (the
  digest of those inputs; `mission_chat_turn_context.py:75` builds it, so it is part of assembling the context).
- **Strays (13 files / 2,215), each to the feature whose job it is. All checked: 0 new upward sites.**

| file | lines | what the code does | goes to | bounds (imports up to / lowest importer) |
|---|---:|---|---|---|
| `first_turn_warmup.py`, `prewarmed_system_prompt.py` | 582 | pays first-turn costs ahead; stashes the prompt upstream built and hands it to the first turn | operator-turn | turn-context / operator-turn |
| `mission_chat_phases.py`, `mission_chat_phase_hooks.py` | 485 | timing marks for one turn | turn-engine | live-turn / turn-engine |
| `repo_context.py` | 417 | harness worktree inventory, patch capture, removal; repo labels for `status dirty` | doctor (with dispatch's janitor, below) | install-roots / dispatch (the janitor only) |
| `mission_chat_clarify.py` | 145 | captures an agent's question and ends the turn with it | `chat-questions` (new, from chats) | none / agents |
| `qa_turn_overrides.py` | 120 | validates QA-only turn limits at admission | turn-engine | none / turn-engine |
| `operator_gateway_goal.py` | 115 | reads the goal judge's verdict for the turn | `chat-goals` (new, from chat-actions) | chat-actions / operator-turn |
| `voice_call_rules.py` | 96 | returns voice-call settings to a client | speech | none / rpc-methods |
| `turn_secrets.py` | 90 | context variables for credentials a tool reads | turn-engine | none / turn-engine |
| `preparation_reads.py` | 84 | caches persona-instance scans for one request | turn-engine | agents / turn-engine |
| `turn_reasoning.py` | 44 | picks the reasoning effort the agent sends | operator-turn | chat-history / operator-turn |
| `mission_chat_persona.py` | 37 | resolves which persona a target names | agents | agents / turn-engine |

- Moving the clarify bridge down also removes one of today's upward sites
  (`agents/identity/mission_chat_turn_inputs.py:17`).
- **Landing:** D for the files going to operator-turn, turn-engine, speech, agents, doctor. The two going to the new
  chat features (`mission_chat_clarify`, `operator_gateway_goal`) are held out of D and move in E, so they move once.

### operator-turn (44 files / 7,199): two jobs. Split out `session-recovery`; three groups arrive.

- **Job A (stays): runs one agent turn on upstream's engine under Eternia's per-turn policy.** Profile runner 1,036,
  turn policy 2,056, progress and tool payloads 919, the in-process gateway seam (door, session actor, turn submit,
  agent build, peer, app-function link) 1,460, model-input measurement 686, four small gateway extensions 134
  (`compute_model_selection`, `session_info_scope`, `ssh_remote_cwd`, `answer_receipts`). The runner, policy,
  progress and measurement groups import each other both ways; the seam is imported by them at 4 sites and imports
  none of them (checked). One job.
- **Job B: `session-recovery` (8 files / 770).** What a client needs to recover a gateway session after a drop or a
  crash: whether a turn was executing, the replay position, the history delivery, releasing a settled session
  (`gateway/session_execution` 230, `execution_result` 15, `inflight_recovery` 41, `contracts_recovery` 107,
  `recovery_history` 116, `recovery_history_delivery` 96, `session_recovery` 96, `session_retirement` 69). Upstream
  `tui_gateway` files and `serve/rpc/gateway_extensions.py` call it; no file of job A does except
  `in_process_peer.py:281` (`serving_worker`). It imports nothing of job A (checked). Door: the names
  `tui_gateway/compute_host.py`, `session_lifecycle.py`, `methods_session.py`, `session_reaper.py`,
  `contracts/__init__.py` import today.
- **Downward only: holds.** `session-recovery` directly below `operator-turn`; highest import chat-history.
- **Leaves:** `operator_execution.py` (117, execution status by turn id; importers turn-engine, chat-start,
  chat-views) to turn-engine, as the review already said.
- **Arrives (its job, all importers at or above operator-turn, 0 new upward sites):** the worker bindings from
  chat-actions (`worker_permissions`, `worker_skills`, `worker_subagents`, 610: the permission mode, skills and
  child contracts bound per turn in the gateway worker); the native conversation peer from chats (`native_peer`,
  `process_evidence`, `process_index`, 551; only `in_process_peer.py` imports them); the warmup pair and
  `turn_reasoning` from turn-context (626).
- **After:** operator-turn 8,099, one job. The model-input measurement (686) is prompt-observability's job by
  name; sending it there needs one cut (`operator_turn_conversation.py:18` attaches it directly) and would leave
  operator-turn at 7.4k. Not recommended as part of the move: it turns a direct call into a listener.
- **Landing:** D.

### running-work (34 files / 7,811 with its words at home): two jobs. Split out `builds`.

- **Job A (stays, 26 files / 5,988): what is running now, and stopping it.** Row words and rows, ownership, the ten
  lane collectors, the surface, scoped read, peek, cancel and restart, the build lane's collector and its tick
  (`lanes_build`, `build_rows`, `sweep`), pending approvals as a lane, process start/end events.
- **Job B: `builds` (9 files / 2,024).** Knows the app builds on this machine: recognises a Flutter build command,
  scans for running builds, keeps the announced-build registry and history, says if one is alive, stops and
  restarts one (`running/builds/*` including its words `vocabulary.py`). Door: `FlutterBuild`, `flutter_builds`,
  `registry_dir`, `stop_build`, `restart_build`, `build_log_tail`, `mcp_job_keys`.
- **Edges (checked):** running-work -> builds 14 sites (the collector, peek, cancel). builds -> running-work 1 site:
  `builds/control.py:68` lazily imports `_head_home` from `running/ownership.py:17`.
- **Downward only: holds with that one cut.** `_head_home` reads only install-roots; move it down (install-roots or
  `builds`) and the edge is gone.
- **Slot.** (a) In running-work's slot, directly below it. (b) `builds` imports nothing above workspaces, so it can
  sit below `chat-tools`; that makes `chat_tools/flutter_build_guard.py:33 -> flutter_argv` legal and drops that
  site from the cut list (question 2).
- Riders that stay: `settled_dispatches.py` (94, reads finished dispatches; rpc-methods only), `promote.py` (33).
- **Landing:** C (the landing that already moves the dispatch rows out of `running_work/`).

### dispatch (27 files / 7,004): two jobs that share no import. Split in two; two strays leave.

| new feature | its one job | files / lines |
|---|---|---:|
| `dispatch` (keeps the name) | An agent sends a message to another agent's chat and the turn it asks for is run, here or on a paired machine | `tools/agent_chat_tool.py`, `agent_chat/*`, `agent_chat_dispatch/*`, `agent_request_route.py` = 19 / 4,266 |
| `dispatch-delivery` | Delivers finished work back into the chat that is waiting for it | `dispatch_delivery/*` (forge, drain, accounting, completions), `delivery_feed.py`, `chat_root_send_runner.py` = 7 / 2,530 |

- **Edges (checked):** none in either direction between the two (the row in dispatch-records is the hand-over).
  Inside `dispatch`, send, local run, remote run and the thread reads import each other both ways: one job.
- **Downward only: holds**, either order; both import up to turn-engine, lowest importers are serve / rpc-methods.
- `completions.py` (599) delivers finished background processes and forks, not dispatch rows; it is the same job
  (deliver something finished into the waiting chat) and uses `forge_delivery_turn`, so it stays in
  `dispatch-delivery`.
- **Stray inside delivery: `chat_root_send_runner.py` (438).** It runs a busy chat's queued sends, operator sends
  included; that is turn-engine's send queue. It is here only because line 52 imports `DispatchDeliveryLane` for
  its lane table (line 129). Sending it to turn-engine adds exactly that one upward site (checked); the cut is to
  register the delivery lane into the table from above (question 3).
- **Stray: `delivery_directive.py` (208), the orphan-worktree janitor.** No import link to any dispatch file;
  callers are `doctor/probes.py` and `harness-cli`. With turn-context's `repo_context.py` (417; the janitor is its
  only caller besides two label helpers `harness-cli` uses) it is 625 lines of one job, reaping harness worktrees
  no open run owns. Both go to `doctor`: imports reach only install-roots and store; importers are doctor and
  harness-cli (0 new upward sites).
- Doors: `dispatch`: `agent_chat_send`, `agent_chat_dispatches`, `resolve_chat_lane_target`, the
  `agent_chat_dispatch` names `running/cancel.py` uses. `dispatch-delivery`: `start_delivery_drain`,
  `delivery_drain_status`, `DISPATCH_DELIVERY_SUBSCRIPTIONS`, `DISPATCH_DELIVERY_WATCH_KEY`,
  `start_queued_send_runner`, `RunnerPolicy`, `queued_request_id`, `QUEUED_SEND_PROBE_OWNER`.
- **Landing:** C (with the review's grouping, L8 is in C).

### chat-history (29 files / 6,701): four jobs. Split in three; one part joins `chat-undo`.

| new feature | its one job | files / lines |
|---|---|---:|
| `chat-heads` | Finds which stored session is a chat's head and keeps its row in place: owner, model, minted before the pointer is bound | `chat_heads` 355, `persona_chat_session` 686, `persona_chat_durability` 374, `chat_list_moves` 149 = 4 / 1,564 |
| `workspace-checkpoints` | A workspace's file checkpoints per turn and their reviewed restore | `checkpoint_config` 20, `checkpoint_reviewed_restore` 594, `turn_checkpoints` 91 = 3 / 705 |
| `chat-history` (keeps the name) | Reads a saved chat back: curated transcript, search, tool trace, and who may address it | `persona_chat_history/` (transcript 12 files, trace 3), `conversation_access`, `operator_session_access` = 17 / 3,459 |

- **Edges (checked):** `chat-heads` imports nothing from the readers. Readers -> heads 1 site
  (`conversation_access.py:42`). The checkpoint files import no other chat-history file and none imports them.
  Durability -> list moves -> session row -> durability is a three-file loop inside `chat-heads`.
- **`history_rows.py` (537) and `deliveries.py` (73) are the roster's reads** (callers: `summary.py`,
  `instance_history.py`, the console inspection). With them in the readers, heads and readers import each other
  (`history_rows.py:22-24` -> curation, text, trace rows). They go to `chat-lists` (from chat-actions, below), which
  sits above both; then every edge runs one way.
- **`history_controls.py` (327) and `history_cancellation.py` (14) are undo** (previews, the receipted undo and
  redo, prefix branches). They belong in `chat-undo` with chat-views' undo files. **One cut needed:** three generic
  helpers in `history_controls.py` (`update_session_meta` :108, `get_resume_message_watermark` :120,
  `display_history_through` :129) are imported by `session-recovery` (`session_execution.py:9`,
  `session_recovery.py:6`, `recovery_history.py:10`). Move those three functions down (to `chats`' session reads)
  and the file can leave; without the cut it stays in chat-history as a stray.
- **Downward only: holds** in the order `chat-heads < workspace-checkpoints < chat-history`. Not mine but seen:
  `agents/identity/persona_assignments/chat_binding.py:283` imports `first_bind_chat_head` (agents is below).
- **Landing:** E.

### chats (41 files / 6,587): three jobs. Split out `chat-wire` and `chat-questions`; small files go home.

- **Job A (stays, 27 files / 3,779): where a saved chat is kept and who owns it.** Which state.db is the store
  (scope, scope model, head records, policy), opening and writing it, lineage stamp, owners and the caller checks,
  mint receipts, locations, chat activity, the doors (599).
- **Job B: `chat-wire` (5 files / 994).** Bounds and redacts the chat text a model receives on this lane and
  accounts for it (`persona_chat_continuity/{__init__,bounds,content,wire}`, `native_persistence`). Imports nothing
  above vocabulary; no store file imports it or is imported by it (checked).
- **Job C: `chat-questions` (3 files / 1,059).** An agent's open questions to the operator: the tickets, their
  index, binding an answer to the thread that asked, and the capture that ends the turn with the question
  (`clarify_tickets` 472, `clarify_index` 442, plus `mission_chat_clarify` 145 from turn-context). Imports the store
  at 3 sites (`chat_activity`, `auxiliary_chat`); nothing in the store imports it.
- **Downward only: holds.** `chats < chat-wire < chat-questions` in chats' slot.
- **Small files that leave (0 new upward sites):** `conversations/{native_peer,process_evidence,process_index}`
  (551) to operator-turn; `conversations/prompt.py` (34, attachment limits; live-turn only) to live-turn;
  `chat_live_log/__init__.py` (177, a door over four chat-actions files) to `chat-live-log`;
  `session_control_store.py` (38) and `queue_skill.py` (100) to `chat-settings`. The last removes today's one
  upward site out of chats (`queue_skill.py:70` -> `chat_owner_refusal`).
- Riders that stay because lower features import them: `conversations/model.py` + `store.py` (242; live-turn imports
  `ConversationRefusal`), `history_recovery.py` (34; live-turn `chat_turn_reservations.py:386`), `transcript_order.py`
  (138), `persona_chat_identity.py` (121).
- **Landing:** E.

### chat-actions (24 files / 6,279): eight jobs. It is not a feature; it dissolves.

Its job line is a list, and the code agrees: the eight groups share two import sites in total
(`persona_chat_root_mint.py:338` -> one constant; `harness_query/core.py:220` -> `summary`), and no two import each
other (checked).

| new feature | its one job | files / lines |
|---|---|---:|
| `chat-live-log` | Keeps a live, greppable mirror of each chat on disk | `chat_live_log/{files,backfill,lines,writes}` + the door from chats = 5 / 1,281 |
| `chat-settings` | A chat's settings: approval mode, speed, model choices, standing rule, skills queued for the next turn | `session_controls` 429, `session_model_catalog` 148, `chat_standing_rule` 162, + `session_control_store`, `queue_skill` from chats = 5 / 877 |
| `chat-mint` | Creates a chat root once, and moves a saved chat to another instance of its agent | `persona_chat_root_mint` 438, `persona_chat_move` 252 = 2 / 690 |
| `chat-goals` | A chat's standing goal: set it, judge it, continue it turn by turn | `chat_goal` 360, `chat_goal_loop` 204, `mission_goals` 200, + `operator_gateway_goal` from turn-context = 4 / 879 |
| `chat-lists` | Lists an agent's chats: newest first, live ones, the bound instance, pages per account | `summary` 695, `instance_history` 339, `chat_list` 191, `clarify_waiting` 103, `operator_channels/{instances,vocabulary}` 565, `harness_query/` 371, + `history_rows`, `deliveries` from chat-history = 10 / 2,874 |

- **To existing features:** the three `worker_*` files (610) to operator-turn; `suggestion_context.py` (108, whether
  the latest turn may get a Console draft; its only caller is `console/drafts/service.py:19`) to console.
- **Downward only: holds** in the order `chat-live-log < chat-settings < chat-mint < chat-goals < chat-lists`.
  Highest imports: dispatch-records, chat-tools, agents, agents, chat-tools. Lowest importers: devices,
  operator-turn, turn-engine, operator-turn, devices.
- **Why not fewer:** `chat-mint` is chat-start's job by name, but `turn_pipeline/chat_turn_root.py:20` imports
  `mint_chat_root` and turn-engine is below chat-start (1 new upward site if it moves up; checked). `chat-settings`
  cannot join the operator's settings verbs in chat-views: operator-turn imports `session_controls`.
  `operator_channels/{instances,vocabulary}` are the console projection's own words (28 of 32 import sites are
  chat-views); they can go to chat-views with one name moved down (`split_operator_channel_id`, imported at
  `turn_pipeline/chat_turn_target.py:106`). Listed in `chat-lists` until that cut.
- `chat-lists` holds one read that is not about chats alone (`harness_query/core.py`, roster and instance
  questions, 326); its callers are dispatch's `harness_query` tool and harness-cli. It is a read over the same
  rows and stays there.
- **Landing:** E, except the `worker_*` files, which move in D with operator-turn.

### chat-views (33 files / 5,582): three jobs. Split in three.

| new feature | its one job | files / lines |
|---|---|---:|
| `chat-views` (keeps the name) | Builds what the operator sees of a chat: the console's channel rows, one conversation, session inspection, the mission list, a history page, the turn audit | `console/operator_channels/*`, `operator_conversation`, `operator_session_inspection`, `mission_list`, `chat_verbs/{history,turn_audit}` = 14 / 2,928 |
| `chat-verbs` | Applies the operator's change to one saved chat: rename, archive, delete, create, dismiss a question, resolve a turn, settings, model | `chat_verbs/*` (10 files), `operator_session_controls` 145, `operator_session_models` 492 = 12 / 1,559 |
| `chat-undo` | Undo, redo, rewind and checkpoint restore on an operator chat | `chats/history/operator_*` and `undo_record` (7 files, 1,095) + `history_controls`, `history_cancellation`, `history/__init__` from chat-history = 10 / 1,458 |

- **Edges (checked):** verbs -> views 5 sites and undo -> views 1 (all into `operator_session_inspection`); nothing
  back; nothing between verbs and undo. The helper's read: every file of the first row only reads; three calls named
  like reads in undo write (`operator_undo_status`, `operator_history_pending`, `operator_checkpoint_status`).
- **Downward only: holds** in the order `chat-views < chat-verbs < chat-undo`. Highest imports: agent-lifecycle,
  chat-start, operator-turn. Lowest importers: work, discussions, rpc-methods. `chat-undo` needs the
  `history_controls` cut named under chat-history to take those two files; without it, it is the 7 files / 1,095.
- "The live log verbs" in the old job line is a folder name only: no file here touches the mirror.
- **Landing:** A (the files of `chats/console/`, `chats/history/operator_*`, `chat_verbs/`); the two files from
  chat-history join `chat_undo/` in E.

### discussions (31 files / 4,794): one job. No split.

- Tables and presets (713), run, member and attempt records with the admission write (1,105), running a room
  (1,811), the `runtime.discussion.*` surface (568), and the five `hosted_room_*` files upstream's hosted-room code
  imports (486). The last group is the same job: upstream's hosted room is the discussion room, and these are the
  fork's limits, pins and admission for it. Records and definitions import each other, as do the run and the RPC
  surface; those are folder questions for the move lane, not a second job.
- Seen, not mine: `agents/create/agent_create/staff.py:80` imports `running_room_seats` (agents is below).

## Fit with the plan (each file moves once)

| landing | what this adds |
|---|---|
| A outer | work-runs lands as `row-turns`, `work-batches`, `work-schedules`. chat-views lands as `chat-views`, `chat-verbs`, `chat-undo` (its 7 files). |
| C chat core | dispatch lands as `dispatch` and `dispatch-delivery`; `delivery_directive.py` goes to doctor; `builds` leaves `running_work/running/builds/` with its cut first. |
| D turn pipeline | `session-recovery` beside operator-turn; operator-turn receives the worker bindings, the native peer files, the warmup pair and `turn_reasoning`; turn-engine receives phases, secrets, QA overrides, preparation reads, `operator_execution`; `voice_call_rules` to speech, `mission_chat_persona` to agents, `repo_context` to doctor. `mission_chat_clarify` and `operator_gateway_goal` are held for E. |
| E chats and characters | chats splits out `chat-wire` and `chat-questions`; chat-history lands as `chat-heads`, `workspace-checkpoints`, `chat-history`; chat-actions lands as `chat-live-log`, `chat-settings`, `chat-mint`, `chat-goals`, `chat-lists`; `history_controls` joins `chat-undo` after its cut; `suggestion_context` to console. |
| cuts before the landing that needs them | `builds/control.py:68` (`_head_home` down) before C; the three helpers out of `history_controls.py` before E. |

Sizes after (raw lines): turn-engine 13.8k (+0.9k of its own job), operator-turn 8.1k, running-work 6.0k, dispatch
4.3k, chats 3.8k, chat-history 3.5k, chat-views 2.9k, chat-lists 2.9k, dispatch-delivery 2.5k, turn-context 2.3k,
builds 2.0k, doctor 2.0k; every other new feature is under 2k.

## Owner questions

1. **chat-actions dissolves into five features and chat-views into three (eight new names, 0.7k to 2.9k each).**
   Recommendation: approve. The eight groups in chat-actions share two import sites, so no smaller set of names
   says one job each. The weakest name is `chat-verbs` (a list of operator changes to one chat); the alternative
   is to leave those 1.6k in `chat-views` and accept that it both shows and changes.
2. **`builds` below `chat-tools`, or in running-work's slot?** Recommendation: below chat-tools. It imports nothing
   above workspaces, and the lower slot makes the Flutter build guard's import legal instead of a cut. It is a part
   leaving its parent's slot, so it needs approval by name.
3. **The queued-send runner (438 lines): stay in `dispatch-delivery`, or go to turn-engine with one registration
   cut?** Recommendation: stay for the move, and file the cut as its own row. Its job is turn-engine's send queue,
   but moving it now turns one direct import (`chat_root_send_runner.py:52`) into a lane registered at start-up,
   and the runbook says no ports by default.
