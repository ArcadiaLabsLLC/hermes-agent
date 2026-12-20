# Plan sweep of the Hermes end state: whole-feature deletes, plan problems, duplicates and daemons to delete

Owner rulings of 2026-12-20 on this sweep's questions (sections 0.4 and 5) are recorded as RULED segments on the queue rows that act on them (lane w1220zp-hmqueuefix); this copy is the sweep as handed back, with local paths replaced.

Lane w1220zl-hmplansweep, 2026-12-20. Read-only. Tree: hermes-agent origin/main d87baca04e (the feature map commit f6a649633a plus one queue close). The two daemon-cut branches were read at origin/lane/w1220zh-hmdaemoncuts e2b9f0ba87 (slice 3) and origin/lane/w1220zh-hmdaemoncuts-s1 a0ae6cea64 (slice 1); nothing they cut is flagged below.

How it was done: fifteen helper agents did the searches (eight Sonnet for the duplicate and daemon hunt, three for the plan checks, four for the whole-feature deletes and the work engine's consumers); their full findings are appendices A to P, unedited. Sections 0 to 5 are my reading of them. I re-checked in the rows and the code the items I name as worst, the drifted tables, and the defects in 3.2; the rest of the appendices is helper-read and not re-opened by me. Line counts are helper estimates, about plus or minus 30%. No tests were run.

Note at close: origin/main moved to 3db31f9935 while this ran; the sweep was read at d87baca04e. The two daemon branches were re-fetched at the end and had not moved (e2b9f0ba87, a0ae6cea64).

Naming trap: the design docs call the serve landing "B" and the lower landing "LL". No queue row uses a letter; do not paste "B" into a row.

## 0. Whole-feature deletes (read this first)

Asked of each of the 90 final features: could the whole feature go, because upstream's agent loop, gateway, cron, session store, goals or skills already does its job, or because the job is no longer wanted under the owner's rules (daemonless, mostly stateless, the agent marks its own row, no legacy). Three helpers read the features against upstream (appendices N, O, P); a fourth read the work engine's remaining consumers on the slice-1 branch (appendix M). I checked the caller claims against the Eternia checkout on this machine (the EterniaLauncher checkout at 5251ee0803, whole repo, not only `lib/`: the Hermes calls live under `packages/agents/eternia_hermes_adapter/`) and corrected two. Line counts are from function spans, not trial deletions. "Rides" is the landing the delete must precede so the code never moves.

**Totals.** About 4.9k lines go with no owner decision. About 24k more go on owner decisions I recommend taking. Not recommended and not counted: Lens whole (12.6k), a thin undo over upstream (2.1k). Of the total, about 2.3k already has READY rows (the three dispatch RT-SM rows).

### 0.1 Ranked by lines that go

| # | Feature | Lines today | Lines that go | What survives, and where | Decision | Rides | Eternia loses |
|---|---|---|---|---|---|---|---|
| 1 | **dispatch-records, dispatch-delivery, most of dispatch** (a request to another agent becomes a normal queued message in that agent's chat) | 10,034 | about 6,200 | dispatch keeps about 2,100 (the send, roster and thread reads); about 1,040 of dispatch-records are turn rules and history markers that go to turn-engine and chat-history; the queued-send runner (453) and about 130 lines of `forge_delivery_turn` go to turn-engine; about 60 new lines enqueue one reply turn on the sender's chat when the target's turn settles | owner (question 1) | before the chat core landing, which then creates neither `dispatch_records/` nor `dispatch_delivery/` | `runtime.work.dispatches.settled` (5 Eternia files), `deliveries.changed` (4 files), the dispatch row fields, the clarify token round trip: an Eternia task first |
| 2 | **board** (the Mission Board) | 2,301 | about 3,300 with its RPC methods, CLI verbs and realm family | nothing | owner | its files do not move | nothing found: no Eternia source file names `runtime.board.*` (docs and fixtures only) |
| 3 | **builds** (the build tracker: detected and announced builds, a 30 s tick, stall-kill) | 2,024 | about 1,780, plus about 1,040 in running-work | `flutter_argv.py` (243) to chat-tools | owner | before the chat core landing | `build` running-work rows, `build.*` events, restart |
| 4 | **observability's timing half** (turn-timing receipts, stream-gap probe, transport timers: developer instrumentation, no Eternia call) | 3,814 | about 2,830, plus 153 CLI, plus about 260 the dead-seat row already cuts | about 450 in place; the health remainder to console | owner | its files do not move | nothing; removing it deletes fork-added hook lines in nine upstream files (each returns that file toward upstream's text) |
| 5 | **work-batches** (lanes become ordinary claimed rows started with the row tool; only `land` and `approve` stay, with the gate run inside `approve`) | 3,139 | about 2,745 | about 575 in work: planner-free landing, `lane_git`, gate, lander | owner; the gate stays (ruling 2026-10-18) | before the outer landing, which then creates `work_batches/` at most as two verbs inside work | most of `runtime.batch.status`' lane fields, `runtime.batch.stop` with `lane`: Eternia calls these (`mission_batch_rpc.dart`, 10 files), so an Eternia task first |
| 6 | **doctor** (a CLI-only repair pass over fork stores) | 1,397 + 223 CLI | about 1,560 | the 60-line upstream hook, to hermes-install | owner | its files do not move; after the work-engine slices | nothing known; not checked whether Eternia shells out to `harness doctor` |
| 7 | **chat-live-log** (a second copy of a running turn's transcript) | 1,281 | 1,281, plus about 140 of the `agent_chat_log_path` tool | nothing; about 35 lines rewritten so `agent_chat_open` pages and searches the session store | none | before the chats landing (writer sites before the turn pipeline landing) | nothing (an agent tool goes). Supersedes the half cut in `RT-SM-THE-LIVE-LOG-AND-WORKER-CONVERSATIONS-KEEP-NO-COPY-OF-THE-TRANSCRIPT` |
| 8 | **chat-questions** (the clarify index) | 1,059 | 914, plus about 127 CLI and 130 in `chat_request.py` | the 145-line capture, with turn-engine; about 85 lines rewritten over the turn journal (the question is already on the asking turn's record) | none | before the chats landing | nothing (`clarify_token` keeps its name). Replaces C3 of the clarify row |
| 9 | **the settle push** (outbox and 1 s pusher) | about 1,180 | about 1,100 | about 60 lines of outcome fields on chat-turn's record | owner; Eternia reads `persona_chat.turn_ended` by cursor instead | before the chat core landing (today's row defers it to after the turn pipeline landing: it would move first) | `turn_settled` (11 Eternia files), `settle_ack`, `runtime.settles.list` / `.rearm`: an Eternia task first, saying where `refusal_class`, `fix_hint`, `summary`, `provider_refusal`, `person_row_id`, `reply_row_id` are read instead |
| 10 | **chat-goals and the fork's goal loop** (upstream runs the judge and the continuation: `hermes_cli/goals/manager.py` `GoalManager`, `tui_gateway/prompt_turn.py:412`, `:505-525`; the fork answers upstream's continuation with an empty turn and re-sends through its own queue) | 879 | about 550, plus about 470 in work, serve-process and turn-engine | about 130 of `chat_goal.py` | owner (G1) | before the turn pipeline landing; `goal_turns.py` before the outer landing | no wire loss; behaviour: a parked goal resumes at the next turn, not by a clock; the "checking" row goes; the 1,800 s pass budget and skills re-lend go |
| 11 | **session-recovery** | 770 | about 705 | about 64 moved: 23 to subagents, 38 beside the in-process peer, 3 to `compute_model_selection.py` | none | before the turn pipeline landing; the final feature disappears | nothing found: no Eternia file names `session.recovery.*`; the fork's one `prompt.submit` caller passes no `execution_id`, so the record is never written. This answers `RT-SM-THE-NATIVE-EXECUTION-RECORD-IS-READ-BEFORE-THE-TURN-PIPELINE-MOVES` with "cut" |
| 12 | **row-turns** | 960 | about 670 | one `queue_turn(...)` of about 90 lines in turn-engine, replacing three builders of the same 22-field turn arguments (`persona_turn.py:542-559`, `agent_chat_dispatch/native.py:70-102`, `dispatch_delivery/forge.py:361-418`); about 40 lines in work (`render_brief`, the row-to-goal arm) | none beyond G1 | before the outer landing, which then creates no `row_turns/` | nothing |
| 13 | operator-turn: unreached code | 8,099 | about 530 | the rest | none | before the turn pipeline landing | nothing: `worker_permissions.py` (159) acts only for a session source nothing sets, and no Eternia file names `eternia.permission.bind`; `process_index.py` goes with NativePeer (slice 3 does this) |
| 14 | long-tool-calls: `mcp_progress_relay.py` | 1,566 | 370 to 463 | about 90 if reset-on-progress stays | none | before the long-tool-calls split | upstream now sends the progress token and emits `tool.progress` itself (`tools/mcp/handlers.py:753-758`) |
| 15 | skill-review's gate (upstream has the switch: `skills.write_approval`) | 860 | about 460 | 400 in place | owner | before its split move | a `turn` field, `persona_chat.skill_changed` |
| 16 | console: the stored drafts | 2,607 | about 400 | about 2,200 | owner | files do not move | stored-draft read and dismiss |
| 17 | messaging: the external channel door (`runtime.channel.message`, `gateway_channel.py`) | 2,833 + 139 | about 350 | the in-serve bridge | owner | files do not move | nothing found: no Eternia source names it |
| 18 | lens: its own schedule clock (a third scheduler beside work-schedules and upstream cron) | 11,575 | about 240 | Lens itself | owner | no landing | the manifest `schedule` key, the `scheduled` state. Supersedes `RT-SM-A-LENS-MONITORS-SCHEDULE-RIDES-THE-SERVE-SCHEDULER` (delete it, do not re-home it) |
| 19 | smaller: QA equipment in command-start and providers (about 480), local-llm receipts and epoch guards (about 300; ruled KEEP on 2026-09-24, before the no-state-machine rule), the MCP call budget (about 300), running-work's upstream-cron lanes (about 240; they show a gateway nobody starts), local-inference's vision half (about 200), prompt-observability's legacy backfill (about 150) | | about 1,670 | | owner, each | per feature | `runtime.vision.tag`, receipt fields |

Kept, with reasons (one line each in the appendices): Lens itself (nothing upstream has time series, episodes, budgets, the act gate or receipts; a whole delete loses 36 methods Eternia calls from 36 files), chat-undo and workspace-checkpoints (Eternia has undo and redo review screens on 19 methods; upstream has undo and rollback but no redo, no pinned preview, no per-turn file attribution), speech (ONNX-only by the licensing ruling), the messaging bridge's reply on settle (nobody on Telegram polls), approval cards (ruled 2026-10-19), work-schedules (ruled twice), course, shared-chats, discussions, subagents, and the base, realm, serve and install features.

Not scoped, needs its own read: the resident registry, reuse key and warmup (about 3,250 lines across four features) exist because the fork decides when an operator agent is rebuilt; removing that is a turn-engine design change.

### 0.2 The work engine's remaining consumers (the daemon lane's placeholder row)

Read on slice 1 (a0ae6cea64). Two facts decide all five: after slice 1 the only `on_settle` listener is the batch (`batch/lane_executor.py:131`), and it drops every run whose id does not start `BATCH-`, so every `Outcome` and `RowEnding` built for any other run is read by nobody. And the row tool refuses a batch lane's rows today: it accepts only `persona:<id> on <machine>` (`row_tool.py:132`), the batch claims as `persona:<id>` (`batch/dispatcher.py:318`).

| Consumer | Verdict | Goes | Stays, and why | Rides |
|---|---|---|---|---|
| (a) batch lanes | delete the run tracking; with row 5 above, delete the lanes | about 415 of 476 tracking lines now (settle reaction, `executor.status` polling, the clock that starts held lanes); about 2,745 with row 5 | planner-free landing, worktrees, gate, approve. A row's ending is read from the board row the agent wrote; running or over is read from the send queue and the turn journal by the cmid `work-<batch>:<lane>`, as `engine.live_runs()` already does | before the outer landing |
| (b) messaging bridge | keep; cut its tie to the executor | about 18 lines plus the origin-listener table in `persona_turn.py` | the reply on settle (14 lines) and the enqueue. `bridge.settled` already filters on its own origin, so the runner's one hook can call it directly. Upstream's gateway does run platform turns end to end, but the fork runs the turn as the agent's own chat that Eternia shows | messaging does not move |
| (c) approvals | keep; one line changes | `current_root` (5 lines) in `persona_turn.py`; optionally about 30 lines of watched-roots table | the cards. `current_root` is a wrapper over `agents.resolve_default_chat_session_id_for_instance`; call that | messaging does not move |
| (d) `settle_push.py:121` `direct_settled` | goes with (e) | 37 lines here, 11 in `persona_turn.py` | nothing: it is the goal loop's after-turn hook, not part of the outbox. The outbox itself is row 9 | with G1 |
| (e) `goal_turns.py` | about 70 lines go now with no decision (the run's `RowEnding` output has no reader); the rest with row 10 | 70 now; about 385 of 401 with G1, plus `chat_goal_loop.py` (204) | about 15 lines: set the chat's goal from the row | before the outer landing |

After all five: `executor.py` 162 to about 50 to 75 lines (`Assignment`, `GoalMode`, one key); `persona_turn.py` 559 to about 290, all of it "start one turn on an agent's chat", which is the `queue_turn` of row 12. So the placeholder row shrinks to: "the batch's settle listener, status polling and lane clock go and a lane's ending is read from its board row; the messaging bridge and approvals stop importing the executor (about 25 lines); the run's `Outcome` / `RowEnding` / `RunStatus` / `StopReason` types go with their last reader". Nothing is rebuilt. It is not deferred behind anything except slice 1.

### 0.3 What this does to the move plan

- The chat core landing creates no `dispatch_records/` and no `dispatch_delivery/`; the turn pipeline landing creates no `session_recovery/`; the outer landing creates no `row_turns/` and `work_batches/` only if the landing verbs are judged a feature; the chats landing creates no `chat_live_log/`. `chat-questions` becomes 145 lines inside turn-engine, not a feature. That is 6 to 7 of the 90 final features gone before they are made, and `doctor` and `board` deleted in place.
- The queued-send runner row of section 2 is then not needed: with dispatch-delivery gone before the chat core landing, `chat_root_send_runner.py` moves once, straight to turn-engine in the turn pipeline landing. File section 2's row only if the dispatch decision is "no".
- Owner question 3 of section 5 (the `dispatch-delivery` slot) also falls away on a "yes".
- The three READY dispatch RT-SM rows fold into one whole-delete row (section 1.7 already folds them into one); `RT-SM-THE-NATIVE-EXECUTION-RECORD-...`, C3 of the clarify row, the live-log row and the Lens schedule row are each replaced by a whole delete.
- Map fix: `mission_goals.py` (200) is filed under chat-goals but is the missions list read; it belongs with chat-lists.

### 0.4 Owner questions for the deletes

1. **Should a request to another agent be a normal queued message in that agent's chat, with one reply message back and no request record?** Recommended: yes, with the 60-line reply turn, after the Eternia task for the settled read is filed. About 6.2k lines go and two final features are never created. The pure form without the reply leaves the sender unwoken, which is unusable for agents.
2. **Take the other deletes that change something a user sees?** Recommended yes to each: the Mission Board (no Eternia caller found); batches cut to the gated landing; the build tracker; observability's timing instrumentation; `harness doctor`; the settle push and the fork's goal loop (Eternia tasks first for batches and the settle push); Lens's own schedule. Recommended no: Lens whole, thin undo.
3. See section 5, question 1 (near-duplicate folds that change what Eternia shows).

Caveats: the Eternia caller checks are string searches of one checkout; a phone or device client outside the two repos was not checked. The thin mappings onto upstream (goals continuation as a journaled turn, `agent_chat_open` over the session store) are from reading the handlers; none was run.

## 1. Plan sweep: what is wrong, by kind

Clean: the wait graph has no cycle and no mutual wait. No id on the four tasks' rows is dangling or misspelt. No split row and landing move the same file. All 90 final features are in the order comment once, each of the 46 unmoved ones has a job line, home, door and slot. `scripts/fork_feature_map.py --check` exits 0. No plan row asks for a shim, converter, migration or upstream edit.

| kind | count (P1a + P1b, overlaps merged) | worst |
|---|---|---|
| Moves twice / two homes | 8 | `agents/characters/` has two open movers |
| Cut after move, or cut with no order against its move | 11 | the outer landing moves files a READY row deletes |
| Unreachable / stale waits | 6 | six rows DEFERRED on a wait that already closed |
| Duplicate rows | 7 | the thread-owner row builds owners for threads three RT-SM rows delete |
| Work no row carries | 14 | `build-identity` and `long-tool-calls` splits; the queued-send runner cut |
| Order | 9 | no landing row waits on any cut that must precede it |
| Map and rows disagree | 7 | `dispatch-delivery` is ordered above `dispatch`, which imports it |
| Ruling not applied | 26 places (28 rulings read) | the four landing rows still describe TARGET_MAP alone |

### 1.1 The worst three

1. **Nothing on a landing row stops it running before its cuts.** `RT-END-THE-OUTER-FEATURES-MOVE-TO-THEIR-FINAL-HOMES` waits only on the lower landing, which is closed DONE (16fe1e0264, in the archive). Every "before the X landing" is free text on the cut row; none of the four landing rows names a cut. Taken today, the outer landing would move `work_store/engine.py` before slice 1 lands, the llama wrapper before its read, and `agents/identity/persona_instance_identity.py` and `persona_instance_graph_prune.py`, which `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR` deletes but is only ordered before the chat core landing. Fix: a "lands after:" list on each of the four landing rows (the lists are in 1.4), and the agents drop row says "the reconcile trio before the outer landing".
2. **The four landing rows still read as TARGET_MAP alone.** Their titles and `do:` name "work's ... runs", "chat actions", `turn-pipeline` and `agent-run`; the rulings and the map say row-turns / work-batches / work-schedules, the eight dissolved names, `turn-engine` and `operator-turn`. 21 approved features (row-turns, shared-chats, local-llm, local-inference, subagents, dispatch-delivery, session-recovery, chat-questions, builds, ...) appear only on the task row. The outer row still cites L1 and L3 as written, which is three superseded moves: `chats/workspace_shared/` into `work/shared_chats/` (ruling and map: `shared_chats/`), running-work's four words files into vocabulary (the "words stay home" clause sits on the chat core row, and the yaml at line 1738 still sends `running/vocabulary.py` to vocabulary), and `replicate.py` into realms (the lower landing kept it in agents). A lane briefed from a landing row moves files to the old homes. Fix: each landing row's `do:` says "the files and homes are the feature map's parts for this landing (fork-features.yaml), not the target map's tables".
3. **Two open rows would do work the plan deletes or does later.** (a) `RT-PKG-AGENT-CHARACTERS-BECOME-THEIR-OWN-FEATURE` (runtime-queue line 1727, READY since 2026-12-11) moves `agents/characters/` (47 files); `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES` moves the same files last, and the target-map review says moving them early raises against-order by 8 and sideways by 19. Close the older row into the landing. (b) `RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` builds owner objects for the drain and cancel-watch threads that `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER`, `RT-SM-THE-FORK-DRAIN-STOPS-READING-THE-COMPLETION-QUEUE-UPSTREAMS-POLLER-ALREADY-DRAINS` and `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN` delete; its wait is closed, so it is takeable. Narrow it to the build sweep thread and make it wait on those three.

### 1.2 Every file moves once

- `agents/characters/`: two movers (1.1 item 3a).
- `payload_contract.py` would move twice by the target map's own tables (appendix J).
- `agents/subagents/operator.py` and `return_summary.py`: under agent-lifecycle in the yaml (lines 576-577), sent to `subagents` by the big-features read; no row says which landing creates `subagents`.
- Five `rpc_methods` files the serve move already moved (`account_fence.py`, `chat_refusals.py`, `peer_roster.py`, `provider_agent_scope.py`, `reverse_lane.py`) have their blocks moved again by `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER`. That is a push-down of code, not a file move; say so on the row.
- `RT-END-REALM-KIT-SPLITS-OUT-REALM-GIT-AND-REALM-MEMBERSHIP` moves 17 files that were renamed into `realm_kit/` since 2026-12-19. Already half done; the task row's "each file moved once" holds for landings A, C, D, E only and should say so.
- Cuts with the wrong or no landing named:
  - `RT-END-OBSERVABILITY-HEALTH-MOVES-TO-CONSOLE` moves `health.py` and `incidents.py` (532 lines); `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` deletes about 260 of them; neither names the other. The health row should wait on the dead-seat row.
  - `RT-SM-THE-DEAD-SEAT-STATE-...` also names the wrong landing for `staff.py` (it moves in the outer landing).
  - `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` says "files stay where they are"; `clarify_index.py` is now chat-questions (landing E) and the long-tool-call files are in `long-tool-calls`.
  - `RT-SM-THE-SETTLE-PUSH-OUTBOX-IS-DECIDED-AGAINST-THE-EVENT-JOURNAL` is deferred until after the turn pipeline landing, but `chat_turn_settles.py` (about 1.1k lines) moves in the chat core landing, and the daemon sweep already rates the 1 s pusher redundant. Decide it before the chat core landing.
  - `RT-SM-AN-ORPHANED-TURN-...` (`lease.py`, chat core), `RT-SM-THE-REKEY-TICKER-...` and the realms split (`realm_rekey_triggers.py`): no order stated either way. Slice 3 deletes `lease.py`, so the first is settled when it lands.
  - `RT-SM-NATIVEPEER-...` says "before the chats landing" (its file is operator-turn, landing D) and `RT-SM-A-QUEUED-TURN-THAT-RAISES-...` says "before the turn pipeline landing" (its file is dispatch-delivery, landing C). Both are being landed now by the daemon lane, so only the words are wrong.

### 1.3 Reachable rows, duplicate rows, work with no row

Stale or unreachable:
- Task counts: `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` says "7 open subtasks", has 22 open, lists the closed lower landing as deferred, and still says "every feature under 15k". `TASK-HERMES-NO-STATE-MACHINE-KEEPS-WHAT-A-TURN-ALREADY-RECORDS` says "9 + 11 more", has 22, and its order segment places none of the 13 daemon rows. `TASK-HERMES-EACH-SERVE-OWNS-ITS-LIVE-STATE` lists the closed serve-scope row as deferred.
- Six rows sit DEFERRED on a wait that closed: the outer landing, `RT-PKG-THE-AGENTS-CUTS-WHOSE-HAND-IN-RUNS-UP-TO-THE-RPC-GET-ONE-CARRIER` (its re-measure is due), and the four serve-scope owner rows (runtime-queue 1861, 1862, 1863, and 1892/1908 named in appendix K).
- **The five RT-TT rows have no carrier for about 18 of their features.** They are deferred to "the landing that moves or splits these features", but office, board, mcp, console, messaging, phone, speech, peer-calls, doctor and others never move or split, and serve-process and rpc-methods moved before the rule. They also wait on the whole task, which contradicts "in the landing". Discussions and scopes are in no test row. See owner question 2.
- `RT-SM-A-DEAD-TURNS-STEERS-STAY-QUEUED-UNTIL-THE-TURN-IS-REVIVED` is NEEDS PLAN with nobody named to write it, must cut before the turn pipeline landing (which moves `leftover_steer.py`), and its sweep segment still says the operator "types the steer again", the opposite of the ruling.

Duplicate rows (which closes):
- fork-hygiene line 106 `RT-PKG-NO-FORK-DAEMON-OR-RECOVERY-PASS-WRAPS-A-TURN-THE-AGENT-LOOP-ALREADY-COVERS` is now only a carrier for six taken RT-SM rows: close it into them.
- fork-hygiene line 51 `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` is superseded by the RT-END row of the same name: close it.
- The thread-owner row against the three dispatch RT-SM rows (1.1 item 3b).
- The three dispatch RT-SM rows share the drain thread and `accounting.py` without saying who deletes what: name one owner per file.
- The assignment state sets are on both `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING` and the dead-seat row: keep them on the dead-seat row.
- `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-...` overlaps `RT-FU-THE-PERSONA-ALIAS-REGISTRY-GOES-OR-GETS-A-WRITER`, `RT-FU-AN-ORPHANED-AGENT-ROW-IS-PRUNED-BY-ITS-PERSONAS-PROFILE`, one item of `RT-PKG-THE-FORKS-OLD-FORMAT-BRANCHES-GO-WITH-THEIR-FEATURES-MOVE`, and the heartbeat half of the loop-defects row: the RT-END row keeps the work, the older three close or lose that item.
- Checked and not duplicates: the refusal-code row against the RPC-methods row; the moved-feature test row against the RT-TT rows; work engine against tick riders; the lower landing against the seven splits.

Work no row carries:
- The queued-send runner cut (text in section 2).
- The `build-identity` split (8 files): `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-LEGACY-AND-UNREACHED-CODE` says it "is its own row"; none exists.
- The `long-tool-calls` split (4 files), after L1 + L2 of the clarify row.
- The `builds/control.py:68` cut needed before the chat core landing; the three `history_controls.py` helpers needed before the chats landing.
- The 12 dead candidates of TARGET_MAP (about 1,015 lines, all still in the tree); 7 would otherwise be moved, among them `schedule_tool.py`, `workspace_chat_recall.py`, `background_completion.py`. Note the midsize-upper read gives `schedule_tool.py` to work-schedules: one of the two is wrong.
- The 26 cut sites the map comment leaves "to code cuts", with no row.
- 5 of the 9 big-features defect candidates, one of them security (the Lens private-address check).
- What revives a dead turn "by itself" (the steers ruling) has no design and no row.
- The cross-install retry half of `RT-SM-A-DISPATCHED-TURN-...` spans the chat core landing: split it out as its own deferred row.
- Slice 3 keeps a boot pass, `_repair_orphaned_receipts` (`serve_process/boot_sweeps.py`), with the comment "its own row decides it"; I found no row that names it.
- The rulings themselves (no daemons, the row tool, a claim names its machine, door classes, 15k dropped, the 3.5k flag, prefer deleting) are recorded only on queue rows; AGENTS.md, CLAUDE.md and the runbook carry none, so they leave the active files when the rows close.

### 1.4 Order

No cycle. The derived order, checked by script against 71 edges, is in appendix K under "The order (earliest first)", ready to paste. The "lands after" lists the landing rows lack:

- Outer landing: `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS`, `RT-SM-THE-WORK-TICKS-RIDERS-GET-A-HOME-OR-GO-WITH-THE-TICK`, `RT-END-THE-LOCAL-LLAMA-WRAPPER-IS-READ-AGAINST-UPSTREAMS-SUPERVISOR-BEFORE-IT-MOVES`, `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING`, the reconcile-trio part of the agents drop row, the dead candidates. It also carries `workspace_scope.py` to agents (today only `RT-END-WORKSPACES-SPLITS-OUT-WORKSPACE-ACCESS` says so).
- Chat core landing: the three dispatch RT-SM rows (first parts), `RT-SM-A-TURN-KEEPS-ONE-RECORD-OF-ITS-STATE` (T2, T3), the dead-seat row, the agents drop row, the chat-turn part of `RT-END-CHAT-TURN-AND-TURN-ENGINE-DROP-RE-EXPORT-HUBS-AND-UNREACHED-CODE`, `RT-SM-A-QUEUED-TURN-THAT-RAISES-...`, the settle-push outbox decision, `builds/control.py:68`.
- Turn pipeline landing: T6, T8, T10 of the one-record row, the dead-turn steers row, `RT-SM-THE-NATIVE-EXECUTION-RECORD-IS-READ-BEFORE-THE-TURN-PIPELINE-MOVES` and its cut, the turn-engine part of the chat-turn drop row, `RT-SM-NATIVEPEER-...`.
- Chats landing: `RT-SM-THE-LIVE-LOG-AND-WORKER-CONVERSATIONS-KEEP-NO-COPY-OF-THE-TRANSCRIPT`, the characters part of `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-DEV-EQUIPMENT-AND-UNREACHED-CODE`, C3 of the clarify row, the `history_controls.py` cut.
- The seven split rows: all are their own moves after the lower landing; only the store split is wanted before the outer landing; health is after the outer landing and after the dead-seat row's health cut; realms is after the two cuts in `realm_rekey_triggers.py`. The task row, the split rows and the outer row state this three different ways.
- `RT-SM-KEEP-WARM-REGISTERS-WITH-THE-IDLE-TURN-KEEPER` waits on the turn pipeline landing; the map puts `idle_turn_keeper.py` in live-turn (chat core). Harmless, later than needed.

### 1.5 The map against the rows

- **`dispatch-delivery` is ordered above `dispatch`** (order comment, yaml line 139: "... dispatch dispatch-delivery running-work", lowest first), but `running_work/dispatch/agent_chat/detached.py:54` imports `sender_persona` from `dispatch_delivery`. The midsize-upper read said there was no edge. Nothing in dispatch-delivery imports dispatch, so swapping the two makes it legal. This is a slot change, which the map says is a ruling.
- `build-identity` and `long-tool-calls` are final features with no creating row (1.3).
- The yaml has no leaving note for `chat_turn/engine/default_scope.py` (to workspaces) or for the six serve files `RT-END-SERVE-AND-SERVE-PROCESS-DROP-WHAT-NO-PRODUCTION-PATH-REACHES` hands to other features.
- `dispatch-delivery` and `row-turns` lose most of their content to later cuts (the dispatch RT-SM rows, slice 1): re-read whether each is still a feature once the cuts land.
- Door classes are noted on the 56 unmoved final features, not in the legend and not on the 34 already at top level.
- Cosmetic: the "Final feature subagents" comment sits inside `agents.characters`' paths list (yaml 495-499).
- Clean: the map's file lists equal the midsize-lower and midsize-upper reads for all their splits and the local-llm / local-inference ruling; every slot matches the rulings except dispatch-delivery.

### 1.6 Rulings not applied (26 places; full list in appendix L)

Beyond 1.1 item 2 and the task-row staleness:
- `RT-SM-THE-WORK-ENGINE-...` done-when is still the replaced lean-engine design ("WRITE_BACKS stays", "never loses an ending"); slice 1 deletes WRITE_BACKS. `RT-SM-THE-WORK-TICKS-RIDERS-...` still says "decide" and keeps a batch poll on the 60 s tick. Both rows are taken; rewrite the done-when when they close.
- `RT-SM-THE-DEAD-SEAT-STATE-...` and `RT-SM-THE-LOOP-DEFECTS-...` repair guards in files the legacy ruling deletes.
- `RT-SM-CLARIFY-...` done-when says "behaviour unchanged" against its own RULED.
- The state-machine rows soften the architecture to "no RPC name or field change unless the row says so", with three wire changes nobody ruled.
- The design docs still carry work-runs, chat-actions and local-models as features, "trim tests later", and merges rejected on the 15k ceiling. The rows win, but a lane that reads the doc first is misled; a one-line "superseded by the rows and the map" header on each is enough.
- The test-trim task row still says "lanes run beside the move landings", against its own RULED.

### 1.7 Folds: rows to close into the row that already touches the same files

The rule used: a row folds when another open row edits or moves the same files in the same window, so one lane opens them once. A row stays its own when its change is one behaviour that spans several landings' files. Move landings stay move-only: a fold goes into the cut row before a landing, or into the landing's handoff commit, never into the move commit itself.

**The five serve-owned-state rows**

| Row to close | Absorbed by | When | Text the absorbing row gains |
|---|---|---|---|
| `RT-PKG-THE-PROVIDERS-KEEP-THEIR-BINDINGS-ADMISSION-AND-WARNINGS-WITH-AN-OWNER` (what is left: `providers/local_llama/binding.py` `_bindings`, `providers/model_admission.py` `_admission`) | `RT-END-THE-LOCAL-LLAMA-WRAPPER-IS-READ-AGAINST-UPSTREAMS-SUPERVISOR-BEFORE-IT-MOVES` and the cut it files | before the outer landing, which moves both files to local-llm | "the read also settles the two module globals in these files: whatever of `binding.py` survives the read is a `LocalLlamaBinding(root, config_path)` built by the serve scope and handed to `register_local_llama_rpc` and the turn; one `ModelAdmission()` built by the scope and handed to speech, local inference, the binding and the `runtime.admission.*` handlers; `admission()` / `set_admission()` go; both allowlist entries removed in the same commit; a test that two serves in one process do not share either, with its killing mutation. No owner is built for code the read deletes." |
| `RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` (the build sweep is done at e27eef9249; left: `drain.py` `_drain_thread`, `cancel_watch.py` `_thread`) | `RT-SM-THE-FORK-DRAIN-STOPS-READING-THE-COMPLETION-QUEUE-UPSTREAMS-POLLER-ALREADY-DRAINS` (drain) and `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` (cancel watch) | before the chat core landing | "the thread slot goes with the thread: no `DeliveryDrain` or `DispatchSupervisor` owner is built; `delivery_drain_is_live()` and its passing on `TurnRequest` go; the allowlist entry is removed in the same commit." Also strike the `DeliveryDrain` and `DispatchSupervisor` lines from the target map's ServeScope table (lines 189, 197). |
| `RT-PKG-THE-SERVE-RPC-REGISTRY-IS-OWNED-NOT-A-MODULE-DICT` | `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER`, as its last slice | after the push-down's blocks; the serve and rpc-methods files are already moved, so no landing gates it | "each method family, when its block is thinned, declares its methods as a table instead of registering at import; the last slice has the serve entry assemble one immutable method table on `RpcContext`, and `_METHODS` / `_METHOD_TIERS` go with their allowlist entries; two serves in one process do not share the table (test with its killing mutation)." The push-down already opens all of the roughly 22 registering modules; doing the registry separately opens them twice. Of the roughly 450 `_METHODS` reads most are tests, so `RT-TT-SERVE-PROCESS-AND-RPC-METHODS-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS` folds into the same row and runs first (see below). |
| `RT-PKG-THE-FORKS-APPROVAL-HALF-IS-OWNED-BY-THE-SERVE` | `RT-END-THE-TURN-PIPELINE-AND-AGENT-RUN-LEAVE-CHAT-TURN`, in its serve-to-turn handoff commit (not a move commit) | with the turn pipeline landing, and before the chats landing moves `chats/sessions/session_controls.py` | "the handoff's first owner object is `Approvals`, built by the serve scope and handed to the turn runner through the handoff, to the messaging lane and to the RPC handlers through `RpcContext`; `approval_notifiers`, `_approval_deadlines`, `_dispatch_leads`, `_dispatched_turns` and the reset hook go; upstream's approval queue is out of scope; two serves do not share them (test with its killing mutation)." The landing's done-when already says "the serve hands a turn its owner objects through the handoff"; this row is that sentence made concrete. |
| `RT-PKG-EVERY-FORK-PROCESS-GLOBAL-HAS-AN-OWNER-AND-THE-CENSUS-IS-ENFORCED` | stays its own row, last | after the chats landing | Its `waits:` changes from the closed scope row to the four absorbing rows above plus the chats landing; its `do:` shrinks to "the globals no cut or fold row took, then `ENFORCE = True`". Every cut row in this plan gains one standing sentence: "a module global in a file this row edits gets its owner or goes here, its allowlist entry removed in the same commit", so the census row is left with the remainder instead of re-opening each file. |

Task row `TASK-HERMES-EACH-SERVE-OWNS-ITS-LIVE-STATE` then has one open subtask (the census) and names the four absorbing rows as carriers.

**Other folds across the four tasks**

| Row to close | Absorbed by | Text the absorbing row gains |
|---|---|---|
| fork-hygiene `RT-PKG-NO-FORK-DAEMON-OR-RECOVERY-PASS-WRAPS-A-TURN-THE-AGENT-LOOP-ALREADY-COVERS` | the RT-SM daemon rows it only points at | nothing; its mandate line is already quoted on each |
| fork-hygiene `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` | the RT-END row of the same name | "supersedes the fork-hygiene row of 2026-12-1x" |
| `RT-PKG-AGENT-CHARACTERS-BECOME-THEIR-OWN-FEATURE` | `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES` | "this landing is the characters extraction; the catalog-export cut that row asked for rides `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-DEV-EQUIPMENT-AND-UNREACHED-CODE` before it" |
| `RT-END-EACH-MOVED-FEATURE-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` | each of the four landing rows | a `tests:` segment: "before repointing, cut each moved feature's tests to consumer-door and security tests; never repoint a test that goes; no test-only door names". It is a rule on four rows, not a fifth piece of work |
| the five `RT-TT-*` rows | per feature: the landing that moves it; for a feature that never moves, its drop row or fold row (`RT-END-SERVE-AND-SERVE-PROCESS-DROP-...`, `RT-END-LENS-AND-DEVICES-DROP-...`, `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-...`, the RPC-methods row, each split row) | "this row also trims the feature's tests to consumer and security tests in the same commit". What has no such row after that (office, board, mcp, console, messaging, phone, speech, doctor, discussions, scopes) is one remaining RT-TT row, after the chats landing. Owner question 2 |
| `RT-SM-THE-FORK-DRAIN-...` and the supervision-loop and lend-sweep part of `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN` | `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` | "also: the delivery drain stops reading the completion queue; the supervision loop and lend sweep go; `accounting.py` and `drain.py` are edited once here; the undelivered-backlog alarm (`dispatch_store/writes.py:462-504`) goes with the drain; `_CANCEL_NEXT` in `detached.py` reads running-work's one cancel table". The three rows share `drain.py`, `cancel_watch.py`, `accounting.py` and `supervision`. The cross-install retry of the third row becomes its own small row deferred to after the chat core landing |
| `RT-SM-THE-NATIVE-EXECUTION-RECORD-IS-READ-BEFORE-THE-TURN-PIPELINE-MOVES` | `RT-SM-A-TURN-KEEPS-ONE-RECORD-OF-ITS-STATE`, as its T13 item with T6, T8, T10 | "T13: read the native execution record against the turn journal; cut it here if the journal already holds it" (same journal files, same window before the turn pipeline landing) |
| `RT-SM-THE-REKEY-TICKER-GOES-ITS-EVENT-TRIGGERS-COVER-IT` | `RT-END-REALMS-SPLITS-INTO-REALM-REKEY-REALM-REVERT-AND-REALM-PUBLISHING` | "first commit: the ticker at `realm_rekey_triggers.py:300-302` goes (its event triggers cover it); then the move". Slice 1 already edits lines near 150 of that file; the split waits on slice 1 |
| L1 + L2 of `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY`, and the unfiled `long-tool-calls` split | one new row: long-tool-calls is split out with one wake writer | "the promoted-call and MCP-job rows keep no second copy (L1, L2); `long_tool_calls.py` and `mcp_job_wake.py` share one wake-event, checkpoint and settle writer (about 60 lines go); then the four files move to `long-tool-calls`". The clarify row keeps C3 (before the chats landing) and K1 |
| `RT-FU-THE-PERSONA-ALIAS-REGISTRY-GOES-OR-GETS-A-WRITER`, `RT-FU-AN-ORPHANED-AGENT-ROW-IS-PRUNED-BY-ITS-PERSONAS-PROFILE`, the agents item of `RT-PKG-THE-FORKS-OLD-FORMAT-BRANCHES-GO-WITH-THEIR-FEATURES-MOVE`, the heartbeat half of `RT-SM-THE-LOOP-DEFECTS-THE-DAEMON-SWEEP-SAW-ARE-SETTLED` | `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR` | "also closes those rows: the alias registry goes, the orphaned-row prune goes with the reconcile trio; the reconcile trio lands before the outer landing, the rest before the chat core landing; after the dead-seat row" |
| the assignment-state-sets item of `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING` | `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` | "owns the assignment state sets in vocabulary" (strike the item from the drop row) |
| the duplicate-writer findings of 3.1 row 1 and the upstream-reuse list of appendix B | `RT-PKG-FORK-FILE-AND-CONFIG-READS-RIDE-UPSTREAMS-HELPERS` (its wait is closed; re-point it) | "per feature, in that feature's cut before its landing: hand-rolled temp-then-replace writers go onto `serde.write_*_atomic`, secret writers onto `store/file_io.write_secure_json`, path-inside checks onto `utils.path_containment.is_within`, profile-from-home onto `hermes_constants.profile_name_for_home`" |

Not folds, on purpose: the dead-seat row stays one row (one behaviour, the agent-is-working guard, across agents, vocabulary, observability and the CLI) but lands first, with `RT-END-OBSERVABILITY-HEALTH-MOVES-TO-CONSOLE` and the agents drop row waiting on it. The refusal-code row and the RPC-methods row stay two (tables first, then blocks). The seven split rows stay their own moves. `RT-SM-THE-SETTLE-PUSH-OUTBOX-...` stays its own row but moves to before the chat core landing.

Net: 14 rows close (4 serve-state, 2 fork-hygiene, the characters row, the moved-feature test row, 2 dispatch rows, the native-record read, the re-key ticker, 2 RT-FU rows), the five RT-TT rows become one, and three rows are filed (the queued-send runner, long-tool-calls, build-identity).

## 2. File-ready row text (not filed): the queued-send runner

- **`RT-END-THE-QUEUED-SEND-RUNNER-LEAVES-DISPATCH-DELIVERY-FOR-TURN-ENGINE` — The runner that sends a chat's queued messages lives with the turn engine, not with dispatch delivery** · group: hermes-end-state · from: owner 2026-12-20 in the coordinator session, RULED on `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` ("the queued-send runner stays in `dispatch-delivery` for the move and is cut to turn-engine as its own row afterwards") · read in code 2026-12-20 at d87baca04e: `agent_runtime/chat_turn/engine/chat_root_send_runner.py` (438 lines) runs any queued send, a dispatch delivery being one lane of several; its only tie to dispatch is line 52, `from agent_runtime.running_work import DispatchDeliveryLane`, the one lane it registers itself · do: dispatch-delivery registers its own lane with the runner (the runner exposes the registration it already has, `entry_lane` and the `lanes` mapping; it stops importing `DispatchDeliveryLane`), then the file moves once to turn-engine; before moving, re-read what the dispatch cuts left: if `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` leaves the delivery lane as the runner's only non-chat lane, say so on the row and cut the lane table to one arm · architecture: turn-engine owns running a queued send behind its door; dispatch-delivery imports turn-engine, never the reverse; move-only commit after the one registration cut, no re-export shim, no upstream edit, no RPC name or field change · tests: consumer and security tests only, trimmed in the move, no test repointed that goes · done when: `chat_root_send_runner.py` sits in turn-engine, imports nothing from dispatch-delivery or running-work, against-order and sideways counts did not rise, and a queued chat send and a queued dispatch delivery each still run (one live read each) · size: S · waits: `RT-END-THE-CHAT-CORE-MOVES-TO-ITS-FINAL-FEATURES`, `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER`, `RT-SM-A-QUEUED-TURN-THAT-RAISES-SETTLES-ON-THE-FIRST-RAISE` · DEFERRED: after the chat core landing moves dispatch-delivery; lands before or with the turn pipeline landing if turn-engine's home is created there, otherwise straight after it

Two things to settle when filing: (1) the map lists `chat_root_send_runner.py` under dispatch-delivery (yaml line 1076), so it needs a leaving note for turn-engine; (2) with dispatch-delivery placed below dispatch (1.5), turn-engine must sit below dispatch-delivery for the registration to be legal; the order comment today has turn-engine below dispatch, which fits.

## 3. Duplicates to delete

About 145 new findings after merging the same pair reported by two helpers, about 2.4k lines that go (estimates). The fork holds very few literal copies: a scan of all 80k function bodies found 14 exact and 14 renamed-only groups (under 300 lines). The weight is in same job, different code. Already filed and not repeated: the big-features rows, the state-machine and daemon rows, the RPC refusal-code row, `docs/agent-runtime-harness/reference/fork-same-jobs.yaml` (an earlier job map the brief did not list; several findings are siblings of its groups and say so), and `RT-PKG-FORK-FILE-AND-CONFIG-READS-RIDE-UPSTREAMS-HELPERS` (deferred; covers part of the atomic-writer findings). Done by slice 1 and dropped from the list: `ROW_ENDINGS` against `WRITE_BACKS`.

Which landing a finding rides, by where its code is: `work/`, `providers/`, `vocabulary/` ride `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING`; `running_work/`, `agents/`, chat-turn records ride the cuts before the chat core landing; `turn_pipeline/` and operator code before the turn pipeline landing; `chats/` and `agents/characters/` before the chats landing; `rpc_methods/` rides `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER`; `lens/`, `devices/`, `peer_calls/` ride `RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER`; `install_roots/`, `hermes_cli/` ride `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-LEGACY-AND-UNREACHED-CODE`; realm code rides its split row; `serve*/` rides the serve drop row (already moved, any time).

### 3.1 The biggest (lines that go; the copy that stays)

| # | Job done twice | Where | Lines | Stays in | Rides |
|---|---|---|---|---|---|
| 1 | Secret/private file writers and hand-rolled temp-file-then-replace writers (about 13 sites, most skip fsync and leave a `.tmp` on error) | `devices/gateway_tls.py:418-470` against `store/file_io.write_secure_json`; `serve_auth.py` heal; `namespace_manifest`, `claude_code_release`, `plugins_declared_cli_cache`, `lease.py`, charsheet `_support.py:38-67`, `revisions.py:293-330` | about 170 | `store/file_io` for secrets (it has the Windows ACL), `vocabulary/serde.write_*_atomic` for the rest | each feature's drop row; charsheet part is ALREADY in big-features |
| 2 | Stale-lock-file lockers and fd-lock pairs | `anchor_config.py:237`, `skills/queued.py:31`, `fork_install/bytecode_sweep.py:146`; `mission_chat_turns/storage.py:158 try_session_lock`, `try_lock_fd`/`unlock_fd` | about 125 | `vocabulary/file_locks.hold_file_lock` | per feature; the turn one before the chat core landing |
| 3 | Level and map document rows, CLI wrappers, show verbs and the two get methods: the same code with two nouns | `level_document_row` / `map_document_row`, `_level_row` / `_map_row`, `runtime.level.get` / `runtime.map.get` | about 85 | one document-row function with the family as a parameter | the RPC-methods row |
| 4 | Operator image and file pipelines (near twins) | `chat_turn/engine/operator_images.py`, `operator_files.py` | about 85 shared | one pipeline, two kinds | ALREADY in big-features; measured here |
| 5 | ISO stamps: 13 "now" helpers in five spellings, 8 parse copies | `stop_restart._stamp_epoch`, `workspace_slots.stamp_epoch`, `ledger_time`, `store/base._parse_intent_basis`, `default_model._stored_issued_at`, `observability/health.py:452-475`, the `_timestamp()` family | about 100 | `vocabulary/clock.py` | per feature; a sibling of a fork-same-jobs group |
| 6 | Background-wake writer: wake event, checkpoint writer, settle, queue step, written twice | `chat_tools/long_tool_calls.py`, `chat_tools/mcp_job_wake.py` | about 60 | one writer in `long-tool-calls` | the `long-tool-calls` split (no row yet); row machines themselves ALREADY in the state-machine sweep |
| 7 | Proof verifiers beyond the filed ladder | `peer_calls/grants.py verify_lane_proof` / `verify_dial_proof` (one body), `pair_call/calls.py _device_on_lane` inline | about 58 | the one ladder the lens-and-devices row keeps | that row |
| 8 | Whole-number and bounded-string param readers | `office_actor_writes.py`, `office_surface_writes.py` (guards pasted 3 and 4 times), `board`, `agent_files`, `characters`, `events_after`, `read_frames`, `peer`, `chat_send_params`, `gateway_peers`, `admission`, `console_operations` | about 100 | `serve.read_text` and one `read_int` beside it | the RPC-methods row |
| 9 | Running-work lane twins and the stall verdict | `running/lanes_process.py:55-178`, `lanes_delegation.py:111-310`; verdict at `lanes_chat_turn.py:292-303` and `lanes_delegation.py:78-101` | about 45 | one lane base, one verdict | before the chat core landing |
| 10 | `RealmStore` and `WorkspaceStore` twins (`list_all`, `set_active`, `active_id`, `archive`, `unarchive`) | the two stores | about 45 | one small active-and-archive mixin in store | the store split row |
| 11 | Pull summaries and projection readers | `FlowGraphPullSummary`, `PersonaInstancePullSummary` against `DocumentPullSummary`; `read_projection_document` twice; `to_bytes` byte-identical in three `realm_families` modules | about 95 | `realm_kit.document_family` | the realm-kit split row |
| 12 | Pid-alive and process-create-time probes | `parent_watch.process_alive`, `mission_chat_steer._pid_is_alive`, `parent_watch.process_create_time`, `game_watch.ProcessProbe.create_time` | about 55 | `upstream_doors.pid_exists`; upstream public `hermes_cli.update_lock.process_create_time` | per feature |
| 13 | Three phone hello authenticators and the "foreign credential" tuple | `peer_calls/reverse_lane/lanes.py`, `pair_call/listener.py`, `pair_call/calls.py` | about 35 | one ladder, one base tuple with per-lane additions | the lens-and-devices row |
| 14 | Twelve identical `Refused/Invalid(reason, message)` exception classes | across features | about 36 | one base in vocabulary; pairs with the refusal-code row | `RT-END-A-FEATURES-REFUSAL-CARRIES-ITS-WIRE-CODE-AND-THE-ERROR-TABLES-GO` |
| 15 | Six `request_client_scope` wrappers and eight inline realm-credential parses | `rpc_methods/*` | about 75 | one each, in serve and realm-membership | the RPC-methods row |

Exact copies with no behaviour change (free): `transcript_order._token` equals `serde.safe_assignment_token`; `office/prefabs.stored_prefab_sha256` equals `document_family.stored_sha256`; `LANE_ID_PATTERN` equals `ID_PATTERN`; `build_unknowns.redact_evidence` equals `bounded_operator_text(limit=200)`; `_git_root` repeats `_canonical_root`; `summary.py:persona_instance_tool_detail` repeats `_chat_lane_tool_options`; four hand-written `__getattr__` doors against the existing `lazy_door`; the reason-to-code dicts (`workspace.py` holds the same dict twice, three `_FAMILY_CODES`/`_REFUSAL_CODES` tables identical, two in `scope.py` identical; these ride the refusal-code row). Dead: `skills/install.py:526-531 file_sha256` (no caller, tests included), `chat_tools/bundled_toolsets.py:83-88 installed_switched_off`, `CHARACTER_VERBS` (`agents/characters/verbs/operation.py:39`), possibly `ServeSocketClient.lane_hello` / `.pair_hello` (tests only; the caller may be outside this repo).

Fork code repeating a public upstream function (11 findings, about 238 lines, appendix B): path-inside-a-folder against `utils.path_containment.is_within` (the fork already calls it in 3 places); profile name from a home path against `hermes_constants.profile_name_for_home` (5 copies; already used in 2 places); `store/events.py:98` is exactly `utils.env.env_var_enabled`; root from a home path against `get_default_hermes_root(home=)`; the profile id regex against `PROFILE_ID_RE`; process creation time (row 12); three `CREATE_NO_WINDOW` spellings against `windows_hide_flags`; `event_rotation._write_manifest` against `atomic_replace`. Not recommended: copies of upstream private functions (`pool_verify.turn_pool_verify`, the pets mirror of `tui_gateway/pet_sheet.py`): underscore names upstream may change.

### 3.2 Near-duplicates where the difference is a bug (the right behaviour is clear)

I opened the first four; the rest are helper-read.

1. **A stopped helper that had already died reads as a refusal.** `running_work/dispatch/agent_chat/detached.py:311 _CANCEL_NEXT` has no `settled`; `running_work/running/cancel.py:305 _DISPATCH_CANCEL_ANSWERED` has it ("its process had already ended; it is cleared"). The agent's stop tool tells the agent the stop failed although the row was cleared. One table in running-work; the tool keeps only its wording.
2. **Five read-only sqlite opens build `file:{path}?mode=ro` by hand** (`running/lanes_delegation.py:160,191`, `running/chat_turn_facts.py:143`, `dispatch_store/db.py:164`, `realms/rekey/realm_rekey.py:454`): a home path holding `#` or `?` breaks them. Upstream's `sqlite_support.read_only_db_uri` exists for this.
3. **Three `_timestamp()` helpers write local-offset time on a non-UTC host** (`chat_turn_reservations.py:578`, `persona_chat_mints.py:243`, `agent_create_reservations.py:353`): `now().isoformat().replace("+00:00","Z")` with no `astimezone(UTC)`; the sibling in `chat_root_send_queue.py:334` converts first. Stamps compared as strings then sort wrongly.
4. **The hello "foreign credential" tuple has three member sets** (`pair_call/calls.py:59` adds `pair_call` and `call_attach`; `listener.py:39` adds only `call_attach`; `reverse_lane/lanes.py:61` neither). Part is by design (the reverse lane hands the two call fields to `_call_handoff`), so this is a fold to one base tuple with named additions, and a check that the listener's missing `pair_call` is meant. Security surface: confirm before folding.
5. `chat_root_send_runner._no_turn_in_flight` ignores the settling states; the operator doors rebuild `INFLIGHT | SETTLING` at five sites. A `native_committed` turn is busy at the door and not in flight to the runner. One named set, one check.
6. `mission_chat_steer._pid_is_alive` (line 462) reads a live pid owned by another user as dead.
7. `try_session_lock` treats any `OSError` as "lock busy", so a real fault shows as a lock-timeout skip.
8. `long_tool_calls._bounded_redacted` and `mcp_job_wake._redacted_tail` fail open if the redactor import fails; `chat_turn_settles._scrubbed` fails closed. Closed is right.
9. Git push-rejected tells: `realm_kit/git_program.py:114` knows `stale info` and `cannot lock ref`; `course_authoring.py:66` does not.
10. `rpc_methods/peer.py:686` accepts `limit: true`; every other int reader refuses a bool.
11. `fork_install/default_extras.py:39` lacks "on" in its truthy words; five spellings of the set exist.
12. Token-bucket field lists, six spellings: `work/boards/batch/usage.py:19 USAGE_TOTALS` and `history_rows.py:297` omit `reasoning_tokens`. The base has to live in vocabulary (chats ranks below chat-turn).

### 3.3 Near-duplicates where Eternia or the CLI can see the difference (owner picks; see question 1)

- Delegation lane has no `stalling` arm: a delegation quiet for 0.5 to 1 times its threshold reads `running` where a chat turn reads `stalling`.
- A bad realm credential gets five different `data.reason` words across eight parse sites.
- CLI `workspace rename` and `archive` write the store directly; the RPC goes through the feature. `harness workspace rename WS ""` stores a nameless workspace; the RPC refuses it. CLI `workspace create --dry-run` still shows `goals: 0`.
- Re-archiving a workspace emits a second `workspace.archived` event; re-archiving a realm does not.
- First chat title on a collision: left untitled through `open_chat` / `admit` / the CLI, suffixed through the root mint.
- `agent list` (CLI) and `runtime.persona.list` build different rows for one persona.
- RPC work cancel accepts status `"ok"`; the CLI does not.
- "Membership could not be checked" is a refusal frame in one place and an ok-frame with `ok:false` in `console_operations.py`.
- `peer.py` and `gateway_peers` count unstripped length, so a space-padded value is refused there and accepted elsewhere.
- Doctor and the config report word the same runtime-default shadowing differently; the `dirty` token and the behind/ahead/diverged words have two vocabularies (`update_history` against `build_status`).
- `_sweep_live_placements` reports `workspace_id` null where the fresh retire path names it; the `resolve_refs` refusal messages for files and images differ.
- On-disk or wire spellings a fold would change: `Z` against `+00:00`, the ellipsis in 16 clip helpers, the `sha256:` prefix on file digests, BOM tolerance on JSON reads, `safe_assignment_token` against `safe_path_token` file names, upstream's JSON writer adding no trailing newline.

### 3.4 Repeated tables and names (about 150 declaration lines, about 90 literal sites; appendix C)

- RPC error numbers 4001 / 4090 / -32602 / -32000 re-spelled in `agents/create/agent_create/outcome.py:140` and about 70 bare-literal sites below serve; the home has to be vocabulary. Rides the refusal-code row.
- `"HERMES_AGENT_RUNTIME_ROOT"` raw 11 times; `RUNTIME_ROOT_ENV`, `AUTH_HOME_ENV`, `QA_POOL_ENV`, `QA_PREFIX`, `DEPENDENCY_ENV` re-spelled in chat-turn, agents and fork_install; install-roots has no `RUNTIME_ROOT_ENV` at all.
- The scope-id keys: 33 literals in 21 files, one named constant.
- `builds/registry.py:66` re-spells five of the six `STATUS_*` words from a module it already imports; workspace-slot readiness words spelled three ways in one feature.
- Realm revert keeps five per-family tables; `_HASH_ARMS` duplicates the `FamilyArm.content_hash` column.
- Six places keep copies equal only by a "pinned equal by a test" comment (`outcome.py:136`, `qa_turn_overrides.py:39`, `mcp/lane.py:222`, `process_start.py:36`, `media_proxy.py:114`, `peer_call.py:71`). Under the consumer-and-security-tests ruling those pin tests go, so the copies must fold first or drift unseen.

## 4. More daemon code (beyond the daemon sweep and its rows)

The sweep was thorough on loops and threads: about 220 thread/timer/pool/sleep hits and 457 sweep-named functions were matched against it and nearly every real loop is in it. What it missed is passes that run on open or at boot. Neither daemon branch touches any of these. Appendix G has the blocks and the full serve start path.

| What | Where | Verdict | Lines | Replaced by | Rides |
|---|---|---|---|---|---|
| Purge of rows with a retired scratch source on every chat-store writer open | `chats/sessions/chat_session_db.py:195-221`, `session_extensions.py:70-116` | cut | about 72 | nothing (old-install repair: legacy ruling) | before the chats landing |
| Undelivered-backlog alarm and its throttle state | `running_work/dispatch/dispatch_store/writes.py:462-504` and the stranded report in `_prune` | cut | about 75 | nothing to watch once the drain is cut; consumers are the event contract and tests | with `RT-SM-THE-FORK-DRAIN-...`, before the chat core landing |
| `heal_mint_stub_prompt` on every gateway session open | `persona_chat_durability.py:221`, called at `operator_gateway_session.py:237` | cut | about 26 | nothing (repair of an old write) | before the chats landing |
| Boot prune of revoked device rows | `devices/serve_gateway_auth/devices.py:190`, `boot_records.py:130`, called at `session.py:332` | read on demand | about 60 | the auth read already refuses a revoked row; prune when a device is revoked | the lens-and-devices row |
| Stall-probe thread, a 10 ms sampler per streamed request (sweep kept it) | `observability/stream_gap_receipt.py:158` | doubtful: cut | about 55 | the stream's own chunk times | any time |
| Default-model reconcile thread at every serve start (sweep kept it) | `providers/account.py:357`, `background_workers.py:171` | doubtful: read on demand | about 75 | reconcile when the default model is read | before the outer landing |
| Accept-receipt boot sweep slice 3 leaves | `serve_process/boot_sweeps.py _repair_orphaned_receipts` | unsure | n/a | "its own row decides it"; no row found | name the row |
| Boot prune of dead serve registry rows | `serve_process/boot_records.py:86` | unsure | about 40 | discovery already returns only live rows; the Launcher may list rows directly | check the Launcher first |
| Boot retention floor for end-reason sidecars | `end_records.py:194` | unsure | about 55 | the writer stays (the Launcher reads `.ended.json`); trim on write instead | serve drop row |
| Single-winner lock around upstream's bytecode sweep | `hermes_cli/fork_install/bytecode_sweep.py` | unsure | about 190 | upstream's sweep, if two at once is harmless | the install split row |
| One-shot gateway-restart retry after update | `fork_install/update_restart_truth.py` | unsure | about 100 | report the failed restart once | the install split row |
| QA-gated sleep loop in a discussion member turn | `discussions/native.py:182` | unsure | about 15 | test equipment in production | any time |

Certain: about 233 lines (the first four). With the two doubtful ones: about 363. The five unsure ones add up to about 400 more. Of the sweep's 60 NEEDED, I would question only the stall probe and the default-model reconcile above; the idle turn keeper family is owner-ruled (2026-10-16) and stays.

## 5. Other owner questions (after the two in 0.4)

1. **Folding near-duplicates changes what Eternia or the CLI shows in about a dozen small places (3.3). Take the single stricter behaviour in each, without asking per item?** Recommended: yes for these, each folded in the cut before its landing: delegations get `stalling`; one `data.reason` word for a bad realm credential; the CLI workspace verbs go through the feature (so an empty name is refused); re-archive emits no second event; a colliding first title gets a suffix on every path; timestamps are UTC `Z`. Leave alone, because a fold changes bytes on disk for no gain: digest prefixes, token file names, the trailing newline. That also means the fork keeps its own `serde` writers as the one fork writer rather than switching to upstream's.
2. **The test trim has no carrier for the roughly 18 features that never move or split** (office, board, mcp, console, messaging, phone, speech, peer-calls, doctor, serve-process, rpc-methods, ...), and "never as a pass of its own" means they are never trimmed. Recommended: each such feature is trimmed in the same commit as its drop row or its duplicate-fold cut (every one has at least one in this file); the RT-TT rows are rewritten to name that carrier per feature and stop waiting on the whole task. This matters for 3.4: the "pinned equal by a test" copies must fold before their pin tests go.
3. **`dispatch-delivery` sits above `dispatch` in the final order, and dispatch imports it; and after the dispatch cuts and slice 1, `dispatch-delivery` and `row-turns` keep little.** Recommended: swap the two slots now (a ruling, per the map's own rule), and re-read both features for "still one job worth a feature" once the three dispatch rows and slice 1 land, before the chat core landing creates their folders.

---



# Appendix A. Fork functions doing the same job (machine candidates, triaged)

Helper output, unedited. Headings below are the helper's own.

## Fork function duplicates (A exact, B struct, C near, G docs, H samename)
Tree: a hermes-agent checkout. Read-only. Line numbers are as in the candidate lists (verified by opening bodies).

### PART 1 (A + B)

#### Reason-carrying refusal exception (`__init__(reason, message/detail)` + `.reason` field), 18 copies
- copies (reason, message) -> sets self.reason, self.message: agent_runtime/chat_turn/engine/chat_turn.py:133-136 ChatTurnSpawnRefused.__init__ ; chat_verb_names.py:48-51 ChatTurnInvalid ; operator_files.py:75-78 OperatorFilesInvalid ; operator_images.py:61-64 OperatorImagesInvalid ; operator_message.py:24-27 OperatorMessageInvalid  (5 EXACT)
- copies (reason, detail="") -> `super().__init__(detail or reason)`, sets .reason/.detail: agent_runtime/agents/identity/persona_assignments/slot_assignment.py:52-55 SlotAssignmentRefused ; workspaces/slots/git_remote_adopt.py:71-74 AdoptRefused ; workspaces/slots/workspace_slot_env.py:47-50 SlotEnvRefused ; workspaces/slots/workspace_slots.py:78-81 SlotRefused  (4 EXACT) ; with enum reason `detail or reason.value`: work/boards/work_store/git_host_account.py:68-71 GitHostRefused ; work/course/course_authoring.py:93-96 CourseRefused (NEAR: `.value`)
- copies (reason, message, **data) -> .reason, .data: agents/create/agent_copy_delete.py:75-78 AgentDeleteRefused ; agents/create/agent_create/staff.py:49-52 StaffRefused ; agents/create/agent_duplicate.py:61-64 AgentDuplicateRefused (3 EXACT)
- others, NEAR: chats/sessions/mission_goals.py:22-25 MissionRefused (reason="mission_unavailable", code=4090: `super().__init__(reason)`, .reason, .code); providers/auth_noninteractive.py:50-53 NonInteractiveAuthError (reason, code="error"); workspace_admin/realm_manage.py:48-51 RealmManageRefused and workspace_manage.py:61-64 WorkspaceManageRefused (reason enum, **details, `super().__init__(reason.value)`); vocabulary/errors.py:241-244 WorkspaceDeleteBlocked (code, message, safe_details) and :276-285 WorkspaceUnresolved (message, code=..., safe_details) - these two are code/safe_details twins of each other only.
- same/different: EXACT within each of the three 4-line shapes (list above); NEAR across shapes: attribute name (.message / .detail / .data / .details / .code), default (`detail=""`), whether reason is an enum (`.value`), base class (ValueError vs Exception), arg order of super().__init__ (RealmManageRefused sets attrs first, no behavioural effect).
- visible?: no. Exception attrs are read by in-process handlers that map to wire codes; the `.message`/`.detail`/`.data` attribute NAME differs per class, so a shared base needs the per-class attribute name kept (property alias) or the catch sites touched.
- callers: not counted (idiom of 70 `*Refused/*Invalid` ValueError subclasses; 124 Exception subclasses in fork). None dead.
- keep: new tiny base in agent_runtime/vocabulary/errors.py (e.g. `class ReasonRefused(ValueError)`, `__init__(self, reason, message="", **data)`), subclasses become `class X(ReasonRefused): """doc"""`. Lowest layer (vocabulary) is importable by all. Unsure about the attribute-name aliases; start with the 12 EXACT ones.
- lines that go: ~3 per class x 12 EXACT = 36 (up to ~54 across the 18 if aliases are kept as properties - not recommended)
- already filed?: NEW (grep "Refused" in planned docs / queues only hits unrelated class-name mentions).

#### `stripped_str` == `optional_str` (one body, two names)
- copies: agent_runtime/vocabulary/serde.py:197-208 stripped_str ; agent_runtime/vocabulary/serde.py:224-235 optional_str
- same/different: EXACT (`if not isinstance(value, str): return None; return value.strip() or None`). Only docstrings differ.
- visible?: no.
- callers: stripped_str 19 refs (serve_rpc/params.py, persona_open_chat, turn_failure_classification, provider_refusal_verdict ...); optional_str 13 refs (store/config/loader.py, knobs.py ...). None dead.
- keep: stripped_str (more callers) ; make `optional_str = stripped_str` or repoint ~13 imports and delete.
- lines that go: 12
- already filed?: ALREADY: docs/agent-runtime-harness/planned/big-features-one-job-read-2026-12-20.md:309 ("`stripped_str` and `optional_str` with one body")

#### Process creation time via psutil (3 copies)
- copies: agent_runtime/vocabulary/parent_watch.py:68-75 process_create_time ; agent_runtime/launcher_supervision/game_watch.py:199-205 ProcessProbe.create_time ; (NEAR, same job, different shape) agent_runtime/vocabulary/process_start.py:~71-85 process_started/_read_started
- same/different: parent_watch vs game_watch EXACT (`import psutil; return float(psutil.Process(pid).create_time())` inside `except Exception: return None`). process_started is richer: handles the phone's psutil stand-in, /proc fallback, raises ProcessGone, returns raw (not float()-ed) value.
- visible?: no (watchdog / game record fields only, on-disk `pid_create_time` float is the same).
- callers: process_create_time 10 refs (watchdog.py:207, parent_watch.py:147...); ProcessProbe.create_time used game_watch.py:299 only (1 prod caller). None dead.
- keep: parent_watch.process_create_time (lowest, vocabulary). game_watch.ProcessProbe.create_time should call it (3 lines -> 1). Optionally both could call vocabulary.process_started so the phone stand-in case is correct (behaviour change: on phone returns /proc value instead of None - flag to owner).
- lines that go: 6 (game_watch copy -> delegate)
- already filed?: NEW

#### Non-bool number coercers: `_ms`, `_whole`, `_number`, `_epoch`, (+ `number_of`)
- copies: chat_tools/mcp_job_wake.py:244-247 _ms ; running_work/running/lanes_process.py:439-442 _whole  (EXACT pair: non-bool int/float and >=0 -> int(value) else None)
  chat_tools/mcp_progress_relay.py:411-414 _number ; running_work/running/builds/registry.py:188-191 _epoch  (EXACT pair: non-bool int/float -> float(value) else None)
  NEAR: lens/sources/http_json.py:41-46 number_of (same as _number plus `math.isfinite` check)
- same/different: pairs EXACT; number_of differs only by returning None for nan/inf. serde already has strict_int/non_negative_int/positive_float (all use int()/float() coercion of strings, so NOT the same: they accept "5"), so the pairs cannot just be repointed to those.
- visible?: no (inside MCP job/relay progress parsing and build registry).
- callers: _ms 39 refs by name (file-local, ~6 real), _whole ~10, _number ~34, _epoch ~25 (name counts include unrelated homonyms). None dead.
- keep: add `strict_number(value) -> float|None` and `whole_number` to vocabulary/serde.py (beside strict_int); delete 4 local copies. number_of can wrap strict_number with isfinite.
- lines that go: ~14 (4 x 4 minus 2 new helpers x 4, minus import lines) ; net ~8-10 if helpers are new
- already filed?: NEW (grep of _whole/_epoch: only an unrelated `cache_epoch` hit).

#### Binding.wire / Operator.wire (dataclass -> dict with platform .value)
- copies: agent_runtime/messaging/platforms/bindings.py:53-56 Binding.wire ; operators.py:44-47 Operator.wire
- same/different: EXACT (`record = asdict(self); record["platform"] = self.platform.value; return record`).
- visible?: no (file format on disk is the same dict).
- callers: not dead (store writes). 
- keep: both are 4-line methods on frozen slot dataclasses; fold only together with the next finding (a shared `_PlatformRecord` base or `PlatformStore` generic). 
- lines that go: 4 (as part of next finding)
- already filed?: NEW

#### messaging BindingStore vs OperatorStore (`_read`, `list`)
- copies: agent_runtime/messaging/platforms/bindings.py:117-124 BindingStore._read, :107-114 list ; agent_runtime/messaging/platforms/operators.py:96-103 OperatorStore._read, :86-93 list
- same/different: NEAR: `_read` differs only in the class (Binding/Operator) and the warning text ("it routes nothing until re-set" vs "that user is refused until re-allowed"); `list` differs only in the sort key (`(platform.value, chat_id, thread_id or "")` vs `(platform.value, user_id)`).
- visible?: log line text only. No wire/CLI.
- callers: both used (messaging commands/gateway). None dead.
- keep: one generic `_PlatformJsonStore[T]` in messaging/platforms (cls, key, warning) used by both; keep per-class `_dir`/`get`/`put`.
- lines that go: ~22 (`_read` 8 + `list` 9 + wire 4 + shared glue)
- already filed?: NEW

#### Browser sign-in stdio stand-ins `fileno`
- copies: agent_runtime/providers/browser_login.py:266-269 _QuietContextStream.fileno ; :303-306 _ContextStdin.fileno
- same/different: EXACT. Same file, two classes sharing `__init__(target)` + `__getattr__` too.
- visible?: no.
- callers: invoked by sys.stdout/stdin consumers; not dead.
- keep: one small mixin/base `_ContextProxy(io.TextIOBase)` holding `target`, `fileno`, `__getattr__`.
- lines that go: ~14 (fileno 4 + __getattr__ 2 + __init__ 2, plus blank/def lines)
- already filed?: NEW

#### Peer/device/grant listener registries and fan-out (`add_listener` / "tell every listener, failure logged")
- copies: agent_runtime/devices/gateway_peers/events.py:65-70 PeerEvents.add_listener ; agent_runtime/store/owner.py:32-35 StoreOwner.add_listener (EXACT add-once-under-lock)
  agent_runtime/agents/identity/persona_instance_changes.py:42-49 instance_may_have_changed ; agent_runtime/lens/changes.py:46-53 lens_changed ; agent_runtime/office/changes.py:43-50 notify_office_change  (B group; EXACT shape: `for l in tuple(_LISTENERS): try: l(...) except Exception: logger.warning("<x> change listener failed for %s", ...)`)
  plus the matching `add_*_listener` (3 more 3-line copies in the same three files), and similar loops in store/store_events.py:89,101 and chat_turn/engine/turn_activity.py:116
- same/different: NEAR: listener signature (instance_id / (kind, rev, monitor, owner) / workspace_id) and log text; office also has remove_*; PeerEvents/StoreOwner lock.
- visible?: no.
- callers: instance_may_have_changed 10 refs, lens_changed 10, notify_office_change 21; add_* 5 each. None dead.
- keep: a `ChangeListeners` helper (vocabulary or store) with `.add(fn)`, `.remove(fn)`, `.notify(*args, what=...)`; the three module-level registries become 3 lines each.
- lines that go: ~30 (3 x ~8 fan-out + 3 x 3 add + 2 x 4 add_listener)
- already filed?: NEW

#### Mission-chat wall-budget resolver x2 (+ `_stated_positive_seconds`)
- copies: agent_runtime/store/config/knobs.py:217-238 resolve_mission_chat_max_seconds ; :289-307 resolve_mission_chat_dispatch_max_seconds ; (shorter relative) :261-268 _stated_positive_seconds
- same/different: NEAR: bodies identical except the fallback function (mission_chat_default_max_seconds vs mission_chat_dispatch_max_seconds). The docstring on the dispatch one says it is separate on purpose ("fragile-flag" ruling) but a `fallback` callable parameter is not a boolean flag. `_stated_positive_seconds` does the same float()/>0 test but rejects `bool` (`if requested is None or isinstance(requested, bool)`); the resolvers do not: `resolve_mission_chat_max_seconds(True)` -> 1.0.
- visible?: only through the `True` edge case (a bool wall budget); no real caller passes bool.
- callers: resolve_mission_chat_max_seconds: knobs.py:258 (via resolve_mission_chat_turn_seconds) + exports; resolve_mission_chat_dispatch_max_seconds: running_work/dispatch/agent_chat/send.py:214 (1 production caller). None dead.
- keep: `_stated_positive_seconds` + a 3-line `_requested_or(fallback)`; both resolvers become `return stated if (stated := _stated_positive_seconds(requested)) is not None else default(cfg)`.
- lines that go: ~14
- already filed?: NEW

#### Phone stand-in ensure_* (provider SDK / psutil / terminal UI)
- copies: agent_runtime/phone/provider_sdk_shim.py:88-97 ensure_provider_sdk_shim ; psutil_stand_in.py:119-128 ensure_psutil_stand_in ; terminal_ui_stand_in.py:154-163 ensure_terminal_ui_stand_in ; and importability probes provider_sdk_shim.py:45-51 _real_openai_importable ; psutil_stand_in.py:110-116 _real_psutil_importable ; terminal_ui_stand_in.py:~145-151 _real_terminal_ui_importable ; plus is_shim/is_stand_in (3-line markers)
- same/different: NEAR/EXACT shape: `if is_X(sys.modules.get(name)): return True; if provider_sdks_enabled() or _real_X_importable(): return False; sys.modules.update(stand_in_modules()); return True`. Differs only by module name(s) ("openai", "psutil", "rich"+"prompt_toolkit": terminal UI uses `or` over two names) and marker constant.
- visible?: no.
- callers: each ensure_* has exactly 1 production caller (serve_process/in_memory.py:297-305). None dead.
- keep: one `ensure_stand_in(names, marker, stand_in_modules)` in agent_runtime/phone (e.g. phone/stand_in_kit.py) with `real_importable(*names)`; the three modules keep only their module tables.
- lines that go: ~30 (3 x ~10 ensure + 3 x ~7 probe, minus ~12 new)
- already filed?: NEW

#### Context-budget live-row readers
- copies: agent_runtime/prompt_observability/context_budget.py:221-237 _live_compaction_threshold ; :240-254 _live_context_window
- same/different: NEAR (identical but the key: "effective_threshold_tokens" vs "context_length").
- visible?: no.
- callers: 3 / 2 refs, both used in the same file. None dead.
- keep: `_live_compaction_int(final_model_input, key)`; both become 1-line.
- lines that go: ~14
- already filed?: NEW

#### Flow-graph vs persona-instance projection document readers (realm families)
- copies: agent_runtime/realm_families/flow_graph_sync.py:361-374 read_projection_document ; agent_runtime/realm_families/persona_instance_sync/projection.py:309-323 read_projection_document ; flow_graph_sync.py:377-398 read_remote_flow_graphs ; persona_instance_sync/sidecars.py:167-194 read_remote_persona_instances
- same/different: NEAR: the document readers differ in PROJECTION_KIND and the inner key ("graphs" vs "instances"); the remote readers differ only in the relative-path constant (FLOW_GRAPH_PROJECTION_RELATIVE_PATH vs PROJECTION_RELATIVE_PATH). Same `(bodies, source)` return, same "unreadable" source word and same decode-error tuple.
- visible?: no (same wire).
- callers: read_remote_flow_graphs 8 refs, read_remote_persona_instances 12 refs, read_projection_document 6 refs across both. None dead.
- keep: realm_kit (lowest realm layer; document_family.py has `read_remote_documents` already) gets `read_projection_remotes(subtree, relative_path, kind, key)`; the two families pass their constants.
- lines that go: ~34
- already filed?: NEW

#### Pull summaries `as_dict` / fields (Board, Office, PersonaConfig, ProfileArtifact, FlowGraph, Document, PersonaInstance)
- copies: realm_families/flow_graph_sync.py:412-466 FlowGraphPullSummary (as_dict 453-464) ; realm_kit/document_family.py:440-480 DocumentPullSummary (as_dict 469-478) ; realm_kit/persona_instance_contract.py:242-347 PersonaInstancePullSummary (as_dict 330-345) ; realm_families/persona_config_pull.py:182-240 PersonaConfigPullSummary (as_dict 225-238) ; realm_families/profile_artifact_sync.py:216-270 ProfileArtifactPullSummary (as_dict 254-267) ; realm_families/board_sync.py:87-123 BoardPullSummary (as_dict 111-123) ; realm_families/office_sync.py:264-326 OfficePullSummary (as_dict 308-324)
- same/different: NEAR. FlowGraph restates Document's fields adopted/converged/kept_local/held/upstream_absent/refused/source + `changed` + as_dict with `sorted(set(...))`; it only ADDS unbound_node_agents, scan_error, graph_scopes and the "binding_scan" key. PersonaInstance restates the same seven plus replicated/steering_*/retired/retire_held/desk_archived. MapPull/LevelPull/PrefabPull/LensRecipePull already do `class X(DocumentPullSummary)`. PersonaConfig and ProfileArtifact share five `sorted(set())` lists (adopted..retained) but have `retained` instead of upstream_absent. Board/Office are int-count dataclasses (different shape, only the 5 counters + `list(x or [])` idiom are shared).
- visible?: no change needed on the wire if the subclass keeps each as_dict key set; dict key order is not semantic.
- callers: all used. None dead.
- keep: DocumentPullSummary. FlowGraphPullSummary and PersonaInstancePullSummary become subclasses adding only their extra fields and `as_dict(self): d = super().as_dict(); d.update(...)`; PersonaConfig/ProfileArtifact can share a `_ReconcileCounts` base.
- lines that go: FlowGraph ~16 + PersonaInstance ~16 + (PersonaConfig/ProfileArtifact shared base) ~12 = ~44
- already filed?: NEW

#### skill hash of shipped vs installed package
- copies: agent_runtime/skills/install.py:448-459 shipped_harness_skill_hash ; :462-485 installed_harness_skill_hash (docstring-heavy; code body 6 lines)
- same/different: NEAR (identical flow; differ in `harness_skill_source` vs `harness_skill_destination`).
- visible?: no.
- callers: 5 / 5 refs each. None dead.
- keep: `_package_hash(skill, path_fn)`; both 1-line. Saves ~8 code lines.
- lines that go: ~8 (code only)
- already filed?: NEW

#### downstream_schema `_sentence_schema` / `_clipped_schema`
- copies: agent_runtime/chat_tools/downstream_schema.py:108-120 _sentence_schema ; :123-133 _clipped_schema
- same/different: NEAR; identical recursive walk, differ in the leaf transform (`_first_sentence(value, CAP)` vs `_clip(value, CAP)`).
- visible?: no (rendered tool schema text only; behaviour unchanged by fold).
- callers: each used once at :146 and :171. None dead.
- keep: `_describe_schema(node, leaf)`; two lambdas.
- lines that go: ~10
- already filed?: NEW

#### ContextVar-scoped memo context managers
- copies: agent_runtime/providers/pool_snapshot.py:33-42 credential_pool_snapshot ; agent_runtime/providers/probes.py:16-35 provider_probe_build_scope (code body identical, docstring different)
- same/different: EXACT body (`if VAR.get() is not None: yield; return; token = VAR.set({}); try: yield; finally: VAR.reset(token)`), different ContextVar.
- visible?: no.
- callers: credential_pool_snapshot 6 refs, provider_probe_build_scope 3 refs. None dead.
- keep: a `scoped_memo(var)` contextmanager in providers (or vocabulary); two 1-line wrappers.
- lines that go: ~8
- already filed?: NEW

#### lookup_peer / lookup_device / lookup_grant (+ verify_*_proof)
- copies: agent_runtime/devices/gateway_peers/records.py:37-44 lookup_peer ; agent_runtime/devices/serve_gateway_auth/devices.py:54-61 lookup_device ; agent_runtime/peer_calls/grants.py:280-285 lookup_grant ; (and the sibling list_peers/list_devices 3-line sort pattern at records.py:26-34 / devices.py:44-51)
- same/different: lookup_peer/lookup_device EXACT up to the reader and decoder names (`strip -> empty -> None; read_rows().get(id); decode if dict`). lookup_grant adds a `_ID_LIMIT` length check and `Any` input. list_* identical up to sort key.
- visible?: no.
- callers: lookup_peer 15 refs, lookup_device 23 refs, lookup_grant used by verify_*. None dead.
- keep: `lookup_row(rows, id, decode)` helper in agent_runtime/store (read_json_object lives there); callers 2 lines.
- lines that go: ~10
- already filed?: NEW

#### work checkout `_count` / `_ahead`
- copies: agent_runtime/work/boards/work_store/checkout_remote.py:62-69 _count ; :95-102 _ahead
- same/different: NEAR (differ in the rev-list range arg: "HEAD..@{u}" vs "@{u}..HEAD"). 
- visible?: no.
- callers: _count 3, _ahead 1. None dead.
- keep: `_rev_count(repo, range)`.
- lines that go: 8
- already filed?: NEW

#### ReverseLanes.admitter / PairCalls.admitter (lazy admitter factory)
- copies: agent_runtime/peer_calls/pair_call/calls.py:399-405 PairCalls.admitter ; agent_runtime/peer_calls/reverse_lane/lanes.py:245-251 ReverseLanes.admitter ; also agent_runtime/serve_process/reverse_lanes.py:36-72 (open_reverse_lanes.admitter / call_admitter, see C)
- same/different: NEAR; differ only in the RuntimeError text ("call lane admitter" vs "reverse lane admitter"). ReverseLanes already constructs `PairCalls(..., admitter_factory=call_admitter_factory)` (lanes.py:138), so the two hold different factories, but the memoising property is the same.
- visible?: no (error message of an internal RuntimeError).
- callers: 1-2 each. None dead.
- keep: a tiny `LazyAdmitter(factory, name)` or `functools.cached`-like helper; low value (7 lines x2).
- lines that go: ~8
- already filed?: NEW

#### `__getattr__` lazy doors hand-rolled next to shared `lazy_door`
- copies: agent_runtime/install_roots/__init__.py:365-373 __getattr__ ; agent_runtime/upstream_doors/__init__.py:251-258 __getattr__ ; (same family, not in list) providers/__init__.py:306-316 and serve/socket/serve_socket/__init__.py:102-111 ; shared owner exists: agent_runtime/vocabulary/lazy_doors.py:26-44 lazy_door, already used by 39 doors (agents, office, ...)
- same/different: NEAR. install_roots/upstream_doors copy lazy_door's table lookup + AttributeError + import_module + getattr verbatim (install_roots even copies the "name == last segment returns the module" rule, which lazy_door implements for names whose source starts with `door.`). providers caches to globals() (lazy_door deliberately never caches). serve_socket uses a families frozenset + `_EXPORTS` family name.
- visible?: no.
- callers: all are live doors. 
- keep: lazy_door. Switch install_roots and upstream_doors to `__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)` (verify layer: lazy_doors is layer `models`, install_roots layer must be >= models); providers/serve_socket need a short look (caching, families set).
- lines that go: ~14 (2 x 8, `__dir__` stays)
- already filed?: NEW

#### `ReverseLanes.reoffer` vs `.grant`, and RPC `_runtime_gateway_reverse_grant` vs `_runtime_gateway_reverse_reoffer`
- copies: agent_runtime/rpc_methods/reverse_lane.py:195-225 _runtime_gateway_reverse_grant ; :229-258 _runtime_gateway_reverse_reoffer ; agent_runtime/peer_calls/reverse_lane/lanes.py:~265-290 ReverseLanes.grant / .reoffer
- same/different: NEAR. RPC pair: 21 shared lines; only differences: grant reads `level = params["level"]` and passes `level=level` to `lanes.grant`; reoffer calls `lanes.reoffer(...)` without level; the method string given to `defer_or_inline` ("...grant" vs "...reoffer"). Error replies identical text. ReverseLanes pair: both call `_offer.<fn>(...)` and `_keep_way(way, machine_id)` on ok.
- visible?: no (same replies, same reason codes).
- callers: both registered RPC methods (live). 
- keep: `_offer_reply(rid, params, context, method, call)` helper in rpc_methods/reverse_lane.py; similarly ReverseLanes `_offered(call, **kw)`.
- lines that go: ~24 (RPC) + ~6 (lanes)
- already filed?: NEW (grep "reoffer": only a big-features row listing the file by name)

#### Docstring-only duplicates (NOT code duplicates): agent create / retire, create_slot
- copies: agent_runtime/agents/create/agent_create/perform.py:32-143 perform_agent_create ; agent_runtime/rpc_methods/agent.py:90-178 _runtime_agent_create ; agent_runtime/agents/create/agent_retire.py:337-434 perform_agent_retire ; rpc_methods/agent.py:273-335 _runtime_agent_retire ; rpc_methods/workspace_slots.py:178-185 _slot_create ; workspaces/slots/workspace_slot_setup.py:295-314 create_slot
- same/different: bodies are NOT duplicates: each RPC handler is a 3-line translation shim around the service. The B match is the docstring: first lines identical and the "Result::" blocks and the `position`/`skills`/`correlation_id` paragraphs are restated (rpc create doc ~75 lines of prose, rpc retire ~50, _slot_create 3).
- visible?: no (docstrings; verified rpc code does not use __doc__ for those methods: only course.py:137 and realm.py:312 set __doc__).
- callers: all live.
- keep: service docstring (perform_*) as the contract; RPC docstring becomes: 1 line + "see perform_agent_create" + the RPC-only facts (error codes -32602/4090, reply shape).
- lines that go: ~100 doc lines (create ~65, retire ~35); 0 code
- already filed?: NEW (end-state-breakup-plan:239 only mentions `_runtime_agent_create` line count).

#### `for_scan` refusal mints
- copies: agent_runtime/agents/identity/persona_assignments/scan.py:82-89 PersonaScanRefusal.for_scan ; agent_runtime/realm_families/office_sync.py:75-82 OfficeSyncRefusal.for_scan
- same/different: NEAR; same `if not unreadable: return None; return cls(..., unreadable=int(unreadable))`. Differs in scope-vs-workspace_id field name and one takes an ActorScan.
- visible?: no.
- callers: persona 1 (repair.py:117), office 3. None dead.
- keep: leave; the two NamedTuple/dataclass shapes differ in a field name. Idiom-level (8 lines each incl. docstring). Not worth a base.
- lines that go: 0 (NOT-DUP-worthy: "two refusal records that share a 3-line mint")
- already filed?: NEW (but I recommend skip)

#### board_content_hash / office_content_hash
- copies: agent_runtime/board/defaults.py:108-114 board_content_hash ; agent_runtime/office/defaults.py:165-176 office_content_hash
- NOT-DUP: board's is a one-line forwarder to vocabulary.sync_content_hash (the office one adds the actor_kind special case). BUT board_content_hash is a pure forwarder with 13+ callers via `board_models.board_content_hash`; the docstring is copied verbatim. Optional: callers import sync_content_hash directly (-7 lines) - low value.
- already filed?: NEW

#### installed_switched_off (forwarder)
- copies: agent_runtime/chat_tools/bundled_toolsets.py:83-88 installed_switched_off ; agent_runtime/install_roots/installed_profile.py:58-63 installed_switched_off
- same/different: bundled_toolsets' body is `return installed_profile.installed_switched_off(module)`: a pure forwarder whose docstring says the owner is installed_profile.
- visible?: no.
- callers: bundled_toolsets.installed_switched_off: 0 production callers outside its own definition (grep: only module_presence.py:30/68 uses installed_profile's). => DEAD forwarder.
- keep: install_roots/installed_profile.py.
- lines that go: 6
- already filed?: NEW

#### add_gateway / add_realm argparse registrars
- NOT-DUP: hermes_cli/harness_parts/parser/machine.py:82-102 add_gateway vs scope.py:163-169 add_realm share only the registration shape (`subs.add_parser; add_subparsers; _add_*_verbs`), idiom, ignore.

### PART 2 (C near pairs, plus H same-name groups)
(G = nine docstring groups; all nine are the same functions as B groups above: listeners, create/retire docs, for_scan, content_hash, installed_switched_off, __getattr__, reoffer, create_slot. Each is covered in Part 1.)

#### Release vs teardown of MCP admission (shared lock/outcome scaffold)
- copies: agent_runtime/mcp/admission/release.py:20-70 release_mcp_admission ; :123-179 teardown_mcp_admission
- same/different: NEAR. Identical: `names = [str(n).strip() ...]`, `started = perf_counter()`, empty -> `McpTeardownOutcome()`, `held = _ADMISSION_LOCK.acquire(timeout=max(0.0, float(lock_timeout_seconds)))`, `_in_flight_denial(...)` when not held (differ: verb "released"/"torn down" and consequence text), release in finally, identical `McpTeardownOutcome(servers=..., removed_tool_names=..., failures=..., duration_ms=...)`. Different work inside the lock: `RESIDENT_SCOPES.release_slots(names, budget=budget)` with a try/except to `_registry_fault_denial` vs `RESIDENT_SCOPES.forget(names); _deregister_toolset_scopes(names, failures)`.
- visible?: no.
- callers: both live (release at end of run, teardown from drop_resident_scopes). 
- keep: both public names; add `_under_admission_lock(servers, lock_timeout_seconds, verb, consequence, work)`.
- lines that go: ~16
- already filed?: NEW

#### Office actor / item -> store payload dict (3 hand copies)
- copies: agent_runtime/office/projection.py:81-106 office_actor_row (items part 89-101) ; agent_runtime/workspace_admin/workspace_template.py:69-155 _copy_office (payload dict ~130-147) ; agent_runtime/agents/identity/seat_follow.py:~163-172 _follow_actor (items comprehension)
- same/different: NEAR. The same 8 item keys (item_id, persona_id, kind, position list, folder, display_name, pet_slug, scale). template copies persona_id/persona_instance_id/backing_profile + items verbatim (EXACT with office_actor_row's items). seat_follow overrides persona_id with the instance's and display_name for kind == "agent".
- visible?: no (payload fed to OfficeStore.upsert_actor).
- callers: office_actor_row 7 refs (CLI row, projection); none dead.
- keep: office/projection.py `office_actor_row(actor)["items"]`; template does `{**{k: row[k] for k in (...)}, "items": row["items"]}`; seat_follow maps over that list.
- lines that go: ~20
- already filed?: NEW

#### Hand-rolled atomic writers: gateway_tls `_write_private`/`_write_public` vs store/file_io `write_secure_json` (+ serve_auth, vocabulary/serde `write_text_atomic`)
- copies: agent_runtime/devices/gateway_tls.py:418-449 _write_private ; :452-467 _write_public ; agent_runtime/store/file_io.py:159-199 write_secure_json ; agent_runtime/serve/registry/serve_auth.py:~203-225 (token write) ; agent_runtime/vocabulary/serde.py:414-441 write_text_atomic
- same/different: NEAR. `_write_private` is the body of `write_secure_json` with the payload serialisation removed (identical tempfile / fsync / chmod 0o600 / prepare_windows_replace / os.replace / unlink-on-BaseException / narrow_windows_acl); `_write_public` is the same minus chmod/ACL. write_secure_json's JSON dump (`json.dumps(..., indent=2) + "\n"` utf-8) is the only extra. serde.write_text_atomic differs on purpose (text mode, newline="", no fsync, documented CRLF reason). Upstream has public `utils/files.py:485 atomic_write_bytes(path, content, mode=0o600...)` but it does not do the Windows ACL/DELETE preparation (R-D9) the fork's helpers add, so a plain repoint loses that.
- visible?: no (same files, same bytes; private key file stays 0600).
- callers: _write_private 5 refs, _write_public 2, write_secure_json 10. None dead.
- keep: store/file_io.py: add `write_secure_bytes(path, payload: bytes, *, private=True)`; `write_secure_json` serialises then calls it; gateway_tls two writers become 1-line calls (gateway_tls already imports file_io helpers `_prepare_windows_replace`/`_narrow_windows_acl`).
- lines that go: ~40 (gateway_tls ~46 -> 2 calls; file_io loses ~16 of its inline copy, shared body kept once) net ~34
- already filed?: PARTIAL: big-features-one-job-read-2026-12-20.md:328 names "six hand-rolled temp-and-replace writes bypass both upstream's and the fork's atomic writer" generically, no function named; charsheet `_support.write_json_atomic/write_bytes_atomic` (`_support.py:38-67`) and `revisions.py:293-329` are ALREADY big-features-one-job-read-2026-12-20.md:129-130 (use upstream `atomic_json_write`/`atomic_write_bytes`). The gateway_tls/file_io pair: NEW.

#### read_frames `list_read` vs `detail_read` (the `answer` body)
- copies: agent_runtime/rpc_methods/read_frames.py:195-217 list_read (answer 199-215) ; :352-377 detail_read (answer 356-375)
- same/different: NEAR. The `answer()` closure is the same 13 lines: `from ... import runtime_resolution_scope, to_jsonable; try: with runtime_resolution_scope(): result = read() except Refused as r: return r.frame except Exception as exc: return err(rid, ERR_HANDLER_FAILED, f"{method_name} failed", {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__})`; differ only in the success shape (`ok(rid, to_jsonable(result))` vs `ok(rid, {field: to_jsonable(row)})` plus the `row is None -> _not_found`).
- visible?: no.
- callers: list_read 19 refs, detail_read 11 refs. None dead.
- keep: one `_guarded_read(rid, method_name, read)` returning `(value, frame)`.
- lines that go: ~16
- already filed?: NEW

#### Best-effort `EventLog().append(Event(...))` returning bool (5+ copies)
- copies: agent_runtime/chat_turn/engine/chat_turn_presence.py:241-283 ChatTurnPresence._append ; agent_runtime/running_work/running/process_presence.py:135-157 _append ; agent_runtime/running_work/running/approval_presence.py:166-182 _append_approval_event ; agent_runtime/chats/sessions/chat_list_moves.py:67-81 _append_chat_event ; (also chat_turn/engine/persona_chat_events.py:57,181 and realm_sync/sidecar.py:54-61, realms/membership/realm_adopt.py:88-100)
- same/different: NEAR. All: lazy-import hermes_time.now/EventLog/Event, `EventLog().append(Event(type=..., task_id=None, run_id=None, persona_id=..., ts=now(), payload=..., session_id=...))`, `except Exception: log/ignore; return False`, `return True`. Differences: persona_id source, session_id/turn_id args, log level/text (warning with fields vs silent), and presence's extra `note_turn_presence_published()` after.
- visible?: no (event rows are identical).
- callers: 13 `EventLog().append(` sites in the fork; none dead.
- keep: one `append_event_quietly(type, payload, *, persona_id=None, session_id=None, turn_id=None, log=None) -> bool` in agent_runtime/store (beside EventLog/store_events.py).
- lines that go: ~30
- already filed?: NEW

#### Correlation-id param validators (3 copies)
- copies: agent_runtime/rpc_methods/chat_send_params.py:157-179 _correlation_id ; agent_runtime/serve/rpc/serve_rpc/params.py:123-159 _correlation_id_param ; agent_runtime/devices/gateway_verbs/refusals.py:~362-385 (the `--correlation` block: strip/empty -> None, normalize_correlation_id, refuse)
- same/different: NEAR. Same four steps (None -> None; non-str -> refuse; `normalize_correlation_id(raw)` None -> refuse) and the same message text ("correlation_id must be a string or omitted"; "...a generated token of at most {CORRELATION_ID_MAX_LEN} characters from [A-Za-z0-9_.:-]"). Differ in the exception: `ChatTurnInvalid("correlation_id_invalid", msg)` vs `ParamRefused(msg, CORRELATION_ID_INVALID_REASON)` vs `refused("invalid_payload", "correlation_id_invalid", "--correlation is ...")` (argv wording).
- visible?: yes only if the unified message differs: the two RPC copies have byte-identical messages and the same reason word (`correlation_id_invalid`), so merging them changes nothing on the wire; the CLI one keeps its own text.
- callers: _correlation_id 3 (chat_send_params 319/359/389), _correlation_id_param 32. None dead.
- keep: serve_rpc `_correlation_id_param` (more callers); chat_send_params can call it and re-raise ParamRefused as ChatTurnInvalid, or both call a store-level `checked_correlation_id(raw) -> str|None` raising `ValueError(msg)` that each wraps. Third copy: store.correlation_ids owner.
- lines that go: ~20
- already filed?: NEW (planned/correlation-id-coverage.md exists but concerns coverage, not this function)

#### DiscussionService.begin vs begin_room
- copies: agent_runtime/discussions/service.py:162-180 begin ; :182-198 begin_room
- same/different: NEAR. Shared: imports, `definition_access(...)`, `with self._lock, self.context.scope(), realm_write_lock(): access.require(...)`, accept check, launcher.bind, runtime.wakeup, announce, `self.runs.get(run_id)`. Differences: `begin` also refuses `runtime_stopping` BEFORE taking any lock/access (begin_room only checks inside the lock); `begin` announces after releasing the lock, `begin_room` announces inside it; run call differs (`runs.begin(... expect_revision, resolve=self.context.resolve, access=access)` vs `runs.begin_room(... resolve=self.context.room_resolver(client_scope), client_scope=...)`).
- visible?: no (the pre-lock check only changes which side raises first).
- callers: both RPC-live.
- keep: both; extract `_admit(workspace_id, client_scope, granted, start)` (lock + bind + wake + announce).
- lines that go: ~10
- already filed?: NEW

#### ServeSocketClient hello family
- copies: agent_runtime/serve/socket/serve_socket/client.py:118-168 hello ; :170-224 device_hello ; :226-256 lane_hello ; :258-289 grant_hello ; :291-354 peer_hello ; :356-412 peer_join_hello ; :457-490 pair_hello
- same/different: NEAR. Each: `nonce = self._challenge_nonce(...)` (or `_challenge`), build `{"op":"hello","client":..., "client_build":..., **id-field, **hello_fields(), "proof": <fn>(...)}`, `self.send(frame)`, `return self.read_frame()`. They differ in the id field name, the proof function, optional attach fields and `_add_peer_assertions`.
- visible?: no (frames are the same as long as key insertion order is kept; the JSON line order is not semantic but keep it).
- callers: hello 11 (peer_join_hello 11, peer_hello 3, grant_hello 2). `lane_hello`: ZERO production callers in this tree (only tests/agent_runtime/{test_phone_listener,peer_calls/test_pair_call,test_reverse_lane}.py; the real caller is the computer-side client outside this repo) and `pair_hello`: ZERO production callers (2 refs = def + docstring). Both are dead-in-fork candidates unless the launcher's client builds depend on them (unsure).
- keep: one `_hello(self, *, expect, nonce_proof, **fields)`; each public hello is 5 lines.
- lines that go: ~25 (shared send/read tail + frame header x7), +30 more if lane_hello/pair_hello are confirmed dead
- already filed?: NEW

#### Store mutators: get -> mutate -> save(emit_event=False) -> emit_store_event
- copies: agent_runtime/store/workspaces.py:152-166 add_agent ; :167-180 remove_agent ; (rename/archive/unarchive 181-225 same shape, 6 `emit_event=False` sites) ; agent_runtime/store/realms.py:121-136 unarchive ; :138-149 bind_server ; (5 `emit_event=False` sites)
- same/different: NEAR. All: `item = self.get(id); <field change>; item = self.save(item, emit_event=False); emit_store_event(self.event_log, "<noun>.updated", {"<noun>_id": item.id, "change": "<x>", ...}, domain="store"); return item`, under `@realm_write_lock()`. Differ in the field mutation, the `change` word and extra payload keys; unarchive returns early (no write/event) when already live.
- visible?: no.
- callers: all live.
- keep: `_amend(self, id, change, mutate, **extra)` in each store (or a shared `_update` in store base).
- lines that go: ~30 (11 mutators x ~3)
- already filed?: NEW

#### serve_process reverse lane `admitter` vs `call_admitter`
- copies: agent_runtime/serve_process/reverse_lanes.py:36-52 open_reverse_lanes.admitter ; :54-72 call_admitter
- same/different: NEAR. Two `ConnectionAdmitter(...)` constructions with 12 identical keyword args; only `authenticator=` differs (`lane_authenticator` vs `call_lane_authenticator`).
- visible?: no.
- callers: both passed to ReverseLanes (line 75). None dead.
- keep: `_admitter(authenticator)` local helper.
- lines that go: ~14
- already filed?: NEW

#### SendWindow.finish/line vs StreamGapReceipt.finish/line (+ `_stop_probe`)
- copies: agent_runtime/observability/send_window_receipt.py:183-202 line, finish ; agent_runtime/observability/stream_gap_receipt.py:334-352 line, finish (also `_stop_probe` 127 / 282)
- same/different: NEAR. `finish` is identical but for the start guard (`self.started_at is None` vs `self.first_event_at is None`); `line` identical but the tag constant (SEND_WINDOW_RECEIPT vs STREAM_GAP_RECEIPT). `receipt_value` is already shared (stream_gap imports it from send_window).
- visible?: no (log line text unchanged).
- callers: both live.
- keep: a small `_Receipt` mixin in send_window_receipt.py with class attrs `TAG` and `_started()`; both classes inherit.
- lines that go: ~24
- already filed?: NEW

#### project_files `_git_root` repeats `_canonical_root`
- copies: agent_runtime/project_files/changes.py:31-42 _git_root ; agent_runtime/project_files/reader.py:53-62 _canonical_root
- same/different: NEAR. `_git_root` is `_canonical_root` (same 9 checks, same refusal codes/text) plus the final `.git` existence check.
- visible?: no.
- callers: _git_root in changes.py (status/diff); _canonical_root reader. None dead.
- keep: reader._canonical_root; `_git_root` = `actual = _canonical_root(root); if not os.path.exists(os.path.join(actual, ".git")): raise ...`.
- lines that go: 9
- already filed?: NEW

#### codex_stream on_stream_start / on_stream_end
- copies: agent_runtime/observability/codex_stream.py:161-173 on_stream_start ; :193-210 on_stream_end
- same/different: NEAR (prelude + epilogue: `now=perf_counter(); key=_key(...); with _LOCK: agent=_AGENTS.get(...); if None return; _CLOSED.pop(key); ...; stream=_take_if_complete(key)`; `if stream is not None: _write_receipt(agent, stream)`). Different field set (started vs ended/status).
- visible?: no.
- keep: `_note(session_id, turn_id, iteration, apply)`.
- lines that go: ~8
- already filed?: NEW (low value)

#### TurnPhaseMarks.count vs set_baseline
- copies: agent_runtime/chat_turn/engine/mission_chat_phases.py:224-245 count ; :247-268 set_baseline
- same/different: NEAR. Same name check (`_KNOWN_COUNTERS`), None check, `int(value)` coercion with except -> return. `count` additionally drops negatives and writes `_counters`; `set_baseline` keeps negatives and writes `_baselines`.
- visible?: no (counter rows only; negative baseline kept is deliberate or accidental: unsure).
- keep: `_coerced_counter(name, value, *, allow_negative)`.
- lines that go: ~8
- already filed?: NEW

#### verify_lane_proof vs verify_dial_proof
- copies: agent_runtime/peer_calls/grants.py:288-307 verify_lane_proof ; :310-330 verify_dial_proof
- same/different: NEAR. Identical id clean/limit check, `presented` str check, `_rows(...).get`, `_grant_row`, `hmac.compare_digest(presented.strip().lower()..., expected)`; differ in the precondition (`nonce and lane_id` vs `nonce and type(port) is int`) and the expected-proof function (`reverse_proof_from_verifier(..., lane_id=, device_id=)` vs `grant_dial_proof_from_verifier(..., port=, computer_id=)`).
- visible?: no.
- keep: `_verify(store_root, computer_id, presented, expected_of)`.
- lines that go: ~12
- already filed?: NEW (note devices' `verify_device_proof`/`verify_peer_proof` ladders ARE filed, see below)

#### AgentCreateReservation `mark_*` writers
- copies: agent_runtime/agents/create/agent_create_reservations.py:108-121 mark_instance_minted ; :123-157 mark_placed ; :159-172 mark_done ; :174-182 mark_rolled_back ; :184-202 mark_rollback_failed
- same/different: NEAR. Each is `self.record = replace(self.record, state=..., <fields>, updated_at=_timestamp()); _write(self.record); return self.record` (also `journal` at :100). Differ only in state constant and which fields are set (`dict(result)`, `list(skills)`, `str(rollback_error)[:400]`).
- visible?: no (same record file).
- keep: `_advance(self, **changes)`; each mark_* is 2 lines.
- lines that go: ~12
- already filed?: NEW

#### realm / workspace CLI verb wrappers
- copies: hermes_cli/harness_parts/realm_commands.py:119-129 _cmd_realm_archive ; :132-142 _cmd_realm_unarchive ; :208-216 _emit_realm_remote ; :219-232 _cmd_realm_sync_history ; :235-243 _cmd_realm_sync_pull ; :246-256 _cmd_realm_sync_publish ; :181-192 _cmd_realm_sync_status ; hermes_cli/harness_parts/workspace_commands.py:212-220 _cmd_workspace_remove_agent ; :235-243 _cmd_workspace_archive
- same/different: archive/unarchive EXACT but for the verb (archive_realm vs unarchive_realm). `_cmd_realm_sync_history` repeats `_emit_realm_remote`'s try/except NotFound/RealmSyncError + `emit_envelope(attach_root_observability(data))` verbatim (it could call `_emit_realm_remote(args, lambda: realm_sync_history(...))`). pull/publish identical but publish adds `require_yes` and calls publish; status = same minus attach_root_observability. workspace remove_agent/archive differ only in the mutation and `full=True`.
- visible?: no (same envelopes, same exit codes).
- callers: all argparse-registered. None dead.
- keep: `_emit_realm_remote` extended (flag `observability=True`), plus `_realm_archive_cmd(args, fn)`, `_sync_cmd(args, fn, yes=False)`, `_workspace_mutation(args, fn, full)`.
- lines that go: ~30 (archive pair 9, history 8, pull/publish 8, workspace 5)
- already filed?: NEW

#### Two RPC hangups
- copies: agent_runtime/rpc_methods/reverse_lane.py:144-153 _runtime_gateway_reverse_hangup ; :487-496 _runtime_gateway_call_hangup
- same/different: NEAR; param key (`computer_install_id` vs `install_id`) and the lanes object (`lanes.hangup` vs `lanes.calls.hangup`).
- visible?: no.
- keep: `_hangup_reply(rid, params, context, key, call)`.
- lines that go: ~7
- already filed?: NEW

#### persona summary: `_chat_lane_tool_options` is inlined again in `persona_instance_tool_detail`
- copies: agent_runtime/agents/identity/persona_assignments/summary.py:65-83 _chat_lane_tool_options ; :342-387 persona_instance_tool_detail (lines ~365-378 repeat the `permission_options_for_chat(...)` + lazy `apply_chat_lane_tool_scope(...)` body)
- same/different: EXACT block (same 6 kwargs, same apply call).
- visible?: no.
- callers: _chat_lane_tool_options used once (summary.py:197). 
- keep: `_chat_lane_tool_options`; detail calls it.
- lines that go: ~13
- already filed?: NEW

#### retire placement-fault outcome
- copies: agent_runtime/agents/create/agent_retire.py:184-223 _sweep_live_placements (except arm 209-223) ; agent_runtime/agents/identity/persona_assignments/retire_office.py:73-86 _projection_fault
- same/different: NEAR. Both build `{"archived": 0, "failed": 1, "archived_actor_keys": [], "failures": [{"actor_key": None, "workspace_id": <None | instance.workspace_id>, "error": f"{type(exc).__name__}: {exc}"}]}`. Only workspace_id differs (None vs instance.workspace_id).
- visible?: yes, slightly: the replay-path failure row carries `workspace_id: null` where the fresh-path row names the workspace (an Eternia client reading `office_archive_failures[].workspace_id`). Passing the instance's workspace id on the replay path would make it consistent (a tiny wire change).
- callers: 1 each. None dead.
- keep: retire_office._projection_fault (lower layer).
- lines that go: ~13
- already filed?: NEW

#### `sprite_payload` restates `spec_to_dict`
- copies: agent_runtime/agents/characters/charsheet/draft/installed.py:~104-130 sprite_payload (frameW/frameH/states/directions) ; agent_runtime/agents/characters/charsheet/draft/layout.py:142-161 spec_to_dict
- same/different: NEAR. Both emit `states` (name, frames, bool(directional)), the scheme triple (order/authored/mirrored; sprite_payload names it `directions`), `frameW`, `frameH`. sprite_payload also needs its key order unchanged (docstring insists).
- visible?: no if key order is preserved.
- callers: spec_to_dict 14 refs.
- keep: spec_to_dict; sprite_payload reads `d = spec_to_dict(spec)` and slots `d["states"]`, `d["scheme"]` into the same positions.
- lines that go: ~11
- already filed?: NEW

#### ISO stamp -> epoch/datetime parsers (stamp_epoch x2, ledger_time) beside vocabulary.clock.parse_iso_utc
- copies: agent_runtime/running_work/running/stop_restart.py:25-46 _stamp_epoch ; agent_runtime/workspaces/slots/workspace_slots.py:88-98 stamp_epoch ; agent_runtime/store/ledgers.py:125-150 ledger_time ; owner: agent_runtime/vocabulary/clock.py:139-159 parse_iso_utc (docstring even says ledger_time folds onto it) ; (similar looser copies observability/health.py:~465 _coerce_datetime, agents/identity/persona_instance_prune_rules.py:~140 _as_datetime)
- same/different: stamp_epoch (workspace_slots) == `parse_iso_utc(text).timestamp()` with None handling (strip, `Z`->+00:00, naive=UTC): EXACT. _stamp_epoch (stop_restart) same but takes a str and does not strip (a leading/trailing space returns None there): NEAR. ledger_time == parse_iso_utc (datetime passes through, naive -> UTC, Z accepted, blank -> None): EXACT.
- visible?: no (the `_stamp_epoch` strip edge only matters for a space-padded `--issued-at`; stale_revision compare).
- callers: stamp_epoch ~12 sites (workspace slots, realm_families/workspace_slots_sync.py), _stamp_epoch 2, ledger_time 7. None dead.
- keep: vocabulary.clock.parse_iso_utc; add `iso_epoch(value) -> float|None` there; delete the three bodies.
- lines that go: ~24 (stamp_epoch 11 + _stamp_epoch 22 - 3 + ledger_time ~14, rounded down)
- already filed?: NEW

#### operator_files vs operator_images `resolve_refs`
- copies: agent_runtime/chat_turn/engine/operator_files.py:190-205 resolve_refs ; operator_images.py:149-162 resolve_refs
- same/different: NEAR. Both `for ref in refs or (): match = _REF_RE.match(str(ref or "")); if no match -> Invalid(REASON, f"{noun} reference {str(ref)[:80]!r} is malformed")`, path = dir / f"{g1}{g2}", missing -> "{noun} {g1[:12]} is not stored on this install", append, then a count cap. Files additionally check the extension table and read a sidecar, and use a separate oversize reason.
- visible?: yes in text only: refusal messages differ by noun ("file"/"image") and reason constants.
- keep: one parameterised resolver in a shared `operator_attachments.py` taking (noun, regex, dir_fn, extra_check, cap, reasons).
- lines that go: ~10
- already filed?: NEW

#### `write_paths` of a write_file/patch call
- copies: agent_runtime/install_roots/namespace_config_guard.py:148-162 write_paths ; agent_runtime/chat_tools/generated_tree_teach.py:137-152 _write_paths
- same/different: NEAR. Both call upstream `patch_shape`/`parse_v4a_patch` and return the V4A headers (file_path, new_path). Differences: the guard always includes `args["path"]` plus V4A headers when shape is V4A and filters to non-blank strings; the teach version returns `[]` when the V4A body fails to parse (guard still returns args["path"]) and returns unfiltered values (may contain None). (Upstream tools/builtin/files/tool.py has the private `_collect_v4a_header_paths` at :1080, not public, so no upstream call.)
- visible?: only in which write is judged for those two hooks (a V4A body that does not parse).
- callers: write_paths 3 refs (guard), _write_paths 2. None dead.
- keep: namespace_config_guard.write_paths (stricter, filters); teach calls it.
- lines that go: ~14
- already filed?: NEW

#### `host_path` of a file tool path
- copies: agent_runtime/lens/undo.py:68-78 host_path ; agent_runtime/install_roots/namespace_config_guard.py:165-174 _host_path
- same/different: NEAR. Both `file_tool_path_for_task(raw, task_id or "default")` and `isinstance(path, Path) or None`; the guard also falls back to `Path(abspath(expanduser(...)))` when that raises OSError/ValueError and takes a plain str; lens also pulls `arguments["path"]`.
- visible?: no.
- keep: lens.undo.host_path with the guard's fallback optional, or the guard's. Tiny.
- lines that go: ~6
- already filed?: NEW (low value)

#### `require_publish_right` (skills vs slots)
- copies: agent_runtime/skills/workspace.py:71-88 _require_publish_right ; agent_runtime/workspaces/slots/workspace_slots.py:397-415 require_publish_right
- same/different: NEAR. Both: workspace with no realm -> return; `RealmStore().get(realm)`; `may_publish(realm, credential)`; map RealmSyncError. Skills also separates `NotFound -> REALM_NOT_FOUND` and uses its own refusal type/text; slots re-fetches the workspace by id and maps to `SlotRefused(REASON_REALM_PUBLISH_DENIED, exc.code)`.
- visible?: yes (reason codes differ: `publish_right_required`/`realm_not_found` vs `realm_publish_denied`); each lane's reasons are wire codes, so keep the mapping per caller.
- keep: realm_kit gets `check_workspace_publish_right(workspace, credential)` raising the underlying NotFound/RealmSyncError; both map.
- lines that go: ~8
- already filed?: NEW (low)

#### `_rejected` result dicts
- copies: agent_runtime/chat_turn/engine/mission_chat_steer.py:391-401 _rejected ; agent_runtime/chat_turn/engine/turn_pipeline/chat_turn_target.py:78-88 _rejected
- same/different: NEAR. `{"ok": False, "capability_id": X, "execution_state": "rejected"/ExecutionState.REJECTED, "error_kind", "error", ...}`; steer adds session ids and `next_expected`; target takes **fields.
- visible?: no for the fold if constants equal (ExecutionState.REJECTED value is "rejected": unsure).
- keep: leave; wire shaper idiom with different capability ids.
- lines that go: ~6 (only if folded)
- already filed?: NEW (skip recommended)

#### ALREADY filed
- `stripped_str`/`optional_str`: big-features-one-job-read-2026-12-20.md:309.
- `verify_device_proof` (devices.py:64-130) and `verify_peer_proof` (trust_store.py:106-175) vs `serve_gateway_credentials._verify_*_proof`: ALREADY big-features-one-job-read-2026-12-20.md:254 and runtime-queue row `RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER`.
- long_tool_calls vs mcp_job_wake rows (`_wake_event`, `note_wake_settled`, `_running_row`, `_finish_row_locked`): ALREADY state-machine-sweep-2026-12-20.md:190 (L1+L2, "~300 lines, listed").
- charsheet `_support.write_json_atomic` / `write_bytes_atomic` and `revisions.py` writers: ALREADY big-features-one-job-read-2026-12-20.md:129-130.

#### NOT-DUP (opened, one line each)
- journal.py:113-188 transition_mission_chat_turn vs :264-309 stop_mission_chat_turn: different state rules; shared part is two `safe_assignment_text` lines and the `_mutate_session` call.
- terminal_envelope/receipts.py:132-203 record_envelope_decision vs :206-265 record_legacy_block: different rows; share only the 3-line root resolution.
- chat_history_writes._mirror_persona_chat_message vs chat_live_log mirrored_persona_chat_append: a swallow-all forwarder vs a contextmanager; `_mirror...` only wraps `record_chat_message` in try/except (check if that function already never raises: unsure, would make the wrapper redundant, 12 lines).
- history.py persona_chat_history_page vs _search: 3-line `attach_root_observability(..., chat_scope=...)` idiom, ignore.
- rpc_methods/chat.py _runtime_chat_message vs _runtime_chat_steer: 3-line shims differing in verb constant; idiom.
- machine.add_gateway vs scope.add_realm: argparse registration idiom.
- board_content_hash vs office_content_hash: board's is a 1-line forwarder to `sync_content_hash`, office adds the actor_kind case (13 callers use board's name; optional repoint, ~7 lines).
- PersonaScanRefusal.for_scan vs OfficeSyncRefusal.for_scan: two 3-line mints on different record shapes; skip.
- lane `_install_...`: n/a.
- H: narrow_windows_acl (file_io.py:81-108 forwarder to file_io_windows.py:122-152), run_route_command (route_command.py vs routes.py forwarder), `_mcp_client_enabled` (registration.py vs mcp/environment.py forwarder), prune_revoked_devices (boot_records wrapper over devices'), `_office_actor_row` (CLI re-key of office_actor_row), time_provider_dispatch (plugin shim over observability), requeue_dead_turn_steers / run_owed_rekeys / `_run_pass` / `_process_started` wrappers: deliberate lazy-import / optional-module forwarders, not copies.
- H: store_lock (serve_gateway_auth/store.py:158-177 is a 3-line wrapper that fixes the lock path over file_io.store_lock), `_validate_scope` x3 (three different 3-field equality guards, idiom), `_transaction` (sqlite) vs `transaction` (file journal), local_llama `host_path` (a path validator), `_elapsed_ms` x2 (mission_chat_turn_context.py:119-128 and profile_runner/status.py:27-28 differ in clock and both sit beside vocabulary/clock.py:35 `elapsed_ms`; ~30 `int((now - start) * 1000)` idiom sites; idiom, ignore), resolve_conflict board/adopt.py:186-240 vs office/conflicts.py:164-256 (shared skeleton ~25 lines: parse take, locate, sidecar, take-local/take-remote, archive sidecar, emit; office adds review_version, dry_run, settle, notify; a fold is a design change, "unsure", ALREADY adjacent: end-state-breakup-plan row 90 only moves the RPC door).
- H skipped as obvious homonyms (one line): register, declare_contracts, manifest, handshake, run_turn, after_turn, turn_args, snapshot, evaluate, announce, readiness, format_report, evidence, reset_for_tests, decision, authorize, live_turn, history_page, open_chat, pull_request, dial_peer, classify_command, read_file, transaction, tree_entries, default_board, workspace_row, safe_text, bounded_text, new_task_slug, task_defects, retire_hold, read_binding, holder_of, identity, runtime_health, equivalence_evidence, expire_proposals, stand_in_modules (covered in the phone finding), mcp/__getattr__ (covered in lazy-door finding; add `hermes_cli/fork_install/__init__.py:153-165 __getattr__` to that finding, ~+6 lines).

### SUMMARY
1. NEW findings: 49 (20 in Part 1 incl. the dead `installed_switched_off` forwarder, plus 28 in Part 2, plus 1 docstring-only group). ALREADY: 4 (stripped_str/optional_str, verify_*_proof, long_tool_calls/mcp_job_wake rows, charsheet atomic writers); NOT-DUP/skipped: ~12.
2. Total lines that go (code, NEW only): about 800, plus about 100 duplicated docstring lines (agent create/retire RPC docs).
3. Top five by lines: (a) PullSummary dataclasses (FlowGraph/PersonaInstance onto DocumentPullSummary) ~44; (b) 12+ identical `Refused(reason, message)` exception classes ~36; (c) projection document readers flow_graph/persona_instance ~34; (d) atomic secure writers gateway_tls/file_io ~34; (e) ties at ~30: change-listener fan-out x3, phone stand-in `ensure_*`, store save+emit mutators, best-effort EventLog append (5 copies), realm/workspace CLI wrappers, reverse grant/reoffer RPC.
4. Biggest "free" wins (zero behaviour change, exact bodies): `stripped_str`=`optional_str` (12), `_chat_lane_tool_options` inline copy (13), `_git_root` vs `_canonical_root` (9), `ledger_time`/`stamp_epoch` vs `parse_iso_utc` (24), 4 hand-rolled `__getattr__` onto `lazy_door` (~18), dead `bundled_toolsets.installed_switched_off` (6).
5. Possibly dead in this tree: `ServeSocketClient.lane_hello` and `.pair_hello` (test-only callers), `bundled_toolsets.installed_switched_off` (no callers).
6. Wire-visible folds (need owner's say): `_sweep_live_placements` workspace_id null vs set; resolve_refs messages; `require_publish_right` reason codes (keep per-caller mapping).


# Appendix B. Fork code repeating a public upstream function

Helper output, unedited. Headings below are the helper's own.

## 2 - Fork code that repeats a PUBLIC upstream function (fork-side reuse only)

Tree a hermes-agent checkout (read-only). Upstream = tests/fixtures/upstream_manifest.txt. "upstream private" = name starts with underscore (or is a private-by-structure inner function): reuse is weak and only possible through the fork's `agent_runtime/upstream_doors/` seam, so those are listed in the "weak / private" section and NOT counted as findings.

Fork scope scanned: 1756 .py files under agent_runtime/**, hermes_cli/harness_parts/**, hermes_cli/fork_install/**, plugins/eternia-*, minus anything in the manifest.

"already filed?": I grepped the docs/planned/*-2026-12-20.md files and the two queue files for the function and file names of every block below. I found no cut/fold/delete row for any of them, so every block is NEW. The only existing mention is the fork's own comment in `serde.py` / `install_identity.py` that defends the fork LF writer (see block 1).

====================================================================
### A. REAL FINDINGS (fork repeats a PUBLIC upstream function)
====================================================================

#### 1. Atomic text/bytes write (temp + replace) - fork serde writers
- copies: agent_runtime/vocabulary/serde.py:395-411 write_json_atomic ; agent_runtime/vocabulary/serde.py:414-441 write_text_atomic ; STAYS: utils/files.py:469 atomic_write_text / :485 atomic_write_bytes / :511 atomic_json_write (re-exported by `utils`)
- same/different: NEAR. Fork: `NamedTemporaryFile("w", newline="")` in the destination dir, no fsync, no mode/owner preservation, `path.parent.mkdir(parents=True)`, unlink on BaseException. Upstream `_atomic_write`: mkstemp beside the target, fsync, fchmod, symlink-preserving replace, Windows contended-rename retry, `mkdir_under_hermes_home` (refuses to resurrect a deleted profile), mode and owner kept. The one reason the fork gives for not calling upstream (docstring serde.py:402-408, install_identity.py:361-366) is "upstream's atomic_json_write opens text mode so Windows writes CRLF". That reason does not apply to `atomic_write_bytes(path, text.encode("utf-8"))`: upstream writes binary there with no translation, so LF is kept. Only `write_json_atomic`'s JSON shaping (`ensure_ascii=False, default=str, indent=2` + "\n") needs to stay as a 1-line wrapper that builds the bytes.
- visible?: no. The bytes on disk are identical (LF). Extra effects with upstream: fsync, existing mode kept, 0600 if the caller asks, and a write into a deleted profile home now fails instead of re-creating the directory (only profile-home paths).
- callers: write_json_atomic 49 fork call sites; write_text_atomic 9 (anchor_config, work_store/writer, ...). utils.atomic_json_write is already used 79 times in the fork, atomic_write_bytes 13: the fork already has both styles side by side.
- keep: upstream `atomic_write_bytes`. Fork `write_json_atomic` / `write_text_atomic` shrink to a `text.encode()` + 1 call (about 6 lines kept for the JSON shaping).
- lines that go: ~28 (write_text_atomic body 414-441 and the tempfile plumbing in write_json_atomic's docstring/rationale)
- already filed?: NEW (serde.py explicitly defends keeping it; the defence is wrong for bytes mode)
- caveat: serde.py is `__layer__ = "models"` and shared across layers; check the layer gate lets it import `utils.files` (utils is already imported by fork code in 79 places, so it should).

#### 2. Atomic JSON/bytes write - charsheet private writers
- copies: agent_runtime/agents/characters/charsheet/_support.py:38-52 write_json_atomic ; :55-67 write_bytes_atomic ; agent_runtime/agents/characters/charsheet/revisions.py:293-314 _write_state (inline mkstemp/fsync/replace of a JSON dict) ; revisions.py:316-330 _copy_into (inline mkstemp/fsync/replace of a file copy) ; STAYS: utils/files.py:511 atomic_json_write(path, data, indent=2, sort_keys=True) and :485 atomic_write_bytes
- same/different: NEAR. Fork: mkstemp in target dir, `json.dump(indent=2, sort_keys=True)` + trailing "\n", fsync, os.replace, unlink on BaseException. Upstream does the same and more (mode, symlink, retry, mkdir via hermes home). Differences: (a) upstream does not add a trailing newline: `_dump_json` writes `json.dumps(...)` only (utils/files.py:503); (b) text mode, so CRLF on Windows (these are charsheet draft files; fork readers `json.loads` them so CRLF is harmless); (c) `sort_keys` goes through `**dump_kwargs`; (d) fork `_copy_into` streams a file with `shutil.copyfileobj` (no upstream equivalent; stays, or becomes `atomic_write_bytes(dest, source.read_bytes())` since sheets are small, see directions.py:35 which already does exactly that).
- visible?: no for (b); the missing trailing newline (a) changes the bytes of the draft JSON files (a diff-only change, readers unaffected). If byte-stability matters, keep a 2-line wrapper that appends "\n" via `atomic_write_text`.
- callers: charsheet write_json_atomic 8 (compose, draft, recolour); write_bytes_atomic 3-4 (directions.py:35, compose.py:170, recolour.py:83); revisions private copies 2.
- keep: upstream.
- lines that go: ~50 (_support.py 38-67 = 30; revisions.py 293-330 minus 2 one-liners = ~20)
- already filed?: NEW

#### 3. Hand-rolled "write tmp, os.replace" for small records (no fsync)
- copies (all fork): agent_runtime/chats/sessions/conversations/process_index.py:98-106 (record_child body) ; agent_runtime/chats/sessions/persona_chat_continuity/lease.py:152-154 (_write_owner) ; agent_runtime/install_roots/claude_code_release.py:69-77 _keep_release ; agent_runtime/install_roots/machine_roots.py:318-320 ; agent_runtime/install_roots/boot_code_identity.py:59-61 ; agent_runtime/install_roots/namespace_manifest.py:90-94 write_manifest and :172-176 _backfill_origin ; agent_runtime/install_roots/namespace_seed/superseded.py:56-58 ; agent_runtime/running_work/running/builds/history.py:66-67 ; agent_runtime/chats/history/checkpoint_reviewed_restore.py:413-421 (with fsync) ; agent_runtime/providers/picker_policy.py:128-137 ; agent_runtime/lens/undo.py:147-155 ; agent_runtime/project_files/writer.py:100-112 _put_file_whole ; STAYS: utils/files.py atomic_write_text / atomic_json_write
- same/different: NEAR. Each is "temp file next to target, write, os.replace". Differences: fixed suffix names (`.tmp`, `.json.tmp`, `.carry.tmp`) so two writers racing in one dir share a temp name (process_index and lease use pid/thread ids or a fixed name; only process_index is per-writer unique); no fsync (all except checkpoint_reviewed_restore); no cleanup on failure in most (claude_code_release, machine_roots, boot_code_identity, superseded, history leave a `.tmp` behind on error); `project_files/writer._put_file_whole` keeps the existing mode (upstream `atomic_write_bytes(mode=None)` does the same: keeps the existing mode).
- visible?: no (same final bytes). Behavioural gain only: crash safety and no stranded temp files.
- callers: 12 independent sites, each a single call path (writer functions above).
- keep: upstream `atomic_write_text` / `atomic_json_write` / `atomic_write_bytes`.
- lines that go: ~55 (each 3-6 lines becomes 1 call; project_files/writer 20 lines becomes 1)
- already filed?: NEW
- note: gateway_tls.py:427-461 and serve_auth.py:203-219 are secret-file writers with deliberate 0600 + Windows ACL narrowing (`_prepare_windows_replace`, `_narrow_windows_acl`); upstream `atomic_write_bytes(mode=0o600)` covers the mode but not the ACL narrowing, so they are "unsure" and left out of the line count.

#### 4. "Is path inside folder" (resolved) - inline copies of utils.path_containment.is_within
- copies: agent_runtime/workspaces/slots/workspace_slot_repo_recipe.py:220-225 _resolves_inside ; hermes_cli/fork_install/kept_launcher_refresh.py:76-81 _is_within ; agent_runtime/agents/profiles/profile_avatar.py:126 and :156 (`x.resolve().is_relative_to(root)`) ; agent_runtime/realm_sync/holds.py:104 ; agent_runtime/skills/review_gate.py:61 ; agent_runtime/skills/view_result.py:76 ; STAYS: utils/path_containment.py:7-29 is_within(path, root, resolve=True)
- same/different: NEAR. Copies: `path.resolve().is_relative_to(folder.resolve())` caught on (OSError, ValueError[, RuntimeError]). Upstream `is_within(..., resolve=True)` is the same test, plus: empty path or root returns False, TypeError returns False, and it rejects `..` in the relative part (cannot fire after resolve). The two named wrappers swallow the same exceptions. The inline ones (`profile_avatar`, `holds`, `review_gate`, `view_result`) do not catch OSError at all, so `is_within` would turn a raise into False (stricter, safer).
- visible?: no (path guard results are internal).
- callers: _resolves_inside 2 ; _is_within 1 (kept_launcher_refresh:61) ; inline sites 5. The fork already calls `is_within` in game_watch.py:243, builds/registry.py:320, workspace_slot_clone_home.py:151.
- keep: upstream `is_within`.
- lines that go: ~14 (two 6-line wrapper functions removed, inline sites keep one line each)
- already filed?: NEW

#### 5. Process creation time (psutil, fall back to None)
- copies: agent_runtime/vocabulary/parent_watch.py:68-75 process_create_time ; agent_runtime/launcher_supervision/game_watch.py:199-205 ProcessProbe.create_time ; STAYS: hermes_cli/update_lock.py:252-267 process_create_time(pid=None) (public name)
- same/different: NEAR. Fork bodies are `try: import psutil; return float(psutil.Process(pid).create_time()) except Exception: return None` (identical to each other, and to `hermes_cli/active_sessions.py:413-420 _process_start_time`, which is upstream private). Upstream public: same psutil call, but when psutil is not importable it falls back to a stdlib probe of the same clock (`_stdlib_create_time`) instead of None, and defaults `pid` to this process. Fork returns None where upstream still answers.
- visible?: only when psutil is absent: fork says "unknown" (None), upstream answers. The fork already imports psutil elsewhere without a guard (process_evidence.py:70-143, native_peer.py:136), so psutil is a hard dependency in practice.
- callers: parent_watch.process_create_time 1 (watchdog.py:207); ProcessProbe.create_time 1 (game_watch.py:299). Both live.
- keep: upstream `update_lock.process_create_time`. Check import weight: `hermes_cli/update_lock.py` is a heavy-ish module (windows ctypes helpers); `vocabulary` is `__layer__ = "models"`, so this likely needs a lazy import inside the function, as the fork already does for `hermes_constants`.
- lines that go: ~16 (both bodies; keep 1-line call)
- already filed?: NEW

#### 6. Env-flag truthiness ("1/true/yes/on") re-spelled
- copies: agent_runtime/store/events.py:98-104 _strict_event_contracts ; hermes_cli/fork_install/default_extras.py:39-42 _lazy_installs_disabled_by_environment ; agent_runtime/chats/sessions/chat_session_policy.py:44-50 ambient_chat_reads_allowed (`_TRUTHY = {"1","true","yes","on","allow"}`) ; STAYS: utils/env.py:20 env_var_enabled(name) / :11 is_truthy_value ; utils/booleans.py:11-33 parse_bool_token / parse_bool
- same/different: NEAR. (a) events.py: exactly `os.environ.get(NAME,"").strip().lower() in {"1","true","yes","on"}` = `env_var_enabled(NAME)`: EXACT. (b) default_extras: set is `("1","true","yes")`, no "on", so `HERMES_DISABLE_LAZY_INSTALLS=on` is NOT disabled in the fork but WOULD be with upstream. (c) chat_session_policy accepts the extra word "allow" and reads a caller-supplied mapping `env` (not only os.environ): upstream `is_truthy_value(source.get(NAME))` handles the mapping, but "allow" is a fork-only truthy token and has to stay as a tiny extra check (or the doc should say "1/true/yes/on").
- visible?: (b) yes in one corner: `on` newly disables lazy installs. (c) no if "allow" is kept.
- callers: _strict_event_contracts 1 ; _lazy_installs_disabled_by_environment 1 ; ambient_chat_reads_allowed 2.
- keep: upstream `env_var_enabled` / `is_truthy_value` (fork already uses them in distribution_switch.py:28 and plugins_declared_cli.py:74-152).
- lines that go: ~8 (events.py wrapper body 1 line, default_extras 3, chat_session_policy `_TRUTHY` and expression ~3)
- already filed?: NEW
- related tri-state: agent_runtime/running_work/dispatch/dispatch_session_policy.py:90-122 coerce_optional_flag with `_TRUE_TOKENS/_FALSE_TOKENS` (adds "y"/"n", returns None for unknown). Upstream `parse_bool_token` (utils/booleans.py:11) returns True/False/None for "1 true yes on / 0 false no off". Difference: "y" and "n" are not recognised upstream; bool/int/float handling is the fork's own. NEAR, partial: the string branch (lines 111-120, ~10 lines) can call `parse_bool_token` if "y"/"n" support can be dropped. visible?: yes, an agent tool arg `new_session="y"` would change from True to unset. Mark "unsure"; ~10 lines.

#### 7. Config.yaml read: mtime-cached YAML read
- copies: agent_runtime/vocabulary/file_memo.py:115-121 cached_yaml_file + :55-73 _stamp/_racy/RACY_STAMP_NS (the stamp-and-racy-window logic) ; STAYS: utils/files.py:968-983 load_yaml_file_readonly, :30 file_signature, :48 mtime_is_racy, :83 file_cache_version
- same/different: NEAR. Both cache a parsed YAML file keyed by a stat signature and skip caching when the stamp is "racy" (same-tick rewrite). Differences: fork key adds `st_dev` and the path; fork racy window = 100 ms (RACY_STAMP_NS=100_000_000) vs upstream 2 s (RACY_MTIME_WINDOW_NS); upstream appends a content digest while racy (so a racy file is still cached correctly), the fork instead refuses to cache; fork returns `default` on missing/parse error, upstream raises (FileNotFoundError / parse error) and does not cache errors; fork has a pluggable cross-process `disk` tier and a bounded dict (4096) that upstream lacks; fork also memoises SHA-256 files (`cached_file_sha256`) which has no upstream twin.
- visible?: no (cache internals), except the error-swallow policy (callers rely on `default`).
- callers: cached_yaml_file 27 external call sites; cached_by_mtime 8; cached_file_sha256 4. Upstream `load_yaml_file_readonly` is used once in the fork (providers/credentials.py:44), `file_signature` once (chat_lane_tool_form.py:116).
- keep: unsure. Cheapest fold: make `_stamp` = `file_cache_version(path)` (drops `_racy`, RACY_STAMP_NS, `_stamp`, `_now_ns`, about 20 lines) and let `cached_yaml_file` keep only the try/except-to-default around `load_yaml_file_readonly` (drops the second cache). The disk-tier/`cached_by_mtime` generic loader stays because upstream has no generic equivalent. Treat as owner decision: "slightly different code should get folded" applies to the stamp/racy part clearly.
- lines that go: ~30 (stamp+racy 20, cached_yaml_file loader 8, constants 2); more if the generic memo is dropped later.
- already filed?: NEW

#### 8. Profile name from a home directory ("parent is `profiles`")
- copies: agent_runtime/install_roots/profile_identity.py:33-34 (`home.parent.name == "profiles" and home.name` -> `normalize_profile_name(home.name)`) ; agent_runtime/messaging/upstream_gateway/gateway_home_receipt.py:112-123 profile_name_of ; hermes_cli/fork_install/desktop_secure_store.py:103-104 _profile_name ; agent_runtime/skills/publishability.py:291-297 profile_label_for_skills_root ; hermes_cli/fork_install/gateway_windows_launcher.py:50 ; STAYS: hermes_constants.py:421-446 profile_name_for_home(path) (public; returns "default" for the default root, the name for `<root>/profiles/<name>`, None otherwise)
- same/different: NEAR. Copies test only `path.parent.name == "profiles"` and take `path.name`. Upstream also: handles `..` spellings, `resolve(strict=False)`, requires the name not to start with ".", returns "default" for the root, and `named_profile_home` also checks the `profiles` parent really is a Hermes root (but its final clause at hermes_constants.py:442-444 drops that check, so for a stored `<x>/profiles/<name>` shape it answers the same). Return shape differs per copy: `profile_name_of` gives None for non-profile, `_profile_name`/`profile_label_for_skills_root` give "default", `gateway_windows_launcher` only wants a bool.
- visible?: only for names starting with "." (upstream says not a profile) and for a path spelled through `..`. No wire effect.
- callers: profile_name_of 2 ; _profile_name 1 (desktop_secure_store:132) ; profile_label_for_skills_root 2 ; profile_identity 1. Fork code already uses `profile_name_for_home` in agents/subagents/settings.py:92 and chats/sessions/conversations/in_process_peer.py:165.
- keep: upstream `profile_name_for_home` (`or "default"` / `is not None` at each call site).
- lines that go: ~22 (profile_name_of 12, _profile_name 2, profile_label_for_skills_root ~9, plus call-site shortening)
- already filed?: NEW

#### 9. Hermes root from a home ("<root>/profiles/<p> -> <root>")
- copies: agent_runtime/install_roots/namespace_config_guard.py:66-67 _root_of ; agent_runtime/install_roots/profile_home.py:282 (inline in shared-characters resolver) ; agent_runtime/install_roots/runtime_resolution.py:193-209 _default_hermes_root ; STAYS: hermes_constants.py:360 get_default_hermes_root(home=...)
- same/different: NEAR. `_root_of` and the profile_home.py line: `home.parent.parent if home.parent.name == "profiles" else home`. Upstream additionally maps any home under the platform default to the platform default root, memoises, and expands `~`. `runtime_resolution._default_hermes_root` is a deliberate stdlib-only copy that takes an explicit `env` mapping (its docstring and the "S54" comment say it runs below the install code); upstream `get_default_hermes_root(home=...)` only reads `os.environ` when `home` is None, so passing `home=env.get("HERMES_HOME")` covers it, but whether `hermes_constants` may be imported at that depth is the owner's call.
- visible?: no.
- callers: _root_of 5 ; profile_home inline 1 ; _default_hermes_root 3.
- keep: upstream `get_default_hermes_root(home=home)`.
- lines that go: ~6 for the first two; runtime_resolution ~15 only if the layering allows (mark unsure).
- already filed?: NEW

#### 10. TLS verify resolution for a provider base URL
- copies: agent_runtime/providers/pool_verify.py:28-37 turn_pool_verify ; STAYS-as-source: agent/auxiliary_client.py:164-174 _resolve_aux_verify (upstream PRIVATE) ; the public pieces both use: hermes_cli/config.py get_custom_provider_tls_settings + load_config_readonly, agent/ssl_verify.py resolve_httpx_verify
- same/different: EXACT (structurally identical, line for line; only the comment differs).
- visible?: no.
- callers: turn_pool_verify 8 (live).
- keep: there is no public upstream function; `_resolve_aux_verify` is private, so reuse would go through a door in `agent_runtime/upstream_doors/`. Weak. Listed here because the machine flagged it EXACT; the fork copy is itself the only fork spelling and is called 8 times. "upstream private".
- lines that go: 0 (unless the owner adds a door; then 10)
- already filed?: NEW

#### 11. Scrubbing text through upstream `agent.redact` - fork wrappers
- copies: agent_runtime/chat_tools/long_tool_calls.py:335-342 _bounded_redacted ; agent_runtime/chat_tools/mcp_job_wake.py:341-347 _redacted_tail ; STAYS: agent/redact.py:1483 redact_sensitive_text (public)
- same/different: these are NOT re-implementations: both call upstream `redact_sensitive_text` and fail open on error (`except Exception: return text`), which contradicts the fork's own rule "fail CLOSED" in chat_turn_settles._scrubbed (chat_turn_settles.py:330-340). Same 5-line `try: from agent.redact import ...; return redact_sensitive_text(x) except Exception: return x` block twice. Not a duplicate of upstream, a fork-internal pair; reported for the owner as a look-alike.
- keep: n/a. NOT-DUP of upstream. (fork-internal pair belongs to the fork-internal sweep.)
- lines that go: 0

====================================================================
### B. WEAK / "upstream private" / look-alikes (not counted)
====================================================================
All D2/D lines were opened. Each is NOT-DUP, idiom, or reuse of an upstream PRIVATE name.

ContextVar scope managers (the 15+ `token = VAR.set(x); try: yield; finally: VAR.reset(token)` bodies)
- NOT-DUP of upstream: agent/interrupt_scope.py:61 bind_interrupt_scope, agent/image_token_cost.py:84 image_cost_context, CompressionClock.bind, agent/background_review.py:53 turn_waits_for_background_work, agent/subagents/config.py:142 gateway_delegation_inline_scope each bind a DIFFERENT ContextVar; no upstream generic helper exists (grepped agent/, utils/, hermes_constants). Fork has 53 files with `.reset(token)` (58 sites): a fork-internal generic `bound(var, value)` is a fork-internal fold, not upstream reuse, so out of this file. D2 members: instance_write_spans.listening 32-42, terminal_envelope/records.terminal_envelope_scope 68-73, turn_attendance.attended_turn 52-59, recovery_history.serving_worker 49-56, conversation_owner.chat_principal_scope 111-116, plugin_llm... no; discussions/app_functions.requesting_launcher 21-26, config_read_scope.readonly_config_scope 66-71, mcp/admission/resident.run_call_budget_scope 41-48, realm_kit/review_pin.pin 27-32, approval_presence.observe_turn_approvals 78-84, turn_tokens.cli_requester_scope 90-97, request_control.request_cancel_scope 26-31, skills/resolution.pointer_lookup_scope 127-134, providers/pool_rotation.pool_rotation_scope 25-31, turn_outcome.bind_turn_outcome 195-203, serve_scope.serve_scope_bound 107-114, reasoning_control_catalog.reasoning_catalog_read 70-76, venv_integrity.metadata_listing_scope 163-174.
- `agent_runtime/agents/subagents/settings.py:59-67 _home_override` vs hermes_cli/plugins_loader.py:191 `_plugin_home_scope` and tui_gateway/change_watcher.py:211 `_under_home`: upstream has NO public `with`-form; only the pair `set_hermes_home_override` / `reset_hermes_home_override` (hermes_constants.py:32/52), which the fork already calls. Fork-internal fold possible (it has 1 copy here; other fork copies: grep `set_hermes_home_override` in agent_runtime).

Single-line and tiny idioms, ignore: `_require_text` (mission_chat_steer.py:503 vs hermes_cli/kanban_swarm.py:54 private), `_resolved` (mission_chat_workdir.py:185 vs terminal_backends/file_sync.py:198 private), `_parse_int` style int-or-None ladders (turn_latency_check._num, turn_timing_census._int/_ms_number, event_rotation._as_int, serde.safe_int, relay_policy.parse_deadline_epoch, knobs._stated_positive_seconds vs agent_init._normalize_run_budget_seconds / native_compaction._positive_int / gateway_health._coerce_pid / config_providers._positive_int, all upstream private, and `gateway/status.py:1212 parse_active_agents` is PUBLIC but is "max(0,int(raw))" for one wire field; fork `event_rotation._as_int` is the same 4 lines: idiom, ignore), `shlex.split` with fallback (turn_flags._words vs runtime_self_protection._split_words, private), `find_spec` wrapper (venv_integrity.module_available vs setup._module_installed and tts_tool._package_installed, both private; fork 2 callers), `unlink_quietly`/`safe_mtime`/`path_exists_safe` (install_roots/roots.py:95-135 vs agent/provider_media._unlink_quiet, kanban_db_connect._mtime, prompt_builder._exists_or_denied, gateway._path_exists_safe: all private; the fork file already says it is ONE authority for the fork copies), `emit_quietly` (envelope.py:93 vs kanban_loop `_log`, private inner), `safe_probe`, `_stamp_or_none`, `_prefetch_quietly`/`_quietly` (hermes_logging._quietly private), `_is_jsonable` (vocabulary/peer_call.py:208-213, 2 callers; vs gateway/shutdown_flush._json_safe private; same job, trivial; upstream has no public json-roundtrip test), `_is_loopback` copies (serve_lane._loopback_api_host 101-107, connection_target._is_loopback 150-156, gateway/webapp_listener._is_loopback private, remote/destination._is_loopback private: no public upstream loopback helper found; the machine flagged 4 fork+upstream spellings, a fork-side fold of the two fork spellings is a fork-internal item), listener-remove closure (peer_calls/grants.py:109 vs bots/desktop/lease.py:156), `_lookup`/`_config_node` nested-dict walks (install_switches._lookup vs plugins/config_backends/remote/diff._get_path; agent_runtime/mcp/declarations._config_node vs scripts/ci/docker_preview/pr._field; upstream public `hermes_cli.config.cfg_get(cfg, *keys, default=)` at config.py:1582 DOES the same walk: `declarations._config_node` (5 lines, 1 file) and `install_switches._lookup` (7 lines, returns a (found, value) pair so it cannot be replaced, since cfg_get cannot tell "absent" from None) - `_config_node` could call `cfg_get`, but only if cfg_get tolerates non-dict nodes and a tuple path; unsure, ~5 lines).
- `_read_json_dict` ladders (`json.loads(read_text(encoding="utf-8-sig"))` -> dict or None): brain_paths.read_brain_paths 150-155, desktop_secure_store._manifest_record 73-78, event_rotation._load_manifest 116-127, vs upstream agent/idle_schedule._read_owner (private) and gateway/lifecycle_ledger._read_json (private). Upstream public: `utils.files.read_json_or_empty(path)` (utils/files.py:528) = "dict or {} when missing/unreadable/malformed/not an object". Differences: returns `{}` not None, and does not strip a BOM (it uses utf-8). For `read_brain_paths` and `_manifest_record` the callers test `is None` (5 and 1 call sites), so a swap needs `or None` and keeps the BOM issue (their `-sig` decode is deliberate for hand-edited Windows files; upstream skips it). NEAR, small, unsure; not counted. The fork has its own `vocabulary.read_json_dict` / `read_json` (agent_runtime/vocabulary) that is the right fork-internal home.
- Windows Toolhelp ctypes block: agent_runtime/running_work/running/builds/detect.py:575-598 `_toolhelp_api` vs hermes_cli/update_lock.py:372-399 `_windows_toolhelp_api`: 100% shared lines (19/19), but the upstream name is private and the upstream docstring explains it must be a private DLL instance. Fork should still call it through a door, 24 lines go; "upstream private", unsure about windows import cost. Not counted.
- fd locking: vocabulary/file_locks.py:166-187 try_lock_fd/unlock_fd vs hermes_cli/local_runtime/bootstrap.py:345-377 (private `_try_lock_boot_fd`, `_unlock_boot_fd`) and pm/filesystem.py:98-107 unlock_fd (PUBLIC name, pm/ is upstream). Fork `unlock_fd` is the same 10 lines as `pm.filesystem.unlock_fd` except pm wraps in `suppress(OSError)`; fork lets OSError escape. pm is the package-manager bootstrap (kept import-light for the closure test tests/pm/test_bootstrap_import_closure.py), so importing it from `vocabulary` is a layering decision. Single copy on the fork side (unlock_fd, 10 lines). Unsure, not counted.
- sqlite schema steps: discussions/run_schema.py:31-39 `_initialize` vs persistence/sqlite/gateway/_hosted_store.py:60-69 `_run_steps` (private): NOT-DUP, 9 lines, different signature.
- git cache key: workspaces/slots/git_line_endings.py:36-53 `_cache_key` vs hermes_cli/_subprocess_compat.py:386-406 `_safe_directory_cache_key` (private): near-identical git-config env fingerprint; fork uses `os.stat().st_mtime_ns`, upstream uses public `utils.file_cache_version`. A fork-side swap to `file_cache_version` is possible (drop 1 line). Private upstream source; ignore.
- `_is_openai_family_main` (agent_runtime/phone/file_tools.py:575-592) vs tools/builtin/files/tool.py:1466-1488 (private): deliberate mirror; its docstring says so, and test_phone_file_tools `test_the_v4a_layer_follows_upstreams_rule` reds when they disagree; upstream is not shipped on a phone. Keep as is.
- usage label: providers/usage_lanes/detect.py:39-46 `_usage_provider_label` vs agent/error_surface.py:122 `_provider_label` (private): both wrap public `hermes_cli.models.provider_label` in try/except. Fork's 8 lines can only drop the wrapper if provider_label itself cannot raise (it is a dict lookup); unsure.
- profile launch name: hermes_cli/fork_install/update_restart_truth.py:55-60 `_launch_profile` vs tools/session_search_tool.py:404 `_active` (inner): both `"" or "default" if get_active_profile_name()=="custom"`. Upstream public `get_active_profile_name` (profiles.py:1978) is what both call; the "custom" mapping is the repeated 1 line; ignore.
- NOT-DUP, same name only: models_dev_id_for (login_catalog returns the slug as default, upstream returns None), model_api_mode (providers/api_mode.py: opencode-family rule; upstream: profile hook guard), credential_source (provider status dict vs callable tag), format_elapsed (agent_runtime/running_work/dispatch/dispatch_delivery/forge.py:33 "3m12s" vs agent/turn_summary.py:147 "12.4s"), parse_duration (agent_log_files returns timedelta, cron.jobs returns minutes), store_lock, transaction (realm_sync/journal.py is a rollback journal, drafts/store._transaction owns its own schema; hermes_cli/sqlite_util.transaction is public but they also open the DB and BEGIN IMMEDIATE themselves: `_transaction` 57-76 could become `open_db` + `transaction(immediate=True)`; unsure, ~8 lines, not counted), identifier, _models_dir, _user_agent, file_sha256, _version_key, rewrite_text, redact_url, read_token, read_record, install_id, request_cancel, validate_params, validate_request, busy_reason, handle_request, delete_chat, export_session, refusal_text, target_for, _session_db, _build_bundle, _transaction, _read_config (persona_seed_defaults.py:80-86 vs `hermes_cli.config_backend.read_config_doc` which RAISES on bad YAML and returns None for empty; fork returns {} for missing/non-dict; NEAR, 7 lines, not counted), etc.
- pets: agent_runtime/agents/characters/pets.py:210-235 `_pet_row_frame_counts`, :238-250 `_pet_state_rows` mirror tui_gateway/pet_sheet.py:26-43 and :46-54, all upstream names PRIVATE (`_pet_*`, module exposes no public name). pets.py:29-40 `_pet_sheet_revision` forwards to the fork's own charsheet/draft/installed.py:39-45 `sheet_revision`, which is a second copy of tui_gateway/pet_sheet.py:9-14 `_pet_sheet_revision` (same `"{mtime_ns}:{size}"`; fork returns `""` on stat failure, upstream returns `"0:0"`, and the pets.py comment (line 200-203) says the empty string is deliberate for the launcher). Would importing upstream directly work? tui_gateway/__init__.py is empty and pet_sheet.py imports only `contextlib` at module scope (PIL, agent.pet are imported inside functions), so `from tui_gateway.pet_sheet import _pet_row_frame_counts, _pet_state_rows` is side-effect free; the fork already imports from `tui_gateway.*` in 10+ modules (compute.py:45, session_execution.py:165, contracts_recovery.py:7-10). Differences that block a blind swap: upstream imports `render._frame_is_blank` directly (fork goes through `upstream_doors.frame_is_blank`), upstream swallows all errors per call with `contextlib.suppress(Exception)` (fork also), upstream finds the first blank column, fork `break`s on the first blank: same result. Net: reuse works but is of PRIVATE upstream functions ("upstream private"), so weak; the deliberate mirror reason (HQ3 deferral of heavy imports) does not apply to `tui_gateway.pet_sheet`, which is light. ~35 lines would go (`_pet_row_frame_counts` 26 + `_pet_state_rows` 13 less two import lines) if the owner accepts importing a private name through a door. Not counted as a finding; the owner should decide whether the pets mirror was meant to be deliberate.

====================================================================
### C. Jobs searched where the fork has NO duplicate of an upstream public helper
====================================================================
- Redaction of secrets: the fork's agent_runtime/vocabulary/redaction.py already delegates to upstream `agent.redact` (imports `is_secret_field_name`, `redact_sensitive_text`, `redact_registered_vault_values`) and keeps only fork-only shapes (FORK_ONLY_SECRET_FIELD_TAILS, `_SHORT_JWT_RE`, transport passes); no regex re-copy of upstream patterns outside it. Fork-internal spread of redactors (`_mask_board_secrets`, `redact_persona_chat_text`, `redact_evidence`, git_redaction._redact_text, `_scrubbed`, `redacted_tail` and 8 more) is a fork-internal sweep, not upstream reuse.
- YAML read of config.yaml: all go through the fork's `yaml_io.load` = upstream `hermes_yaml.safe_load` alias (an alias, not a copy). Only `file_memo.cached_yaml_file` repeats upstream (block 7).
- Hermes home env read: only `install_roots/profile_home.py:57` reads `HERMES_HOME` and its docstring says it is the one fork reader (gated by tests/agent_runtime/test_hermes_home_env_gate.py). Other hits are comments or the verify_commands report.
- Session key build/parse: fork has none of upstream `gateway.session.build_session_key`; `gateway_channel.channel_session_key` (a sha256 idempotency key) is a different job.
- Token estimation: context_budget._estimate_used_tokens (bytes//4 of recorded messages) differs from upstream `agent.model_metadata.estimate_tokens_rough` (adds CJK weight, ceil); the fork's inputs are pre-measured byte counts (a different job: it cannot call the text function without the text). `tool_names.estimate_model_tool_tokens` already imports upstream CHARS_PER_TOKEN. No finding.
- ISO time/now: the fork has many UTC spellings (datetime.now(UTC).isoformat() in install_identity._now 277, workspace_slot_setup._now 103, workspace_slots._now_iso 84, workspace_chat_export._now 336, charsheet/_support.utc_now 34, namespace_admin._now 81, slot_worktrees._now 44, verbs._now 41, process_stamp._iso 338, rows._iso 37, game_watch._iso 77, build_status._iso 208, chat_turn_settles._iso 626) next to its own canonical `vocabulary/clock.py:118 now_iso` (ms, Z suffix) and `now_iso_micro`. Upstream `hermes_time.now()` returns a configured-timezone datetime, not UTC, so it is NOT a substitute (one fork caller, devices/peer_directory._now_iso 462, uses it on purpose). That is a fork-internal fold into `vocabulary.clock`, not upstream reuse; the spellings also differ in suffix ("+00:00" vs "Z") and precision, so visible?=yes for stored files. Handed to the fork-internal sweep.
- Truncation (clip/truncate helpers: downstream_schema._clip 90, persona_chat_continuity/bounds._truncate 186, volatile_tail._truncate_bytes 83, vocabulary.redaction.clip_display_text 645): upstream utils/text.py has no truncate helper (strip_ansi, sanitize_display_text, strip_unicode_tags only), so there is nothing public to reuse.
- JSON-safe coerce: `serde.to_jsonable` (22-56) has no public upstream twin (upstream `_jsonable` copies in agent/relay_llm.py:917 and agent/relay_tools.py:73 are private).
- Profile name validation: `skills/review_words.py:28 _PROFILE_RE = ^[a-z0-9][a-z0-9_-]{0,63}$` copies `hermes_constants.PROFILE_ID_RE` (public, `...{0,63}\Z`). See block 12.

#### 12. Profile id regex
- copies: agent_runtime/skills/review_words.py:28 _PROFILE_RE (used at :58) ; hermes_cli/fork_install/plugins_manifest_cli_commands.py:16 _CLI_COMMAND_NAME_RE ; STAYS: hermes_constants.py:470 PROFILE_ID_RE
- same/different: review_words: NEAR, same pattern; the fork uses `$` which also matches before a trailing newline, upstream `\Z` does not (a directory name with a trailing "\n" would pass the fork, fail upstream). plugins_manifest_cli_commands: NOT-DUP in intent (a CLI command name, not a profile id; same shape by coincidence).
- visible?: no.
- callers: _PROFILE_RE 1.
- keep: upstream `PROFILE_ID_RE` (the fork already imports it in install_roots/profile_home.py:307).
- lines that go: 1 (the compile line) plus `import re` if unused.
- already filed?: NEW

#### 13. List profile homes
- copies: agent_runtime/skills/review_words.py:44-59 _profile_homes (iterdir of `profiles/`, filtered by regex, + default) ; agent_runtime/providers/account.py:197 and agent_runtime/providers/credential_health.py:124 (raw `root / "profiles"` scans) ; agent_runtime/running_work/running/lanes_cron_ledger.py:61 ; STAYS: hermes_cli/profiles.py:512 list_profile_names (and :998 list_profiles), `hermes_constants.named_profile_has_servable_identity`
- same/different: NEAR. Fork scans directories by shape; upstream `list_profile_names` goes through the tombstone/servable-identity gate (profile_home.py:300-320 in the fork already says: "A raw directory walk admits tombstones, ghost shells and crashed empty-.env profiles as placeable Launcher personas" and switched to `list_profile_names`). The other raw scans re-open that exact defect. I opened review_words only; account.py, credential_health.py and lanes_cron_ledger.py were NOT opened (only grep hits), so those three are "candidate, not verified".
- visible?: yes, possibly: a deleted/ghost profile appears in `skills_pending` review lists.
- callers: _profile_homes 2 (profile_homes, _home_of).
- keep: upstream `list_profile_names`.
- lines that go: ~8 (review_words only; verified)
- already filed?: NEW

====================================================================
### SUMMARY (10 lines)
====================================================================
1. NEW findings with a PUBLIC upstream function to call: 11 (blocks 1-9, 12, 13). Weak or private-only, not counted: block 10 (turn_pool_verify), the pets mirror, Toolhelp ctypes, fd locks. Block 11 is NOT-DUP.
2. All 11 counted blocks are NEW (none is mentioned in the planned docs or queue rows I grepped).
3. Total lines that go (counted blocks): about 1:28 + 2:50 + 3:55 + 4:14 + 5:16 + 6:8 + 7:30 + 8:22 + 9:6 + 12:1 + 13:8 = ~238 lines.
4. Top five by lines: block 3 (hand-rolled tmp+replace x12, ~55), block 2 (charsheet writers, ~50), block 7 (file_memo stamp/racy vs utils.files, ~30), block 1 (serde write_text_atomic, ~28), block 8 (profile name from home, ~22).
5. Not counted but sizeable if the owner accepts private-upstream doors: pets mirror (~35), Windows Toolhelp ctypes block (24), `turn_pool_verify` (10), fd locks (10).
6. The fork's own justification for serde.write_*_atomic (CRLF on Windows) is wrong for bytes mode: `atomic_write_bytes(path, text.encode())` writes LF unchanged. Verify with a Windows check before cutting.
7. Machine candidates D2/D: 174 + 129 lines triaged; nearly all are upstream-private look-alikes or 4-6 line idioms; only blocks 4, 5 hit a public upstream name.
8. D3 (191 same-name groups) triaged by docstring: 0 additional same-job public matches beyond blocks above; many same-name only.
9. Fork has no generic ContextVar "bind" helper and upstream has none either: ~19 fork scope managers repeat the set/try/yield/finally/reset shape; a fork-internal fold is for the other sweep.
10. Out file: the sweep lane's scratch folder (not kept) out/2_upstream_reuse.md (helper list of fork files: the sweep lane's scratch folder (not kept) out/_fork2.txt).


# Appendix C. Repeated tables and constants

Helper output, unedited. Headings below are the helper's own.

## 3 — repeated TABLES and CONSTANTS (fork tree a hermes-agent checkout, read-only)

Feature slots used for "who may import whom": computed from docs/agent-runtime-harness/reference/fork_feature_map/*.md against the `order:` list (lowest first):
upstream-doors0 vocabulary1 install-roots2 store3 observability4 chat-media5 realm-kit6 office7 project-files8 workspaces9 flow-charts10 mcp11 skills12 chat-tools13 providers14 agents15 board16 chats17 devices18 console19 speech20 chat-turn21 running-work22 discussions23 launcher-supervision24 lens25 work26 workspace-admin27 messaging28 phone29 realm-families30 realm-sync31 realms32 doctor33 prompt-observability34 serve35 rpc-methods36 public-access37 peer-calls38 install-and-update39.
A higher number may import a lower one, never the reverse.

Coverage: E list = all 219 lines read (about 75 pairs; grouped below, 12 findings + the NOT-DUP lines). F list = 69 groups: 4 are `__layer__` strings (skipped, trivial: 'stores' 585 sites, 'models' 308, 'policy' 200, 'wiring' 28), 4 are regexes (all four reported), 61 constants (all opened; 38 reported as findings below, 23 skipped as the same word naming unrelated things, listed at the end).

======================================================================
### DRIFTED tables (members differ) — most valuable
======================================================================

#### Dispatch-cancel outcome words: the agent tool's sentence table lacks `settled`
- copies: agent_runtime/running_work/dispatch/agent_chat/detached.py:311-317 `_CANCEL_NEXT` ; agent_runtime/running_work/running/cancel.py:305-314 `_DISPATCH_CANCEL_ANSWERED` (+ :317-320 `_DISPATCH_CANCEL_REFUSAL_DETAIL`) ; the producer agent_runtime/running_work/dispatch/agent_chat_dispatch/local.py:91-100 `CANCEL_*` (7 words) ; agent_runtime/vocabulary/peer_call.py:89-97 `PEER_CANCEL_*` (3 words, same strings)
- same/different: NEAR. Both tables answer "what did `request_cancel` do". Members:
  - `_CANCEL_NEXT` (detached.py): stopping, cancelled, cancel_requested, already_finished, not_running (5)
  - `_DISPATCH_CANCEL_ANSWERED` (cancel.py): stopping, cancelled, cancel_requested, already_finished, **settled**, not_running (6)
  - `request_cancel` can return `CANCEL_SETTLED = "settled"` (local.py:100, returned at local.py:209 when `settle_if_orphaned` clears a dead owner's row). detached.py:337-347 does `_CANCEL_NEXT.get(outcome)`; `None` becomes `refusal_json("... could not be stopped (settled) ...", error_kind="settled")`.
  - The `not_running` sentence is word-for-word identical in both tables ("the paired install had not started it; it will not be sent"); the other sentences are worded for a different reader (sender agent vs operator), so only the key set and the one identical sentence are shared.
- visible?: YES. An agent that stops its own helper (agent_chat_cancel tool, `_cancel_own_dispatch`, detached.py:320) whose helper's process already ended gets a refusal "could not be stopped (settled)" with error_kind `settled`, although the stop worked and the row was cleared. The operator's Stop on the same row (cancel.py) answers ok.
- callers: `_CANCEL_NEXT` 1 site (detached.py:337); `_DISPATCH_CANCEL_ANSWERED` 1 site (cancel.py ~:296); both live.
- keep: one key set in the producer (local.py, running-work 22 = same feature as both users). Make the two sentence tables key off the `CANCEL_*` names and add the missing `settled` arm to detached.py. Fold `PEER_CANCEL_*`/`CANCEL_*` duplicates (stopping, already_finished, not_running spelled in peer_call.py vocabulary and local.py; vocabulary 1 is lower, so local.py can import peer_call's).
- lines that go: about 8 (`CANCEL_STOPPING/ALREADY_FINISHED` re-spellings and the repeated sentence); the real value is the bug fix.
- already filed?: NEW

#### Hello-field "foreign credential" tuple: three copies, three different member sets
- copies: agent_runtime/peer_calls/pair_call/calls.py:59-60 `_FOREIGN` ; agent_runtime/peer_calls/pair_call/listener.py:39 `_FOREIGN` ; agent_runtime/peer_calls/reverse_lane/lanes.py:61 `_FOREIGN_CREDENTIALS`
- same/different: NEAR. Base five (pairing_code, peer_code, peer_install_id, reverse_lane, reverse_attach) in all three. calls.py adds `pair_call`, `call_attach`; listener.py adds `call_attach` only (it must carry a `pair_call` dict, listener.py:57 tests it separately); lanes.py (the reverse lane) has neither `call_attach` nor `pair_call`.
  So a hello carrying `call_attach` is refused by the pair-call lanes and NOT refused by the reverse-lane check (lanes.py:106). Comments in listener.py say "names another credential or another lane"; lanes.py says "besides its id and proof" - same rule written three times, one of them one member short.
- visible?: yes, narrow: a phone-lane hello with `call_attach` set passes `authenticate` in lanes.py:106 where the call lanes would refuse it (REJECT_BAD_PROOF is what the refusal answers).
- callers: 1 use each (calls.py:113, listener.py:57, lanes.py:106). None dead.
- keep: peer-calls is one feature (38), so one tuple `HELLO_LANE_FIELDS` in peer_calls (e.g. beside LANE_ID_PATTERN) with `(*BASE, "call_attach")` / `+ "pair_call"` derived. Ask the owner whether the reverse lane omission is intended.
- lines that go: about 5.
- already filed?: NEW

#### Boolean-word sets: five spellings of "truthy", with different members
- copies: agent_runtime/chats/sessions/chat_session_policy.py:44 `_TRUTHY = {1,true,yes,on,allow}` ; agent_runtime/running_work/dispatch/dispatch_session_policy.py:90-91 `_TRUE_TOKENS {1,true,yes,y,on}` / `_FALSE_TOKENS {0,false,no,n,off}` ; agent_runtime/install_roots/runtime_resolution.py:23 `_FALSEY {"",0,false,no,off}` (inverse test) ; agent_runtime/store/events.py:103 inline `{"1","true","yes","on"}` ; hermes_cli/fork_install/default_extras.py:42 inline `("1","true","yes")` ; UPSTREAM utils/env.py:8-27 `TRUTHY_STRINGS = {1,true,yes,on}` + `env_var_enabled` / `is_truthy_value` (upstream file, manifest line 31999; fork may call it).
- same/different: NEAR. store/events.py:103 is EXACTLY upstream's set and strip/lower rule: `env_var_enabled("HERMES_EVENT_CONTRACT_STRICT")` is identical. default_extras.py:42 drops "on" (HERMES_DISABLE_LAZY_INSTALLS=on is NOT truthy there, truthy upstream). chat_session_policy adds "allow" (AMBIENT env, a deliberate word). dispatch policy is tri-state (unset vs false) with y/n. runtime_resolution tests "not in falsey", so "maybe" is TRUE there, FALSE in all the others.
- visible?: yes, tiny: `HERMES_DISABLE_LAZY_INSTALLS=on` and `HERMES_REQUIRE_ISOLATED_ROOT=maybe` behave differently from the other env switches.
- callers: 1 each; none dead.
- keep: call upstream `env_var_enabled` for events.py:103 and default_extras.py:42 (2 lines go, behaviour identical except "on" now works in default_extras). Leave chat_session_policy ("allow") and dispatch tri-state, but build them as `TRUTHY_STRINGS | {"allow"}` / `| {"y"}`. Leave _FALSEY (different rule).
- lines that go: about 3 plus 2 constants become derived.
- already filed?: NEW

#### Workspace-slot readiness words: three vocabularies for one fact in one feature
- copies: agent_runtime/workspaces/slots/workspace_slot_recipe.py:47-52 `CHECKLIST_{NOT_CLONED,PATH_MISSING,REMOTE_MISMATCH,NEEDS_SETUP,READY,UNKNOWN}` ; agent_runtime/workspaces/slots/workspace_slots_probe.py:58-62 `STATUS_{READY,NEEDS_SETUP,NOT_CLONED,PATH_MISSING,UNKNOWN}` and :50 `CHECKOUT_REMOTE_MISMATCH` ; workspace_slot_repo_recipe.py:55 `BLANK_NOT_CLONED`
- same/different: NEAR. Same strings ("not_cloned","path_missing","remote_mismatch","needs_setup","ready","unknown"), three prefixes. probe.py already imports from recipe.py (line 38: READY_*), so probe can use the CHECKLIST_ names. Differences: STATUS_ has no `remote_mismatch` (the probe maps it to `needs_setup` at probe.py:253 `_status`), CHECKLIST_ has it; `_status` is the one place the two collapse.
  Also workspace_slot_recipe.py:134-137 compares `row.get("status") == "path_missing"` with a bare literal instead of STATUS_PATH_MISSING.
- visible?: no (same strings on the wire).
- keep: recipe.py names (lowest in the import chain, probe imports it). Delete STATUS_NOT_CLONED / STATUS_PATH_MISSING / STATUS_NEEDS_SETUP spellings or alias them.
- lines that go: about 6.
- already filed?: NEW

#### Running-work row status words: builds/registry re-spells five of six
- copies: agent_runtime/running_work/running/builds/registry.py:66-70 `STATUS_{RUNNING,STALLING,STALLED,COMPLETED,ERROR}` ; agent_runtime/running_work/running/vocabulary.py:100-112 `STATUS_{RUNNING,STALLING,STALLED,FINALIZING,COMPLETED,ERROR}`
- same/different: NEAR, registry.py lacks `FINALIZING` only. registry.py:39 already imports `BUILD_REGISTRY_DIRNAME` from running/vocabulary.py, so the import is already there.
  Same pair: `SUB_REASON_NOT_IN_PROCESS` (builds/vocabulary.py:180) == `REASON_NOT_IN_PROCESS` (running/vocabulary.py:133) = "not_in_process"; `CONTROL_UNAVAILABLE`/`SOURCE_UNAVAILABLE`/`STATE_UNAVAILABLE` are domain words, skipped.
- visible?: no.
- callers: registry.py uses its five at lines 208-226.
- keep: running/vocabulary.py (same feature, already imported).
- lines that go: 6.
- already filed?: NEW

#### Token-bucket field lists: six spellings, none identical
- copies: agent_runtime/chat_turn/record/usage_ledger.py:29-32 `CALL_FIELDS` ; agent_runtime/chat_turn/record/turn_usage.py:34-37 `TOTAL_FIELDS` and inline :141 ; agent_runtime/prompt_observability/safe_views.py:261-270 `_TURN_USAGE_FIELDS` ; agent_runtime/work/boards/batch/usage.py:19 `USAGE_TOTALS` ; agent_runtime/chats/sessions/persona_chat_history/history_rows.py:297-303 inline sum list
- same/different: NEAR. Members:
  - CALL_FIELDS: prompt, input, output, cache_read, cache_write, reasoning
  - TOTAL_FIELDS: input, output, cache_read, cache_write, reasoning, total
  - turn_usage.py:141 inline: input, output, cache_read, cache_write, reasoning (TOTAL_FIELDS minus total)
  - _TURN_USAGE_FIELDS: api_calls, prompt, input, output, cache_read, cache_write, reasoning, first_call_prompt
  - USAGE_TOTALS: input, output, cache_read, cache_write, total (NO reasoning_tokens)
  - history_rows: input, output, total, cache_read, cache_write, message_count (NO reasoning_tokens)
- visible?: yes. `USAGE_TOTALS` (batch lane wire "usage", comment says "in the turn record's own names") omits `reasoning_tokens` that the turn record carries; the history totals row omits it too. Eternia's lane usage line cannot show reasoning tokens.
- callers: each 1-2; none dead.
- keep: chats (17) is lower than chat-turn (21), so the shared base cannot sit in chat-turn. Put `TOKEN_BUCKETS = (input, output, cache_read, cache_write, reasoning)` in vocabulary (1) and derive CALL/TOTAL/_TURN/USAGE lists from it.
- lines that go: about 8; plus the drift is the finding.
- already filed?: NEW

#### Prompt-surface log keys vs whitelist
- copies: agent_runtime/chat_turn/engine/profile_runner/prompt_surface_accounting.py:96-99 `_PROMPT_SURFACE_LOG_KEYS` ; agent_runtime/prompt_observability/safe_views.py:202-206 `_PROMPT_SURFACE_FIELDS`
- same/different: NEAR. Shared 9: tools, tool_chars, promoted_mcp_chars, listing_chars, system_chars, skills_entries, hud_chars, deferred, unavailable. The whitelist also has schema_version, user_chars, chars_per_token (the log line does not). Documented as one list read twice ("counts only, so the whitelist is the field list").
- visible?: no (whitelist is a superset by design).
- keep: prompt-observability (34) is higher than chat-turn (21): safe_views can import the log key tuple and extend it.
- lines that go: 3.
- already filed?: NEW

#### Persona-definition key lists (13 shared)
- copies: agent_runtime/chats/sessions/persona_chat_identity.py:28-45 `PERSONA_IDENTITY_FIELDS` ; agent_runtime/realm_families/persona_config_projection.py:118-139 `PERSONA_DEF_ALLOWED_KEYS`
- NOT-DUP: reuse-key inputs vs publish allowlist; they differ on purpose. Only in first: id, repo_scope, schema_version; only in second: based_on, character_assignment, chat_lane_restore_toolsets (repo_scope is excluded from publish by design, comment :105-108).

======================================================================
### Same constant written twice (exact), grouped by job
======================================================================

#### JSON-RPC error numbers 4001 / 4090 / -32602 / -32000 re-spelled as bare numbers
- copies: agent_runtime/serve/rpc/serve_rpc/protocol.py:255-272 (the home: ERR_INVALID_REQUEST/METHOD_NOT_FOUND/INVALID_PARAMS/HANDLER_FAILED/NOT_FOUND 4001/CONFLICT 4090) ; agent_runtime/agents/create/agent_create/outcome.py:140-143 (four constants re-spelled, comment 130-139 says "fenced by a test", importing serve_rpc is refused for weight) ; bare literals: providers/local_llama/manager.py (28 sites), local_llama/config.py (5), local_llama/engine.py:43, setup.py:45; agents/identity/edits/admission.py (15), edits/apply.py (5), edits/contracts.py:12 (default code=4090); chats/sessions/mission_goals.py:22 (code=4090); chats/sessions/conversations/worker_skills.py:72,119,323,328 (4090); discussions/run_values.py:75-81 (all four); vocabulary/peer_call.py:83 (-32601); vocabulary/client_requests.py:32,34 (-32000,-32601); chat_tools/app_functions/launcher_app_functions.py:99 (-32000)
- same/different: EXACT numbers (4001, 4090, -32602, -32000, -32601). No drift in the values today; the risk is that a new Eternia-visible code has to be changed in ~70 places and the only fence is one test.
- visible?: no today (values equal); yes the day one is changed.
- callers: 62 files import `ERR_*` from serve; about 70 bare-literal sites in 9 files outside serve.
- keep: serve (35) cannot be imported by agents (15), providers (14), chats (17), discussions (23), so the one home must be vocabulary (1): move the six constants to a vocabulary module (for example vocabulary/errors.py is the error-class home; a sibling `rpc_codes.py`), have serve's protocol.py re-export them (keeps the 62 imports), delete outcome.py's copy and its test fence, then replace literals.
- lines that go: about 12 (outcome.py block + comment); about 70 literal sites become names.
- already filed?: NEW

#### reason-word to RPC code tables in rpc_methods (12 tables, 3 identical)
- copies (all agent_runtime/rpc_methods/): speech.py:54 `_FAMILY_CODES` ; provider.py:86 `_FAMILY_CODES` ; local_inference.py:31 `_REFUSAL_CODES` (same 3 keys, different order, EXACT) ; lens.py:169 `_REFUSAL_CODES` (invalid/not_found/conflict) ; workspace.py:51-52 `_ASSIGN_CODES` and :73-74 `_MANAGE_CODES` (EXACT same dict twice in one file: invalid_request, workspace_not_found, realm_not_found) ; skill_grants.py:14-15 `_CODES` (the same plus skill_not_found) ; scope.py:157 `_SET_DEFAULT_CODES`, :187 `_REALM_MANAGE_CODES` (identical to each other: invalid_request, realm_not_found) ; gateway_actions.py:64 `_ERROR_CODES` ; text.py:30 `_CODES` ; agent_files.py:89 `_CODES` ; gateway_peers.py:192 `_LISTEN_CODES` ; workspace_slots.py:221-229 `_ASSIGNMENT_CODES`
- same/different: NEAR. Each is `{reason: ERR_INVALID_PARAMS | ERR_NOT_FOUND | ERR_CONFLICT}` consumed as `err(rid, TABLE.get(reason, ERR_CONFLICT), ...)` (workspace.py:69, 92; skill_grants.py:31). Reason words differ by family (invalid_params / invalid_request / invalid / invalid_payload; workspace_not_found, realm_not_found, skill_not_found, instance_not_found), so the folding unit is the rule "*_not_found -> 4001, invalid_* -> -32602, anything else -> 4090", not the dict.
- visible?: yes only if a reason is added to one table and not another; today an unlisted reason silently becomes 4090 (conflict) in all of them.
- keep: same feature (rpc-methods 36). One helper `code_for_reason(reason, extra=None)` beside `err`.
- lines that go: about 14 (both identical pairs and the three identical triples collapse; the rest shrink to extras).
- already filed?: NEW

#### Env-var names and the QA prefix spelled in three features
- copies: agent_runtime/install_roots/namespace_layout.py:57 `DEPENDENCY_ENV`, :60 `QA_POOL_ENV`, :67 `AUTH_HOME_ENV`, :70 `QA_PREFIX`, :84 `PINNED_PATH_ENVS` (contains the string HERMES_AGENT_RUNTIME_ROOT) ; agent_runtime/chat_turn/engine/qa_turn_overrides.py:41,43 `QA_POOL_ENV`, `QA_PREFIX` (comment: "spelled here so this policy stays import-free; a test pins the two equal") ; agent_runtime/chat_turn/engine/run_context.py:42-43 `RUNTIME_ROOT_ENV`, `AUTH_HOME_ENV` ; agent_runtime/agents/profiles/profile_context.py:35 `RUNTIME_ROOT_ENV` ; hermes_cli/fork_install/dependency_borrow.py:55 `ENV = "HERMES_DEPENDENCY_ROOT"`
- same/different: EXACT strings. Also the raw literal "HERMES_AGENT_RUNTIME_ROOT" is used 11 more times (install_roots/runtime_resolution.py:52,136; namespace_layout.py:84; serve_process/in_memory.py:88,144; discussions/native_context.py:39; hermes_cli/fork_install/namespace_bootstrap.py:189-190; chat_tools/terminal_envelope/receipts.py:215,227), and "HERMES_AUTH_HOME" raw at install_roots/profile_home.py:114. install_roots has no `RUNTIME_ROOT_ENV` at all, so two other features each invented one.
- visible?: no.
- callers: RUNTIME_ROOT_ENV: run_context.py (4 uses), profile_context.py (2) + hermes_cli/harness_parts/start_time_setup.py:66 (via agents door). QA_*: qa_turn_overrides 3 uses; install_roots and hermes_cli use the install_roots ones.
- keep: install_roots (2) is below chat-turn (21), agents (15) and install-and-update (39): add `RUNTIME_ROOT_ENV` to namespace_layout.py, delete the four re-spellings (run_context.py x2, qa_turn_overrides x2, profile_context x1, dependency_borrow x1) and the pinning test.
- lines that go: about 12 (6 assignments plus the 5-line comments).
- already filed?: NEW

#### Document-family refusal codes re-spelled in office and flow-graph
- copies: agent_runtime/realm_kit/document_family.py:66-74 `REFUSAL_UNREADABLE_DOCUMENT/NOT_AN_OBJECT/TOO_LARGE` (home; map_sync.py:61-63, level_sync.py:49-51, lens/recipe_shelf.py:63-65 already import them) ; agent_runtime/office/prefabs.py:52,53,58 (three re-spellings) ; agent_runtime/realm_families/flow_graph_sync.py:82
- same/different: EXACT strings ("unreadable_document","not_an_object","document_too_large"). prefabs.py already imports `validate_document`, `document_hash` and 8 other names from `agent_runtime.realm_kit` (lines 33-44) and calls `validate_document(PREFAB_FAMILY, raw)` (prefabs.py:136), which raises exactly those codes; it just does not import the three constants. flow_graph_sync raises `ValueError(REFUSAL_UNREADABLE_DOCUMENT)` (229, 235) with its own text table (303).
- visible?: no. Strings identical; if `document_family` renamed one, prefab refusals would stop matching `family.error(code)` text table at prefabs.py:70-74.
- keep: realm_kit (6) < office (7) < realm-families (30).
- lines that go: 4 assignment lines (the other 3 prefab constants stay).
- already filed?: NEW

#### Peer unreachable / auth words
- copies: PEER_UNREACHABLE_REASON agent_runtime/vocabulary/peer_call.py:75 ; REMOTE_UNREACHABLE_REASON agent_runtime/running_work/dispatch/dispatch_store/models.py:79 ; REASON_PEER_UNREACHABLE agent_runtime/devices/media_proxy.py:118. "peer_unreachable" also raw at running_work/running/cancel.py:319 and agents' docs.
- same/different: EXACT ("peer_unreachable"). peer_call.py comment :71-72 and media_proxy.py:114-117 both say "spelled to equal ... FENCED against it by test".
- visible?: yes if it ever diverges: Eternia branches on this word from dispatch rows, media proxy and peer calls.
- keep: vocabulary/peer_call.py (1) is imported by devices (18) and running-work (22).
- lines that go: 2 constants + 2 comment blocks, about 8.
- already filed?: NEW

#### `hmac-sha256` and `hello_malformed`, three spellings each
- copies: agent_runtime/devices/gateway_peers/models.py:47 `PEER_PROOF_ALGORITHM`, :64 `PEER_AUTH_MALFORMED` ; agent_runtime/devices/serve_gateway_auth/records.py:63 `GATEWAY_PROOF_ALGORITHM`, :73 `AUTH_MALFORMED` ; agent_runtime/serve/socket/serve_socket/vocabulary.py:146 `HELLO_PROOF_ALGORITHM`, :168 `RejectReason.HELLO_MALFORMED`
- same/different: EXACT strings. Also the two auth outcome sets are parallel six-word closed vocabularies: peers {ok, unknown_peer, peer_revoked, bad_proof, hello_malformed, peer_expired} (models.py:60-70) vs devices {ok, unknown_device, device_revoked, bad_proof, hello_malformed, device_expired}; the verifiers `verify_peer_proof` (gateway_peers/trust_store.py:106) and `verify_device_proof` (serve_gateway_auth/devices.py:64) are near twins (comment in trust_store.py:150 says "both sibling verifiers carry this note").
- visible?: algorithm word is on the hello wire; no drift today.
- keep: devices (18) < serve (35): serve vocabulary imports the devices constant; models.py can import from records.py (same feature).
- lines that go: about 4 constants; the verifier twin is for the function lanes.
- already filed?: NEW

#### Three "mint or load a secret file" status words
- copies: agent_runtime/devices/gateway_tls.py:132-133 `STATE_LOADED/MINTED` ; agent_runtime/install_roots/install_identity.py:127-128 `STATE_LOADED/MINTED` ; agent_runtime/serve/registry/serve_auth.py:63-64 `STATE_PRESENT/MINTED`. Each class has the same `ok = state in (LOADED, MINTED)` property (gateway_tls.py:150, install_identity.py:146, serve_auth.py:78).
- same/different: NEAR (serve_auth says `present` where the others say `loaded`).
- visible?: only the word on a status row.
- keep: unsure; vocabulary (1) is the only slot all three can import. About 4 lines.
- already filed?: NEW

#### Retired-profile folder name `.retired-independent-agents`
- copies: agent_runtime/agents/create/agent_copy_delete.py:69 `_PROFILE_ARCHIVE` ; agent_runtime/agents/create/agent_profile_create.py:51 `_RETIRED_PROFILES` ; raw literal agent_runtime/agents/identity/persona_assignments/independent.py:253
- EXACT, same feature (agents). A folder name on disk: a changed spelling would leave retired profiles in two folders. keep: agent_profile_create.py (the creator), 2 lines go.
- already filed?: NEW

#### Persona ids
- copies: agent_runtime/agents/create/fresh_install_seed.py:44-45 `BASE_PERSONA_ID`, `NEKO_PERSONA_ID` ; agent_runtime/chat_turn/warmup/readiness_demand.py:46-47 (both again). agents (15) < chat-turn (21).
- EXACT; keep fresh_install_seed (readiness_demand re-spells instead of importing). 2 lines. NEW

#### `tool_calls.json` / `mcp_jobs.json` checkpoint file names
- copies: agent_runtime/chat_tools/long_tool_calls.py:78 `CHECKPOINT_FILENAME` and agent_runtime/chat_tools/mcp_job_wake.py:70 `CHECKPOINT_FILENAME` (the writers) ; agent_runtime/running_work/running/vocabulary.py:153,155 `_MCP_JOBS_FILENAME`, `_TOOL_CALLS_FILENAME` (the reader; comment :154 says "its CHECKPOINT_FILENAME")
- EXACT file names on disk. chat-tools 13 < running-work 22, so the reader can import the writers' names. Also long_tool_calls.py:79 and mcp_job_wake.py:71 both define `ROW_RUNNING, ROW_READY, ROW_FAILED` = running/ready/failed (long_tool_calls adds CANCELLED and ROW_LOST). 4 lines go. docs/agent-runtime-harness/planned/state-machine-sweep-2026-12-20.md:192 mentions both lanes as a state machine; the constants are not filed: NEW (PARTIAL for the lane pair).

#### Regexes
- Absolute-path root `^([A-Za-z]:/|//|/|~)`: agent_runtime/vocabulary/operator_view.py:93 `_ABSOLUTE_PATH_RE` ; agent_runtime/chat_turn/engine/profile_runner/operator_redaction.py:263 `_ABSOLUTE_PATHISH_RE`. EXACT, vocabulary (1) < chat-turn (21): operator_redaction imports `_ABSOLUTE_PATH_RE` (or the vocabulary exports it public). Used once each (operator_view.py:174,196; operator_redaction.py:286). 3 lines go. NEW.
- Namespace id `[a-z0-9][a-z0-9-]{0,47}`: agent_runtime/install_roots/namespace_layout.py:88 `_ID` ; agent_runtime/realm_families/workspace_slots_sync.py:93 `_NAMESPACE_FIELD_RE` (comment: "namespace_layout charset"). EXACT; install-roots 2 < realm-families 30. Export `NAMESPACE_ID` and import. 2 lines go. NEW.
- Profile/branch segment `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`: agent_runtime/store/host_store/binding.py:61 `_PROFILE_RE` ; agent_runtime/work/course/course_authoring.py:65 `_SEGMENT` (used 267 for a persona id and branch slug). EXACT; store 3 < work 26. 1-2 lines. NEW. Near-twins elsewhere with other charsets, left alone: skills/review_words.py:28 `^[a-z0-9][a-z0-9_-]{0,63}$`, workspace_slot_repo_recipe.py:74,76.
- 32-hex id `^[0-9a-f]{32}$`: agent_runtime/peer_calls/pair_call/envelope.py:38 `ID_PATTERN` ; agent_runtime/peer_calls/reverse_lane/lanes.py:56 `LANE_ID_PATTERN` (also realms/rekey/realm_rekey.py:91 `^card_[0-9a-f]{32}$`). EXACT, one feature (peer-calls). 1 line. NEW.

#### Small exact constants
- `.worktrees`: agent_runtime/work/boards/batch/lane_git.py:46 `WORKTREES_DIR` ; agent_runtime/realms/rekey/realm_rekey_git.py:36 `LANE_WORKTREES_DIRNAME` (comment: "batch/lane_git.py cuts a lane beside its clone, under this name"). work 26 < realms 32. A directory name on disk. 1 line. NEW.
- `couldn't find remote ref`: agent_runtime/realm_kit/git_binary.py:51 ; agent_runtime/work/course/course_authoring.py:62. EXACT git stderr tell; realm-kit 6 < work 26. Also `_PUSH_REJECTED_TELLS` (realm_kit/git_program.py:114) vs `_REJECTED_PUSH` (course_authoring.py:66): NEAR, realm_kit has two extra tells (`stale info`, `cannot lock ref`), course_authoring lacks them, so a stale-info push rejection is not recognised as "rejected" in the course lane. Visible: a course push whose lease is stale answers a different error. keep realm_kit. 3 lines go. NEW.
- `https://api.anthropic.com`: agent_runtime/providers/anthropic_keepalive.py:55 ; agent_runtime/providers/sdk_free/anthropic.py:61. Same feature. 1 line. NEW.
- `__hermes_psutil_stand_in__`: agent_runtime/phone/psutil_stand_in.py:37 ; agent_runtime/vocabulary/process_start.py:38 (copy on purpose: "that module sits in a higher layer"). Legit direction (phone 29 cannot be imported from vocabulary 1) but phone can import the vocabulary one: invert it. 1 line. NEW.
- `9007199254740991`: agent_runtime/lens/wire_value.py:35 `MAXIMUM_SAFE_INTEGER` ; agent_runtime/lens/feed.py:338 `_MAXIMUM_INSTANT_MS`. Same feature. 1 line. NEW.
- `- MCP tools:` line prefix: agent_runtime/mcp/admission/outcomes.py:302 ; agent_runtime/mcp/lane.py:224 (comment: "byte-identical on purpose... test pins the two"). Same feature (mcp). 1 line. NEW.
- `unexpected_params`: agent_runtime/rpc_methods/build_status.py:26 ; agent_runtime/rpc_methods/health.py:34. Same feature; wire reason. 1 line. NEW.
- Windows platform word: agent_runtime/install_roots/root_platforms.py:22-24 `PLATFORM_WINDOWS/MACOS/LINUX` ; agent_runtime/workspaces/slots/workspace_slot_repo_recipe.py:42-46 (the same three plus ANDROID, IOS) and :51 `_SYS_PLATFORM_WORDS` vs root_platforms.py:36-46 `current_platform_key()`. NEAR: repo_recipe maps darwin/win32/android/ios and defaults Linux; root_platforms maps `startswith("win")`/darwin and defaults Linux. workspaces 9 > install-roots 2. 4 lines go. NEW.
- Receipt line: agent_runtime/launcher_supervision/game_watch.py:65 `GAME_RECEIPT` ; play_sessions.py:49 `PLAY_SESSION_RECEIPT`. EXACT log format "launcher_supervision event=%s session_id=%s game_id=%s outcome=%s", same feature. 1 line. NEW.
- `mission_control_chat_model_override` config key: agent_runtime/chats/sessions/persona_chat_history/vocabulary.py:407 ; agent_runtime/chats/sessions/persona_chat_session.py:71. Same feature, session imports history already. 1 line. NEW.
- `local_policy`: agent_runtime/devices/gateway_endpoints/addresses.py:118 `DIAL_LOCAL_POLICY` ; agent_runtime/peer_calls/dial.py:26 `LOCAL_POLICY` (comment: "spelled once here so the chat lane and `peers join` cannot drift"; it is spelled twice). devices 18 < peer-calls 38. 1 line. NEW.
- Prewarm words: agent_runtime/chat_turn/warmup/chat_actor_prewarm_outcomes.py:44 ; agent_runtime/chats/sessions/persona_chat_continuity/runtime_registry.py:120 (`OUTCOME_DISCARDED_SIGNATURE_MISMATCH`; chats 17 < chat-turn 21, so chat-turn imports it); persona_prewarm.py:200 `PREWARM_STATE_ALREADY_RUNNING` vs prewarm_worker.py:52 `ALREADY_RUNNING`; persona_prewarm.py:203 `PERSONA_ID_REQUIRED_REASON` vs chats/sessions/persona_open_chat.py:82. 3 lines go. NEW.
- Reason words: `stale_revision` (agents/identity/persona_assignments/slot_assignment.py:46, workspaces/slots/workspace_slots.py:65, running_work/running/stop_restart.py:65 as TARGET_SUPERSEDED), `workspace_not_found` (agent_create/seat.py:47, workspace_slots.py:66), `invalid_request` (slot_assignment.py:47, chat_goal.py:182). workspaces 9 < agents 15: slot_assignment can import workspace_slots's. 3 lines. NEW.
- Workflow words in running-work: `GATE_FORGE_REJECTED` (dispatch_delivery/vocabulary.py:177) vs `DROP_REASON_FORGE_REJECTED` (dispatch_store/models.py:86), same feature, EXACT, 1 line. NEW.
- Cancel words `already_finished` and `not_running`: agent_chat_dispatch/local.py:93 `CANCEL_ALREADY_FINISHED` vs vocabulary/peer_call.py:91 `PEER_CANCEL_ALREADY_FINISHED`; builds/vocabulary.py:132 `CONTROL_REASON_NOT_RUNNING` vs peer_call.py:93. Covered by the cancel-outcome finding.
- Core context file names `("AGENTS.md","CLAUDE.md","GEMINI.md")`: agent_runtime/realm_kit/families.py:160 `CORE_CONTEXT_FILENAMES` ; agent_runtime/agents/profiles/profile_rebind_report.py:20 `_CORE_CONTEXT_NAMES` (EXACT, imports roots already; realm-kit 6 < agents 15) ; agent_runtime/agents/create/agent_duplicate.py:53-54 `_AGENT_FILES` repeats the three names inside a longer list ; workspace_slots.py:57 `DEFAULT_CONTEXT_FILES` and persona_slots.py:58 `OVERRIDE_TOGGLE_FILES` are two-name subsets. 2 lines go for the exact one. NEW.
- Operator-identity key tuples: agent_runtime/agents/subagents/params.py:15 `OPERATOR_IDENTITY_PARAMS` (install_id, workspace_id, persona_id, persona_instance_id, session_id, client_scope) ; work/boards/targets.py:18 `_KEYS` (persona_id, persona_instance_id, workspace_id, session_id) ; running_work/running/scoped.py:66 `SCOPE_KEYS` (session_id, persona_instance_id, workspace_id) ; and 21 more files carry 3-6 of these as literals (chats/sessions/persona_open_chat.py:85 `CREATE_CONVERSATION_METHOD_PARAMS` is rpc_methods/home.py:22 `ENSURE_PARAMS` plus idempotency_key and correlation_id; rpc_methods/chat.py:99; chats/sessions/mission_list.py:21; instance_history.py:42; console/drafts/service.py:31 already aliases `OPERATOR_IDENTITY_PARAMS`). NEAR: each is a different subset, no drift, but the set of "scope ids" has no name in vocabulary. keep: leave; name the six ids once in vocabulary and build subsets. ~6 lines. NEW.
- Chat role aliases: agent_runtime/chats/live_log/chat_live_log/lines.py:53-59 `_ROLE_BY_ALIAS` ; agent_runtime/chats/sessions/persona_chat_history/vocabulary.py:380-386 `WIRE_ROLES`. EXACT same five keys, values strings vs `MessageRole` (a StrEnum, so equal). lines.py's comment :44-50 says it avoids a vocabulary on purpose (W0-G5 arm c). Same feature (chats). Derive one from the other: lines.py `{k: v.value ...}`. 7 lines. NEW.

#### ROW_ENDINGS vs WRITE_BACKS (Verdict -> board write)
- copies: agent_runtime/work/boards/batch/row_endings.py:16-26 `ROW_ENDINGS` ; agent_runtime/work/boards/work_store/engine.py:158-163 `WRITE_BACKS` (+ arms :122-155) ; `_RESULT_DETAIL` :167-172 (same keys)
- same/different: NEAR. Both turn DONE/BLOCKED/STOPPED/FAILED into the same board effects with differently worded text:
  - DONE: engine collapses whitespace, caps at 4000, `Op.CLOSE` or release when repeating; batch passes `e.result or "done"` with commit, no cap, no repeat rule.
  - BLOCKED: engine "the agent asked no question" + " · Recommend: ..."; batch "the lane asked no question" and `recommend` as an arg.
  - STOPPED: "stopped — {reason or 'no reason given'}" in both (identical).
  - FAILED: engine "work run {id} ran out of time|ended without a readable work_report ({reason or 'no detail'}); re-claim to retry"; batch "batch lane ... ({reason or 'no detail'})" without "re-claim to retry".
- visible?: yes, board status text in the task file differs between a single-run ending and a batch-lane ending.
- callers: ROW_ENDINGS dispatcher.py:418,494; WRITE_BACKS engine.py:591. Both live.
- keep: unsure (same feature work 26). Owner's call whether lane wording must differ. ~10 lines if folded.
- already filed?: PARTIAL, end-state-target-map-2026-12-20.md:1292 only lists the file.

#### Realm revert: four per-family tables beside each other
- copies: agent_runtime/realms/revert/realm_revert_families.py:287-315 `FAMILY_ARMS` (10 families; fields apply, content_hash, baseline, refuse_door) ; agent_runtime/realms/revert/realm_revert_writes.py:102-108 `_ADOPT_ARMS` (5 families) and :358-365 `_HASH_ARMS` (6 families) ; agent_runtime/realm_sync/drift_items.py:148-159 `_BASELINE_KEY_OF` (10) ; agent_runtime/realm_sync/publish.py:694-702 `_BASELINE_FAMILY_OF_DRIFT` (7)
- same/different: NEAR. `FamilyArm` already has `apply` and `content_hash` columns (families.py:265-268, "None = realm_revert_writes._current_content_hash"), so per-family hash lives in two places: `FAMILY_ARMS[level|lens_recipe].content_hash` and `_HASH_ARMS`. `_ADOPT_ARMS` is what `_apply_store_row` dispatches to, i.e. the `apply` column's own sub-table. publish.py's drift->baseline-row map and `FAMILY_ARMS.baseline` (a sidecar name string) say the same thing in two spellings (OFFICE_ACTOR -> OFFICE vs "office"; PERSONA_DEFINITION -> PERSONA_CONFIG vs "persona_defs").
- visible?: no.
- keep: realm-sync (31) < realms (32): `FAMILY_ARMS` stays in realms, `_BASELINE_FAMILY_OF_DRIFT` stays in realm_sync; `_HASH_ARMS` rows move into `FamilyArm.content_hash`. ~10 lines.
- already filed?: NEW

#### CHARACTER_VERBS / _GENERATION_PARAMS / _FLAGS / _LONG_RUNNING
- copies: agent_runtime/agents/characters/verbs/operation.py:39-40 `CHARACTER_VERBS`, :49-61 `_FLAGS` ; agent_runtime/rpc_methods/characters.py:280 `_LONG_RUNNING`, :283-294 `_GENERATION_PARAMS`
- same/different: the ten verbs are spelled three times, plus the per-verb optional param names twice (`_FLAGS` lambdas read `p["image"]`, `p.get("note")`...; `_GENERATION_PARAMS` lists the same names, checked equal). `CHARACTER_VERBS` has ZERO production callers (only the agents door export agents/__init__.py:90 and its own definition): dead.
- keep: `_FLAGS` keys and `_GENERATION_PARAMS` keys are two tables of one verb set; drop `CHARACTER_VERBS` (2 lines) and let rpc_methods read `_FLAGS` keys. ~2 lines go (plus a dead export).
- already filed?: NEW

======================================================================
### NOT-DUP (one line each)
======================================================================
- operation.py/PullAction arm tables (board_sync.py:275 `_CARD_ARMS`, office_sync.py:607 `_ACTOR_ARMS`, persona_config_pull.py:470 `_PULL_HANDLERS`, persona_instance_sync/pull.py:517 `_ROW_ACTIONS`, profile_artifact_sync.py:386 `_ON_DECISION`, record_merge.py:120 `_SIDE_BY_ACTION`, flow_graph_sync.py:697 `_CANVAS_ARMS`): NOT-DUP, one dispatch per family keyed on the same 4-5 PullAction members with different handler functions (flow_graph has 4: no ARCHIVE_LOCAL, by documented design).
- edits/apply.py:100 `_SECTIONS` vs edits/contracts.py:39 `BODIES` vs `_PRECONDITIONS`/`_EDITS` (grammar/edits.py:204, writer.py:127), `ROW_INPUTS`/`_WRITES`, scheduler `_DEFECTS`/`_NEXT_FIRE`, `lens/feed._SOURCE_READERS` vs `lens/sources.SOURCE_READERS` (parse vs read per FeedKind; the feed one has PUSH), `_BASELINE_KEY_OF`: NOT-DUP, same enum keys, different value (handler/keys/validator). BODIES has Edit.FILE with no `_SECTIONS` row; admission.py:143 handles FILE separately (by design).
- `agents/profiles/profile_avatar.py:22 AVATAR_EXTENSIONS` {png,jpg,jpeg,webp} vs `chat_media/grammar.py:45 IMAGE_EXTENSIONS` (+gif,bmp): NOT-DUP, different rule (avatar upload subset).
- status code sets: provider_refusal_verdict {401,402,403,404,429}, refusal_pool {401,402,403,429} (documented: 404 is the model not the key), host_refusal `_REFUSAL_STATUSES` {401,403,404} == course_authoring.py:400 `_NOT_PERMITTED` {401,403,404} (EXACT pair, a different rule from the other two; realm-kit 6 < work 26: import it, 1 line, NEW).
- `_PUSH_REJECTED_TELLS` pair: see git finding above (drift).
- `agents/identity/persona_assignments/store.py:62 _WORKING_FIELDS` vs `persona_instance_prune_rules.py:51 _ACTIVITY_KEYS`: NOT-DUP (activity = 3 of the 5 working fields; different rules).
- `agents/identity/progress.py:23 _CHAT_TRACE_EVENT_TYPES` (3 types) vs `store/event_summary.py:41 OPERATOR_SUMMARY_EVENT_TYPES` (4): NOT-DUP, subset by purpose.
- `agents/subagents/params.py:16 SKILLS_OPERATIONS` {list,detail,history,lend} vs `chats/sessions/conversations/worker_skills.py:24 _OPERATIONS` {list,detail,history}: NOT-DUP, worker has no `lend` by design (comment: "read triple").
- `project_files/rules.py:29 WRITE_OPS` {write,patch,move,delete} vs `rpc_methods/agent_files.py:77 VIRTUAL_WRITE_VERBS` {patch,write,move}: NOT-DUP (delete absent: virtual files cannot be deleted).
- `running_work/running/builds/detect.py:74 EXE_NAMES` vs `flutter_argv.py:24 _FLUTTER_NAMES`: NOT-DUP (detect adds dart). `flutter_argv.py:28 _MODES` {debug,profile,release} vs `builds/vocabulary.py:111 BUILD_MODES` (+""): NEAR 1-line (same feature, flutter_argv imports from vocabulary? it does not; import it, 1 line, NEW).
- `agents/create/bundled_agents/__init__.py:29 __all__` vs `resolve.py:36 __all__`: NOT-DUP, export lists.
- `realm_sync/sync_repo.py:139 _ADOPT_REFUSAL_CODES`, `work/boards/work_store/brain_promotion.py:54 _ADOPT_REASONS`, `work/course/course_authoring.py:126 _ADOPT_REASONS`: NOT-DUP, three translations of `AdoptRefused.reason` into three different error vocabularies (the five reason words are documented once at workspaces/slots/git_remote_adopt.py:69, not as a constant; course lacks `push_failed`, so a push_failed adopt falls to the table default). Callers keyed by bare strings; if AdoptRefused gets a sixth reason, three tables need it.
- `running_work/dispatch/agent_chat/detached.py:311 _CANCEL_NEXT` vs cancel.py: see drift finding.
- `rpc_methods/local_inference.py:31/provider.py:86/speech.py:54`: see reason->code finding.
- `peer_calls/pair_call/*` `_FOREIGN`: see drift finding.
- `chat_turn/engine/mission_chat_tail_roster.py:64,66` vs console/hud/fields.py:33 and clarify_dismiss.py:44 ("capability", "clarify_dismissed"): chat-turn 21 > console 19 / chats 17: TAIL_CLARIFY_DISMISSED could import CHANGE_KIND_CLARIFY_DISMISSED (1 line, NEW); "capability" is a coincidence, skipped.

======================================================================
### F constants skipped (23 of 61, same word naming unrelated things)
======================================================================
'unavailable' x5, 'mission_chat' x4 (a skill-surface word spelled raw in 6 more places: prompt_observability/skills_context.py:134, skills_resolver.py:230, chats/console/operator_session_inspection.py:108, chats/sessions/queue_skill.py:31, agents/profiles/skill_readiness.py:75, agents/identity/persona_runtime.py:234: worth one `SKILL_SURFACE_MISSION_CHAT`, NEW, 6 literals), 'realm_sync' x2 (actor vs dirname), 'capability', 'interrupted', 'request_sent', 'superseded', 'unreachable', 'unreadable', 'codex_responses' (also raw in 9 providers/store files: a small API-mode vocabulary missing; api-mode sets repeat in connection_target.py:50, operator_gateway_door.py:108, transport_phase_trace.py:231), 'budget_exhausted', 'tools.builtin.files.tool' and 'agent_runtime.vocabulary.git_cmd' (module-path strings used to import: loop_tool_lifecycles.py:66,73 vs phone/file_tools.py:651 and vocabulary/host_tools.py:54; host_tools says "see loop_tool_lifecycles.GIT_COMMAND"; chat-tools 13 < phone 29 so phone could import; 2 lines, NEW), `__layer__` x4.

======================================================================
### Inline vocabulary tuples inside functions (grep on my own)
======================================================================
Method: AST scan of the fork scope (excluding manifest files and tests) for every string tuple/set/list of 2-12 members (any context: `in (...)`, `for x in (...)`, assignments) and clustering by shared members; plus a scan of `in`/`not in` comparisons on named constants. Result: the fork keeps almost NO status words inline. The exact repeated inline sets (3+ files) are only: {'.','..'} (6 files), {'', '.'} (4), {'http','https'} (4: lens/feed.py:125, messaging/platforms/serve_lane.py:126, realm_kit/realm_membership.py:178, workspaces/slots/workspace_slot_recipe.py:77), {'patch','write_file'} (3: chat_tools/generated_tree_teach.py:166, install_roots/namespace_config_guard.py:184, plugins/eternia-harness/__init__.py:264). All trivial. The repeated vocabularies that matter are key/field lists and a few status clusters. Top 15, with sites and whether a named constant already exists:

1. Scope-id keys (persona_id, persona_instance_id, session_id, workspace_id, install_id, client_scope, requested_by): 21 files, 33 literals, e.g. agents/subagents/params.py:15, chat_turn/engine/first_send_start.py:64, chats/sessions/operator_session_access.py:43,80, persona_open_chat.py:64,85, instance_history.py:42, mission_list.py:21, console/drafts/service.py:466, rpc_methods/chat.py:99, home.py:22, chat_send_params.py:105, work/boards/targets.py:18, running_work/running/scoped.py:66, realms/membership/realm_params.py:11. Named constant: only `OPERATOR_IDENTITY_PARAMS` (agents/subagents/params.py:15, re-exported via agents door; console/drafts/service.py:31 uses it). Nothing in vocabulary.
2. Token buckets (input/output/cache_read/cache_write/reasoning/total/prompt): 6 files (see drifted finding). Names exist (CALL_FIELDS, TOTAL_FIELDS, ...) but six separate ones; none shared.
3. Model route (provider, model, api_mode, base_url, api_key, reasoning_effort): 8 literals in 6 files: agents/identity/persona_assignments/independent.py:64,206, store.py:74,89, chat_turn/engine/operator_turn_runtime.py:301, chats/sessions/persona_chat_identity.py:109, vocabulary/event_contracts.py:259, vocabulary/model_choice.py:13. Constant: only vocabulary/model_choice.py:13 (the (provider, api_mode, base_url, default) one).
4. Truthy words {1,true,yes,on(,y,allow)}: 4-6 files (see drifted finding). Constant: upstream `utils.env.TRUTHY_STRINGS`; fork does not use it.
5. Agent working-state fields (active_run_id, current_assignment_id, current_task_id, goal_id): agents/identity/persona_assignments/store.py:62, summary.py:430, persona_instance_prune_rules.py:51, install_roots/namespace_seed/instances.py:52. Constant: `_WORKING_FIELDS` (private to store.py).
6. Agent edit text fields (display_name, current_chat_goal, goal_id): agents/identity/edits/admission.py:79, contracts.py:41, profile.py:30, vocabulary/event_contracts.py:259. No constant.
7. Realm/workspace row keys (id, name, realm_id, server_id, default_workspace_id, slug, sync): realm_sync/ledgers.py:41, workspace_admin/scope_activation.py:128,164, workspace_lists.py:45,50, hermes_cli/harness_parts/operation_result.py:152,154. No constant.
8. Hello foreign-credential fields: peer_calls x3 (see drifted finding). Constants exist x3, differ.
9. Discussion run end states {ended, failed, initializing, ending, open, paused, stopping}: discussions/contract.py:159, executions.py:47, room_display.py:115, run_store.py:378, service.py:256,340,348. Constant: contract.py:159 holds the full set; the others are inline subsets (discussions 23 is one feature, all can import).
10. Active run states {queued, running, stopping, indeterminate} and {assigned, needs_input, queued, running, waiting_on_proof, waiting_on_tool}: discussions/room_state.py:19, providers/local_llama/manager.py:33, setup.py:37, vocabulary/states.py:69. Constant: vocabulary/states.py:69 (the long one); the other three inline their own.
11. Failure statuses {blocked, failed, error, errored, crashed, timeout, needs_input}: chats/console/operator_channels/vocabulary.py:35,45, chats/sessions/mission_list.py:23, prompt_observability/skills_context.py:392, work/boards/work_store/schedule_store.py:53. Named constants exist only in operator_channels/vocabulary.py (module-private).
12. Finished-run outcomes {cancelled, failed, settled, deferred}: agents/identity/persona_assignments/summary.py:453, chat_tools/long_tool_calls.py:79, discussions/room_commands.py:55, room_state.py:20. long_tool_calls.py:79 has ROW_* constants; the rest inline.
13. Permission lane states {deferred, eager, unavailable, blocked}: chat_tools/permission_operations.py:88, prompt_observability/safe_views.py:365, hermes_cli/harness_parts/persona/inspect_commands.py:225, prompt_surface_accounting.py:96. No constant.
14. Local vs remote scope {local, remote}: providers/model_admission.py:45, realm_sync/holds.py:150, hermes_cli/harness_parts/parser/scope.py:285, surfaces.py:225,289. No constant (trivial).
15. Discussion commands {abandon, end, stop, answer, invite, remove, respond, retry, send}: discussions/room_commands.py:35, run_store.py:60, service.py:300. Constant: room_commands.py:35 holds the end/stop/abandon subset; run_store.py:60 inlines the full set.

Summary of vocabulary location: `agent_runtime/vocabulary/` already holds states.py, run_records.py, persona_records.py, peer_call.py, model_choice.py (and no module for scope ids, token buckets, RPC codes or truthy words); that is where the missing constants of items 1-5 belong.

======================================================================
### Summary (10 lines)
======================================================================
1. NEW findings: 31 blocks above (6 drifted, 25 exact/near duplicates); 2 PARTIAL (ROW_ENDINGS, checkpoint filenames); 0 fully ALREADY filed.
2. Drift with a caller-visible effect: `_CANCEL_NEXT` lacks `settled` (agent stop on a dead helper reads as a failure); `_FOREIGN` x3 differ (`call_attach` not refused on reverse lane); `USAGE_TOTALS` omits reasoning_tokens; course push-rejected tells lack `stale info`/`cannot lock ref`; `default_extras` truthy set lacks "on"; ROW_ENDINGS vs WRITE_BACKS board text differs.
3. Biggest by lines: reason->RPC-code tables (14), RPC error numbers (12 lines + about 70 bare-literal sites), env-var names/QA prefix (12), ROW_ENDINGS/WRITE_BACKS (10), realm revert per-family tables (10).
4. Total lines that go if all folded: about 150 (declaration lines only; about 90 literal sites also become names).
5. Top five: (a) reason->RPC-code tables 14, (b) RPC number constants 12 + 70 sites, (c) env names/QA prefix/runtime root 12, (d) ROW_ENDINGS vs WRITE_BACKS 10, (e) realm revert/drift family tables 10.
6. Feature order: every proposed import points down (vocabulary 1, install-roots 2, realm-kit 6, workspaces 9, chat-tools 13, chats 17, devices 18, running-work 22, work 26); the constants that cannot be imported across (agents->serve, chats->chat-turn, phone->vocabulary reverse) are called out, and for those the home is vocabulary (1).
7. Skipped: 4 `__layer__` groups (trivial), 23 F constants that are the same word naming unrelated states (listed).
8. Dead: `CHARACTER_VERBS` (agents/characters/verbs/operation.py:39) has no production caller outside its own export.
9. Biggest structural fact: the fork has almost no inline status tuples; its repeats are field-name lists and re-spelled constants that carry "pinned equal by a test" comments (outcome.py:136, qa_turn_overrides.py:39,42, mcp/lane.py:222, process_start.py:36, media_proxy.py:114): 6 places where a test is the only thing keeping two copies in step.
10. Out file: the sweep lane's scratch folder (not kept) out/3_tables_constants.md


# Appendix D. Utility helpers by job family

Helper output, unedited. Headings below are the helper's own.

## 4 utility helpers: same job, different code (fork scope, read-only)

Method: grep by job over the 1,757 fork .py files (agent_runtime/**, hermes_cli/harness_parts/**, hermes_cli/fork_install/**, plugins/eternia-*), then opened the bodies. "Callers" are `grep -w` reference counts inside fork scope with the def line removed (approximate, a name shared by two modules over-counts). Upstream = files in tests/fixtures/upstream_manifest.txt (utils/*, hermes_time, hermes_yaml, sqlite_support, agent/*).
"ALREADY (same-jobs yaml)" means docs/agent-runtime-harness/reference/fork-same-jobs.yaml (106 groups) names it; the COMMON.md-listed docs are cited first.

Fork-side owners that already exist (the "keep" targets below): `agent_runtime/vocabulary/serde.py` (write_json_atomic, write_text_atomic, read_json, read_json_dict, safe_id, safe_assignment_token, strict_int, positive_float, is_hex, canonical_json_sha256, create_exclusive), `vocabulary/clock.py` (now_iso, now_iso_micro, iso_timestamp, parse_iso_utc, elapsed_ms), `vocabulary/file_locks.py` (hold_file_lock, try_lock_exclusive), `vocabulary/git_cmd.py` (run_git), `vocabulary/yaml_io.py`, `install_roots/roots.py` (safe_path_token, is_windows_reserved_component, store_root), `store/file_io.py` (write_secure_json, read_json_object).

---------------------------------------------------------------------------
### FAMILY 1: atomic / private writes, JSON/YAML/JSONL read-write
---------------------------------------------------------------------------

#### Secure (0600 + fsync + Windows ACL) temp-file replace of a secret file
- copies: agent_runtime/store/file_io.py:154-198 write_secure_json ; agent_runtime/devices/gateway_tls.py:418-448 _write_private (+ :451-470 _write_public) ; agent_runtime/serve/registry/serve_auth.py:~199-228 (the empty-token heal: NamedTemporaryFile + chmod 600 + os.replace) ; agent_runtime/providers/auth_extensions.py:81-112 _write_rotation_state_file
- same/different: NEAR.
  - gateway_tls._write_private is write_secure_json's body line for line (NamedTemporaryFile prefix `.name.`, write, flush, fsync, `if os.name != "nt": os.chmod(handle.name, 0o600)`, prepare_windows_replace, os.replace, unlink on BaseException, narrow_windows_acl on nt) with the payload as bytes instead of `json.dumps(payload, ensure_ascii=False, default=str, indent=2)+"\n"`. Its docstring says it "carries R-D9 through the shared helper rather than a second copy" but the 30-line body is the second copy; only prepare/narrow are shared.
  - gateway_tls._write_public: same write, same fsync, no chmod, no prepare_windows_replace, no ACL narrowing.
  - serve_auth heal: same temp+chmod+replace but NO fsync, NO prepare_windows_replace, catches `Exception` (not BaseException) before unlink, writes `token + "\n"`.
  - auth_extensions: `os.open(tmp, O_WRONLY|O_CREAT|O_EXCL, S_IRUSR|S_IWUSR)` temp (0600 from creation), deliberately NO fsync (comment: 4 ms per Windows write on a hot path), publishes with upstream `atomic_replace`.
- visible?: no (bytes on disk identical; only crash-durability and the Windows ACL/rename-retry behaviour differ).
- callers: write_secure_json 2 (store/host_store/secret_files.py family + devices stores); _write_private 1 (gateway_tls.py own two call sites), _write_public 1, serve_auth heal 1, _write_rotation_state_file 1. None dead.
- keep: store/file_io.py write_secure_json, generalised to `write_secure_bytes(path, data)` (write_secure_json = dumps + that). gateway_tls and the serve_auth heal call it. auth_extensions: keep as is (deliberate no-fsync), or call upstream `atomic_write_text(path, payload, mode=0o600)` if the fsync cost is accepted: unsure.
- lines that go: ~70 (gateway_tls 31+20, serve_auth ~25 less 6 for the 3 new call lines)
- already filed?: NEW. (midsize-lower-one-job-read:76 lists file_io.py as "keep a secret file private" job but not this copy; same-jobs `secret-json-file-seam` covers lens/messaging, not gateway_tls/serve_auth.)

#### Minimal "write tmp then os.replace" (no fsync, no unlink-on-failure, fixed or pid tmp name)
- copies (13): install_roots/claude_code_release.py:69-76 _keep_release ; install_roots/namespace_manifest.py:89-94 write_manifest and :171-176 (origin back-fill) ; install_roots/namespace_seed/superseded.py:57-59 ; install_roots/machine_roots.py:318-320 ; install_roots/boot_code_identity.py:60-61 ; work/boards/work_store/brain_skeleton.py:114-119 _write_binding ; hermes_cli/fork_install/plugins_declared_cli_cache.py:131-145 write_cache ; hermes_cli/fork_install/version_info_cache.py:160-172 save ; hermes_cli/fork_install/kept_launcher_refresh.py:125-140 _replace_file ; chats/sessions/persona_chat_continuity/lease.py:152-153 _write_owner ; chats/sessions/conversations/process_index.py:100-104 ; running_work/running/builds/history.py:63-67 (trim) ; chats/history/checkpoint_reviewed_restore.py:412-421 _write_restore_receipt (this one fsyncs). Plus lens/undo.py:146-156 and providers/picker_policy.py:128-140 (NamedTemporaryFile + os.replace, no fsync) and project_files/writer.py:95-115 _put_file_whole (xb temp, keeps existing mode).
- same/different: NEAR. Owner `serde.write_text_atomic` (serde.py:414-440: NamedTemporaryFile in the destination dir, newline="" so LF on Windows, unlink on BaseException, no fsync) and `serde.write_json_atomic` (:395-411, indent=2, ensure_ascii=False, default=str, trailing "\n"). Differences per copy: tmp name (fixed `.tmp` / `.json.tmp` / `.carry.tmp` -> two writers collide; pid-suffixed in plugins_declared_cli_cache and version_info_cache; random in project_files/writer); error policy (claude_code_release, plugins_declared_cli_cache, version_info_cache, kept_launcher_refresh swallow OSError, the others raise; only namespace_manifest:171, plugins_declared_cli_cache, version_info_cache and kept_launcher_refresh unlink the temp); JSON spelling (`indent=2, sort_keys=True` in manifests; `indent=1` in the declared-cli cache; compact `separators=(",",":")` in event_rotation; none in claude_code_release/version_info_cache sort_keys only); text mode (write_text with default newline translation: CRLF on Windows for 9 of them, vs serde's LF-pinned).
- visible?: yes, on disk only: indentation/key order/newline of the JSON files (namespace.json, superseded marker, binding, caches) and CRLF vs LF on Windows. A fold that keeps each caller's json options changes nothing but the temp name and the CRLF.
- callers: serde.write_text_atomic 13 refs, serde.write_json_atomic ~83 refs (the dominant door). The 13 hand copies are 1 production caller each.
- keep: serde.write_text_atomic / write_json_atomic (add `indent/sort_keys/separators` pass-through to write_json_atomic first). Do NOT point them at upstream atomic_write_text: same-jobs `atomic-text-write` ("Not folded", mode 0o600 vs umask widening, mkdir_under_hermes_home) already rules that.
- lines that go: ~45 (13 copies x ~5 lines to 1-2 call lines, less the pass-through)
- already filed?: NEW. (same-jobs atomic-text-write is about serde vs upstream, not about these 13.)

#### Windows-contended os.replace retry loop
- copies: agent_runtime/store/event_rotation.py:296-315 _write_manifest (+ consts :72-73) ; upstream utils/files.py:227-265 atomic_replace
- same/different: NEAR. event_rotation retries `os.replace` 40 times x 5 ms on PermissionError only; upstream atomic_replace retries on winerror 5/32/33 with backoff, then in-place rewrite, plus EXDEV/EBUSY copy fallback and symlink preservation.
- visible?: no.
- callers: _write_manifest 1 (store/event_rotation.py). Not dead.
- keep: upstream atomic_replace (public): `tmp.write_text(...); atomic_replace(tmp, p)`. (auth_extensions.py:105 already does.)
- lines that go: 14
- already filed?: NEW.

#### Hand-rolled atomic writers in charsheet
- copies: agents/characters/charsheet/_support.py:37-66 write_json_atomic, write_bytes_atomic ; charsheet/revisions.py:293-332 _write_state, _copy_into ; charsheet/draft_lock.py:158-172 (the claim record write)
- same/different: NEAR to upstream utils.files.atomic_json_write / atomic_write_bytes (mkstemp beside, fsync, os.replace, unlink on BaseException). Differences: upstream also preserves mode/owner and uses mkdir_under_hermes_home; charsheet's `sort_keys=True, indent=2` equals atomic_json_write(..., sort_keys=True); `_copy_into` streams a file (shutil.copyfileobj) where upstream takes bytes.
- visible?: no.
- callers: _support writers 2 refs each; _write_state 3, _copy_into 1.
- keep: upstream atomic_json_write / atomic_write_bytes.
- lines that go: 66
- already filed?: ALREADY: big-features-one-job-read-2026-12-20.md:128-130 ("two hand-rolled atomic writers (`_support.py:34-67`, `revisions.py:293-329`, 66 lines)").

#### Lenient "read JSON object, default on any fault" (inline copies)
- copies: owners serde.py:504-512 read_json_dict (utf-8, None) ; store/file_io.py:145-157 read_json_object (= upstream read_json_or_empty, utf-8-sig, {}) ; store/json_document.py:30-38 read_versioned_document ; plus 92 inline `json.loads(path.read_text(...))` blocks with `except (OSError, ValueError)` in fork scope, of which the pure "object or default" ones include: store/parse_cache.py:92-100 _read_disk_entries ; chat_turn/engine/chat_turn_reservations.py:183 ; chats/sessions/session_control_store.py:23 ; messaging/platforms/{bindings.py:119,operators.py:98,refused.py:58} ; work/boards/work_store/until_done.py:87,106 ; install_roots/machine_roots.py:218 ; install_roots/namespace_seed/superseded.py:36 ; install_roots/namespace_manifest.py:100,165 ; providers/auth_extensions.py:53 ; realm_kit/sync_state.py:43 ; workspaces/slots/workspace_slots.py:131,380 ; prompt_observability/context_store.py:205,228,250,368,396.
- same/different: NEAR. Encoding: 24 of the 151 `json.loads(...read_text)` sites read `utf-8-sig` (BOM-tolerant), the rest `utf-8` (a BOM file reads as corrupt -> default). Default: `{}` / None / empty versioned doc. Some also treat a non-dict as default, some let it through.
- visible?: yes for BOM files only (Windows-editor-saved JSON): read as valid by utf-8-sig callers, as corrupt by the others.
- callers: read_json_dict 10, read_json_object 7, read_json 46.
- keep: serde.read_json_dict made BOM-tolerant (this is the filed upstream swap read_json_or_empty).
- lines that go: ~60 (about 20 inline copies x 3 lines), more if the 92 are all folded.
- already filed?: ALREADY (partial): big-features-one-job-read-2026-12-20.md:302 (`serde.read_json_dict` against `read_json_or_empty`); same-jobs `lenient-json-object-read` (Done for file_io only). The inline copies are NEW.

#### Read a YAML file as data, None/{} on OSError/UnicodeDecodeError/YAMLError
- copies: realm_families/flow_graph_sync.py:391-394 ; realm_families/persona_instance_sync/sidecars.py:182-190 ; realm_families/persona_config_pull.py:278-281 ; realm_sync/persona_artifacts.py:436-439 (reads bytes, decode) ; install_roots/anchor_config.py:158-161 ; (providers/local_llama/config.py:229-233 is the same read but RAISES LocalLlamaError: not the same contract)
- same/different: NEAR. 4 of 5 are `yaml_io.load(path.read_text(encoding="utf-8"))` inside `except (OSError, UnicodeDecodeError, yaml_io.YAMLError)`; return differs: `{}, "unreadable"` (flow_graph_sync, sidecars: absence vs unreadable matters), `None` (persona_config_pull), `continue` (persona_artifacts), `{}` (anchor_config).
- visible?: no.
- callers: 1 each.
- keep: a `yaml_io.load_file(path) -> (data, ok)` helper in vocabulary/yaml_io.py (it already has dump_to). Unsure of exact shape because the callers distinguish "missing" from "unreadable".
- lines that go: ~15
- already filed?: NEW. (same-jobs `raw-config-yaml-read` is about config.yaml reads.)

#### JSONL append
- NOT-DUP: terminal_envelope/receipts.py:110 _append_jsonl (returns bool, sort_keys), chats/live_log/chat_live_log/files.py:278 _append_line (rotates first, notes failure), running/builds/history.py:61 (trim), skills/review_changes.py:77, builds/control.py:261: each owns a different failure contract; the shared part is `with path.open("a") as h: h.write(json.dumps(x)+"\n")`, idiom, ignore.

#### YAML write
- single: agent_runtime/vocabulary/yaml_io.py (dump/dump_to over hermes_yaml). Two bypasses: agents/create/agent_profile_create.py:76 and agents/create/bundled_agents/sort_existing.py:123 call `write_text(yaml_io.dump(...))` instead of `yaml_io.dump_to` (idiom, 1 line each, lines that go: 2).

---------------------------------------------------------------------------
### FAMILY 2: locks
---------------------------------------------------------------------------

#### Non-blocking byte-0 file lock with a deadline poll
- copies: vocabulary/file_locks.py:116-153 hold_file_lock (the owner) ; chat_turn/engine/mission_chat_turns/storage.py:158-198 try_session_lock ; chats/sessions/persona_chat_continuity/lease.py:121-137 _acquire (over the fd pair try_lock_fd/unlock_fd, file_locks.py:166-187) ; install_roots/namespace_admin.py:100-125 busy_reason and _exclusive (single try, no poll)
- same/different: NEAR.
  - try_session_lock: re-implements the deadline loop (`deadline = monotonic()+max(timeout,0)`, `try_lock_exclusive`, sleep `_LOCK_POLL_SECONDS`) but catches `(LockUnavailable, OSError)`, so a REAL fault (EIO, EBADF) is read as "lock busy" and yields acquired=False -> SKIPPED_LOCK_TIMEOUT; hold_file_lock re-raises real faults unwrapped. It yields a bool instead of raising, and has no same-thread reentrancy refusal.
  - lease._acquire: same loop over a raw fd, catches bare OSError, polls 0.01 s, raises PersonaChatBusyError after reading the owner file. try_lock_fd/unlock_fd (22 lines) are a second copy of try_lock_exclusive/unlock without the 1-byte padding and without errno translation.
  - namespace_admin: two single-shot try/unlock sites over try_lock_exclusive; fine, already on the owner.
- visible?: try_session_lock: yes in the rare fault case (a turn is skipped with the lock-timeout outcome instead of an error). lease: PersonaChatBusyError wire code `chat_busy` unchanged by a fold.
- callers: hold_file_lock 9 (via locks.py _file_lock ~23 named locks, registration, etc.); try_session_lock 3; lease _acquire 1; try_lock_fd/unlock_fd 3 (all in lease.py).
- keep: hold_file_lock. try_session_lock becomes `try: with hold_file_lock(path, timeout_seconds=t): yield True; except HarnessLockUnavailable: yield False` (needs care: body exceptions must not be caught). lease can open a handle and use hold_file_lock; then try_lock_fd/unlock_fd go. Unsure on lease because it releases in a fixed order (unlink owner, unlock, close) with warnings.
- lines that go: ~36 (try_session_lock loop ~14, try_lock_fd/unlock_fd 22)
- already filed?: NEW. (file_locks.py docstring says "Program §4 names the other copies that fold here"; no row names try_session_lock/try_lock_fd today.)

#### O_EXCL lock FILE with a stale-age break (no kernel lock)
- copies: install_roots/anchor_config.py:237-272 _acquire_lock (+ :215-218 consts) ; skills/queued.py:31-92 _try_queue_lock/_cleared_stale_queue_lock/_wait_for_queue_lock/_queue_lock ; hermes_cli/fork_install/bytecode_sweep.py:146-178 _claim_lock/_break_if_stale ; chats/live_log/chat_live_log/files.py:129-172 _with_claim (claim file doubles as the temp) ; agents/characters/charsheet/draft_lock.py:135-172 _claim (JSON holder record, 45-minute ceiling) ; (work_store/worktrees.py:187-206 _heal_lock is git's index.lock: not the same)
- same/different: NEAR. Common core: `os.open(path, O_CREAT|O_EXCL|O_WRONLY)`, write pid, on FileExistsError check `mtime` age against a ceiling, unlink and retry once, unlink on exit. Differences: stale ceiling (anchor_config 30 s, queued 30 s but only broken after the wait runs out, bytecode_sweep LOCK_STALE_SECONDS, live_log _CLAIM_STALE_SECONDS, draft_lock 45 min); wait (anchor_config 2 s poll 0.02 then proceeds UNLOCKED, queued 3 s poll 0.025 then TimeoutError, bytecode_sweep none -> CONTENDED enum, live_log waits for publication, draft_lock none -> DraftBusy); file mode (0o600 / 0o644 / default); body (pid / "pid time" / JSON holder).
- visible?: no (private lock files). draft_lock's holder JSON is read by the launcher `next` hint (CLI output) so that one stays.
- callers: 1 each.
- keep: hold_file_lock (kernel lock: no stale ceiling needed, nothing left behind after a crash). anchor_config, skills/queued fold cleanly (timeout_seconds 2.0 / 3.0). bytecode_sweep: unsure (runs in hermes_cli boot, may avoid importing agent_runtime.vocabulary). live_log and draft_lock: keep (claim = temp file, holder record).
- lines that go: ~90 (anchor_config 36, queued 62 less call lines; bytecode_sweep 33 only if the boot import is acceptable)
- already filed?: NEW.

#### Named lock wrappers (idiom, ignore)
- store/file_io.py:202-259 store_lock, devices/serve_gateway_auth/store.py:158-185 store_lock, peer_calls/grants.py:133 _lock, peer_calls/reverse_lane/accepts.py:187 _lock, realm_kit/document_family.py:251 _lock, store/locks.py (23 named locks): all one-line `_file_lock(<path>, timeout)`; the 50-line docstring on file_io.store_lock is the only weight. Idiom, ignore.

#### In-process keyed lock (dict of threading locks)
- single: agent_runtime/lens/store_schema.py:24-37 _LOCKS/_lock_for (the only dict-of-locks in fork scope).

---------------------------------------------------------------------------
### FAMILY 3: time, ids, slugs, id validators
---------------------------------------------------------------------------

#### "Now as an ISO string", offset spelling (`+00:00`), micro or seconds
- copies (EXACT groups): `datetime.now(UTC).isoformat()` : agents/characters/charsheet/_support.py:34 utc_now ; chats/workspace_shared/workspace_chat_export.py:336 _now ; install_roots/install_identity.py:277 _now ; workspaces/slots/workspace_slot_setup.py:103 _now ; workspaces/slots/workspace_slots.py:84 _now_iso. `datetime.now(UTC).isoformat(timespec="seconds")` : install_roots/namespace_admin.py:81 _now ; messaging/platforms/verbs.py:41 _now ; workspaces/slots/slot_worktrees.py:44 _now. NEAR to that: agents/characters/charsheet/draft_lock.py:103 _utc_now (seconds + Z) and install_roots/process_stamp.py:334-342 _now/_iso (epoch -> ms + Z).
- same/different: EXACT within each group; NEAR to vocabulary/clock.py now_iso (:118, ms, `Z`) and now_iso_micro (:128, µs, `Z`): the spelling `+00:00` vs `Z` and the precision differ.
- visible?: yes if the stamp is stored/sent: `+00:00` vs `Z` and seconds vs micro are on disk and in some wire rows (`created_at`). Folding to now_iso changes the string; each caller's reader (parse_iso_utc accepts both) tolerates it, but an equality compare against an old file would not.
- callers: _now 45 refs in total across the files (each module 1-6).
- keep: vocabulary/clock.py; add `now_iso_seconds()` and `now_iso_offset()` spellings only if the on-disk form must not change, else fold on now_iso/now_iso_micro and accept the `Z` change.
- lines that go: ~24 (8 two-line defs + blank lines)
- already filed?: PARTIAL ALREADY: same-jobs `iso-stamp-to-the-second` (dispatcher._stamp, BatchEngine._stamp, schedule_store._stamp). The 8 above are siblings not in that group: NEW.

#### "Now as ISO" through hermes_time.now() with `.replace("+00:00","Z")`
- copies: agents/create/agent_create_reservations.py:353 _timestamp ; chats/sessions/persona_chat_mints.py:243 _timestamp ; chat_turn/engine/chat_turn_reservations.py:578 _timestamp ; chat_turn/engine/chat_root_send_queue.py:334 _timestamp (`now().astimezone(UTC)...`) ; chat_turn/engine/chat_turn_settles.py:626-633 _iso/_timestamp (`astimezone(UTC)`)
- same/different: NEAR, with a real defect. `hermes_time.now()` returns the CONFIGURED zone (else server-local), so `now().isoformat().replace("+00:00","Z")` only produces `Z` when the zone happens to be UTC. The three without `astimezone(UTC)` (agent_create_reservations, persona_chat_mints, chat_turn_reservations) write e.g. `2026-12-20T09:00:00.123456-05:00` on a non-UTC host; the two with `astimezone(UTC)` write `...Z`. vocabulary/clock.now_iso_micro is the UTC-always µs `Z` stamp (it also uses a seam? no: `datetime.now(UTC)`; tests pin `now` through hermes_time, which is why these exist).
- visible?: yes: receipt/record stamps on disk differ by host zone for 3 of 5; any reader that parses them with parse_iso_utc is fine, any reader that string-compares or sorts them mixes `Z` and `-05:00` rows.
- callers: 18 refs.
- keep: clock.now_iso_micro (add a `now=` seam parameter if the tests need pinning).
- lines that go: ~15
- already filed?: NEW.

#### Epoch seconds -> ISO string
- copies: install_roots/process_stamp.py:338-339 _iso (ms, Z) ; launcher_supervision/game_watch.py:77-78 _iso (µs, +00:00) ; running_work/running/rows.py:37-47 _iso (`""` for bad/<=0, +00:00, never raises) ; vocabulary/clock.py:84-110 iso_timestamp (the owner: µs, Z, None for bad, accepts ms epoch)
- same/different: NEAR: precision, offset spelling, failure value (`""` vs None vs raises OverflowError/OSError in game_watch and process_stamp).
- visible?: yes for the string spelling (running rows reach the Launcher as `started_at`); no for failure value.
- callers: _iso 31 refs (name shared).
- keep: clock.iso_timestamp.
- lines that go: ~12
- already filed?: NEW. (same-jobs `iso-stamp-to-epoch` is the reverse direction.)

#### Elapsed milliseconds since a monotonic reading
- copies: vocabulary/clock.py:35-47 elapsed_ms (owner; `None` when not a number, clamps at 0, time.monotonic) ; chat_turn/engine/profile_runner/status.py:27-28 _elapsed_ms (**time.perf_counter**) ; chat_turn/engine/mission_chat_turn_context.py:119-128 _elapsed_ms (monotonic, `float(started)`) ; hermes_cli/fork_install/bytecode_sweep.py:212-213 _elapsed_ms ; chat_tools/long_tool_calls.py:550-551 _elapsed_ms(call) ; plus ~22 inline `int(max(0.0, time.monotonic() - started) * 1000)` (tool_heartbeat.py:138,204, chat_frame_tools.py:156, chat_actor_boot_pass.py:66, persona_prewarm.py:329,370,377, persona_chat_actor_prewarm.py:270,298,396,403, harness_parts/entry.py:95, verify_commands.py:152, serve_process/request_pool.py:223, drain.py:84, instance_write_spans.py:59, boot_timeline.py:131, attempt.py:40 ...)
- same/different: NEAR. Only status.py differs in clock (perf_counter: not mixable with a monotonic `started`); the rest differ only in returning 0 vs None for a bad input and `int(max(0,x)*1000)` vs `max(0,int(x*1000))` (same value).
- visible?: no.
- callers: elapsed_ms 47 refs; the named copies 13.
- keep: clock.elapsed_ms.
- lines that go: ~12 (the 4 named defs; inline ones become calls, no saving)
- already filed?: NEW.

#### `_utc_now() -> datetime` test seam
- idiom, ignore: lens/poller.py:91, lens/trigger.py:130, chat_turn/record/patch_diff_artifacts.py:64, work/boards/wire.py:19 (each `return datetime.now(UTC)`; two lens twins). 8 lines.

#### Elapsed-seconds / age: NOT-DUP
- running/rows.py:86 elapsed_seconds and observability/health.py:435-452 _age_seconds take explicit `now`; different inputs.

#### Id sanitizers: `safe_assignment_token` re-spelled inline
- copies: vocabulary/serde.py:537-542 safe_assignment_token (alnum + `_-.`, trim `._-`, [:120], "") ; chats/sessions/transcript_order.py:107-112 `_token` (EXACT body) ; chat_turn/engine/mission_chat_turns/storage.py:222-225 (same keep set, trim `._-`, [:_SESSION_KEY_PREFIX_MAX]) ; chats/sessions/persona_chat_continuity/lease.py:111 _root_stem (keep `_.-`, [:80], no trim) ; office/defaults.py:188-189 (keep `_.-`, trim `._`, fallback "actor", then sha1 tail) ; chat_turn/engine/turn_activity.py:337 (keep `-_.:`, no trim, [:120]) ; owners: install_roots/roots.py:50-62 safe_path_token (keep `_.-`, trim `._`, [:120], fallback "item") ; serde.py:379-392 safe_id (keep `_.:-`, trim `._:-`, None)
- same/different: transcript_order._token is EXACT to safe_assignment_token. The others are NEAR: they differ in kept characters, which characters are trimmed, the cap, and the empty fallback. safe_assignment_token vs safe_path_token differ ONLY in the trim set (`._-` vs `._`) and fallback.
- visible?: yes for the on-disk file/dir names: a key beginning or ending with `-` is `abc` under safe_assignment_token and `-abc` under safe_path_token, so folding those two renames files (orphans existing ones). transcript_order._token is not on disk (a stream id); fold is safe there.
- callers: safe_assignment_token ~326 refs, safe_path_token ~179, safe_id ~54.
- keep: serde.safe_assignment_token for transcript_order and storage.py:224 (same set). Do not merge safe_assignment_token with safe_path_token: unsure/no (same-jobs `safe-id-token` is "Done", two look-alikes kept on purpose, but safe_assignment_token was not discussed there).
- lines that go: ~10 (transcript_order 7, storage 3)
- already filed?: PARTIAL ALREADY (same-jobs `safe-id-token`, Done for tool_turn_history and mission_chat_steer). transcript_order and storage.py copies are NEW.

#### Name -> slug
- copies: agents/characters/charsheet/_support.py:23-27 slugify ; agents/create/agent_duplicate.py:96-97 _slug ; store/base.py:37-39 _slugify ; chat_turn/engine/repo_context.py:380-382 _safe_repo_label ; mcp/environment.py:62-70 _normalize_mcp_env_server_name ; work/boards/work_store/tasks.py:102-118 new_task_slug (word-based, different job) ; upstream agent/pet/store.py:168 slugify
- same/different: NEAR. All `re.sub(r"[^a-z0-9]+", sep, text.lower()).strip(sep)` with separator `-` or `_`, cap (none / 48 / 80), fallback ("character" / "agent" / "item"; upstream "pet"), casefold vs lower. _safe_repo_label keeps `._` and mixed case; mcp env name uppercases: those two are different jobs.
- visible?: charsheet slug is a directory name on disk and a wire field; changing the fallback "character" -> "pet" is visible only for an all-symbol name.
- callers: charsheet.slugify 5, _slug 1, _slugify 3.
- keep: upstream `agent.pet.store.slugify` for the charsheet copy (filed); the other two keep (different separator/cap).
- lines that go: 5 (charsheet only)
- already filed?: ALREADY: big-features-one-job-read-2026-12-20.md:130-131 (`_support.slugify` against public `store.slugify`). _slug/_slugify pair: NEW, low value (differ in separator and cap).

#### Windows reserved device names
- copies: install_roots/roots.py:64-92 is_windows_reserved_component (owner; com1-9/lpt1-9, stem = text before first `.`, strip + rstrip(".") + lower) ; install_roots/namespace_layout.py:117 + :171 `_WINDOWS_DEVICE = con|prn|aux|nul|com[0-9]|lpt[0-9]` (fullmatch on the whole id) ; providers/local_llama/setup.py:57 regex `(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?` per path part ; workspaces/slots/workspace_slot_clone_home.py:49-50,74 `_WINDOWS_RESERVED` frozenset (com1-9/lpt1-9; `lower().split(".",1)[0]` with NO strip of trailing dots/spaces) ; agents/characters/charsheet/revisions.py:71-75,103,116 `_RESERVED_NAMES` (includes com0/lpt0) ; (realm_kit/sync_admission.py:185 and store/ledgers.py:72 already call the owner)
- same/different: NEAR. com0/lpt0: refused by namespace_layout and revisions, accepted by the owner. Stem rules differ (the owner strips trailing dots/spaces; clone_home does not, so `"con "` passes it).
- visible?: yes for namespace_layout (INVALID_ID refusal wire reason on `com0`) and for clone_home folder names; fold with the owner widened to com0/lpt0 keeps all refusals and adds com0/lpt0 to the others.
- callers: owner 2 (+1 re-export); copies 1-2 each.
- keep: roots.is_windows_reserved_component (add com0/lpt0).
- lines that go: ~16
- already filed?: NEW.

#### 32-hex lane/call id (mint + shape)
- copies: peer_calls/pair_call/envelope.py:38 ID_PATTERN + :45-46 mint_id ; peer_calls/reverse_lane/lanes.py:56 LANE_ID_PATTERN + reverse_lane/dialer.py:108 `secrets.token_hex(16)`
- same/different: EXACT (`^[0-9a-f]{32}$`, `secrets.token_hex(16)`).
- visible?: no.
- callers: ID_PATTERN 3, LANE_ID_PATTERN 3 (lanes.py:104,165).
- keep: pair_call/envelope.py (lowest feature both can import is peer_calls); import into reverse_lane.
- lines that go: 4
- already filed?: NEW.

#### Wire-id shape regexes (`[A-Za-z0-9_.:-]{1,N}`)
- copies: agents/identity/progress_payload.py:44,57 (64 / 128) ; chat_turn/engine/profile_runner/tool_payloads.py:530 (64) ; chats/sessions/persona_chat_history/trace_rows.py:226 (200) ; chats/sessions/session_lineage_stamp.py:157 (200) ; chat_turn/engine/agent_commit_attribution.py:37 (lead alnum, 200) ; discussions/definitions.py:22 (lead alnum, 128) ; observability/turn_context_timing.py:23 (160) ; board/models.py:121 (160) ; work/boards/work_store/scheduler.py:49 KEY (120) ; work_store/writer.py:56 REQUEST_ID (200) ; store/correlation_ids.py:31 (unbounded)
- same/different: NEAR: same character class, different caps and leading-char rule.
- visible?: yes: which wire ids are accepted or refused (error code) changes if caps are unified.
- callers: 1-3 each.
- keep: unsure (a `wire_id(max_len, lead_alnum)` factory in vocabulary; no fold of the caps).
- lines that go: ~10, risk > gain.
- already filed?: NEW. Low priority.

#### Hex-digest shape (`[0-9a-f]{64}`) vs serde.is_hex
- copies: chats/history/checkpoint_reviewed_restore.py:134,334,425,501,512,540 ; chats/sessions/conversation_owner.py:24 ; lens/store_owner.py:35 ; (`sha256:` + 64: agents/profiles/profile_avatar.py:116,152, agents/characters/character_assignment.py:93) vs vocabulary/serde.py:585-595 is_hex(text, length) (5 users)
- same/different: EXACT job; regex fullmatch on a possibly-None (`operation_id or ""`) vs is_hex on a str.
- visible?: no. callers: as listed. keep: serde.is_hex. lines that go: ~0 net (inline expressions), 11 sites.
- already filed?: NEW (same-jobs `hex-digits` is the char set only).

---------------------------------------------------------------------------
### FAMILY 4: path builders and path safety
---------------------------------------------------------------------------

#### "Resolved path lies under root"
- copies: agents/profiles/profile_avatar.py:51,126,156 ; agents/identity/persona_assignments/independent.py:46 ; realm_sync/holds.py:104 ; skills/review_gate.py:61 ; skills/view_result.py:76 ; lens/artifacts.py:158-166 resolve_inside ; install_roots/namespace_layout.py:195-198 is_inside (string compare, platform case-fold) ; project_files/reader.py:41-52 resolve_within_root (os.path.realpath strict, string prefix) ; upstream utils/path_containment.py is_within(path, root, resolve=True) and utils/path_safety.py validate_within_dir
- same/different: NEAR. The six `x.resolve().is_relative_to(root.resolve())` are is_within(resolve=True). Differences: is_within returns False on OSError/RuntimeError, the inline form lets OSError out; is_inside case-folds on Windows (is_within does not); resolve_within_root is `realpath(strict=True)` and raises OSError for a missing path, which is its contract.
- visible?: no (refusal either way); Windows case-fold only for is_inside.
- callers: is_inside 6, resolve_within_root 6, resolve_inside 1.
- keep: utils.path_containment.is_within(resolve=True) for the six inline sites; keep is_inside and resolve_within_root.
- lines that go: ~6 (sites become calls; no net saving)
- already filed?: PARTIAL ALREADY: same-jobs `path-containment` (Done for registry._is_under, clone_home._under_folder, game_watch._inside_folder). These six are NEW.

#### Runtime root / profile home / workspace folder lookups
- single: install_roots/roots.py:12-22 store_root (with the three thin wrappers boot_greeting.py:37, store/event_rotation.py:93, process_index.py:79 -> idiom); profile home = agents/profiles/profile_context.py:244 profile_home_for_token (realm_families/profile_artifact_sync.py:289 is a one-line forwarder); skills/review_words.py:46-76 _profile_homes/_home_of is its own listing (NOT-DUP: lists, not resolves). No second folder-lookup implementation found.

---------------------------------------------------------------------------
### FAMILY 5: text helpers, coercion, env flags
---------------------------------------------------------------------------

#### Collapse whitespace + mask secret assignments + bound with an ellipsis
- copies: running_work/running/rows.py:18-34 bounded_operator_text(value, limit) ; vocabulary/build_unknowns.py:74-87 redact_evidence (limit EVIDENCE_LIMIT=200) ; agents/identity/persona_templates/rows.py:~242-263 _safe_text (limit 500, replacement `[redacted secret]`, `None` for non-str/empty, `f"{text[:497]}…"`) ; vocabulary/redaction.py:645-651 clip_display_text (adds mask_local_paths + scrub_secret_values, uses `...`) ; chat_turn/engine/chat_text.py:9-12 redact_persona_chat_text (no collapse, no bound, `\1: [redacted]`) ; board/summary.py:47-58 _mask_board_secrets (adds mask_known_key_shapes)
- same/different: build_unknowns.redact_evidence == bounded_operator_text(value, limit=200) (EXACT; its docstring says "the same ruling"). persona_templates._safe_text: NEAR (None vs "", `[redacted secret]` vs `\1: [redacted]`, 500). The others are different rulings (paths masked, whole-key shapes).
- visible?: persona_templates: yes (row text on the Launcher: replacement text and None). build_unknowns/rows: no.
- callers: bounded_operator_text 87 refs; redact_evidence 2.
- keep: running_work/running/rows.py bounded_operator_text? it sits in running_work; lowest common is vocabulary: move it to vocabulary/redaction.py next to clip_display_text.
- lines that go: 12 (redact_evidence 14 lines to 2)
- already filed?: PARTIAL ALREADY: same-jobs `display-text-sanitizers` lists persona_templates/rows._safe_text. build_unknowns.redact_evidence vs bounded_operator_text: NEW.

#### Clip to N chars with an ellipsis
- copies (16): chat_tools/downstream_schema.py:90-91 _clip (`[:cap-1].rstrip()+"…"`) ; chat_turn/engine/chat_root_send_queue.py:248-250 _preview (collapse + `[:N-1]+"…"`) ; chats/sessions/persona_chat_continuity/bounds.py:186-190 _truncate (marker constant, rstrip) ; agents/identity/progress_payload.py:175,182 (`[:497]…`, `[:237]...`) ; chat_turn/engine/profile_runner/tool_payloads.py:342,558 (`[:237]...`, `[:497]…`) ; chat_turn/engine/profile_runner/operator_redaction.py:317 ; chat_turn/engine/profile_runner/dispatch_payloads.py:37 (`[:89]…`) ; chat_turn/engine/mission_chat_turns/plan_fields.py:51 ; chats/sessions/persona_chat_continuity/clarify_tickets.py:337 ; store/event_summary.py:144 (`[:limit-3]...`) ; vocabulary/operator_view.py:121,159 ; vocabulary/build_unknowns.py:86 ; running/rows.py:33 ; skills/search.py:77 (`[:limit-3]...`) ; vocabulary/redaction.py:645 clip_display_text (`[:limit-3]` + ellipsis arg)
- same/different: NEAR. Ellipsis char (`…` U+2026 vs `...`), cut width (limit-1 vs limit-3 vs hard-coded 497/237/89), `.rstrip()` or not, whitespace collapse or not. The visible length of the result differs by 0-2 chars.
- visible?: yes at the edge: truncated text on the wire/CLI changes by the ellipsis spelling and 2 chars if unified.
- callers: one site each.
- keep: no owner for the plain case; clip_display_text scrubs, safe_text (serde.py:238) cuts without a mark. A `vocabulary.clip(text, limit, ellipsis="…")` would take 12 of the 16 one-liners. Unsure: the one-liners are idiom, the saving is ~20 lines and a visible 1-2 char change.
- lines that go: ~20
- already filed?: NEW.

#### Redact-with-fallback wrappers (agent.redact.redact_sensitive_text)
- copies: chat_tools/long_tool_calls.py:335-343 _bounded_redacted ; chat_tools/mcp_job_wake.py:341-347 _redacted_tail ; chat_turn/engine/chat_turn_settles.py:330-346 _scrubbed ; chats/sessions/persona_chat_continuity/bounds.py:181 (lambda with force=True)
- same/different: NEAR and OPPOSITE failure direction: long_tool_calls and mcp_job_wake `except Exception: return text` (fail OPEN: raw text goes out if the redact import fails); chat_turn_settles `except Exception: return None` with force=True (fail CLOSED). Bounds differ (`text[:_RESULT_CHARS] + "… [truncated]"` head vs `tail[-_TAIL_CHARS:]` tail).
- visible?: no in normal operation; a redactor import fault would leak in 2 of 3.
- callers: 1-5 each.
- keep: unsure; at least make the two fail-open copies fail closed like settles (a fix, not a fold).
- lines that go: ~10
- already filed?: NEW.

#### Strip ANSI
- single: upstream utils/text.strip_ansi, wrapped once in chat_turn/engine/tool_heartbeat.py:87-92 (try/except). No fork regex.

#### Strict number / int coercion ("a bool is not a number")
- copies: launcher_supervision/contract.py:55-56 _int ; chat_tools/mcp_progress_relay.py:411-414 _number ; running_work/running/lanes_build.py:375-376 _number ; chat_turn/engine/run_budget.py:454-464 _as_number ; chat_turn/engine/mission_chat_turn_timing.py:222-232 _timing_int ; observability/turn_timing_census.py:65-70 _int ; agents/subagents/history_projection.py:15-16 history_number ; chat_tools/tool_permissions.py:355-362 _optional_int ; realms/membership/realm_adopt.py:113-117 _nonnegative_int ; store/event_rotation.py:153-157 _as_int ; owners serde.py:294-361 safe_int, non_negative_int, strict_int, positive_int, positive_float
- same/different: NEAR. `strict_int` (bool -> None, int(value) never raises) matches launcher _int except it also coerces strings ("7" -> 7) where launcher's accepts only real ints; lanes_build/mcp_progress `_number` is float-of-int/float rejecting bool (no owner); run_budget `_as_number` adds NaN/inf rejection and accepts <=0 (positive_float requires >0); realm_adopt/event_rotation `max(0, int(value or 0))` is non_negative_int with a 0 default.
- visible?: launcher contract (`seq`/`pid` accept strings after a fold: wire acceptance widens); others no.
- callers: 1-6 each; strict_int 5, positive_float 12.
- keep: serde (strict_int, non_negative_int, positive_float); a `finite_number` for _number/_as_number is missing. Unsure for launcher _int (wire strictness).
- lines that go: ~12
- already filed?: PARTIAL ALREADY: same-jobs `saved-exit-code` (strict_int). These are NEW.

#### Env flag readers
- copies: store/events.py:103 `str(os.environ.get(NAME,"")).strip().lower() in {"1","true","yes","on"}` ; hermes_cli/fork_install/default_extras.py:42 (`("1","true","yes")`, no "on") ; chats/sessions/chat_session_policy.py:44-49 (`+ "allow"`) vs upstream utils/env.py:20 env_var_enabled
- same/different: events.py:103 is EXACT to env_var_enabled; default_extras NEAR (no "on", so `HERMES_DISABLE_LAZY_INSTALLS=on` is ignored today); chat_session_policy NOT-DUP (accepts "allow", reads a passed mapping).
- visible?: default_extras: `=on` would start disabling lazy installs after a fold (behaviour, not wire).
- callers: 1 each.
- keep: utils.env.env_var_enabled for events.py and default_extras.
- lines that go: 4
- already filed?: NEW.

#### Boolean wire-param readers
- NOT-DUP: serve/rpc/serve_rpc/param_readers.py:55 read_flag, work_store/schedule_ops.py:66 _flag, install_roots/bundle_profiles/manifest.py:226 _manifest_flag, rpc_methods/agent_files.py:115 _whole_number_param: four different refusal types over the same "None -> default, non-bool -> refuse" shape; idiom, ignore. running_work/dispatch/dispatch_session_policy.py:95-115 coerce_optional_flag (tri-state, token sets include `y`/`n`) vs upstream utils.booleans.parse_bool_token (no `y`/`n`): NEAR, unsure, 20 lines, visible (accepted tokens).

---------------------------------------------------------------------------
### FAMILY 6: hashing / digest / canonical JSON
---------------------------------------------------------------------------

#### sha256 of canonical JSON (sorted keys, compact separators)
- copies: owner vocabulary/serde.py:615-621 canonical_json_sha256 (`sort_keys, separators=(",",":"), default=str`) ; byte-identical for JSON-native payloads: agents/create/agent_create/recovery.py:35-36 _hash ; agents/create/agent_create_reservations.py:273-275 _checksum ; agents/subagents/settings.py:105 ; flow_charts/flow_graph.py:567-568 _apply_digest ; work/boards/work_store/models.py:33-37 fingerprint ; office/conflicts.py:68-69. NEAR (different bytes): chats/history/operator_history.py:45-46 _digest, history_controls.py:46,63,166 (`ensure_ascii=True`, default separators) ; console/drafts/settings.py:43 ; lens/store_actions.py:100 ; providers/reasoning_control_catalog.py:62 ; providers/local_llama/setup.py:314 and manager.py:264 (allow_nan=False) ; agents/identity/edits/contracts.py:66-69 fingerprint (allow_nan=False, no default) ; console/hud/fields.py:148-155 (ensure_ascii=False, [:16]) ; lens/wire_value.py:227 canonical_digest (own canonical step; kept on purpose)
- same/different: the six EXACT ones differ from the owner only in `default=str` (a non-JSON value raises TypeError there, is str()-coerced in the owner). The NEAR ones hash different bytes: folding changes every stored/compared digest.
- visible?: the NEAR group yes: digests are stored (agent-create receipts `_checksum` is written to disk and re-verified; history digests are compared across RPCs as `expected_revision`). The six EXACT: no for JSON-native payloads.
- callers: canonical_json_sha256 7; _hash 10, _checksum 2, _apply_digest 2, fingerprint (work_store) ~15, _digest 18.
- keep: serde.canonical_json_sha256 for the six exact ones.
- lines that go: ~12 (the six one-line defs and imports); the NEAR ones must stay (stored digests).
- already filed?: PARTIAL ALREADY: same-jobs `realm-canonical-json-hash` ("Done for byte-identical bodies", four realms hashes and conversations). These six are NEW.

#### sha256 of stored bytes (compare-and-set token)
- copies: realm_kit/document_family.py:196-199 stored_sha256 (owner) ; office/prefabs.py:167-170 stored_prefab_sha256 (EXACT copy) ; realm_families/map_sync.py:227-230 stored_map_sha256 and realm_families/level_sync.py:179-182 stored_level_sha256 (one-line delegates with the same docstring)
- same/different: EXACT.
- visible?: no.
- callers: stored_sha256 5, prefab 1 (prefabs.py:182), map 1, level 1 (re-exported in `__all__`, map_sync.py:104, level_sync.py:89).
- keep: document_family.stored_sha256; the three callers import it (office imports realm_kit? check layering: prefabs is in office, document_family in realm_kit: unsure of direction; vocabulary.serde is the safe home).
- lines that go: 12
- already filed?: NEW.

#### sha256 of a file's bytes (streamed or read whole)
- copies: vocabulary/file_memo.py:125-146 cached_file_sha256 (1 MiB chunks, `sha256:` prefix, mtime cache) ; lens/artifacts.py:82-88 _file_digest (64 KiB chunks, bare hex) ; providers/local_llama/setup.py:67-72 _digest (1 MiB, bare hex) ; chat_media/digests.py:34-58 digest_for (1 MiB, HANDLE_PREFIX, own cache and size cap) ; lens/undo.py:89 and install_roots/build_identity.py:182 and hermes_cli/fork_install/dependency_borrow.py:109 (read_bytes whole) ; skills/install.py:526-531 file_sha256 (wraps cached_file_sha256) ; upstream utils/files.py `_file_digest`/content_digest (private)
- same/different: NEAR: prefix, chunk size, cache or not, error behaviour (digest_for returns None on OSError; the others raise).
- visible?: lens/artifacts `sha256` field on the Launcher is bare hex (a fold onto cached_file_sha256 would add `sha256:`: visible).
- callers: lens _file_digest 1; local_llama _digest 1; skills.install.file_sha256 **0 (dead: no caller anywhere in the repo, tests included)**.
- keep: cached_file_sha256 with a `prefix=` argument.
- lines that go: ~20 (skills/install.py:526-531 dead 6, lens/artifacts 7, local_llama/setup 6)
- already filed?: NEW.

#### "digest a key into a file/dir name"
- idiom, ignore: ~30 sites `hashlib.sha256(x.encode("utf-8")).hexdigest()[:N]` (store/locks.py:28,37, persona_chat_mints.py:143, chat_turn_reservations.py:249, clarify_index.py:87, clarify_tickets.py:89,310, chat_root_send_queue.py:266, workspace_create.py:265, flow_graph.py:380, document_family.py:258, install_roots/execution_id.py:15, ...). Different prefixes/lengths; no rule beyond "one sha256 call".

---------------------------------------------------------------------------
### FAMILY 7: subprocess and git
---------------------------------------------------------------------------

#### Non-interactive git environment and config constants
- copies: realm_kit/git_program.py:42,61 `_REPO_CONFIG=("core.longpaths=true", identity)` + env `GIT_TERMINAL_PROMPT=0, GCM_INTERACTIVE=never, GIT_ASKPASS="", SSH_ASKPASS=""` ; work/boards/work_store/checkout_remote.py:49-50 `_CONFIG`, `_ENV` (same four vars) ; work/boards/work_store/worktrees.py:42 `_REPO_CONFIG=("core.longpaths=true",)` ; workspaces/slots/workspace_slot_setup.py:86 CLONE_ENV `{GIT_TERMINAL_PROMPT:0}` ; install_roots/{build_status.py:183,build_identity.py:324,350,checkout_probe.py:163} `{**os.environ,"GIT_TERMINAL_PROMPT":"0","GIT_OPTIONAL_LOCKS":"0"}` (x4) ; vocabulary/git_cmd.py:67 _header_guards (own subset) ; workspaces/slots/git_line_endings.py:73
- same/different: NEAR. The four-variable block is EXACT in git_program and checkout_remote; the 2-variable `{TERMINAL_PROMPT, OPTIONAL_LOCKS}` dict is EXACT x4; each file also re-states `core.longpaths=true`.
- visible?: no.
- callers: 1-2 each.
- keep: vocabulary/git_cmd.py: export `NONINTERACTIVE_ENV` and `LONGPATHS_CONFIG`.
- lines that go: ~14
- already filed?: NEW. (same-jobs `raw-git`/`git-on-upstream` are about the runner, Done.)

#### Git "run, non-zero exit becomes a typed refusal with a stderr tail"
- copies: work/boards/work_store/worktrees.py:152-165 _must + :54-55 _tail (credential-strip, last 200) ; work/boards/batch/lane_git.py:147-152 _must (`[-_TAIL:]` = 400) ; work/boards/work_store/brain_skeleton.py:82-88 _brain_git (`[-200:]`) ; work/boards/work_store/checked_out.py:50-51 _tail (whitespace-collapse, last 200) + :85-87 _out ; work/course/course_authoring.py:185-189 _Git.must (scrubbed) ; realm_kit/git_binary.py:84-90 _step ; hermes_cli/harness_parts/update/commands.py:62-69 _Checkout.run ; install_roots/checkout_probe.py:143-175 git_answer
- same/different: NEAR. Three work-feature copies raise WorkRefused(reason, f"git {args[0]}: {tail}") with tail 200 vs 400 chars and credential-strip vs collapse vs none; the others raise their own feature errors (CourseRefused, RealmSyncError, _Refusal), return `(stdout, reason-token)` (git_answer) or `None` (checked_out._out).
- visible?: the refusal `detail` string reaches the operator/Launcher (WorkRefused.detail): tail length and credential-strip are visible; none carries a token because worktrees strips `://user@`.
- callers: worktrees._must ~25 internal; lane_git._must ~8; _brain_git 4.
- keep: unsure; the three WorkRefused ones can share a `work_store/git_refusal.py:tail()` (credential-strip + collapse + 200). The others have different error types.
- lines that go: ~14
- already filed?: NEW.

#### "rev-parse HEAD -> sha or None, never raises"
- copies: chat_turn/record/turn_outcome_hook.py:60-74 _head_after_commit (+ SHA_RE check) ; workspaces/slots/workspace_slot_recipe_store.py:50-58 checkout_commit ; install_roots/checkout_probe.py:109 and build_status.py:136 (via git_answer) ; work/boards/work_store/writer.py:346 ; work/boards/batch/lane_git.py:191 ; work/boards/work_store/worktrees.py:340 ; work/boards/work_store/checkout_remote.py:161 ; hermes_cli/harness_parts/verify_commands.py:171 ; work/course/course_authoring.py:245,387
- same/different: NEAR: the first two are the same 8-line try/except (OSError, SubprocessError) -> `.stdout.strip() or None` with timeout 5/10 s; the rest raise or answer reason tokens through their own runner.
- visible?: no.
- callers: 1 each.
- keep: a `git_cmd.head_sha(repo, timeout) -> str | None` for the two NEVER-RAISES copies.
- lines that go: ~14
- already filed?: NEW (same-jobs `raw-git` Done moved both onto run_git, did not merge them).

#### Byte-faithful git over a base git command
- copies: hermes_cli/fork_install/update_history.py:35-46 _git(git_cmd, cwd, *args, input) ; vocabulary/git_cmd.py:105-150 run_git(text=False, input=)
- same/different: NEAR: `_git` takes a ready argv prefix (`git_cmd` from update), 30 s, decodes with replace after a byte run; run_git builds `-c/-C` and resolves git itself. Reason for the copy: fork_install avoids importing agent_runtime at boot (unsure).
- visible?: no. callers: 1-3. keep: unsure. lines that go: ~12 if allowed.
- already filed?: NEW.

#### Hide the console window of a child process
- copies: devices/gateway_endpoints/route_command.py:32-36 ; lens/sources/command.py:46 ; providers/local_llama/setup.py:88 (`subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0`) vs upstream hermes_cli/_subprocess_compat.py:227 windows_hide_flags (already imported by workspaces/slots/git_line_endings.py:22,86)
- same/different: EXACT job (route_command only sets the flag on win32, lens/sources/command passes `getattr(subprocess,"CREATE_NO_WINDOW",0)` always, 0 off Windows).
- visible?: no. callers: 1 each. keep: upstream windows_hide_flags. lines that go: 8.
- already filed?: NEW.

#### Generic "run argv, capture, timeout"
- idiom, ignore: workspaces/slots/workspace_slots_probe.py:71-73 _run, vocabulary/host_tools.py:117, lens/sources/command.py:44, hermes_cli/harness_parts/verify_commands.py:130 (pins utf-8; the others rely on locale), route_command.py:38: five `subprocess.run(..., stdin=DEVNULL, capture_output=True, timeout=..., check=False)` with different decode and failure handling.

#### Git status / branch / remote URL helpers
- NOT-DUP: realm_kit/git_binary.py:103-124 (remote_url, current_branch) and git_dulwich_local.py:59-114 are the two backends of one port (git_port.py); work_store/checkout_remote.py:338 _remote_url is the checkout's own origin read; workspace_slots_probe.py:76 _normalize_remote is URL normalisation. Not copies of one job.

---------------------------------------------------------------------------
### FAMILY 8: sqlite, caches
---------------------------------------------------------------------------

#### Read-only sqlite open (`mode=ro` URI)
- copies (13): agents/subagents/history_store.py:30,115,120 (`Path(db).as_uri()+"?mode=ro"`, timeout 5) ; discussions/run_store.py:56 (5.0) ; lens/revision.py:77,101 (1.0) ; lens/sources/sql_readonly.py:45 (+query_only) ; running_work/running/lanes_cron_ledger.py:77 (0.5) ; chats/sessions/chat_session_db.py:181 (uses upstream `read_only_db_uri`, 1.0) ; RAW f-string `f"file:{path}?mode=ro"` (not percent-encoded): running_work/running/lanes_delegation.py:160,191 ; running_work/dispatch/dispatch_store/db.py:164 ; running_work/running/chat_turn_facts.py:143 ; realms/rekey/realm_rekey.py:454
- same/different: NEAR. Upstream sqlite_support.py:876-880 read_only_db_uri documents that a raw `f"file:{path}?mode=ro"` truncates at `?`/`#` in the home path and opens the wrong (empty) database; five fork sites still build it raw (and don't `resolve()`). Timeouts 0.5-5 s differ.
- visible?: yes: a profile home containing `#` or `?` makes those five read an empty/absent DB (running-work rows, delegation rows, titles silently empty).
- callers: 1 each.
- keep: upstream sqlite_support.read_only_db_uri (public) for all 13; a fork `open_read_only(path, timeout)` wrapper in vocabulary would then be the one place.
- lines that go: ~0 net, but fixes 5 latent bugs.
- already filed?: NEW.

#### "table exists" probes
- copies (9): chats/sessions/chat_session_db.py:186 ; discussions/run_schema.py:63 and :139,:160 (set of names) ; lens/guidance.py:51 ; lens/revision.py:49 (trigger) ; lens/store_monitors.py:250,292 ; agents/subagents/history_store.py:64 ; work/boards/work_store/links.py:34 ; chats/sessions/session_lineage_stamp.py:94 (triggers) ; upstream persistence/sqlite/gateway/_hosted_rooms_common.py:19 table_exists (fork door upstream_doors/hosted_rooms.py:62 hosted_room_table_exists)
- same/different: NEAR: `SELECT 1 FROM sqlite_master WHERE type='table' AND name=?` vs set-of-names scans.
- visible?: no. callers: 1 each. keep: one fork `table_exists(conn, name)` in vocabulary (the upstream one is gateway-private). lines that go: ~10.
- already filed?: NEW (big-features:244 mentions five store modules re-running CREATE TABLE beside store_schema.py: different job).

#### sqlite open without the shared pragma set
- copies: lens/store_schema.py:87-89 (raw `sqlite3.connect` + `PRAGMA journal_mode=WAL`, bypassing apply_wal_with_fallback's WAL-reset-bug and network-FS gates) ; running_work/dispatch/dispatch_store/db.py:55 ; console/drafts/store.py:59 (deliberately default journal mode, comment) ; work/boards/work_store/links.py:73 ; discussions/run_store.py:126 ; lens/revision.py:126 ; realms/rekey/realm_rekey_outside.py:73 vs sqlite_support.open_db (used by discussions/run_schema.py:44 only)
- same/different: NEAR (they do not call the owner). lens/store_schema is the risky one: raw WAL set-pragma on a store that may sit on a network FS.
- visible?: no. callers: 1 each. keep: sqlite_support.open_db(wal=True) for lens/store_schema; others: unsure.
- lines that go: ~6.
- already filed?: NEW.

#### Bounded memos
- copies: LRU via OrderedDict: chat_tools/chat_lane_tool_form.py:58-80 _ToolFormMemo ; chats/sessions/persona_chat_history/curation_memo.py:40-77 _CurationMemo ; vocabulary/redaction.py:253-297 _MaskMemo. "Clear when full": vocabulary/file_memo.py:74-77 _bounded_set ; chat_turn/engine/operator_turn_runtime.py:149-180 _RuntimeResolveMemo (`>= 64: clear()`) ; skills/content_hash.py:117-120 ; chat_tools/chat_lane_bundle.py:544 ; prompt_observability/skills_resolver.py:333. TTL: agents/profiles/provider_readiness.py:85-110, serve_process/frames.py:45-80 _PollResponseCache, chat_tools/mcp_job_wake.py:208.
- same/different: NEAR but with different payload, copy-on-read (curation_memo deepcopies), locking and eviction. No common LRU/TTL dict helper exists.
- visible?: no. callers: 1-3 each. keep: unsure; a shared `BoundedMemo` would drop ~40 lines but each copy has its own concurrency rule. Not recommended without a measured need.
- already filed?: NEW (low).

#### Debounce / coalesce
- single: none found in fork scope (the `coalesce` hits are `agent.message_sanitization.coalesce_tool_call_id`, upstream).

---------------------------------------------------------------------------
### FAMILY 9: HTTP, loopback, ports
---------------------------------------------------------------------------

#### Is this host a loopback host
- copies: messaging/platforms/serve_lane.py:100-107 _loopback_api_host ; providers/connection_target.py:150-156 _is_loopback ; upstream agent/proxy_bypass.py:71-76 is_loopback_host (already used by providers/login_catalog.py:297)
- same/different: NEAR. serve_lane: `host.lower() == "localhost"` or ip.is_loopback, no strip, no brackets. connection_target: also `""` and `*.localhost` count as loopback. Upstream: strips `[]`, lowercases, `localhost` or ip.is_loopback (incl. `::ffff:127.0.0.1`).
- visible?: connection_target: yes, `""` and `x.localhost` are treated loopback (never a preconnect target); the other two refuse them.
- callers: 1 each. keep: upstream is_loopback_host; connection_target keeps its `""`/`.localhost` clause as a one-line `or`.
- lines that go: ~12
- already filed?: NEW.

#### JSON over urllib
- copies: realm_kit/realm_membership.py:372-405 _http_json (returns `(status, body)`, HTTPError body returned, transport failure -> RealmSyncError retryable) ; work/boards/work_store/git_host_account.py:100-128 github_request (returns `(status, json)`, HTTPError body returned, network failure raises OSError) ; install_roots/claude_code_release.py:79-87 _published (swallows everything)
- same/different: NEAR: the first two are the same `Request` + json body + `except HTTPError: read body` skeleton; headers, UA, error types differ.
- visible?: no. callers: 1-3 each. keep: unsure (error contracts differ; ~12 shared lines).
- lines that go: ~12 if a shared `json_request` is written.
- already filed?: NEW (low).

#### Private/public address refusal
- ALREADY: lens/sources/transport.py:176-199 against upstream utils/url_safety (big-features-one-job-read-2026-12-20.md:303-304). lens/ingress_routes.py:118-128 is_local_bind (private allowed) and devices/gateway_endpoints/addresses.py _is_rfc1918 answer different questions: NOT-DUP.

#### Ports / sockets
- single: providers/local_llama/engine.py:86-90 (bind probe) is the only "is the port free" check; no free-port finder, no connect-based is-open helper. serve/socket/serve_socket/server.py owns bind. No duplicate.

#### Retry / backoff
- single/none: no shared retry helper; the loops are different jobs (store/event_rotation replace retry: listed above; vocabulary/uv_retry.py:25 sharing-violation re-run; running_work/dispatch/agent_chat_dispatch/remote.py:301 _retry; fork_install/update_restart_truth.py:71). NOT-DUP.

---------------------------------------------------------------------------
### SUMMARY (10 lines)
---------------------------------------------------------------------------
1. NEW findings: 30 (plus 5 ALREADY: charsheet writers, slugify, lenient JSON read, display-text sanitizers, address refusal; 4 PARTIAL-ALREADY siblings counted inside NEW blocks).
2. Total lines that go if all NEW are taken: about 470 (low-risk subset about 260).
3. Top five by lines: (1) O_EXCL stale lock files x5 ~90 (anchor_config, skills/queued, bytecode_sweep); (2) secure temp writes ~70 (gateway_tls, serve_auth onto store/file_io.write_secure_json); (3) minimal tmp+os.replace x13 ~45 (onto serde.write_text_atomic); (4) byte-lock deadline loops ~36 (try_session_lock, try_lock_fd/unlock_fd onto hold_file_lock); (5) ISO "now" spellings ~24+15 (13 copies onto clock.py).
4. Real defects found while reading: (a) 5 sqlite read-only opens use a raw `file:{path}?mode=ro` that breaks on `#`/`?` in a home path (lanes_delegation.py:160,191, dispatch_store/db.py:164, chat_turn_facts.py:143, realm_rekey.py:454); (b) 3 of 5 `_timestamp()` helpers stamp local-offset time under a `Z`-replacing spelling (chat_turn_reservations.py:578, persona_chat_mints.py:243, agent_create_reservations.py:353); (c) two redaction wrappers fail open while chat_turn_settles fails closed (long_tool_calls.py:335, mcp_job_wake.py:341); (d) try_session_lock reads any OSError as "lock busy".
5. One dead helper: agent_runtime/skills/install.py:526-531 file_sha256 (no caller anywhere).
6. Exact copies worth a quick fold: transcript_order._token = safe_assignment_token; office stored_prefab_sha256 = stored_sha256 (+2 delegates); LANE_ID_PATTERN = ID_PATTERN; build_unknowns.redact_evidence = bounded_operator_text(limit=200); store/events.py:103 = utils.env.env_var_enabled; windows-hide flag x3 = upstream windows_hide_flags.
7. Visible folds (need an owner decision): ISO `Z`/`+00:00` spellings, ellipsis spelling, wire-id caps, com0/lpt0 reserved names, `sha256:` prefix on file digests, BOM tolerance on JSON reads.
8. Deliberate differences found and left alone: auth_extensions no-fsync write, console/drafts/store no-WAL, serde.write_json_atomic LF/no-fsync vs upstream (same-jobs atomic-text-write), safe_id vs safe_path_token vs safe_assignment_token (on-disk names).
9. Families with one implementation: in-process keyed locks (lens/store_schema.py:28), YAML write door (vocabulary/yaml_io.py), debounce/coalesce (none), free-port/port-open (local_llama/engine.py:86 only), retry helper (none shared), strip-ANSI (upstream only), runtime-root lookup (install_roots/roots.py:12).
10. Out file: the sweep lane's scratch folder (not kept) out/4_utility_helpers.md


# Appendix E. The same rule in the RPC method, the CLI verb and the feature

Helper output, unedited. Headings below are the helper's own.

## 5: rules written at more than one layer (rpc_methods / harness_parts / feature)

Tree: a hermes-agent checkout. Read only. Line numbers from this tree.

ALREADY (named by the two runtime-queue rows or big-features-one-job-read-2026-12-20.md, so not repeated):
error-to-code tables (15 in rpc_methods plus CLI `ERROR_EXIT_CODES` / `_CODE_BY_TYPE`, incl. `_CODES` skill_grants.py:14, `_MANAGE_CODES` workspace.py:60, `_ASSIGN_CODES` workspace.py:52, `_REFUSALS` work.py:31); map/level set/clear same arms; account_fence + workspace_reads fence; reverse_lane/peer_roster; chat_refusals vs chat_verbs REFUSAL_CODES; provider_agent_scope (3 console copies + skills_context:506); chat_send_params model-override and correlation-id copies; CLI `print(emit_json(` x70, "no workspace selected" x8, two roster loops; `persona.instance.create` inversion (CLI handler holds ~270 lines).

---

#### Inline realm credential parse (`RealmSyncCredential.parse(raw)` + own error mapping)
- copies: agent_runtime/rpc_methods/realm.py:121-126 `_credential`; rpc_methods/skill_grants.py:64-73 `_publish_credential`; rpc_methods/workspace_slots.py:286-293 `_inline_credential`; workspace_slots.py:113-115 (inline in `_slots_declare`); rpc_methods/workspace.py:168-172 (inline in `move_realm` `call()`); agent_runtime/work/boards/links.py:70-76; agent_runtime/work/course/course_authoring.py:135-145 `parse_credential`; agent_runtime/realms/membership/requests.py:156-159 (`realm_request` parses again after the RPC already did)
- same/different: NEAR. All do `None if raw is None else RealmSyncCredential.parse(raw)`. Differences: realm.py lets `RealmSyncError` out (the verb runner maps it); skill_grants raises `SkillGrantRefused(INVALID, "credential is not a realm sync credential")`; workspace_slots raises `SlotRefused("invalid_declaration", "credential")`; workspace.py:172 lets it out into `_manage`'s `except RealmSyncError` (reason `exc.code`); links.py raises `WorkRefused(REALM_PUBLISH_DENIED)`; course_authoring raises `CourseRefused(CREDENTIAL_EXPIRED|CREDENTIAL_INVALID)`. workspace_slots.py:113-115 does not catch at all (a bad credential there escapes as a raw RealmSyncError, while 293 maps it).
- visible?: yes. The same bad credential gives a different `data.reason` per method (`invalid_request`, `invalid_declaration`, the sync code, `realm_publish_denied`, `course_credential_invalid`), and workspace_slots declare vs content verbs differ from each other.
- callers: `_credential` 1 (realm.py:165); `_publish_credential` 3 (skill_grants); `_inline_credential` 2; others 1 each. None dead.
- keep: one reader `credential_param(params, refuse)` in realm_kit (beside `load_realm_sync_credential`) that takes the lane's refusal constructor, as `serve.read_text(..., refuse=)` already does.
- lines that go: about 35 (five 6-10 line wrappers become one call each)
- already filed?: NEW

#### "Non-empty string, at most N chars" param check written by hand next to `serve.read_text`
- copies: rpc_methods/peer.py:271 (dispatch_id, 160), :604 (target, 200, optional), :672-681 (target and session_id loop, 200); rpc_methods/gateway_peers.py:175 (install, 200); rpc_methods/running_work_scoped.py:105 (persona_instance_id, 200); rpc_methods/admission.py:47 `_holder` (128); rpc_methods/console_operations.py:325 (request_id, 256); rpc_methods/agent_files.py:99-103 `_instance_id_param` (256); rpc_methods/board.py:156-169 `_str_param`/`_required_param`; chat_send_params.py:138-145 `_required_text` (already uses `read_text`). Shared reader: agent_runtime/serve/rpc/serve_rpc/param_readers.py:27 `read_text(required, limit, empty_ok=False, refuse=)`, imported by 8 rpc files.
- same/different: NEAR. Same predicate (`not isinstance(str) or not strip() or len > N`); each returns its own shape (an `err(...)` frame, `None`, a `ValueError`, `_Refused`, `ParamRefused`). Strip differs: peer.py:672 and gateway_peers.py:175 test `.strip()` but then use the unstripped value (the 200 limit counts spaces; `read_text` strips first, then limits). admission `_holder` strips after the limit check.
- visible?: yes, narrowly: a value of 195 chars plus 10 spaces is refused by peer/gateway_peers and accepted by `read_text` lanes; the sentence in `error.message` differs per method.
- callers: each 1-3; none dead.
- keep: `param_readers.read_text`; add `read_int(params, key, minimum, maximum, default)` beside it (see next block).
- lines that go: about 45
- already filed?: NEW

#### Whole-number param reader (int that is not bool) written five ways, plus `expect_revision` and `updated_by` guards copied 3x and 4x
- copies: rpc_methods/office_surface_writes.py:100-110 (expect_revision + updated_by) and :228-233 (updated_by); rpc_methods/office_actor_writes.py:112-121, :212-222 (expect_revision + updated_by, 3 blocks of the same 6 lines incl. the comment); rpc_methods/board.py:206-212 `_expect_revision_param`; serve_rpc/params.py:77-96 `expect_revision_invalid` / `updated_by_invalid` (the frames the office files use); rpc_methods/agent_files.py:115-120 `_whole_number_param`; rpc_methods/characters.py:105-109 `_int_or_default`; rpc_methods/events_after.py:108-112 `_limit_param`; rpc_methods/read_frames.py:253-262 `row_limit_param`; rpc_methods/peer.py:686-690 (limit, uses `isinstance(limit, int)` only: `True` passes); rpc_methods/chat_send_params.py:225-244 `_max_seconds` (number variant).
- same/different: NEAR. All reject bool and non-int; ranges and error shape differ. peer.py:686 does NOT reject bool (bug-shaped difference). board's `expect_revision` message and reason (`RpcRefusal.EXPECT_REVISION_INVALID`) equals the params.py frame's, so board and office answer the same wire word through two codes.
- visible?: yes only for peer.py `limit: true` (accepted there, refused everywhere else).
- callers: office_actor_writes 3 sites, office_surface_writes 2, board 1+, others 1-2. none dead.
- keep: one `read_int` in param_readers.py (with `ParamRefused`-style `refuse=`), and one `ParamRefused` use for expect_revision / updated_by in params.py (already there: `ParamRefused`, used by board). Office files then call `_expect_revision_param(params)` instead of three 6-line copies.
- lines that go: about 55
- already filed?: NEW

#### TCP port check
- copies: rpc_methods/reverse_lane.py:119-121 (1..65535), :464-466 (1..65535), :523-525 (0..65535); rpc_methods/gateway_actions.py:146-147 (peers.join arm, optional port, 1..65535, same sentence); agent_runtime/devices/gateway_listen_setting.py:79 `_port_value` (1..65535) and :139 (0..65535); agent_runtime/devices/gateway_peers/models.py:281 (`0 < port <= 65535` after int()); agent_runtime/lens/feed.py:173 (`bounded_int(1,65535)`).
- same/different: NEAR. Same range test (`type(port) is not int or not 0 < port < 65536`); the 0-allowed variant is a listen port ("pick one"). models.py:281 coerces strings via `int(...)`; the rest refuse non-ints.
- visible?: no (same sentence, same range per variant); bool is refused by `type(...) is not int` in all.
- callers: the three reverse_lane copies each 1; none dead.
- keep: `devices.gateway_listen_setting._port_value`-style one function (`valid_port(value, allow_zero=False)`) in devices; rpc files call it. 
- lines that go: about 18
- already filed?: NEW

#### `request_client_scope(params)` with its own `except ConversationOwnerError` frame, 6 wrappers in rpc_methods
- copies: rpc_methods/read_frames.py:303-312 `client_scope_param` (returns `(ok, value)`); rpc_methods/chat_verbs.py:122-131 `_asker_scope` (returns `(value, row)`); rpc_methods/media.py:86-92 (frame `ERR_INVALID_PARAMS "Invalid conversation owner."`); rpc_methods/chat_prompt_context.py:51-66 and :118-130 (second returns `ERR_INVALID_PARAMS "Invalid conversation owner." {reason}`; first swallows into an empty `ArtifactReader`); rpc_methods/workspace_slots.py:349-358 (raises `SlotRefused(exc.reason, "client_scope")`); chat_verbs.py:320-340 (standing rule).
- same/different: NEAR. Same call and same exception; six result shapes: `(True,None)` pair, row dict `{"ok":False,"error_kind",...,"error":"client_scope is not an account scope"}`, frame with message "Invalid conversation owner.", empty reader, SlotRefused. The same bad scope is `invalid_params` + `param` in the read lane (via `bad_param`), `invalid_params` + `reason` in media/prompt context, and `error_kind` row in chat verbs (mapped by `REFUSAL_CODES`).
- visible?: yes. Bad `client_scope` gives different `message` and `data` keys per method (`param:"client_scope"` vs `reason: <exc.reason>`).
- callers: `client_scope_param` 11 call sites; `_asker_scope` 6; others 1-2. none dead.
- keep: `read_frames.client_scope_param` (lowest rpc helper both can import) extended to carry `exc.reason`; chat_verbs/media/prompt_context/workspace_slots call it.
- lines that go: about 40
- already filed?: NEW

#### "Membership could not be checked" frame
- copies: rpc_methods/account_fence.py:162-173 `refusal` (UNKNOWN arm: `err(ERR_HANDLER_FAILED, "Membership could not be checked; try again.", {"reason":"membership_unavailable", key: value})`); rpc_methods/skill_grants.py:26-28 (same frame, key is `"id": str(exc)`, raised through `_Unavailable` at :85-87 and caught at :26); rpc_methods/console_operations.py:140-142 and :378 (dict `{"ok": False, "reason": "membership_unavailable", "instance_id": ...}`, no `err`); rpc_methods/agent_reads.py:149 (via `fence`); rpc_methods/office_read.py:127 (comment says the same).
- same/different: NEAR. Same message and code; data key varies (`workspace_id` / `id` / `instance_id`), console_operations answers as an ok-frame body with `ok:false` rather than an error frame.
- visible?: yes (error vs ok-with-ok:false for the same condition; `data.id` vs `data.workspace_id`).
- callers: account_fence.refusal many (read_frames.fence, character_assignment, skill_grants realm arm); skill_grants copy 1; console_operations 2. none dead.
- keep: `account_fence.refusal`; skill_grants.py:15-30 and `_Unavailable` go (call `refusal(rid, Access.UNKNOWN, "workspace_id", id)`).
- lines that go: about 14
- already filed?: NEW (the fence block is ALREADY, this frame in skill_grants is a separate copy)

#### "Exact params and ids required" key-set guard
- copies: rpc_methods/workspace.py:36-38 (create); :63-64 (`assign_realm`, `set(params) != {...}`); :94-95 (`_manage`: `keys <= set(params) <= keys | optional`); rpc_methods/skill_grants.py:21-25 (`_skill_call`: same subset test plus non-blank str).
- same/different: NEAR. `_manage` and `_skill_call` bodies are the same test; `_skill_call` also checks each key is a non-blank string, `_manage` does not (a non-string `workspace_id` reaches the feature, which cleans it); workspace_create's message "Name and creation key are required." has no `data.reason`, the others give `{"reason":"invalid_request"}`.
- visible?: yes: create refuses without `reason`; the others with `reason: invalid_request`.
- callers: `_manage` 8, `_skill_call` 6. none dead.
- keep: one `exact_params(params, keys, optional)` in rpc_methods/read_frames.py or `serve_rpc/params.py`.
- lines that go: about 12
- already filed?: NEW (the tables in the same functions are ALREADY, this guard is not)

#### Level and map: CLI show/row wrappers, RPC get, feature row builders
- copies: agent_runtime/realm_families/level_sync.py:185-215 `level_document_row` ; realm_families/map_sync.py:233-266 `map_document_row` (same dict: `*_token`, `present`, `bytes`, `sha256`, `version`, `full -> document`; map adds `name`); hermes_cli/harness_parts/level.py:47-61 `_level_row` and map.py:58-67 `_map_row` (wrappers; level re-sets `workspace_token` from a token the caller already computed); level.py:65-83 vs map.py:79-103 `show` verbs (same arms: need id -> invalid_request, store.read, row, emit); level.py:44-45 `_level_workspace_for` vs map.py:44-55 `_map_id_for` / :70-77 `_map_id_or_refusal`; rpc_methods/level.py:59-95 `runtime.level.get` vs rpc_methods/map.py:94-133 `runtime.map.get`.
- same/different: NEAR. Real differences: absent doc: level answers `present:false` row, map answers `not_found / map_not_found`; map row carries `name`; level resolves the workspace from the active one, map has no fallback. Everything else (row builder, 3 read arms, show printer) is the same code with `level`/`map` swapped.
- visible?: yes: only the differences above; the doc comment in each says they are deliberate.
- callers: each 1-2 (CLI show, rpc get, rpc set/clear echo).
- keep: one `document_row(family, key, raw, full, extra=None)` in realm_families and one CLI `_show_document_family`; the family object (`LEVEL_FAMILY`/`MAP_FAMILY`) names the key, token and extra fields. The set/clear arms are ALREADY; get, show and row builders are not named.
- lines that go: about 85 (row builder 30, CLI wrappers + show 45, rpc get 10)
- already filed?: set/clear = ALREADY (read-doc table "compare-and-set ... same arms in both files"); get / show / row builders = NEW

#### Workspace rename and archive: CLI bypasses the feature door the RPC uses
- copies: hermes_cli/harness_parts/workspace_commands.py:223-232 `_cmd_workspace_rename` (calls `WorkspaceStore().rename`) and :235-243 `_cmd_workspace_archive` (calls `WorkspaceStore().archive`); agent_runtime/workspace_admin/workspace_manage.py:80-98 `rename_workspace` / `archive_workspace` (docstrings say "`harness workspace rename` / `runtime.workspace.rename`"); rpc_methods/workspace.py:105-123 uses the feature functions. `unarchive` and `move-realm` CLI verbs already call the feature.
- same/different: NEAR. Feature rename refuses a blank or non-string name (`WorkspaceManageReason.INVALID`) and maps a missing id to `workspace_not_found`; CLI goes straight to the store, whose `_safe_display_name` turns a blank into `""` and slug `"item"`: `harness workspace rename WS ""` stores a nameless workspace (the case the feature's docstring says it guards). CLI archive does no `_clean_id` normalising. Dry-run branches (CLI only) re-read via `WorkspaceStore().get`.
- visible?: yes: CLI accepts blank rename; RPC refuses it. Not-found shows a CLI NotFound envelope instead of `workspace_not_found`.
- callers: `rename_workspace` / `archive_workspace` 1 production caller each (the RPC); the CLI verbs 1 each (parser).
- keep: the feature functions; the CLI verbs call them (with `dry_run` read from the feature's `_managed_workspace`).
- lines that go: about 14 (and the wrong behaviour)
- already filed?: NEW

#### CLI dry-run workspace row hand-built (carries retired `goals`)
- copies: hermes_cli/harness_parts/workspace_commands.py:94-97 (dry-run row dict: `id, name, realm_id, agents, goals: 0, isolation, updated_at`); agent_runtime/workspace_admin/scope_activation.py:93-125 `workspace_row` (re-key of `workspace_summary`, which dropped `goals` in S47, see workspace_rows.py:67-70); workspace_create.py:208-215 `_workspace_row` (uses `workspace_row`).
- same/different: NEAR. The dry-run row still emits `"goals": 0`, `"agents": <count of --agent flags>`, a made-up `ws_dry_…` id; the real create row has none of `goals`, and `agents` is the live scoped count.
- visible?: yes: CLI `workspace create --dry-run` JSON has a key the real create does not.
- callers: 1 (the dry-run branch).
- keep: build the dry-run row from `workspace_row` over an unsaved Workspace (or drop `goals`); the plan object already has the data.
- lines that go: about 6 (one row literal)
- already filed?: NEW

#### ISO stamp parsers ("Z" -> "+00:00", naive = UTC)
- copies: agent_runtime/running_work/running/stop_restart.py:25-46 `_stamp_epoch` (+ :49-60 `_cancel_is_superseded`); agent_runtime/workspaces/slots/workspace_slots.py:88-98 `stamp_epoch` (+ :282-294 `refuse_stale`); agent_runtime/store/base.py:85-99 `_parse_intent_basis` (accepts "z", returns naive datetime if input naive; failure -> None); agent_runtime/providers/default_model.py:266-278 `_stored_issued_at` + `_as_utc` (no "Z" handling); agent_runtime/agents/identity/edits/settings.py:70-78 `_parse_issued_at_arg`; rpc_methods/realm.py:169-184 `_occurred_at`; agent_runtime/lens/ingress_mappings.py:90; agent_runtime/agents/identity/persona_instance_prune_rules.py:149-150; agent_runtime/store/ledgers.py:145-146; observability/health.py:469-470. Public owner: agent_runtime/vocabulary/clock.py:143-165 `parse_iso_utc` (aware, naive = UTC, "Z" ok, None on failure).
- same/different: EXACT for stop_restart `_stamp_epoch` and workspace_slots `stamp_epoch` (both `parse_iso_utc(x).timestamp()`, the former only skips the empty string); NEAR for the rest (store/base returns a possibly naive datetime, which compared to an aware one would raise TypeError, fail-open caught by the outer except; default_model has no "Z" branch; settings accepts a naive stamp and keeps it naive).
- visible?: yes for the issued_at replay guards: a naive `issued_at` is UTC in stop_restart and slots, naive-vs-aware compare failure (fail-open, loses supersede protection) in store/base.
- callers: `_stamp_epoch` 2; `stamp_epoch` 6+ (slot setup, categories, rpc `_issued_at`); `_parse_intent_basis` 2; others 1. none dead.
- keep: `vocabulary.parse_iso_utc`; the two epoch helpers become `(parse_iso_utc(x) or None).timestamp()` or go. 
- lines that go: about 45 (two 10-14 line functions, 4-8 lines in each of 4 others)
- already filed?: NEW (grep of the planned docs and queue for these names finds nothing)

#### "yes or dry_run confirms" rule
- copies: rpc_methods/realm.py:129-134 `_confirmed` (called once, :164 push); agent_runtime/realms/membership/requests.py:149-152 (inside `realm_request`: strict-bool `yes`, then `"yes" in fields and dry_run is not True and yes is not True -> confirmation_required`); hermes_cli/harness_parts/errors.py:456-487 `require_yes` (CLI, 8 callers; prints the envelope, so the CLI shape is its own).
- same/different: NEAR. Rule identical; realm.py:131 uses a lenient `_param_flag` (raises on non-bool, same as requests.py:149), message "This destructive operation requires yes." vs requests.py "Confirm this action."; CLI is a different transport (flag).
- visible?: yes (message text only).
- callers: `_confirmed` 1; requests.py check runs for every realm verb with `yes` in its fields.
- keep: requests.py check; `realm_publishing_push` should take `yes`/`dry_run` itself so `_confirmed` goes. Small.
- lines that go: about 7
- already filed?: NEW

#### Work cancel: "accepted" status set written in rpc and cli
- copies: rpc_methods/work.py:28 `_CANCEL_ACCEPTED = {"ok","cancelled","cancel_requested"}` used :69; hermes_cli/harness_parts/work_commands.py:203 `result.get("status") not in ("cancelled","cancel_requested")`; stale/not-found words: work.py:31-34, :46-55 vs work_commands.py:143-165 (CLI re-does `stop_running`'s body: `target_work_row` then `cancel_work`, because the confirm sits between).
- same/different: NEAR. RPC treats `status:"ok"` as accepted, CLI treats it as a refusal (`code` falls to `internal_error`). Messages differ ("Issued before this work started; superseded." / "cancel was issued before this work started; superseded").
- visible?: yes: a cancel answered `{"status":"ok"}` by `cancel_work` is success over RPC and an error exit over the CLI (if `cancel_work` ever answers that). Words differ per door.
- callers: 1 each.
- keep: a `CANCEL_ACCEPTED` constant in running_work/running/cancel.py (or have `cancel_work` return a bool); both doors read it. The refusal words go with the already-filed error tables.
- lines that go: about 4 (constant only); the rest is ALREADY (tables).
- already filed?: constant = NEW; words = ALREADY (error tables)

#### Persona-by-id lookup that raises `OperatorConversationRefused("agent_unavailable")`
- copies: agent_runtime/chats/console/operator_session_inspection.py:40-45 `inspection_persona`; agent_runtime/agents/subagents/operator.py:80-86 `_subagent_profile_binding` (the first 4 lines); rpc_methods/provider_agent_scope.py:57-60 (raises `ProviderRefused("agent_unknown")`); agents/identity/harness_query/core.py:199-201; agents/characters/agent_portrait.py:31; character_assignment_service.py:27-30; persona_assignments/store.py:409; independent.py:147.
- same/different: EXACT body between the first two (the subagents copy's comment says it is a deliberate copy to avoid reaching up); NEAR for the rest (different refusal, different config argument: some pass `load_agent_runtime_config()`, some default).
- visible?: no (same reason word), except provider_agent_scope's `agent_unknown`.
- callers: 1 each.
- keep: `agents.identity.roster.runtime_personas_by_id` / a `persona_by_id(id)` in the agents door; all call it.
- lines that go: about 20
- already filed?: provider_agent_scope part = ALREADY (read-doc "provider_agent_scope.py ... also written in three chats/console files"); `operator_session_inspection` -> `subagents/operator` edge listed as "[cut]" in end-state-target-map-2026-12-20.md:122 (the cut is that copy, so ALREADY as a decision); the other five lookups = NEW

#### Persona list row: CLI `agent list` row vs RPC `runtime.persona.list` row
- copies: hermes_cli/harness_parts/agent_commands.py:89-123 `_agent_definition_row`; agent_runtime/agents/identity/persona_templates/listing.py:180-215 (`read_persona_list` builds `{persona_id, display_name, profile_readiness, home_agent, placements, gateway_running, **origin}`); listing.py:104-120 `persona_template_rows` -> `rows._agent_summary`.
- same/different: NEAR but different contracts. CLI row: `id, name, role, profile, skills, source_profile, state:"available", updated_at:None` (+ binding columns). RPC row: `persona_id, display_name, profile_readiness, home_agent, placements, gateway_running`. Same record, key names differ (`id`/`persona_id`, `name`/`display_name`), the CLI carries `role`/`skills`/`state` the RPC list lacks.
- visible?: yes (field names differ between `harness agent list` and `runtime.persona.list`).
- callers: 1 each.
- keep: unsure. If the CLI row could be `_lean(read_persona_list_row)` it would fold; the CLI also needs per-profile enumeration. Not recommending a cut without the owner saying the CLI keys may change.
- lines that go: unsure (about 35 if folded)
- already filed?: NEW

#### Realm archive / unarchive CLI twins
- copies: hermes_cli/harness_parts/realm_commands.py:119-130 `_cmd_realm_archive` and :132-143 `_cmd_realm_unarchive` (identical but the feature function name).
- same/different: EXACT apart from `archive_realm` / `unarchive_realm`.
- visible?: no.
- callers: 1 each (parser).
- keep: one `_cmd_realm_manage(args, verb)`; same for workspace_commands.py:235-262 pair after the rename/archive fix above.
- lines that go: about 12
- already filed?: NEW

#### NOT-DUP (opened, same job but already one door)
- NOT-DUP: workspace create CLI vs rpc: both call `plan/apply_workspace_create` / `create_workspace` (workspace_admin).
- NOT-DUP: office actor/surface CLI rows (`office.py:50-111`) re-key `office_actor_row` / `project_office`; workspace row re-keys `workspace_summary`.
- NOT-DUP: workspace slots CLI vs rpc: same feature calls; only `_issued_at` differs (CLI defaults to now, RPC refuses an unusable stamp), a deliberate transport difference.
- NOT-DUP: agent retire CLI/RPC both call `perform_agent_retire`; realm verbs both call `realm_request`.
- idiom, ignore: `params if isinstance(params, dict) else {}` x26 in rpc_methods (def `_params` x5), `str(getattr(args,"issued_at",None) or "")` x4 in harness_parts.

---

### Summary
- NEW findings: 13 (plus 2 partly ALREADY: level/map get-and-show beyond set/clear, persona-by-id lookup).
- Total lines that go (sum of estimates): about 400.
- Top five by lines: 1) level/map document row, CLI show and rpc get (~85); 2) expect_revision / updated_by / int-param readers (~55); 3) ISO stamp parsers folded onto `vocabulary.parse_iso_utc` (~45); 4) hand-rolled "non-empty string of at most N" checks (~45); 5) `request_client_scope` wrappers (~40) and the inline realm credential parse (~35).
- Eternia-visible differences worth a fix first: CLI `workspace rename ""` stores a nameless workspace while the RPC refuses it (CLI bypasses `workspace_admin.rename_workspace`); the same bad realm credential answers five different `data.reason` words; `peer.*` `limit: true` is accepted while every other int param rejects bool; a "membership unavailable" answer is an error frame in skill_grants/account_fence but an ok-frame with `ok:false` in console_operations.
- Not found as duplicates: access checks ("is this account the owner", "paired device") are centralised in `account_fence` / `AccessCheck`; the inline repeats are in the frames and scope readers above, not in the checks themselves.


# Appendix F. Domain features, first pass

Helper output, unedited. Headings below are the helper's own.

## 6_domain_features: same-job-in-two-modules sweep (fork code, tree menu-hm)
Method: docstring listing of every module in the six areas, a def-name collision scan across agent_runtime, then open both bodies.

#### Hello-proof verification: five copies of "fail closed, hex-lower compare_digest as BYTES, then revoked/expired AFTER proof"
- copies: agent_runtime/devices/serve_gateway_auth/devices.py:64-130 verify_device_proof ; agent_runtime/devices/gateway_peers/trust_store.py:106-175 verify_peer_proof ; agent_runtime/peer_calls/grants.py:288-307 verify_lane_proof ; agent_runtime/peer_calls/grants.py:310-330 verify_dial_proof ; agent_runtime/peer_calls/pair_call/calls.py:136-165 (_device_on_lane, inline compare at :162) ; agent_runtime/serve/socket/serve_socket/hello.py:158-181 verify_hello_proof
- same/different: NEAR. Shared skeleton in all: `str(id or "").strip()`, length cap, `not isinstance(presented,str) or not presented.strip()` refuse, empty nonce refuse, row lookup, `expected = <proof>_from_verifier(...)`, `hmac.compare_digest(presented.strip().lower().encode("utf-8","replace"), expected.encode("ascii"))`. Differences: (1) id cap 128 (devices.py:98, trust_store) vs `_ID_LIMIT` (grants); (2) result type: DeviceAuth(outcome=AUTH_*) / PeerAuth(outcome=PEER_AUTH_*) vs `ReverseGrant|None` vs bool; (3) the HMAC message prefix + key field: devices `gwv...|port|device_id|nonce` (proof.py:60), reverse lane `gwvr...|lane_id|...` (proof.py:87), call lane `gwvc` (proof.py:112), grant dial `gwvg|port|computer_id` (proof.py:136), peer `pwv` (trust_store.py:65), loopback `v<N>|port|nonce` keyed by raw token (hello.py:153); (4) devices/peer check revoked then expired after the proof, the grants variants have no revoked/expired step (a revoked grant is simply absent from the table); (5) verify_hello_proof has no row lookup (one token).
  The six `hmac.new(str(verifier).encode("ascii"), message.encode("utf-8"), hashlib.sha256).hexdigest()` bodies (proof.py:55, 64, 91, 115, 140; trust_store.py:101; hello.py:153) differ only in the f-string `message`.
- visible?: no for the compare/ladder (collapsed to one typed rejection on the wire). The message prefixes are wire-visible (a phone/computer hello proof) and must stay byte-identical, so a fold keeps the six message formats and shares only the compare + lookup ladder + one `hmac_hex(key, message)`.
- callers: verify_device_proof/verify_peer_proof via serve_gateway_credentials.py (2 sites, `_verify_device_proof`/`_verify_peer_proof`); verify_lane_proof 2 (lanes.py:117, calls.py:126); verify_dial_proof 1 (listener.py:70); verify_hello_proof 1 (handshake.py:272). None dead.
- keep: one `proof_compare(presented, expected)` + one `hmac_hex` in devices/serve_gateway_auth/proof.py; the per-kind row readers stay. Fold grants.verify_lane_proof/verify_dial_proof into one `verify_grant_proof(store_root, computer_id, presented, nonce, expected_for=callable)` (they differ only in the `expected` call and the `lane_id`/`port` guard).
- lines that go: about 40 for the two grants verifiers (one body, two thin callers), about 12 for the six hmac bodies beyond what the earlier row counts, about 6 for the inline compare in calls.py:162.
- already filed?: ALREADY for the compare and the hmac bodies: fork-same-jobs.yaml group `gateway-proof-hmac` (lines 485-496, names proof.py's five hmac.new copies, trust_store, devices.py, grants.py and calls.py compares) and RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER (runtime-queue.md ~179, big-features read :254 for verify_device_proof/verify_peer_proof). NEW: merging grants.verify_lane_proof/verify_dial_proof into one body (they differ only in `expected` and one guard), and the `_device_on_lane` ladder (calls.py:136-165); hello.verify_hello_proof is not in the group's goes list.

#### Phone-side hello authenticator closure (three `authenticate` closures with one ladder)
- copies: agent_runtime/peer_calls/reverse_lane/lanes.py:98-124 lane_authenticator.authenticate ; agent_runtime/peer_calls/pair_call/listener.py:43-77 grant_listener_authenticator.authenticate ; agent_runtime/peer_calls/pair_call/calls.py:98-133 call_lane_authenticator.authenticate (+ `_device_on_lane` :136-165)
- same/different: NEAR. All three: refuse when any `_FOREIGN` credential key is present, `_grants.lookup_grant`, "Address order: the grant's machine, then this namespace, and only then the proof" via `hello_address_refusal(message, row_machine_id=grant.machine_id)`, a `verify_*_proof`, `_grants.bind_computer(root, proved, phone_account_scope)`, and the same `HelloAuthOutcome(ok=True, computer_binding=proof, computer_id=..., computer_grant=proved.level, machine_id=...)` (lanes.py:121-122, listener.py:73-74, calls.py:130-131: three identical 2-line constructors). Differences: `_FOREIGN` tuples differ (lanes.py:61 five names; listener.py:39 six names incl. pair_call/call_attach; calls.py:59 adds pair_call); binding check (`LANE_ID_PATTERN` str vs `pair_call` dict in message vs `LaneBinding` instance); verifier `verify_lane_proof(lane_id=binding)` vs `verify_dial_proof(port=port)` vs `verify_lane_proof(lane_id=binding.lane_id)` + an extra `grant.computer_install_id != binding.far.install_id` check (calls.py:119-120); lanes.py refuses with `refusal_detail=address` inline, the other two use a local `refused()` helper; calls.py alone falls back to a device credential.
- visible?: no (same REJECT_BAD_PROOF and detail words on every path).
- callers: lane_authenticator 1 (serve_process/reverse_lanes.py:47), grant_listener_authenticator 1 (listener.py:118), call_lane_authenticator 1 (reverse_lanes.py:67). None dead.
- keep: one `grant_hello_outcome(root, message, nonce, *, foreign, verify, phone_account_scope, extra_refusal=None)` in peer_calls/grants.py (it already owns lookup/verify/bind); the three authenticators pass `foreign` and `verify` lambdas.
- lines that go: about 30.
- already filed?: NEW

#### Page-limit clamp (`int(limit or MAX)` then `max(1, min(MAX, v))`) written three times in chats
- copies: agent_runtime/chats/live_log/chat_verbs/history.py:27-33 clamp_history_limit (MAX 40) ; agent_runtime/chats/sessions/persona_chat_history/search.py:44-49 _clamp_limit (MAX 20) ; agent_runtime/chats/live_log/chat_verbs/turn_audit.py:237-240 inline (MAX/DEFAULT TURN_AUDIT_*)
- same/different: NEAR. Bodies of the first two are line-for-line equal except the constant: `value = int(limit or X)` / `except (TypeError, ValueError): value = X` / `return max(1, min(X, value))`. turn_audit.py:238 does the same in one expression but on a bad value returns DEFAULT unclamped (`cap = TURN_AUDIT_LIMIT_DEFAULT`), and on `limit=0` gives DEFAULT, same as the others. Other look-alikes with different defaults: dispatch_store/db.py:284 (`max(1, min(int(limit or 25), 100))`), db.py:330, agent_chat/detached.py:281, workspace_chat_recall.py:200, chat_tools/bridge_rebinds.py:148, skills/search.py:152, devices/peer_directory.py:316 (all inline, none catching ValueError, so a bad string raises there but is defaulted in the chats copies).
- visible?: no for the first two (same results for the same input). The inline ones differ on a non-numeric limit (raise vs default): an RPC error vs a default page, only for hostile input.
- callers: clamp_history_limit 1 production site (history.py:48) plus the re-export; _clamp_limit 1 (search.py:76). Neither dead.
- keep: one `clamp_page_limit(limit, *, maximum, default=None)` in agent_runtime/vocabulary/serde.py (it already holds bounded_text, safe_text); lens/wire_value.bounded_int is the close existing sibling (min/max but no `or` default and no ValueError catch).
- lines that go: about 14 (two 6-line bodies and the 4-line inline), 8 more if the five inline sites in other features move to it.
- already filed?: ALREADY (as a class, no named copies): big-features-one-job-read-2026-12-20.md:182 "a bounded-integer check written at about 10 sites". NEW here: the three chats copies and the ValueError-vs-raise split named above.

#### Turn usage shaped twice from an AgentRunResult (envelope `turn_usage` vs record `provider_usage`)
- copies: agent_runtime/prompt_observability/safe_views.py:273-328 (_safe_turn_usage + turn_usage_from_result) ; agent_runtime/chat_turn/record/turn_usage.py:48-146 (_token_count, safe_turn_usage, turn_usage_block, _fold_uncounted_calls)
- same/different: NEAR. Both read `api_calls, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens` off the result by `getattr` and coerce each to a non-negative int with `isinstance(value,int) and value>0`/`type(value) is int and 0<=value<=_MAX_TOKENS`. Differences: safe_views.py:304-326 computes `prompt_tokens = input + cache_read + cache_write` and `first_call_prompt_tokens` from `usage_ledger[0]`, returns None when all zero, no provider/model, no per-call rows; turn_usage.py keeps schema/provider/model/`calls` rows (cap MAX_CALLS)/`billed_lanes`, folds calls past `api_calls` into the totals (_fold_uncounted_calls), cap 10**10 per count, text bound 160. The whitelist-and-coerce readers `_safe_turn_usage` (safe_views.py:273-280, 8 fields) and `safe_turn_usage` (turn_usage.py:86-106) are both "drop unreadable keys, ints only".
- visible?: yes, but only inside the fork: two blocks on two different record keys (`turn_usage` on the prompt-observability envelope; `TURN_USAGE_KEY` on the turn record), both Eternia-visible via the chat turn frames. Folding must keep both key sets; no wire change if the shared part is only the count coercion and prompt-token arithmetic.
- callers: turn_usage_from_result 1 chain (run.py:337 via resolvers), _safe_turn_usage 3 (turn_results.py:71, mission_chat.py:633), turn_usage_block 1 (settle.py:497), safe_turn_usage 1 (journal_metadata.py:466). None dead.
- keep: chat_turn/record/turn_usage.py (lower, has the ledger); make `turn_usage_from_result` read `turn_usage_block(result)` and add `prompt_tokens`/`first_call_prompt_tokens` from it. The envelope then drops its own getattr counting.
- lines that go: about 30 (the `_count` helper, the six-field dict, the `_TURN_USAGE_FIELDS` re-listing).
- already filed?: ALREADY (loosely): big-features-one-job-read-2026-12-20.md:182-183 "`provider_usage` cleaned twice" and "the re-validation half of `turn_usage.py` (65)". NEW here: the second shaper `prompt_observability/safe_views.py:273-328` (not named) and the `_bucket`/`usage_tokens.bucket` pair.

#### Token bucket reader: `usage.get(f) if Mapping else getattr(usage,f,0)` twice
- copies: agent_runtime/chat_turn/record/usage_ledger.py:54-59 _bucket ; agent_runtime/chat_turn/record/turn_token_budget.py:62-64 usage_tokens.bucket (nested)
- same/different: NEAR. Both read a field off a Mapping or an object. `_bucket`: `int(value or 0)`, any ValueError/TypeError -> 0, negatives kept. `bucket`: only a real int (bools excluded), `> 0`, else 0 (negatives and floats -> 0). `on_provider_call` is called from `record_usage` (usage_ledger.py:67) for the same usage object, so one call is read by both readers with different coercion.
- visible?: no (a negative or float bucket gives -N/int(x) in the ledger row but 0 in the budget).
- callers: _bucket 1 (usage_ledger.py:70-71 comprehension); usage_tokens 1 (turn_token_budget.py:97).
- keep: usage_ledger._bucket made public as `usage_bucket`, taken by turn_token_budget (clamped at 0 by the caller).
- lines that go: about 5.
- already filed?: NEW

#### Turn pricing wrapper
- NOT-DUP: work/boards/batch/dispatcher.py:132-137 `_turn_audit_price` only forwards to chats.price_turn_usage (a 3-line indirection, idiom, ignore).

#### Background-work wake writer: long tool calls and MCP jobs each write their own wake event, checkpoint file and settle
- copies: agent_runtime/chat_tools/long_tool_calls.py:335-354 (_bounded_redacted, _wake_event) + :428-433 _queue_wake + :443-452 note_wake_settled + :457-468 _running_row + :471-490 _write_checkpoint_locked + :493-495 _writer ; agent_runtime/chat_tools/mcp_job_wake.py:316-327 _wake_event + :341-347 _redacted_tail + :350-354 _queue_wake + :399-409 note_wake_settled + :374-384 _running_row + :412-416 writer_identity + :419-434 _write_checkpoints_locked + :437-448 _checkpoint_dicts/_expires_after
- same/different: NEAR. Same job: "a background item finished: queue a `completion_queue` wake carrying the routing quartet (session_key, task_id, owner_task_id, parent_session_id), let the drain retire its row on `note_wake_settled`, and keep a per-home checkpoint JSON of rows with pid/host_start_time/expires_at/checkpoint". Lines that match: `process_registry.completion_queue.put(event)` + one receipt log (long_tool_calls.py:428-433 / mcp_job_wake.py:350-354); `if not isinstance(evt, Mapping) or evt.get("type") != EVENT_TYPE: return False` / lock / `pop` / `_write_checkpoint(row["checkpoint"])` / `return row is not None` (:443-452 / :399-409, differ only in the key `handle` vs `(server, job_id)`); `from agent.redact import redact_sensitive_text` try/except (:335-342 truncates the head at _RESULT_CHARS and adds "… [truncated]", :341-347 keeps the TAIL `[-_TAIL_CHARS:]`); the four routing keys copied into the event (:349-351 / :319-321) and into the row (:462-465 `str(call.routing.get(...) or "")` / :381); `from utils import atomic_json_write` + `Path(path).parent.mkdir` + `atomic_json_write(path, others + mine)` with the same `e.get("pid") != pid` and `expires_at > wall` filters (:471-490 / :419-434). Differences: (1) long_tool_calls also drops a stored foreign entry whose `handle` is in this process's `owned` set (`and e.get("handle") not in owned`, :481) so a re-owned row replaces the dead writer's copy; mcp_job_wake has no such exclusion (a dead writer's entry for the same job stays beside the live one until expiry); (2) the mcp copy hides the load in `_checkpoint_dicts`, the long-call copy inlines it with a `[]` fall-back; (3) event shape: long call carries `handle, tool, result`; MCP carries `server, job_id, job_kind, failure_tail, message`; (4) session identity: `tool_call:<handle>` vs a 24-char digest `wake_identity`; (5) the log line words.
- visible?: no for the shared mechanics. The two row files (`tool_calls.json`, `mcp_jobs.json`) and the two event types are read by running_work lanes (BackgroundToolCallLane(McpJobLane), lanes_process.py:460) and by Eternia as wake text; the checkpoint-file bytes would stay if the writer keeps the same row keys. Difference (1) is a real behaviour gap (a duplicated row on takeover) that a fold would fix on the MCP side.
- callers: both writers are live (`_queue_wake` 1 each, `note_wake_settled` called from the drains for both event types). `_writer` in long_tool_calls.py:493 is a 2-line forwarder to mcp_job_wake.writer_identity (zero extra callers).
- keep: mcp_job_wake.JobWakeStore (it owns lock, rows, writer) grown into a generic `WakeRowStore` (key function, event type, checkpoint filename) used by long_tool_calls as a second instance; the long-call `owned` exclusion goes in as the one behaviour.
- lines that go: about 60 (the checkpoint writer, settle, queue, redact twin, writer forwarder, the 4-key routing copies in event and row).
- already filed?: NEW for the writer side. (daemon-sweep-2026-12-20.md:233 L1/L2 files only the lost-writer boot sweep at long_tool_calls.py:370-420; the reader side already shares via `BackgroundToolCallLane(McpJobLane)`.)

#### RealmStore and WorkspaceStore: the same record-store verbs written twice
- copies: agent_runtime/store/realms.py:80-103 (get, list_all), :105-136 (archive, unarchive), :183-198 (set_active, active_id) ; agent_runtime/store/workspaces.py:83-90 (get, list_all), :196-222 (archive, unarchive), :111-126 (set_active, active_id)
- same/different: NEAR. `list_all` is identical but for the model and dir: `items = _list_models(X, xs_dir()); if not include_archived: items = [i for i in items if not i.archived]; return sorted(items, key=lambda item: (item.name.lower(), item.id))` (realms.py:83-88, workspaces.py:86-91). `set_active`/`active_id` identical but for the pointer path, key (`"realm_id"`/`"workspace_id"`) and event type (`realm.activated`/`workspace.activated`). `unarchive` identical modulo event payload: the workspace one adds `"name": item.name` (workspaces.py:218-222) and the realm one does not (realms.py:131-136). `archive` DIFFERS: realms.py:108-110 returns early when already archived (no write, no event); workspaces.py:196-206 always writes and emits `workspace.archived` again. `save`: workspace takes a per-id file lock (workspaces.py:93-95), realm does not.
- visible?: yes, small: re-archiving an archived workspace emits a second `workspace.archived` event and bumps `updated_at`; a realm does not. `workspace.updated` unarchive carries `name`, the realm one does not. Both are event-log rows Eternia could read.
- callers: `.list_all(` 102 sites repo-wide (both stores plus others); each method has live callers (RPC realm/workspace verbs). None dead.
- keep: one generic `ArchivableModelStore` (dir, path, pointer, event prefix, model type) in store/ with the realm early-return as the rule; the workspace-only lock and `agent_ids` verbs stay in the subclass.
- lines that go: about 45.
- already filed?: NEW

#### Frontmatter header read twice in work boards (`type:` only vs all keys)
- copies: agent_runtime/work/boards/batch/manifest.py:116-127 frontmatter + :72 _FRONT ; agent_runtime/work/boards/work_store/grammar/notes.py:147-157 _note_type (and the body-skipper :101-115 _body_lines that re-detects the same `---` fence)
- same/different: NEAR. Both open with `lines[0] != "---"` -> empty/None, then walk to the closing `---`. manifest.frontmatter returns every `key: value` (regex `^([a-z_]+):\s*(.*)$` on `line.strip()`); `_note_type` returns only `line[5:].strip()` of the `type:` line and tolerates CRLF with `rstrip("\r")` (manifest's `strip()` also tolerates it). `_note_type` returns None at the closing fence; manifest breaks at it.
- visible?: no.
- callers: frontmatter 2 (manifest.py:149, :252); _note_type 2 (is_queue, is_queue_archive).
- keep: manifest.frontmatter (moved to grammar/ as the one reader); `_note_type = frontmatter(text).get("type")`.
- lines that go: about 11.
- already filed?: NEW

#### Realm-family projection document: `to_bytes` three times, `read_projection_document` twice
- copies: agent_runtime/realm_families/flow_graph_sync.py:118-134 to_bytes ; agent_runtime/realm_families/persona_config_projection.py:231-243 to_bytes ; agent_runtime/realm_families/persona_instance_sync/projection.py:67-79 to_bytes ; agent_runtime/realm_families/flow_graph_sync.py:361-374 read_projection_document ; agent_runtime/realm_families/persona_instance_sync/projection.py:309-323 read_projection_document
- same/different: to_bytes is EXACT in all three: `yaml_io.dump(self.document(), sort_keys=True, default_flow_style=False, allow_unicode=True, width=4096)` then `.replace("\r\n","\n").replace("\r","\n").encode("utf-8")`; only the docstring wording differs (flow_graph adds a paragraph on list order). read_projection_document is NEAR: identical ladder (`not isinstance(data, dict) or data.get("kind") != PROJECTION_KIND -> None`; `raw = data.get(KEY)`; `not isinstance(raw, dict) -> {}`; `{str(key): value ... if isinstance(value, dict)}`) with KEY `"graphs"` vs `"instances"` and the PROJECTION_KIND of its own module; docstrings differ. `document()` also repeats the `{kind, schema_version, <key>}` frame in all three (persona_config adds `shipped_agents`).
- visible?: no (byte-identical output; one function with a different key gives the same bytes).
- callers: each `to_bytes` is called by its family's publish scan (3 live sites); read_projection_document 1 + 1 (flow_graph_sync.py:395, sidecars.py:191). None dead.
- keep: one `projection_bytes(document)` and one `read_projection_rows(data, kind, key)` in realm_families (the lowest shared module); the three dataclasses keep `document()`.
- lines that go: about 26 (two of the three `to_bytes`, one reader, docstring copies).
- already filed?: NEW (the docs only list the files in the target map)
- idiom, ignore: realm_families/level_sync.py:229-237 and map_sync.py:329-335 `published_relative_path` (a prefix + `safe_path_token` + ".json" each, different prefix); realm_sync/drift_items.py:133-136 `_level_baseline_key` is a forwarder to `level_sync.level_baseline_key` (:223-226), itself a forwarder to `LEVEL_FAMILY.baseline_key`: three names for one call (about 8 lines of forwarders; NEW, tiny).

#### "Is this the local llama provider here?" (provider id test plus the phone's `runs_here` gate), written three ways
- copies: agent_runtime/providers/api_mode.py:27-30 _is_local_llama + :39 inline gate ; agent_runtime/agents/profiles/provider_readiness.py:104-107 _is_local_llama + :108-114 _reads_local_llama ; agent_runtime/chats/sessions/persona_chat_history/markers.py:49-57 _is_local_llama_provider ; owner: agent_runtime/providers/local_llama/__init__.py:43-46 is_local_llama_provider
- same/different: NEAR. api_mode.py:27 and provider_readiness.py:104 are 4-line import-and-forward wrappers of `is_local_llama_provider` (the second imports it from `agent_runtime.providers`, the first from `.local_llama`). provider_readiness._reads_local_llama and api_mode.py:39 both do `runs_here("agent_runtime.providers.local_llama") and _is_local_llama(provider)`. markers._is_local_llama_provider does the same gate but compares `provider == LOCAL_LLAMA_PROVIDER_ID` (local_llama/__init__.py:28 `"llamacpp"`) instead of `provider in PROVIDER_ID_ALIASES` (:31, today `{PROVIDER_ID}`, so same answer now; diverges the day an alias is added). Also the bare gate `runs_here("agent_runtime.providers.local_llama")` appears at 13 sites.
- visible?: no.
- callers: `_reads_local_llama` 1 (provider_readiness.py:137), api_mode wrapper 1, markers 1 (:100).
- keep: `providers.local_llama.is_local_llama_provider` made phone-safe once (its own `runs_here` check inside a thin `providers/__init__` lazy door, returning False when the adapter is absent); the three wrappers go.
- lines that go: about 20.
- already filed?: NEW

#### "Is this pid alive?": six spellings, two of them re-implemented by hand
- copies: agent_runtime/upstream_doors/gateway_state.py:20-35 pid_exists (the door to upstream `gateway.status._pid_exists`, stdlib fallback) ; agent_runtime/install_roots/serve_liveness.py:67-80 pid_alive (door + `None` on error) ; agent_runtime/serve/socket/serve_socket/owner_lock.py:575-593 _owner_pid_alive (forwarder to pid_alive, `None` on error) ; agent_runtime/vocabulary/parent_watch.py:45-62 process_alive (own win32 SYNCHRONIZE handle + `os.kill(pid, 0)`) ; agent_runtime/chat_turn/engine/mission_chat_steer.py:441-463 _pid_is_alive (own ctypes OpenProcess/GetExitCodeProcess + `os.kill(pid, 0)`) ; agent_runtime/launcher_supervision/game_watch.py:214-222 _pid_alive (psutil, zombie = dead, create_time tolerance) ; agent_runtime/vocabulary/process_identity.py:53-79 same_process (door + start ticks)
- same/different: NEAR. Job: "does a process with this pid exist now". Differences: (1) upstream door answers bool and has no signal; parent_watch.py:56-62 and steer.py:460-463 call `os.kill(pid, 0)`, the very probe serve_liveness.py:70 and owner_lock.py:579 forbid (bpo-14484); both only reach it off Windows, so the ban is honoured by a separate Windows branch written twice (parent_watch `_open_sync/_wait`, steer ctypes `OpenProcess(0x1000)` + `GetExitCodeProcess == 259`); (2) EPERM: parent_watch.py:59-60 `except PermissionError: return True` (alive), steer.py:462-463 `except OSError: return False` (a live pid owned by another user reads as dead), serve_liveness returns whatever upstream's stdlib probe says; (3) zombie: parent_watch alive ("A zombie counts as alive on POSIX"), game_watch dead (`STATUS_ZOMBIE`), upstream's psutil answer dead; (4) unknown: serve_liveness/_owner_pid_alive return `None`, the rest `True`/`False` (steer's win32 `except Exception: return True`, game_watch `except Exception: return False`); (5) pid <= 0: only parent_watch checks it.
- visible?: yes, small: steer.py:423 decides whether an active steer record is returned or treated as dead (`pid` of another uid -> record dropped, the steer is refused as no active turn); parent_watch.py:141 decides "owner gone" for the Launcher's mutual supervision; both change an Eternia-visible refusal or a shutdown. A Windows machine with a live pid and `OpenProcess` denied reads dead in steer (`if not handle: return False`) but alive in upstream.
- callers: pid_exists 2 direct (serve_liveness.py:77, process_identity.py:65) plus its consumers; pid_alive many (serve registry) + owner_lock 1; process_alive 2 (recovery.py:97, parent_watch.py:141); _pid_is_alive 1 (steer.py:423); game_watch._pid_alive 1 (:209). None dead.
- keep: `upstream_doors.pid_exists` (it is upstream's one probe and already phone-safe by stdlib fallback); `pid_alive` stays only as the `bool | None` wrapper if one caller needs None. parent_watch keeps its Windows handle WAIT (that is a wait, not a probe) but its `process_alive` becomes `pid_exists`; steer drops its 23-line ctypes body; game_watch keeps psutil for create_time only.
- lines that go: about 40 (steer.py:441-463 =23, parent_watch.py:45-62 =18 less the win32 wait helpers it still needs, owner_lock.py's wrapper body).
- already filed?: NEW

#### Operator image and operator file send pipelines (near-twin modules)
- copies: agent_runtime/chat_turn/engine/operator_images.py:58-65 OperatorImagesInvalid, :88-96 normalize_images, :99-122 _one_image, :125-130 images_dir, :133-146 store_images, :149-162 resolve_refs, :189-196 media_lines/with_media_lines ; agent_runtime/chat_turn/engine/operator_files.py:72-79 OperatorFilesInvalid, :113-129 normalize_files, :132-155 _one_file, :158-163 files_dir, :166-187 store_files, :190-205 resolve_refs, :219-230 file_lines/with_file_lines
- same/different: NEAR. Identical: the exception class (reason + message ctor, 8 lines), `images_dir`/`files_dir` (`store_root or roots.store_root()` + dirname), `normalize_*` skeleton (None -> [], not list -> invalid, count cap -> invalid, per-part loop), the base64 prologue (`isinstance(str)`, the cheap `(MAX // 3 + 1) * 4 + 4` pre-decode ceiling, `b64decode(validate=True)` with `except (binascii.Error, ValueError)`, size cap), the `sha256:<hex><ext>` content-addressed ref + `_REF_RE` match in resolve_refs, `store_*` (`directory.mkdir`, `atomic_write_bytes` if missing). Differences: images accept PNG/JPEG only with a magic-prefix check (`data.startswith(ACCEPTED_TYPES[...][0])`), no name, no sidecar, cap 4 images x 5 MiB, refusal reasons `image_invalid`/`image_too_large`; files carry a name (no control/`/`/`\` chars, <= 200), an allow-list `media_type_allowed`, a `<sha>.name.json` sidecar read back by `_read_sidecar`, an empty-data refusal (`if not data`), a total-bytes cap across parts (MAX_FILES_TOTAL_BYTES), reasons `file_invalid/file_oversize/file_unsupported`; the line format is `MEDIA:<path>` vs `FILE:<path>` plus a guidance sentence; images add vision gating and `native_user_message`.
- visible?: yes but identical for each lane: refusal reason words, `limits.images`/`limits.files` in the serve manifest, and the on-disk dirs `operator_images/` and `operator_files/` (file names `<sha>.png`, `<sha>.name.json`). A fold keeps the dirnames, the two reason sets and the line prefixes as parameters.
- callers: normalize_images 2, normalize_files 2, store_images 1, store_files 5, resolve_refs 1 each, images_dir 0 outside (dead as a public name; used by resolve_refs/store_images inside), files_dir 20 (heavy, via tests and readers). None dead.
- keep: one `OperatorUploads(kind)` core (exception, dir, normalize loop, base64 part decode, ref, store, resolve) in chat_turn/engine; operator_images keeps the magic/vision/native-message half (about 70 lines), operator_files keeps name/sidecar/guidance (about 90).
- lines that go: about 85 of the 442 (the doc estimate says "about 230 together" for the two pipelines as one wiring; the common part measured here is the 85).
- already filed?: ALREADY: big-features-one-job-read-2026-12-20.md:182-183 ("`operator_images.py` and `operator_files.py` as near-twin pipelines (about 230 together)"); no queue row id found for it (grep of runtime-queue.md 120-190 and fork-hygiene-queue.md 1-110 returns 0). Reported only to give the measured shared part.

#### "May this caller publish the workspace's realm?": the same gate written in three places over `may_publish`
- copies: agent_runtime/workspaces/slots/workspace_slots.py:397-414 require_publish_right ; agent_runtime/skills/workspace.py:71-89 _require_publish_right ; agent_runtime/realms/membership/realm_selection.py:24-31 require_publish (+ :16-21 publish_offer, same `_authorize(realm, "publish", None, credential, preview=True)`) ; owner: agent_runtime/realm_kit/git_authorization.py:50-68 may_publish ; forwarder: agent_runtime/chats/workspace_shared/workspace_chat_export.py:112-119 require_publish
- same/different: NEAR. workspace_slots: `WorkspaceStore().get(id)`, `if not workspace.realm_id: return`, `RealmStore().get(realm_id)`, `may_publish(realm, credential)`, `except RealmSyncError as exc: raise SlotRefused(REASON_REALM_PUBLISH_DENIED, exc.code)`. skills/workspace: same lines taking the already-loaded `workspace`, plus a `NotFound` -> `SkillGrantRefused(REALM_NOT_FOUND)` arm (workspace_slots lets `NotFound` escape) and `SkillGrantRefused(PUBLISH_RIGHT_REQUIRED, ..., detail=exc.code)`. realm_selection.require_publish skips `may_publish` and calls the private `_authorize(..., preview=True)` (so a revoked realm is previewable: `preview=True` reaches `refuse_if_revoked`, `may_publish` passes `preview=False`) and recodes `membership_denied`/`role_insufficient` to `publish_right_required` (the other two let the raw code through as `detail`). workspace_chat_export is a 4-line lookup that forwards to `require_publish_right`.
- visible?: yes, small: the refusal type and code differ per door (`SlotRefused`/`SkillGrantRefused`/`RealmSyncError`), as does the case of a missing realm (NotFound escapes from slots vs `realm_not_found` from skills) and of a revoked realm (previewable only in realm_selection). An RPC error code Eternia reads.
- callers: require_publish_right 7 (links.py:39, brain_promotion.py:72, workspace_slot_declare.py:53, workspace_categories.py:121/141, workspace_chat_export.py:119); _require_publish_right 2 (skills/workspace.py:96/112); realm_selection.require_publish 2 (:84, realm_sharing.py:44). None dead.
- keep: `realm_kit.may_publish` plus one helper `workspace_realm(workspace) -> Realm | None` in workspaces; each door only maps `RealmSyncError` to its own refusal. The `_authorize(..., preview=True)` call in realm_selection should become a named `may_preview_publish` in git_authorization so no feature calls the underscore name.
- lines that go: about 25 (the two lookup ladders and the private-name call).
- already filed?: NEW

#### Installed-skill list for search vs list for inspection (find_all_skills + plugin skills, two filter sets)
- copies: agent_runtime/skills/search.py:24-59 _installed_skills ; agent_runtime/skills/inspection.py:83-93 _inspection_entries
- same/different: NEAR. Both: `find_all_skills` from the skills tool (search through `_st.find_all_skills()`, inspection through `skills_tool_inspection_doors()[0](skip_disabled=True)`), then append `get_plugin_manager().list_plugin_skill_metadata()` rows. Differences: search also calls `discover_plugins()` (activating plugins, inspection does not: "opening a browser never activates one"), filters disabled names, `skill_matches_environment`, `skill_matches_apps` and the runtime surface compatibility, normalises `tags` from `metadata.hermes.tags`/`tags`, and rewrites `identifier`; inspection filters only `skill_matches_platform`, keeps the metadata row as `dict(row)` and sorts with the upstream `_sort_skills`. A plugin skill hidden by `apps`/`environment` shows in inspection but not in search.
- visible?: yes: a plugin skill excluded by environment, apps or the lane's surface is listed by the Skills inspection door but absent from `skill_search`, an Eternia-visible mismatch.
- callers: _installed_skills 1 (search.py, skill_search); _inspection_entries 1 (skill_inspection_reader). None dead.
- keep: unsure. If the mismatch is not a ruling, one `plugin_skill_rows(*, activate: bool)` in skills/ with the full filter set, inspection passing `activate=False`.
- lines that go: about 20.
- already filed?: NEW

#### "The workspaces a realm holds": `list_all` then filter `realm_id == ...`, written at eight sites
- copies: agent_runtime/realm_sync/artifacts.py:326-336 realm_workspace_ids ; agent_runtime/realms/membership/realm_leave.py:129 ; agent_runtime/realms/rekey/realm_rekey.py:287 ; agent_runtime/chats/workspace_shared/workspace_chat_fold.py:236 ; agent_runtime/workspaces/slots/workspace_slots.py:365-375 realm_workspace_ids (active realm) ; agent_runtime/workspace_admin/realm_manage.py:64-71 ; agent_runtime/workspace_admin/workspace_lists.py:104 ; agent_runtime/agents/identity/persona_assignments/roster.py:101-103
- same/different: NEAR. All are `WorkspaceStore().list_all(include_archived=X)` filtered by `item.realm_id == realm_id`. Differences: archived included in realm_leave.py:129, realm_rekey.py:287, realm_sync/artifacts.py:332, roster.py:102; excluded in workspace_chat_fold.py:236, workspace_slots.py:375, realm_manage.py:70 (and there a realm-less workspace listed on `realm.workspace_ids` also counts). realm_leave.py:130 and realm_rekey.py:288 then union `realm.workspace_ids` with it via `dict.fromkeys([*realm.workspace_ids, *held])` (order kept); realm_sync/artifacts.py:328-335 does the same union as a sorted set and also drops ids whose `workspace_path(...)` is missing; workspace_slots.py:370-373 falls back to the slot-document names when there is no active realm. Two functions are even both called `realm_workspace_ids` (artifacts.py takes a realm, workspace_slots.py reads the active one).
- visible?: yes, small: a realm's workspace set is read with different archived rules and different `workspace_ids`-union rules by publish (includes archived, requires path), rekey/leave (union, archived), chat fold (live only), slots (live, no union), so an archived or id-only workspace is in one answer and not another.
- callers: each site live (leave, rekey, publish scan, status, chat fold, slots, realm manage, roster, list). None dead.
- keep: one `WorkspaceStore.for_realm(realm, *, include_archived=True, listed=True)` (the realm_sync/artifacts.py rule: union with `realm.workspace_ids`, sorted); each site names the two flags it needs.
- lines that go: about 25 (the filter lines and the two union expressions), plus the four-line duplicate name.
- already filed?: NEW
- also noted (idiom, ignore): prompt_observability/agent_section.py:54-57 and workspace_admin/workspace_lists.py:141-146 read one workspace/realm by `next(... for ... in store.list_all(include_archived=True) if id == X)` while the store has `get(id)`; the first tolerates absence (`get` raises NotFound), about 6 lines.

#### "This process's namespace id and machine id": readers written four times
- copies: agent_runtime/workspaces/slots/workspace_slot_machine.py:54-57 report_namespace ; agent_runtime/devices/hello_address.py:67-74 own_namespace ; agent_runtime/install_roots/this_address.py:28 (inline `namespace_stamp() or BASE_ID` inside `here()`) ; agent_runtime/serve/socket/serve_socket/handshake.py:281-284 _own_namespace (forwards to `devices.own_namespace`). Machine id: agent_runtime/workspaces/slots/workspace_slot_machine.py:21-35 machine_id (mint, raise SlotRefused) ; agent_runtime/devices/hello_address.py:77-83 _own_machine_id (mint, `clean_machine_id`, None on MachineIdentityUnavailable) ; agent_runtime/serve/socket/serve_socket/handshake.py:287-290 _own_machine_id (reads `install_address().get("machine_id")`, no mint) ; agent_runtime/install_roots/this_address.py:24-27 here() (mint, None on unavailable) ; agent_runtime/workspaces/slots/workspace_slot_machine.py:60-65 known_machine_id (read, no mint, forwarder of `read_machine_id`)
- same/different: namespace: EXACT, `namespace_stamp() or BASE_ID` in three places (two public names `report_namespace` and `own_namespace` for one value, 16 call sites between them). machine id: NEAR, differences only in the failure (`SlotRefused(REASON_MACHINE_UNIDENTIFIED)` vs `None`) and in whether the value is shape-cleaned (`clean_machine_id` in hello_address only) or minted (handshake's reads without minting, via `install_address()`, while the others mint on first use).
- visible?: no for namespace. Machine: the handshake's `machine_id` stamp on the loopback outcome (handshake.py:276) can be `None` where hello_address would mint one, so a serve that has never minted a machine id answers an unstamped hello.
- callers: report_namespace used in slot report writers; own_namespace in hello fields, handshake, join, peer verbs (16 total call sites across both names). None dead.
- keep: `install_roots.this_address` as the one owner (`here()` already composes both), with `own_namespace()` exported from it; `devices.own_namespace`, `slot_machine.report_namespace` and `handshake._own_namespace` go. `machine_id()` stays in workspace_slot_machine only as the raising wrapper if SlotRefused is needed.
- lines that go: about 20.
- already filed?: NEW

#### First title of a chat: set best-effort in the durability door, set with a conflict suffix in the mint
- copies: agent_runtime/chats/sessions/persona_chat_root_mint.py:352-363 write_title (called :191) ; agent_runtime/chats/sessions/persona_chat_durability.py:293-306 (the tail of ensure_persona_chat_session)
- same/different: NEAR. Both: `safe_assignment_text(title, limit=120)`, empty -> stop, `sessions.get_title(...)` already set -> stop, else `sessions.set_title`. Differences: durability wraps `get_title` in `except Exception: existing_title = None` and swallows every `set_title` error (`except Exception: pass`), so a title that collides with another chat's leaves the chat untitled; root_mint lets `get_title` raise and, on `"already in use" in str(exc).lower()`, retries with `f"{title} · {root[-8:]}"`, raising any other error. The mint's own call to ensure_persona_chat_session (:279) passes no `title`, so at mint only write_title runs; the durability tail runs for the five callers that pass `title=` (open_chat.py:138, chat_binding.py:80, admit.py:199, lifecycle_commands.py:250, native_context.py:226).
- visible?: yes, small: the same chat title colliding gets a `· <8 chars>` suffix when the chat is minted by the root mint, and no title at all when it is opened through open_chat/admit/CLI lifecycle (title text such as "<name> chat" is the same for every chat of one agent, so the collision is real for a second chat of one agent).
- callers: write_title 1 (mint); durability tail 5 production sites (above).
- keep: root_mint's version (typed conflict handling), as one `set_first_title(session_db, session_id, title)` in persona_chat_durability used by both.
- lines that go: about 12.
- already filed?: NEW

#### Hand-rolled temp-file-and-`os.replace` JSON/text writes (about 14 sites beside the shared writers)
- copies: agent_runtime/providers/picker_policy.py:127-136 ; agent_runtime/work/boards/work_store/brain_skeleton.py:115-119 ; agent_runtime/install_roots/machine_roots.py:318-320 ; agent_runtime/install_roots/boot_code_identity.py:59-61 ; agent_runtime/running_work/running/builds/history.py:65-67 ; agent_runtime/install_roots/namespace_manifest.py:91-94 and :172-174 ; agent_runtime/install_roots/claude_code_release.py:70-74 ; agent_runtime/install_roots/namespace_seed/superseded.py:56-58 ; agent_runtime/chats/sessions/persona_chat_continuity/lease.py:151-153 ; agent_runtime/chats/sessions/conversations/process_index.py:99-104 ; agent_runtime/agents/characters/charsheet/_support.py:38-52 and :55-67 ; agent_runtime/agents/characters/charsheet/revisions.py:293-329 ; against agent_runtime/vocabulary/serde.py:395-440 write_json_atomic/write_text_atomic (LF-exact, unique temp, unlinked on failure) and agent_runtime/store/file_io.py:180-200
- same/different: NEAR. Each: serialise JSON, write to a temp sibling, `os.replace`. Differences: fixed temp name (`<name>.tmp`, `.<name>.tmp`, `.carry.tmp`) in brain_skeleton.py:118, machine_roots.py:319, namespace_manifest.py:93, claude_code_release.py:73, superseded.py:57, lease.py:150, boot_code_identity.py:59, builds/history.py:66 (two writers racing on one name can clobber each other's temp; serde and `_support` use a unique `mkstemp`/`NamedTemporaryFile` name); no unlink on failure (a failed write leaves a stale `.tmp`); no fsync except `_support.write_json_atomic` (:46-47) and `store/file_io`; indent/sort_keys differ (`indent=2, sort_keys=True` in five, none in lease/claude_code_release, `ensure_ascii` default vs False).
- visible?: yes, in the file bytes on disk: key order and indent of `machine_roots`, `namespace_manifest`, `superseded` and `brain_skeleton` records (read back by the launcher or the next build), and the leftover `.tmp` siblings of a failed write.
- callers: every writer is live. None dead.
- keep: vocabulary/serde.write_json_atomic (LF-canonical, unique temp, unlink on failure) as the lowest shared writer, with `sort_keys` as a parameter; `_support.write_json_atomic` is the same idea with fsync (its docs say upstream's `atomic_json_write` is wanted instead).
- lines that go: about 45 (3-5 per site over 14 sites).
- already filed?: ALREADY: runtime-queue.md:1815 RT-PKG-FORK-FILE-AND-CONFIG-READS-RIDE-UPSTREAMS-HELPERS (group `atomic-text-write` in fork-same-jobs.yaml:401, DEFERRED: "not folded (new-file mode 0600 vs umask on credential writes, mkdir_under_hermes_home, fsync cost)"); big-features-one-job-read-2026-12-20.md:129 (`_support.py:34-67`, `revisions.py:293-329`) and :327 ("six hand-rolled temp-and-replace writes", install-roots). NEW here: the full list of 14 sites (brain_skeleton, picker_policy, lease, process_index, builds/history, claude_code_release are not named in any of those) and the fixed-temp-name race.

### Summary
1. Blocks written: 18 findings + 1 NOT-DUP (turn pricing wrapper). Also checked and rejected as deliberate seams or forwarders: board/ vs work/boards (different domains), serve_process shell vs daemon_shell (two shells of one protocol; auth_block is a 3-line idiom), running_work lanes vs live_turns (forwarders), mcp_client_enabled (forwarder), serve_socket connections_payload (base/subclass), peer_join_hello/wrap_tls (client vs server halves).
2. NEW findings: 13 (phone hello authenticators, token bucket reader, background-wake writer, Realm/Workspace stores, frontmatter reader, projection to_bytes/reader, local-llama test, pid-alive probes, publish-right gate, plugin-skill lister filters, workspaces-of-a-realm walk, namespace/machine id readers, first chat title). Plus the NEW lane/dial part of the proof-verifier finding.
3. ALREADY (mentioned for the measured detail only): hello-proof compare/hmac (fork-same-jobs.yaml gateway-proof-hmac; runtime-queue RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER), page-limit clamp ("bounded-integer check at about 10 sites", big-features read :182), turn usage ("provider_usage cleaned twice", :182-183), operator images/files twins (:182-183), atomic temp-and-replace writers (RT-PKG-FORK-FILE-AND-CONFIG-READS-RIDE-UPSTREAMS-HELPERS, deferred).
4. Lines that go, NEW findings only: about 340 (30 + 5 + 60 + 45 + 11 + 26 + 20 + 40 + 25 + 20 + 25 + 20 + 12), plus about 58 for the new lane/dial half of the proof finding; ALREADY ones add about 250 more (atomic 45, uploads 85, usage 30+5, clamp 14, proof compare ladder rest).
5. Top five NEW by lines: background-wake writer (60, chat_tools long_tool_calls/mcp_job_wake), proof verifiers lane/dial + inline compare (58, peer_calls/grants.py and calls.py), RealmStore/WorkspaceStore twins (45), pid-alive probes (40, parent_watch.py and mission_chat_steer.py re-implement upstream's probe), phone hello authenticators (30).
6. Visible differences worth an owner look, not just line cuts: pid-alive (steer.py:462 reads a live pid owned by another user as dead), workspace re-archive emits a second `workspace.archived` event while realm does not, plugin skills hidden by `apps`/`environment` appear in the inspection list but not in `skill_search`, a colliding chat title ends untitled via the durability door but suffixed via the mint.
7. Not reached (time): area 1 emitter/prompt assembler pairs (chat_frame_* vs persona_chat_events, mission_chat_prompts vs prompt_guidance vs prewarmed_system_prompt), area 2 catalog builders and credential-presence checks beyond the local-llama test, area 3 board/task row readers beyond the checks above, area 5 console/doctor collectors. The def-name collision list is in the sweep lane's scratch folder (not kept) dn.txt for a follow-up.


# Appendix G. More daemon code

Helper output, unedited. Headings below are the helper's own.

## Daemon sweep, second pass (read-only) - code the 2026-12-20 sweep missed

Tree: a hermes-agent checkout at d87baca04e (origin/main). `ls-remote origin refs/heads/lane/w1220zh-hmdaemoncuts` returned nothing, so no lane branch exists: nothing is treated as already cut beyond the filed RT-SM rows.
Scope read: agent_runtime/**, hermes_cli/harness_parts/**, hermes_cli/fork_install/**, plugins/eternia-*. The only other non-upstream .py files outside scripts/docs/evals/tests are 5 (hermes_cli/namespace_cmd.py etc.); none holds a thread, timer, loop or sleep.
Inventory: 221 grep hits for thread/timer/pool/while True/sleep/atexit/signal, 457 hits for sweep/prune/heal/retry/recover-named defs, plus a wait/Event/select pass and a named-interval-constant pass. Every real loop or thread was matched against daemon-sweep-2026-12-20.md by file and function; nearly all are in it. What follows is what is not.

### A. Found, not in the sweep

#### Delete rows with a retired source at every writer open
- where: agent_runtime/chats/sessions/chat_session_db.py:195-221 (`_purge_retired_scratch`), called at :149 on every writer open; agent_runtime/chats/sessions/session_extensions.py:70-116 (`purge_retired_scratch_sessions`, `_write_and_remove_files`).
- kind: boot sweep (a migration pass run on every store open, not once)
- around what: a store (the chat session db)
- covers it / replaces it: nothing needed. The source `agent_runtime_persona_chat_scratch` is retired (session_extensions.py:62-66 says persona scratch turns moved to upstream's hidden "tool" source). It is a legacy-data migration; run once by hand or drop it.
- verdict: CUT
- lines that go: about 72
- consumers: none read its output except a stderr warning `retired_scratch_sessions_purged`. No RPC field. Eternia cannot see it.

#### Clear the old mint placeholder prompt every time a chat's gateway session opens
- where: agent_runtime/chats/sessions/persona_chat_durability.py:221-240 (`heal_mint_stub_prompt`), called from agent_runtime/chat_turn/engine/operator_gateway_session.py:237-239 on each open of an existing session.
- kind: boot sweep (repair pass on every session open)
- around what: a turn (runs before the turn builds its agent)
- covers it / replaces it: the mint no longer stores a placeholder (docstring: "A chat minted before the mint stopped storing one"). Only legacy rows remain. `is_mint_stub_prompt` stays: history_rows.py:508 reads it.
- verdict: CUT
- lines that go: about 26 (heal fn 20, call and import 6)
- consumers: none; the next turn reads NULL as "build". No RPC difference.

#### Dispatch store's undelivered-backlog alarm, with its throttle state
- where: agent_runtime/running_work/dispatch/dispatch_store/writes.py:462-504 (`_BACKLOG_REPORT_INTERVAL_SECONDS`, `_backlog_report_state`, `_backlog_report_due`) and the "stranded" count, warning and `_emit("dispatch.delivery_backlog")` inside `_prune` at :546-570; event contract at agent_runtime/vocabulary/event_contracts.py:418. Runs on every `record_completion`.
- kind: heartbeat/alarm (a watcher of the delivery drain, run as a side effect of every write)
- around what: a store, and the delivery drain
- covers it / replaces it: it only reports that "senders are not draining". When the drain is cut (RT-SM-THE-FORK-DRAIN-STOPS-READING..., RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN...) the alarm has nothing to watch; the send queue's own attempt cap converges rows to `dropped`. The retention delete in `_prune` can stay (or become a read filter).
- verdict: CUT
- lines that go: about 75 (alarm helper 31, state and reset 10, stranded query and report 25, contract entry 5, test-only reset hook)
- consumers: grep finds the event name only in event_contracts.py and tests. No Eternia reader found in EterniaLauncher/packages.

#### Boot prune of revoked device rows
- where: agent_runtime/devices/serve_gateway_auth/devices.py:190-243 (`prune_revoked_devices`), wrapper agent_runtime/serve_process/boot_records.py:130-145, called agent_runtime/serve_process/session.py:332.
- kind: reaper (boot)
- around what: a store (device rows)
- covers it / replaces it: read-on-demand. `list_devices` / `lookup_device` can skip a revoked row past `REVOKED_ROW_RETENTION_SECONDS`, and the next revoke or pair write drops them. The docstring says the only reason for a floor is that re-pairing on a backoff writes a row per attempt.
- verdict: REPLACE-WITH-READ
- lines that go: about 60 (function 54 minus a 5-line read filter, wrapper 16, call 2)
- consumers: none beyond the boot call. No RPC field.

#### Boot prune of dead serve registry rows
- where: agent_runtime/serve_process/boot_records.py:86-105 (`prune_stale_rows`), shell methods agent_runtime/serve_process/daemon_shell.py:62-66 and shell.py:74,127, called session.py:329. The function it calls, `prune_stale_serve_instances` (agent_runtime/serve/registry/prune.py), stays: `harness serve recover` (recovery.py:57) and `harness status --prune-stale` (runtime_commands.py:353) use it.
- kind: reaper (boot)
- around what: a store (serve registry directory)
- covers it / replaces it: its own docstring (boot_records.py:97-98): "Tidiness plus forensics, not a correctness fix: discovery already returns only rows classified live." The on-demand verbs above cover cleanup.
- verdict: UNSURE (leans CUT; the sweep listed boot serve-row prune as NEEDED #16). Reason for doubt: the EterniaLauncher may list the rows directly and not through discovery.
- lines that go: about 40
- consumers: `serve_instances_pruned` and `serve_registry_pruned` service-log lines only.

#### Boot retention floor for end-reason sidecars and stderr logs
- where: agent_runtime/serve/registry/end_records.py:194-233 (`prune_serve_ended`), shell wrapper daemon_shell.py:68-71, called from boot_records.py:125 inside `arm_end_reason`.
- kind: reaper (boot)
- around what: a store (forensic files)
- covers it / replaces it: delete the oldest when a new one is written instead of at boot.
- verdict: UNSURE. EterniaLauncher reads the `.ended.json` sidecars (packages/agents/eternia_hermes_adapter/lib/src/serve/local_serve_ended_io.dart), so the writer and `list_serve_ended` are NEEDED; only the boot-time floor is a candidate.
- lines that go: about 55
- consumers: none for the prune.

#### Single-winner lock around upstream's launch-time bytecode sweep
- where: hermes_cli/fork_install/bytecode_sweep.py (213 lines): `single_winner_sweep` with an O_EXCL lock, a 20 s wait loop (`_await_winner`, sleep 0.05 at :191), a 120 s stale-lock breaker (`_break_if_stale`), a 2-attempt claim loop (:149). Wired at hermes_cli/main_web_build.py:92 by one fork line in an upstream file.
- kind: boot sweep with a retry/wait loop and a stale-lock reaper
- around what: a launch (not a turn)
- covers it / replaces it: upstream's own `_sweep_stale_bytecode_if_checkout_changed` already runs; the fork added the lock because two children purged the same ~175 dirs 12 ms apart (2026-08-17). Cost of dropping: one wasted recompile in a rare race.
- verdict: UNSURE (a start-up layer around an upstream sweep, but it fixes a measured race and is outside any turn or store)
- lines that go: about 190 (keep the code-tree skip and boot-clock record if wanted)
- consumers: log line `outcome=swept|waited_for_winner|proceeded_unswept` and `bytecode_sweep_ms` in boot_clock.py. Not an RPC field.

#### One-shot retry of the gateway restart after `hermes update`
- where: hermes_cli/fork_install/update_restart_truth.py:71-143 (`retry_gateway_restart`, `settle_owed_restart`), called from hermes_cli/update_cmd_fleet_verify.py:505.
- kind: retry (one extra attempt, then a closing "failed" mark on the receipt)
- around what: a subprocess (the gateway restart)
- covers it / replaces it: upstream's restart verb; a failed restart can just say "owed".
- verdict: UNSURE (not a turn; an update-time recovery; lean NEEDED if the receipt must end truthfully)
- lines that go: about 100
- consumers: update receipt text only.

#### QA hold: a sleep loop inside the discussion member turn
- where: agent_runtime/discussions/native.py:34-41 (`_qa_hold_seconds`), :182-184 (the `while ... time.sleep(0.05)` loop), run on every member turn.
- kind: loop (test seam in production code)
- around what: a turn
- covers it / replaces it: nothing needed in production; a test can stub the turn.
- verdict: UNSURE (gated by `qa_turn_overrides_admitted`, so inert unless QA is admitted)
- lines that go: about 15
- consumers: QA only.

### B. In the sweep as NEEDED but doubtful (KEPT BUT DOUBTFUL)

- Stream stall probe, sweep loop 62: agent_runtime/observability/stream_gap_receipt.py:158-185 (`_StallProbe`, a thread per streamed request waking every 10 ms) plus its probe_factory wiring in `StreamGapReceipt`. It measures thread starvation to put one number in a log/receipt. Per the owner's rule it is a thread around a turn that nothing acts on. Suggest CUT, about 55 lines (class 28, wiring and receipt fields 27). Consumers: receipt fields `max_late_ms` and `late_over_floor_ms` only; check the parity envelope before cutting.
- Default-model reconcile at start, sweep loop 10: agent_runtime/providers/account.py:357-386 (30), serve_process/background_workers.py:171-192 (22), serve_process/in_memory.py:277-281, session.py wiring (about 8), plus `_signed_in_providers` if unused elsewhere (13). It is an "upgrade edge" for phones signed in before the seed existed (its docstring), run in a thread on every serve start. REPLACE-WITH-READ: compute the default when the model list is read, or run it once at sign-in. About 75 lines.
- Idle turn keeper (sweep T9 / loop 54): agent_runtime/chat_turn/engine/idle_turn_keeper.py (286 lines, a 15 s thread, up to 20 ticks, sends HEAD on the last actor's socket and runs the memo refreshes and the parse-cache disk flush). Together with providers/keep_warm.py (86, filed), providers/preconnect.py (81) and providers/idle_connection.py, it is one keep-warm family around a turn. The sweep only folded keep_warm into the keeper. Doubt: its gain is ~25 ms to 1.1 s on the first turn after a pause (owner ruling 2026-10-16 cited in its header). Not proposed for cut without that ruling being revisited. Side effect to note: the disk-tier write-back in store/parse_cache.py rides this thread and would need its own exit flush (already has an atexit one).
- Build tick stall-fail, sweep loop 44: running_work/running/sweep.py:157-238 `BuildSweep` also ENDS stalled builds (`ender`, DEFAULT_STALL_FAIL_SECONDS), a watchdog on a subprocess. The `build.ended` emit is the part Eternia sees; the stall-kill is not needed by that.
- Serve boot skill install, sweep loop 17: serve_process/serve_homes.py:106-118 re-joins installed skill packages on every boot ("repairs shipped skills after a pull"). It belongs in `hermes update`, not in every serve start.

### C. Serve start path, every call that repairs, reconciles, sweeps or re-queues
Start: serve_process/session.py:292 `_boot_and_serve`, with `_boot_prelude` :356 and `_boot_anchor_and_skills` :401.
| step | call | what it touches | status |
|---|---|---|---|
| prelude | `capture_serve_homes`, `_open_chat_registry`, `publish_chat_head_home` (serve_homes.py:60-80) | opens the chat registry | needed (setup, not a repair) |
| anchor | `publish_root_anchor` (serve_homes.py:81) | writes machine config | needed |
| skills | `install_skills` (serve_homes.py:106) | re-copies shipped skills | doubtful (section B) |
| greeting | `read_greeting` -> `_refresh_brain_paths` (boot_greeting.py:48) | rewrites the brain-path list file | needed, a read result written once |
| socket | `_boot_socket_lane`, `_boot_embedded_discussions` (boot_sockets.py:42,97), `_boot_call_door` :195 | listeners | needed; discussions start-up sweep is sweep loop 71 |
| records | `_write_records`: `register_row`, `open_service_stderr_log`, `prune_stale_rows`, `arm_end_reason` (+`prune_ended`, atexit, signal handlers), `prune_revoked_devices` | registry and sidecars | prunes: section A |
| sweeps | `run_boot_sweeps` (boot_sweeps.py:84): default scope (needed), `_repair_orphaned_turns` (filed N4), `_requeue_dead_turn_steers` (filed N5), `_restore_undelivered_dispatches` (filed, loop 40), `_sweep_lost_long_calls` (filed L1/L2), `set_serve_liveness`, `_run_owed_rekeys` (loop 48), `boot_builds` (gc_expired, loop 15) | stores | all in sweep or filed |
| bind/pool | `_bind_subscription_lanes`, `_start_pool`, `_boot_gateway_lane` (listener recovery timer, loop 20) | wiring | needed |
| ready | `_announce_ready`: `start_prewarms` (one thread), `_maybe_inject_boot_fault` | warm-ups | needed; the fault injector is a test seam |
| workers | `_start_background_workers` (background_workers.py:52): liveness pump, settle pusher, build tick, then owner workers (delivery drain, rekey ticker, work engine, queued-send runner, Lens x3), discussion worker, default-model reconcile | threads | all in sweep or filed |
| tail | `_start_loopback`, `_arm_parent_watch` | accept and parent watch | needed (loops 18, 24) |
Nothing else on the start path repairs, reconciles or re-queues beyond this list.

### D. Reviewed and NEEDED (not proposed)
- providers/stream_reuse.py:64 settled-stream drain thread (2 s budget, speeds the next turn's TLS reuse, no upstream equivalent).
- install_roots/checkout_probe.py:113 and process_stamp.py:234 build-stamp threads (boot speed).
- agents/characters/charsheet/pipeline/provider.py:61-92 `_within_deadline` timeout thread and generate.py:184 row-regeneration attempts (a quality fallback, not a recovery).
- Lock-poll and rename retries (skills/queued.py, live_log/files.py, mission_chat_turns/storage.py:297, store/event_rotation.py:302, vocabulary/file_locks.py, instance_row.py:173, uv_retry.py): bounded file-op retries, excluded as the sweep excludes them.
- serve/socket handshake reject-penalty sleep and `_linger` (protocol).
- providers/local_llama config `recover_journal` (write-ahead repair for one config publish; part of sweep loop 77).
- On-demand recovery RPCs (operator undo/checkpoint recover, `reap_orphan_worktrees`, `repair`-named CLI): not timers, run only when asked.
- speech `_sweep`, console drafts `_trim_unobserved`, runtime_registry `_evict_expired`, model_admission `_expire`: expiry on access, no thread.

### E. Totals (section A only; section B items are the sweep's, counted separately)
| verdict | count | lines |
|---|---|---|
| CUT | 3 | about 173 |
| REPLACE-WITH-READ | 1 | about 60 |
| UNSURE | 5 | about 400 (40+55+190+100+15) |
| NEEDED | 0 new (section D is reviewed-and-kept, not new) | 0 |
Lines that go for CUT+REPLACE: about 233. If the section B doubtful items are also taken (stall probe 55, default-model reconcile 75): about 363.
Top by lines (all candidates, including UNSURE): 1 bytecode_sweep wrapper 190; 2 update_restart_truth retry 100; 3 default-model reconcile 75 (B); 4 dispatch backlog alarm 75; 5 retired-scratch purge 72; 6 revoked-device prune 60; 7 stall probe 55 (B); 8 sidecar retention floor 55; 9 stale registry-row prune 40; 10 heal_mint_stub_prompt 26.
Honest read: the sweep was nearly complete on loops and threads (about 60 of the 82 I re-found were already in it). What it missed is the second class: prune-on-open and heal-on-open migration passes and boot reapers on stores, and one alarm, which is why the new list is small and made of those. Line counts are +-30%.


# Appendix H. Domain features, second pass

Helper output, unedited. Headings below are the helper's own.

## 8_domain_rest: same-job-in-two-places sweep of the areas 6_domain_features did not reach (tree menu-hm)

Read first (not repeated): out/6_domain_features.md, docs/agent-runtime-harness/reference/fork-same-jobs.yaml (all groups), row RT-PKG-FORK-FILE-AND-CONFIG-READS-RIDE-UPSTREAMS-HELPERS. "already filed?" greps were run with the sweep lane's scratch folder (not kept) filed8.sh (planned/*-2026-12-20.md, fork-same-jobs.yaml, runtime-queue.md 120-190, fork-hygiene-queue.md 1-110, plus a whole-file grep of runtime-queue.md).

Modules read per area (paths under a hermes-agent checkout):
- Area 1 (chat_turn, chats): agent_runtime/chat_turn/engine/{live_turns, chat_frame_tools, chat_frame_emitter(head), persona_chat_events, volatile_tail, mission_chat_tail_roster, mission_chat_prompts(head), prompt_guidance(head), prewarmed_system_prompt(head), surface_prompt_note(head), operator_harness_notice, profile_runner/system_prompt_sections, chat_root_send_runner, turn_pipeline/{chat_send_queue, chat_admission(names)}, mission_chat_turns/{reads, records}, chat_turn_presence, turn_activity(names)}, chat_turn/warmup/persona_prewarm, chat_turn/record/tool_turn_history, chats/sessions/{session_store_reads, persona_chat_session, suggestion_context, instance_history, persona_chat_history/{history_rows, curation, deliveries, text}, persona_chat_continuity/{wire, lease}, chat_list_moves}, chats/history/{operator_history, history_controls(names)}, chats/console/{operator_conversation, operator_session_models, operator_session_inspection}, chats/workspace_shared/workspace_chat_export, vocabulary/persona_identity, agents/identity/persona_assignments/lookups, running_work/dispatch/agent_chat/detached, prompt_observability/safe_views(:331).
- Area 2 (agents, providers): agents/profiles/{profile_model, provider_readiness(names), profile_readiness(names)}, agents/identity/{harness_query/core, instance_catalog, instance_working, persona_assignments/{summary, roster}, persona_templates/rows(names)}, providers/{default_model, credential_source, anthropic_source, probes, credentials(names), provider_access(names), api_key_check(head), visibility*(names), source_card(head), usage_source(head), model_route(names)}, store/config/{loader, report}, rpc_methods/provider(:196-214).
- Area 3 (work, board, running_work, discussions): work/boards/{store, row_mutations, row_policy(grep), service, work_store/{wake, tasks, board, writer, engine(grep), close_step(grep), grammar/{rows, waits, edits(grep), defects(grep)}}, batch/{requests, board_source(grep)}}, board/{rows, summary(head), store(names)}, running_work/running/{lanes_process, lanes_delegation, lanes_chat_turn, rows(LanePass), builds/registry(:185-200), lanes_schedule(:22-30), surface(names)}, discussions (names only).
- Area 4 (console, doctor, observability, launcher_supervision, serve_process): doctor/{probes, run(names), census(names), model(names)}, observability/{health, turn_latency_check(:255-320), incidents(head)}, console/hud/*(heads), serve_process/{shell, daemon_shell, liveness, manifest(names)}, serve/lifecycle/serve_busy(names), serve/registry/{instance_row, prune, end_records}, serve/socket/serve_socket/{target(grep), owner_lock(grep)}, install_roots/serve_{discovery,files,listing,liveness}, hermes_cli/harness_parts/{status/dirty, verify_commands, observe_commands(grep)}, vocabulary/clock.
- Area 5 (fork_install, install_roots, doctor): hermes_cli/fork_install/{update_history, update_inventory_history(grep), interpreter_abi, borrowed_home, dependency_borrow(names), default_extras(names), path_setup(names), install_method(names), version_info_cache(names)}, install_roots/{installed_profile, module_presence, build_status, checkout_probe, build_identity(names), boot_code_identity(names), bundle_profiles/manifest, home_env_freshness(head), runtime_resolution(names)}, chat_tools/bundled_toolsets, vocabulary/host_tools, vocabulary/git_cmd, workspaces/slots/{git_line_endings, workspace_slots_probe(:60-75), slot_worktrees(:48-56)}, realms/rekey/realm_rekey_git, work/boards/{work_store/worktrees, batch/lane_git}.

Findings below; a "NOT-DUP" line means the candidate was opened and rejected.

---

#### "Resolve a persona chat's compression tip (the session a resume lands on)": one inline `session_store(db).lineage.resolve_resume_target(x)` per site, four named wrappers beside them
- copies: agent_runtime/chats/sessions/session_store_reads.py:35-40 persona_chat_native_tip (fake-store tolerant) ; session_store_reads.py:25-30 resume_tip (reaches into persistence.sqlite...resolve_resume_session_id over the holder) ; chats/history/history_controls.py:257-260 (second inline of the same persistence internal, plus :288) ; chats/workspace_shared/workspace_chat_export.py:181-186 _tip (`lineage.tip`, try/except -> session itself) ; chats/sessions/persona_chat_history/curation.py:168-173 (inline try/except -> session_id) ; inline `session_store(db).lineage.resolve_resume_target(...)` with no fallback at chats/sessions/persona_chat_continuity/wire.py:327 and :349 (native_history_revision), persona_chat_history/history_rows.py:166, persona_chat_history/deliveries.py:41, chats/sessions/suggestion_context.py:70, chats/sessions/session_lineage_stamp.py:143 and :180, chat_turn/engine/message_admission.py:40, agents/subagents/operator.py:36 and :54
- same/different: NEAR. All ask one question. Differences: (1) failure: persona_chat_native_tip returns the root when `is_session_store` is false, curation.py:170-173 and workspace_chat_export._tip catch any Exception and return the root, the other ten inline sites raise on a fake/older store; (2) workspace_chat_export._tip calls `lineage.tip(id)` and the rest `lineage.resolve_resume_target(id)` (two upstream methods, same intent; not proven equal here); (3) resume_tip and history_controls.py:257 go through a private persistence function over `store_holder`, not the store's lineage API; (4) workspace_chat_export wraps in `str(... or session_id)`, wire.py:327 does `str(...)` in session_lineage_stamp.py:143 only.
- visible?: no (a chat the fallback sites read as its root is read as its tip by the others only on a non-store handle, i.e. tests/older stores).
- callers: persona_chat_native_tip 3 (operator_session_inspection.py:16 import, lease.py:324, persona_chat_session.py:28); resume_tip 9 (history_evidence, curation_memo, operator_turn_changes, operator_checkpoints, operator_history, operator_redo, ...); _tip 1; inline sites 12. None dead.
- keep: session_store_reads.persona_chat_native_tip as the one door (lowest module in chats/sessions that already imports session_store); make resume_tip call it (drops the persistence-private import) and let the 12 inline sites call it.
- lines that go: about 30 (each inline site is 2-3 lines with its `from agent_runtime.upstream_doors import session_store`, plus resume_tip's body and the two try/except blocks).
- already filed?: NEW (grep of resolve_resume_target, persona_chat_native_tip, resume_tip, lineage.tip over planned/, fork-same-jobs, both queues: 0 hits).

#### "Is this chat's turn journal unsettled (a record in-flight or settling)?": `INFLIGHT_TURN_STATES | SETTLING_TURN_STATES` rebuilt at five sites, the busy refusal written twice
- copies: agent_runtime/chats/console/operator_session_models.py:248-254 _require_idle ; agent_runtime/chats/history/operator_history.py:51-65 require_history_idle (:60-65 is the same ladder) ; agent_runtime/chats/console/operator_session_inspection.py:124-133 (`unsettled`, historyComplete) ; agent_runtime/chats/console/operator_conversation.py:27 (`active`) ; agent_runtime/chats/sessions/suggestion_context.py:76-78 ; related, differently shaped: agent_runtime/chat_turn/engine/chat_root_send_runner.py:83-92 _no_turn_in_flight (INFLIGHT only, unreadable journal -> False)
- same/different: NEAR. The first two are line-for-line the same refusal: `protected = INFLIGHT_TURN_STATES | SETTLING_TURN_STATES; if (any(turn["state"] in protected for turn in mission_chat_turn_records(session_id=...)) or unsettled_chat_receipts(<scope>) or waiting_clarify_ticket(session)): raise OperatorConversationRefused("conversation_busy")`. Differences: require_history_idle passes `set(_scopes(params))` plus `peer_prefix=PEER_REQUESTED_BY_PREFIX` to unsettled_chat_receipts (:70) where _require_idle passes the bare session id; require_history_idle runs a `pending_history_operation` check first; operator_session_inspection drops the clarify ticket and returns a bool; operator_conversation keeps the list; suggestion_context additionally requires `records` non-empty; _no_turn_in_flight uses INFLIGHT only (no SETTLING), so a native_committed turn reads "no turn in flight" there and "busy" in the other five.
- visible?: yes, small: whether a chat in `native_committed` counts as busy differs by door (the send-queue runner starts the queued send on it; every operator edit door refuses). RPC refusal code `conversation_busy` is the one Eternia reads, same on both refusing doors.
- callers: _require_idle 3 (operator_session_models: set-model, effort, reset), require_history_idle 6 (operator_* history verbs), others 1 each. None dead.
- keep: one `turn_journal_unsettled(session_id) -> bool` (and `UNSETTLED_TURN_STATES = INFLIGHT | SETTLING`) in chat_turn/engine/mission_chat_turns/states.py+reads.py (the owner of both sets); the two refusals call a `require_conversation_idle(session_id, receipt_scopes, peer_prefix=None)` beside operator_history.
- lines that go: about 16.
- already filed?: NEW.

#### Native-history read twice (`conversation_messages(include_lineage=True, repair_alternation=True)`)
- copies: agent_runtime/chats/sessions/persona_chat_session.py:625-627 persona_chat_native_history ; agent_runtime/chats/sessions/persona_chat_continuity/wire.py:348-352 native_history_revision (tip resolve inline, then the same ConversationRequest(repair_alternation=True, include_lineage=True))
- same/different: EXACT request, wire.py resolves the tip itself instead of calling persona_chat_native_tip + persona_chat_native_history.
- visible?: no. callers: both live.
- keep: persona_chat_session.persona_chat_native_history. lines that go: about 5 (folds with the tip finding above).
- already filed?: NEW (tiny).

#### Surface/event builders in chat_turn (area 1 two-emitters question): NOT-DUP
- NOT-DUP: live_turns.py:264-296 tool_started/tool_finished (the in-process registry of live calls, `_Call` records) vs chat_frame_tools.py:18-70 _tool_started (the wire frame and saved element): different jobs; the field-cap duplication between chat_frame_tools and operator_view is already filed (fork-same-jobs `tool-element-field-caps`).
- NOT-DUP: persona_chat_events.py (event-log publishes) vs chat_frame_emitter.py (frames): the module header says why; no shared body found.
- NOT-DUP: volatile_tail.compose_volatile_tail (the byte-budget composer) vs mission_chat_tail_roster._compose_volatile_tail (the roster that feeds it).
- NOT-DUP: mission_chat_prompts / prompt_guidance / prewarmed_system_prompt / surface_prompt_note / system_prompt_sections: five modules on five different jobs (text, request rewrite, prewarm stash, per-turn note, receipts); `_system_prompt_*` and `_SLOT_HEADING_RE` appear once.
- NOT-DUP: instance_history._history_page (SQL page) vs gateway/recovery_history.history_page (delivery chunking): same name only.
- NOT-DUP: persona_prewarm._live_turn (turn_activity) vs chat_root_is_busy (lease): different facts (accepted/admitted in this process vs OS lease on a root); chat_root_send_runner._root_is_idle is a wrapper of the latter.
- NOT-DUP: running_work/dispatch/agent_chat/detached._persona_of_chat_root is a 4-line forwarder to dispatch_delivery.sender_persona, which sits on agents/.../lookups.chat_session_owner_persona (the one owner, by its own docstring). Idiom, ignore.
- idiom, ignore: chat_turn/engine/operator_harness_notice.py:23 repeats the text of upstream_doors/steering.RUNTIME_NOTE_ENVELOPE (stripped of its newline) as one prefix literal; one string, 1 line.

---

#### Agent row projections: the CLI/tool roster answer builds its own instance row beside the list row
- copies: agent_runtime/agents/identity/harness_query/core.py:64-78 _instance_row + :107-115 _roster ; agent_runtime/agents/identity/persona_assignments/summary.py:137-168 persona_instance_list_row (read by roster.py:81-130 read_persona_instance_list) ; agent_runtime/agents/identity/instance_catalog.py:66-89 _project (the directory row; ALREADY filed, see below)
- same/different: NEAR. All three emit persona_instance_id / persona_id / display_name / workspace_id (harness_query adds role, mode, state, default_chat_session_id; list row adds role, loaded_chat_session_id, profile_id, activity, effective_model, character_assignment, updated_at, address). harness_query reads `PersonaInstanceStore().scan_all()` and names every STORED instance by its raw `instance.id` (hidden/unoffered rows included, no canonical-id fold `instances_by_identity`), `profile_id` from `persona_profiles()`; the list row names each OFFERED instance by its canonical id and adds the working/status verdict. So a rekeyed agent can appear under two ids in the model-facing roster where the list shows one (the very defect roster.py:95-96 names as MUTATION).
- visible?: yes, to the model, not Eternia: the `harness_query` tool's roster answer (a tool result inside a turn). Not an RPC field.
- callers: _instance_row 1 (_roster), _roster 1 (answer table). None dead.
- keep: unsure: persona_instance_list_row is the owner of the row; harness_query would take `instances_by_identity(offered_persona_instances())` and a trimmed field set. Needs the owner's view on whether the model should see non-offered rows.
- lines that go: about 14.
- already filed?: fork-same-jobs `agent-directory-vs-instance-list` names only instance_catalog; harness_query/core.py is NEW.

#### Runtime-default model authority told in two renderers, read through a private name
- copies: agent_runtime/doctor/probes.py:182-225 _model_authority_report (notices strings) ; agent_runtime/store/config/report.py:84-111 _runtime_default_warnings ({field, reason} dicts) ; agent_runtime/providers/default_model.py:93-97 _current_pair + :280-283 _profile_block (imports the private `_top_level_model_authority` of store/config/loader.py:34-48 via `agent_runtime.store`) ; agent_runtime/providers/default_model.py:100-108 _shadowing_pins (raw-key twin of loader._override_state at :113-128)
- same/different: NEAR. probes.py and report.py both call `describe_runtime_default_authority()` and then branch on `override.get("model_state") == OVERRIDE_STATE_SHADOWING` / `REDUNDANT`, each writing its own sentence for the same two states (report.py: "shadows model.default (X vs Y) — agents run the agent_runtime override, not the model you set; remove it unless ..." / "duplicates model.default and is unmaintained by any write path — ..."; probes.py: "agent_runtime.default_model (X) shadows the runtime default from model.default" / "agent_runtime.default_model duplicates model.default and is unmaintained"). probes.py also covers persona pins (redundant, provider-only); report.py does not. default_model.py takes `(provider, model)` from the private loader function and keeps its own "does any agent_runtime.default_* string exist" test (_shadowing_pins) beside the loader's `_override_state`.
- visible?: yes: the doctor `model_authority` notice text (CLI `hermes harness doctor`, doctor JSON Eternia may show) and the config report `warnings[].reason` (`hermes harness config check`) read differently for the same state.
- callers: _model_authority_report 1 (doctor/run.py:205), _runtime_default_warnings 1 (report.py own report), _current_pair 3, _shadowing_pins 2. None dead.
- keep: store/config/loader.py (owner of the state words): add one `authority_notices(authority) -> list[(field, reason)]`; probes.py and report.py format from it; make `_top_level_model_authority` public as `top_level_model_pair` so default_model stops importing an underscore name.
- lines that go: about 16.
- already filed?: NEW.

#### Credential/key presence, model-list readers, agent route readers (area 2): NOT-DUP
- NOT-DUP: credential_source.has_secret :184 / present_credential_sources :303 / account_signed_in :347 / anthropic_source.present_sources: one chain (the family reader feeds the table), no second body.
- NOT-DUP: probes.codex_credentials_resolvable_read_only :64 is the only Codex presence read (provider_readiness._codex_provider_issue :221 calls it).
- NOT-DUP: api_key_check (hidden-control-character rule) is called at the two save doors and the lease door; its single body is the intended seam.
- NOT-DUP: model lists: `runtime.provider.models` (rpc_methods/provider.py:196) answers models.dev entries only; picker_policy's verified-codex list (:103-136) is a cache; local_llama/provider.py:35 holds its own installed rows. No second reader of one list found.
- NOT-DUP: agent model route from profile config: agents/profiles/profile_model.py:59-110 (`model:` block via cached_yaml_file + load_agent_runtime_config) is the one reader; independent.py:131-170 and persona_seed_defaults are the raw `config.yaml` reads already filed in fork-same-jobs `raw-config-yaml-read`; providers/reasoning_control_catalog.py:59 and provider_lanes.py:45 (`active_provider_id`, filed as `active-provider-label`).

---

#### `blocked_on` re-implements `blocked_reason` and `blocked_on_id` (queue row grammar: the BLOCKED reason and its first named row)
- copies: agent_runtime/work/boards/work_store/wake.py:46 _BLOCKER_ID + :55-67 blocked_on ; agent_runtime/work/boards/work_store/tasks.py:194 _BLOCKER_ID + :207-213 blocked_on_id ; agent_runtime/work/boards/work_store/grammar/rows.py:348-352 blocked_reason ; (same row-id shape also at grammar/waits.py:26 _ROW_ENTRY, wake.py:50 _NEXT_BLOCKER, wake.py:52 _PROSE_ROW_ID, grammar/rows.py:87 ID_SHAPE: the id pattern `[A-Z0-9][A-Z0-9._-]*` is spelled five times)
- same/different: blocked_on is `for reason in BLOCKED_REASONS: if body == reason or any(body.startswith(reason + c) for c in " :(,"): ...` which is character-for-character the loop of grammar.blocked_reason (rows.py:349-351), followed by `dash = rest.find(" — ")` and `_BLOCKER_ID.match(rest[dash+3:].strip())`. blocked_on_id (tasks.py:207-213) is the same dash split and the same regex, minus the reason check (`" — " not in row.status_body` -> None, `.split(" — ", 1)[1].strip()`). The two regexes differ only by an anchor that `.match` makes moot (`^` in wake.py, none in tasks.py). Result shape: (reason, id) vs id. blocked_on mixes reason-first semantic (the id must follow a recognised reason) where blocked_on_id accepts "whatever its reason".
- visible?: no (queue gate and wake behaviour identical for rows the grammar accepts; the difference only shows for a BLOCKED row whose reason is not in BLOCKED_REASONS: blocked_on -> None, blocked_on_id -> the id).
- callers: blocked_on 3 (wake.py:73, :102, :160) + blockers_of; blocked_on_id 4 (tasks.py:224, :245, :273 and exported). None dead.
- keep: grammar/rows.py (lowest): `blocked_reason` stays; add one `first_blocker_id(status_body) -> str | None` there with ID_SHAPE's body; blocked_on = `(blocked_reason(body), first_blocker_id(body))` and blocked_on_id calls the same. The five id spellings read one `ROW_ID_BODY` constant.
- lines that go: about 14.
- already filed?: NEW (blocked_on, blocked_on_id, blocked_reason, _BLOCKER_ID: 0 hits in planned/, yaml, queues).

#### Queue status segment rendered by hand at ten sites beside `render_status`
- copies: agent_runtime/work/boards/work_store/grammar/rows.py:359-360 render_status ; hand f-strings: work_store/tasks.py:248, :250, :252, :277, :291 ; work_store/wake.py:184, :186 ; work/boards/row_mutations.py:54, :56 ; work/boards/store.py:63 ; work_store/grammar/edits.py:159 (`f"RULED {date}: owner — {answer}", f"READY {date}"`) ; work_store/close_step.py:198 (`CLOSED`/`DONE` outcome)
- same/different: EXACT in output. render_status is `f"{status.value} {date}" + (f": {body}" if body else "")` and is used by board_source.py:92/95 and engine.py:139/145/155; the others write `f"READY {date}"`, `f"DEFERRED {task.status_date}"`, `f"DECISION {date}: {question}"`, `f"BLOCKED {date}: {reason} — ..."` by hand with the status word as a literal. tasks.py:252 builds `BLOCKED {date}: owner decision` where the word `owner decision` is the constant `OWNER_DECISION` the same module imports for waits_on_owner.
- visible?: no (same bytes). A change of the status line (a date format, the colon) is edited at 14 places, not one; the grammar validators are the only gate.
- callers: all live.
- keep: grammar.render_status with the `Status` enum (it exists); each site passes `Status.READY, date` etc.
- lines that go: about 4 (net; the value is one rule).
- already filed?: NEW.

#### Two lane passes with the same shape, the same drop ladder and the same stall verdict (running work)
- copies: agent_runtime/running_work/running/lanes_process.py:55-178 TerminalLane (init :69-73, durable_row :100-161, enrich_live :163-178) ; agent_runtime/running_work/running/lanes_delegation.py:111-310 DelegationLane (init :120-126, durable_row :226-296, enrich_live :297-310) ; agent_runtime/running_work/running/lanes_chat_turn.py:292-303 verdict ; agent_runtime/running_work/running/lanes_delegation.py:78-101 _delegation_status ; base: running/rows.py:316-370 LanePass
- same/different: NEAR. (1) `__init__`: both set `self.rows = {}`, `self.lane = LANE_DURABLE`, `self.live_error = ""` (lanes_process.py:70-73, lanes_delegation.py:124-126). (2) enrich_live: both `_module(<dotted>)` -> `return if None` -> `try: records = <list>(); if records: self.lane = LANE_LIVE; for r in records: self.live_row(r) except Exception as exc: self.live_error = type(exc).__name__` (lanes_process.py:163-178, lanes_delegation.py:297-310; only the module name and the list call differ). (3) durable_row's process-identity ladder: `verdict = same_process(pid, baseline)`, `if verdict is ProcessIdentity.DEAD: self.drop(<reason>, entity_id=..., detail=..., by_design=True); return`, `if verdict is ProcessIdentity.RECYCLED: self.drop(...); return` (lanes_process.py:110-134, lanes_delegation.py:243-261: reasons `process_exited`/`pid_recycled` vs `owner_exited`/`pid_recycled`, details differ). (4) stall verdict: lanes_chat_turn.verdict is `quiet is None -> RUNNING; threshold = in_tool_stale if in_tool else idle_stale; >= threshold -> STALLED; >= threshold * STALLING_FRACTION -> STALLING; else RUNNING`; _delegation_status's tail (:96-101) is the same with the STALLING arm MISSING (and `float(quiet)` coercion). Also lanes_dispatch/lanes_build compute their own status (build_rows.py:140 `STALLING if stalling else RUNNING`).
- visible?: yes, small: a delegation quiet for between 0.5x and 1x of its stall threshold reads `running` on the Running Work surface where a chat turn in the same state reads `stalling` (row status word, read by Eternia's running-work cards).
- callers: all live (collect() of each lane); `verdict` 3 call sites in lanes_chat_turn; _delegation_status 1.
- keep: LanePass (rows.py): `__init__` state, an `enrich_from(module_name, lister)` helper, and `drop_if_gone(verdict, entity_id, exited_reason, detail_exited, detail_recycled)`; one `stall_verdict(quiet, in_tool, idle_stale, in_tool_stale)` in running/vocabulary.py (next to STALLING_FRACTION). Whether the delegation lane should gain the STALLING arm is the owner's call (it changes a visible word).
- lines that go: about 45 (init 5, enrich 14, drop ladder 18, verdict 8).
- already filed?: NEW (TerminalLane, DelegationLane, STALLING_FRACTION: 0 hits). Adjacent but different: fork-same-jobs `terminal-session-lookup`, `live-tool-call-lookup`.

#### Board row / task row parsers, status roll-ups (area 3): NOT-DUP and checked
- NOT-DUP: agent_runtime/board/** (kanban cards: rows.py, summary.py, store.py) vs work/boards/** (queue notes): different row kinds; board/rows.py:21-31 `board_active_card_count` documents its own difference from the snapshot's `active_card_count`.
- NOT-DUP: the queue row grammar is parsed once, in work_store/grammar/rows.py (ROW, ROW_ID, STATUS, TAKEN, ...) and notes.py; every other parse of a row goes through `parse_note`/`parse_row`; the leftover twins are the three above (blocked_on / ID shape / status render) and the frontmatter pair already in out/6.
- NOT-DUP: running_counts (running/surface.py:326) is the only counts roll-up of running work; `_count_by` (skills/inventory.py:193) is skills; held_counts (brain_paths.py:173) counts brains. `needs_you` in activity.py:68 reads `waits_on_owner`.
- NOT-DUP: "what is this agent running now": persona_assignments/summary.instance_activity (:442) is the one verdict (fork-same-jobs `agent-working-verdict` already lists instance_busy and retire as the losers); instance_working.py is a 1-function reader of it; no other reader found.
- NOT-DUP: work/boards/store._new_task_slug (:67-77) is a caller of tasks.new_task_slug (it only gathers `taken` rows); board/store.py `default_board` vs work_store/board.default_board are different domains.
- idiom, ignore: running_work `_epoch` look-alikes (builds/registry.py:188 numeric only; lanes_schedule.py:27 iso string -> epoch; relay_policy.parse_deadline_epoch :89 float > 0), schedule_store._when :61, realm_membership._parse_expiry :360: five one-liners over `fromisoformat`/`float`, different input kinds.

---

#### The serve registry read by hand in the latency check
- copies: agent_runtime/observability/turn_latency_check.py:265-292 serve_boots ; owner: agent_runtime/install_roots/serve_listing.py:35-50 (serve_instances_dir, read_serve_row), install_roots/serve_files.py:36-48 (SERVE_INSTANCES_DIRNAME, SERVE_ENDED_SUFFIX, SERVE_STDERR_SUFFIX, NON_ROW_SUFFIXES)
- same/different: NEAR. serve_boots spells `Path(store_root) / "serve_instances"`, filters `path.name.endswith(".ended.json")`, globs `"*.stderr.log"`, and reads each row with its own `json.loads(path.read_text(...))` + `except (OSError, ValueError, AttributeError)` where install_roots already has the dirname constant, the two suffix constants and a row reader that returns None for unreadable/not-an-object (the `.get("started_at")` AttributeError arm is only there because a non-object row is not checked).
- visible?: no (same list of boots); a rename of the dir or suffix would break only this reader.
- callers: serve_boots 1 (hermes_cli/harness_parts/observe_commands.py:146). Not dead.
- keep: serve_listing helpers; serve_boots = rows from `serve_instances_dir(store_root).glob("*.json")` minus NON_ROW_SUFFIXES via `read_serve_row`.
- lines that go: about 9.
- already filed?: NEW.

#### ISO-stamp-to-datetime coercion in observability/health.py beside vocabulary/clock
- copies: agent_runtime/observability/health.py:452-461 _age_seconds + :464-475 _coerce_datetime ; owner: agent_runtime/vocabulary/clock.py:140-170 parse_iso_utc / `_as_aware` :166 / parse_iso :170
- same/different: NEAR. `_coerce_datetime` = datetime passthrough, `str` strip, `Z` -> `+00:00`, `fromisoformat`, None on error: parse_iso minus the epoch-number arm (parse_iso reads a number in LOCAL time; `_coerce_datetime` returns None for it) and with the `Z` replace that Python 3.11+ `fromisoformat` already does. `_age_seconds` mixes aware/naive by copying the other's tzinfo; parse_iso_utc reads a naive stamp as UTC (so a naive vs aware pair would differ by the machine offset only if the naive one is local; health copies the aware one's tz onto the naive one).
- visible?: no.
- callers: _coerce_datetime 2 (both in _run_age_seconds), _age_seconds 1, _run_age_seconds 2 (health.py:58, :86). None dead.
- keep: clock.parse_iso_utc for both operands, subtraction directly.
- lines that go: about 19.
- already filed?: NEW.

#### "Is this checkout dirty / what is HEAD": three git status probes
- copies: agent_runtime/install_roots/checkout_probe.py:143-175 git_answer + :97-127 read_checkout (`status --porcelain -uno`, `rev-parse HEAD`) ; hermes_cli/harness_parts/status/dirty.py:117-153 _git_dirty_state (`status --short --untracked-files=all` via run_git with `-C` hand-passed) ; hermes_cli/harness_parts/verify_commands.py:162-171 _git_summary (`status --short`, `rev-parse HEAD`, own try/run_git closure)
- same/different: NEAR. Each wraps run_git in try/except, treats non-zero as "unknown" and strips the text; git_answer returns `(stdout|None, reason token)` with `GIT_OPTIONAL_LOCKS=0`, `GIT_TERMINAL_PROMPT=0`; dirty.py hand-passes `--no-optional-locks -C <root>` in args and returns a dict with `error: git_status_failed|git_status_nonzero`; verify_commands uses `cwd=root` and returns None per command. Flags differ: `-uno` (tracked edits only) vs `--untracked-files=all` vs default: dirty.py counts untracked files, the build stamp does not, by intent in git_answer's docstring.
- visible?: yes: the `dirty`/`dirty_count`/`error` tokens of `hermes harness status` (dirty.py:131-146), verify's `git_head`/`dirty`, and the build stamp's `dirty` flag answer for the same checkout can disagree (untracked files).
- callers: git_answer 5 (checkout_probe, build_status x3); _git_dirty_state 2 (status/dirty.py); _git_summary 1. None dead.
- keep: unsure: git_answer as the single runner (it already sets the env), each caller passes its own flags; the visible `error` words in dirty.py map from git_answer's reason tokens (`git_failed` / `git_error`).
- lines that go: about 20.
- already filed?: NEW (fork-same-jobs `raw-git` is "Done" for the raw call itself; these are wrappers above run_git).

#### serve_process / console / doctor / observability collectors: NOT-DUP
- NOT-DUP: serve_process/shell.py:106 vs daemon_shell.py:36 version_build/build_block/auth_block: two shells of one protocol (already rejected in out/6); a 4-line body each, differing in the stamp function (`baked_build_stamp` vs `build_stamp`).
- NOT-DUP: serve_process/liveness.py:25 `_busy_frame` is the wiring wrapper of serve/lifecycle/serve_busy.busy_frame.
- NOT-DUP: doctor probes (_worktree_report, _event_log_report, _persona_binding_report, _root_config_misplacement_report) each ask a different question; the census (doctor/census.py) is the only placement walker. `observability/health.build_observability` (interventions) and `doctor/run.run_harness_doctor` are two different reports, no shared body; health `_safe_progress` (:225-242) and `_active_tool_summary` have no twin in running_work or progress_payload that I could match field-for-field (the progress allow-list is its own).
- NOT-DUP: launcher_supervision/game_watch.py `_pid_alive` already in out/6 (pid-alive family).
- idiom, ignore: health._safe_counter :288-294 (bool-rejecting non-negative int) is one of the "bounded int" family already filed as a class (big-features-one-job-read-2026-12-20.md:182).

---

#### Bundle profile's `switched_off_modules` read twice from `<profile>.yaml`, one forwarder dead
- copies: agent_runtime/install_roots/installed_profile.py:28-29 PROFILES_DIR + :48-55 switched_off_modules (raw `yaml_io.load` of `<profile>.yaml`, `(document.get("packaging") or {}).get("switched_off_modules")`) ; agent_runtime/install_roots/bundle_profiles/manifest.py:39 PROFILES_DIR, :174-183 load_profile, :281 `switched_off_modules=_strings(packaging.get("switched_off_modules"), ...)` ; dead forwarder agent_runtime/chat_tools/bundled_toolsets.py:83-88 installed_switched_off ; forwarders :62-68 edition_bundled, profile_name
- same/different: NEAR. installed_profile re-reads the same two files the manifest loader parses (comment at :28 says it IS `bundle_profiles.manifest.PROFILES_DIR`) because it sits in a lower layer ("models") and avoids the full manifest validation (no `_strings` type check: a non-list would iterate characters here and raise ProfileManifestError there). bundled_toolsets.installed_switched_off is a 3-line documented forwarder with zero callers outside its own definition (and not in chat_tools/__init__.py's door map).
- visible?: no for the reader; a malformed profile list would be silently split into characters by installed_profile and refused by the manifest.
- callers: switched_off_modules 1 (installed_profile.installed_switched_off, itself called by module_presence.py:68); bundled_toolsets.installed_switched_off 0 -> DEAD; bundled_toolsets.edition_bundled 3 internal (:158, :172, :217) and profile_name 1: forwarders over installed_profile.
- keep: install_roots/installed_profile (the one module that needs no validation) with PROFILES_DIR imported from there by manifest.py (manifest is the higher module, so the layer rule holds), or both read through a shared `read_profile_document(profile)`; delete bundled_toolsets.installed_switched_off and have its three internal callers use installed_profile.edition_bundled/installed_profile_name directly.
- lines that go: about 15 (dead forwarder 6, edition_bundled/profile_name forwarders 6, duplicate PROFILES_DIR/loader 3).
- already filed?: NEW.

#### Fork-vs-checkout relation (behind / ahead / diverged) computed twice
- copies: hermes_cli/fork_install/update_history.py:35-45 _git + :50-79 assess_history (relation `equal | fast_forward | local_ahead | incomplete_history | diverged | unrelated | unknown`, shallow flag, same_tree, left/right counts) + :82-87 has_fork_ancestry ; agent_runtime/install_roots/build_status.py:167-172 _relation (`behind | ahead | differs`) + :175-187 _is_ancestor + :190-192 _commits_since (merge-base --is-ancestor both ways, rev-list --count) ; also realm_kit/git_dulwich_local.py:170-173 is_ancestor (different engine, realm sync: NOT folded)
- same/different: NEAR. Both answer "is the running/HEAD commit an ancestor of the other, and by how many commits" with `git merge-base --is-ancestor A B`, then `B A`, else diverged. update_history uses a hand-rolled `subprocess.run([*git_cmd, *args], input=..., capture_output=True, timeout=30)` that decodes by hand (its comment: stdin LF must stay LF on Windows) and ignores the `GIT_TERMINAL_PROMPT=0` / `GIT_OPTIONAL_LOCKS=0` env that build_status/git_answer set; relation words differ (`fast_forward`/`local_ahead` vs `behind`/`ahead`, with the update's `incomplete_history` shallow arm and `unrelated`); build_status counts only with `rev-list --count A..B`, update_history with `--left-right --count A...B`.
- visible?: yes: `hermes update --plan`/inventory JSON `relation` (`update_inventory_history.py:44` -> `assess_history(...).to_dict()`) and the build-status `state` read by Eternia's update card are two word sets for one fact.
- callers: assess_history 2 (update_history.py:115, update_inventory_history.py:44); has_fork_ancestry 2; build_status._relation 1, _is_ancestor 2. None dead.
- keep: unsure; one `ancestry(root, a, b) -> {relation, ahead, behind, shallow}` in install_roots/checkout_probe.py over git_answer (env set, run_git), each of the two reports mapping to its own words. The `input=`/LF stdin concern in update_history is for `update-ref --stdin` paths in the same file (not these reads) so those reads could move first.
- lines that go: about 18.
- already filed?: update_history.py appears only in midsize-lower-one-job-read-2026-12-20.md:254 as a file inventory row; the relation twin is NEW.

#### "Does the git door ship here?" spelled four ways, and its refusal sentence twice
- copies: agent_runtime/vocabulary/host_tools.py:54 GIT_DOOR = "agent_runtime.vocabulary.git_cmd" (the const) ; agent_runtime/install_roots/module_presence.py:92 and :99 `runs_here(GIT_DOOR)` ; agent_runtime/work/boards/work_store/worktrees.py:396-401 git_shipped (`runs_here("agent_runtime.vocabulary.git_cmd")`) ; agent_runtime/work/boards/work_store/checkout_remote.py:493 (same literal) ; agent_runtime/serve_process/queued_turns.py:170 (same literal) ; refusal: agent_runtime/work/boards/service.py:84-86 _require_git and agent_runtime/work/boards/batch/requests.py:98-100 (inline `if not git_shipped(): raise WorkRefused(Reason.GIT_UNAVAILABLE, "git is switched off in this bundle")`)
- same/different: EXACT in effect for the four `runs_here`; git_runs adds `and git_starts()`. The refusal sentence is byte-identical at both sites.
- visible?: no (same refusal text and reason `git_unavailable`).
- callers: git_shipped 2 (requests.py:99, service.py:85) + its door export; the literal 3 sites; _require_git 1 (service.py). None dead.
- keep: module_presence.git_door_runs() (new, `runs_here(GIT_DOOR)`), used by git_resolution, git_runs, git_shipped; `require_git_here()` raising the refusal once in work/boards/service.py, batch/requests.py calling it.
- lines that go: about 8.
- already filed?: NEW.

#### Install-fact checks (area 5): NOT-DUP and checked
- NOT-DUP: hermes_cli/fork_install/interpreter_abi.generation_python_version (:24-50, pyvenv.cfg of a venv) is the only pyvenv.cfg reader in the fork; providers/venv_integrity.py reads site-packages metadata, a different fact.
- NOT-DUP: dependency_borrow._has_committed_environment (:143-148) stays on purpose (fork-same-jobs `committed-environment-facts-read`); borrowed_home._owner_committed_venv (:28-37) is the done fold.
- NOT-DUP: default_extras.py (extra set), providers/dependencies.py (missing SDKs per provider), providers/extra_install.py (install one extra): three steps of one flow, each with one body; `_sdk_free` (dependencies.py:47) reads `provider_sdks_enabled` once.
- NOT-DUP: fork_install/path_setup (shim + PATH) vs upstream `_launchers` is the filed read-alike `path-on-user-path`.
- NOT-DUP: install_roots/serve_liveness.pid_alive is the filed "pid alive" family (out/6), not repeated.
- NOT-DUP: doctor/probes.py vs fork_install: no install-file reader inside doctor beyond `describe_runtime_default_authority`; `install_roots/home_env_freshness.py` reads the `.env` signature once.
- idiom, ignore: version/build identity: only `build_stamp()` / `baked_build_stamp()` (install_roots) are read by shell/daemon_shell; `checkout_probe.baked_sha` is the one `.hermes_build_sha` reader; `version_info_cache.py` caches upstream's reader.

---

### Summary
1. NEW findings: 15 (tip resolution, unsettled-journal check, native-history read, agent row projection (harness_query), runtime-default authority renderers, blocked_on twin, status render by hand, running-work lane twins + stall verdict, serve registry hand read, health ISO coercion, dirty/HEAD probes, switched_off_modules + dead forwarder, ancestry relation twin, git-door gate + refusal, plus the blocked-id-regex spelling). One partly ALREADY (agent-directory-vs-instance-list covers instance_catalog only).
2. Lines that go (NEW only): about 255 (30 + 16 + 5 + 14 + 16 + 14 + 4 + 45 + 9 + 19 + 20 + 15 + 18 + 8 + overlap 22 across rows counted once).
3. Top five by lines: running-work lane twins + stall verdict (45, lanes_process/lanes_delegation/lanes_chat_turn), compression-tip resolution (30, chats/sessions), dirty/HEAD probes (20, install_roots/hermes_cli status), ISO coercion in health.py (19), relation twin update_history vs build_status (18).
4. Eternia/CLI-visible differences worth an owner look: delegation rows never say `stalling` where chat-turn rows do (lanes_delegation.py:96-101 vs lanes_chat_turn.py:292-303); `native_committed` counts as busy at five doors but not at chat_root_send_runner._no_turn_in_flight (:83-92); doctor and config-check word the same shadowing/redundant state differently (doctor/probes.py:182 vs store/config/report.py:84); `hermes update --plan` relation words vs build-status words; harness_query's roster names a rekeyed agent by raw id (model-facing).
5. Dead code found: chat_tools/bundled_toolsets.py:83-88 installed_switched_off (0 callers).
6. Filed-already class hits in this sweep: none beyond fork-same-jobs `tool-element-field-caps`, `raw-git`, `agent-directory-vs-instance-list`, `committed-environment-facts-read` (all mentioned as NOT-DUP/partial).
7. Not reached: discussions/** (names only: begin_room, stop_revoked, transport, interrupt look like name collisions, not opened), doctor/census.py internals, launcher_supervision/contract.py, console/drafts/{service, text_summary, store} (name collisions bounded_text/complete/transaction not opened), chat_turn/engine/gateway/*, observability/{stream_gap_receipt, send_window_receipt, transport_*} pairs.


# Appendix J. Plan check: files move once; the map against the rows

Helper output, unedited. Headings below are the helper's own.

## P1a: every file moves once (CHECK 1) and the map agrees with the rows (CHECK 4)

Tree a hermes-agent checkout at `d87baca04e` (origin/main), read-only. Q = `Harness_Brain/20 — Active Initiatives/runtime-queue.md`, H = `fork-hygiene-queue.md`, YAML = `docs/agent-runtime-harness/reference/fork-features.yaml`, TM = `docs/agent-runtime-harness/planned/end-state-target-map-2026-12-20.md`, MU / ML / BF = the midsize-upper / midsize-lower / big-features reads. Landing letters: A = `RT-END-THE-OUTER-FEATURES-MOVE-TO-THEIR-FINAL-HOMES` (Q:162), C = `RT-END-THE-CHAT-CORE-MOVES-TO-ITS-FINAL-FEATURES` (Q:163), D = `RT-END-THE-TURN-PIPELINE-AND-AGENT-RUN-LEAVE-CHAT-TURN` (Q:164), E = `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES` (Q:165).

Scripts and data, all in the sweep lane's scratch folder (not kept), `p1a/`:
`s1_dump.py` (yaml owner per file, TM appendix) → `owner.json`, `features.json`, `appendix.json`; `s2_state.py` (each appendix row on today's tree) → `appendix_state.json`; `s3_yamlfinal.py` (each part's final feature, home, slot from its comment) → `yaml_parts.json`; `s5_rows.py` (queue rows) → `rows.json`; `s6_table.py` (the per-file table) → **`table.tsv`** / `table.json`; `s9_cuts.py` (cut row x file x mover) → **`cuts.tsv`**; `s8_check4.py` → `check4.json`; `s7_orderwalk.py` (rough import walk on the final order) → `orderwalk.json`; `check_out.txt` (the `--check` run).

### Counts

| kind | count |
|---|---:|
| MOVES-TWICE (two movers, or two final homes from two sources) | 7 |
| CUT-AFTER-MOVE | 9 |
| ORPHAN-WORK (a move or cut the plan needs, no row) | 5 |
| ORDER | 2 |
| MAP-MISMATCH | 6 |
| RULING-NOT-APPLIED | 4 |

The table: 616 fork production .py files the plan moves or deletes (127.6k lines). Mover per file: C 159, D 126, E 109, A 95, install split 38, realm-kit split 22, realms split 18, store split 17, skills split 5, observability-to-console 2, workspaces split 1, one file C-or-E, **12 with no row**, 11 that no row moves (8 dead candidates that stay put, 3 words files the review keeps home).
TM appendix on today's tree: 433 moves pending, 116 landed (rpc-methods 73, serve-process 37, harness-cli 3, vocabulary 3), 12 dead candidates all still present, 494 stay, 3 "stays" files gone (moved by the lower landing).
After the docs' later sources are applied (review, MU, ML, BF, rulings), the map and the docs disagree on the final feature of 5 files only (blocks M3, M4, M5, X2 below).

**Worst five**

1. **The outer landing moves two files that a READY row deletes afterwards** (C1): `agents/identity/persona_instance_identity.py`, `persona_instance_graph_prune.py`; the delete row is ordered before C, the files move in A.
2. **Two open rows move `agents/characters/` (47 files / 10.7k)** (M1): `RT-PKG-AGENT-CHARACTERS-BECOME-THEIR-OWN-FEATURE` is READY with no waits; landing E moves the same files last, and the review says characters early raises against by 8 and sideways by 19.
3. **Row A's do-line still cites TM L1 and L3 as written** (R1): that is three superseded moves (shared chats into `work/`, running-work's words into vocabulary, `replicate.py` into realms); the one exception that was written down sits on row C, which never moved those files.
4. **Two final features in the map have no row** (O1): `build-identity` (8 files / 1,361) and `long-tool-calls` (4 / 1,566); plus the two code cuts MU says must land before C and before E, and the 12 dead candidates.
5. **`dispatch-delivery` is ordered above `dispatch`, and `dispatch` imports it** (D2): `agent_runtime/running_work/dispatch/agent_chat/detached.py:54`; the split as slotted in the map adds an upward site MU says does not exist.

---

### CHECK 1 (a): moved by two rows, or two final homes

**M1. MOVES-TWICE** — `RT-PKG-AGENT-CHARACTERS-BECOME-THEIR-OWN-FEATURE` (Q:1727) and `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES` (Q:165)
- Files: `agent_runtime/agents/characters/**` (47 files; YAML part `agents.characters`, final `characters`).
- Evidence: Q:1727 "move part `agents.characters` ... out of `agents` into a new feature `characters` (L2)" · "READY 2026-12-11: ruled; order from the feature dependency map"; Q:165 "landing E (TARGET_MAP L12 to L14)"; TM review §4 "Characters must stay last or merged: landing it early raises against by 8 and sideways by 19."
- Fix: close `RT-PKG-AGENT-CHARACTERS-BECOME-THEIR-OWN-FEATURE` as superseded by row E (or make it wait on E).

**M2. MOVES-TWICE** — the serve move (landed `79035213cf`, TM L4) and `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` (Q:176)
- Files moved once already (`serve/rpc/serve_rpc/X` → `rpc_methods/X`, TM appendix lines 1193, 1209, 1246, 1255, 1261): `agent_runtime/rpc_methods/account_fence.py`, `chat_refusals.py`, `peer_roster.py`, `provider_agent_scope.py`, `reverse_lane.py`.
- Evidence: Q:176 "the shared blocks (account_fence.py ..., reverse_lane.py, peer_roster.py, chat_refusals.py, provider_agent_scope.py ...); each block moves to the feature the table names".
- Already landed, so not avoidable; fix: row 176 says these five are rewritten into the feature's door and the file deleted (a cut), not `git mv`, so no file has two moves in history.

**M3. MOVES-TWICE (two homes)** — row A (Q:162) vs the task row's RULED segment (Q:161) and YAML
- Files: `agent_runtime/chats/workspace_shared/__init__.py`, `workspace_chat_export.py`, `workspace_chat_fold.py`, `workspace_chat_turn_end.py`, `workspace_chat_recall.py`.
- TM L1 (TM:255) "`work/shared_chats/` in from chats", appendix final path `work/shared_chats/...` (final feature work). Q:161 RULED "the five new features ... shared-chats ... are approved by name"; BF "`shared-chats` moves in A straight to its own home"; YAML:838-841 home `agent_runtime/shared_chats/`.
- Row A's do-line is "landing A of the reviewed plan (TARGET_MAP L1, L2, L3, L5, L6 as one landing)" and names no change. No row says which landing carries `shared-chats`.
- Fix: row A's do-line names `shared-chats` → `agent_runtime/shared_chats/`.

**M4. MOVES-TWICE (two homes)** — C (Q:163), two sources
- Files: `agent_runtime/agents/subagents/operator.py`, `agent_runtime/agents/subagents/return_summary.py`.
- TM appendix: final feature agent-lifecycle, `agent_lifecycle/subagents/operator.py` / `return_summary.py`. YAML:576-577 lists both under `agents.agent-lifecycle`. BF "`subagents` ... takes agent-lifecycle's two subagent files too (child inspection and return summary, 387 lines)"; Q:161 RULED approves `subagents` by name.
- Also: no row names the landing that creates `subagents` (BF says C; row C's do-line is "TARGET_MAP L7 and L8 with the review's changes").
- Fix: YAML moves the two paths to `agents.subagents`, and row C's do-line names `subagents` (16 + 2 files).

**M5. MOVES-TWICE (two homes)** — row A (Q:162) vs row C's text (Q:163) vs YAML
- Files: `agent_runtime/running_work/running/vocabulary.py`, `running/rows.py`, `running/builds/vocabulary.py`, `running/builds/flutter_argv.py`.
- TM L3 (in row A's list) moves them to `vocabulary/running_words.py`, `running_rows.py`, `build_words.py`, `flutter_argv.py`. Row C says "running-work's words stay home"; BF "do not move the running-work words in at all"; MU puts the two `builds/` files in `builds` (C).
- YAML:1738 still says `agent_runtime/running_work/running/vocabulary.py -> vocabulary` (and says nothing of `rows.py`).
- Fix: delete YAML:1738, and move the "words stay home" clause from row C to row A (L3 is A's).

**M6. MOVES-TWICE (three homes)** — row A (Q:162) vs the closed lower landing
- File: `agent_runtime/agents/identity/persona_assignments/replicate.py`.
- TM L1 "`replicate` to realms", appendix line 455 → `realms/sync/persona_instance_sync/replicate.py`; lower map "`replicate.py` leaves L1 and moves once, in LL, to `realm_families/persona_instance_sync/`"; the lower landing closed DONE `16fe1e0264` without moving it (commit `9f5e4b8a45` kept "the replica writer" in agents); YAML keeps it in `agents.identity` with no leaving note.
- Fix: row A's do-line says `replicate.py` stays in agents (L1 less that file).

**M7. MOVES-TWICE (two landings named for one file)** — D vs E, inside MU
- `agent_runtime/chats/sessions/conversations/native_peer.py`, `process_evidence.py`, `process_index.py` → operator-turn: MU:238-246 (chats section) "Landing: E"; MU:143-151 and the fit table (MU:311) say D.
- `agent_runtime/chats/sessions/conversations/prompt.py` → live-turn: MU chats section "Landing: E"; `live-turn` is created in C.
- Fix: rows D and E each name which of these four it carries (the fit table's D for the three; say C or E for `prompt.py`).

Clean for (a): every other file has one mover. The eight names from chat-actions / chat-views, the three from work-runs, `session-recovery`, `builds`, `dispatch-delivery`, `chat-heads`, `workspace-checkpoints`, `chat-wire`, `chat-questions`, the two strays held for E (`mission_chat_clarify.py`, `operator_gateway_goal.py`), `delivery_directive.py` / `repo_context.py` to doctor, `workspace_scope.py` to agents (rides A, said on Q:172), `git_remote_adopt.py` (lower map → realm-kit, never landed; now once, to realm-git): one landing each, and the map's file lists equal MU's and ML's file lists.

### CHECK 1 (c): a split row and a landing A/B/C/D/E moving the same file

None. The seven `RT-END-*-SPLITS-*` / `RT-END-OBSERVABILITY-HEALTH-MOVES-TO-CONSOLE` rows move 103 files; none is in a landing's set. Nearest: `RT-END-WORKSPACES-SPLITS-OUT-WORKSPACE-ACCESS` (Q:172) moves only `workspaces/access.py`; `workspaces/manage/workspace_scope.py` is A's and the two git files are the realm-kit split's, each said on the row.

### CHECK 1 (b): cut not ordered before the move

Structural, applies to every "before" below: **no landing row waits on any cut row.** A waits only on the closed lower landing; C, D, E wait only on the landing before. Every "before the X landing" is free text on the cut row (block D1).

**C1. CUT-AFTER-MOVE** — `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR` (Q:181) vs A (Q:162)
- Files A moves (TM L5, appendix lines 469-470): `agent_runtime/agents/identity/persona_instance_identity.py` (282) → `agents/identity/persona_assignments/`, `agent_runtime/agents/identity/persona_instance_graph_prune.py` (148) → same; also `agent_runtime/agents/profiles/persona_profiles.py` (trimmed at :247 by the same row) → `agents/identity/`.
- Q:181: "plus the reconcile trio (about 912: persona_instance_identity, persona_instance_prune_rules and their caller; legacy ...)" · "before `RT-END-THE-CHAT-CORE-MOVES-TO-ITS-FINAL-FEATURES`". A lands before C.
- Fix: row 181's last segment reads "the reconcile trio and `persona_profiles.py` before `RT-END-THE-OUTER-FEATURES-MOVE-TO-THEIR-FINAL-HOMES`".

**C2. CUT-AFTER-MOVE** — `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` (Q:137) vs A (Q:162)
- Files: `agent_runtime/agents/create/agent_create/staff.py` (guard :107; A moves it to `agents/seats/staff.py`), `agent_runtime/agents/identity/persona_instance_identity.py` (guard :98; A moves it, C1 deletes it).
- Q:137: "the agents-side part lands before the chat core landing".
- Fix: row 137 says "before the outer landing" for `staff.py`, and drops `persona_instance_identity.py:98` (row 181 deletes the file).

**C3. CUT-AFTER-MOVE** — `RT-SM-NATIVEPEER-WHICH-NOTHING-CONSTRUCTS-IS-DELETED` (Q:148, TAKEN) vs D (Q:164)
- Files: `agent_runtime/chats/sessions/conversations/native_peer.py` (class :125-246), `process_index.py` (the lane branch `origin/lane/w1220zh-hmdaemoncuts` deletes it, 144 lines). Both move to operator-turn in D (MU:311); YAML lists both in `chats.operator-turn`.
- Q:148: "before the chats landing".
- Fix: row 148 says "before the turn pipeline landing". (In flight now, so low risk; the YAML path for `process_index.py` goes when that lane lands.)

**C4. CUT-AFTER-MOVE** — `RT-SM-A-QUEUED-TURN-THAT-RAISES-SETTLES-ON-THE-FIRST-RAISE` (Q:154, TAKEN) vs C (Q:163)
- File: `agent_runtime/chat_turn/engine/chat_root_send_runner.py` (:169-182). It moves in C to `dispatch-delivery` (Q:161 RULED "the queued-send runner stays in `dispatch-delivery` for the move"; TM L8 too).
- Q:154: "before the turn pipeline landing".
- Fix: row 154 says "before the chat core landing".

**C5. CUT-AFTER-MOVE** — `RT-SM-AN-ORPHANED-TURN-IS-READ-AS-INTERRUPTED-NOT-REPAIRED-BY-A-BOOT-SWEEP` (Q:150, TAKEN) vs C (Q:163)
- File: `agent_runtime/chats/sessions/persona_chat_continuity/lease.py` (:239-298); TM L7 moves it to `chat_turn/mission_chat_turns/chat_root_lease.py` (YAML:591 `-> chat-turn`).
- Q:150: "any time".
- Fix: row 150 says "before the chat core landing".

**C6. CUT-AFTER-MOVE** — `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` (Q:138) vs E (Q:165)
- File: `agent_runtime/chats/sessions/persona_chat_continuity/clarify_index.py` (442; sweep C3 "R", redundant). MU sends it to `chat-questions` in E; YAML part `chats.chat-questions`.
- Q:138: "files stay where they are; not in the lower features' or the serve move's files" (written before MU). If C3 removes the index, `chat-questions` is 2 files / 617.
- Same row, `agent_runtime/chat_tools/long_tool_calls.py` and `mcp_job_wake.py` (L1 + L2): they move to `long-tool-calls`, which has no row (O1); BF says the cut goes first.
- Fix: row 138 says "C3 before the chats landing; L1 + L2 before the `long-tool-calls` split".

**C7. CUT-AFTER-MOVE** — `RT-SM-THE-REKEY-TICKER-GOES-ITS-EVENT-TRIGGERS-COVER-IT` (Q:152) and `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS` (Q:136) vs `RT-END-REALMS-SPLITS-INTO-REALM-REKEY-REALM-REVERT-AND-REALM-PUBLISHING` (Q:170)
- File: `agent_runtime/realms/rekey/realm_rekey_triggers.py` (ticker :300-302; repoint :150-153). The split row is READY with no waits and moves it to `agent_runtime/realm_rekey/`; row 152 waits on row 136 and names neither order nor the split.
- Fix: row 170 gets "after `RT-SM-THE-REKEY-TICKER-GOES-ITS-EVENT-TRIGGERS-COVER-IT`" (or row 152 "before the realms split").

**C8. CUT-AFTER-MOVE** — `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` (Q:137) vs `RT-END-OBSERVABILITY-HEALTH-MOVES-TO-CONSOLE` (Q:174)
- File: `agent_runtime/observability/health.py` (475). Sweep V1 (state-machine-sweep:417) lists it under "run, incident, task vocabulary and stores ... no writer"; row 174 moves `health.py` and `incidents.py` to console after A. Neither row names the other; row 137's ordering covers only "the agents-side part" and "the contract line".
- Fix: row 174 waits on row 137 (if V1 empties `health.py`, there is less or nothing to move).

**C9. CUT-AFTER-MOVE (by design, recorded)** — two rows cut after the landing that moves the file, on purpose
- `RT-SM-THE-SETTLE-PUSH-OUTBOX-IS-DECIDED-AGAINST-THE-EVENT-JOURNAL` (Q:143, waits D): `agent_runtime/chat_turn/engine/chat_turn_settles.py` and the ~1,100-line outbox move in C (live-turn), then may be deleted.
- `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN` (Q:147): "the cross-install retry after it": `agent_runtime/running_work/dispatch/agent_chat_dispatch/remote.py` moves in C, trimmed after.
- No fix asked; the owner should know 1.1k lines may move and then go.

Ordered correctly (26 of 47 cut x file pairs in `cuts.tsv`): row 136 / `RT-SM-THE-WORK-TICKS-RIDERS-...` before A for `persona_turn.py`, `goal_turns.py`, `batch/dispatcher.py`, `serve_scheduler.py`; `RT-SM-A-DISPATCH-RUNS-...` and `RT-SM-THE-FORK-DRAIN-...` before C for `agent_chat_dispatch/*`, `dispatch_delivery/{drain,completions,accounting}.py`; `RT-SM-A-TURN-KEEPS-ONE-RECORD-...` T3 before C, T6 / T10 before D; `RT-SM-THE-NATIVE-EXECUTION-RECORD-...` before D; `RT-SM-THE-LIVE-LOG-...` before E; `RT-SM-A-DEAD-TURNS-STEERS-...` before D; `RT-END-CHAT-TURN-AND-TURN-ENGINE-DROP-...` (C, D); `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-...` (`payload_contract.py` to scripts before E); `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-...` and the llama read before A. Cuts after a landed move, fine: `RT-END-A-FEATURES-REFUSAL-...`, `RT-END-SERVE-AND-SERVE-PROCESS-DROP-...`, S4 in row 140, `RT-SM-THE-SERVE-PUSHES-NO-5-S-...`. No move involved: `RT-END-LENS-AND-DEVICES-DROP-...` (one inaccuracy: "no landing moves them", but TM moves `agent_runtime/lens/provenance.py` to chat-turn in C, YAML:1910), `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-...`, `RT-SM-A-LENS-MONITORS-...`, `RT-SM-BRAIN-UPSTREAM-COUNTS-...`.
Row 136's own claim "before the outer landing ... moves engine.py" is harmless but wrong: TM keeps `work/boards/work_store/engine.py` in work (appendix "stays").

### ORPHAN-WORK (a move or cut the plan depends on, with no row)

**O1.** `build-identity` and `long-tool-calls`: no split row.
- YAML:342-345 (`install-roots.build-identity`: `install_roots/boot_code_identity.py`, `build_identity.py`, `build_status.py`, `build_watch.py`, `checkout_probe.py`, `execution_id.py`, `process_stamp.py`, `run_provenance.py`) and YAML:1182-1185 (`chat-tools.long-tool-calls`: `chat_tools/fork_completion_events.py`, `long_tool_calls.py`, `mcp_job_wake.py`, `mcp_progress_relay.py`).
- Q:161 RULED approves both by name; BF "Own row"; `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-LEGACY-AND-UNREACHED-CODE` (Q:179) says "build-identity's split is its own row". No row id contains either name (grep on Q, H).
- Fix: file the two split rows (long-tool-calls after A and after row 138's L1 + L2).

**O2.** The 12 TM dead candidates: no row confirms or deletes them; three sit in parts a landing moves.
- All 12 still on main. Would move: `agent_runtime/work/boards/work_store/schedule_tool.py` (A, YAML `work.work-schedules`; MU counts it in `work-schedules`), `agent_runtime/chats/workspace_shared/workspace_chat_recall.py` (A, `chats.shared-chats`), `agent_runtime/chat_turn/engine/background_completion.py` (D, turn-engine). Stay put: `chat_tools/{approval_read_only_code,file_version_clocks,registry_probe_accounting,terminal_timeout,terminal_wait_ceiling}.py`, `chats/sessions/compression_metadata.py`, `discussions/hosted_room_{driver_ext,parallel_admission}.py`, `providers/source_card.py`.
- TM review §4: "Delete the 12 dead candidates in wave 0, so the 7 that would move never do." Several have importers today (grep: `background_completion` 10 files, `terminal_timeout` 7, `schedule_tool` 5), so "dead" needs the confirm TM asked each lane for.
- Fix: one row (or a line on each of A and D) that settles keep or delete for the three before their landing.

**O3.** `builds/control.py:68` (`_head_home` moved down), "before C" per MU:313. No row names `_head_home`. Without it `builds` below chat-tools has an upward import into running-work (`agent_runtime/running_work/running/builds/control.py:68 -> running/ownership.py`).

**O4.** The three helpers out of `agent_runtime/chats/history/history_controls.py` (:108, :120, :129), "before E" per MU:313. No row. YAML already lists `history_controls.py`, `history_cancellation.py`, `chats/history/__init__.py` under `chat-undo`; MU: "without the cut it stays in chat-history as a stray".

**O5.** The queued-send runner cut. Q:161 RULED: "is cut to turn-engine as its own row afterwards (one registration cut, chat_root_send_runner.py:52)". No such row is filed.

### ORDER

**D1. ORDER** — rows A, C, D, E (Q:162-165)
- Their `waits:` name only the previous landing; A's only wait is closed. Rows that must precede a landing and are still open: before A: Q:136, Q:146 (both TAKEN), Q:180, Q:167, and per C1 / C2 parts of Q:181, Q:137; before C: Q:139, Q:145, Q:140 (T2, T3), Q:147 (part), Q:181, Q:182 (chat-turn), O3; before D: Q:141, Q:151, Q:140 (T6, T10), Q:182 (turn-engine); before E: Q:142, Q:183 (characters), O4.
- Fix: each landing row's `waits:` lists the cut rows that name it.

**D2. ORDER** — YAML final order and C (Q:163)
- YAML:139 "... `dispatch dispatch-delivery running-work`"; YAML:1069-1070 "slot: dispatch's slot, above it".
- `agent_runtime/running_work/dispatch/agent_chat/detached.py:54`: `from agent_runtime.running_work.dispatch.dispatch_delivery import sender_persona` (`sender_persona` is `dispatch_delivery/forge.py`). `detached.py` is `dispatch`; `forge.py` is `dispatch-delivery`. No `dispatch-delivery` file imports `agent_chat/`, `agent_chat_dispatch/` or `agent_request_route.py` (grep).
- MU:179 says "none in either direction between the two"; the lazy import inside a `try` was missed. With the map's order it is one new upward site; with `dispatch-delivery` below `dispatch` it is legal.
- Fix: YAML order comment and both slot comments put `dispatch-delivery` directly below `dispatch`.

Slots checked against the rulings and found consistent: `builds` (below chat-tools, above board), `local-llm` and `local-inference` (below providers, in providers' TM slot after chats' parts), `chat-wire` / `chat-questions` (chats' slot), `chat-heads` < `workspace-checkpoints` < `chat-history`, the five chat-actions names in MU's order, `chat-views` < `chat-verbs` < `chat-undo`, `row-turns` < `work-batches` < `work-schedules`, `session-recovery` directly below `operator-turn`, `operator-turn` below `turn-engine` (review), `chat-start` at chat-open's slot, `shared-chats` right above work, `subagents` above agents, `long-tool-calls` above chat-tools, `runtime-config` < `store` < `secret-files`, `realm-kit` < `realm-git` < `realm-membership`, `workspace-access` lowest in workspaces' slot, `realm-rekey` < `realm-revert` < `realm-publishing` < `realms`, `command-start` / `hermes-install` / `hermes-update`, `build-identity` above install-roots. The order comment holds 90 ids, none twice, none missing. (My import walk is regex-only and resolves a door import to the door's own feature, so it cannot confirm the map's "26 sites + 6" claim; D2 was confirmed by hand.)

### CHECK 4: the map and the rows

`~/.venvs/hermes-test/bin/python scripts/fork_feature_map.py --check`: **exit 0, no output** (run twice, 37 s; `p1a/check_out.txt`).

Coverage: 44 current features, 90 final ids; 46 final features are still parts (57 parts). Every one of the 46 has a does line, a home, a door and a slot in its comment; parts of one final feature carry the same does line and home. Every final feature named in the task row's RULED segments is in the map. Carrier per final feature: `check4.json`.

**X1. MAP-MISMATCH** — row D (Q:164) names features the map does not hold
- Q:164: "landing D (TARGET_MAP L9 to L11 as reviewed: turn-pipeline, agent-run below it, turn-context)". YAML, MU and Q:161's RULED segment use `turn-engine` and `operator-turn` ("operator-turn gives `session-recovery`", "cut to turn-engine"). `turn-pipeline` and `agent-run` are in no map entry.
- Fix: row D's do-line uses `turn-engine` and `operator-turn` (or the owner rules the rename and the map follows).

**X2. MAP-MISMATCH** — YAML has no leaving note for a file row A moves
- `agent_runtime/chat_turn/engine/default_scope.py`: TM L3 / appendix line 605 → `workspaces/manage/default_scope.py`. YAML keeps it in `chat-turn.engine`; the note block YAML:860-867 lists six other files and not this one.
- Fix: add `agent_runtime/chat_turn/engine/default_scope.py -> workspaces` at YAML:862.

**X3. MAP-MISMATCH** — YAML:1738 and YAML:576-577 (same files as M5 and M4): `running/vocabulary.py -> vocabulary` contradicts "words stay home"; `agents/subagents/operator.py`, `return_summary.py` sit in `agents.agent-lifecycle`, BF sends them to `subagents`.

**X4. MAP-MISMATCH** — six serve files `RT-END-SERVE-AND-SERVE-PROCESS-DROP-WHAT-NO-PRODUCTION-PATH-REACHES` (Q:177) hands to other features are not in the map
- Q:177: "about 1.0k belongs to rpc-methods, devices, agents and harness-cli". BF serve section: `agent_runtime/serve/rpc/serve_rpc/twin_params.py` → rpc-methods, `serve/socket/instance_push.py` → agents, `serve/socket/serve_peer_directory_subscriptions.py` → devices, `serve/socket/list_changes.py`, `serve/socket/serve_socket/join_hello.py` → devices / peer-calls, `serve/socket/serve_socket/cli_route.py` → harness-cli. TM says all six stay in serve; YAML's serve entry has no "sends to another feature" block. Each moves once (the serve move left them in place).
- Fix: YAML serve gets the note block, once row 177's lane settles each destination.

**X5. MAP-MISMATCH** — two final ids no row or ruling names
- `live-turn` and `chat-start` appear in no RT-END row and no RULED segment by id (row C describes them in words: "chat-turn split into turn records and live turn state, chat-warmup and chat-open merged"). The names come from MU's preamble and the map. The review gives no file list for the live half ("18 / 5.7k"); the map's `live-turn` is 16 files / 4,608 (`chat-turn.live-turn`, `chats.live-turn`, `providers.live-turn`), which fits the review's 18 less the two accounting files it says may count as records; not verifiable further.
- Fix: row C's do-line names `live-turn` and `chat-start`.

**X6. MAP-MISMATCH (cosmetic)** — YAML:495-499
- The comment "Final feature subagents (L2) ..." sits inside `agents.characters`' `paths:` list; the path line `- agent_runtime/agents/profiles/profile_avatar.py` (YAML:498) follows it, then `- id: agents.subagents`. `--check` does not read comments, so it passes; a reader takes `profile_avatar.py` for a subagents path.
- Fix: move YAML:498 above the comment.

Conditional, not counted: `row-turns` (`work/boards/work_store/persona_turn.py`, `goal_turns.py`) is a final feature in the map; MU:93 "if that lane removes it, the split is two features"; Q:136's RULED segments (no run records, no tick, no write-back) are in flight on `origin/lane/w1220zh-hmdaemoncuts-s1`. `chats/console/operator_channels/{instances,vocabulary}.py` are in `chat-lists` "until that cut" (MU:270-272), no row for the cut.

### RULING-NOT-APPLIED

**R1.** Row A (Q:162) do-line "TARGET_MAP L1, L2, L3, L5, L6 as one landing" carries none of the later changes: `shared-chats` own home (M3), words stay home (M5), `replicate.py` stays (M6), work-runs as `row-turns` / `work-batches` / `work-schedules` and chat-views as `chat-views` / `chat-verbs` / `chat-undo` (Q:161 RULED "carried by the move landings A, C, D and E"), `local-llm` and `local-inference` (Q:161 RULED "moved in the outer landing"). Its title still says "work's course and runs". Fix: one sentence on row A listing these.

**R2.** Row C (Q:163) do-line lists the review's changes but not MU's or BF's for C: `builds` out of `running_work/running/builds/`, `dispatch-delivery`, `delivery_directive.py` to doctor, `subagents`; and it carries "running-work's words stay home", which is A's (M5). Fix: row C's do-line names the four and drops the words clause.

**R3.** Row E (Q:165) title and do-line: "chat history, chat actions and characters" / "TARGET_MAP L12 to L14". Q:161 RULED dissolved chat-actions into five names and split chat-history in three and chats in three. Fix: row E's title and do-line name them.

**R4.** The seven split rows (Q:168-174) share the sentence "the parts take the parent's order slot below it, approved by name here". The map and ML place most parts above the parent (`secret-files`, `realm-git`, `realm-membership`, `skill-review`, `hermes-install`, `hermes-update`). Wording only. Fix: "in the parent's slot, in the order ML gives".

### Checked and clean, one line each

- TM appendix (1,058 rows) against the tree: every "moves" row is either wholly pending or wholly landed; no file sits at both paths; no half-landed landing.
- The lower landing (closed DONE `16fe1e0264`) and the serve move (`79035213cf`): no pending landing or split row re-moves a file they moved, except M2's five rpc-methods files.
- ML's seven moves against YAML parts: file lists and line totals equal (runtime-config 10 / 2,131, secret-files 7 / 1,141, realm-git 19 / 2,745 with the two workspaces git files, realm-membership 3 / 621, realm-rekey 8 / 1,530, realm-revert 7 / 1,845, realm-publishing 3 / 469, skill-review 5 / 860, workspace-access 1 / 402, hermes-install 12 / 1,126, hermes-update 4 / 394).
- MU's splits against YAML parts: file lists equal for all 19 new names and the strays (session-recovery 8 / 770, builds 9 / 2,024, dispatch-delivery 7 / 2,530, chat-questions 3 / 1,059, chat-goals 4 / 879, chat-start 12 / 3,662, and the rest); `machine.py`, `manifest.py`, `planner.py` under `work/boards/batch/` stay in work in both.
- The ruling's `local-llm` (10 files / 2,243: `providers/local_llama/`, `model_admission.py`, `managed_local_floor.py`) and `local-inference` (6 / 802) equal the YAML parts.
- YAML's 20 "sends to another current feature" notes: 18 match the docs; one wrong (YAML:1738), one missing (X2).
- Extraction rows named by YAML features: 28 of 29 closed; the open one (`RT-PKG-WHERE-THIS-INSTALL-KEEPS-ITS-FILES-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR`, Q:194, TAKEN) moves no file a landing or split moves (its left list touches `namespace_seed/instances`, which Q:179 deletes whole).
- In-flight branches read from local refs only (no fetch): `w1220zh-hmdaemoncuts` deletes `chats/sessions/conversations/process_index.py`; `-s1`, `w1220zk-hmbigdeletes`, `w1220ze-hmservescope` rename or delete nothing under `agent_runtime/` or `hermes_cli/` yet.

Not checked: the four-arm simulator numbers; the map's "26 sites + 6 type-only" claim; TM's 95 cuts one by one; which files the lens, devices, harness-cli and chat-tools deletion lists touch beyond the names the rows and BF print (the helpers' listings are not in the tree).


# Appendix K. Plan check: reachable rows and order (with the derived order)

Helper output, unedited. Headings below are the helper's own.

## P1b: every row is reachable (check 2) and the order (check 3)

Tree a hermes-agent checkout at d87baca04e (= origin/main). Read-only. Q = runtime-queue.md, H = fork-hygiene-queue.md, line numbers as of that commit.
Scripts and raw output: the sweep lane's scratch folder (not kept), `p1b/` (`rows.py` parser, `set.py` plan-row set, `check2a.py` + `check2a.txt` ids and task membership, `dupscan.py` + `dupscan.txt` shared files, `graph.py` wait graph, `order.py` + `order.txt` the order).

Plan-row set: 58 rows in the four tasks' groups (4 task rows, 5 RT-TT, 22 RT-SM, 22 RT-END, 5 serve-owned-state), plus `RT-PKG-THE-AGENTS-CUTS-WHOSE-HAND-IN-RUNS-UP-TO-THE-RPC-GET-ONE-CARRIER` (Q1908), `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` (H51), `RT-PKG-NO-FORK-DAEMON-OR-RECOVERY-PASS-WRAPS-A-TURN-THE-AGENT-LOOP-ALREADY-COVERS` (H106), and the older open rows they collide with.

Two facts that change how the plan reads today:
- The lower features' landing and the serve scope are CLOSED: `RT-END-THE-LOWER-FEATURES-STOP-REACHING-UP-AND-MOVE-TO-THEIR-FINAL-HOMES` DONE 16fe1e0264 and `RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST` DONE 6226a8dfa6 (archive runtime-queue-2026-12.md:390, :389). Both commits are in HEAD.
- Lanes in flight (branches ahead of main): w1220zh-hmdaemoncuts (3 wip commits, slice 3) and -s1 (1 wip: the work engine cut), w1220zk-hmbigdeletes (1 commit claiming four RT-END rows; the claim is not on main). Six RT-SM rows carry `TAKEN ... w1220zh-hmdaemoncuts` on main.

Counts by kind: UNREACHABLE 4 · DUPLICATE-ROWS 7 · ORPHAN-WORK 12 · RULING-NOT-APPLIED 3 · ORDER 9 · CUT-AFTER-MOVE 4 · MOVES-TWICE 1 · MAP-MISMATCH 1. No cycle, no mutual wait.

### Worst five

1. **The outer landing can be taken now with nothing on its row to stop it** (ORDER-1). Its only wait is the closed lower landing; the four cuts that must precede it say so only on their own rows, and one of them is still wip on a branch.
2. **The four move-landing rows still describe TARGET_MAP only** (RULING-NOT-APPLIED-1). About 20 ruled features and re-homes (row-turns, shared-chats, local-llm, subagents, dispatch-delivery, session-recovery, chat-questions, `workspace_scope.py` ...) are named only on the task row. A lane briefed from the landing row moves those files to the old homes and they move again.
3. **Work the docs or a ruling promise "its own row" has no row** (ORPHAN-1 to -5): the queued-send runner cut, the `build-identity` split, the `long-tool-calls` split, the `builds/control.py:68` cut before C, the `history_controls.py` cut before E, and the 12 dead candidates (7 would otherwise move).
4. **Four cuts sit after the move of their file as the rows are written** (CUT-AFTER-MOVE-1 to -4): the health arms vs the health move to console, the clarify index ("files stay" is stale), NativePeer (says before E, moves in D), the queued-turn retry arm (says before D, moves in C).
5. **`RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` is unblocked and would build owner objects for two threads that two RT-SM rows delete** (DUPLICATE-3), and six rows in all sit DEFERRED on a wait that already closed (UNREACHABLE-1).

---

## CHECK 2: every row is reachable

### 2a. Ids, states, nicknames, task lists

Clean:
- Every backticked id named in a `waits:`, after, before, with, rides, same-lane or DEFERRED phrase on the 58 rows resolves to an open row or a closed DONE row. No misspelt id. Full list per row in `check2a.txt`.
- Every existing row of each group is listed on its task row, and every listed id exists (test-trim 5/5, state-machine-cuts 22/22, hermes-end-state 22 open + 4 closed, serve-owned-state 5 open + 1 closed).
- The one id that exists nowhere is on an older task row, not on the four: `TASK-AGENT-VIEWS-ASK-HERMES-ONLY-FOR-WHAT-THEY-SHOW`, named by `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (Q189, "Eternia side:").

Nicknames resolved:

| nickname (where) | resolves to |
|---|---|
| the serve move / serve landing / serve engine's landing (Q161, Q175, Q185, RT-TT) | `RT-END-THE-SERVE-ENGINE-AND-THE-RPC-METHODS-ARE-THEIR-OWN-FEATURES`, closed DONE 79035213cf |
| the carry check (Q161) | `RT-END-EVERY-FORK-EDIT-CARRIED-IN-AN-UPSTREAM-FILE-HAS-A-ROW-OR-A-REASON`, closed DONE 9924565038 |
| C1 / C2 / C4 (Q161, Q162) | `RT-PKG-THE-AGENTS-CODE-STOPS-IMPORTING-UP-THE-ORDER-AND-IN-CIRCLES` 67acbc844d / `RT-PKG-THE-CHAT-CORE-IMPORTS-NO-FEATURE-ABOVE-IT` 6e12c6c288 / `RT-PKG-THE-RPC-REGISTRY-AND-THE-SERVE-ENGINE-IMPORT-NOTHING-ABOVE-THEM` 28de2bcb2e, all closed |
| lane C3, the lower features' landing / moves (Q1908, Q136, Q137, Q152) | `RT-END-THE-LOWER-FEATURES-STOP-REACHING-UP-AND-MOVE-TO-THEIR-FINAL-HOMES`, closed DONE 16fe1e0264 |
| the outer / chat core / turn pipeline / chats landing = landing A / C / D / E | the four open `RT-END-...` move rows (Q162 to Q165) |
| the work engine cut, the daemon-delete lane's work-engine cut (Q152, Q180), W1 | `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS` |
| the refusal-code row (Q176) | `RT-END-A-FEATURES-REFUSAL-CARRIES-ITS-WIRE-CODE-AND-THE-ERROR-TABLES-GO` |
| the dead-seat row (Q181) / the dispatch row (Q147) | `RT-SM-THE-DEAD-SEAT-STATE-...` / `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` |
| sweep ids N1 N2 N3 N4 N5 N6 N7 N8, T4, T13, D2+D3+D4, A5+V1, C12+C7, C3+K1+L1+L2 | the RT-SM row whose text names each id; all 101-machine and 82-loop cut verdicts have a row (see 2c) |
| "build-identity's split is its own row" (Q179) | NO ROW (ORPHAN-2) |
| "lane agents-split, which has no row yet" (Q1852, `RT-PKG-THE-SEAT-STORES-LAST-SEVENTEEN-VERBS-ARE-CALLED-AS-FUNCTIONS`) | now the chat core landing (its own DEFERRED segment says so); the "no row yet" text is stale |
| "the CLI-handlers row that opened after B" (big-features read) | `RT-PKG-THE-CLI-HANDLERS-READ-THE-SERVE-REQUEST-WITHOUT-IMPORTING-THE-SERVE-ENGINE` (Q1903); it is about imports, not handler logic (ORPHAN-8) |
| "landing B" / "B" | ambiguous. In every design doc (target-map review section 4, both sweeps) B is the SERVE landing (L4) and the lower landing is LL. P1COMMON calls the lower landing B. No queue row uses the letter B, so nothing to fix in the queues; do not paste "B" into a row. |

Problems:

**UNREACHABLE-1** · rows held DEFERRED on a wait that has closed; nothing flips them
- `RT-END-THE-OUTER-FEATURES-MOVE-TO-THEIR-FINAL-HOMES` (Q162): "waits: `RT-END-THE-LOWER-FEATURES-...` · DEFERRED 2026-12-20: ... the lower features' landing lands first". That row is DONE 16fe1e0264.
- `RT-PKG-THE-AGENTS-CUTS-WHOSE-HAND-IN-RUNS-UP-TO-THE-RPC-GET-ONE-CARRIER` (Q1908): "DEFERRED: held ... until the lower features' moves land"; its RULED says "re-measure each held cut after that landing". The re-measure is due and nobody is asked to do it.
- `RT-PKG-THE-PROVIDERS-KEEP-THEIR-BINDINGS-ADMISSION-AND-WARNINGS-WITH-AN-OWNER` (Q1861), `RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` (Q1862), `RT-PKG-THE-SERVE-RPC-REGISTRY-IS-OWNED-NOT-A-MODULE-DICT` (Q1863), `RT-PKG-EVERY-FORK-PROCESS-GLOBAL-HAS-AN-OWNER-AND-THE-CENSUS-IS-ENFORCED` (Q1892): each "waits: `RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST` · DEFERRED ... the owner objects wait for the serve scope". That row is DONE 6226a8dfa6.
- Fix: restate each row's state in one line: Q162 "DEFERRED: after the cuts in ORDER-1"; Q1908 READY for the re-measure; the four owner rows READY or DEFERRED on what ORDER-6 and DUPLICATE-3 name.

**UNREACHABLE-2** · the five RT-TT rows have no landing to ride for most of their features
- `RT-TT-SERVE-PROCESS-AND-RPC-METHODS-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS` (Q131): "moved by the serve landing 79035213cf before the trim rule" and "DEFERRED: trimmed in the landing that moves or splits these features, never as a pass of its own". No landing moves or splits serve-process or rpc-methods again.
- Same for the other four: of their 30 features only store, realm-kit, realms, workspaces, skills, install-and-update and observability have a split row; vocabulary, console, doctor and speech only receive files; realm-families, realm-sync, workspace-admin, project-files, flow-charts, board, office, prompt-observability, chat-media, upstream-doors, plugin-doors, public-access, install-roots, harness-cli, launcher-supervision, mcp, messaging, phone, peer-calls have no move at all.
- All five and their task row say "waits: `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR`", a task, which closes only after the landings they are meant to ride.
- Features in no test row at all: serve, lens, devices, providers, chat-tools are covered by the drop rows' "the rest are cut to consumer and security tests in the same commit"; discussions and scopes are covered by nothing.
- Fix: on each RT-TT row name the carrier per feature (the split row, the drop row, or "after landing E, one pass"), and make the wait the last carrier instead of the task.

**UNREACHABLE-3** · `RT-SM-A-LENS-RECEIPT-LEFT-FORGING-IS-SETTLED` (Q144)
- "waits: `TASK-HERMES-NO-STATE-MACHINE-KEEPS-WHAT-A-TURN-ALREADY-RECORDS` · DEFERRED: ... fixed with the other cuts". It waits on its own task and names no cut; no event makes it ready.
- Fix: make it READY (lens files move in no landing) or name the lens row it rides (`RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER` or `RT-SM-A-LENS-MONITORS-SCHEDULE-RIDES-THE-SERVE-SCHEDULER`).

**UNREACHABLE-4** · task-row counts and lists are stale
- `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` (Q161): "7 open subtasks ... 7 deferred: `RT-END-THE-LOWER-FEATURES-...`, ..., the serve move (closed DONE 79035213cf), ...". The lower landing is closed too; the group has 22 open rows (5 landings and the test row, 1 read, 7 splits, 9 cuts); 14 of them are READY and 8 deferred.
- `TASK-HERMES-NO-STATE-MACHINE-KEEPS-WHAT-A-TURN-ALREADY-RECORDS` (Q135): "9 subtasks ..., 11 more ... (9 ready, 1 needs plan, 3 deferred: <13 ids>)". 13 ids follow, 9+1+3 = 13, so "11 more" should read 13; the task has 22 rows, not 20. Its "order against the end-state landings" segment places only the first 9 rows; the 13 daemon rows are not placed.
- `TASK-HERMES-EACH-SERVE-OWNS-ITS-LIVE-STATE` (Q185): "6 subtasks (6 deferred: `RT-END-ONE-SERVE-SCOPE-...`, ...)" then "READY: lane w1220ze-hmservescope starts the serve scope". The scope row is closed; 5 are open.
- `TASK-HERMES-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` (Q126): 5 listed, 5 exist, all deferred. Clean.
- Fix: rewrite the three count phrases; add the daemon rows to the SM task's order segment (the order is at the end of this file).

### 2b. Duplicate rows

Checked and clean (not duplicates):
- `RT-END-A-FEATURES-REFUSAL-CARRIES-ITS-WIRE-CODE-AND-THE-ERROR-TABLES-GO` vs `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER`: tables (720 lines) vs handler logic and shared blocks (890); sequenced by a `waits:`.
- `RT-END-EACH-MOVED-FEATURE-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` vs the RT-TT rows: split by "features that still move" vs the rest; the split and drop rows trim their own files. Small overlap only where a non-moving feature receives files (vocabulary, console, doctor, speech).
- `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-...` vs `RT-SM-THE-WORK-TICKS-RIDERS-...`: both remove the tick, but records vs riders, "lands with", same lane, both TAKEN. One wording fault inside the first: its body still says "WRITE_BACKS stays" while its second RULED says "WRITE_BACKS and the work_report parse go" (RULING-NOT-APPLIED-3).
- The RT-END-*-DROP-* rows vs RT-SM rows in the same folders (`serve_process/` boot_sweeps, background_workers, request_pool; `lens/`; `chat_tools/long_tool_calls.py`; `work_store/`): different lines in each case except the three pairs below. Two lanes (zh-daemoncuts, zk-bigdeletes) edit `serve_process/` at once; that is a rebase cost, not a duplicate.
- The lower landing vs the 7 split rows: no shared work; the splits start from where the lower landing left the files (but see MOVES-TWICE-1).
- `RT-PKG-FORK-FILE-AND-CONFIG-READS-RIDE-UPSTREAMS-HELPERS` (Q1815) vs the drop rows: same rule (call upstream's file helpers), different sites (the read's sites are in characters, install-roots, vocabulary; Q1815's remaining ones are in agents and providers). Not a duplicate, but see ORDER-8.

**DUPLICATE-1** · `RT-PKG-NO-FORK-DAEMON-OR-RECOVERY-PASS-WRAPS-A-TURN-THE-AGENT-LOOP-ALREADY-COVERS` (H106) vs six RT-SM rows
- H106 "do: the cut list `RT-SM-THE-WORK-ENGINE-...`, `RT-SM-THE-WORK-TICKS-RIDERS-...`, `RT-SM-THE-LOOP-DEFECTS-...`, `RT-SM-NATIVEPEER-...`, `RT-SM-AN-ORPHANED-TURN-...`, `RT-SM-A-QUEUED-TURN-THAT-RAISES-...`". Each of the six is itself TAKEN by the same lane. H106 carries no work of its own and is listed on no task row.
- Fix: H106 closes (it is the lane's carrier); the lane closes the six rows it names.

**DUPLICATE-2** · `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` (Q176) vs `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` (H51)
- Q176: "supersedes the deferred `RT-PKG-RPC-METHODS-ONLY-...` ..., which closes when this lands". H51 does not name Q176 and is still an open DEFERRED row with its own list of 59 methods and handoffs.
- Fix: H51 closes now as superseded, after Q176 takes any method H51 lists that the big-features read does not (H51 names office_surface_writes, office_actor_writes, level, map, peer, media; Q176 names map/level, office.resolve_conflict, prefab.set, media index).

**DUPLICATE-3** · `RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` (Q1862) vs `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` and `RT-SM-THE-FORK-DRAIN-STOPS-READING-THE-COMPLETION-QUEUE-UPSTREAMS-POLLER-ALREADY-DRAINS`
- Q1862 left to do: "a `DeliveryDrain` owner built by the serve ... `cancel_watch.py` `_thread` ... one `DispatchSupervisor` built by the serve". Q139: "the serve-side restore sweep and cancel watch go with it"; Q145: "the drain thread ... and start_delivery_drain go". The build sweep, the third thread, was done at e27eef9249.
- Fix: Q1862 waits on the two RT-SM rows and then closes if nothing is left (its allowlist entries go in their commits).

**DUPLICATE-4** · `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING` (Q180) vs `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` (Q137)
- Q180: "vocabulary about 0.5k (PersonaAssignment and the assignment state sets, referenced nowhere)"; the read adds "14 retired task-state words". Q137 (sweep A5 + V1): "`TaskState` and the two assignment state sets have no importer at all", goes `vocabulary/states.py`, `vocabulary/run_records.py`.
- Fix: the assignment state sets and task-state words move to Q180 (it lands first, before A); Q137 keeps the run and incident vocabulary and the stores.

**DUPLICATE-5** · `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR` (Q181) vs four older rows
- vs `RT-FU-THE-PERSONA-ALIAS-REGISTRY-GOES-OR-GETS-A-WRITER` (Q1794): both delete the alias readers in `persona_assignments/store.py` and `identity_lookup` ("the legacy and alias id path, store.py and identity_lookup.py" vs "delete the readers, the seed key and their tests (an RPC answer change, revision named)"). Q1794 closes into Q181; Q181 must then name the `runtime.persona.instance.resolve` answer change, which its "no RPC name or field change unless the row names it" forbids as written.
- vs `RT-PKG-THE-FORKS-OLD-FORMAT-BRANCHES-GO-WITH-THEIR-FEATURES-MOVE` (Q45): "`persona_instance_identity.py:600-700` folds legacy-id rows" is inside the reconcile trio Q181 deletes. Strike that item on Q45; Q45 keeps its other items (no END row has them) but its wait `RT-PKG-THE-RUNTIMES-FLAT-MODULES-MOVE-INTO-THEIR-DOMAIN-PACKAGES` is closed (archive :303), so it also needs a new wait.
- vs `RT-FU-AN-ORPHANED-AGENT-ROW-IS-PRUNED-BY-ITS-PERSONAS-PROFILE` (Q1850) and the `last_heartbeat_at` half of `RT-SM-THE-LOOP-DEFECTS-THE-DAEMON-SWEEP-SAW-ARE-SETTLED` (Q155): both fix `persona_instance_prune_rules.py` (:365, :48), a file Q181 deletes ("the reconcile trio (about 912: persona_instance_identity, persona_instance_prune_rules and their caller; legacy by the 2026-12-20 ruling)"). Q1850 closes as moot when Q181 lands; Q155 (TAKEN, landing first) should only delete the hold, not write a writer.

**DUPLICATE-6** · the three dispatch rows share one thread and one file without saying who deletes what
- `RT-SM-A-DISPATCH-RUNS-...` (Q139): "the private runner and the drain mirror are gone" (D4, `accounting.py:424-456`). `RT-SM-THE-FORK-DRAIN-...` (Q145): "the drain thread, ~450 of completions.py, ~300 of accounting.py and start_delivery_drain go". `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-...` (Q147): "the skill-lend sweep" (`drain.py:212-225`, a pass on that same drain thread).
- Q145 and Q147 name Q139; Q139 names neither. The mirror in accounting.py is in both Q139 and Q145.
- Fix: one line on Q139: "one lane with Q145 and Q147; Q145 deletes the drain thread and accounting.py's mirror, this row the runner, restore sweep and cancel watch".

**DUPLICATE-7** · `RT-PKG-WHERE-THE-FORKS-OWN-CONFIG-KEYS-LIVE-IS-RULED-ONCE` (Q1823) vs `RT-END-STORE-SPLITS-OUT-RUNTIME-CONFIG-AND-SECRET-FILES` (Q168)
- Not the same work, but the same files: Q1823 rewrites where `store/harness_settings.py` and `store/config` read keys; Q168 moves both to `runtime-config`. Neither names the other; Q1823's wait is closed (archive :352).
- Fix: Q1823 says "after `RT-END-STORE-SPLITS-OUT-RUNTIME-CONFIG-AND-SECRET-FILES`", so the split stays move-only.

### 2c. Orphan work

What was walked: big-features read (all 16 feature sections, the rpc-methods section, the fit table, the 9 defect candidates, 3 owner questions); midsize-upper (10 features, fit table, 3 questions); midsize-lower (13 features, fit table); state-machine sweep (17 cut verdicts, 2 undecided, 3 defects, order table); daemon sweep (22 cut verdicts, 5 questions, 3 defects, order table); target-map review (4 items); lower review (summary; its landing is closed); fork-extraction review (10 top cuts, 2f legacy list); breakup plan (6 steps, 6 decisions).

Clean (a row carries it):
- State-machine sweep: all 17 cuts, both undecided machines and all 3 defects have a row (D2+D3+D4, A5+V1, C12, C7, C3, L1+L2, W1, T2, T3, T6, T8, T10, S4, K1, T4, T13; defect 1 in the dead-seat row, 2 in the Lens receipt row, 3 in the work-engine row).
- Daemon sweep: N1 to N8, T4, D2 to D4, W1 and its riders, loops 36, 37, 42, the L1/L2 boot sweep, questions 1 to 5 and defects 1 to 3 all have a row. Exceptions: ORPHAN-9.
- Big-features deletions: each of the 16 feature sections is carried by one of the 7 drop rows or the 2 rpc-methods rows ("done when: every item the read lists for these features is deleted or shown live"). Exceptions: ORPHAN-2, -3, -7, -8.
- Midsize-lower: every split and re-home has one of the 7 split rows.
- Fork-extraction review's 10 top cuts: 1 to 4 and 8 are landings A, C, D and the closed serve move; 5 is Q176; 6 is the serve-owned-state task; 7 is the closed lower landing; 9 the same-jobs rows; 10 is ORPHAN-11.
- Breakup plan: superseded by TARGET_MAP and its review; its 6 steps map onto landings A, C, D, the closed serve move and Q176.

**ORPHAN-1** · the queued-send runner cut (confirmed)
- Q161 RULED: "the queued-send runner stays in `dispatch-delivery` for the move and is cut to turn-engine as its own row afterwards (one registration cut, chat_root_send_runner.py:52)". grep for `chat_root_send_runner.py:52` and "queued-send runner" finds only Q161 and Q139. No row.
- Fix: file one RT-END row, DEFERRED, waits `RT-END-THE-CHAT-CORE-MOVES-TO-ITS-FINAL-FEATURES` (dispatch-delivery lands there).

**ORPHAN-2** · the `build-identity` split
- Q161 RULED approves `build-identity` by name; `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-LEGACY-AND-UNREACHED-CODE` (Q179) says "(build-identity's split is its own row)"; big-features read: "Split now: `build-identity` (1.4k) out ... Own row". No row; "build-identity" appears on no other open row.
- Fix: file a split row like the 7 lower ones, after Q179 (its deletions first, so deleted files do not move).

**ORPHAN-3** · the `long-tool-calls` split
- Q161 RULED approves it; big-features fit table: "no landing: chat-tools (`long-tool-calls`, after state-machine-sweep L1 + L2) ... own rows". The feature map already places `chat_tools/long_tool_calls.py` and `mcp_job_wake.py` in final feature long-tool-calls (fork-features.yaml:1191-1192). No row moves them.
- Fix: file a split row waiting on `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` (L1+L2) and the chat-tools half of `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-DEV-EQUIPMENT-AND-UNREACHED-CODE`.

**ORPHAN-4** · two cuts the midsize-upper read puts before a landing
- midsize-upper fit table: "cuts before the landing that needs them: `builds/control.py:68` (`_head_home` down) before C; the three helpers out of `history_controls.py` before E." grep for `history_controls`, `builds/control`, `_head_home` in Q and H: nothing.
- Fix: one small cut row each (or one row with both), the first before C, the second before E.

**ORPHAN-5** · the 12 dead candidates
- TARGET_MAP :300 "12 files are named only by their own door (appendix: dead candidates); each lane confirms no reader before deleting"; review: "Delete the 12 dead candidates in wave 0, so the 7 that would move never do." All 12 still exist (about 1,015 lines): chat_tools/approval_read_only_code.py, file_version_clocks.py, registry_probe_accounting.py, terminal_timeout.py, terminal_wait_ceiling.py; chat_turn/engine/background_completion.py; chats/sessions/compression_metadata.py; chats/workspace_shared/workspace_chat_recall.py; discussions/hosted_room_driver_ext.py, hosted_room_parallel_admission.py; providers/source_card.py; work/boards/work_store/schedule_tool.py. Only the epoch counter in registry_probe_accounting.py is named on a row (Q183). workspace_chat_recall.py (252) moves in A with shared-chats.
- Conflict to settle first: midsize-upper lists schedule_tool.py as a live file of `work-schedules` (door name `handle_schedule_manage`), the map lists it as a dead candidate.
- Fix: one row "the 12 dead candidates are confirmed and deleted", before A.

**ORPHAN-6** · the 26 import sites the design leaves to code cuts
- fork-features.yaml final-order comment: "Every import between final features points down this list except 26 sites the design leaves to code cuts". Landing E's done-when is "against-order, sideways and inner cycles read 0 fork-wide". Rows that hold some of them: Q1908 (agents held cuts), `RT-PKG-CHATS-CHAT-TURN-AND-WORKSPACES-READ-WORKS-RECEIPTS-AND-REFUSALS-FROM-BELOW-IT` (Q1876), Q1852. No row lists the 26 or says which landing each precedes.
- Fix: list the 26 on Q1908 (or a sibling row) with the landing each must precede.

**ORPHAN-7** · defect candidates from the big-features read with no row (7 of 9)
- Have a row: 5 (`provider_env_token_remove`, named on Q180), 6 (PoolRotationMixin, `RT-FU-THE-ANTHROPIC-POOL-ROTATES-ON-UPSTREAMS-STORED-ORDER-OR-SAYS-WHY`). Covered by a drop row's listed items: 2 (`invalid_client_scope` two codes, in serve's "rules written twice", Q177), 3 (second toolset resolve, Q183 names it).
- No row: 1 `stage_shipped_profile` skips upstream `create_profile`; 4 Lens private-address refusal weaker than `is_safe_url` (a security item; it is under "Upstream", not "Goes", and Q178's text does not name it); 7 `agent_duplicate.py:196` no compensation; 8 `display_name` in three places; 9 `WorkspaceSubscriptions.publish` on the publisher's thread.
- Fix: name 4 on `RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER`; file 1, 7, 8, 9 as deferred defect rows.

**ORPHAN-8** · other big-features items no row carries
- serve-process "Ceremony to cut": an RPC chat turn goes through argv (`spawn_chat_turn`, `_ArgvRequest`), and harness-cli's "Inversion": `runtime.persona.instance.create` runs the CLI handler through `run_cli_chat_verb` (about 270 lines), plus "about 52 handlers hold more than 15 lines". The fit table sends these to "the CLI-handlers row"; Q1903 does not hold them, and neither `run_cli_chat_verb` nor `_cmd_persona_instance_create` is on any row.
- vocabulary "Files with one reader go home: `event_record` (store), `journal_cursor` (rpc-methods), `process_env_defaults` (harness-cli)": on no row (Q180 is deletions only).
- chat-turn "four islands to send home" (1.3k: chat-history vocabulary, profile-runner words, retry-wait frame, Lens provenance): on no row and not named on landing C.
- characters `fake_draftsman.py` (383, "needs a hand-in first; listed, not counted") and the `draft_lock.py` read; agent-lifecycle's create ceremony ("should be read by that task", the state-machine task); install-roots "serve discovery ... belongs with serve's registry records".
- Fix: add each to the row of its feature (Q177/Q179 for the argv and CLI items or a new row; Q180; landing C; Q183; a read row under the SM task; Q179).

**ORPHAN-9** · daemon-sweep leftovers
- G1 goal continuation (`chat_goal_loop.py`, about 250 lines, "after D ... with the send-queue decision"): the waker's new caller is on `RT-SM-THE-WORK-TICKS-RIDERS-...`, the cut itself is on no row (only Q1876 mentions the file, for another reason).
- K1+ the slot-run watcher thread: `RT-SM-A-DISPATCHED-TURN-...` says it "joins `RT-SM-CLARIFY-SLOT-SETUP-...`", but that row's text does not list it.
- "The steer inbox watcher ... A read for the lane that cuts T6": not on `RT-SM-A-TURN-KEEPS-ONE-RECORD-OF-ITS-STATE` or the dead-turn-steers row.
- The Eternia rows the SM task promises ("their removal becomes an Eternia row when these cuts land"; `orphaned_turns_repaired` kept at 0; `runtime.schedule.list` addition; the busy and turn.progress pushes): promised on 5 rows, none filed yet. Fine while the cuts are open; say on the task row that each closing commit files its Eternia row.
- Fix: one deferred row for G1 (after D); one line each on Q138 and Q140.

**ORPHAN-10** · target-map review follow-ups
- "Each row above is a follow-up row of its own; none blocks the moves" (8 places the fork runs beside an upstream mechanism: send queue, accept receipt, goal continuation, frames, agent build, clarify wait, pasted files, agent reuse). None filed. Low; file as one deferred row or record "not filed, on purpose".
- "59 imported names in 27 files outside the fork's folders ... each move lane must do it and the fork-footprint fixtures will move": not on any landing row. One line on each of the four landing rows.

**ORPHAN-11** · fork-extraction review 2f legacy paths
- `lens/store_owner.py:80 migrate_episode_chat_owners` (needs an owner call), `repo_context.py:221 legacy_harness_worktree_base_dir` (the file moves to doctor in D), `instance_history.py:81 legacy_route_id`, the child-returned event, the argv fallback: none named on a row (the terminal-envelope legacy reasons are on Q1902). The owner's 2026-12-20 legacy ruling covers them.
- Fix: add the first to Q178 with its owner question, the second to a cut before D, the rest to Q45.

**ORPHAN-12** · rows the plan says will be filed on a read's answer (not orphans yet, listed so they are not lost)
- `RT-END-THE-LOCAL-LLAMA-WRAPPER-...`: "any cut is filed as its own row before" landing A. `RT-SM-THE-NATIVE-EXECUTION-RECORD-...`: "a cut becomes its own row before the turn pipeline landing". Both reads are READY and unclaimed; A and D cannot be scheduled until they answer.

**RULING-NOT-APPLIED-1** · the four move-landing rows do not carry the ruled addenda
- Q161 RULED ("Take all three"): MIDSIZE_UPPER is "accepted as an addendum to TARGET_MAP and its review, carried by the move landings A, C, D and E so each file moves once"; BIG_FEATURES rulings add local-llm and local-inference "moved in the outer landing", subagents, shared-chats.
- The landing rows: Q162 "do: landing A of the reviewed plan (TARGET_MAP L1, L2, L3, L5, L6 as one landing)"; Q163 "landing C (TARGET_MAP L7 and L8 with the review's changes ...)"; Q164 "landing D (TARGET_MAP L9 to L11 as reviewed ...)"; Q165 "landing E (TARGET_MAP L12 to L14)". None names an addendum feature. Each of these names appears on exactly one open row, the task row: local-llm, local-inference, shared-chats, row-turns, work-batches, work-schedules, chat-verbs, chat-undo (A); subagents, builds, dispatch-delivery (C); session-recovery (D); chat-wire, chat-questions, chat-heads, workspace-checkpoints, chat-live-log, chat-settings, chat-mint, chat-goals, chat-lists (E).
- Also riding A by another row's word only: `workspaces/manage/workspace_scope.py` to agents (`RT-END-WORKSPACES-SPLITS-OUT-WORKSPACE-ACCESS`: "rides `RT-END-THE-OUTER-FEATURES-...`"); TARGET_MAP_LOWER had that file as "stays".
- Fix: one segment on each landing row: "plus the MIDSIZE_UPPER and BIG_FEATURES addenda for this landing: <the names above>; the table is fork-features.yaml's final homes".

**RULING-NOT-APPLIED-2** · `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` (Q138) still says "files stay where they are"
- Later ruling (MIDSIZE_UPPER, accepted) and the map put `clarify_index.py` and `clarify_tickets.py` in final feature chat-questions (fork-features.yaml:634-635, lands in E) and `long_tool_calls.py`, `mcp_job_wake.py` in long-tool-calls (:1191). See CUT-AFTER-MOVE-2.

**RULING-NOT-APPLIED-3** · `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS` (Q136) body vs its rulings
- Body: "WRITE_BACKS stays ... the send runner keeps the entry until the ending is on the row"; done-when: "a crash ... never loses an ending". RULED twice after: "this replaces the lean-engine design above: no run records, no write-back table" and "WRITE_BACKS and the work_report parse go". The row is TAKEN; its done-when still tests the replaced design.
- Fix: the lane rewrites the done-when at close (a claimed row plus a live turn is the run state; the agent's row tool marks the ending).

---

## CHECK 3: order

Graph: 60 nodes (59 rows, 3 of them closed, plus part 2 of one row), 45 edges stated on rows (`waits:` and position prose), 26 more derived from the docs, the map and the rulings where rows are silent or wrong (`graph.py` lists each with its source).

Clean:
- No cycle. No row waits on a row that directly or transitively waits on it, on the stated edges or with the derived ones added.
- The landing chain is stated on the rows as `waits:` in one direction and is consistent: lower (closed) then A, C, D, E; the test row rides A to E.
- The SM task's order segment agrees with its first 9 rows (work records before A; dispatch, T2, T3, agents-side seat state before C; T6, T8, T10, the T13 read before D; live log and worker conversations before E).
- `RT-SM-THE-REKEY-TICKER-...` (after the lower landing and the work-engine cut), `RT-SM-THE-LOOP-DEFECTS-...`, `RT-END-WORKSPACES-SPLITS-OUT-WORKSPACE-ACCESS` (after the realm-kit split), `RT-END-THE-RPC-METHODS-ONLY-...` (after the refusal row), `RT-PKG-THE-FORKS-APPROVAL-HALF-...` (after D, the serve-to-turn handoff): each wait matches its reason.

**ORDER-1** · no landing row names a cut that must land before it; landing A is open to be taken
- Stated on the cut's side only:
  - before A: `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-...` ("must land before the outer landing (`RT-END-THE-OUTER-FEATURES-...`) moves engine.py"), `RT-SM-THE-WORK-TICKS-RIDERS-...`, `RT-END-THE-LOCAL-LLAMA-WRAPPER-...` and any cut it files, `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING`, `RT-END-STORE-SPLITS-OUT-RUNTIME-CONFIG-AND-SECRET-FILES` ("cheapest"); with no row: the dead candidates (ORPHAN-5).
  - before C: `RT-SM-A-DISPATCH-RUNS-...`, `RT-SM-THE-FORK-DRAIN-...`, `RT-SM-A-DISPATCHED-TURN-...` (part 1), `RT-SM-A-TURN-KEEPS-ONE-RECORD-...` (T2, T3), `RT-SM-THE-DEAD-SEAT-STATE-...` (agents side), `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-...`, `RT-END-CHAT-TURN-AND-TURN-ENGINE-DROP-...` (chat-turn part), `RT-SM-A-QUEUED-TURN-THAT-RAISES-...` (CUT-AFTER-MOVE-4); with no row: `builds/control.py:68`.
  - before D: `RT-SM-A-TURN-KEEPS-ONE-RECORD-...` (T6, T8, T10), `RT-SM-A-DEAD-TURNS-STEERS-...` (NEEDS PLAN), `RT-SM-THE-NATIVE-EXECUTION-RECORD-...` and its cut, `RT-END-CHAT-TURN-AND-TURN-ENGINE-DROP-...` (turn-engine part), `RT-SM-NATIVEPEER-...` (CUT-AFTER-MOVE-3).
  - before E: `RT-SM-THE-LIVE-LOG-AND-WORKER-CONVERSATIONS-...`, `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-...` (characters part), `RT-SM-CLARIFY-...` (CUT-AFTER-MOVE-2); with no row: the `history_controls.py` cut.
  - before each of A, C, D, E: the blocks of `RT-END-THE-RPC-METHODS-ONLY-...` whose feature moves there ("a block whose feature has not moved yet goes in before that feature's landing"); the row does not say which block goes before which landing.
- Landing rows: Q162 waits only on the closed lower landing; Q163, Q164, Q165 wait only on the previous landing.
- Fix: add "lands after: <ids>" to each of the four landing rows (the lists above), and change Q162's `waits:` from the closed lower row to its four cut rows.

**ORDER-2** · the split rows: where they sit against the lower landing and A is stated in three different ways
- Task row Q161: only "7 split subtasks filed"; its plan segment still says "code cuts first (round 1), then 6 move landings, each file moved once".
- Split rows: store "READY · before A is cheapest"; realm-kit, realms, skills, install-and-update "READY" with no position; workspace-access "waits: the realm-kit split ... workspace_scope.py rides A"; health "waits: A ... after the outer landing's chat-views step has taken its files out of console".
- Landing row Q162: names none of them, not the `workspace_scope.py` rider it must carry, not the health move it gates.
- midsize-lower fit table: all 13 features are at their final homes after the lower and serve landings, so "every split here is its own move; no pending landing moves any of these files".
- Derived position: all seven are after the lower landing (closed). store before A; realm-kit then workspace-access, skills, install-and-update, realms at any time (realms after the two re-key cuts, ORDER-3); health after A and after the dead-seat row's health cut (CUT-AFTER-MOVE-1).
- Fix: one line on Q161 ("the 7 splits are own moves after the lower landing; only store is wanted before A; health is after A") and the rider line on Q162.

**ORDER-3** · `RT-END-REALMS-SPLITS-INTO-REALM-REKEY-REALM-REVERT-AND-REALM-PUBLISHING` (Q170) moves a file two cuts edit, and none of the three names the others
- Q170 moves `realms/rekey/` (with `realm_rekey_triggers.py`) to realm-rekey. `RT-SM-THE-REKEY-TICKER-...` deletes `realm_rekey_triggers.py:300-302`; `RT-SM-THE-WORK-ENGINE-...` repoints `:150-153`. The ticker row's reason "after ... the lower landing (its file moves there)" is also wrong: the sweep says the file "stays in place in LL".
- Fix: Q170 says "after `RT-SM-THE-REKEY-TICKER-GOES-ITS-EVENT-TRIGGERS-COVER-IT`", or the ticker row says "after the realms split, in realm-rekey".

**ORDER-4** · `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN` (Q147) cannot close on one side of landing C
- "supervision and lend sweep with `RT-SM-A-DISPATCH-...` before the chat core landing; the cross-install retry after it". The row is READY and spans the landing; "after it" does not say after the dispatch row or after C (the sweep's table says after C).
- Fix: split the cross-install retry into its own DEFERRED row waiting on landing C.

**ORDER-5** · `RT-SM-KEEP-WARM-REGISTERS-WITH-THE-IDLE-TURN-KEEPER` (Q153) waits on the wrong landing (harmless, later than needed)
- "waits: `RT-END-THE-TURN-PIPELINE-...` · DEFERRED: the keeper's home settles in the turn pipeline landing". The map puts `idle_turn_keeper.py` in final feature live-turn (fork-features.yaml:912), which Q163 moves in C ("chat-turn's records and live turn state").
- Fix: wait on landing C, or leave it and note it. See MAP-MISMATCH-1.

**ORDER-6** · `RT-PKG-THE-PROVIDERS-KEEP-THEIR-BINDINGS-ADMISSION-AND-WARNINGS-WITH-AN-OWNER` (Q1861) vs the llama read and landing A
- Its two remaining globals are in `providers/local_llama/binding.py` and `providers/model_admission.py`. `RT-END-THE-LOCAL-LLAMA-WRAPPER-...` reads exactly those files for cuts before A, and A moves them to local-llm. Q1861's wait (the serve scope) is closed and it names neither row.
- Fix: Q1861 says "after the llama read's cuts; before A or after A, one of the two".

**ORDER-7** · `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-...` (Q181) and `RT-SM-THE-DEAD-SEAT-STATE-...` (Q137) are both "before C" on the same store with a one-way note
- Q181: "check against the state-machine rows before cutting, the dead-seat row touches the same store". Q137 names nothing back; one of its seven guard sites (`persona_instance_identity.py:98`) is in the trio Q181 deletes.
- Fix: Q137 first, then Q181; say so on both.

**ORDER-8** · older rows whose stated wait is closed and whose files the plan now moves or cuts
- `RT-PKG-FORK-FILE-AND-CONFIG-READS-RIDE-UPSTREAMS-HELPERS` (Q1815): "waits: `RT-PKG-TWO-MODULES-...`" (closed, archive :326) and "waits for the target-map design" (accepted). What is left sits in agents and providers, which Q180, Q181, A and C edit and move.
- `RT-PKG-THE-FORKS-OLD-FORMAT-BRANCHES-GO-WITH-THEIR-FEATURES-MOVE` (Q45) and `RT-PKG-WHERE-THE-FORKS-OWN-CONFIG-KEYS-LIVE-IS-RULED-ONCE` (Q1823): see DUPLICATE-5 and -7.
- Fix: give each a wait on the plan row that moves or cuts its files.

**ORDER-9** · the RT-TT rows' position contradicts their wait
- "DEFERRED: trimmed in the landing that moves or splits these features" against "waits: `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR`": the first puts them inside the landings, the second after the whole task. Same fault as UNREACHABLE-2; one fix covers both.

**CUT-AFTER-MOVE-1** · `RT-END-OBSERVABILITY-HEALTH-MOVES-TO-CONSOLE` (Q174) vs `RT-SM-THE-DEAD-SEAT-STATE-GOES-...` (Q137)
- The sweep's A5 + V1 "Goes" list, which Q137 carries: "the run and incident arms of `observability/health.py` (~200 of 475) and `observability/incidents.py` (57)". Q174 moves both files to console (532 lines) after A. Q137 only says "the agents-side part lands before the chat core landing". Neither names the other, so about 260 dead lines can move to console first.
- Fix: Q174 adds "waits: `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS`" (the sweep says its vocabulary, observability and harness-cli parts "can be cut now").

**CUT-AFTER-MOVE-2** · `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` (Q138)
- "READY · files stay where they are; not in the lower features' or the serve move's files". C3 deletes `clarify_index.py` (442) and edits `clarify_tickets.py`; both are now in chat-questions, moved in E. L1+L2's two files are in long-tool-calls (ORPHAN-3).
- Fix: replace the segment with "C3 before the chats landing; L1 + L2 before the long-tool-calls split; K1 any time".

**CUT-AFTER-MOVE-3** · `RT-SM-NATIVEPEER-WHICH-NOTHING-CONSTRUCTS-IS-DELETED` (Q148)
- "READY · before the chats landing". midsize-upper (accepted): operator-turn receives "the native conversation peer from chats (`native_peer`, `process_evidence`, `process_index`, 551)" in D; the map has `native_peer.py` under final feature operator-turn (fork-features.yaml:753).
- The row is TAKEN and its lane is landing now, so the risk is small; the stated position is wrong.
- Fix: "before the turn pipeline landing".

**CUT-AFTER-MOVE-4** · `RT-SM-A-QUEUED-TURN-THAT-RAISES-SETTLES-ON-THE-FIRST-RAISE` (Q154)
- "READY · before the turn pipeline landing". Q161 RULED keeps `chat_root_send_runner.py` in dispatch-delivery "for the move"; the map has it there (fork-features.yaml:1076) and dispatch-delivery lands in C. Also TAKEN and landing now.
- Fix: "before the chat core landing".

**MOVES-TWICE-1** · `RT-END-REALM-KIT-SPLITS-OUT-REALM-GIT-AND-REALM-MEMBERSHIP` (Q169) moves 17 files a second time
- `git log -M --diff-filter=R` since 2026-12-19: `realms/sync/realm_sync/{git_authorization,git_binary,git_dulwich*,git_plumbing,git_port,git_redaction,guards,host_refusal,merge_theirs,path_diff}.py` and `realms/membership/realm_membership.py` were renamed into `agent_runtime/realm_kit/`. Q169 now moves the same files to realm-git and realm-membership. Q161's plan segment says "each file moved once".
- Already done on the first half; nothing to undo. Fix: Q161 says the lower splits are a second move for files the lower landing and the realm-kit lane already moved, so the "moved once" promise is stated for landings A to E only.

**MAP-MISMATCH-1** · where the docs and the map disagree on a file's landing (for the map helper)
- `idle_turn_keeper.py`: daemon sweep "the keeper is `turn-pipeline`, D"; map: live-turn (C).
- `chat_root_send_runner.py`: daemon sweep "the runner move[s] in D"; ruling and map: dispatch-delivery (C).
- `native_peer.py`: both sweeps "chat-actions, before E"; midsize-upper and map: operator-turn (D).
- `work_store/schedule_tool.py`: TARGET_MAP dead candidate; midsize-upper: work-schedules.

### The order (earliest first)

Derived from the stated waits plus the corrections above; checked by `order.py` against all 71 edges (0 violations). Rows inside one group may run side by side unless a note says otherwise. Work with no row is listed after.

**0. closed (waits on these are satisfied)**

1. `RT-END-THE-LOWER-FEATURES-STOP-REACHING-UP-AND-MOVE-TO-THEIR-FINAL-HOMES` (closed)
2. `RT-END-THE-SERVE-ENGINE-AND-THE-RPC-METHODS-ARE-THEIR-OWN-FEATURES` (closed)
3. `RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST` (closed)

**1. now, before the outer landing A**

4. `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS`
5. `RT-SM-THE-WORK-TICKS-RIDERS-GET-A-HOME-OR-GO-WITH-THE-TICK`
6. `RT-SM-THE-LOOP-DEFECTS-THE-DAEMON-SWEEP-SAW-ARE-SETTLED`
7. `RT-END-THE-LOCAL-LLAMA-WRAPPER-IS-READ-AGAINST-UPSTREAMS-SUPERVISOR-BEFORE-IT-MOVES`
8. `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING`
9. `RT-END-STORE-SPLITS-OUT-RUNTIME-CONFIG-AND-SECRET-FILES` — cheapest before A
10. `RT-PKG-THE-AGENTS-CUTS-WHOSE-HAND-IN-RUNS-UP-TO-THE-RPC-GET-ONE-CARRIER` — re-measure now; replicate cut rides A
11. `RT-PKG-THE-PROVIDERS-KEEP-THEIR-BINDINGS-ADMISSION-AND-WARNINGS-WITH-AN-OWNER` — or after A; say which

**1x. now, no landing moves their files (any order; listed where their own chains need them)**

12. `RT-SM-AN-ORPHANED-TURN-IS-READ-AS-INTERRUPTED-NOT-REPAIRED-BY-A-BOOT-SWEEP`
13. `RT-SM-THE-SERVE-PUSHES-NO-5-S-BUSY-OR-TURN-PROGRESS-BEAT`
14. `RT-SM-BRAIN-UPSTREAM-COUNTS-ARE-FETCHED-WHEN-THE-WORK-VIEW-OPENS`
15. `RT-SM-A-LENS-MONITORS-SCHEDULE-RIDES-THE-SERVE-SCHEDULER`
16. `RT-SM-A-LENS-RECEIPT-LEFT-FORGING-IS-SETTLED`
17. `RT-END-A-FEATURES-REFUSAL-CARRIES-ITS-WIRE-CODE-AND-THE-ERROR-TABLES-GO`
18. `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` — each block before its feature's landing
19. `RT-END-SERVE-AND-SERVE-PROCESS-DROP-WHAT-NO-PRODUCTION-PATH-REACHES`
20. `RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER`
21. `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-LEGACY-AND-UNREACHED-CODE`
22. `RT-END-REALM-KIT-SPLITS-OUT-REALM-GIT-AND-REALM-MEMBERSHIP`
23. `RT-END-WORKSPACES-SPLITS-OUT-WORKSPACE-ACCESS`
24. `RT-END-SKILLS-SPLITS-OUT-SKILL-REVIEW`
25. `RT-END-INSTALL-AND-UPDATE-SPLITS-INTO-COMMAND-START-HERMES-INSTALL-AND-HERMES-UPDATE`
26. `RT-SM-THE-REKEY-TICKER-GOES-ITS-EVENT-TRIGGERS-COVER-IT`
27. `RT-END-REALMS-SPLITS-INTO-REALM-REKEY-REALM-REVERT-AND-REALM-PUBLISHING` — after the two cuts in realm_rekey_triggers.py
28. `RT-PKG-THE-SERVE-RPC-REGISTRY-IS-OWNED-NOT-A-MODULE-DICT`

**2. landing A**

29. `RT-END-THE-OUTER-FEATURES-MOVE-TO-THEIR-FINAL-HOMES`
30. `RT-END-EACH-MOVED-FEATURE-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` — rides A, C, D, E

**3. after A, before the chat core landing C**

31. `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` — its observability arms before SP-HEALTH
32. `RT-END-OBSERVABILITY-HEALTH-MOVES-TO-CONSOLE`
33. `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR`
34. `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER`
35. `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN` — supervision loop and lend sweep; part 2 after C
36. `RT-SM-THE-FORK-DRAIN-STOPS-READING-THE-COMPLETION-QUEUE-UPSTREAMS-POLLER-ALREADY-DRAINS`
37. `RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` — only what SM-DISPATCH and SM-DRAIN leave
38. `RT-SM-A-QUEUED-TURN-THAT-RAISES-SETTLES-ON-THE-FIRST-RAISE` — row says before D; its file moves in C
39. `RT-SM-A-TURN-KEEPS-ONE-RECORD-OF-ITS-STATE` — T2, T3 here; T6, T8, T10 before D; S4 any time
40. `RT-END-CHAT-TURN-AND-TURN-ENGINE-DROP-RE-EXPORT-HUBS-AND-UNREACHED-CODE` — chat-turn part here; turn-engine part before D

**4. landing C**

41. `RT-END-THE-CHAT-CORE-MOVES-TO-ITS-FINAL-FEATURES`

**5. after C, before the turn pipeline landing D**

42. `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN` — same row, its cross-install retry
43. `RT-PKG-THE-SEAT-STORES-LAST-SEVENTEEN-VERBS-ARE-CALLED-AS-FUNCTIONS`
44. `RT-SM-NATIVEPEER-WHICH-NOTHING-CONSTRUCTS-IS-DELETED` — row says before E; its file moves in D
45. `RT-SM-A-DEAD-TURNS-STEERS-STAY-QUEUED-UNTIL-THE-TURN-IS-REVIVED` — needs plan; with T6
46. `RT-SM-THE-NATIVE-EXECUTION-RECORD-IS-READ-BEFORE-THE-TURN-PIPELINE-MOVES`

**6. landing D**

47. `RT-END-THE-TURN-PIPELINE-AND-AGENT-RUN-LEAVE-CHAT-TURN`

**7. after D, before the chats landing E**

48. `RT-SM-KEEP-WARM-REGISTERS-WITH-THE-IDLE-TURN-KEEPER`
49. `RT-SM-THE-SETTLE-PUSH-OUTBOX-IS-DECIDED-AGAINST-THE-EVENT-JOURNAL`
50. `RT-PKG-THE-FORKS-APPROVAL-HALF-IS-OWNED-BY-THE-SERVE`
51. `RT-SM-THE-LIVE-LOG-AND-WORKER-CONVERSATIONS-KEEP-NO-COPY-OF-THE-TRANSCRIPT` — C7 could go any time before E
52. `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` — row says files stay; clarify_index.py is in chat-questions (E)
53. `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-DEV-EQUIPMENT-AND-UNREACHED-CODE` — characters part; chat-tools part any time

**8. landing E**

54. `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES`

**9. after E**

55. `RT-TT-THE-REALM-AND-WORKSPACE-FEATURES-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS`
56. `RT-TT-THE-BASE-FEATURES-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS`
57. `RT-TT-THE-INSTALL-AND-CLI-FEATURES-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS`
58. `RT-TT-SKILLS-MCP-CONSOLE-MESSAGING-PHONE-SPEECH-AND-PEER-CALLS-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS`
59. `RT-TT-SERVE-PROCESS-AND-RPC-METHODS-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS`
60. `RT-PKG-EVERY-FORK-PROCESS-GLOBAL-HAS-AN-OWNER-AND-THE-CENSUS-IS-ENFORCED` — the ENFORCE flip is last

Work with no row, in the same order: the 12 dead candidates (before A); the 26 cut sites (each before its landing); `builds/control.py:68` (before C); the queued-send runner cut (after C); the T13 cut if the read says cut (before D); the `history_controls.py` cut (before E); G1 goal continuation (after D); the `build-identity` split (after the install-roots drop row); the `long-tool-calls` split (after L1 + L2).


# Appendix L. Plan check: rulings applied

Helper output, unedited. Headings below are the helper's own.

## P1c — CHECK 5: every owner ruling of 2026-12-20 is reflected in the rows that act on it

Tree read at `d87baca04e` (menu-hm, read-only). Q = runtime-queue.md, H = fork-hygiene-queue.md,
TM = docs/agent-runtime-harness/planned/end-state-target-map-2026-12-20.md, MU = midsize-upper-one-job-read-2026-12-20.md,
YAML = docs/agent-runtime-harness/reference/fork-features.yaml. Line numbers are of those files today.

### Step 1 — the rulings (28 distinct), and where each is recorded

| # | ruling (owner, 2026-12-20) | recorded in |
|---|---|---|
| 1 | No state machine or daemon around a turn: board work is daemonless and mostly stateless; mid-turn breakage is the agent loop's; a claim or schedule fire only starts a normal turn | Q:135 RULED; Q:136 RULED; `from:` of Q:145-155 ("adding another engine is redundant"); H:106. NOT in AGENTS.md / CLAUDE.md / runbook |
| 2 | A dead turn's steers are not dropped: kept queued until the turn is revived, by itself or by the user (DAEMONS q1) | Q:151 (inside the NEEDS PLAN segment) |
| 3 | A lost promoted tool call / MCP job does not wake its chat; reads lost when someone looks; its boot sweep goes (DAEMONS q2) | Q:138 RULED |
| 4 | Drop the 5 s busy push and the turn.progress beat if Eternia reads neither (q3) | Q:156 RULED |
| 5 | Brain upstream counts fetched on view, replacing the 2026-11-02 keep-the-ticker ruling (q4) | Q:157 RULED |
| 6 | A row claimed on another machine goes to the agent's home install through the existing remote dispatch; nothing polls boards (q5) | Q:146 RULED |
| 7 | The agent marks its own row with a row TOOL (works on phone); own claimed row only, through the board store's write path; the engine writes nothing back, keeps no run records, no tick; WRITE_BACKS and the work_report parse go; an unmarked row stays claimed until someone looks | Q:135 RULED, Q:136 RULED x2 |
| 8 | An agent claim names its machine (claimed for an agent on this machine + live turn = running) | Q:136 second RULED only |
| 9 | No legacy: code that repairs or reads an older install is deleted, not moved, no converter; names namespace_seed/, the agents reconcile trio, venv_integrity, the harness status poll cache | Q:161 first RULED; architecture of Q:175-183; CLAUDE.md:41 and runbook:29 carry only the older 2026-11-23 form |
| 10 | Consumer and security tests only; trimmed in the landing that moves or splits the feature (no separate test effort; delete, never rewrite; test lines fall); never repoint a test that goes; no test-only door names; new tests once at close-out | CLAUDE.md:50-62; runbook:110-112; Q:126 RULED; Q:166; Q:162-165 architecture |
| 11 | Small features are fine when the job is distinct, as long as each has its door module with door classes | Q:161 ("RULED (owner)" in the 7-splits segment); Q:168-174 architecture; YAML part comments. NOT in runbook |
| 12 | The 15k ceiling is dropped; the test is one job per feature | Q:161 first RULED. NOT in runbook |
| 13 | The size flag is 3.5k raw production lines (a feature over it gets a one-job read) | Q:161 second RULED. NOT in runbook, YAML or any gate |
| 14 | Five new features approved by name (subagents, shared-chats, long-tool-calls, build-identity, and local-models, which is then ruled two: `local-llm` and `local-inference`, both below providers, moved in the outer landing; the llama wrapper is read against upstream first) | Q:161 first + second RULED; Q:167; YAML:1330-1345 |
| 15 | MIDSIZE_UPPER splits approved ("Take all three"): session-recovery; builds (below chat-tools); dispatch-delivery; chat-heads, workspace-checkpoints; chat-wire, chat-questions; work-runs becomes row-turns, work-batches, work-schedules; chat-actions dissolves into chat-live-log, chat-settings, chat-mint, chat-goals, chat-lists; chat-views into chat-views, chat-verbs, chat-undo; turn-context keeps one job; carried by landings A, C, D, E | Q:161 third RULED only; YAML final-order comment :123-144 |
| 16 | The queued-send runner stays in dispatch-delivery for the move and is cut to turn-engine as its own row afterwards | Q:161 third RULED; YAML:1069-1071 |
| 17 | Seven lower splits filed ("only the seven that can actually be split"); the event log stays whole in store; health goes to console, not a feature of its own | Q:168-174 |
| 18 | Each file moves once, move-only commits, no re-export shims, no upstream edit, no RPC name or field change | architecture of Q:162-166, 168-174; runbook:65-67; AGENTS.md:113 |
| 19 | Prefer deleting a machine over moving its state elsewhere ("applies to every subtask"); "lines of code should drop it shouldn't just churn" | Q:135 RULED; Q:126 RULED |
| 20 | Serve-owned state, option B: live serve state, threads, handles, listener lists move into an object the serve builds; reset hooks/allowlist only for memos, start-up wiring, process facts | Q:185; Q:1892 RULED; Q:1899 |
| 21 | Upstream's own process globals are upstream's design; no upstream edits or PR drafts for now | Q:1899; Q:1867; H:15-17; H:836 |
| 22 | A split's parts keep their parent's order slot; a part leaving it is approved by name | Q:1895; runbook:99-105; YAML:57-63 |
| 23 | A fork function is at most 100 lines | Q:1896; 11-gate-directory.md:43 |
| 24 | Keep both the argv lane and the per-call CLI path | Q:1897; TM:175, :219 |
| 25 | The tangle cannot grow back, between features or inside one | Q:1881-1882; runbook:86-98 |
| 26 | Public-facing callers are their own feature; deferred while the owner focuses on the signed-in user | Q:190, Q:1870-1872 |
| 27 | Every final feature gets its description in the feature map | YAML:123 (done, f6a649633a) |
| 28 | TARGET_MAP with its review accepted; the lower design accepted | Q:161 design segment; Q:1876 |

The coordinator's ten-point summary matches the rows. Two things the summary leaves out that the rows carry: rulings 2-6
are five separate DAEMONS answers, and ruling 10 includes "new tests once, at the close-out" (CLAUDE.md:58).

### Step 2 — contradictions and rows not updated (26)

#### Worst first

**1. kind: RULING-NOT-APPLIED** — `RT-PKG-THE-RUNNING-WORK-THREADS-ARE-STARTED-AND-STOPPED-BY-AN-OWNER` (Q:1862) vs ruling 1
- Evidence: "The delivery drain, the cancel watch and the build sweep threads are each started and stopped by an owner"; its left-over plan builds "a `DeliveryDrain` owner built by the serve and passed on `TurnRequest`" and "one `DispatchSupervisor` built by the serve". The later rows delete all three: Q:145 "the drain thread, ~450 of completions.py, ~300 of accounting.py and start_delivery_drain go"; Q:139 "the serve-side restore sweep and cancel watch go with it"; Q:147 "native.py's 0.5 s turn supervision loop". Same in TM:189 ("the dispatch supervisor") and TM:197 ("delivery drain ... cancel_watch._thread") in the ServeScope owner table. It also `waits:` on `RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST`, closed DONE 6226a8dfa6.
- Fix: rewrite Q:1862 to wait on `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` and `RT-SM-THE-FORK-DRAIN-STOPS-READING-THE-COMPLETION-QUEUE-UPSTREAMS-POLLER-ALREADY-DRAINS` and cover only what survives them (the build sweep is already done at e27eef9249).

**2. kind: CUT-AFTER-MOVE / RULING-NOT-APPLIED** — `RT-SM-THE-SETTLE-PUSH-OUTBOX-IS-DECIDED-AGAINST-THE-EVENT-JOURNAL` (Q:143) vs rulings 1 and 19
- Evidence: the row was written from the state sweep, before the daemon ruling: "coordinator and sweep recommend keeping it until after the turn pipeline landing", "DEFERRED 2026-12-20: recommended kept until after the turn pipeline landing; then an owner decision". The daemon sweep rates it redundant (daemon-sweep:41 "settle pusher | 1 s | redundant, behind owner decision (T4)"; :103 "its own backoff"). TM:602 moves `chat_turn/engine/chat_turn_settles.py` (635) in the chat core landing, and settle_push.py / settles.py already moved with the serve. So about 1,100 lines are moved first and decided after.
- Fix: put the keep-or-replace question to the owner now, before `RT-END-THE-CHAT-CORE-MOVES-TO-ITS-FINAL-FEATURES`, and change the row's DEFERRED to that.

**3. kind: RULING-NOT-APPLIED / UNREACHABLE** — `RT-SM-A-DEAD-TURNS-STEERS-STAY-QUEUED-UNTIL-THE-TURN-IS-REVIVED` (Q:151) vs ruling 2
- Evidence: the `sweep N5` segment still says the opposite of the ruling: "a crash loses it like the rest of the turn ... behaviour changes on purpose: the operator sees an interrupted turn and types the steer again". The ruling sits inside the status segment: "NEEDS PLAN 2026-12-20: RULED ... the plan must say what revives it by itself without a fork boot sweep or engine". No row or lane owns that plan, and the row must "cut with T6 ... before the turn pipeline landing", while TM:725 moves `leftover_steer.py` (322) to turn-engine in that landing. daemon-sweep:219 also still says "is not sent again".
- Fix: replace the sweep segment with the ruled behaviour, name who writes the plan, and add this row to the waits of `RT-END-THE-TURN-PIPELINE-AND-AGENT-RUN-LEAVE-CHAT-TURN`.

**4. kind: UNREACHABLE (ruling 10 has no carrier for most features)** — `TASK-HERMES-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` and the five `RT-TT-*` rows (Q:126-131)
- Evidence: each RT-TT row is "DEFERRED 2026-12-20: trimmed in the landing that moves or splits these features, never as a pass of its own". Most features they list never move or split in any open row: office, board, project-files, flow-charts, workspace-admin (Q:127); prompt-observability, chat-media, upstream-doors, plugin-doors, public-access (Q:128); doctor, launcher-supervision (Q:129); mcp, console, messaging, phone, speech, peer-calls (Q:130). `RT-TT-SERVE-PROCESS-AND-RPC-METHODS-KEEP-ONLY-CONSUMER-AND-SECURITY-TESTS` says itself "moved by the serve landing 79035213cf before the trim rule", so its landing is already past. The rows' `do:` is still a standalone pass ("list every test file that exercises these features, sort each ...", "no production change"), and the task still says "lanes run beside the move landings in disjoint feature folders", against its own RULED "no separate test effort now". The feature lists use pre-split names (realms, store, install-and-update, workspaces, observability).
- Fix: in the task row, say which row trims a feature that never moves (the `RT-END-*-DROP-*` rows already trim serve, serve-process, lens, devices, install-roots, harness-cli, providers, vocabulary, work, agents, characters, chat-tools "in the same commit"; the rest need a named carrier or an owner word that they stay as they are), and delete the "lanes run beside" segment.

**5. kind: RULING-NOT-APPLIED** — the four move rows do not carry rulings 11, 14, 15: `RT-END-THE-OUTER-FEATURES-MOVE-TO-THEIR-FINAL-HOMES` (Q:162), `RT-END-THE-CHAT-CORE-MOVES-TO-ITS-FINAL-FEATURES` (Q:163), `RT-END-THE-TURN-PIPELINE-AND-AGENT-RUN-LEAVE-CHAT-TURN` (Q:164), `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES` (Q:165)
- Evidence: the approved splits live only in the task's RULED (Q:161: "carried by the move landings A, C, D and E so each file moves once"). The rows still read as TARGET_MAP alone: Q:162 title "work's course and runs, chat views" and `do:` "landing A of the reviewed plan (TARGET_MAP L1, L2, L3, L5, L6 as one landing)" (TM:241 L1 = "`course`, `work-runs` out"; no row-turns / work-batches / work-schedules, chat-verbs / chat-undo, local-llm / local-inference, shared-chats as its own feature); Q:163 `do:` names no dispatch-delivery or builds; Q:164 names no session-recovery; Q:165 title "chat history, chat actions and characters" and `do:` "landing E (TARGET_MAP L12 to L14)" (TM:252 L12 = "`chat-actions`", which is dissolved). Their architecture says "one job behind one door (production names only ...)" with no door module or door classes, which the split rows Q:168-174 do carry.
- Fix: add to each of the four rows the MU "Fit with the plan" line for its landing (MU:308-311), the local-llm / local-inference split in Q:162, and the door-classes clause.

#### The rest

**6. kind: ORDER / CUT-AFTER-MOVE** — the same four move rows `waits:` only on the previous landing, not on the cuts ruled to land first (rulings 9, 18, 19)
- Evidence: Q:136 "must land before the outer landing ... moves engine.py"; Q:146 "before the outer landing"; Q:180 "before `RT-END-THE-OUTER-...`"; Q:167 "any cut is filed as its own row before" the outer landing; Q:139, Q:145, Q:147, Q:137, Q:140 (T2, T3), Q:181, Q:182 "before the chat core landing"; Q:140 (T6, T8, T10), Q:141, Q:151, Q:154, Q:182 "before the turn pipeline landing"; Q:183 "characters' before" landing E. None is in the landing's `waits:` (Q:162 waits only the lower landing, closed DONE). TM's appendix moves the files those rows delete: TM:416 fold_discovered.py, TM:419 sort_existing.py, TM:470 persona_instance_identity.py, TM:469 persona_instance_graph_prune.py, TM:1132 cancel_watch.py, TM:1142-1144 accounting.py / completions.py / drain.py, TM:1152 supervision.py, TM:617 session_execution.py, TM:725 leftover_steer.py, TM:388 payload_contract.py (to characters/verbs/, while Q:183 says it "moves under scripts/": two moves if E runs first).
- Fix: list each before-row in the `waits:` of the landing it precedes.

**7. kind: RULING-NOT-APPLIED** — `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS` (Q:136, TAKEN) vs ruling 7
- Evidence: the `sweep W1` and `done when` segments are the replaced lean-engine design: "the send runner keeps the entry until the ending is on the row", "WRITE_BACKS stays", "repoint realms/rekey/realm_rekey_triggers.py:150-153"; done when "a crash never starts a run twice and never loses an ending, a repeating schedule still releases its row, the lane cap holds". The second RULED says "no tick and no write-back (WRITE_BACKS and the work_report parse go); a row the agent never marks stays claimed until someone looks". The title also still says the engine "reads the board row and the agent's chat". The done-when names no row tool and no machine on the claim.
- Fix: rewrite `done when` to the ruled end (row tool exists and writes only the caller's own claimed row; a claim names its machine; no run file, tick, WRITE_BACKS or work_report parse), since the lane works from this row.

**8. kind: RULING-NOT-APPLIED** — `RT-SM-THE-WORK-TICKS-RIDERS-GET-A-HOME-OR-GO-WITH-THE-TICK` (Q:146, TAKEN) vs rulings 1, 6
- Evidence: the read segment still says "at the cut decide whether a row claimed on another machine for an agent here starts a turn here (owner question 5 in DAEMONS)", now ruled. Rider 2 keeps a board poll on another clock: "after_tick -> batch/dispatcher.py tick, whose clock moves to the serve scheduler's 60 s tick", and rider 1 keeps "the parked-goal waker", against "nothing polls the boards". Done when "the three riders work from their new homes or are gone" leaves it open.
- Fix: say for each rider whether it goes (ruling 19 prefers go) and drop the "decide" clause.

**9. kind: RULING-NOT-APPLIED** — `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` (Q:137) vs ruling 9
- Evidence: it repoints "the seven retire / delete / park / repair guards (... repair.py:216 ... persona_instance_identity.py:98)" and is done when "retiring, deleting, parking or repairing an agent mid-turn is refused". Q:181 deletes those files as legacy: "the reconcile trio (about 912: persona_instance_identity, persona_instance_prune_rules and their caller; legacy by the 2026-12-20 ruling ...)" and "seat repair". Only Q:181 notes the overlap ("check against the state-machine rows before cutting").
- Fix: drop the two legacy guards from Q:137 and make it wait on `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR`.

**10. kind: CUT-AFTER-MOVE** — `RT-END-OBSERVABILITY-HEALTH-MOVES-TO-CONSOLE` (Q:174) vs ruling 19
- Evidence: it moves "health.py and incidents.py (532: Mission Control's health envelope, runs, incidents and events summed into interventions)". The state sweep's V1 cut (carried by Q:137, "sweeps A5 + V1") deletes about half of that: state-machine-sweep:139-140 "the run and incident arms of `observability/health.py` (~200 of 475) and `observability/incidents.py` (57)"; Q:135 "the run / incident counts in runtime.health are constants today". Neither row names the other, and Q:137 gives V1 no landing position.
- Fix: Q:174 waits on `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS` (its V1 part) and its line count is restated.

**11. kind: RULING-NOT-APPLIED** — `RT-SM-THE-LOOP-DEFECTS-THE-DAEMON-SWEEP-SAW-ARE-SETTLED` (Q:155, TAKEN) vs rulings 9, 19
- Evidence: defect 2 is in a file ruled legacy: "last_heartbeat_at has no writer (agents/identity/persona_instance_prune_rules.py:48 ...): delete the hold and the field, or name a writer"; defect 3 "otherwise join them". Both keep a non-delete option the rulings close.
- Fix: defect 2 becomes "goes with the reconcile trio (`RT-END-AGENTS-...`)"; drop "or name a writer".

**12. kind: RULING-NOT-APPLIED** — `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` (Q:138) vs ruling 3
- Evidence: done when "each of the three has one copy of its state, behaviour unchanged, tests green", while its RULED changes behaviour: "does not wake its chat ... the boot sweep of lost promoted calls goes".
- Fix: add the ruled change to `done when`.

**13. kind: ORPHAN-WORK (ruling 16 has no carrier)** — no row cuts the queued-send runner to turn-engine
- Evidence: Q:161 "is cut to turn-engine as its own row afterwards (one registration cut, chat_root_send_runner.py:52)"; MU:328-329 "file the cut as its own row". grep of Q and H finds chat_root_send_runner only in Q:136, 154, 161, 1862; no such row.
- Fix: file it, waiting on the landing that creates dispatch-delivery.

**14. kind: ORPHAN-WORK (ruling 14 has no carrier)** — the build-identity split
- Evidence: `RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-LEGACY-AND-UNREACHED-CODE` (Q:179) says "no landing moves them (build-identity's split is its own row)". build-identity appears only in Q:161 and Q:179; no row splits it. subagents, shared-chats and long-tool-calls are likewise named only in Q:161 (they ride landings whose rows do not name them, finding 5).
- Fix: file the build-identity split row, or name the landing that carries it in Q:179.

**15. kind: RULING-NOT-APPLIED** — `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` (Q:161) vs rulings 12, 14
- Evidence: design segment "simulated on today's code to ... every feature under 15k"; "7 deferred: `RT-END-THE-LOWER-FEATURES-STOP-REACHING-UP-AND-MOVE-TO-THEIR-FINAL-HOMES`, ..." (closed DONE 16fe1e0264) and "TARGET_MAP_LOWER ... owner answer pending" (Q:1876 says accepted); the first RULED still approves "local-models" and "a size flag whose line the owner is still choosing", both replaced by the second RULED in the same row.
- Fix: strike "every feature under 15k", the pending/deferred words, and mark the first RULED's two replaced clauses.

**16. kind: RULING-NOT-APPLIED** — state-machine rows soften ruling 18's "no RPC name or field change"
- Evidence: architecture of Q:145-155: "no RPC name or field change unless the row says so". Rows that do change what a client reads: Q:145 "harness status --json loses the drain's bounce counters"; Q:149 "the run then also shows in runtime.schedule.list, an Eternia-visible addition"; Q:139 "runtime.work.cancel's cancel_requested can no longer occur"; Q:156 removes two pushed frames (ruled); Q:150 keeps a dead key "orphaned_turns_repaired ... keep the key at 0".
- Fix: owner word on whether these three unruled wire changes (Q:145, Q:149, Q:139) are allowed, recorded on each row.

**17. kind: ORDER** — `RT-SM-NATIVEPEER-WHICH-NOTHING-CONSTRUCTS-IS-DELETED` (Q:148, TAKEN)
- Evidence: "before the chats landing", but MU:310 moves "the native peer files" into operator-turn in landing D, one landing earlier; YAML:753 lists native_peer.py under `chats.operator-turn`.
- Fix: change to "before the turn pipeline landing" (moot once the taken lane lands it).

**18. kind: RULING-NOT-APPLIED** — `RT-PKG-THE-PROVIDERS-KEEP-THEIR-BINDINGS-ADMISSION-AND-WARNINGS-WITH-AN-OWNER` (Q:1861) vs ruling 14
- Evidence: "architecture: providers feature behind its door"; the two left globals are `local_llama/binding.py` and `model_admission.py`, both in final feature local-llm (YAML:1338-1340), moved in the outer landing and read for cuts first (Q:167). It waits on a row closed DONE. Same stale wait: `RT-PKG-THE-SERVE-RPC-REGISTRY-IS-OWNED-NOT-A-MODULE-DICT` (Q:1863), `RT-PKG-EVERY-FORK-PROCESS-GLOBAL-HAS-AN-OWNER-AND-THE-CENSUS-IS-ENFORCED` (Q:1892); and `RT-PKG-THE-AGENTS-CUTS-WHOSE-HAND-IN-RUNS-UP-TO-THE-RPC-GET-ONE-CARRIER` (Q:1908) waits on the DONE lower landing with its "re-measure each held cut after that landing" not done.
- Fix: re-point the waits; name local-llm as the owner feature in Q:1861.

**19. kind: RULING-NOT-APPLIED** — `RT-SM-THE-NATIVE-EXECUTION-RECORD-IS-READ-BEFORE-THE-TURN-PIPELINE-MOVES` (Q:141) vs ruling 15
- Evidence: "session_execution.py and its recovery files (~600 lines)" are the body of the approved feature session-recovery (YAML:961-972 lists contracts_recovery, execution_result, inflight_recovery, recovery_history*, session_execution). The row predates the approval and does not say that a "cut" verdict removes most of a feature approved by name.
- Fix: add that the read's verdict decides whether session-recovery exists, and make landing D wait on it (finding 6).

**20. kind: MAP-MISMATCH** — YAML vs ruling 11
- Evidence: all 56 unmoved final features carry "with its door classes" in their comment (checked by script), but the legend (YAML:21-23) still defines a door as "the folder's facade, `<home>__init__.py`: its docstring names each module's job and `__all__` is the surface", and the 34 final features already at top level (realm-families, realm-sync, serve-process, rpc-methods, lens, devices and the rest) have a `door:` path with no door-classes note.
- Fix: state the door-classes rule once in the legend so it covers all 90.

**21. kind: MAP-MISMATCH** — YAML final features whose contents later rulings mostly delete
- Evidence: `dispatch-delivery` (YAML:1797-1806: accounting.py, completions.py, drain.py, forge.py, delivery_feed.py, plus chat_root_send_runner.py at :1076) is 2.5k in MU:316; Q:145 deletes the drain thread, ~450 of completions.py and ~300 of accounting.py, and ruling 16 takes the 438-line runner away. `row-turns` (YAML:1849-1854) is goal_turns.py and persona_turn.py only, the executor whose on_settle, wake_parked and write-back the work-engine ruling removes. `install-roots.namespaces` (YAML:310-322) "seeds them" and lists namespace_seed/, ruled legacy.
- Fix: after the work-engine and drain cuts land, re-read these two features against "names one specific job"; no row asks for that today.

**22. kind: RULING-NOT-APPLIED (docs; a RULED row wins, but the move rows cite these docs as their `do:`)**
- TM:241, :252 and :71, :86: `work-runs` and `chat-actions` as final features (ruling 15). big-features:56-66, :469: `local-models` as one feature (ruling 14).
- TM:310-313 owner question 2: "Recommendation: A for the moves; trim to doors per feature later", with 2,096 test import lines to repoint (TM:289); lower map :245 "the ruled test rule: tests may import inner modules" and 2,469 test import lines. Against ruling 10 (trim in the move, never repoint a test that goes).
- target-map-review:38 rejects two merges because they "cross the 15k ceiling" (turn-context+turn-engine, dispatch-records+chat-turn); lower-review:131 "agents ends at 14,007 of 15,000 lines". The ceiling is dropped (ruling 12); the merge verdicts were not re-read under the one-job test.
- TM:1116 venv_integrity.py "stays", TM:833 native_peer.py "stays", TM:1324 engine.py "writes the ending back (W3) ... stays", TM:471 persona_instance_prune_rules.py "stays": all ruled deleted.
- Fix: one dated note at the top of TM, its review and the lower map listing the later rulings that override them (MU is the only doc the task row names as an addendum).

**23. kind: RULING-NOT-APPLIED (standing rules)** — rulings 1, 7, 8, 11, 12, 13, 19 are recorded only in queue rows
- Evidence: grep of AGENTS.md, CLAUDE.md and fork-extraction-runbook.md finds no "daemon", "state machine", "3.5k", "door class" or row-tool text; the only 2026-12-20 rules there are tests (CLAUDE.md:50, runbook:110), no tangle (runbook:86), parts keep the slot (runbook:99) and 100 lines (gate directory:43). Queue rows are archived when closed, so these rules leave the active files with their rows.
- Fix: one runbook paragraph each for "no daemon or state machine around a turn" and "one job per feature, 3.5k flag, door classes".

**24. kind: RULING-NOT-APPLIED** — `RT-END-EACH-MOVED-FEATURE-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` (Q:166)
- Evidence: "waits: `RT-END-THE-OUTER-FEATURES-...`", "rides each move landing from the outer landing on": it covers landings A, C, D, E only. The serve landing is already past (finding 4) and the cut rows (Q:136-157) say only "tests green" or "with a test and its killing mutation", adding tests per cut where CLAUDE.md:58 says a feature's tests are written once at its close-out.
- Fix: say in the state-machine task row whether a cut's killing-mutation test counts as the close-out test.

**25. kind: RULING-NOT-APPLIED** — `RT-SM-A-TURN-KEEPS-ONE-RECORD-OF-ITS-STATE` (Q:140) vs ruling 2
- Evidence: T6 cuts "steer active.json execution state"; Q:151 says the dead-steer requeue reads "the send_args copy kept in active.json", and ruling 2 keeps those steers queued. Q:140 does not mention the dependency; only Q:151 says "cut with T6".
- Fix: T6 in Q:140 waits on Q:151's plan.

**26. kind: RULING-NOT-APPLIED** — `RT-SM-THE-REKEY-TICKER-GOES-ITS-EVENT-TRIGGERS-COVER-IT` (Q:152) vs ruling 17
- Evidence: "DEFERRED: after `RT-END-THE-LOWER-FEATURES-...` lands (its file moves there)". The lower landing is DONE and the file did not move (lower map :418 "stays"); it now moves in `RT-END-REALMS-SPLITS-INTO-REALM-REKEY-REALM-REVERT-AND-REALM-PUBLISHING` (Q:170, realms/rekey/), which does not name the ticker cut. Q:136 also still says "repoint realms/rekey/realm_rekey_triggers.py:150-153 after the lower features' landing".
- Fix: order Q:152 against Q:170 (cut first, or name the file's new path).

### Rulings with no carrier at all

- Ruling 16 (the queued-send runner cut row): finding 13.
- Ruling 14, build-identity's split: finding 14.
- Ruling 10 for the features that never move or split, and for serve-process / rpc-methods already moved: finding 4.
- Ruling 2, the plan for what revives a dead turn by itself: NEEDS PLAN with no owner, finding 3.
- Rulings 1, 7, 8, 11, 12, 13, 19 as standing rules: finding 23 (rows carry them, no rule file does).
- Ruling 13's consequence "a feature over it gets a one-job read; 39 of the 58 final features are over it": reads exist for the big features, the lower and the upper midsize ones; no row says which of the 39 are still unread.

### Checked and found clean

- `local-models` as one feature: absent from Q, H and YAML (the `local-models.server` strings in fork_feature_map/providers.md are Eternia capability ids, not Hermes features).
- Re-export shims, legacy converters, migrations: no open plan row asks for one; every RT-END and RT-SM architecture line refuses them.
- "repoint the tests": only Q:166 uses the word, to forbid it.
- No upstream edit: every plan row carries it; H:15-17 hold their upstream PRs under ruling 21.
- The seven lower split rows (Q:168-174): each carries door classes, parts in the parent's slot, tests cut in the same landing, lines fall.
- The nine drop rows (Q:175-183): each carries "legacy ... deleted with no converter"; namespace_seed (Q:179), venv_integrity (Q:180), the reconcile trio (Q:181) and the status poll cache (Q:177) each have a row.
- Rulings 3, 4, 5, 6: their rows (Q:138, 156, 157, 146) carry the RULED segment; 4 and 5 are fully consistent.
- Claim names its machine: carried by Q:136 (taken); no other open plan row defines a claim differently.
- Files already moved twice: none found (git_remote_adopt.py and git_line_endings.py are still under workspaces/slots/; payload_contract.py and toolset_scan.py still in the production tree).
- YAML: no chat-actions or work-runs final feature (only as slot names in comments); builds sits below chat-tools; local-llm and local-inference below providers; all MU names present.
- Rulings 22-25 and 27: carried by Q:1895-1897, Q:1881-1882 and YAML; nothing in the plan rows contradicts them.


# Appendix M. The work engine's remaining consumers, read on slice 1

Helper output, unedited.

## 9. Consumers of the work engine's run tracking: facts for delete-or-keep

Read-only. Fork code read at a checkout of slice 1 (`origin/lane/w1220zh-hmdaemoncuts-s1` a0ae6cea64) (after slice 1); upstream, docs and
queue at a hermes-agent checkout. Paths below are relative to `agent_runtime/` in the s1tree unless
they start with an upstream directory (`gateway/`, `tui_gateway/`, `hermes_cli/`, `approval/`, `cron/`). Line counts
are `wc -l` of the s1tree files. "Read" means I read the lines; "est." marks a count that depends on how the
replacement is written.

### The surface being consumed

`work/boards/work_store/executor.py` (162): `Run`, `RunStatus`, `StopReason`, `RowEnding`, `Outcome`, `Assignment`,
`GoalMode`, `ExecutorKind`, the `Executor` protocol (`can_start`, `start`, `status`, `stop`, `on_settle`),
`OPERATOR_STOP_REASON`, `CAUSE_OUT_OF_TIME`, `WORKSPACE_ORIGIN_KEY`, `REFUSALS` (unused outside the file).

`work/boards/work_store/persona_turn.py` (559): `PersonaTurnExecutor` with `start_from` (:279), `queue_prompt` (:332),
`queue_inbound` (:343), `status` (:368), `stop` (:380), `on_settle` (:392), `register_origin_listener` (:399),
`settled` (:413, the queued-send runner's settle hook), `direct_settled` (:462), `wake_parked` (:474), `current_root`
(:244); module functions `parse_work_report` (:89), `render_brief` (:111), `outcome_of` (:505), `origin_kind` (:149).

Two facts that frame everything below:

1. **After slice 1 the only `on_settle` listener is the batch.** `PersonaTurnExecutor._callbacks` is filled only by
   `BatchLaneExecutor.__init__` (`batch/lane_executor.py:131`), whose `_inner_settled` drops every run whose request
   id does not start `BATCH-` (`:226`). `_report` (`persona_turn.py:491-502`) returns at once when there is no
   callback (a phone). So every `Outcome` / `RowEnding` built for a non-batch run is read by nobody.
2. **A claimed row's turn already reports to nobody** (`persona_turn.py:449-453`): the agent marks its row with
   `work_row` (`work/boards/row_tool.py`). The row tool accepts only a row claimed as
   `persona:<id> on <machine>` (`row_tool.py:132`, `:140-142`). A batch claims as `persona:<id>` with no machine
   (`batch/dispatcher.py:318`, `work_store/models.py:74-75`), so today the row tool refuses a batch lane's rows
   `not_claimant`. The ruling "a claim names its machine" is not yet true of the batch's claims.

---

### (a) The batch lanes — `work/boards/batch/`

#### 1. What it does today

Sixteen files, 3,139 lines: dispatcher 603, manifest 411, planner 403, machine 383, lane_executor 277, lane_git 272,
gate 173, requests 109, board_source 109, review 104, serve_wiring 84, lander 72, usage 49, `__init__` 47,
row_endings 26, idle_box 17.

Plain words: the operator plans the workspace's READY rows into lanes (one per domain), starts the plan, and the
dispatcher then claims each lane's rows, cuts a git worktree per lane, starts one agent turn per lane in that
worktree, waits for each turn to settle, parses the reply's `work_report` block, writes each row's ending to the
board, records the lane in a manifest note, starts the next lane when the budget frees, and marks the batch ready
to land. `land` cuts a landing worktree, merges the lane branches, starts a landing turn, and on its settle runs
the code gate on a thread. `approve` pushes.

Executor surface used (every symbol, every site):

| Symbol | Where |
|---|---|
| `Executor` (type) | `dispatcher.py:50`, `:152`; `serve_wiring.py:8`, `:63` |
| `Assignment` | `dispatcher.py:366-368` (built per lane); `lane_executor.py:74`, `:135`, `:138` |
| `executor.can_start` / `start` | `dispatcher.py:375`, `:379`; `lane_executor.py:135-152` (wraps `inner.start_from`, `:151`) |
| `Run` (`run_id`, `request_id`, `worktrees`) | `dispatcher.py:384-386` (written to the RUNNING line), `:390-402`; `lane_executor.py:152`, `:222-277` |
| `executor.status` → `RunStatus` | `dispatcher.py:254` (per lane, on every `status` call), `:257`; `_RUN_EXECUTION` `:85`; `lane_executor.py:154-155`; `review.py:8`, `:26` |
| `executor.stop`, `StopReason.OPERATOR` | `dispatcher.py:482`; `lane_executor.py:157-158` |
| `executor.on_settle` | `serve_wiring.py:83` (dispatcher hears the lane executor); `lane_executor.py:131` (lane executor hears the persona executor), `:160-162` |
| `Outcome` (`verdict`, `per_row`, `commits`, `gates`, `report`, `tool_calls`, `completion_commit`) | `dispatcher.py:390`, `:408-448`; `lane_executor.py:222-277` |
| `RowEnding`, `Verdict`, `OPERATOR_STOP_REASON` | `dispatcher.py:414-417`, `:492`; `row_endings.py:8-26` (`CAUSE_OUT_OF_TIME` too) |
| `outcome_of` / `parse_work_report` (indirect) | `persona_turn.py:456` builds the lane's `Outcome` from the reply; `REPORT_CLOSING` asked for in the brief at `dispatcher.py:306-312`, `lane_executor.py:38`, `:104-105` |
| `ExecutorKind.BATCH_LANE` | `lane_executor.py:111` (a receipt label only) |

Lines that exist only to track or react to a run (read; ranges):

| File | Ranges | Lines |
|---|---|---|
| `dispatcher.py` | imports 49-51 (3); `_REPORTED`/`_SETTLED`/`_RUN_EXECUTION` 81-85 (5); `_held_rows` 88-96 (9); `row_execution` 99-119 (21); the run/turn join and status polling inside `status` 233-238, 245-263, 269-270 (27); `advance` 335-364 (30); the RUNNING line's `run_id` 384-388 (5); `settled`, `_lane_settled`, `_landing_settled` 390-448 (59); `stop`, `_stop_lane` 452-500 (49); `tick` 551-562 (12) | 220 |
| `lane_executor.py` | import 37 (1); callbacks and `inner.on_settle` 129-131 (3); `status`/`stop`/`on_settle` 154-162 (9); the settle section 214-277 (64: commits read, gate thread, deliver) | 77 |
| `machine.py` | `LaneState`/`LaneEvent` 83-95 (13); `LANE_MOVES` 113-120 (8); `_SETTLED` 123 (1); `LaneRecord` run fields and `at` 190-209 (14); wire run fields 221-226 (6); `startable` 272-300 (29); `_has_work`/`ready_to_land`/`nothing_to_land` 303-316 (14); `lane_refusal` 369-376 (8) | 93 |
| `manifest.py` | lane-line field decoders 175-180 (6); the lane-line fold 224-235 (12); `STOP_REQUESTED` and the held-rows arm 70, 263-265 (4); doc lines 14-16 (3) | 25 |
| `row_endings.py` | whole file | 26 |
| `board_source.py` | `block`, `done` 94-104 (the dispatcher's row write-backs) | 11 |
| `review.py` | `RunStatus` 8, 26-27; `executions` 36, 40-41 | 6 |
| `serve_wiring.py` | 83 | 1 |
| `idle_box.py` | whole file: a wait condition only a tick can re-ask | 17 |
| **Total** | 220 + 77 + 93 + 25 + 26 + 11 + 6 + 1 + 17 | **476** |

#### 2. Who needs its result

| Effect | Reader | User-visible |
|---|---|---|
| Row endings on the board (DONE, DECISION, DEFERRED, NEEDS_PLAN) via `ROW_ENDINGS` | the board note itself; `runtime.work.*` reads | yes |
| Manifest lane lines (`CLAIMED`, `RUNNING {run_id, worktrees}`, `REPORTED`/`STOPPED {verdict, tool_calls, commits, done_rows, errors}`) | `runtime.batch.status` → `batches[].lanes[]` and `.landing`: `state`, `run_id`, `verdict`, `tool_calls`, `commits`, `done_rows`, `worktrees`, `claimed_at`, `running_at`, `settled_at`, `stop_requested` (`machine.py:219-230`) | yes (Eternia reads `state`, `run_id`, `tool_calls`, `commits` count, `stop_requested`, `worktrees`: `EterniaLauncher/packages/agents/eternia_hermes_adapter/lib/src/rpc/mission_batch_rpc.dart:219-237`) |
| Polled execution per lane | `runtime.batch.status` → lane `execution`, `session_id`, `turn_work_id`; batch `row_executions{slot/id: {execution, batch_id, lane_id, lane_state, batch_state, live}}` (`dispatcher.py:245-270`) | yes (`mission_batch_rpc.dart:220-223`, `:370-380`, `:491`) |
| `READY_TO_LAND` / `ABORTED nothing to land` batch lines | `runtime.batch.status` → `state`, `offers.land` | yes |
| Landing gate receipts, `AWAITING_APPROVAL` | `runtime.batch.status` → `gate`, `gate_receipts`, `offers.approve`; `approve` refuses `gate_not_green` | yes |
| `approve` push | a git landing on the default branch (`lander.GitLander.push`) | yes |
| `stop` of a lane / abort | row released DEFERRED; `stop_requested`; `pending_stops`, `review_id`, `offers.release` (`review.py`) | yes |
| Lane usage | `runtime.batch.status` → lane `usage`, priced from the turn record (`usage.py`) | yes |
| Receipts `batch.*`, `work.exec_*` | observability log | no |

One dead field: `tool_calls` is always null. `outcome_of` (`persona_turn.py:526`) and `_bound_settled` (`:444`)
never set `Outcome.tool_calls`, so the manifest line and the wire carry `null`.

#### 3. What already gives the same thing without run tracking

- **The row ending: the agent's row tool.** `row_tool.mark_own_row` does `done` / `release` / `set_status`
  through `store.done|release|set_status`, the same writer `BoardSource` uses. It needs the lane's claim written
  as `engine.claimant(...)` (`work_store/engine.py:146-149`) and the lane brief's closing switched from
  `REPORT_CLOSING` to `ROW_TOOL_CLOSING` (`persona_turn.py:70-86`). Then `parse_work_report`, `outcome_of`,
  `ROW_ENDINGS`, `_lane_settled` have no output anyone needs.
- **Whether a lane's turn is waiting / running / over: the chat's send queue and the turn journal.** A lane's cmid
  is deterministic: `work-<batch_id>:<lane_id>` (`goal_turns.first_cmid`, `dispatcher.py:367`). The fork reads:
  `chat_root_send_queue.find(root, cmid)` (queued or running), `chat_root_send_queue.entries_from(<origin key>)`
  (the lane's origin already carries `batch_lane`, `lane_executor.py:151`),
  `mission_chat_turn_record(session_id=root, client_message_id=cmid)`
  (`chat_turn/engine/mission_chat_turns/reads.py:49`: terminal state, turn id), and
  `engine.live_runs()` (`work_store/engine.py:95`) which already does exactly this for a claimed row and feeds
  `run_targets.current_runs` (`work/boards/run_targets.py:16-54`). `PersonaTurnExecutor.status` (`:368-378`) is
  itself only these reads behind an enum.
- **The lane's commits: git.** `LaneGit.commits(site)` (`lane_git.py`, called at `lane_executor.py:220`) reads
  `base..branch`. It can be read when `status` is asked; nothing needs it copied into the manifest at settle.
- **Whether every lane is over and one has work (`ready_to_land`): a fold on read** of the rows (none still claimed
  by the lane's agent), the queue (no entry for the lane) and git (a commit on a lane branch). `land` already
  refuses through `batch_refusal`; it can ask the same fold.
- **Stopping a running lane: the chat's own Stop.** `runtime.batch.status` already hands Eternia `turn_work_id`
  for the lane's turn; the turn's Stop exists. `executor.stop` only removes a queued entry
  (`send_queue.remove`) or says "the turn ends on its own" (`persona_turn.py:380-390`).
- **The lane cap: the engine.** `WorkEngine.refusal` (`engine.py:151-159`) answers `cap_reached` before a claim is
  written, counting `live_runs()`. Batch lanes are outside that count today because their origin carries no
  `WORKSPACE_ORIGIN_KEY` (`engine.py:97-98`).
- **Upstream** has its own answers to "run N tasks": `tools/delegate_task_tool.py` (parallel children, results
  returned to the parent turn) and the kanban dispatcher (`hermes_cli/kanban_db_dispatch.py:1808` `dispatch_once`,
  `hermes_cli/kanban_db.py:2120` `claim_task`, `:2589` `complete_task`, where the worker completes its own task).
  Neither does the fork's lane worktrees, gate or approve-push; the kanban's "worker marks its own task" is the
  same shape as the row tool.

#### 4. Verdict per piece

| Piece | Verdict |
|---|---|
| `row_endings.py`, `_lane_settled`, `BoardSource.block`/`done`, `parse_work_report`, `outcome_of`, `REPORT_CLOSING` | GOES, READ REPLACES IT: the agent's row tool writes the ending; the board row is the lane's result. Needs the batch claim to name its machine. |
| `executor.status` polling, `_RUN_EXECUTION`, `row_execution`, `_held_rows`, the RUNNING line's `run_id` | GOES, READ REPLACES IT: `send_queue.find` / `entries_from` and `mission_chat_turn_record` by the deterministic cmid, the way `engine.live_runs` does. |
| `executor.on_settle` chain (`serve_wiring.py:83`, `lane_executor.py:129-131`, `:160-162`, `:222-240`, `:272-277`), `dispatcher.settled` | GOES OUTRIGHT once nothing reacts to a settle. |
| Lane commits copied at settle (`lane_executor.py:216-233`, manifest `commits`, `done_rows`) | GOES, READ REPLACES IT: `LaneGit.commits(site)` at status time. |
| `LaneState` RUNNING/REPORTED/STOPPED, `LANE_MOVES`, lane lines in the manifest, `stop_requested`, `lane_refusal` | GOES, READ REPLACES IT (derived on read as above). The state sweep judged this "needed" (W4) because it is one append-only note; under the owner's remark it is still a second record of what the row, the chat and git say. |
| `stop` of a lane and `_stop_lane`, `executor.stop`, `StopReason` | GOES: a running lane is stopped by its turn's Stop; a lane not begun is a claim the operator releases. A batch abort stays as one operator write (release the claims still held, append ABORTED): est. 15 lines. |
| `advance`'s start loop, `startable`, `tick`, `idle_box` | GOES OUTRIGHT as a waiter. What a user loses: lanes beyond the cap, lanes sequenced `after` another (`planner.py:9`, `:346`: a lane naming a file an earlier lane names) and quiet-box lanes no longer start by themselves when room appears. Replacement without a loop: `start` is already a replay ("a second start of a batch whose manifest exists finishes what is left", `dispatcher.py:11-12`), so the operator presses Start again, or the claim is refused `cap_reached` like any claim. This is the one real behaviour change in (a): an owner question. |
| The landing gate thread (`lane_executor.py:234-239`, `:254-270`) and `_landing_settled` | The gate MUST STAY (owner ruling 2026-10-18, RT-BATCH-GATE-RECEIPT: a code-run receipt, not the agent's word, decides `approve`). Running it from a settle callback does not have to stay: it can run inside `approve` (already a deferred RPC, `rpc_methods/batch.py:45`), or as its own operator verb, or as a tool the landing agent calls. 17 lines of gate body relocate; est. 12 lines of "receipts → batch line" stay with them. Owner question: where the gate runs. |
| `planner.py`, `lane_git.py`, `gate.py`, `lander.py`, `requests.py`, `usage.py`, batch states and offers in `machine.py`, batch lines in `manifest.py`, `plan`/`start`/`land`/`approve` in `dispatcher.py`, worktree cut, landing merge and brief in `lane_executor.py` | MUST STAY: none of it tracks a run. It is the plan, the git sites, the gate and the push, each done at an operator call. |
| `review.py` (review_id, release of an abandoned wave) | 6 lines use `RunStatus` and go. The rest (98) exists to retire a wave the supervisor left half-done; with no lane state the conditions collapse to "are these rows still claimed". Wire-bound (`review_id`, `scope`, `disposition`, `offers.release`), so an owner question, not counted. |

**Is the batch feature itself a supervisor around turns?** Yes, in three places and only three: it reacts to each
lane's settle (to write rows, copy commits, run the gate, advance the state), it polls each lane's status on every
read, and it holds lanes back and starts them later on a clock (`tick`, which after slice 1 rides the scheduler's
60 s ticker: `serve_process/queued_turns.py:226-228`). Everything else in the package runs at an operator call.

**Could a batch be N claims started with the row tool?** The facts say yes, with three small changes and two
owner questions. Changes: (1) claim each lane's rows as `engine.claimant(instance)`; (2) start the lane's turn
through the engine's start with the lane's worktree as `workdir` and the lane brief as `message` (both already
parameters of `PersonaTurnExecutor.start_from`, `persona_turn.py:279-280`; `WorkEngine.start` does not pass them
yet) and with `WORKSPACE_ORIGIN_KEY` so `live_runs()` and the cap see it; (3) close the brief with
`ROW_TOOL_CLOSING`. Then review is the operator reading the rows and the lane branch, and landing is the existing
`land` + gate + `approve`. Questions: what starts a lane that was over the cap or sequenced `after` another, and
where the gate runs.

#### 5. Lines that go

Tracking lines today 476. Kept in a smaller form: batch abort est. 15, ready-to-land fold est. 8 (dispatcher) and
est. 8 (machine), gate body 17, gate-to-batch-line est. 12. Net: 476 − 60 = **about 415 of 3,139** (dispatcher
≈ 185, lane_executor ≈ 60, machine ≈ 85, manifest 25, row_endings 26, board_source 11, review 6, serve_wiring 1,
idle_box 17). About 98 more if `review.py` goes with its wire.

Executor surface left unused once the batch stops using it: `Executor.status`, `.stop`, `.on_settle`; `RunStatus`,
`StopReason`, `Outcome`, `RowEnding`, `OPERATOR_STOP_REASON`, `CAUSE_OUT_OF_TIME`, `ExecutorKind`; in
`persona_turn.py` `status` (:368-378), `stop` (:380-390), `on_settle` (:392-397), `_work_settled` (:449-456),
`_report` (:491-502), `outcome_of` (:505-526), `parse_work_report` and its constants (:63-67, :76-104). `RowEnding`,
`RunStatus` and the two reason constants are then held only by `goal_turns.py` (see (e)).

#### 6. Wire changes (owner questions)

`runtime.batch.status`, per lane and landing: `run_id`, `execution`, `session_id`, `turn_work_id`, `state`
(RUNNING / REPORTED / STOPPED), `verdict`, `tool_calls` (always null today), `commits`, `done_rows`, `running_at`,
`settled_at`, `stop_requested`, `offers.stop`. Per batch: `row_executions`, `pending_stops`, `review_id` (its
fingerprint includes the polled executions, `review.py:57`), `offers.release`. `runtime.batch.stop` with `lane`.
Each of `execution`, `session_id`, `turn_work_id`, `state`, `commits` can keep its name and be computed on read;
`verdict`, `tool_calls`, `done_rows`, `stop_requested`, `pending_stops` have no source once nothing records a
settle. Eternia reads `run_id`, `execution`, `session_id`, `turn_work_id`, `state`, `tool_calls`, `commits`,
`stop_requested`, `offers.stop`, `row_executions.*`, `review_id`, `disposition`, `scope`
(`mission_batch_rpc.dart:205-237`, `:370-380`, `:472-495`).

---

### (b) The messaging bridge — `messaging/platforms/bridge.py`

#### 1. What it does today

225 lines. A platform message from an allowed operator, in a chat bound to an agent, is queued as one turn on
that agent's chat root; when the turn settles, the reply is sent back to the platform chat.

Executor surface: import `ORIGIN_KIND_KEY`, `OriginKind`, `PersonaTurnExecutor`, `instance_runs_here` (:31);
`OriginKind.MESSAGING` (:55, :153-154); `instance_runs_here` (:68); `register_origin_listener(OriginKind.MESSAGING,
self.settled)` (:99); `unregister_origin_listener` (:106); `queue_inbound(...)` (:158-160) returning `Queued(run,
position, replay)`, of which it reads `run.run_id` (:166, a receipt), `run.root_session_id` and
`run.client_message_id` (:171-173), `position`, `replay` (:167-173).

Lines that track or react to a run: `settled` 212-225 (14), register/unregister 99 and 106 (2), `messaging_origin`
51-56 (6), the "Queued behind the current reply." notice 170-175 (6). **28 of 225.**

#### 2. Who needs its result

| Effect | Reader | User-visible |
|---|---|---|
| The reply sent to the platform chat (`transport.send`, :222) | the person on Telegram | yes: it is the feature |
| "(no reply: the turn ended …)" (:220-221) | the same | yes |
| "Queued behind the current reply." (:175), "Not queued: <reason>." (:163) | the same | yes |
| Receipts `messaging.queued` (carries `run_id`), `messaging.replied` | observability log | no |

The running-work rows for a messaging turn do not come from the bridge: `running_work/running/lanes_messaging.py:36`
reads `send_queue.entries_from(MESSAGING_ORIGIN_KEY)`.

#### 3. What already gives the same thing

- **Upstream's gateway runs a platform turn end to end**: `gateway/platforms/base.py:3781` `handle_message` →
  `:4241` `_process_message_background` → `:4248` `_process_message_in_task`, which does
  `response = await handler(event)` and then sends the response through the adapter (`_send_with_retry`,
  `:3412`). `handler` is `GatewayRunner._handle_message` (`gateway/run_inbound.py:1368`) →
  `_handle_message_with_agent` (`gateway/run_turn.py:165`) → `_run_agent` (`:765`). Approval prompts go out from
  `gateway/run_turn_runner.py:896-927` (`adapter.send_exec_approval`).
- **The fork does not start that runner.** `upstream_adapter_transport.py` uses the upstream adapter "as a plain
  pipe — no `GatewayRunner`, no upstream session"; its handler returns `None` ("queued") so the base class's
  delivery never runs (module docstring, lines 1-22). Daemon sweep row 70 says the same and judges the lane NEEDED.
- So the fork bridge **is** a second path beside upstream's, by design. What it adds that upstream's runner does
  not: the turn runs as the bound agent instance's own chat (the same chat root and history Eternia shows, with the
  fork's scopes, journal and frames) instead of an upstream session keyed by the platform chat; `/persona` binding;
  the fork's operator list and the stranger gate at intake; idempotency by the platform's update id; approval
  cards for every bound root, including turns started in Eternia.
- **A read cannot replace the reply.** Nobody on the platform asks; the reply has to be pushed when the turn
  ends. The transcript (`mission_chat_turn_record`) has the turn's end but no one to read it.
- **The row tool** is not relevant here.

#### 4. Verdict per piece

| Piece | Verdict |
|---|---|
| Sending the settled turn's reply (`settled`, 14 lines) | MUST STAY: without it a Telegram message gets no answer. It reacts to a turn's end because the turn is queued behind a busy chat and has no caller left to return to. |
| Going through `PersonaTurnExecutor`'s listener table for it (`register_origin_listener`, `OriginKind` routing, `persona_turn.py:399-409`, `:422-437`) | GOES: `bridge.settled` already filters on its own origin block (:215-217). The runner's one hook (`RunnerPolicy.on_settle`, `serve_process/queued_turns.py:134`) can call it directly. |
| `queue_inbound` returning `Queued` / `Run` | The enqueue MUST STAY (it starts the turn; it is not tracking). The `Run` and `Queued` types GO: the bridge uses a root id, a message id, a position and a replay flag. The function belongs with the send queue, not with a work executor. |
| "Queued behind the current reply." (6 lines) | Not run tracking (one read of the queue at enqueue time). Stays unless the owner does not want the notice. |

#### 5. Lines that go

In `bridge.py`: 0 to 6 (the notice). In `persona_turn.py`, unused once the bridge calls the runner hook and a
plain enqueue: `register_origin_listener` / `unregister_origin_listener` (:399-409, 11), `Queued` (:161-167, 7), the
`MESSAGING` arm of the routing in `settled`. `queue_inbound`'s 24 lines (:343-366) stay as "queue a turn on an
agent's chat", used by the bridge and by the scheduler's `queue_prompt`.

#### 6. Wire changes

None. Receipt `messaging.queued` keeps `run_id` as the string `root/cmid`.

---

### (c) `messaging/platforms/approvals.py` — `current_root`

#### 1. What it does today

221 lines. Sends an approval card to every platform chat bound to an agent when that agent's chat raises an exec
approval, and resolves the approval when a button is pressed.

Executor surface: import `PersonaTurnExecutor` (:37), constructor type and `self.turns` (:104, :108),
`self.turns.current_root(binding.persona_instance_id)` (:125). Nothing else. **0 lines track a run.**

#### 2. Who needs its result

The card on the platform (`transport.send_card`, :158) and its edits (:176, :213, :218): user-visible. The answer
goes through `operator_session_controls.respond_operator_approval` (:207), the same function Eternia's
`runtime.operator.conversation.approval.respond` calls.

#### 3. What it needs the root for, and where else it can get it

It needs the root for three things: the approval notifier is registered per chat root
(`session_controls.register_approval_notifier(root, cb)`, :136); `respond_operator_approval` wants `session_id:
root` (`_identity`, :81-92); upstream's settle hook is keyed by it (`approval.gate.register_gateway_settle(root,
approval_id, …)`, :165-167; upstream `approval/gate.py:290`).

`current_root` (`persona_turn.py:244-248`) is a five-line wrapper over
`PersonaInstanceStore().get(id)` and `agents.resolve_default_chat_session_id_for_instance(store, persona_id=…,
persona_instance_id=…)` (`agents/identity/persona_assignments/lookups.py:169`). `approvals.py` already imports
`PersonaInstanceStore` (:86). It can call the agents read itself.

A shorter shape also exists: `session_controls.add_approval_raised_listener(listener(root, data))`
(`chats/sessions/session_controls.py:84`, called for every raised approval on any root at `:153-154`) plus the
root-to-owner read every running-work lane uses (`running_work/running/ownership.py:121` `_owner_of`, over
`chat_session_owner_persona`). With those the card is addressed at the moment the approval is raised, and the
watched-roots table and its refreshes go: `approvals.py:114-115`, `:120-143` (26 lines), and the refresh calls at
`bridge.py:92`, `:101`, `:143-144` and `serve_lane.py:265`.

Upstream resolves approvals per session with `approval/gate.py:129` `register_gateway_notify` and `:151`
`resolve_gateway_approval`; its platform prompt is sent only from its own runner
(`gateway/run_turn_runner.py:896-927`), which the fork does not start. The card's words already come from
upstream (`gateway/platforms/base_exec_approval.py`, used at :58-78).

#### 4. Verdict

`current_root` GOES, READ REPLACES IT: `resolve_default_chat_session_id_for_instance` from the agent store (or
the raised-approval listener plus `_owner_of`). The cards themselves MUST STAY: owner ruling 2026-10-19 ("cards
for every bound root"), and without them an operator away from Eternia cannot answer an approval, so the turn
waits until it times out.

#### 5. Lines that go

1 line changes in `approvals.py`; est. 30 more go if the watched-roots table is replaced by the raised-approval
listener. `persona_turn.current_root` (:244-248, 5 lines) becomes unused.

#### 6. Wire changes

None.

---

### (d) `serve_process/settle_push.py:121` — `direct_settled`, and the 1 s pusher (T4)

#### 1. What it does today

`settle_push.py` is 284 lines and holds two separate things.

**The goal hook.** `_record_turn_settle` (:64-101) records a direct send's settle; if the send was a
`mission-chat message` with a session id (:100) it calls `_goal_after_direct_turn` (:103-126), which starts one
thread (`harness-serve-goal-after-turn`) per direct send and calls `executor.direct_settled(root, cmid, exit_code,
payload, args_of)` (:121). `direct_settled` (`persona_turn.py:462-472`) returns at once unless the chat has a goal
binding or an active goal; otherwise it builds a fake queue entry (`goal_turns.direct_entry`) and calls `settled`,
which runs the goal's after-turn step. It is the only caller of `direct_settled`. Lines: `_MESSAGE_VERB` 33-34
(2), `_turn_args` 47-53 (7), the call 98-101 (4), `_goal_after_direct_turn` 103-126 (24): **37 lines**. This is
part of goal continuation (e), not of the outbox. The daemon sweep said it "goes with W1"; it did not, because a
plain chat goal still needs it after a direct send.

**The outbox pusher.** `_start_settle_pusher` / `_settle_pusher_loop` (:133-152) wake every 1 s
(`SETTLE_PUSH_TICK_SECONDS`, :28), push every due settle record on the control channel (`_push_due_settles`,
:163-193), prune hourly, and retire a record on `settle_ack` (`_op_settle_ack`, :243-284). The records are
`chat_turn/engine/chat_turn_settles.py` (635 lines). Beside it: `rpc_methods/settles.py` (81,
`runtime.settles.list` / `rearm`) and the device-sink table in `serve_process/queued_turn_origin.py` (179).

#### 2. Who needs its result

| Effect | Reader | User-visible |
|---|---|---|
| The goal's next turn after a direct send | the chat (the agent keeps working on its goal) | yes |
| `turn_settled` frame, re-sent until `settle_ack` | Eternia: `eternia_hermes_adapter/lib/src/serve/mission_serve_settle_lane.dart`, `mission_serve_frame_router.dart`, `chat_turns/harness_turn_settle.dart`, `mission_chat_turn_settle_watches.dart` | yes (the conversation learns a turn ended even if its stream went quiet) |
| `runtime.settles.list`, `runtime.settles.rearm`, `harness serve settles` | operator tooling | rarely |
| The settle record read by the fork itself | `persona_turn.py:360` (a re-presented inbound request converges on the settled turn) and `:373` (`status` answers SETTLED) | no |

#### 3. What already gives the same thing

- **That a turn ended, and how:** the turn journal, `mission_chat_turn_record(session_id=root,
  client_message_id=cmid)` (`chat_turn/engine/mission_chat_turns/reads.py:49`), with terminal states in
  `mission_chat_turns/states.py`; and the event journal's `persona_chat.turn_ended`
  (`vocabulary/event_contracts.py:220`, told by `chats/sessions/chat_activity.py:113`), replayed by cursor through
  `runtime.events.after` (`rpc_methods/events_after.py`). Both fork reads of the settle record
  (`persona_turn.py:360`, `:373`) can ask the turn journal instead.
- **Upstream** keeps no such outbox: a turn's result is the return of the call that ran it.
- The row tool is not relevant.

#### 4. Verdict

| Piece | Verdict |
|---|---|
| `_goal_after_direct_turn` + `direct_settled` (37 + 11 lines) | Follows (e). If upstream's own continuation is let through (see (e)), GOES OUTRIGHT: nothing has to react to a direct send's end. If the fork's goal loop stays, the hook stays but calls `chat_goal_loop.after_turn` directly; it has no business in a work executor. |
| The 1 s pusher, its backoff, prune, ack, re-arm, `runtime.settles.*` | Redundant with the event journal read by cursor, as the daemon sweep says (T4, about 1,100 lines). If Eternia reads `turn_ended` on demand (on reconnect, and by cursor while connected), nothing needs a thread that re-pushes until acked. It is NOT a cut today: queue row `RT-SM-THE-SETTLE-PUSH-OUTBOX-IS-DECIDED-AGAINST-THE-EVENT-JOURNAL` is DEFERRED, waits on `RT-END-THE-TURN-PIPELINE-AND-AGENT-RUN-LEAVE-CHAT-TURN`, and is "done when the owner decides keep or replace, and a replace has its Eternia task filed". One thing to check before that decision: the settle frame carries `refusal_class`, `fix_hint`, `summary`, `provider_refusal`, `person_row_id`, `reply_row_id` (`chat_turn_settles.py:88-135`); the Eternia task has to name where each is read from instead. |

#### 5. Lines that go

With (e): 37 in `settle_push.py` and `persona_turn.direct_settled` (:462-472, 11). With T4 (owner decision, after
landing D): about 1,100 by the sweep's count (pusher and ack ≈ 150 of `settle_push.py`, `chat_turn_settles.py`
635 less the outcome parsing other code uses, `rpc_methods/settles.py` 81, the sink table in
`queued_turn_origin.py`, the CLI verb).

#### 6. Wire changes

For the goal hook: none. For T4: `turn_settled` frame, `settle_ack` op and `settle_acked` event,
`runtime.settles.list`, `runtime.settles.rearm`, `harness serve settles`.

---

### (e) `work/boards/work_store/goal_turns.py` — executor types and `wake_parked`

#### 1. What it does today

401 lines, all of it a loop around turns. An "until done" Work run sets the chat's goal from the row
(`arm_run`, :87-102), binds the chat root to the run (`chat_goal.GoalBinding`), and after every turn on that
root (`after_turn`, :337-371) reads the judge's decision and then ends the run, sends the next pass as a queued
send (`_send_pass`, :228-239), holds, or parks. `wake_parked` (:396-401) continues a parked goal whose wait has
lifted; after slice 1 it is called every 15 s from the queued-send runner's pass
(`serve_process/queued_turns.py:98-119`).

Executor surface: import `CAUSE_OUT_OF_TIME`, `OPERATOR_STOP_REASON`, `Assignment`, `RowEnding`, `RunStatus`,
`Verdict` (:37). `Assignment` :87. `RunStatus` :105-107 (`run_status`). `RowEnding` / `Verdict` :60-84
(`_blocked`, `_done`, `_stopped`, `DECISION_ENDINGS`), :187-201 (`end_stopped`), :255-273 (`out_of_time_ending`),
:276-295 (`_ending_now`), :326-334 (`_goal_put_down`), :337-371 (`after_turn`). `OPERATOR_STOP_REASON` :197, :290,
:354. `CAUSE_OUT_OF_TIME` :273. `wake_parked` is consumed at `persona_turn.py:474-479`, with `_end_stopped`
(:481-489).

#### 2. Who needs its result

| Effect | Reader | User-visible |
|---|---|---|
| The run's `RowEnding` (done / blocked / stopped / failed, with text) | **nobody.** It goes to `PersonaTurnExecutor._report` (`persona_turn.py:442-447`, `:486-489`), whose only listener is the batch, which ignores a non-batch run; batch lanes never use until-done (`dispatcher.py:366-368` sets no `goal_mode`). | no |
| The next pass queued on the chat | the chat | yes |
| The goal paused and the root unbound at the end (`_end_goal`, :220-225) | `runtime.chat.goal.*` reads; `engine.live_runs()` (`engine.py:108-114`) | yes |
| `checking_since` on the binding | the running-work row "checking" (`running_work/running/lanes_chat_turn.py:217-235`) | yes |
| Stop of a pass ends the whole run (`stop_from_conversation`, `stopping_pass`, `stop_with_goal`) | `chat_turn/engine/turn_stop.py`, `run_pass_hooks.py`, `rpc_methods/chat_goal.py:42-45` | yes |
| `run_status` | `PersonaTurnExecutor.status` for a bound root, which only the batch calls, on lanes that are never bound | no |
| Receipts `work.goal_*` | log | no |

#### 3. What already gives the same thing

- **Upstream runs the whole goal loop.** State and judge: `hermes_cli/goals/manager.py:1149` `GoalManager`
  (`evaluate_after_turn`, `next_continuation_prompt`, `is_waiting` at :1554, pause, max turns, gates at :472).
  After a turn in the TUI gateway: `tui_gateway/prompt_turn.py:412` `_goal_followup_after_turn` judges, and
  `:505-525` `_run_post_turn_followups` dispatches the continuation turn itself, letting a waiting user prompt go
  first and skipping when Stop was pressed. The messaging gateway does the same at `gateway/run_goals.py:356` and
  `:399`.
- **The fork already runs that judge on every turn and then discards upstream's continuation.**
  `chat_turn/engine/operator_gateway_goal.py:54-84` (`EngineJudgedGoal.evaluate_after_turn`) "asks nobody": it
  reads the verdict upstream's judge left on the goal. Upstream then dispatches its continuation turn, and
  `chat_turn/engine/operator_gateway_door.py:224-226` answers exactly that turn with an empty, interrupted one
  (`_empty_turn`, :230-233) so that `chat_goal_loop.after_turn` (`chat_goal_loop.py:133-160`) or
  `goal_turns._send_pass` can send the same prompt again through the fork's send queue.
- **The fork already has the path that would let upstream's continuation run as a real turn.** In the same
  function, any other gateway-started turn goes to `_deliver` (`operator_gateway_door.py:246-270`): it is forged
  as an operator turn of the chat through the mission-chat door (`forge_delivery_turn`) and run inline on the
  gateway's agent, journal and frames included. Completion notices use it today. Removing the
  `_is_goal_continuation` arm at :224 sends the goal continuation down that path.
- **What upstream does not do:** in the TUI gateway nothing wakes a goal parked on a deadline or a dead pid when
  no turn happens. A parked goal is re-judged at the next turn (a completion notice, delivered as a turn by
  upstream's poller, `tui_gateway/session_notifications.py:895-925`, or a user message). The fork's `wake`
  (`chat_goal_loop.py:171-204`, RT-GOAL-WAIT-WAKER) covers the "no turn happens" case on a clock.
- **The agent's row tool** already ends an until-done run where the user looks: the brief closes with
  `ROW_TOOL_CLOSING`, so the agent marks the row done or asks its question. The `RowEnding` the loop computes is
  a second, unread answer to the same question.

#### 4. Verdict per piece

| Piece | Verdict |
|---|---|
| `RowEnding` production: `_blocked`, `_done`, `_stopped`, `DECISION_ENDINGS` (:49, :60-84), `run_status` (:105-107), `out_of_time_ending` (:255-273), `_goal_put_down` (:326-334), the `parse_report` argument and report arms (:293-294, :346), and in `persona_turn.py` `_bound_settled`'s `Outcome` (:442-447) and `_end_stopped`'s report (:486-489) | GOES OUTRIGHT: no reader after slice 1. About 70 lines here, 12 in `persona_turn.py`. Independent of every other decision. |
| The continuation sender: `_send_pass`, `_requeue_skills`, `_checked`, `after_turn`'s step, `direct_entry`, and `chat_goal_loop.after_turn` / `step` behind them | DUPLICATE of upstream's `_run_post_turn_followups`. GOES if a continuation may run through `_deliver` instead of the send queue. What a user would see change: (1) a message the operator queued while a pass ran would wait for one continuation instead of going first (`chat_goal_loop.py:86-90`, pinned by `test_operator_send_wins_slot`), unless `_deliver` declines while a send waits, which costs nothing because upstream re-judges after the operator's turn; (2) a pass would run on the continuation's default budget instead of 1,800 s (`pass_max_seconds`) and would not get its lent skills queued again (`_requeue_skills`); (3) the "checking" running-work row would not exist. These are the owner questions behind G1; the sweep left G1 "with the send-queue decision". |
| `wake_parked`, `_sender_of`, `chat_goal_loop.wake`, `ChatGoalPark` (`chat_goal.py:332-360`), the 15 s waker in `queued_turns.py:98-119` | A loop upstream does not have in the TUI path. Under the ruling ("mid-turn breakage is the agent loop's problem", "no fork state machine") it GOES OUTRIGHT; what a user would see: a goal the judge parked on a timer or a process resumes at the next turn on that chat rather than by itself. If the owner wants timed resume, it is est. 35 lines on the runner's pass and belongs in the chat turn code, not in work. |
| The binding and whole-run Stop: `arm_run`, `stop_run`, `stop_from_conversation`, `stopping_pass`, `stop_with_goal`, `end_stopped`, `_mark_stopping`, `_ending_now`, `GoalBinding` | Needed only while "until done" is a Work run distinct from the chat's goal. If until-done becomes "claim the row and set the chat's goal from it" (`chat_goal.arm`, `chat_goal.py:143`), Stop is the turn's Stop and `runtime.chat.goal.pause`, and these go. What a user would see: Stop on a pass stops that turn and the goal waits for the next message, as upstream does, instead of ending the run and marking the binding. `engine.live_runs()` would no longer see a run between passes (`engine.py:108-114`), which matters only while a goal is parked. Owner question. |
| `arm_run`'s goal set-up from the row (objective, acceptance, gates, max turns) | MUST STAY in some form while `runtime.work.claim` offers until-done: it is how the row's text becomes the goal. Est. 15 lines. |

#### 5. Lines that go

Certain, no decision needed: about 70 of 401 (dead `RowEnding` output). With G1 decided for upstream's loop and
until-done folded onto the chat's goal: about 385 of 401 (all but the arm), plus `chat_goal_loop.py` (204),
`ChatGoalPark` and `GoalBinding` in `chat_goal.py` (est. 110 of 360), `direct_settled` and its caller (48), the
waker in `queued_turns.py` (22), and the `_is_goal_continuation` arm (est. 12).

Executor surface unused after (e): `RowEnding`, `RunStatus`, `OPERATOR_STOP_REASON`, `CAUSE_OUT_OF_TIME`; in
`persona_turn.py` `settled`'s bound arm and `_bound_settled` (:423-425, :439-447), `_goal_settled` (:458-460),
`direct_settled` (:462-472), `wake_parked` and `_end_stopped` (:474-489), `_engine_judged_goals` (:180-183),
`_persona_workdir` (:529-534), the goal arms of `start_from` (:293, :300-305, :309-310).

#### 6. Wire changes

Dead-output cut: none. Folding until-done onto the chat's goal: the running-work "checking" row
(`lanes_chat_turn.py:217`), the meaning of Stop on a pass, and `goal_mode` on a claim keeps its name but stops
creating a bound run. Receipts `work.goal_*` go (log only). `runtime.chat.goal.*` is unchanged.

---

### What is left of `executor.py` and `persona_turn.py` after all five

`executor.py` (162): `RunStatus` (7), `StopReason` (6), `OPERATOR_STOP_REASON` (5), `CAUSE_OUT_OF_TIME` (5),
`RowEnding` (12), `Outcome` (17), `Run` (13, a start can return the `root/cmid` string), the protocol's `status` /
`stop` / `on_settle` (10), their `__all__` entries (7), `REFUSALS` (6, unused today) = 88 go. Left: about **75**
(`Assignment`, `GoalMode`, `WORKSPACE_ORIGIN_KEY`, the `Brief` / `Verdict` re-exports, a two-method protocol), or
about **50** if the protocol and `ExecutorKind` are deleted too (one implementation; the kind is a receipt label).

`persona_turn.py` (559): goes with (a) `parse_work_report` and report constants 33, `status` / `stop` 24,
`on_settle` 7, `_work_settled` 9, `_report` 14, `outcome_of` 24; with (b) listener registration 12, `Queued` 7,
`OriginKind` routing est. 22; with (c) `current_root` 6; with (d) `direct_settled` 12; with (e) `settled`'s bound
and goal arms and `_bound_settled`, `_goal_settled` est. 40, `wake_parked` / `_end_stopped` 17,
`_engine_judged_goals` 6, `_persona_workdir` 8, goal arms of `start_from` and `__init__` est. 16; docstring est. 12.
Total about 270. Left: about **290** lines, all of it "start one turn on an agent's chat": render the brief,
resolve or mint the chat root, lend skills, enqueue, build the turn's arguments. It is then not an executor, and
its only callers are the engine's start, the scheduler's prompt fire and the messaging bridge's enqueue.

If the owner keeps the fork's goal loop for now (G1 deferred), about 50 lines of settle hooks remain, but they are
the chat goal's (`chat_goal_loop`), not the work engine's.

### Table

| Consumer | Lines today | Lines that go | What stays and why | Wire changes | Landing |
|---|---|---|---|---|---|
| (a) batch lanes, `work/boards/batch/` | 3,139 (476 track or react to a run) | about 415 (about 98 more if `review.py` goes) | planner, lane worktrees, landing merge, gate, approve push, batch states and offers, the manifest's batch lines: operator-called, not run tracking. The gate must stay (owner ruling 2026-10-18) but need not run from a settle callback | `runtime.batch.status` lane fields `run_id`, `execution`, `session_id`, `turn_work_id`, `state`, `verdict`, `tool_calls`, `commits`, `done_rows`, `running_at`, `settled_at`, `stop_requested`, `offers.stop`; batch `row_executions`, `pending_stops`, `review_id`, `offers.release`; `runtime.batch.stop` `lane`. Owner questions: who starts a lane held by the cap or by `after`; where the gate runs | A (cut before A moves the files) |
| (b) messaging bridge, `messaging/platforms/bridge.py` | 225 (28 react to a run) | 0 to 6 here; 18 + routing in `persona_turn.py` | the reply sent when the turn ends (no one else sends it; upstream's runner is not started) and the enqueue. Both lose the `PersonaTurnExecutor` dependency | none | messaging does not move; its `persona_turn.py` side is A |
| (c) approval cards, `messaging/platforms/approvals.py` | 221 (0 track a run) | 1 changed; est. 30 if the watched-roots table goes; 5 in `persona_turn.py` | the cards (owner ruling 2026-10-19); the root comes from the agent store | none | messaging does not move |
| (d) `serve_process/settle_push.py` | 284 (37 are the goal hook) | 37 + 11 in `persona_turn.py`, with (e); about 1,100 if T4 is decided for the event journal | the settle record and pusher until the owner decides T4 (row DEFERRED, after D, needs an Eternia task) | goal hook: none. T4: `turn_settled`, `settle_ack` / `settle_acked`, `runtime.settles.list`, `runtime.settles.rearm`, `harness serve settles` | serve-process (B, landed); T4 after D |
| (e) `work_store/goal_turns.py` | 401 (all of it) | about 70 certain (dead `RowEnding` output); about 385 plus `chat_goal_loop.py` 204 and est. 190 elsewhere if upstream's continuation is let through and until-done becomes the chat's goal | setting the chat's goal from the row (est. 15) while a claim offers until-done | dead-output cut: none. Full cut: the "checking" running-work row, Stop-on-a-pass semantics, a parked goal no longer resumes by itself | `goal_turns.py` A; `chat_goal_loop.py`, `chat_goal.py`, `operator_gateway_door.py` D |


# Appendix N. Whole-feature deletes: work, dispatch, running work

Helper output, unedited.

## P3a. Whole-feature delete scoping: work, dispatch, running work and their neighbours

Read-only. Fork code read in a checkout of slice 1 (`origin/lane/w1220zh-hmdaemoncuts-s1` a0ae6cea64) (after slice 1); upstream, docs and
queue in a hermes-agent checkout. Fork paths are relative to `agent_runtime/` unless they start with
`tools/`, `hermes_cli/`, `plugins/`; upstream paths start with `agent/`, `tools/`, `cron/`, `gateway/`,
`tui_gateway/`, `hermes_cli/goals|kanban*`. Line counts are `wc -l` of production files; "est." marks a number that
depends on how the small rewrite is written. Earlier reads are cited, not redone: `9_work_engine_consumers.md`
("report 9"), `state-machine-sweep-2026-12-20.md` ("state sweep"), `daemon-sweep-2026-12-20.md` ("daemon sweep"),
`midsize-upper-one-job-read-2026-12-20.md` ("midsize read"), `big-features-one-job-read-2026-12-20.md`,
`PLAN_SWEEP.md`.

One note on evidence. The brief said the Launcher is not available; a checkout is at
the EterniaLauncher checkout (HEAD `5251ee0803`, 2026-12-20). I used it only to count production Dart
references to a method name (tests and `/build/` excluded). Where I say "0 Dart callers" that is what the count
is; it is a grep of string literals, not a proof, and should be re-checked on the Launcher's main before a cut.

Three findings that are new against the earlier reads:

1. **Upstream's `delegate_task` can already run a child as a named Hermes profile and bring the answer back as a
   new message.** `agent/delegation_provider.py:1-34`: a `DelegationProvider` (registered by a plugin with
   `ctx.register_delegation_provider`, chosen by `delegation.backend`) answers a per-task route, and the route key
   `profile` makes core "run the child as that profile: its config, primary model and credentials, skills,
   SOUL.md and terminal policy". The fork registers none (only upstream's `plugins/delegation/default`), and the
   fork's chat lane already carries the `delegation` toolset (`chat_tools/harness_toolset.py:29`).
2. **The mission-chat turn arguments are built three times**: `work/boards/work_store/persona_turn.py:542-559`
   (`_turn_args`), `running_work/dispatch/agent_chat_dispatch/native.py:70-102` (`turn_args`),
   `running_work/dispatch/dispatch_delivery/forge.py:361-418` (`delivery_turn_args`). Each is the same 22-field
   namespace. That is the "start one turn on an agent's chat" function, written per caller.
3. **The Mission Board (`agent_runtime/board/`) has 0 Dart callers** for `runtime.board.list|get|card.*|
   resolve_conflict`; Mission Control's "board" drawer shows the Work queues (`runtime.work.*`). The fork carries
   three task boards: the Mission Board (JSON card files), the Work boards (markdown rows in a git brain) and
   upstream's kanban (`hermes_cli/kanban_db.py`), plus upstream's `todo` tool.

---

### The dispatch family

Sizes today: `dispatch` 4,266 (19 files: `tools/agent_chat_tool.py` 236, `dispatch/agent_chat/*` 2,178,
`dispatch/agent_chat_dispatch/*` 1,693, `agent_request_route.py` 140, `dispatch/__init__.py` 19);
`dispatch-records` 3,223 (`dispatch_store/*` 1,951, `relay_policy.py` 450, `dispatch_delivery/vocabulary.py` 384,
`dispatch_session_policy.py` 278, `target_policy.py` 120, `delivery_capability.py` 40); `dispatch-delivery` 2,545
(`dispatch_delivery/{__init__,accounting,completions,drain,forge}.py` 2,072, `delivery_feed.py` 20,
`chat_turn/engine/chat_root_send_runner.py` 453). Total 10,034. `delivery_directive.py` (208, the worktree
janitor) is already sent to doctor and is not counted.

#### What dispatch gives that `delegate_task` plus "queue a message on another agent's chat" does not

What a dispatch is today (`agent_chat/send.py:44-264`, `agent_chat/detached.py:109-247`): validate, resolve the
target, write a row in `mission_chat_dispatches`, run the target's turn on a private pool
(`agent_chat_dispatch/local.py:444`), and when it ends write the completion on the row and put a delivery send in
the sender's chat queue (`dispatch_store/writes.py:249`), which runs as a forged turn carrying the reply.

What upstream's `delegate_task` does (`tools/delegate_task_tool.py:20-87`, `agent/subagents/background.py:977`
`dispatch_async_delegation`, `:1137` `_push_completion_event`; the per-session poller that turns a completion into
a new turn is `tui_gateway/session_notifications.py:879-925`): spawn a child with its own conversation, return a
handle at once, deliver the child's final summary to the parent chat as a new message between turns, durable
across a restart (`background.py:256` `recover_abandoned_delegations`, `:365` `restore_undelivered_completions`),
with a concurrency cap, a stale monitor, interrupt on the parent's Stop, a child worktree
(`agent/subagents/worktree.py:76`), and (finding 1) a route that runs the child as a named profile.

What "queue a message on another agent's chat" is in the fork today:
`PersonaTurnExecutor.queue_inbound` (`work/boards/work_store/persona_turn.py:343-366`): resolve or mint the
instance's chat root, build the turn args, `send_queue.enqueue`, wake the runner; idempotent by message id; a busy
chat holds the entry until idle. The messaging bridge and the scheduler's prompt fire already use it.

With those two, a dispatch adds exactly this:

| # | What only dispatch gives | Where | A user or Eternia sees it |
|---|---|---|---|
| 1 | The request runs **in the target agent's own chat**, as a turn the operator can open, with that chat's history and the target's own approval queue; a child of `delegate_task` has a private transcript and cannot ask anyone anything | `native.py:1-40`, `dispatch_session_policy.py` | yes: the request and reply are a conversation in Mission Control |
| 2 | **The reply is pushed back** into the sender's chat as its own turn when the sender is idle | `dispatch_store/writes.py:138-267`, `drain.py:103-182`, `forge.py:56-227` | yes |
| 3 | A **clarify round trip**: the target asks, the sender answers by token, bound to the asking thread | `send.py:128-145`, `writes.py:330-357`, `forge.py:199-227` | yes |
| 4 | **Thread choice**: a fresh chat per dispatched task by default, `session_id` or `new_session: false` to continue | `dispatch_session_policy.py:150-215` | yes |
| 5 | **A target on a paired machine** | `agent_request_route.py`, `agent_chat_dispatch/remote.py` 524, `rpc_methods/peer.py` (`peer.agent_chat.*`) | yes |
| 6 | **Relay depth and cycle limits** across A to B to C | `relay_policy.py:61-209`, judged in `chat_turn/engine/turn_pipeline/chat_turn_target.py` | only as a refusal |
| 7 | **Name resolution refused up front** (display name to one instance, ambiguous, unreachable, self) | `agent_chat/addressing.py` 210, `target_policy.py` 120 | only as a refusal |
| 8 | **A record per request**: running-work "request" rows, `runtime.work.dispatches.settled`, the operator channel's `dispatch_deliveries` and its `deliveries.changed` push, Stop on the sending turn cancelling its requests, `agent_chat_dispatches` list and cancel | `dispatch_store/*`, `running/lanes_dispatch.py` 287, `running/settled_dispatches.py` 94, `running/cancel.py:181-202`, `:261-299` | yes (wire) |
| 9 | Media a far reply carried | `dispatch_store/db.py:307-353`, `rpc_methods/media.py`, `devices/media_handles/` | yes |

Items 1, 4, 6, 7 are properties of **a queued turn on the target's chat** and need no dispatch machinery: the
queue entry runs through the same mission-chat handler, which already applies the thread policy, the relay check
and the target check. Item 2 is one reaction to a turn's end. Items 3, 5, 8, 9 are what a row and a private runner
were built for.

`delegate_task` with a profile route covers "ask another agent and get the answer back" for a sender that does
not need items 1, 3, 4: it would be one fork delegation provider (est. 70 lines: an enum of addressable
teammates' profiles as a task parameter, a `profile` route). It does not put the work in the target's chat, so I
do not recommend it as the replacement; I record it because it is the upstream function for the job and the fork
does not use it.

#### If a dispatch were just a queued turn on the target's chat, whose answer is read from that chat

Shape: `agent_chat_send` validates and resolves the target as today, then calls the one queue function with
message id `dispatch-<id>` and an origin block `{kind: dispatch, sender_root, sender_instance, parent_turn_id,
relay_chain, title, notify_operator}`; the tool returns the target chat's session id. The answer is read with the
tool that already exists, `agent_chat_open` (`agent_chat/threads.py:229-263`), and the operator reads it in the
target's chat. A far target gets the same call on its own serve through one peer method that enqueues there.
There is no dispatch row, no private runner, no delivery turn, no drain.

Lines kept, per feature:

| Feature | Today | Kept | What the kept lines are | Go |
|---|---|---|---|---|
| `dispatch` | 4,266 | about 2,100 | **Not sends, about 1,450:** the tool registrar 236; the roster and thread reads `threads.py` 394, far reads `agent_chat/remote.py` 326, `lane.py` 88, `agent_chat/__init__.py` 83, schemas est. 200 of 257; two unrelated tools `query.py` 51 (`harness_query`), `instances.py` 69 (`agent_add_instance`). **The send, about 650:** `send.py` est. 150 of 328 (validate, target, relay envelope, far clarify check; `admit` goes), `addressing.py` 210, `agent_request_route.py` 140, `detached.py` est. 75 of 372 (enqueue and handle est. 25; `agent_chat_dispatches` as a read of the queue and the turn journal by the `dispatch-` id, and cancel as queue remove or the turn's Stop, est. 50), the far leg est. 80 of `remote.py` 524 (params and one call) | about 2,150: `local.py` 559, `native.py` 256, `cancel_watch.py` 72, `outcome.py` 175, `agent_chat_dispatch/__init__.py` 107, about 445 of `remote.py`, about 300 of `detached.py`, about 180 of `send.py`, est. 57 of schemas |
| `dispatch-records` | 3,223 | about 1,040, none of it a record | `relay_policy.py` 450 (depth and cycle 61-209; the sender, delivery and Lens **history markers** 213-450 that `chat_history_writes.py` writes and five chat-history readers parse), `dispatch_session_policy.py` 278, `target_policy.py` 120, `delivery_capability.py` 40 (it serves upstream's `delegate_task`, not dispatch), est. 150 of `vocabulary.py` (the delivery `requested_by` marker and its readers, while any delivery turn is still forged for background completions) | about 2,180: all of `dispatch_store/` 1,951, est. 230 of `vocabulary.py` (bounce reasons, forge-refusal classes) |
| `dispatch-delivery` | 2,545 | about 580 to 730, none of it dispatch delivery | the queued-send runner 453 (the one runner; it is turn-engine's); `forge.py` est. 120 of 463 (`delivery_turn_args`, `forge_delivery_turn`, `sender_persona`, used by `lens/trigger.py`, `chat_turn/engine/operator_gateway_door.py`, `persona_turn.py`, `hermes_cli/harness_parts/start_time_setup.py`); est. 10 of `drain.py` ("is the runner live", read at `serve_process/frames.py`, `chat_turn_setup.py`); 0 to est. 150 of `completions.py` (the park claim `RT-SM-THE-FORK-DRAIN-...` keeps) | about 1,800 to 1,950: `accounting.py` 475, `drain.py` about 310, `completions.py` 450 to 599, `forge.py` about 340 (the delivered block, idle probe, `DrainPolicy`, `announce_delivery`), `__init__.py` 216, `delivery_feed.py` 20 |
| **Total** | 10,034 | about 3,700 to 3,900 | | **about 6,100 to 6,300** |

Of those, the three READY rows already cut about 1,900 (`RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER`
about 750; `RT-SM-THE-FORK-DRAIN-STOPS-READING-THE-COMPLETION-QUEUE-UPSTREAMS-POLLER-ALREADY-DRAINS` about 750 plus
the backlog alarm 75 from `PLAN_SWEEP.md` §4; `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN`
about 260; the mirror D4 80). The queued-turn shape is those rows taken to their end: the row said "the row keeps
what nothing else holds: who asked whom, the relay chain, the outcome text, and whether the sender was told". With
the request in the queue entry's origin, the outcome in the target chat's turn record
(`chat_turn/engine/mission_chat_turns/reads.py:49` `mission_chat_turn_record(session_id, client_message_id)`), and
no promise to tell the sender, the row holds nothing.

What a user loses in the pure shape, and the one small piece that buys the main loss back:

- **The sender is not woken with the reply** (item 2). An agent would have to look (`agent_chat_open`), which is
  the polling upstream's own tool text forbids (`tools/delegate_task_tool.py:58-60`). I do not think the pure
  shape is usable for agents. **Buy-back, est. 60 lines, no row:** the runner's one settle hook
  (`serve_process/queued_turns.py:134` `RunnerPolicy.on_settle`) sees an entry whose origin kind is `dispatch`
  and enqueues one turn on `origin.sender_root` with the reply text and the target session id (the same queue
  function; a busy sender holds it until idle; idempotent by `delivery-<id>`). That keeps est. 40 more lines of
  the delivered block in `forge.py`. It is not a second state machine: the entry's origin is the only state.
- The clarify round trip (item 3) becomes "the reply says the target asked; answer by sending to the session id".
  The token binding (`clarify_token`, `dispatch_that_asked`) goes. Low loss: the session id does the same job.
- The far leg (item 5) loses its 8-try retry (already deferred by its row) and the media map (item 9).
- **Eternia-visible wire losses (item 8):** `runtime.work.dispatches.settled` and its revision cursor (2 Dart
  references); the operator channel row's `dispatch_deliveries` and the push
  `runtime.operator.channel.deliveries.changed` (1 Dart file); the running-work `dispatch` row keeps its kind but
  is read from the queue entry the way `running/lanes_messaging.py` (70) and `lanes_schedule.py` (76) already do,
  so `lanes_dispatch.py` 287 becomes est. 75 and loses `delivery_state`, `delivery_attempts`, `cancel_requested`;
  `runtime.work.cancel` on a dispatch answers from the queue or the turn; `harness status --json` loses the drain
  counters; the `mission_chat.dispatch_*` events in `vocabulary/event_contracts.py` go. A finished request is
  then the event journal's `persona_chat.turn_ended` for the `dispatch-` message id
  (`vocabulary/event_contracts.py:220`), which Eternia would read by cursor (`runtime.events.after`) in place of
  the settled call. That needs an Eternia task.

#### dispatch — DELETE MOST (keep about 2,100 of 4,266; about 650 of the kept lines are the send)
- does: sends an agent's message to another agent's chat, then runs the turn it asks for here or on a paired
  machine. 19 files, 4,266 lines.
- who calls it: the agent tools `agent_chat_send|dispatches|threads|open|log_path|installs`, `harness_query`,
  `agent_add_instance` (`tools/agent_chat_tool.py`); `peer.agent_chat.*` (machine to machine, 0 Dart callers by
  design); `running/cancel.py` (the `agent_chat_dispatch` cancel names); `rpc_methods/peer.py`,
  `devices/peer_directory.py`, `devices/gateway_targets.py`, `chat_turn/engine/mission_chat_prompts.py`,
  `agents/identity/persona_assignments/lookups.py` (the roster read `agent_chat_threads`,
  `resolve_chat_lane_target`). No upstream hook.
- what already does the job: the queued send (`persona_turn.py:343-366` `queue_inbound`, the queue
  `chat_turn/engine/chat_root_send_queue.py:96`, the runner `chat_root_send_runner.py`); the mission-chat handler
  for thread, relay and target rules; the turn journal for the outcome; upstream `delegate_task` with a `profile`
  route for the no-chat variant.
- what a user loses: listed above. With the 60-line buy-back: the clarify token, the far retry, far media, and
  the wire fields of item 8.
- pieces still needed: the send itself (about 650, table above), the roster and thread reads (about 1,450, which
  are a different job: "who can I message and what did they say"; they belong with chat lists or peer-calls, not
  under a feature named dispatch).
- go 2,150 / survive 2,100.
- rides: before landing C, in the lane that already holds the three RT-SM dispatch rows (they share `local.py`,
  `drain.py`). The private runner must not move at all.
- owner question: "A request to another agent becomes a normal queued message in that agent's chat; the reply
  comes back as one message when it ends. No separate request record, so the 'request' list in Activity is read
  from the chats and the completed-requests call goes." Recommend yes, with the buy-back, after the Eternia task
  for the settled read is filed.

#### dispatch-records — WHOLE DELETE as a feature (about 2,180 go; about 1,040 survive as turn rules elsewhere)
- does: keeps the record of each relayed message with the relay, session and target rules. 3,223 lines.
- who calls it: `dispatch`, `dispatch-delivery`; `running/lanes_dispatch.py`, `running/cancel.py`,
  `running/settled_dispatches.py`, `running/chat_turn_facts.py`; `rpc_methods/media.py`, `rpc_methods/peer.py`,
  `devices/media_handles/`; `chats/console/operator_channels/history_messages.py` (`pending_deliveries`);
  `chat_turn/engine/clarify_waiting.py`, `peer_turn_cancel.py`; `serve_process/boot_sweeps.py`; and, for the
  rules only, `chat_turn/engine/turn_pipeline/{chat_turn_target,chat_target,chat_turn_root,chat_turn_anchor,
  chat_request,chat_history_writes,chat_turn_setup}.py`, `chats/sessions/persona_chat_root_mint.py`, five
  chat-history readers of the markers, `store/config/knobs.py`.
- what already does the job: the queue entry's origin (who asked whom, chain), the turn record (outcome), the
  chat itself (the reply).
- what a user loses: the wire in item 8 and item 9 above.
- pieces still needed, and where they go: `relay_policy.py` 61-209 (est. 150), `target_policy.py` 120,
  `dispatch_session_policy.py` 278 to the feature that owns the mission-chat handler's target and root steps
  (turn-context or turn-engine, landing D); the history markers (`relay_policy.py:213-450`, est. 240, and est.
  150 of `vocabulary.py`) to chat-history's words (landing E) or vocabulary; `delivery_capability.py` 40 to
  upstream-doors. None of them is a record.
- go 2,180 / survive 1,040 elsewhere.
- rides: before landing C. The chat core landing's own title names "dispatch records" as a destination; that
  destination would not be created.
- owner question: same as dispatch.

#### dispatch-delivery — WHOLE DELETE as a feature (about 1,800 to 1,950 go; the runner and about 130 lines move)
- does: delivers finished work back into the chat that waits for it. 2,545 lines with the queued-send runner.
- who calls it: `serve_process/background_workers.py` (`start_delivery_drain`), `serve_process/frames.py` and
  `chat_turn_setup.py` (`delivery_drain_is_live`), `hermes_cli/harness_parts/status/read.py`,
  `chat_root_send_runner.py:52` (`DispatchDeliveryLane`), the four callers of `forge_delivery_turn` named above,
  `rpc_methods/workspace_reads.py` and `serve/socket/serve_workspace_subscriptions.py` (the deliveries feed).
- what already does the job: for dispatch replies, the queue (buy-back above). For finished background work
  (terminals, delegations, promoted calls, MCP jobs), upstream's per-session poller
  (`tui_gateway/session_notifications.py:879-925`) and its durable ledger (`agent/subagents/background.py:365`).
- what a user loses: `harness status` drain counters; the deliveries push; and, only if the park claim also goes,
  a chat whose engine session is closed is not woken by a finished background job until its next turn (the READY
  row keeps this; under "mid-turn breakage is the agent loop's problem" I would let it go too, est. 150 lines,
  and name it in the owner question).
- pieces still needed: the queued-send runner 453 to turn-engine (the midsize read's question 3 and
  `PLAN_SWEEP.md` question 3 already ask this); `forge_delivery_turn` with one args builder, est. 80 to 120, to
  the same place as the one queue function (below, row-turns).
- go 1,800 to 1,950 / survive 580 to 730 elsewhere.
- rides: before landing C; rows `RT-SM-THE-FORK-DRAIN-...` and `RT-SM-A-DISPATCH-RUNS-...` cut about 1,300 of it.

---

### The work family

#### work-batches — WHOLE DELETE (owner question), or DELETE MOST keeping the landing gate (about 575 of 3,139)
- does: plans ready rows into a batch of lanes, runs it, gates it, lands it once. The map counts 13 files /
  1,942; the package is 16 files / 3,139 (`machine.py` 383, `manifest.py` 411, `planner.py` 403 are listed under
  `work.boards` but nothing outside the batch uses them except the three names below).
- who calls it: Eternia `runtime.batch.plan|start|status|stop|land|approve|release` (3 Dart files;
  `rpc_methods/batch.py` 52). No CLI verb. Other fork code: `work/boards/row_facts.py:7` (`_held_by`, `fold`,
  `read_texts`: which rows a batch holds), `work/boards/serve_hooks.py:44-47` (`workspace_automation`),
  `work_store/scheduler.py:130` `StartBatch` with `schedule_store.py:131,138` and
  `serve_scheduler.py:181-224,466-470`, `serve_process/queued_turns.py:147-150` and the tick rider,
  `install_roots/module_presence.py:75-79`, `serve/rpc/serve_rpc/method_manifest.py:104`, about 50 export lines
  in `work/__init__.py`. Inward: the only listener of `PersonaTurnExecutor.on_settle` (report 9, fact 1).
- what already does the job:
  - **N rows each as a turn:** `runtime.work.start` / `runtime.work.claim` per row (16 and 3 Dart references):
    `WorkEngine.start` (`work_store/engine.py:164`) claims and queues one turn on the claiming agent's chat; the
    agent ends its row with `work_row` (`work/boards/row_tool.py`). The cap is `WorkEngine.refusal`
    (`engine.py:151-159`).
  - **A worktree per parallel worker:** upstream `agent/subagents/worktree.py:76` `create_subagent_worktree` and
    `:146` `finalize_subagent_worktree` give each `delegate_task` child its own worktree and report the branch;
    upstream's kanban dispatcher does the same per task (`hermes_cli/kanban_db_dispatch.py`,
    `kanban_db_workspace.py:419`). The fork's lane worktree is `lane_git.py` 272.
  - **A gate run by code, not the agent's word:** upstream goal gates, `hermes_cli/goals/manager.py:472`
    `run_gate` (shell command, exit code, output tail), which the fork already feeds from a row's `Tests:` lines
    for an until-done claim (`work_store/until_done.py` `gate_commands`).
  - **Planning rows into lanes:** nothing upstream in this form (`kanban_swarm.py:106` `create_swarm` is the
    nearest). It is the operator choosing which rows to start.
- **Whole-delete variant.** A batch is the operator starting N rows (Eternia already multi-starts), each agent
  working in a worktree it cuts itself or in its slot, and the landing is one more ordinary board row ("merge
  these branches and get the gate green") claimed until-done, whose `Tests:` are the slot's gate commands, so
  upstream's goal gates decide "done" by exit code. The push is the operator's (or `runtime.work.close`).
  Lines that go: 3,139 + `rpc_methods/batch.py` 52 + `StartBatch` and automation est. 45 + `row_facts.py` batch
  fold est. 15 + wiring est. 25 + exports 50 = **about 3,330**; plus, because the batch was the last listener,
  the executor surface report 9 lists (`executor.py` 88, `persona_turn.py` about 111 of its (a) share). Survive:
  0. Small rewrite: `row_facts.py` stops asking which batch holds a row (the row's own claim says who holds it).
  What a user loses: the Plan view (lanes by domain, sequencing a lane `after` another that touches the same
  file, the budget), lane worktrees cut for the agent, one landing with a merged branch, the gate receipt on the
  wire and `approve` refusing `gate_not_green`, per-lane usage, scheduled batch start. This reverses the owner
  ruling of 2026-10-18 (`RT-BATCH-GATE-RECEIPT`) in form: the gate still runs by code, but as a goal gate whose
  result is in the landing chat, not a receipt that guards a push.
  Wire loss: all of `runtime.batch.*`; `batch_automation`; the `start_batch` schedule action.
- **Keep-the-landing-gate variant.** Lanes become ordinary claimed rows (report 9 (a): claim as
  `engine.claimant(instance)`, start through the engine with the lane's worktree as `workdir`, close the brief
  with the row tool). Plan, lane states, the manifest, the dispatcher's start loop, tick, review and stop go.
  What stays is `land` and `approve` as two operator verbs over a list of branches: `gate.py` 173, `lander.py` 72,
  the landing site and merge from `lane_git.py` est. 160, the two verbs est. 120 of `dispatcher.py`,
  `requests.py` est. 50 = **about 575 survive, about 2,560 go** (plus the same 185 outside). The gate runs inside
  `approve` (already a deferred RPC, `rpc_methods/batch.py:45`), which answers report 9's "where the gate runs".
  What a user loses: the Plan view and automatic lane starting; `runtime.batch.status` lane fields (report 9 §6)
  and `runtime.batch.plan|start|stop|release`. Keeps: `runtime.batch.land|approve`, the gate receipt.
- rides: `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-BEFORE-THE-OUTER-LANDING` (before A); the
  batch package must not move in A. `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-...` and
  `RT-SM-THE-WORK-TICKS-RIDERS-...` already take the tick.
- owner question: "Keep batches as a planned multi-agent run with one gated landing, or is a batch just several
  rows you start, with the gate kept only at landing?" Recommend the keep-the-gate variant now (it removes every
  loop and state copy and keeps the one ruling), and decide the whole delete after seeing whether the Plan view
  is used.

#### row-turns — WHOLE DELETE as a feature (about 670 of 960 go; about 290 become one function elsewhere)
- does: runs one claimed board row as a chat turn of the agent that claimed it. `persona_turn.py` 559,
  `goal_turns.py` 401.
- who calls it: `work_store/engine.py` (start), `serve_scheduler.py:442-464` (`queue_prompt`, `start_from`),
  `messaging/platforms/bridge.py:31,158` (`queue_inbound`), `messaging/platforms/approvals.py:125`
  (`current_root`), `batch/lane_executor.py`, `serve_process/settle_push.py:121` (`direct_settled`),
  `serve_process/queued_turns.py:98-119,181-187` (wiring, `wake_parked`), `rpc_methods/chat_goal.py:42`
  (`stop_with_goal`), `chat_turn/engine/turn_stop.py`, `run_pass_hooks.py`.
- after slice 1 and report 9, is anything left that is not "start one turn on an agent's chat"? **No.** Report 9
  ends at about 290 lines of `persona_turn.py`: resolve or mint the root (`:228-262`), build the turn args
  (`:542-559`), lend skills (`:316-330`), enqueue and wake (`:306-311`, `:343-366`), render the brief
  (`:110-131`), `instance_runs_here` (`:171-174`). `goal_turns.py` is all a loop around turns: 70 lines are dead
  output today, the rest duplicates upstream's `tui_gateway/prompt_turn.py:412,505-525` continuation and
  `hermes_cli/goals/manager.py:1718` `evaluate_after_turn`, except setting the chat's goal from the row (est. 15,
  `goal_turns.py:87-102`).
- where the one function lives: beside the send queue, as `queue_turn(instance_id, message, *, message_id,
  requested_by, origin, session_id=None, new_session=None, max_seconds=None, workdir=None, relay_chain=())`,
  est. 90 lines, in the feature that owns `chat_turn/engine/chat_root_send_queue.py` (turn-engine in the final
  map, landing D), with the single turn-args builder replacing the three copies (finding 2) and
  `forge_delivery_turn` as its "run now, inline" sibling. Callers after: `WorkEngine.start` (passes the rendered
  brief; `render_brief` est. 25 and the row-to-goal arm est. 15 stay in work), the scheduler's prompt fire, the
  messaging bridge, the dispatch send and its reply (above), Lens's trigger, the gateway door's `_deliver`.
  `instance_runs_here` goes to agents (it reads the instance's runtime root). `current_root` is already
  `agents.resolve_default_chat_session_id_for_instance`.
- lines: about 670 go (270 of `persona_turn.py` per report 9, about 385 of `goal_turns.py`, 15 folded); about
  290 survive as est. 90 in turn-engine + est. 40 in work + reuse; plus `executor.py` 162 to about 50.
- what a user loses: only what report 9 (e) lists for the goal loop (a parked goal resumes at the next turn, not
  on a timer; Stop on a pass stops that turn; the "checking" row).
- rides: before A (`persona_turn.py`, `goal_turns.py` are A files), in the lane holding
  `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS`; the goal-loop part waits on the G1
  decision (files in D). Consequence for the plan: the outer landing should not create `agent_runtime/row_turns/`.
- owner question: none new (report 9's G1 questions stand).

#### work-schedules — KEEP, already has cut rows (owner-ruled twice); about 45 go with batches
- does: fires scheduled board work on the serve's tick. `serve_scheduler.py` 502, `schedule_ops.py` 105,
  `schedule_tool.py` 88 = 695 (its records and clock, 710 more, sit in `work.boards`).
- who calls it: Eternia `runtime.schedule.arm|disarm|list|pause|resume|clear|seed` (heavily used: 11, 9, 11
  references); the agent tool `schedule_manage`; `lens` is meant to ride it (`RT-SM-A-LENS-MONITORS-SCHEDULE-...`).
- what upstream has: `cron/scheduler_tick.py:33` `tick`, `cron/jobs.py:1784` `create_job`, the `cronjob` tool.
  A cron job runs a standalone job in its own session and delivers to a platform target; it is ticked by the
  gateway process, which the fork does not run, and a phone ships no cron. The fork's fire is a queued turn on
  the named agent's chat. Different result for the user (the prompt arrives in the agent's chat), and the owner
  ruled on 2026-10-18 and again 2026-12-11 that this scheduler replaces cron on every platform. Not a duplicate
  to cut.
- goes: the `StartBatch` action and `automation` hook, est. 45, with either batch variant; `last_result` for a
  started run already went with slice 1. `RunAssignment` and `RunTask` become the one `queue_turn` call through
  the engine.
- rides: A moves it; the small cut before A.

#### work (the Work boards) — KEEP, already has cut rows
- does: rows, claims, store, git writer, worktrees, tasks, schedule records, the default brain. About 10.4k after
  the three parts above are taken out.
- who calls it: Eternia `runtime.work.*` (30 method names in Dart, `list` 17, `start` 16), realms, realm-sync,
  shared-chats (12 sites), workspace-admin, messaging.
- upstream: kanban (`hermes_cli/kanban_db.py:1116` `create_task`, `:2120` `claim_task`, `:2589` `complete_task`,
  dispatcher `kanban_db_dispatch.py`) is a per-install sqlite board whose dispatcher spawns a worker process per
  task. The Work board is markdown rows in a git repo shared between machines and people, claimed "by agent on
  machine", which is what Eternia's Queues tab shows. Big-features judged "not upstream's kanban or todo.
  Nothing to reuse"; I agree. The one shared idea, "the worker ends its own task", is already the row tool.
- cut rows that already apply: `RT-SM-THE-WORK-ENGINE-...`, `RT-SM-THE-WORK-TICKS-RIDERS-...`,
  `RT-SM-BRAIN-UPSTREAM-COUNTS-...`, `RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE-...` (about 0.2k).

#### course — KEEP (713 lines); its RPC half is a candidate (141 lines, 0 Dart callers)
- does: lets an agent author a git course on a branch (`work/course/course_authoring.py` 473, `course_tool.py`
  191, `tools/course_tool.py` 40).
- who calls it: the agent tools `course_checkout|commit|pull_request`; the turn carries a `course_credential`
  the Launcher brokers (5 Dart files in `lib/features/education`), held by `chat_turn/engine/turn_secrets.py`.
  `runtime.course.*` (`rpc_methods/course.py` 141): 0 Dart callers.
- what already does the job: an agent could run git in its terminal, but the tool exists so the credential never
  reaches argv, a transcript or an answer. Nothing upstream does that.
- candidate: `rpc_methods/course.py` (141) if the Launcher confirms it never calls `runtime.course.*`. Belongs
  to `RT-END-THE-RPC-METHODS-...`. Wire loss: the three `runtime.course.*` methods.

#### shared-chats — KEEP: sharing a chat into a workspace's git slot has no upstream form (1,063 lines; Eternia calls `runtime.workspace.chat.share`, `runtime.workspace.conversations`). One loop to note: the realmless fold tick in `serve_process/queued_turns.py:261`, not in the daemon rows I read.

---

### Running work and its neighbours

#### running-work — KEEP, already has cut rows; about 1,500 follow the dispatch and builds decisions
- does: shows what is running now on this machine, stopping or restarting it. `running/` without `builds/` 5,916
  + door 245.
- who calls it: Eternia `runtime.work.running.scoped|list|peek`, `runtime.work.cancel|restart`,
  `runtime.work.background.promote`, `runtime.work.dispatches.settled`; CLI `harness work *`; realms
  (`realm_rekey_triggers.py:157`), `work/boards/run_targets.py`, rpc-methods.
- what it is: a read over records other owners keep (turn journal, upstream's `process_registry` and delegation
  ledger, the send queue). Upstream has no one view across them (`tui_gateway/methods_subagents.py:73`
  `_live_work_snapshot` covers children only). Keep.
- follows other verdicts: `lanes_dispatch.py` 287 to est. 75 and `settled_dispatches.py` 94 to 0, `cancel.py`
  dispatch arms est. 60 (dispatch); `lanes_build.py` 432, `build_rows.py` 329, `sweep.py` 282 (builds).
- small candidate of its own: the upstream-cron lanes, `lanes_cron_ledger.py` 149 and
  `lanes_process.py:552-640` (est. 90). The owner ruled no upstream cron is loaded; these rows exist only for a
  gateway someone starts by hand beside the serve. Wire loss: the `cron_job` kind. Owner question, recommend cut.
- rows that already apply: `PLAN_SWEEP.md` §3.1 row 9 (lane twins, 45), §3.2 items 1 and 2.

#### builds — DELETE MOST (owner question): about 1,780 of 2,024, plus about 1,040 in running-work
- does: knows the app builds running on this machine: finds each one, keeps their registry, stops or restarts
  one. `running/builds/*` 2,024 (`detect.py` 624, `registry.py` 320, `control.py` 280, `flutter_argv.py` 243,
  `vocabulary.py` 201, `recognizer_flutter.py` 170, `history.py` 80, `liveness.py` 69, `__init__.py` 37).
- who calls it: `running/lanes_build.py`, `build_rows.py`, `sweep.py`, `peek.py`, `cancel.py`,
  `stop_restart.py`; `serve_process/boot_sweeps.py:110`, `background_workers.py:84-91` (the 30 s build tick);
  `realms/rekey/realm_rekey_triggers.py:157`; `chat_tools/flutter_build_guard.py:33` (`flutter_builds`); CLI
  `harness builds registry-path` (30 lines). Writers of announced builds: the Launcher's own QA tooling
  (`EterniaLauncher/tool/stagec_qa_mcp_server/bin/prebuild.dart`). Readers: two Launcher adapter files for the
  build row.
- what it is: three sources of a "build" row, all Flutter: an agent's terminal command recognised as a Flutter
  build, a build a script announces in a JSON registry, and a process scan for `dart`/`flutter` under bound
  slots; with stage read from output, an ETA from history, stall-fail after 900 s, Stop and Restart.
- what already does the job: an agent-started build is a background terminal: upstream
  `tools/process_registry.py` holds it, completes it into the chat (`completion_queue`), and the terminal lane
  already shows it as a running row with Stop (`running/lanes_process.py:55-285`). Announced and detected builds
  have no upstream form; they exist for the team building Eternia itself.
- what a user loses: a Flutter build shows as a plain terminal row (command and tail, no stage or progress bar);
  a build started outside an agent is not shown at all; no stall-fail; no Restart of a build. Wire loss: the
  `build` row kind and its keys (`stage`, `liveness`, `expected_ms`, `history_samples`, `origin_work_id`,
  controls), `build.ended` and `build.liveness_changed` events, `runtime.work.restart` (builds only),
  `harness builds`.
- pieces still needed: `flutter_argv.py` 243 for the Flutter build guard (it goes to chat-tools, where it was
  lifted from), if the guard itself stays.
- go about 1,780 + 1,040 (lanes_build 432, build_rows 329, sweep 282) / survive 243.
- rides: before landing C (C is where the midsize read moves `builds` out); the midsize cut
  `builds/control.py:68` is then moot. This is the same kind of code as
  `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-DEV-EQUIPMENT-AND-UNREACHED-CODE-FROM-THE-PRODUCTION-TREE`.
- owner question: "The build tracker follows Flutter builds only (yours, the QA tool's, and any it finds). Keep
  it in the product, or show an agent's build as an ordinary background command?" Recommend: cut detected and
  announced builds and the tick; that is the daemon part and the dev-only part. If the stage and progress bar
  matter to you, keep only the agent-started arm (est. 600: recogniser, row, argv).

#### subagents — KEEP, already has a cut row (1,784 lines)
- does: lets you see, steer or stop the child runs an agent starts, under its delegation settings.
- who calls it: Eternia `runtime.operator.conversation.subagents.capabilities|list|tail|steer|stop|history|
  settings|settings.set|spawning|spawning.set` (`rpc_methods/operator_subagents.py`, one Dart client);
  `chats/sessions/conversations/worker_subagents.py` and `worker_skills.py`; the `eternia-harness` plugin
  (`spawn_pause_refusal`); upstream `tui_gateway/compute_host.py:501` (`control_ack`);
  `chat_history_writes.py` and the CLI (`return_summary_to_parent_session`); `write_settings` from agents.
- what it is: by its own docstring "owned projections of Hermes children; the native registry remains the
  execution owner. No spawner, scheduler or new durable store." It reads upstream's registry
  (`upstream_doors/subagents.py:41` `_visible_subagent_records`) and ledger and shapes them for the fork's RPC.
  Upstream's own surface for the same data is `tui_gateway/methods_subagents.py:54,134,196,220`, on a server
  Eternia does not call. Not a second engine; keep.
- already cut: the skill-lend sweep (`skill_lends.py:102-124`, about 30) by
  `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-...`.
- to verify, not counted: the `eternia.subagents.*` registration (`worker_subagents.py:117`, the native-worker
  arm, `native.py` 211) has 0 Dart callers by literal; if the worker lane is no longer reached it goes with the
  worker-conversation row (`RT-SM-THE-LIVE-LOG-AND-WORKER-CONVERSATIONS-...`).

#### board (the Mission Board) — WHOLE DELETE candidate (owner question): 2,301 here, about 3,300 with its riders
- does: the Mission Board's cards, their order, and the board tool agents use. `board/*` 2,113,
  `tools/board_tool.py` 188.
- who calls it: `runtime.board.list|get` (`rpc_methods/workspace_reads.py:170,198`) and
  `runtime.board.card.add|edit|move|archive|restore`, `runtime.board.resolve_conflict` (`rpc_methods/board.py`
  372): **0 Dart callers** (only a recorded ready-frame fixture lists the names). CLI `harness board *`
  (`hermes_cli/harness_parts/board.py` 187). The agent tools `board_cards`, `board_card_add` and siblings, on
  every chat lane (`chat_tools/chat_lane_scope.py:389`). Fork features importing it: realm-families
  (`board_sync.py` 371, the boards family), realm-sync (`drift.py`, `publish_scans.py`), realms
  (`realm_revert*.py`, `realm_rekey.py`), workspace-admin (`workspace_template.py:166-178`,
  `workspace_manage.py:138-155`), console (`hud/ambient.py:36-60`, a per-turn open-card count),
  serve-process (`boot.py:129-150`, the snapshot fingerprint).
- what already does the job: the Work boards are what Mission Control's board drawer shows and what agents claim
  from (`work_row`, `runtime.work.*`); upstream ships `todo` (in the fork's lane, `harness_toolset.py:34`) for
  an agent's own follow-ups, and kanban. The board tool's own header says the cards are "advisory ... planning
  state only and never start tracked work".
- what a user loses: the agent tools for cards; `harness board`; the boards family in realm sync and revert; the
  HUD line counting open cards. No screen in Eternia, by the count above. Existing card files are left on disk
  (no legacy conversion).
- pieces still needed: none. Small edits where it is read: the template stops copying a board (est. -15), the
  workspace scan drops the board arm (est. -20), the HUD drops its digest (est. -30), the fingerprint drops the
  board tree (est. -25), the realm family table loses one family.
- go: 2,301 + `rpc_methods/board.py` 372 + CLI 187 + `board_sync.py` 371 + est. 90 = about 3,300 / survive 0.
- rides: its files do not move (board is already in its folder); the realm part rides
  `RT-END-REALMS-SPLITS-...` or its own row; the RPC part `RT-END-THE-RPC-METHODS-...`.
- owner question: "The Mission Board (cards agents can add) has no screen in Eternia any more; the Work queues
  replaced it. Delete it, and let agents use the Work rows and their own todo list?" Recommend yes, after the
  Launcher confirms no caller on its main.

#### discussions — KEEP (4,794 lines)
- Eternia calls 14 `runtime.discussion.*` methods and two pushes. The room engine is upstream's (hosted rooms,
  8,951 lines; `tui_gateway/hosted_room_driver.py:21` and `gateway/hosted_room_discussion.py:28,112` import the
  fork's limits and admission). The fork adds what upstream lacks: tables and presets, members that are fork
  agent instances with native turns, the RPC surface. State sweep X1/X2 judged its stores needed. Two small
  items from earlier reads stay open: the attempt store's terminal cache against the turn journal (X2 / T13),
  and the QA sleep in `discussions/native.py:182` (about 15, `PLAN_SWEEP.md` §4).

#### workspace-admin — KEEP: the realm and workspace lists Eternia manages (18 methods); no upstream form. Loses est. 35 lines if the Mission Board goes.

#### launcher-supervision — KEEP (1,358 lines), one owner note
- It supervises Eternia and a handed-over game, not an agent turn, so the "no supervisor around a turn" rule
  does not reach it; the Launcher depends on it (the `launcher_beat` op, the play-session handback). It is a
  daemon by design (`policy.py` `on_tick`, `watchdog.py`). Nothing upstream. If "daemonless" is meant to cover
  this too, that is a product decision about who restarts Eternia, not a cut I can scope.

---

### Ranked table (by lines that go)

| Feature | Lines today | Lines that go | Lines that survive, where | Verdict | Rides | Wire loss |
|---|---|---|---|---|---|---|
| work-batches (whole package) | 3,139 (map: 1,942) | 3,330 whole delete; or 2,745 keeping the gate | 0; or about 575 (`land`, `approve`, gate, lander) in work | WHOLE DELETE, or DELETE MOST (owner) | before A, with the work drop row | y: `runtime.batch.*` (all, or all but `land`/`approve`) |
| board (Mission Board) | 2,301 | about 3,300 with RPC, CLI, realm family | 0 | WHOLE DELETE candidate (owner) | files do not move; realm and RPC rows | y on paper (0 Dart callers): `runtime.board.*` |
| builds | 2,024 | about 1,780 + 1,040 in running-work | 243 (`flutter_argv.py`) to chat-tools | DELETE MOST (owner) | before C | y: `build` rows, `build.*` events, restart |
| dispatch-records | 3,223 | about 2,180 | about 1,040, as turn rules and history markers (D, E, upstream-doors) | WHOLE DELETE as a feature | before C; D2/D3 row cuts part | y: `dispatches.settled`, delivery fields |
| dispatch | 4,266 | about 2,150 | about 2,100: 650 the send, 1,450 roster and thread reads | DELETE MOST | before C; 3 RT-SM rows cut about 700 | y: dispatch row fields, clarify token |
| dispatch-delivery | 2,545 | about 1,800 to 1,950 | runner 453 and est. 130 to turn-engine | WHOLE DELETE as a feature | before C; N1 and D2 rows cut about 1,300 | y: `deliveries.changed`, status counters |
| row-turns | 960 | about 670 | est. 90 `queue_turn` in turn-engine, est. 40 in work | WHOLE DELETE as a feature | before A (goal loop part with G1, D) | n (goal-loop behaviour only) |
| running-work | 6,161 | about 240 own (cron lanes) + follows | the rest | KEEP, has cut rows | before C | y if cron lanes go: `cron_job` kind |
| course | 713 | 0 here; 141 in rpc-methods | 713 | KEEP | A moves it | y on paper: `runtime.course.*` |
| work-schedules | 695 | est. 45 (batch action) | the rest | KEEP (owner-ruled) | A | only with batches |
| subagents | 1,784 | about 30 (has row) | the rest | KEEP | C | n |
| work (boards) | about 10,400 | about 200 (has row) | the rest | KEEP, has cut rows | A | n |
| discussions | 4,794 | about 15 | the rest | KEEP | does not move | n |
| shared-chats | 1,063 | 0 | all | KEEP | A | n |
| workspace-admin | 2,172 | est. 35 with board | the rest | KEEP | landed | n |
| launcher-supervision | 1,358 | 0 | all | KEEP | does not move | n |

Sum of the candidate deletes: about 15,000 to 15,800 lines (dispatch family about 6,200, batches 2,745 to 3,330,
board about 3,300, builds about 2,820, row-turns about 670, cron lanes about 240), of which about 2,300 already
have READY rows (the dispatch RT-SM rows about 1,900, report 9's batch tracking about 415).

Consequences for the move plan: landing C should not create `dispatch_records/` or `dispatch_delivery/`, and
landing A should not create `row_turns/` or (in either batch variant) a `work_batches/` of more than the two
landing verbs. One new small home is needed instead: the single `queue_turn` / `forge_delivery_turn` pair beside
the send queue and its runner (turn-engine, landing D), which today is written three times in three features.

Owner questions, in order of size:
1. A request to another agent is a normal queued message in that agent's chat, with one reply message back; no
   request record. (Recommend yes, with the 60-line reply, after the Eternia task for the settled read.)
2. Batches: keep only the gated landing, or the whole planned run, or nothing. (Recommend keep only the landing
   and its gate now.)
3. The Mission Board has no screen; delete it. (Recommend yes after the Launcher confirms.)
4. The build tracker is Flutter-only and partly for Eternia's own team; cut the detected and announced builds
   and the tick. (Recommend yes.)
5. Upstream cron rows in "running now", for a gateway nobody starts. (Recommend cut.)
6. A cold chat is not woken by a finished background job until its next turn. (Recommend accept; it removes the
   last of the delivery drain.)


# Appendix O. Whole-feature deletes: chats and turns

Helper output, unedited.

## P3b: whole-feature delete scoping, the chat and turn features

Read-only read of a hermes-agent checkout at `d87baca04e` (work/ code from the slice-1 copy).
Line counts are `wc -l` over each final feature's production paths as the map assigns them
(`fork-features.yaml`, parts folded into their "Final feature" id; script `dup/p3/ff.py`).
"Eternia-called" is from `docs/agent-runtime-harness/reference/eternia-callers.json`; where I also grepped
the EterniaLauncher checkout (it is on this machine) I say so.
"Fork line in an upstream file" = a call site inside a file of `upstream_manifest.txt`; removing it returns the
file toward upstream's text. I list those sites but propose no other upstream edit.

---

### Strong candidates

#### session-recovery — DELETE MOST (keep about 60 of 770 lines, none of them in this feature)
- does: "Tells a client how to recover a gateway session after a drop or a crash: whether a turn ran, where to
  replay from, what history to deliver." 8 files, 770 lines, all under `agent_runtime/chat_turn/engine/gateway/`:
  `session_execution.py` 230, `recovery_history.py` 116, `contracts_recovery.py` 107, `session_recovery.py` 96,
  `recovery_history_delivery.py` 96, `session_retirement.py` 69, `inflight_recovery.py` 41, `execution_result.py` 15.
- who calls it: no `runtime.*` method, no CLI verb. It registers four methods on upstream's TUI gateway
  (`serve/rpc/gateway_extensions.py:48-53`): `session.recover`, `session.recovery.history`,
  `session.recovery.inflight`, `session.retire`. **No production code calls any of the four**: grep over
  `agent_runtime/`, `hermes_cli/`, `plugins/`, `gateway/`, `tui_gateway/` finds only the registrations, the
  contract catalog and tests; EterniaLauncher's Dart has none of the four names, nor `expected_execution_id`, nor
  `native_execution`. The record itself (`native_execution:<id>` in SessionDB `state_meta`) is only written when a
  caller passes `execution_id` on `prompt.submit` (`session_execution.admit`, :51-54 pops the record and returns
  when it is absent). The fork's only `prompt.submit` caller (`chat_turn/engine/operator_gateway_turn.py:81`)
  passes none. So every function below runs its "no record" arm in production:
  13 fork lines in upstream files reach it through the `chat_turn` door: `tui_gateway/methods_prompt.py:665`
  (`submitted`), `:687` (`rejected`), `:846` (`admit`), `:1011` (`uncertain`); `tui_gateway/server.py:569`
  (`publish`); `tui_gateway/methods_session_interrupt.py:83` (`exact_interrupt_reply`);
  `tui_gateway/session_lifecycle.py:19` (`control`), `:734` (`discard_history`);
  `tui_gateway/session_reaper.py:227` (`holds_session`), `:276` (`prune_history`);
  `tui_gateway/methods_session.py:2193` (`checkpoint`); `tui_gateway/compute_host.py:31` (`control`,
  `host_interrupted`, `host_turn_adopted`, `host_turn_persisted`), `:236` (`handle_observe`).
  Fork importers: `chats/sessions/conversations/in_process_peer.py:281` (`serving_worker`),
  `chats/sessions/conversations/worker_permissions.py:123` (reads `session["native_execution"]`, always empty),
  `chat_turn/engine/gateway/compute_model_selection.py:3` (`control`).
- what already does the job: this answers the queued read `RT-SM-THE-NATIVE-EXECUTION-RECORD-IS-READ-BEFORE-THE-TURN-PIPELINE-MOVES`
  (sweep T13, "could not establish which callers need it; group-chat attempts recover through it"). They do not:
  a discussion attempt recovers from the turn journal (`discussions/native.py:128-166`, `_journal_answer` reads
  `context.journal(session_id, native_id)`), never from `native_execution`. Whether a turn ran: the turn journal
  (`chat_turn/engine/mission_chat_turns/reads.py:49`, states in `states.py`) and the three-layer duplicate refusal
  the sweep verified (send queue, journal, SessionDB `has_platform_message_id`). Where to replay from: upstream's
  own `session.events.since` and replay ring (`tui_gateway/methods_session.py:2177`, `tui_gateway/event_replay.py`).
  What history to deliver: upstream `session.resume` / SessionDB transcript read
  (`persistence/conversation/messages.py` `read_transcript`), and for Eternia `runtime.persona.chat.history`.
  Releasing an idle session: upstream's reaper and `gateway/session_retirement.py` (`retire_at_idle`,
  `retire_closed`).
- what a user/Eternia loses: nothing they can reach today. Wire (TUI-gateway protocol, not `runtime.*`, no Eternia
  caller): the four methods above, the `execution_id` param of `prompt.submit`, `expected_execution_id` on
  `session.interrupt` and the compute-host `interrupt` frame, the `execution_id` stamped on events, the
  `native_execution` field of a compute-host turn frame.
- the few pieces a consumer still needs:
  - `handle_observe` + `OBSERVABLE_METHODS` (`session_recovery.py:10-32`, 23 lines): the compute-host child's
    `observe` frame also answers `eternia.subagents.*` (`agents/subagents/compute.py:30`). Moves to subagents
    (final feature subagents), list cut to the five `eternia.subagents.*` names plus `session.events.since`.
  - `checkpoint`, `_epoch`, `serving_worker` (`recovery_history.py:45-83`, about 38 lines): the worker generation
    folded into the replay epoch for the in-process peer. Used by `session.events.since`
    (`tui_gateway/methods_session.py:2193`) and `in_process_peer.py:281`. Moves beside the in-process peer
    (operator-turn / chat-wire). If nobody calls `session.events.since` on an in-process peer (I found no fork
    caller), these go too and the fork line at `methods_session.py:2193` returns to upstream's `event_replay` read.
  - `control` (`session_execution.py:28-30`, 3 lines): a per-session lock used by
    `compute_model_selection.py` and two fork lines. Moves into `compute_model_selection.py`.
- lines that go vs survive: about 705 go; about 64 survive, moved (23 to subagents, 38 beside the in-process peer,
  3 into `compute_model_selection.py`). Plus the six `tests/tui_gateway/test_native_*` files and 10 of the 13
  fork lines in upstream files.
- rides: before landing D (D would move all 8 files to `agent_runtime/session_recovery/`); the final feature
  `session-recovery` then has no file and drops out of the 90. The read row `RT-SM-THE-NATIVE-EXECUTION-RECORD-…`
  closes with "cut" and becomes this delete.
- owner question: none user-visible. One check before cutting: confirm no device or phone client outside these
  two repos speaks `session.recover` (docs/downstream/native-recovery-repairs-2026-09-26.md built it for the
  "native" client surface; I found no caller left).

#### chat-live-log — WHOLE DELETE (1,281 lines; about 35 rewritten in consumers)
- does: "Keeps a live, greppable mirror of each chat on disk." 5 files, 1,281 lines:
  `agent_runtime/chats/live_log/chat_live_log/` `files.py` 370, `backfill.py` 272, `lines.py` 237, `writes.py` 225,
  `__init__.py` 177. One JSONL file per chat under `<head-home>/chat_live_logs/`, with its own claim, atomic
  publish, rotate, replay-dedupe index and backfill-from-SessionDB walk.
- who calls it: no RPC, no CLI verb, not Eternia-called. One reader: the agent tool `agent_chat_log_path`
  (`running_work/dispatch/agent_chat/threads.py:266-360`, schema `schemas.py:223`, registered
  `tools/agent_chat_tool.py:198`), which hands a head agent the file path. Three writers:
  `chat_turn/engine/turn_pipeline/chat_history_writes.py:490` (each persisted row),
  `chat_turn/engine/mission_chat_steer.py:301` (a steer), `agents/identity/progress.py:274` (tool start/finish).
  One unrelated borrower: `devices/media_handles/scope.py:296` uses `capture_chat_live_log_root()` only to learn
  the head home.
- what already does the job: the transcript in SessionDB. The package's own docstring says why it exists:
  "the transcript lives in SessionDB, which no agent tool can grep", and that it is *less* complete than
  SessionDB while a turn runs ("NOT mirrored as they happen: the runtime's non-final rows … `run_agent` writes
  those straight to SessionDB"). Upstream reads: `persistence/conversation/search.py:109` `search_messages(query,
  session_ids=…, limit, offset)` and `persistence/conversation/messages.py:1286` `read_transcript_page`; upstream's
  agent tool over them is `tools/session_search_tool.py`. The fork's own bounded reader already exists:
  `devices/peer_directory.py:253` `read_chat_lane_tail` (behind `agent_chat_open` and `peer.thread.read`), with
  the lane guard that keeps a head inside its shared threads.
- what a user/Eternia loses: no Eternia wire. An agent loses the tool `agent_chat_log_path` (a file it can
  `grep`/`tail` with file tools) and the compact tool start/finish lines in that file. It keeps
  `agent_chat_open`, which would gain a search and a page argument.
- the few pieces a consumer still needs:
  - `agent_chat_open` grows `query` and `before` (est. 25 lines in `peer_directory.read_chat_lane_tail` and
    `threads.py`/`schemas.py`), calling `search_messages(query, session_ids=[lane sessions])` and
    `read_transcript_page`. Same lane guard, so no new reach.
  - `devices/media_handles/scope.py:292-299` `_live_log_root` (8 lines) reads
    `chat_session_scope.resolve_process_chat_scope().head_home` directly (the second rung of
    `files.py:86-117`'s own ladder), est. 6 lines changed.
  - The three writer call sites are deleted (about 30 lines with their try/except).
- lines that go vs survive: 1,281 go; 0 survive. Also `agent_chat_log_path` (about 95 in `threads.py`, 35 in
  `schemas.py`, 8 in `tools/agent_chat_tool.py`) and `tests/agent_runtime/test_chat_live_log.py`,
  `test_agent_chat_log_path.py`. Files already on disk are left (no legacy clean-up).
- rides: before landing E (E would move the package to `agent_runtime/chat_live_log/`). Supersedes the
  DEFERRED row `RT-SM-THE-LIVE-LOG-AND-WORKER-CONVERSATIONS-KEEP-NO-COPY-OF-THE-TRANSCRIPT` (sweep C12 wanted
  about 600 of 1,280 cut and "a timing read first"; the whole delete needs no timing read because the write path
  is gone). Its three writer sites are in files D moves, so cut before D or right after it.
- owner question: an agent can no longer `tail` a teammate's thread as a file; it searches and pages the thread
  through `agent_chat_open`. Recommend: delete (the 2026-08-03 ask predates reading SessionDB through a tool).

#### workspace-checkpoints — DELETE MOST (keep 20 of 705), but only together with the chat-undo decision
- does: "Takes a workspace's file checkpoint each turn so a reviewed restore can put the files back." 3 files, 705
  lines in `agent_runtime/chats/history/`: `checkpoint_reviewed_restore.py` 594, `turn_checkpoints.py` 91,
  `checkpoint_config.py` 20.
- who calls it: no RPC or CLI of its own. Taking the checkpoint is **upstream's**:
  `agent/checkpoints/manager.py:1072` `ensure_checkpoint`, with upstream's agent-write ledger (`:972`
  `record_agent_write`) and safe restore (`:1279` `restore(…, safe=)`, `:1006` `_safe_restore_plan`, which skips
  a file the user hand-edited). The fork adds three things: (1) `ReviewedRestoreMixin`, which upstream's
  `CheckpointManager` inherits by a fork line (`manager.py:69`, `:900`): preview with a revision pin,
  per-file selection, durable receipts, resume/rollback after a crash, pinned backup checkpoints, reversal;
  (2) `TurnCheckpointRecorder`, hung on `manager.history_observer` (fork lines `manager.py:936`, `:1000`,
  `:1650`, `:1710`; set at `chat_turn/engine/operator_turn_agent.py:141-148`): which turn changed which file,
  with the diff; (3) `checkpoint_constructor_kwargs` (`operator_agent_build.py:24`,`:50`): config → `AIAgent`
  kwargs. Every caller of (1) and (2) is chat-undo (`operator_undo.py`, `operator_redo.py`,
  `operator_checkpoints.py`, `operator_turn_changes.py`, `operator_history_recovery.py`, `undo_record.py`), plus
  `agent/checkpoints/maintenance.py:17`,`:203` (`release_expired_restore_checkpoints`, fork line).
- what already does the job: upstream `rollback.list` / `rollback.restore` / `rollback.diff`
  (`tui_gateway/methods_tools.py:1155`, `:1167`, `:1208`): list, safe whole-tree or one-file restore that also
  rewinds the newest turn, and a diff against a checkpoint. `agent/checkpoints/undo_hint.py`
  (`checkpoint_taken_at`, `rollback_rewinds_newest_turn`) ties a checkpoint to a turn by time.
- what a user/Eternia loses if (1) and (2) go: see chat-undo; nothing reads them but chat-undo.
- pieces still needed: `checkpoint_config.py` (20 lines) moves into `operator_agent_build.py`'s feature
  (operator-turn): without it an operator agent takes no checkpoint. `agent_write_evidence` (5 lines,
  `checkpoint_reviewed_restore.py:110-113`) is called by a fork line inside upstream's `record_agent_write`; with
  attribution gone that line returns to upstream's own ledger entry.
- lines that go vs survive: 685 go; 20 survive in operator-turn. Plus 7 fork lines in
  `agent/checkpoints/manager.py` and 2 in `maintenance.py`, and `tests/tools/test_checkpoint_*_downstream.py`.
- rides: before landing E; cannot land before chat-undo's thin variant (below).
- owner question: same as chat-undo.

#### chat-undo — KEEP as it is, or DELETE MOST (keep about 120 of 1,458) if the owner takes upstream's undo
- does: "Undoes, redoes or rewinds an operator chat, restoring its file checkpoint." 10 files, 1,458 lines in
  `agent_runtime/chats/history/`: `history_controls.py` 327, `operator_history.py` 327, `operator_undo.py` 223,
  `operator_checkpoints.py` 169, `operator_redo.py` 158, `operator_turn_changes.py` 123,
  `operator_history_recovery.py` 60, `undo_record.py` 35, `__init__.py` 22, `history_cancellation.py` 14
  (and `history_recovery.py` 34, which the map files under chat-history).
- who calls it: Eternia-called, 19 methods in `rpc_methods/operator_history.py` (136 lines):
  `runtime.operator.conversation.` `undo.preview|apply|status|recover`, `redo.apply|available`,
  `history.preview|apply|status|origin|pending|cancel_unapplied`, `checkpoints`,
  `checkpoint.preview|restore|status|recover`, `turn.changes`. I grepped EterniaLauncher: an undo review
  (`eternia_agent_chat/lib/history_controls/undo_review.dart`), a redo review panel
  (`panel/agent_chat_redo_review.dart`) and the adapter (`eternia_hermes_adapter/lib/src/operator_conversation/history.dart`)
  call them. One fork importer outside: `chat_turn/engine/chat_turn_reservations.py:386`
  (`pending_history_operation`, a send is refused while a history operation is unfinished).
- what already does the job (in part): upstream `session.undo` (`tui_gateway/methods_session.py:1901`: rewinds
  the last real user turn and returns the checkpoint hint), `rollback.restore` (`methods_tools.py:1167`: safe
  restore + rewind of the turn that made the checkpoint), `rollback.list`, `rollback.diff`, `session.branch`
  (`methods_session.py:2052`) and `prompt.submit`'s `truncate_before_user_ordinal|message_id|row_id`
  (`methods_prompt.py:836-845`: edit-and-resend). The fork already uses upstream's rewind
  (`history_controls.rewind_user_turn` runs `plan_user_turn_rewind` + `rewind_in_transaction`).
  What upstream does not have: **redo**; a **preview pinned by revision** with per-file selection; **receipts and
  resume** when the serve dies between the file restore and the chat rewind (`UndoState`, `_transition`,
  `recover_operator_undo`, the history fence); **per-turn attribution** of file changes (`turn.changes`).
  This is sweep C10/C11, judged "needed: a destructive multi-store step".
- what a user/Eternia loses in the thin variant: Redo; the review sheet's exact file list and conflict reasons
  before Undo (upstream skips hand-edited files and reports after); "recover an interrupted undo"; the per-turn
  "files changed" read. Wire: `redo.apply`, `redo.available`, `undo.preview` (or a weaker one from
  `rollback.diff`), `undo.status`, `undo.recover`, `history.status|origin|pending|cancel_unapplied`,
  `checkpoint.preview|status|recover`, `turn.changes`; the remaining five change shape.
- thin variant, concretely: `undo.apply` → the chat's in-process gateway `rollback.restore {hash: newest, all:
  false}` (files + rewind in one upstream call) or `session.undo` when the turn made no checkpoint;
  `checkpoints` → `rollback.list`; `checkpoint.restore` → `rollback.restore`; `undo.preview` → `rollback.diff`;
  `history.apply` → `session.branch` / a resend with `truncate_before_row_id`. Est. 120 lines beside
  `rpc_methods/operator_history.py`, using the existing `_gateway_call(actor.peer, …)`
  (`chat_turn/engine/operator_gateway_turn.py:81`).
- lines that go vs survive: keep: 0 go. Thin: about 1,340 of 1,458 go here, 685 in workspace-checkpoints, about
  80 of 136 in `rpc_methods/operator_history.py`, `history_recovery.py` 34 and the fence read at
  `chat_turn_reservations.py:386`; about 120 new. `update_session_meta`, `get_resume_message_watermark`,
  `display_history_through` (`history_controls.py:108-143`, 36 lines) lose their other caller when
  session-recovery goes.
- rides: before landing E either way (E moves all of `chats/history/`). No RT-SM row cuts it.
- owner question: Undo today is a reviewed, resumable, redo-able command Eternia has screens for. Upstream's
  undo is one step, no redo, no preview. Recommend KEEP for now and file the thin variant as an owner decision
  with an Eternia task; it is the only feature in this set where the fork's state machine buys something a
  user sees and upstream lacks.

#### chat-questions — DELETE MOST (keep 145 of 1,059, plus about 70 rewritten in turn-engine)
- does: "Keeps an agent's open questions to the operator, from the turn that asks to the answer bound back to
  its thread." 3 files, 1,059 lines: `chats/sessions/persona_chat_continuity/clarify_tickets.py` 472,
  `clarify_index.py` 442, `chat_turn/engine/mission_chat_clarify.py` 145.
- who calls it: Eternia-called `runtime.chat.clarify.dismiss` (`chats/live_log/chat_verbs/clarify_dismiss.py`,
  113, chat-verbs); Eternia reads `clarify_token` and `clarify_request` on turn payloads and chat reads (grepped
  EterniaLauncher: 6 and 1 sites; it does not read `clarify_binding`). CLI `harness mission-chat
  clarify-tickets` (no Eternia caller; `hermes_cli/harness_parts/persona/chat_tickets_commands.py:37-76` and `:187-273`, about 127 of 323).
  Fork importers of the ticket store: `turn_pipeline/chat_request.py:217-324` (mint, resolve, settle),
  `clarify_waiting.py:36` (is a question waiting), `chat_turn.py:322`, `mission_chat_turn_resolvers.py:117`
  (dismissal note), `mission_list.py:47` and `persona_chat_history/summary.py:117` (scan for open ones),
  `clarify_dismiss.py:93`. Of the capture: `agents/identity/persona_runtime.py:138`.
- what already does the job:
  - The question itself is in the turn journal: the asking turn's record keeps
    `auxiliary_result.clarify = {question, choices}` (`clarify_waiting._asking_turn_question`, :66-76;
    `discussions/native.py:149-155` already reads "is this attempt waiting on a question" from exactly that).
  - "Open" is derivable: `clarify_waiting.py`'s own header states "an open ticket is always its chat's newest
    turn" (any later turn in the chat settles it, `_settle_mission_chat_clarify_binding`'s tokenless arm). So
    "a question waits in chat X" = X's newest journal record has a non-empty `auxiliary_result.clarify`
    (`mission_chat_turns/reads.py` `mission_chat_turn_records`), then the existing `clarify_question_moved_past`.
  - The index is already ruled redundant: sweep C3, row `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY`.
  - Upstream's clarify (`tools/clarify_tool.py:115`, `approval/clarify_gateway.py:49-107`) is NOT a replacement
    for the capture: it blocks the agent thread on a human answer. The fork's lane ends the turn with the
    question as its reply (`MissionChatClarifyCapture`), which is the stateless shape the owner's rules want.
- what a user/Eternia loses: the CLI verb `mission-chat clarify-tickets`; the turn report's `clarify_binding`
  block (`bound_via`, `rebound`, `overrode_session_id`: an adoption metric, not read by Eternia); a parent
  agent answering with only a token and a wrong or missing `session_id` is no longer re-routed by the token.
  Wire kept by name: `clarify_token` (its value becomes the asking turn's `client_message_id`),
  `clarify_request`, `runtime.chat.clarify.dismiss`.
- pieces still needed:
  - `mission_chat_clarify.py` (145) stays, moves with turn-engine/operator-turn (it is a per-turn capture, no
    store).
  - `waiting_clarify_ticket` / `waiting_clarify_question` rewritten over the journal (est. 40 lines in
    `clarify_waiting.py`, replacing 45).
  - Dismiss: one durable mark. Est. 30 lines: `clarify_dismiss.py` writes `clarify.dismissed_at` onto the asking
    turn's journal record (it already appends the `CHANGE_KIND_CLARIFY_DISMISSED` event); the next turn's
    dismissal note (`take_dismissal_note`) reads and clears that mark.
  - Token → thread for an agent parent: `agent_chat_send` with a `clarify_token` resolves it as "the chat whose
    newest turn has this id" (est. 15 lines in `chat_request._resolve…`), or the token arm goes and the
    parent's thread default applies. Owner question below.
- lines that go vs survive: 914 go (tickets 472, index 442); 145 survive; about 85 rewritten. Also about 130 of
  `chat_request.py:173-330`, the CLI verb (about 127) and its parser lines, the `persona_chat_clarify_tickets` re-key
  entry (`realms/rekey/realm_rekey.py:138`).
- rides: tickets and index are in files E moves; cut before E. The callers in `chat_request.py` move in D; cut
  before D or as D's first commit after. Widens the READY row `RT-SM-CLARIFY-…` from "the index" to "the index
  and the ticket store".
- owner question: should an agent's answer carrying only a clarify token still be routed to the asking thread?
  Recommend yes, via the journal lookup (15 lines), so nothing a user sees changes.

#### long-tool-calls — DELETE PART (about 430 of 1,566 go; the rest has cut rows)
- does: "Carries a tool call that outlives its turn: promotes it, wakes the chat when it ends, relays its
  progress." 4 files, 1,566 lines in `agent_runtime/chat_tools/`: `long_tool_calls.py` 575, `mcp_progress_relay.py`
  463, `mcp_job_wake.py` 448, `fork_completion_events.py` 80.
- who calls it: no RPC of its own (promotion and cancel are reached through chat verbs). Fork lines in upstream
  files: `tools/registry.py:23-24`, `:1049-1051`, `:1079`; `tools/mcp/connection.py:34-35`, `:240`, `:1033`,
  `:1042`, `:1091`; `tools/mcp/handlers.py:32`, `:749`, `:780`. Fork readers: `chat_turn/engine/live_turns.py:404`
  (`snapshot_by_tid`) → `tool_heartbeat.py:107-130` (`progress_*` fields of the fork's `tool.progress` beat).
- what already does the job:
  - **MCP progress is upstream's now.** `mcp_progress_relay.py`'s header says "hermes' MCP client sent no
    `_meta.progressToken`"; that is no longer true. Upstream: `tools/mcp/handlers.py:753-758` reads
    `current_tool_progress()` and passes `_on_progress` to `_call_tool_racing_stdio_death` (`:512-526`, "a
    progress callback makes the SDK send `_meta.progressToken`"); `tools/context.py:45-49`, `:468-511` puts it
    on the agent's `tool_progress_callback` as a throttled `tool.progress` event; the gateway emits it
    (`tui_gateway/tool_progress.py:396`, contract `tui_gateway/contracts/events.py:522`). The fork runs a second
    token, a second tee on the same session and its own record store beside it.
  - Waking a chat when background work ends is upstream's `completion_queue` and notification poller
    (`tui_gateway/session_notifications.py:895-925`); the fork already posts its two event types onto that queue
    (`fork_completion_events.py`), so `long_tool_calls.py` and `mcp_job_wake.py` are not copies of upstream.
    Upstream has no "promote a foreground call past a threshold" (owner ruling 2026-10-18) and no MCP job wake
    (owner ruling 2026-10-03); those stay.
- what a user/Eternia loses if `mcp_progress_relay.py` goes: the `progress_*`, `expected_ms`,
  `seconds_since_progress` fields on the fork's 5 s `tool.progress` beat (that beat already has a deferred cut
  row, `RT-SM-THE-SERVE-PUSHES-NO-5-S-BUSY-OR-TURN-PROGRESS-BEAT`), unless the turn's frame emitter maps
  upstream's `tool.progress` event into them (est. 20 lines in `chat_frame_emitter.py`); and reset-on-progress:
  a server's `tool_timeout` treated as an idle bound that each progress report restarts
  (`adopt_progress_timeout` :270-294, `instrument_session` :350-394).
- pieces still needed: if reset-on-progress is wanted, about 90 lines of `mcp_progress_relay.py` stay
  (`_resolve_cap`, `adopt_progress_timeout`, the timeout half of `instrument_session`), fed by upstream's
  progress callback instead of the fork's own token. Otherwise 0.
- lines that go vs survive: `mcp_progress_relay.py` 463 go (or 370 with reset-on-progress kept), minus about 20
  new; `long_tool_calls.sweep_orphaned_rows` and `_wake_event_from_row` (:357-425, 69 lines) go by the owner's
  ruling already on `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` (L1+L2, which also folds
  the two background-row writers into one, about 300). Survive: about 1,100 (promotion, job wake, the event
  table).
- rides: big-features says no landing moves `chat_tools/` (only plugin uses arrive in A) and the split to
  `agent_runtime/long_tool_calls/` is its own row after A; cut before that row so the relay never moves. 6 of the
  12 fork lines in upstream files go.
- owner question: keep "an MCP call that reports progress does not time out while it keeps reporting"?
  Recommend keep (90 lines); the launcher QA server's 5-minute rebuild depends on it.

#### The settle push (outbox and 1 s pusher) — WHOLE DELETE on an owner decision (about 1,100 lines); belongs to live-turn / serve-process / rpc-methods
- does: after every direct send, writes a settle record and re-pushes a `turn_settled` frame every second until
  the client acks. `serve_process/settle_push.py` 284 (serve-process), `chat_turn/engine/chat_turn_settles.py`
  635 (live-turn), `rpc_methods/settles.py` 81, `serve_process/queued_turn_origin.py` 179 (device-sink table).
- who calls it: Eternia-called `runtime.settles.list`, `runtime.settles.rearm` (entry
  `hermes-connection.undelivered-replies`); frame `turn_settled`, op `settle_ack`, event `settle_acked`; CLI
  `harness serve settles`, `harness serve settles rearm` (no Eternia caller). Fork readers of the record:
  `work/boards/work_store/persona_turn.py:360` and `:373` (slice-1 copy).
- what already does the job: scoped in `dup/out/9_work_engine_consumers.md` (d) and sweep T4; not redone. The
  turn journal (`mission_chat_turn_record(session_id, client_message_id)`,
  `chat_turn/engine/mission_chat_turns/reads.py:49`) and the event journal's `persona_chat.turn_ended`
  (`vocabulary/event_contracts.py:220`), replayed by cursor through `runtime.events.after` (Eternia-called,
  entry `hermes-connection.event-plumbing`). Upstream keeps no outbox.
- whole-delete variant: Eternia stops acking and instead (1) reads `runtime.events.after` from its cursor on
  reconnect and while connected, (2) for one turn asks `runtime.chat.turn.resolve` (Eternia-called today,
  `hermes-connection.conversations`), which answers from the journal. The two fork reads in `persona_turn.py`
  call `mission_chat_turn_record`.
- pieces still needed: the outcome parsing other code imports from `chat_turn_settles.py` (the
  `refusal_class`, `fix_hint`, `summary`, `provider_refusal`, `person_row_id`, `reply_row_id` fields, :88-135,
  est. 60 lines) moves onto the `turn_ended` event payload or the journal record; the goal hook
  (`settle_push.py:98-126`, 37 lines) follows chat-goals below.
- lines that go vs survive: about 1,100 go (150 pusher/ack, about 575 of `chat_turn_settles.py`, 81, the sink
  table, the CLI verb); est. 60 survive in chat-turn's record.
- rides: `chat_turn_settles.py` moves to live-turn in landing C; `settle_push.py` already sits in serve-process.
  Row `RT-SM-THE-SETTLE-PUSH-OUTBOX-IS-DECIDED-AGAINST-THE-EVENT-JOURNAL` is DEFERRED until after D. To make
  it a delete that never moves, the owner decision and the Eternia task would have to come before C.
- owner question: Eternia learns a turn ended by reading the event journal and the turn, not by an acked push.
  Recommend delete, with the Eternia task first (wire: `turn_settled`, `settle_ack`, `settle_acked`,
  `runtime.settles.list`, `runtime.settles.rearm`).

#### chat-goals — DELETE MOST on an owner decision (keep about 330 of 879)
- does: "Keeps a chat's standing goal going: sets it, judges each turn against it, continues until it is met."
  4 files, 879 lines: `chat_turn/engine/chat_goal.py` 360, `chat_goal_loop.py` 204, `operator_gateway_goal.py` 115,
  `chats/sessions/mission_goals.py` 200.
- who calls it: Eternia-called `runtime.chat.goal.set|status|pause|resume|clear` (`rpc_methods/chat_goal.py`,
  66). Fork: `work/boards/work_store/goal_turns.py` (401, the until-done Work run),
  `serve_process/settle_push.py:103-126` and `queued_turns.py:98-119` (the 15 s parked-goal waker),
  `chat_turn/engine/operator_gateway_door.py:224-241` (swallows upstream's continuation turn).
- what already does the job: scoped in `9_work_engine_consumers.md` (e); not redone. Upstream runs the whole
  loop: state and judge `hermes_cli/goals/manager.py:1149` `GoalManager`; after a turn
  `tui_gateway/prompt_turn.py:412` `_goal_followup_after_turn` and `:505-525` `_run_post_turn_followups`
  dispatch the continuation. The fork lets upstream judge, then answers upstream's continuation turn with an
  empty interrupted one (`operator_gateway_door._empty_turn`) so its own loop can queue the same prompt. The
  path that would run upstream's continuation as a real operator turn already exists (`_deliver`, :246-270).
- note on the map: `mission_goals.py` (200) is not goal continuation. It reads "root goals" (missions) off the
  chat heads for `mission_list.py` and `rpc_methods/instance_history.py`. It stays and belongs with chat-lists.
- what a user/Eternia loses (thin variant): a message queued during a pass waits for one continuation unless
  `_deliver` declines while a send waits; a pass runs on the default budget, not 1,800 s; the running-work
  "checking" row; a goal the judge parked on a timer resumes at the next turn, not by a 15 s clock.
  `runtime.chat.goal.*` is unchanged.
- pieces still needed: the five verbs over upstream's `GoalManager` in the chat's store (`chat_goal.py:66-242`,
  about 130 lines after trimming: `manager`, `_ChatStoreGoal`, `arm`, `wire`, `execute`).
- lines that go vs survive: about 550 go here (`chat_goal_loop.py` 204, `operator_gateway_goal.py` 115,
  `GoalBinding`/`ChatGoalPark` and their stores in `chat_goal.py` about 230), plus the 12-line
  `_is_goal_continuation` arm, 48 in `settle_push.py`/`persona_turn.py`, 22 in `queued_turns.py`, about 385 of
  `goal_turns.py`. Survive: about 130 of `chat_goal.py` and `mission_goals.py` 200.
- rides: `chat_goal*.py`, `operator_gateway_goal.py` and `operator_gateway_door.py` move in D; cut before D.
  `goal_turns.py` moves in A.
- owner question (G1 in the sweep): let upstream's goal continuation run as the turn it already is?
  Recommend yes.

#### chat-heads — KEEP (about 40 legacy lines go)
- does: "Finds which stored session is a chat's head, keeping its row in place: owner, model, the root minted
  before the pointer binds." 4 files, 1,564 lines in `chats/sessions/`: `persona_chat_session.py` 686,
  `persona_chat_durability.py` 374, `chat_heads.py` 355, `chat_list_moves.py` 149.
- why it stays: upstream's SessionDB has session lineage and branching (`session.branch`,
  `tui_gateway/methods_session.py:2052`; `db.lineage`) but no notion of "which agent instance's profile home
  holds this chat" (`chat_heads.py`: per-profile heads, retired holders), no instance tier in the model cascade
  (`persona_chat_session.py:330-523`: chat override > instance > profile, plus the dispatch-lineage tiers), and
  no chat-list change event (`chat_list_moves.py`: `persona_chat.metadata_updated` / `deleted`, which Eternia's
  list push follows; upstream's `hermes sessions rename|delete` reach it by a fork line). The name is
  misleading: "head" here is the profile home a chat lives in, not an undo/branch head.
- what goes: `is_mint_stub_prompt` / `heal_mint_stub_prompt` (`persona_chat_durability.py:204-240`, about 37
  lines) repair a chat "minted before the mint stopped storing" a placeholder prompt: old-install repair, deleted
  under the no-legacy rule, with its two callers (`operator_gateway_session.py:237-239`,
  `persona_chat_history/history_rows.py:507`). Row `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR`
  is the natural carrier.
- lines: 1,564 today, about 40 go, about 1,525 move in E. No wire change.

---

### The rest of the set

Each was read for "could the whole feature go". None can; where a part can, it is named. Per-feature item lists
already exist in `big-features-one-job-read-2026-12-20.md` (agents, characters, chat-turn, turn-engine, chat-tools,
agent-lifecycle) and `midsize-upper-one-job-read-2026-12-20.md` (turn-context, operator-turn, chat-history, chats,
chat-actions, chat-views); I cite them and add only what is new.

#### operator-turn — KEEP, with about 550 more lines that no production path reaches (new)
- does: "Runs one agent turn on upstream's engine under Eternia's per-turn policy." 44 files, 8,099 lines.
- why it stays: it is the seam, not a copy: upstream's `tui_gateway` runs the turn (`prompt.submit`,
  `operator_gateway_turn.py:81`) and this feature supplies the agent build, scopes, budgets and the door around
  `run_conversation`. big-features (turn-engine section): "nothing the fork can call instead".
- new, goes:
  - `chats/sessions/conversations/worker_permissions.py` (159): `bind` returns `None` unless the session's
    `source == "eternia_intelligence"` (:135-147). No production code sets that source (grep over the fork and
    EterniaLauncher: the only occurrence is this comparison; the one turn engine uses `OPERATOR_SOURCE =
    "eternia_operator"`, `operator_gateway_records.py:27`). Its method `eternia.permission.bind` has no caller,
    and the mode it would bind is keyed by `session["native_execution"]`, which nothing sets (see
    session-recovery). So the file and the non-operator arms that gate on `app_functions_enabled` in
    `worker_app_functions.py` (:120-131, :133-190, :207-208, :240, est. 90 of 269 lines) are unreached.
    Consequence to check, not a cut: an operator chat's permission mode is NOT bound here; it rides the operator
    lane's own tool block, so nothing a user sees changes.
  - `process_index.py` (144): its only writer and reader is `native_peer.py:16,140,169,235`, the subprocess peer
    row `RT-SM-NATIVEPEER-WHICH-NOTHING-CONSTRUCTS-IS-DELETED` already deletes (that row asks "confirm whether
    process_index.py has another writer": it has none). `process_evidence.py` (161) keeps only
    `in_process_identity` (est. 25 lines) for `in_process_peer.py:34,222`.
  - Total new: about 159 + 90 + 144 + 135 = about 530, plus NativePeer's own 120 under its row.
- rides: these files arrive in operator-turn in landing D (from chat-actions and chats); cut before D so they
  never move.

#### chat-start — KEEP; its warmup half (1,854 lines) is a latency feature the owner asked for
- 12 files, 3,662: `first_send_start` 456, `open_chat` 683, `persona_open_chat` 374, `home_next_chat` 295, and
  `chat_turn/warmup/` 1,854 (`persona_chat_actor_prewarm` 535, `persona_prewarm` 486,
  `chat_actor_first_turn_request` 325, `prewarm_worker` 239, boot pass 128, outcomes 62, link 59).
  Eternia-called: `runtime.persona.prewarm`, `runtime.persona.instance.open_chat`, `runtime.chat.message` with
  `start`.
- could the warmup go: upstream builds a session's agent off the request thread too (`_start_agent_build`,
  `agent_ready`; `tui_gateway/methods_session.py:317`, `session_registry.py:11-61`), but an operator chat's
  agent is built by the fork's policy (`operator_gateway_door.construct`) and reused only on an exact
  signature and revision match in the fork's resident registry
  (`chats/sessions/persona_chat_continuity/runtime_registry.py`, 606, live-turn; key
  `mission_chat_actor_reuse_key.py`, 203, turn-context). The prewarm exists to fill that registry before the
  first message (measured 3.0-3.6 s → 60-600 ms). Deleting it loses that, by an owner row of 2026-11-23
  (`RT-FU-THE-FIRST-MESSAGE-IN-A-NEW-CHAT-STARTS-WITHOUT-A-THREE-SECOND-WAIT`). Under "daemonless" it is one
  queue thread (`prewarm_worker.py`); sweeps T14 and loop 56 judged it needed.
- structural candidate, NOT scoped here: resident registry + reuse key + warmup + `first_turn_warmup.py` 339 +
  `prewarmed_system_prompt.py` 243 (about 3,250 lines across four features) all exist because the fork decides
  when an operator agent is rebuilt. If the gateway session's own agent (`_sessions[sid]["agent"]`) and its
  reaper were the only residency, most of it would go. That is a design change to the turn engine, needs its own
  read, and I did not verify it.
- owner question: none now.

#### live-turn — KEEP, already has cut rows
- 16 files, 4,608. Holds the settle outbox (`chat_turn_settles.py` 635: see "The settle push" above), the send
  queue (`chat_root_send_queue.py` 335, owner ruling 2026-10-10; upstream's `queued_prompts` are in memory and
  do not survive a restart), the accept receipt (`chat_turn_reservations.py` 579; its settled half is sweep T3,
  row `RT-SM-A-TURN-KEEPS-ONE-RECORD-OF-ITS-STATE`), `live_turns.py` 541, the resident registry 606, the idle
  turn keeper 286 (loop 54, judged needed; `RT-SM-KEEP-WARM-…` folds a second timer into it), wall budget 319.
- goes with decisions above: about 575 (settle push). Otherwise moves in C.

#### One line each
- **turn-engine** (60 files, 13,811) — KEEP, already has cut rows: the send pipeline, journal writes and Eternia's
  protocol-v2 frames; upstream has each step only as private `GatewayRunner` methods (big-features). Its
  `tool_heartbeat.py` (226) is the 5 s beat under `RT-SM-THE-SERVE-PUSHES-NO-5-S-BUSY-OR-TURN-PROGRESS-BEAT`;
  `mission_chat_steer.py`'s `active.json` is T6; about 130 lines of `turn_pipeline/chat_request.py` go with
  chat-questions; `chat_history_writes.py:488-500` goes with chat-live-log. Rides D.
- **chat-turn** (46 files, 9,972) — KEEP: the turn journal is the authority every delete above reads instead
  (sweep T1). Cut rows: `RT-END-CHAT-TURN-AND-TURN-ENGINE-DROP-RE-EXPORT-HUBS-AND-UNREACHED-CODE` (about 0.5k),
  T2. `run_pass_hooks.py` (56) goes with chat-goals' thin variant. Rides C.
- **turn-context** (11 files, 2,341) — KEEP: what the model is told; nothing upstream builds the persona's prompt,
  tail and workspace context. `mission_chat_actor_reuse_key.py` (203) belongs to the structural candidate
  under chat-start. Rides D.
- **agents** (75 files, 13,015) — KEEP, already has cut rows: who an agent is; upstream has profiles, not
  instances, seats or rosters (big-features: "no repeat of `hermes_cli/profiles.py`"). About 0.65k + the 912-line
  reconcile trio under `RT-END-AGENTS-AND-AGENT-LIFECYCLE-DROP-LEGACY-ID-PATHS-AND-OLD-INSTALL-REPAIR`; A5 under
  `RT-SM-THE-DEAD-SEAT-STATE-GOES-…`. `agents/identity/progress.py:270-282` goes with chat-live-log.
- **agent-lifecycle** (40 files, 9,069) — KEEP, already has cut rows: create, copy, retire, edit under review; the
  create reservation machine is sweep A1 "needed". About 0.55k old-install repair under the same RT-END row.
- **characters** (47 files, 10,650) — KEEP, already has cut rows: the character-sheet pipeline, Eternia-called
  (`runtime.characters.*`, 16 methods); upstream has pets, and the pixel steps already call them. About 0.25k
  goes and 0.7k leaves production under `RT-END-CHARACTERS-AND-CHAT-TOOLS-DROP-DEV-EQUIPMENT-AND-UNREACHED-CODE`.
  Whole delete = dropping a product feature; not proposed.
- **chat-tools** (58 files, 11,389 without long-tool-calls) — KEEP, already has cut rows (about 0.4k, same RT-END
  row). Not re-read here.
- **chats** (30 files, 4,727) — KEEP: where a chat's store is and who owns it. Goes:
  `conversations/store.py` + `model.py` (242, sweep C7, dead table, in row `RT-SM-THE-LIVE-LOG-AND-WORKER-…`);
  `history/history_recovery.py` (34) with chat-undo's thin variant; `episode_marks.py` (85) reads chats "opened
  by a Lens Episode before chats recorded owners", an old-install read, est. goes under the no-legacy rule.
- **chat-history** (17 files, 3,459) — KEEP: the curated transcript Eternia reads (`runtime.persona.chat.history`,
  `.content`, `.trace`, search); it reads SessionDB through upstream's store and keeps no second transcript.
- **chat-views** (14 files, 2,928) — KEEP: the Agent Console projection and `turn_audit`, Eternia-called.
- **chat-lists** (10 files, 2,874) — KEEP: chat lists and pages; `clarify_waiting.py` (103) is rewritten over the
  journal with chat-questions. `mission_goals.py` (200) belongs here, not in chat-goals.
- **chat-verbs** (12 files, 1,559) — KEEP: archive, rename, delete, turn-resolve, model controls, Eternia-called.
  `clarify_dismiss.py` changes by about 30 lines with chat-questions.
- **chat-wire** (5 files, 994) — KEEP: what the model receives on the lane, its bounds and redaction.
- **chat-settings** (5 files, 877) — KEEP: standing rule, queued skills, approval and speed controls,
  Eternia-called.
- **chat-mint** (2 files, 690) — KEEP: the one idempotent chat-root mint and the move between instances.
- **chat-media** (6 files, 626) — KEEP: content handles for chat media; no upstream equivalent.
- **speech** (13 files, 2,285) — KEEP: 13 Eternia-called `runtime.speech.*` methods; the engines are ONNX-only by
  an owner licensing ruling (no espeak-ng, no torch), which upstream's local engines are not
  (`speech/synthesis/local.py`: Piper, KittenTTS, NeuTTS; `speech/transcription/local.py`: faster-whisper).
  Already reuses upstream's text normalizer (`speech/synthesis/text_normalize.prepare_spoken_text`,
  `spoken_reply.py:10`) and silence gate (`upstream_doors/transcription.py`). One overlap worth a later read, not
  a delete today: `recognition.py` (224: buffer pushed PCM, re-transcribe for partials, final) has the same
  contract as upstream's `speech/transcription/streaming.py` `StreamingSession.push_audio / on_partial /
  finalize` and `preview.py` `RetranscribeSession`; registering the ONNX engines as an upstream STT provider
  (`agent/transcription_registry.py`) could replace est. 150 lines.

---

### Ranked table (by lines that go)

| feature | lines today | lines that go | lines that survive, where | verdict | rides | wire loss |
|---|---:|---:|---|---|---|---|
| chat-undo + workspace-checkpoints (thin variant) | 1,458 + 705 | about 1,340 + 685, plus 80 in rpc-methods and 34 in chats | 120 new beside `rpc_methods/operator_history.py`; 20 (`checkpoint_config.py`) in operator-turn | KEEP today; DELETE MOST on an owner decision | before E | **y**: redo, preview/status/recover verbs, `turn.changes`; needs an Eternia task |
| chat-live-log | 1,281 | 1,281, plus about 140 of the `agent_chat_log_path` tool | 0; about 35 rewritten (`agent_chat_open` search and page; `scope.py` head home) | WHOLE DELETE | before E (writer sites before or just after D) | n (an agent tool goes) |
| the settle push | about 1,180 in three features | about 1,100 | est. 60 (outcome fields) in chat-turn's record | WHOLE DELETE on an owner decision | row deferred after D; before C if it is never to move | **y**: `turn_settled`, `settle_ack`, `settle_acked`, `runtime.settles.list|rearm` |
| chat-questions | 1,059 | 914, plus about 127 CLI and about 130 in `chat_request.py` | 145 (`mission_chat_clarify.py`) with turn-engine; about 85 rewritten over the journal | DELETE MOST | before E; callers before D | n (`clarify_token` keeps its name; CLI verb and `clarify_binding` go) |
| session-recovery | 770 | about 705, plus 6 test files | about 64 moved: 23 subagents, 38 beside the in-process peer, 3 into `compute_model_selection.py` | DELETE MOST; the final feature disappears | before D | n for Eternia (4 TUI-gateway methods with no caller) |
| chat-goals | 879 | about 550, plus about 470 in work, serve-process, turn-engine | about 130 of `chat_goal.py` (the five verbs); `mission_goals.py` 200 to chat-lists | DELETE MOST on an owner decision (G1) | before D (`goal_turns.py` before A) | n (`runtime.chat.goal.*` unchanged; behaviour of a parked goal changes) |
| operator-turn | 8,099 | about 530 new, plus NativePeer under its row | about 7,450 | KEEP, with new unreached code | before D | n |
| long-tool-calls | 1,566 | 370 to 463 (`mcp_progress_relay.py`), plus 69 and the L1+L2 fold (about 300) under their row | about 1,100 (promotion, job wake, event table); 90 if reset-on-progress stays | DELETE PART | before its own split row (after A) | n (`progress_*` beat fields unless mapped, 20 lines) |
| chats | 4,727 | 242 (C7) + 85 est. (`episode_marks.py`) + 34 | about 4,370 | KEEP | before E | n |
| chat-heads | 1,564 | about 40 (mint-stub repair) | about 1,525 | KEEP | before E | n |
| live-turn | 4,608 | about 575 (counted under the settle push) | about 4,030 | KEEP, already has cut rows | C | see settle push |
| turn-engine | 13,811 | about 0.2k (RT-END row) + items counted above | about 13,400 | KEEP, already has cut rows | D | n |
| chat-turn | 9,972 | about 0.5k (RT-END row) | about 9,400 | KEEP, already has cut rows | C | n |
| agents | 13,015 | about 0.65k + 912 (RT-END row) | about 11,450 | KEEP, already has cut rows | C | n |
| agent-lifecycle | 9,069 | about 0.55k (RT-END row) | about 8,500 | KEEP, already has cut rows | C | n |
| characters | 10,650 | about 0.25k go, 0.7k leave production (RT-END row) | about 9,700 | KEEP, already has cut rows | E | n |
| chat-tools | 11,389 | about 0.4k (RT-END row) | about 11,000 | KEEP, already has cut rows | own row after A | n |
| chat-start | 3,662 | 0 | 3,662 | KEEP (structural candidate noted) | C | n |
| chat-history | 3,459 | 0 | 3,459 | KEEP | E | n |
| chat-views | 2,928 | 0 | 2,928 | KEEP | A | n |
| chat-lists | 2,874 | 0 (45 rewritten) | 2,874 + `mission_goals.py` | KEEP | E | n |
| turn-context | 2,341 | 0 | 2,341 | KEEP | D | n |
| speech | 2,285 | 0 (est. 150 on a later read) | 2,285 | KEEP | does not move | n |
| chat-verbs | 1,559 | 0 (30 changed) | 1,559 | KEEP | E | n |
| chat-wire | 994 | 0 | 994 | KEEP | E | n |
| chat-settings | 877 | 0 | 877 | KEEP | E | n |
| chat-mint | 690 | 0 | 690 | KEEP | E | n |
| chat-media | 626 | 0 | 626 | KEEP | does not move | n |

Without any owner decision: chat-live-log, session-recovery, chat-questions, the unreached operator-turn code and
`mcp_progress_relay.py` are about 3,850 production lines (plus about 400 in callers, a CLI verb and an agent
tool). With the three owner decisions (thin undo, settle push, upstream's goal continuation): about 4,300 more.

### What was not checked
- No test was run and nothing was executed; every claim is from reading and grep at `d87baca04e`.
- "No caller" for the four `session.*` recovery methods, `eternia.permission.bind` and the `eternia_intelligence`
  source covers the fork tree and the EterniaLauncher checkout on this machine. A phone or device client outside
  those two repos was not checked.
- The thin undo variant's mapping onto `rollback.*` / `session.undo` is by reading their handlers; whether an
  operator chat's in-process session answers them with the persona's workdir was not tried.
- Line counts marked "about" or "est." are from function spans, not a trial deletion.


# Appendix P. Whole-feature deletes: Lens and the outer, base and realm features

Helper output, unedited.

## P3c — whole-feature delete scoping: Lens and the outer features

Read-only scoping at a hermes-agent checkout (origin/main). Line counts are production lines from the generated per-feature tables (docs/agent-runtime-harness/reference/fork_feature_map/*.md, per file and part). "Eternia-called" means the method has an Eternia entry in the map (eternia-callers.json). Upstream paths are files in tests/fixtures/upstream_manifest.txt.

### 1. Lens (judged in depth)

#### lens — KEEP the Lens; DELETE its schedule (about 240 lines); whole-delete variant scoped below (about 12.6k lines, owner call)

- does: watches numbers you point it at (HTTP JSON, Prometheus, a read-only SQLite SELECT, an allow-listed command, or a signed push POST), opens an Episode when a sealed rule breaches, and for each Episode either notifies, forges ONE chat turn on the target persona (investigate), or forges a turn held to listed undoable actions (act), within per-monitor / per-workspace / global budgets; shares monitor recipes into a realm; tells Eternia when the Lens moved. 61 files / 11,575 lines in agent_runtime/lens/; plus outside it: rpc_methods/lens.py 538, rpc_methods/lens_recipes.py 106, realm_sync/lens_recipe_drift.py 110, plugin_doors/lens.py 22, plugins/eternia-lens 27 + plugin.yaml 13, and about 230 scattered lines (serve_process/background_workers.py:29-50 and :131, serve/socket/serve_workspace_subscriptions.py LENS_* and publish_lens_change, rpc_methods/events_after.py:48-49,128-129, running_work/dispatch/relay_policy.py:425-450 lens_episode marker, chats/live_log/chat_live_log/lines.py:93-200 lens fields, realm_kit/families.py and realm_sync publish/pull/status rows for the recipe family, realms rekey/revert rows).
- who triggers it:
  - the serve: `_start_lens_workers` (serve_process/background_workers.py:29-50) starts three daemon threads at boot: the poller (lens/poller.py, 1 s tick, reads every due feed of every enabled monitor, evaluates rules, opens Episodes, every 10 min runs retention), the forge (lens/trigger.py:662-668, 1 s tick, admits each owed Episode and forges the turn or writes a notify receipt), and the push door (lens/ingress.py, an in-serve HTTP listener for signed Alertmanager / Grafana / generic JSON POSTs).
  - Eternia: 36 Eternia-called `runtime.lens.*` methods (create, seal, enable, pause, retire, preview, get, list, latest, range, fold, episodes, episode.decide/close, receipts, receipt, actions, undo, artifact, budget.get/set, credential.set, guidance.default.get/set, ingress.register/bind/list/revoke, proposal.answer, draft.drop, recipe.add/list/share/withdraw, subscribe, episodes.close_orphans) and the pushed `runtime.lens.changed`. The Mission Control Lens panel and the `workspaces.lens` Eternia entry are the callers.
  - an agent: the opt-in `lens` toolset (plugins/eternia-lens/__init__.py: lens_read, lens_propose, lens_propose_repair), reached only by a persona whose profile declares `lens`.
  - nobody else: the only fork importers are rpc-methods (84 links), realm-sync (13, recipe family), plugin-doors (7), realms (7), serve-process (4), chat-turn (1).
- what the schedule / monitors clock does: two clocks live on the poller's 1 s tick.
  1. The FEED clock (poller.py `_FeedClock`, :91-120 and the tick): each feed's own `interval_ms`, backoff x2..x8 while failing, a per-host token bucket, an adaptive faster cadence near a deadline, conditional GET validators. This is Lens's core; it is sub-minute and is not a turn scheduler. Nothing upstream or in the fork does this job.
  2. The SCHEDULE clock (lens/schedules.py, 113 lines; called at poller.py:183): a sealed `schedule: {every_ms, offset_ms, brief}` divides UTC into slots and opens one `schedule:run` Episode per slot (one late run after an outage, none back-filled before arming, arming kept in its own `schedule_arming` table). The forge then runs it as a turn whose opening block is `tool.schedule_opening_block` (the brief plus the last day of the monitor's reads). Minimum period 15 min, maximum 7 days (manifest.py:82-85). This IS "run this prompt on this persona every N", i.e. a third scheduler beside the fork's work-schedules (ServeTickScheduler, work/boards/work_store/serve_scheduler.py 502 + schedule_clock.py 131) and upstream cron.
- could a Lens monitor be an upstream cron job? Partly, and the answer differs per half:
  - The scheduled run: YES, fully. Upstream cron already runs a prompt on a schedule with slots, pause, one catch-up fire, a per-job session and delivery (cron/jobs.py:1784 `create_job`, :788 `parse_schedule`, :2871 `get_due_jobs`, cron/missed_runs.py, cron/scheduler.py:2409 `run_job`), and the fork's own `runtime.schedule.*` (work-schedules) does the same on the serve. A scheduled brief that needs the readings calls the existing `lens_read` tool. Nothing a user sees is unique to Lens here except that the run appears as a Lens receipt and spends the Lens budget.
  - A threshold monitor on a slow cadence (>= 1 min): upstream has the primitive. A cron job with a pre-run `script` and the `wakeAgent` gate (cron/scheduler.py:1443 `_run_no_agent_job`, `_parse_wake_gate`; cron/scheduler_script.py) runs a check with no tokens and only wakes the agent when the script says so; monitor mode (cron/monitor.py: `monitor_script` / `monitor_url`, hash-suppressed change detection, `check_monitor`; gate at cron/scheduler.py:1490 `_apply_monitor_gate`) wakes the agent only when a source's output changed and injects the diff. Push: upstream's webhook platform (gateway/platforms/webhook.py, webhook_ingress.py, webhook_filters.py, webhook_coalesce.py) accepts signed POSTs and turns them into an agent turn.
  - What upstream's versions do NOT do, and a user sees in Eternia today: a typed time series per feed with rollups and range reads (the charts: `runtime.lens.latest` / `range` / `fold`), gaps recorded as gaps with reasons, the Episode lifecycle (open, recovered, re-armed, missed deadline, source broken, dismiss / snooze / investigate), cooldown and digest windows, sealed manifests with digest and revision, the investigate rules check and the act gate with per-call action receipts and file undo, receipts and artifacts per Episode, token and turn budgets per monitor / workspace / all of Lens, sub-minute feed cadence with per-host politeness, recipes shared through a realm, and the opt-in agent tools that propose a monitor for the owner to seal. Also: under `hermes harness serve` upstream's cron ticker does not run (the serve only reads cron's ledger: running_work/running/lanes_process.py:552-591, upstream_doors/gateway_state.py:53), so "be a cron job" today means "be a work-schedules record" unless the serve starts cron's tick.
- what a whole delete would lose: the whole Mission Control Lens panel and the Eternia `eternia_lens` package's backend: all 36 `runtime.lens.*` methods, the `runtime.lens.changed` push, `lens.episode.changed` / `lens.receipt.changed` in `runtime.events.after`, the `lens` toolset, the `lens_recipes` realm family (a synced family: realm publish / pull / drift / rekey / revert rows for it), the lens-episode fields on chat live-log lines, and the open queue rows that assume it (RT-FU-LENS-MONITORS-WATCH-WEB-PAGES-WITH-TWO-TIER-EXTRACTION, RT-PKG-LENS-SIGN-INS-USE-THE-HOST-SECURE-STORE, RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER lens half, both RT-SM-A-LENS-* rows). It is a shipped, owner-mandated product surface (owner 2026-12-12 filed new Lens feed kinds), not a fork state machine over a turn: the state-machine sweep classed M4 "needed, Lens's own domain" and the daemon sweep classed the poller, forge, retention and ingress "needed".
- VARIANT A, whole delete (owner call, NOT recommended): goes 11,575 (agent_runtime/lens/) + 644 (rpc_methods/lens.py, lens_recipes.py) + 110 (realm_sync/lens_recipe_drift.py) + 62 (plugin_doors/lens.py, plugins/eternia-lens) + about 230 scattered = about 12.6k production lines, plus the lens tests. Survives: 0. Replacement a user would have: a cron / work-schedules job with a check script and the wake gate, or the webhook platform; no charts, Episodes, budgets, act gate or recipes. Wire loss: every method, event and field named above.
- VARIANT B, delete the schedule only (RECOMMENDED; replaces RT-SM-A-LENS-MONITORS-SCHEDULE-RIDES-THE-SERVE-SCHEDULER, which would re-home the clock instead of deleting it):
  - goes: lens/schedules.py whole (113); manifest.py:28-32 doc, :82-85, :109-110 `schedule` key, :135-141 `read_schedule`, :152-159 `_check_schedule`, :174-175, :184 (about 35); rules.py:133-140, :182, :199-221 `schedule_rule` / `is_scheduled` / the SCHEDULE_RULE_ID arm of `manifest_rule` (about 30); tool.py:157-182 `schedule_opening_block`, :13-16, :349, :390-393 the `schedule` arg of lens_propose (about 40); trigger.py:44-48, :415, :429 branch, :502-504, :533-536 (about 15); episode.py:17-18, :60, :70 `SCHEDULED` state (about 5); poller.py:35-36, :67, :183 (3); wire_value.py:72-75 two refusals (4); recipe_shelf.py:466 `scheduled` summary field (1); store_monitors.py:249 `schedule_arming` in the purge list (1). About 240 production lines plus the schedule tests.
  - survives: nothing of the schedule. A user who wants a timed run on a monitor's persona makes a scheduled job (`runtime.schedule.*` today, upstream cron if the serve ever ticks it) whose prompt says "read monitor X with lens_read, then <brief>".
  - Eternia-visible wire loss: the manifest's optional `schedule` key (create / seal / preview refuse it as an unknown key), the `scheduled` Episode state, receipts with rule id `schedule:run`, refusals `schedule_needs_investigate` / `schedule_over_cap`, the recipe summary's `scheduled` field, the `schedule` argument of the `lens_propose` tool. Eternia's Lens panel must drop its schedule picker (or write a work schedule instead).
  - if the owner wants to keep scheduled runs inside Lens, the fallback is the filed row (ride ServeTickScheduler): goes only schedules.py's slot maths and arming table (about 80 of 113), the Episode state and block stay.
- RT-SM-A-LENS-RECEIPT-LEFT-FORGING-IS-SETTLED: real but tiny, and it is not a reason to keep or cut anything. The `forging` receipt is written before the turn (trigger.py:510, :554; store_values.py:135-138) and settled by `store_receipts.py:79` at the turn's end; a serve that dies in between leaves it `forging` forever, and `forging` counts against the daily cap (store_values.py:160 CAPPED_OUTCOMES). Under the owner's rules the fix is a READ, not a sweep: where a receipt is read (`runtime.lens.receipt(s)`, `receipts_today`), a `forging` receipt whose chat has no live turn reads as its turn's recorded end (the chat's turn journal / session store). About 15 lines in store_receipts.py; no new loop. Keep the row as filed.
- the few pieces a consumer still needs in variant A: none (no other feature uses Lens for its own job; realm-sync only carries Lens's recipe family, chats only labels Lens-forged lines).
- other Lens cuts already filed and still right (not whole-delete): RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE (about 0.2k: unreached door names, retired branches, forwarders, five one-constant store modules); big-features read: sources/transport.py:176-199 should call upstream `utils/url_safety.is_safe_url` instead of its own private-address refusal.
- one more candidate inside Lens, smaller than a whole delete, for the owner: the PUSH DOOR (ingress.py 509, ingress_mappings.py 191, ingress_routes.py 294, store_routes.py 67 = 1,061 lines, plus 4 `runtime.lens.ingress.*` methods) duplicates upstream's webhook platform as a transport (a second signed HTTP listener in the process). It differs in what it produces (typed readings on a feed, not a turn), so upstream cannot replace it as is; a webhook-platform route that writes a reading would need an upstream-side hook. Verdict: keep; note only.
- lines that go vs survive: variant B: 240 go, 11,335 survive in place. Variant A: about 12.6k go, 0 survive.
- rides: no landing moves lens (extraction done, "lens, stays"); cut any time. Variant B supersedes RT-SM-A-LENS-MONITORS-SCHEDULE-RIDES-THE-SERVE-SCHEDULER.
- owner question: "A Lens monitor's own schedule (run a brief every N) is a third scheduler. Delete it and use a scheduled job that reads the monitor (recommended; the Lens panel loses its schedule picker), or keep it and move it onto the serve scheduler (the filed row)?" And, only if the owner wants it asked: "Is Lens itself still wanted?" (recommendation: yes; it is the one outer feature upstream has no equivalent surface for).

### 2. The outer features: real candidates

Depth marks: **read** = I read the module heads and the call sites named; **listed** = judged from the door docstring, the map table and the earlier reads, not line by line.

#### doctor — WHOLE DELETE candidate (owner call); 1,337 + 223 go, 60 survive
- does: `hermes harness doctor`: a health report over the fork's stores with `--fix` repairs (orphan worktrees, the event log, persona binding, root-config keys set in a profile, model authority, and a 647-line roster / office placement census), plus one downstream check upstream's `hermes doctor` shows. 6 files / 1,397 lines: census.py 647, run.py 240, probes.py 225, __init__ 127, model.py 98, doctor_extensions.py 60. (**read**: door, importers, the CLI file's head.)
- who calls it: no `runtime.*` method (0 calls). CLI: `hermes harness doctor [--fix --dry-run --yes]` (hermes_cli/harness_parts/doctor_commands.py, 223). Fork importers: harness-cli only (3 links). Upstream hook: hermes_cli/doctor.py:116 imports `check_gateway_launcher` / `_check_gateway_launcher_interpreter` (doctor_extensions.py). Two error texts point a user at it (agents/create/agent_create/roster.py:189, running_work/dispatch/delivery_directive.py:15).
- what already does the job: upstream `hermes doctor` (hermes_cli/doctor.py with doctor_config / doctor_connectivity / doctor_state / doctor_tools / doctor_platform) covers the install, config, providers, tools and state.db. Nothing upstream checks the fork's own stores; under the owner's rules that is the point: a repair pass over fork records is a second engine over records the features already own. The daemon sweep (row 82) kept it only as "CLI only, an operator repair".
- what a user / Eternia loses: the `hermes harness doctor` command and its `--fix` repairs (reap an old orphan worktree, archive event slices, re-place an orphan actor). No Eternia wire loss (no method, no event). Whether Eternia shells out to `harness doctor` cannot be read here (the map says Eternia uses `init` and `checkout update` only).
- pieces still needed: doctor_extensions.py (60) while upstream's hermes_cli/doctor.py keeps its fork line; it moves to hermes-install (it checks the Windows gateway launcher that feature writes). `install_roots/worktree_age.py` (the reap floor) goes with the reap if nothing else reads it.
- lines: 1,337 + 223 (CLI) + tests go; 60 survive in hermes-install.
- rides: its files do not move; any time. The work-engine slices (no run records, no tick) remove the main producer of orphan worktrees, so land it after them.
- owner question: "Delete `hermes harness doctor` (a repair pass over fork stores, CLI only)? Recommended yes once the work engine no longer leaves worktrees behind; the orphan-actor census is then the only repair lost."

#### observability — DELETE MOST candidate (owner call): about 2.9k of 3,814 go; the health envelope is already cut by a filed row
- does: two jobs (midsize-lower read). (1) Timing evidence of a turn: receipts written as log lines from hooks in the turn path, and read-back tools. (2) Mission Control's health envelope. 20 files / 3,814. (**read**: door table, every import site.)
- who calls it: no `runtime.*` method. CLI: `hermes harness observe turn-timing` / `turn-check` (hermes_cli/harness_parts/observe_commands.py, 153) and `hermes harness status` (build_observability: status/read.py:103, runtime_commands.py:390). Fork importers: chat-turn 17, harness-cli 17, work 15, chats 6, messaging 4, agents 3, providers 2 (mostly `receipts.emit`, 26 sites). Upstream files carrying fork hook lines into it: agent/client_lifecycle.py, agent/turn_response_check.py, agent/turn_response_intake.py, agent/codex_runtime.py, agent/turn_api_call.py, agent/turn_context.py, agent/agent_init.py, agent/conversation_loop.py, tools/schemas.py.
- what already does the job: nothing upstream writes these spans; upstream keeps usage and cost (agent/insights.py, agent/usage_pricing.py, SessionDB token columns), not send-prep / send-window / stream-gap timing. The job is developer latency instrumentation (the committed budgets in turn_latency_budgets.json and the census are the fork team's regression gate), not something a user or Eternia reads.
- what goes in the delete-most variant (2,831): stream_gap_receipt.py 609 (with its 10 ms stall-probe thread, already "doubtful: cut" in PLAN_SWEEP section 4), turn_latency_check.py 310 + turn_latency_budgets.json 21, turn_timing_census.py 284, codex_stream.py 274, transport_phase_trace.py 260, send_prep_receipt.py 224, send_window_receipt.py 205, transport_dispatch_evidence.py 179, turn_context_timing.py 121, agent_init.py 119, correlation_acceptance.py 111, agent_log_files.py 62, context_build_receipt.py 52; plus observe_commands.py 153 and the fork hook lines in the nine upstream files (a footprint shrink, but it IS an edit of fork-added lines inside upstream files: say so on the row).
- what survives (about 450): receipts.py 27 and receipt_sink.py 51 (the one JSON log line 26 call sites emit), conversation.py 236 (the turn-progress steps and compaction payload that ride chat frames: `CONVERSATION_*_STEP`, `compaction_progress_payload`, `REASONING_USAGE_STEP` consumers), the door. health.py 475 + incidents.py 57: the state-machine sweep's V1 already cuts the run and incident arms (about 200 + 57, "no writer"); what is left moves to console (midsize-lower question 3) or goes with `hermes harness status`.
- what a user / Eternia loses: nothing on the wire. The fork team loses `harness observe turn-timing` / `turn-check` and the per-turn timing lines in agent.log.
- rides: its files do not move (health.py's move to console is "own move, after A": delete the dead arms first so only the live part moves).
- owner question: "Keep the turn-timing instrumentation (2.8k lines, nine upstream files hooked) as a developer gate, or delete it and measure with a profiler when needed? No user-visible change either way." No recommendation beyond: it is the largest block in my set that no user or Eternia call reaches.

#### skill-review — DELETE MOST (owner call): about 460 of 860 go; 400 survive in place
- does: holds a background review's write to a SHARED skill until the owner approves it, and records which chat and turn each skill change came from. review_changes.py 344, review_prompts.py 165, review_pending.py 150, review_gate.py 113, review_words.py 88. (**read**: the five module heads; upstream approval/write_approval.py head and function list.)
- who calls it: Eternia-called `runtime.skills.pending.list / approve / reject` and `runtime.skills.changes.list` (rpc_methods/skills_pending.py, 123); CLI `hermes harness skills pending list|approve|reject` (skills_pending_commands.py, 68); the eternia-harness plugin's pre_tool_call / post_tool_call hooks; event `persona_chat.skill_changed`. No other fork feature imports the five files (midsize-lower, checked).
- what already does the job:
  - the gate (review_gate.py): upstream's own switch. `approval/write_approval.py:47 write_approval_enabled("skills")` (config `skills.write_approval`, default False at hermes_cli/config_defaults.py:1261) makes `skill_manage` stage EVERY skill write, foreground or background_review, through `stage_write` (:83) into `<HERMES_HOME>/pending/skills/`. The fork gate stages the same record through the same function, but only for background_review writes into the shared skills folder. Setting `skills.write_approval: true` in the harness personas' base config replaces the gate; what changes for a user: an agent's own foreground skill edits and private-skill writes are staged too, and the pre-review snapshot under `<shared>/.archive/` is no longer taken (upstream's skill ledger, tools/skill_ledger.py, keeps before/after blobs of every applied mutation).
  - the change record (review_changes.py): upstream's skill ledger records every applied mutation with the native session id. The fork file keeps a second JSONL per profile to add the Eternia chat and turn. Under the owner's rule this is a second record of what the ledger and the chat's session already say: `runtime.skills.changes.list` can read the ledger and resolve the native session id to its chat.
  - nothing upstream gives the owner a cross-profile door: `/skills pending|diff|approve|reject` is interactive and per profile home. review_pending.py (150) and review_words.py (88) stay. review_prompts.py (165) is behaviour tuning through upstream's per-agent prompt override; stays.
- what a user / Eternia loses: wire: the `turn` field on pending rows and on change rows becomes a lookup (or null where the session cannot be resolved); the `persona_chat.skill_changed` event (emitted from the fork record's writer) needs a new emitter or goes. Behaviour: staging widens from "shared, background" to "all skill writes".
- lines: review_gate.py 113 + review_changes.py 344 go (about 460 with hook lines); 400 survive.
- rides: before the skills -> skill-review split ("own move"), so only 400 lines move.
- owner question: "May every skill write be held for approval (upstream's switch), instead of only a background review's write to a shared skill? Then the fork gate and its change file go." Recommendation: yes if the Skills panel is acceptable with more pending rows; otherwise keep the gate (113) and delete only the change file (344).

#### console — KEEP hud; drafts is DELETE MOST candidate (owner call): about 400 of 1,203
- does: hud (1,336): the situational HUD block and the capability / ambient blocks a turn carries, and `runtime.client.capabilities`. drafts (1,203): the optional next-message draft in the Agent Console (service.py 485, store.py 159, settings.py 131, turn_captures.py 84, plugin_llm.py 56, notifications.py 44) and `runtime.text.summarize` (text_summary.py 226). (**read**: door, service / turn_captures / text_summary heads, upstream gateway/session_prompt_suggestion.py.)
- who calls it: Eternia-called `runtime.console_suggestions.settings.get/set/subscribe/unsubscribe`, `runtime.text.summarize`, `runtime.client.capabilities`; the plugin's post_llm_call hook; chat-turn 6 links, chats 2.
- what already does the job: the prediction itself is already upstream's (`agent/prompt_suggestion.py predict`, owner 2026-12-19). Upstream also already has the delivery shape: `gateway/session_prompt_suggestion.py:34 offer_after_idle` publishes one `prompt.suggestion {text, turn_id}` after a settled turn and drops it when a newer turn starts, with no store. The fork keeps, over the same prediction, a SQLite attempt store (`state/console_suggestions.sqlite3`), receipts, dismissals, a scheduler pool and its own push.
- what a user / Eternia loses if the store and attempt machine go: a draft no longer survives a restart or a re-open of the chat (it is offered once after the turn, as upstream does); "dismissed" is not remembered. Wire: `runtime.operator.conversation.suggestions.*` read / dismiss calls (CHAT_PREFIX in service.py) would shrink to the pushed frame.
- lines: store.py 159 + about 250 of service.py + part of notifications.py go (about 400); settings, turn_captures, text_summary and hud stay (about 2,200).
- rides: files do not move (chat-views leaves console in A; these stay).
- owner question: "Should a next-message draft be kept on disk with attempts and dismissals, or offered once after the turn like upstream's?" Recommendation: once; listed, not read line by line, so the cutting lane confirms the 400.

#### messaging — KEEP, but the fork has TWO doors for a platform message; one should go (owner call)
- does: platforms (2,327): binds a platform chat to an agent, admits its senders, carries messages and approval cards over an upstream adapter used "as a plain pipe", answers 14 Eternia-called `runtime.messaging.*` methods. upstream_gateway (506): the fork's lines for upstream's `hermes gateway` command (gateway_boot.py 141, gateway_home_receipt.py 231) and the channel-credential rule for an EXTERNAL gateway (gateway_channel.py 123). (**read**: upstream_adapter_transport.py head, gateway_channel.py head, rpc_methods/channel.py head, gateway/profile_routing.py head; 9_work_engine_consumers.md section (b).)
- the duplicate: a platform message reaches an agent's chat two ways. (1) In the serve: `MessagingBridge` over the upstream adapter, with the fork's own bindings, operator list, credentials store, refused list, status feed and approval cards (daemon sweep row 70: the serve does not run upstream's gateway runner). (2) From outside: `runtime.channel.message` (rpc_methods/channel.py, 139; "no Eternia caller"), where the owner's own upstream gateway holds the bot token and relays a message to a bound instance with a paired `channel` credential; no in-tree gateway-side sender exists for it.
- what upstream already does: the whole platform side: every adapter, DM pairing (gateway/pairing.py), allow-lists, per-chat profile routes (gateway/profile_routing.py: `gateway.profile_routes`), approval prompts (gateway/run_turn_runner.py:896-927), delivery with retry (gateway/platforms/base.py:3412). What it does not do: run the turn as the Eternia agent's own chat root (the chat Eternia lists), which is why (1) exists.
- variants: (a) keep (1), delete (2): goes gateway_channel.py 123 + rpc_methods/channel.py 139 + the `channel` credential kind's rows in devices/serve_gateway_auth/records.py and serve/authorization (about 350); loses the unused external-gateway door (owner ruling C, 2026-11-05). (b) keep (2), delete (1): goes messaging.platforms 2,327 + rpc_methods/messaging.py 88 + the lane in serve_process; needs a small upstream-gateway plugin that calls `runtime.channel.message`, and loses the 14 `runtime.messaging.*` methods (Eternia's messaging settings), the stranger gate fed to the console, and approval cards for turns started in Eternia. The 9_work_engine_consumers cuts (origin-listener table, `Queued` / `Run` types) apply under (a).
- recommendation: (a) now (350 lines, no Eternia caller lost); (b) is the daemonless end state but costs Eternia a settings surface, so it is an owner decision, not a cut I can call.
- gateway_boot.py + gateway_home_receipt.py (372) are reached from upstream's hermes_cli/gateway.py fork line; keep.
- rides: files do not move.

#### lens schedule, lens receipt — see section 1.

#### prompt-observability — KEEP; two small cuts (about 150)
- does: what each turn sent the model, stored per turn and shown (the context inspector: `runtime.prompt_context.chat / show`, `runtime.prompt_observability.agent`, `runtime.persona.set_context`). 18 files / 5,424. (**listed**; midsize-lower read.)
- what already does the job: upstream's SessionDB keeps the session's system prompt and token totals and agent/insights.py reports usage; neither keeps the per-part breakdown (context files, skills reached, workspace AGENTS.md, budget by part) the panel shows. The stored row is not rebuildable later (it is what the turn sent then), so it is not a second copy of a turn record (state-machine sweep M6: needed).
- cuts: `context_store._backfill_derived_fields` (82 lines; "backfills an old row's derived fields" is reading an older install: legacy ruling) with `context_budget`'s backfill half; `revision.py` (68) serves `runtime.prompt_observability.revision`, which has no Eternia caller: delete if Eternia confirms.
- user loss if the whole feature went: the context inspector panel and four Eternia-called methods. Not recommended.

#### mcp — KEEP; the per-run call budget is a candidate (about 300), owner call
- does: which MCP servers a persona's run may use in the multi-persona serve: per-run admission of the servers the persona's profile declares, registered through upstream's per-session `register_mcp_servers` (the mechanism acp_adapter/server.py `_register_session_mcp_servers` uses), kept resident between runs, isolated per persona, with a line telling the agent what it did not get. 15 files / 3,891. No `runtime.*` method. (**read**: admission door, call_budget and resident heads.)
- what already does the job: upstream's client (tools/mcp_tool.py, hermes_cli/mcp_config.py, mcp_startup.py, mcp_security.py) discovers and registers a profile's servers process-wide at start. The serve never runs that discovery because one process holds several personas and the registry is process-global; admission is what makes MCP work at all there. Not replaceable while the serve is multi-persona.
- candidate: admission/call_budget.py (224) and `McpCallBudget` in outcomes.py: a fork cap on MCP calls per run ("an admitted run is bounded in CALLS"). Under "mid-turn breakage is the agent loop's problem" this is a second budget beside upstream's iteration budget. Loss: the typed `mcp_admission_budget_exhausted` refusal; a runaway agent is bounded only by the turn's iteration and wall budgets.
- owner question: "Keep a separate cap on MCP calls per turn?" Recommendation: delete it unless a real runaway is on record (the docstring cites `kill_launcher` loops in QA).
- rides: files do not move.

#### local-llm — KEEP (already cut to an adapter over upstream); one state-machine candidate (about 300), owner call
- does: the launcher's 20 Eternia-called `runtime.local_llama.*` methods over upstream's managed runtime (hermes_cli/local_runtime/: supervisor.py, processes.py, binaries.py, gguf.py, hardware.py, endpoint.py). 10 files / 2,243. (**read**: door and manager heads.)
- what already does the job: upstream owns install, spawn, restart, GGUF and hardware. The fork keeps what the owner ruled KEEP on 2026-09-24: idempotent mutation receipts, epoch / revision guards, the whole-turn lease, the log cursor (manager.py 564), per-model load knobs with a journal (config.py 273), setup verbs (setup.py 466).
- candidate under the 2026-12-20 rules: manager.py's receipts and epoch guards are a fork state machine over operations upstream's supervisor already tracks (state-machine sweep M2 classed it needed; that sweep did not read it). If Eternia can tolerate a repeated `load` / `start` answering upstream's own state instead of a stored receipt, about 300 of 564 go. Wire: the receipt and `epoch` / `revision` fields of every mutating `runtime.local_llama.*` reply.
- rides: providers pieces move in landing A; decide before A so the file moves once at its final size.
- owner question: "The 2026-09-24 KEEP on local-llama receipts and epoch guards predates the no-state-machine rule: re-rule?" No recommendation without Eternia's side.

#### local-inference — KEEP; `runtime.vision.tag` half is a candidate (about 200)
- does: small ONNX models on this device: text embeddings (`runtime.embed.texts`, Eternia-called) and image tags (`runtime.vision.tag`, no Eternia caller). 6 files / 802. (**listed**.) Upstream has no ONNX runner.
- candidate: the image-tag half (clip_bpe.py 97 and the vision arms of models.py / runners.py / service.py, about 200) if Eternia confirms no caller. Rides: before A.

#### devices, peer-calls — KEEP, already have cut rows
- devices (45 files / 10,224): pairing, peers, media between installs. Upstream's gateway/pairing.py is DM pairing of messaging users, a different job; nothing upstream pairs two installs. Filed: RT-END-LENS-AND-DEVICES-DROP-UNREACHED-CODE-AND-THE-SECOND-PROOF-LADDER (about 0.5k), boot prune of revoked device rows (PLAN_SWEEP section 4, about 60). `runtime.gateway.peers.revoke` has no Eternia caller (CLI only).
- peer-calls (17 files / 3,807): the call between two installs and the phone's reverse lane. Nothing upstream. Five `runtime.gateway.reverse.*` methods have no Eternia caller (dial, hangup, held, offer, withdraw): they are the phone engine's side; confirm before any cut. Filed: RT-SM-NATIVEPEER-WHICH-NOTHING-CONSTRUCTS-IS-DELETED is in chat-actions, not here.

#### build-identity — KEEP
- does: which code tree this process runs, so a stale serve is restarted only when runtime code moved (`runtime.build.status`, Eternia-called). 8 files / 1,361. Upstream has a narrower twin (cron/scheduler.py:166 `_detect_gateway_code_skew`, :177 `_current_gateway_code_sha`: commit sha only, for the cron tick); the fork's exists because a commit-sha compare drained a healthy runtime on a docs-only landing (build_identity.py head). Not replaceable by the sha compare. Its move is its own row.

#### hermes-install, hermes-update, command-start — KEEP; QA equipment is a candidate (about 480)
- All three are the fork's carve-outs of upstream's own install / start / update files, reached from fork lines in hermes_cli/main.py, pm/*.py, update_cmd*.py. Upstream does the base job (hermes_cli/setup*.py, update_cmd*.py); each fork file is a patch on one upstream behaviour (single-winner bytecode sweep, kept-launcher bootstrap refresh, update restart truth, fork-history guard), so none is a whole feature upstream replaces.
- candidates (**listed**): QA-only equipment in the production tree: command-start's qa_provider_pool.py 102, dependency_borrow.py 192, borrowed_home.py 85, and providers' qa_credential_marks.py 104 (about 480). PLAN_SWEEP section 4 already lists bytecode_sweep.py (about 190) and update_restart_truth.py (about 100) as "unsure". Owner question: "Does QA equipment live in production code?"

#### install-roots (namespaces part) — KEEP; one legacy candidate
- namespace_seed/superseded.py (59): the `SEEDED_INTO.json` marker tells a reader an old base root's data moved. It reads no older install, so it is not legacy by the ruling; note only. Filed: RT-END-INSTALL-ROOTS-AND-HARNESS-CLI-DROP-LEGACY.

#### realm-rekey — KEEP (owner question only)
- 8 files / 1,530: after you leave a realm, re-keys the local copy (realm, workspace and board ids, parks the team's agents, mints local ones, one new commit) so it can sit beside a fresh re-join; a journaled multi-step rename with five triggers. Nothing upstream. Filed: RT-SM-THE-REKEY-TICKER-GOES-ITS-EVENT-TRIGGERS-COVER-IT (the 20 s ticker).
- owner question (not a recommendation): "Must a realm you left stay usable as a local copy beside a re-join? If leaving may simply drop or freeze the local copy, 1,530 lines and `runtime.realm.agent_rekeys.resolve` go."

### 3. Features that stay (one line each)

- prompt-observability: see above. KEEP: the context inspector's per-turn rows; nothing upstream keeps them.
- phone (1,782): KEEP: stand-ins and file tools that let Hermes run inside the phone app.
- public-access (176): KEEP: owner-ruled 2026-12-20; routes a non-owner turn's risky calls to upstream's approval.
- flow-charts (844): KEEP: the drawn agent graph; agents read it for who may reach whom.
- office (4,133): KEEP: the office floor's records, an Eternia surface (18 calls); prefabs ride along.
- project-files (2,368): KEEP: Eternia's file browser and the phone's file tools under Eternia's rule spec; upstream's file tools serve the agent, not a client.
- skills (4,122): KEEP: pointers, per-persona scope, workspace and realm skills over upstream's loader; `runtime.chat.queue_skill` and `runtime.skills.installed.get` have no Eternia caller (queued.py 153 is a candidate to confirm); external_links.py (282, links shared skills into other agent harnesses) is a side job to ask about.
- providers (accounts, connections, models: 11,258): KEEP: Eternia's 24 provider calls over upstream's auth and credential pool; filed cuts: RT-SM-KEEP-WARM-REGISTERS-WITH-THE-IDLE-TURN-KEEPER, the default-model reconcile thread (PLAN_SWEEP section 4), RT-END-PROVIDERS-VOCABULARY-AND-WORK-DROP-UNREACHED-CODE; sdk_free/ (1,804) is the phone's SDK-less HTTP client and stays while the phone cannot load pydantic-core.
- runtime-config (2,131): KEEP: the typed reader of the harness's section of upstream's config.yaml; 110 import sites.
- secret-files (1,141): KEEP: owner-only writes, the Windows ACL and the host secure store; atomic-writer duplicates are in PLAN_SWEEP.
- store (3,731): KEEP: the record files and the event log every feature writes.
- install-roots (roots, edition: 8,072): KEEP: where the install's files are and what the edition ships.
- workspaces (4,273), workspace-access (402): KEEP: repository slots and the one account access rule.
- realm-kit (2,952), realm-git (2,745), realm-membership (621), realm-families (6,186), realm-sync (7,218), realms (1,441), realm-revert (1,845), realm-publishing (469): KEEP: team sync of the stores through a git realm and the backend; nothing upstream; all at final homes or with their own split moves.
- plugin-doors (243): KEEP: the fork plugins' only surface; its lens door (22) goes only with Lens.
- upstream-doors (2,537): KEEP: the one place fork code reaches upstream privates; shrinks as callers go.
- test-quality (136): KEEP: a README and an exemptions file, no code.
- harness-cli (13,158): KEEP: one verb file per feature; each verb goes with its feature (doctor 223, observe 153, skills pending 68).
- serve (10,242), serve-process (8,809), rpc-methods (14,674), vocabulary (8,551): KEEP: the transport, the process, the method table and the shared words; each loses the lines of whatever feature above goes (rpc-methods: lens 644, skills_pending part, channel 139).

### 4. Ranked table (by lines that go)

| feature | lines today | lines that go | lines that survive, where | verdict | rides | wire loss |
|---|---:|---:|---|---|---|---|
| lens (variant A, whole) | 11,575 + about 1,050 outside | about 12,600 | 0 | owner call; NOT recommended | no landing moves it | yes: 36 `runtime.lens.*`, `runtime.lens.changed`, lens events, `lens` toolset, recipe family |
| observability | 3,814 | about 2,830 + 153 CLI (+ about 260 by filed V1) | about 450 in place (receipts, progress steps); health remainder to console | DELETE MOST, owner call | files stay; before health's move to console | no |
| doctor | 1,397 + 223 CLI | 1,560 | 60 (doctor_extensions.py) to hermes-install | WHOLE DELETE, owner call | files stay; after the work-engine slices | no (CLI verb only) |
| messaging, variant (b) | 2,833 | about 2,415 | 372 (gateway boot lines) + channel door | owner call; not recommended now | files stay | yes: 14 `runtime.messaging.*` |
| skill-review | 860 | about 460 | 400 in place (pending door, words, prompts) | DELETE MOST, owner call | before the skill-review split move | yes: `turn` field becomes a lookup; `persona_chat.skill_changed` emitter; staging widens |
| console (drafts) | 2,607 | about 400 | about 2,200 in place | DELETE MOST of drafts' store, owner call | files stay | yes: stored-draft read / dismiss calls |
| messaging, variant (a) | 2,833 + 139 rpc | about 350 | the in-serve bridge | recommended of the two | files stay | no Eternia caller (`runtime.channel.message`) |
| local-llm | 2,243 | about 300 | about 1,940, moves in A | KEEP; owner re-rule on receipts | before A | yes: receipt / epoch fields |
| mcp | 3,891 | about 300 | about 3,590 in place | KEEP; call budget owner call | files stay | no (one refusal code) |
| lens (variant B, schedule only) | 11,575 | about 240 | 11,335 in place | DELETE the schedule; supersedes RT-SM-A-LENS-MONITORS-SCHEDULE-RIDES-THE-SERVE-SCHEDULER | no landing moves it | yes: manifest `schedule` key, `scheduled` state, `schedule:run` receipts, two refusals, `lens_propose` arg |
| command-start + providers QA equipment | 2,828 / 11,258 | about 480 | rest in place | KEEP; QA files owner call | install split row; before A for providers | no |
| local-inference | 802 | about 200 | about 600, moves in A | KEEP; vision half if no caller | before A | `runtime.vision.tag` (no Eternia caller) |
| prompt-observability | 5,424 | about 150 | about 5,270 in place | KEEP; backfill (legacy) and revision | files stay | `runtime.prompt_observability.revision` (no Eternia caller) |
| realm-rekey | 1,530 | 0 (1,530 only on an owner yes) | in place | KEEP; owner question | after LL; ticker row filed | only on an owner yes |
| lens receipt (RT-SM-A-LENS-RECEIPT-LEFT-FORGING) | n/a | adds about 15 | n/a | keep the row: settle by read, no sweep | any time | no |
| devices, peer-calls | 10,224 / 3,807 | filed rows only (about 0.5k + 60) | in place | KEEP, already has cut rows | no landing | no |
| all others in section 3 | about 96k | 0 | in place | KEEP | n/a | no |

Sum of recommended or owner-call cuts without Lens variant A and messaging (b): about 7.4k production lines (observability 2,983, doctor 1,560, skill-review 460, drafts 400, messaging (a) 350, local-llm 300, mcp 300, lens schedule 240, QA equipment 480, local-inference 200, prompt-observability 150).

### 5. What was not checked

- EterniaLauncher is not readable here: "no Eternia caller" and "Eternia-called" are the map's (eternia-callers.json); whether Eternia shells `hermes harness doctor` or `observe` is unknown.
- Line counts marked "about" are estimates from heads, greps and docstrings; the cutting lane re-counts. Features marked **listed** were not read line by line.
- Removing observability's hooks edits fork-added lines inside nine upstream files; the brief says not to propose upstream edits, so that variant needs the owner's word on that point too.
- The work/ copy in s1tree was used only for ServeTickScheduler's size (serve_scheduler.py 502, schedule_clock.py 131).
