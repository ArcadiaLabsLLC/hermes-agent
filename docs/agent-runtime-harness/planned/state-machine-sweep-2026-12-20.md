# State machines in the fork: which are redundant, which are duplicated, which are needed (hermes-agent, read-only)

Lane w1220zd-hmstatesweep, 2026-12-20. Read on `origin/main` `3fc7bdb4ba` of `hermes-agent`. Nothing was committed.
Scope: `agent_runtime/**`, `hermes_cli/harness_parts/**`, `hermes_cli/fork_install/**`, `plugins/eternia-*`. The work
engine and the work-runs side are included (the separate lane w1220zc was stopped; coordinator message).
End-state design used: `docs/agent-runtime-harness/planned/end-state-target-map-2026-12-20.md` and `docs/agent-runtime-harness/planned/end-state-lower-target-map-2026-12-20.md` with their accepted reviews. Landing
letters are the review's five (A outer, B serve, C chat core, D turn pipeline, E chats and characters) plus LL.

How it was done: seven Sonnet helpers listed every enum, state field, record file, journal, ledger and live registry
per folder, with paths and lines and no opinion. Every verdict below is mine. Each finding is marked **read** (I read
the code that decides it) or **listed** (judged from the helper's inventory; the lane that cuts it reads it first).
Line savings are estimates of production lines, about ±30%; test lines come on top and were counted only for W1.

## Headline

- **101 machines** found (a "machine" is one lifecycle: its states, its store, its sweeps).
- **9 REDUNDANT, 8 DUPLICATE, 82 NEEDED, 2 not decided** (owner questions 1 and 2; the first changes what Eternia receives).
- **About 3,800 production lines go** if all 17 are cut. Another ~1,700 sit behind the two undecided ones.
- The pattern the owner saw in the work engine repeats: **a chat turn's life is written down in eleven durable or
  in-process places**. The turn journal is the authority and says so in its own comments
  (`chat_turn/locations.py:57`: "a second progress ledger over one fact is the duplicate-authority shape this lane
  keeps retiring"). The others are copies with their own crash sweeps, and most of the sweeps exist only to
  reconcile a copy with the journal.

Where one turn's state lives today:

| # | place | kept in | verdict here |
|---|---|---|---|
| 1 | turn journal `mission_chat_turns` (pending → executing → native_committed → projected, three other endings) | file per chat | **the authority** (T1) |
| 2 | accept receipt (allocating / accepted / settled) | file per sender id | settled half duplicates 1 (T3) |
| 3 | busy-root send queue entry (queued / running) | file per message | needed: it is the durable "to run" list (T5) |
| 4 | settle-push outbox (pending / acked / undelivered) | file per settle | not decided (T4) |
| 5 | work run record (starting / running / settled / closed) | file per run | **redundant** (W1) |
| 6 | dispatch row `state` + owner pid + in-process supervisor | sqlite + memory | **duplicate runner** (D2) |
| 7 | batch lane line (CLAIMED / RUNNING / REPORTED / STOPPED) | the manifest note | needed: one append-only note, no record file (W4) |
| 8 | native execution record (running / complete / interrupted / unknown) | session DB `state_meta` | not decided (T13) |
| 9 | worker conversation turns (dispatching / running / …) | sqlite | **dead: no writer** (C7) |
| 10 | persona instance `state`, `active_run_id`, `current_assignment_id` | instance row | **dead: only ever idle / None** (A5) |
| 11 | in process: serve inflight table, `TurnClaims`, live turns, chat-activity counter, runner `_active`, admission counters, `_ACTIVE_RUNS`, root lease | memory + lock file | three small duplicates (T8, T10, S4) |

## The two restart checks the work-run verdict rests on (both **read**)

**1. Does the chat refuse a duplicate client message id across a serve restart? Yes, durably, at three layers.**
- The send queue: one file per `(root, sha(client_message_id))`; a second `enqueue` converges on the entry
  (`chat_turn/engine/chat_root_send_queue.py:96`). Test: `tests/agent_runtime/test_busy_root_send_queue.py:133`
  ("the same client message id twice while queued is one turn") and `:115` ("a queued send survives a restart and
  still runs": the entry is left `running`, a new runner runs it once).
- The turn journal: one file per chat, keyed by client message id. A resend of a finished id replays its reply
  (`turn_pipeline/chat_turn_commit/admit.py:552` `_replay_projected`, `:618` `_replay_from_transcript`, both carry
  `reply` and `idempotent_replay`). A resend of an id whose model call may have happened is refused
  `chat_turn_may_have_run` and never runs again (`engine/message_admission.py:21` `refuse_rerun`; it reads the
  record's facts, not its state, so a restart or repair cannot change the answer). Test:
  `tests/agent_runtime/test_turn_that_may_have_run.py:71` and `:93`.
- The session DB: an id the journal has already evicted (it keeps 100 turns per chat and 50 chat files,
  `mission_chat_turns/storage.py:66`) is still found by `has_platform_message_id` across the chat's lineage and
  refused `chat_turn_receipt_missing` (`message_admission.py:45`). Never a second turn.
- The runner states the consequence itself (`chat_root_send_runner.py`, header): "An entry left `running` by a
  serve that died is run again at the next boot: the turn journal dedupes the `client_message_id` … so it is never a
  second turn."

**2. Does a turn's ending read back reliably from the chat after a restart? Yes, through the replay, with one gap.**
- The read is the runner re-presenting the entry: the door answers from the journal and transcript with the same
  payload shape the first run had (`reply` for a finished turn; `budget_exhausted` for an out-of-time turn,
  `admit.py:120`; the provider's refusal block, `admit.py:66`; `chat_turn_may_have_run` with the turn's facts,
  including `stopped`, for a turn that died or was stopped, `mission_chat_turns/states.py:184`). The executor's
  `outcome_of` (`work_store/persona_turn.py`) turns that payload into the row ending, so finished, failed, out of
  time, refused and cut off all read back.
- The settle record is **not** that read: it holds no reply text (`chat_turn_settles.py:91` `TurnOutcome`), and it is
  pruned seven days after its ack. Today the executor uses it only as an "ended" flag.
- **The gap:** the runner removes the queue entry after telling the settle listener even when the listener failed
  (`chat_root_send_runner.py:190-191`, `_tell_settled` swallows the error at `:245-253`). So a write-back that
  fails after the turn ended has nothing left to re-present. Today the run record's `settled` state covers this.
  The lean design closes it in the queue (below), not with a record.
- One thing to check at the cut: a turn the operator stopped must still replay with `stopped: true` at the top of
  the payload, or the row would read FAILED where it reads "stopped" today (`outcome_of` reads the top-level key;
  the replay carries it inside the facts).

So the run records can go.

## Findings to cut, biggest first

Format per finding: what it is; what already holds the facts; the lean replacement; what goes; what must not change;
what Eternia sees; where it lands.

### D2 + D3. A detached dispatch runs its target turn on its own in-process runner — DUPLICATE (~750 lines, **read**)

- **What:** `agent_chat_send(wait=false)` records a row in `mission_chat_dispatches`, then runs the target's turn on
  a private thread pool in the serve (`running_work/dispatch/agent_chat_dispatch/local.py:444`
  `dispatch_detached_turn`), with the request held only in memory. Because of that it carries: an executor that
  grows on demand (`:36`), a supervised-id set (`dispatch_store/supervision.py`), owner pid and start-time columns
  stamped on the row (`local.py:355`), an orphan sweep at boot and every 60 s (`dispatch_store/delivery.py:260-360`),
  cancel marks in memory plus a durable `cancel_requested` column plus a cancel-watch thread polling every 2 s
  (`cancel_watch.py`, `local.py:103-210`, `:472`), a "cancel unanswered for 10 s" sweep (`delivery.py:359-410`), and
  its own wait-for-a-busy-target loop (`local.py:343`).
- **Both machines:** this runner, and the queued-send runner (`chat_turn/engine/chat_root_send_runner.py`), which
  already does all of it for work runs, scheduled prompts and messaging: holds a send until the root is idle, runs
  one turn per root, survives a restart, never runs an id twice, and routes the settle by the entry's origin kind
  (`persona_turn.py` `OriginKind`). The dispatch's own comment in `remote.py` wishes for "a durable copy of the
  spec" that "the local lane does not have either". The queue entry is that copy.
- **Lean:** a local detached dispatch enqueues its request on the target's chat root with origin
  `{kind: dispatch, dispatch_id, …relay chain}` and a `dispatch-<id>` message id. A registered origin listener
  records the completion on the row and queues the delivery on the sender's root, which is what
  `record_completion` already does. Cancel is the queue's remove (not begun) or the turn's own Stop (running), the
  same two arms `PersonaTurnExecutor.stop` has. The row keeps what nothing else holds: who asked whom, the relay
  chain, the outcome text, and whether the sender was told. D3: the delivery's attempt counter is kept twice (row
  `delivery_attempts` with begin/refund, and the delivery entry's own `attempts` in the queue); the queue's stays.
- **Goes:** about 330 lines of `local.py` (pool, marks, busy wait, guarded run), `cancel_watch.py` (72),
  `supervision.py` (75), about 180 of `dispatch_store/delivery.py` (owner stamp, orphan and cancel sweeps, cancel
  ack), the owner / supervisor / cancel columns and their reads in `db.py` and `models.py` (~60), the two sweeps in
  `dispatch_delivery/drain.py` and the boot sweep call in `hermes_cli/harness_parts/serve/boot_sweeps.py:53-70`
  (~40). The cross-install leg (`remote.py`) keeps its retry loop; it can ride the queue later.
- **Must not change:** the sender is told exactly once; a dispatch to a busy target waits instead of failing; a
  dispatch whose serve died still ends (today "outcome unknown", lean: the journal's `interrupted` /
  `chat_turn_may_have_run`, mapped to the same `unknown` word); the dispatch concurrency cap; Stop on a running
  dispatch.
- **Eternia:** `runtime.work.running.list` dispatch rows, `runtime.work.dispatches.settled` (`state`,
  `completed_at`), `runtime.work.cancel` answers (`cancelled`, `cancel_requested`). No name or field changes. One
  value changes meaning: `cancel_requested` (another process owns it) can no longer occur for a local dispatch,
  because the queue is shared by every process of the install.
- **Lands:** `dispatch-records` and `dispatch`, landing C. As its own cut commit **before C** (after A and B), so
  `local.py` moves once, lean. Legacy rows that are `running` under a dead supervisor at the cut read as lost; they
  are not converted.

### A5 + V1. The persona instance's lane state and the run / incident / task vocabulary — REDUNDANT, dead (~600 lines, **read**)

- **What:** `PersonaInstance.state` (`WorkerSessionState`: idle, assigned, running, waiting_on_tool, … eleven
  words), `active_run_id`, `current_assignment_id`, `current_task_id`; `RunState`, `AgentRun`, `RunStore`,
  `IncidentStore`, `ACTIVE_RUN_STATES`; `TaskState` and the two assignment state sets.
- **Evidence it is dead:** the only production writes of `state` set `IDLE` (`chat_binding.py:256`,
  `replicate.py:159`, `chat_turn_commit/settle.py:270`, the namespace seed); `active_run_id` and
  `current_assignment_id` are only ever set to `None` (`settle.py:268-269`). `RunStore` and `IncidentStore` have
  `get` and `list_all` and no writer (`store/base.py:185-197`; `store/locks.py:47` says they "became historical
  READERS"). `TaskState` and the assignment sets have no importer at all.
- **What already holds the fact:** whether an agent is working is the turn journal (`instances_in_turn`,
  `agents/identity/persona_assignments/summary.py:432`) and the chat-root lease. `instance_activity` already
  reads both; its "active lane" arm can never be true.
- **Lean:** delete the fields' readers and the vocabulary; `working` is "a turn of this agent is in flight".
- **Goes:** `vocabulary/states.py` (all but nothing: 89), `vocabulary/run_records.py` (47), the two stores in
  `store/base.py` (~45), the run and incident arms of `observability/health.py` (~200 of 475) and
  `observability/incidents.py` (57), the run arms of `hermes_cli/harness_parts/status/read.py` and `dirty.py`
  (~100), `has_live_run` (`persona_assignments/store.py:356-372`) and its seven call sites, three of the four
  reasons in `agents/profiles/instance_busy.py` (~50), the lane arm in `summary.py:415-428`, the idle write-back at
  every turn settle (`settle.py:255-275`, one instance-row write per turn that changes nothing), the state use in
  `chats/sessions/mission_list.py:65`.
- **Must not change:** an agent mid-turn still reads as working; a rebind or retire of a busy agent is still
  refused. See "Recorded defects" 1: the retire guard is already empty today.
- **Eternia:** `runtime.persona.instance.changed` carries `{state, working, status}`; `state` has only ever said
  `idle`. Keep the field answering `idle` (no wire change), or drop it and say so. `runtime.health` carries run and
  incident counts that are always zero; same choice. Recommendation: keep the field names, constant values, and
  file the removal as an Eternia row.
- **Lands:** `vocabulary`, `agents`, `observability`, `harness-cli`, one edit in `turn-engine` (D) and one in
  `realm-families` (`persona_instance_sync/contract.py:139`, an LL file). The vocabulary, observability and
  harness-cli parts can be cut now. **Do not touch the LL file before LL lands**; its two lines follow after.

### C12. The chat live-log mirror keeps its own write path and dedupe state — REDUNDANT (~600 of 1,280 lines, **listed**)

- **What:** `chats/live_log/chat_live_log/` keeps a JSONL copy of each chat for agent tools to read, written line
  by line as the turn runs (`writes.py` `record_chat_message`), with its own replay-dedupe index seeded from the
  file tail (`files.py:57-80`, `:290-310`), a `backfill_pending` header flag, a `.materializing` claim file with a
  120 s stale rule, and rotation at 10 MB.
- **What already holds it:** the transcript in the session DB. The module calls itself "a regenerable artifact",
  and the one reader (`running_work/dispatch/agent_chat/threads.py:342`) already calls
  `ensure_chat_live_log(materialize=True)` before reading.
- **Lean:** write the file on read, from the transcript, when the chat's lineage stamp moved
  (`chats/sessions/session_lineage_stamp.py` already gives that revision). No per-message writes, no dedupe index,
  no backfill flag.
- **Goes:** the incremental half: most of `writes.py` (225) and `backfill.py` (272), the seen-index and claim in
  `files.py` (~150), the two call sites in the turn pipeline (`chat_history_writes.py`, `mission_chat_steer.py`).
- **Must not change:** the path the tool hands an agent, and that the file is current when the agent opens it.
  **Needs a timing read first** (rewriting a long chat's file per read against appending per message).
- **Eternia:** none.
- **Lands:** `chat-actions`, landing E. Cut **before E**.

### C3. The clarify open-ticket index — REDUNDANT (~400 lines, **listed**)

- **What:** `chats/sessions/persona_chat_continuity/clarify_index.py` (442): a per-chat cache of pointers to open
  clarify tickets, with a completeness marker written last, a rebuild, an invalidate and a sweep. The tickets
  themselves are one file each in a flat folder, and the module calls the index a cache.
- **Lean:** keep each ticket under its chat's folder (`<tickets>/<sha(chat)>/<sha(token)>.json`), so "this chat's
  open tickets" is a folder listing. The ticket (open / answered / rebound / dismissed) stays; it is NEEDED.
- **Goes:** `clarify_index.py` and its calls in `clarify_tickets.py`.
- **Must not change:** an answer still binds to the question it answers; a dismissed ticket stays dismissed.
- **Legacy:** tickets in the flat folder stop binding at the cut (at most seven days of open questions; the
  operator answers in a new message). Not converted, by the owner's rule.
- **Eternia:** `runtime.chat.clarify.dismiss` unchanged.
- **Lands:** `chats` (stays in place). Any time; not in LL or B files.

### L1 + L2. Promoted tool calls and MCP jobs each keep their own background-row machine — DUPLICATE mechanism (~300 lines, **listed**)

- **What:** `chat_tools/long_tool_calls.py` (575) and `chat_tools/mcp_job_wake.py` (448) each keep rows
  (running / ready / failed, plus cancelled / lost), a checkpoint file beside the background-work home
  (`tool_calls.json`, `mcp_jobs.json`), a writer identity of pid and start time, a 30-minute finished TTL, a
  dead-writer filter, a wake event on the completion queue and a `note_wake_settled` removal.
- **Lean:** one row store for "a background thing this serve owns that wakes a chat when it ends", used by both;
  the lost-writer sweep written once. Each keeps only what is its own (promotion threshold; the route map).
- **Must not change:** a promoted call that outlives its serve reads `lost` and wakes its chat once.
- **Eternia:** `runtime.work.running.*` rows of kind `tool_call` and `mcp_job`: unchanged.
- **Lands:** `chat-tools` (stays in place). Any time; lowest priority of the cuts.

### W1. The work engine's run records — REDUNDANT (~250 production lines + ~120 test lines, **read**)

- **What:** `work/boards/work_store/engine.py`: `RecordState` (`:88`), `RunRecord` (`:95`), one JSON file per run
  under `work_runs_dir`, moved starting → running → settled → closed.
- **Field by field:**

| field or state | already held by | verdict |
|---|---|---|
| `ref`, `workspace_id`, `persona_instance_id`, `who` | the row's `TAKEN <date> persona:<id>` claim | derivable |
| `request_id` | the queue entry's origin `{"work": id, "rows": […]}` (`persona_turn.py` `start_from`) and, for an until-done run, the goal binding | derivable |
| `run_id`, `root_session_id`, `client_message_id` | `run_id` is `root/cmid`, `cmid` is `work-<request_id>`, the root is the claimant's chat (`_run_id`, `first_cmid`) | derivable |
| `goal_mode` | the claim's own sidecar `claim_goals/<slot>--<id>.json` (`until_done.py`), then the goal binding | derivable |
| `repeats`, `schedule` | the fire's origin already names the schedule (`SCHEDULE_ORIGIN_KEY`); `repeats` is one more origin key | small fact on the run's first message |
| `ending`, `error` | the turn's reply (the `work_report` block), read back through the replay | derivable |
| state `starting` (written before the start) | exists because the id has a random tail (`os.urandom(3)`, `engine.py:366`) and the enqueue comes after. The enqueue is itself one atomic, idempotent write: a crash before it leaves nothing and the next tick starts fresh; a crash after it leaves an entry the tick finds by its row | not needed |
| state `running` | the queue entry (queued / running) or the goal binding | derivable |
| state `settled` (write-back owed, retried each tick) | nothing today once the entry is removed: this is the gap in check 2 | **needs the one runner change below** |
| state `closed` + reap | exists only to delete the record | goes with it |
| `_ended_before_boot`, `_unreported` (`engine.py:265`, `:309-321`) | exist only to reconcile the record with the queue when they disagree | go |

- **Lean, in three lines:**
  1. Each tick, for every row claimed `persona:<id>`: the run is live if a queue entry on the claimant's root or a
     goal binding names the row; if none does, start one (enqueue with origin work id, rows, schedule, repeats).
     The lane cap counts those live entries.
  2. The ending is the turn's settle, routed by origin as today; a serve that died is covered by the runner
     re-presenting the entry, which replays the real reply.
  3. The queue entry stays until the origin listener has written the ending to the row: the listener answers
     "taken" or "still owed", and an owed entry is re-presented after a wait (the queue's lane entries already work
     this way: `EntryLane.settled -> bool`, `LANE_RETRY_SECONDS`). The write-back steps keep their derived request
     ids (`<request_id>:<verdict>:<step>`), so a repeat cannot double-apply.
- **Goes:** in `engine.py`: `RecordState`, `RunRecord`, `_record_path` / `_save` / `_drop` / `records`,
  `_settle_pending`, `_fresh`, `_unreported_end`, `_ended_before_boot`, `_reap`, the record arms of `_hand_off`,
  `_adopt_row`, `_begin`, `on_settle`, `stop`, `_record_ending`, `_write_back` (674 → about 440). Also
  `work_runs_dir` (`work/locations.py:62`), the two door names (`work/__init__.py:194`, `:272`), the record read in
  `work/boards/run_targets.py:17-19` (it joins by queue entry and binding instead) and in
  `realms/rekey/realm_rekey_triggers.py:150-153` (a work run is a chat turn: the turn and queue facts it already
  reads cover it). Tests: `test_engine.py:291-345` (four record tests) are rewritten as two consumer tests.
  The `WRITE_BACKS` table stays as it is: it is a mapping, not state.
- **Must not change:** no double run after a crash; the outcome always reaches the row; a repeating schedule
  releases its row on DONE; the lane cap; a refused start leaves the row untouched; the schedule's `last_result`.
- **Behaviour that changes, on purpose:** a run that finished while the serve was down is written back with its
  real ending. Today it is written FAILED "the run ended while the serve was down"
  (`test_engine.py:291`), although the reply is in the chat.
- **One window to design at the cut:** an operator Stop of a run not yet begun removes the entry and then writes
  the row. A crash between the two leaves a claimed row with no entry, which the lean tick would start again
  (today it reads FAILED). Write the row first, then remove the entry, and have the tick drop an entry whose row is
  no longer claimed by its agent.
- **Eternia:** nothing carries the record. `runtime.work.inspect` run targets (`ref`, `work_id`, `cancel`,
  `restart`) and the re-key refusal's `running: work_run` word keep their shape.
- **Lands:** `work-runs`, landing A (end-state-target-map-2026-12-20 L1). **Cut before A**, so the lean engine is what moves. Record
  files on disk at the cut are ignored, not converted: a run in flight at that moment keeps its queue entry and
  settles through it.

### C7. The worker conversation turn table — REDUNDANT, dead (~200 lines, **read**)

- **What:** `chats/sessions/conversations/store.py` (141) `ConversationStore` with `conversation_turns`
  (dispatching / running / completed / stopped / failed / unknown, a one-unsettled-turn index, a boot `recover`).
- **Evidence:** no production code constructs `ConversationStore` or writes a turn row; the only reference outside
  its file is the lazy name on the chats door (`chats/__init__.py:124`). The turn states in `model.py:41-50` have
  no other user.
- **Goes:** `store.py`, the turn types in `model.py`, the door names, their tests. Whether the routes and
  migration tables have a live reader is for the cutting lane to confirm (none found).
- **Eternia:** none. **Lands:** `chat-actions`, landing E. Cut **before E** so two files are deleted, not moved.

### T2. The legacy streaming turn states — REDUNDANT, legacy (~150 lines, **read**)

- **What:** `running`, `completed`, `failed` in `chat_turn/engine/mission_chat_turns/states.py:63-73`, the
  legacy-to-journal map (`:198`), `next_turn_state`'s legacy lane (`:332`), the persist outcome words for it.
- **Evidence:** the file itself: "Written by the pre-journal persist lane; never produced by
  `transition_mission_chat_turn`"; `chat_admission.py:46`: "`running` is the legacy pre-journal spelling no live
  transition produces". The elements flush (`stream.py:99`) always follows the `pending` write-ahead (`:216`).
- **Goes:** the three states, their bucket memberships, the map, the legacy arm, and their rows in the readers'
  tables (`running_work/running/ended.py`, the history markers). A stored record in a legacy state reads as no
  known state, as `outcome_unknown` already does.
- **Eternia:** `journal_state` can no longer say `running` / `completed` / `failed`; it does not today.
- **Lands:** `chat-turn` (records; stays in `chat_turn/`), landing C. Cut before C.

### T3. The accept receipt's settled half — DUPLICATE of the journal (~150 of 579 lines, **read** for purpose, **listed** for lines)

- **Needed part:** the spawn decision ("this runtime already handed this id to a worker"), written before the
  worker starts, and the `allocating` state of a first send that has no chat yet. The journal cannot answer either
  (`chat_turn/locations.py:55-66`).
- **Duplicate part:** `settled`, `exit_code`, and the boot repair that settles a dead owner's receipt with exit 130
  (`chat_turn_reservations.py:327`, `:438`). The journal owns the outcome; a resend is answered from it.
- **Lean:** the receipt is a marker; "settled" is read from the journal, "owner gone" is computed on read.
- **Eternia:** the `runtime.chat.message` replay ack carries `state`, `settled`, `exit_code`: the values would come
  from the journal. Same fields.
- **Lands:** `chat-turn`, landing C. Cut before C. Medium confidence: read `first_send_start.py` first.

### K1. Slot setup runs — REDUNDANT in part (~150 of 560 lines, **listed**)

- `workspaces/slots/workspace_slot_runs.py` + `workspace_slot_setup.py` keep `machine_slot_runs.json`
  (running / succeeded / failed / stopped / lost) for a command that is itself a terminal session the process
  registry already records and persists (`work_id "terminal:<id>"`; `settle_run` reads the ending from it).
- **Lean:** the row keeps the step, the slot and the typed reason; running / ended is read from the registry
  session. The in-process phone clone has no session and keeps its own status.
- **Eternia:** `runtime.workspace.recipe.show` `last_run` unchanged. **Lands:** `workspaces` (stays). Any time.

### The small ones (**listed** unless marked)

| id | what | duplicate of | lean | lines | lands |
|---|---|---|---|---:|---|
| D4 | `dispatch_delivery_drain.json` mirror (`live`, `pid`, heartbeat each 60 s) | only the socket-owner serve runs the drain; that serve's own record says it is alive | `harness status` asks the owner serve, or reads its record | ~80 | dispatch, C |
| T6 | steer `active.json` `execution_state` active → completed, with pid | the chat-root lease owner file (pid, acquired) | "a turn takes steers" = the lease is held; inbox, ack and owed ledger stay | ~60 | turn-engine, D |
| T8 | `chats/sessions/chat_activity.py:85-140` running-turn counter per chat | the live-turn registry `chat_turn/engine/live_turns.py` (same process, same enter / exit) | `busy` on chat rows reads live turns | ~60 | chats / turn-engine, D |
| S4 | `TurnClaims` in `hermes_cli/harness_parts/serve/request_pool.py:236-260` (**read**) | the accept receipt and the journal's duplicate-in-flight answer; its own docstring says the journal "kept that correct" and this saves the second handler's preparation | answer at the worker's door from the accept receipt | ~60 | serve-process, **B** |
| T10 | `_ACTIVE_RUNS` counter in `profile_runner/workdir.py:341` | the root-lock table beside it | count the lock holders | ~20 | operator-turn, D |

## What lands in LL or B (urgent)

**LL (scopes, realm-families, realm-sync, realms, flow-charts, board's slot): no cut is needed first.** Every
machine in the files LL moves is NEEDED (table below, R and K rows). Two LL-area files get a follow-up edit from a
cut elsewhere, and neither should be touched until LL has landed:
1. `realms/rekey/realm_rekey_triggers.py:150-153` reads the work run records (W1). It stays in place in LL; the
   W1 cut repoints six lines.
2. `realms/sync/persona_instance_sync/contract.py:139` names the dead instance fields (A5). It moves in LL to
   `realm_families/`; the A5 cut edits it after.

**B (serve / rpc-methods split, serve-process out of harness-cli): move everything as it is; no cut first.**
Flagged so B's lane knows which of its files change soon after:
1. `harness_parts/serve/request_pool.py` `TurnClaims` (S4): moves as is, cut after B.
2. `harness_parts/serve/boot_sweeps.py:53-70` and `background_workers.py`: the dispatch restore sweep and the
   cancel watch go with D2, after B.
3. `harness_parts/serve/queued_turns.py:138` builds the work engine: W1 keeps the constructor, so no edit.
4. `harness_parts/serve/settle_push.py`, `settle_commands.py`, `serve/rpc/serve_rpc/settles.py`: the undecided T4.
   Move as is.
5. `serve/socket/instance_push.py` `_ANNOUNCED` keeps `(state, working)` per agent and is never pruned; `state` is
   the dead A5 field. Two lines, after B.

**The one ordering that matters: W1 before landing A**, because L1 moves `engine.py` into `work_runs/`.

## Not decided (owner questions)

1. **T4, the settle-push outbox** (`chat_turn/engine/chat_turn_settles.py` 635, serve half ~500): a per-turn
   record pending → acked / undelivered with retries, an ack op, `runtime.settles.list` / `rearm` and a CLI verb,
   so Eternia is told a turn ended even if its stream went quiet. The event journal already carries
   `persona_chat.turn_ended` with the turn's state and is replayable by cursor (`runtime.events.after`,
   `store/event_cursor.py`). Two delivery guarantees for one fact. Removing the outbox changes what Eternia listens
   to (`turn_settled` frame, `settle_ack`), so it is an owner decision with an Eternia task, not a cut.
   Recommendation: keep for now; decide after the turn-engine landing (D). Deviation from the brief's "prefer
   reading state where it already lives": the wire would change.
2. **T13, the native execution record** (`chat_turn/engine/gateway/session_execution.py` and its recovery files,
   ~600): running / complete / interrupted / error / unknown per execution id in the session DB, beside the turn
   journal's record of the same turn. I did not establish which callers need it that the journal cannot serve
   (group-chat attempts recover through it), so no verdict. A read for the operator-turn lane before landing D.

## Recorded defects (seen, not fixed; for rows under the owning tasks)

1. **The "agent is working" guard on retire, delete, park and repair is empty.** `has_live_run`
   (`agents/identity/persona_assignments/store.py:356`) reads `RunStore` for `instance.active_run_id`; nothing
   writes either. Seven guards (`retire.py:80`, `replicate.py:202`, `:251`, `repair.py:216`,
   `agent_copy_delete.py:201`, `staff.py:107`, `persona_instance_identity.py:98`) always pass. Whether another
   check (the chat lease) stops a retire mid-turn was not traced. Evidence: static read.
2. **A lens receipt stranded in `forging` has no sweep** (`lens/store_receipts.py`, `trigger.py`): a serve that
   dies between the receipt write and the turn leaves it `forging`; re-entry answers the same chat, but nothing
   settles the receipt. Evidence: helper inventory, not read by me.
3. **The work engine fails a finished run after a restart** (`engine.py:309-321`), described under W1.

## All 101 machines

Verdict key: N needed, R redundant, D duplicate, ? not decided. "holds" says what nothing else does (for N) or
who already has it (for R / D).

| id | machine | where | v | holds / held by | final feature, landing |
|---|---|---|---|---|---|
| W1 | work run record | `work/boards/work_store/engine.py` | R | queue entry + journal + claim | work-runs, A |
| W2 | claim goal-mode sidecar | `work_store/until_done.py` | N | the mode a claim asked for (row grammar is shared) | work, A |
| W3 | goal binding and park | `chat_turn/engine/chat_goal.py` | N | which run owns a chat's goal across passes; stopping, checking | turn-context, D |
| W4 | batch and lane machine | `work/boards/batch/machine.py`, `manifest.py` | N | the landing workflow and owner approval; one append-only note, no memory | work-runs, A |
| W5 | armed schedules and last result | `work_store/schedule_store.py`, `serve_scheduler.py` | N | what is armed, next fire, missed slots | work-runs, A |
| W6 | executor run status | `work_store/executor.py`, `persona_turn.py:status` | N | derived on read, stores nothing | work-runs, A |
| T1 | turn journal | `chat_turn/engine/mission_chat_turns/` | N | the authority for a turn | chat-turn, C |
| T2 | legacy streaming states | `mission_chat_turns/states.py:63-73` | R | the journal states | chat-turn, C |
| T3 | accept receipt | `chat_turn/engine/chat_turn_reservations.py` | D | spawn decision is needed; settled half is the journal's | chat-turn, C |
| T4 | settle-push outbox | `chat_turn/engine/chat_turn_settles.py` | ? | question 1 | chat-turn / serve-process |
| T5 | busy-root send queue | `chat_root_send_queue.py`, `chat_root_send_runner.py` | N | the durable list of turns still to run | chat-turn / turn-engine, C-D |
| T6 | steer inbox, ack, owed ledger, `active.json` | `mission_chat_steer.py`, `leftover_steer.py` | D | cross-process steer hand-off is needed; `active.json` is the lease | turn-engine, D |
| T7 | live-turn registry | `engine/live_turns.py` | N | live tool calls and stop handles of this process | chat-turn, C |
| T8 | running-turn counter | `chats/sessions/chat_activity.py` | D | T7 | chats |
| T9 | admission counters, idle keeper | `turn_activity.py`, `idle_turn_keeper.py` | N | accepted but not yet anchored | turn-engine, D |
| T10 | root run locks, `_ACTIVE_RUNS` | `profile_runner/workdir.py` | D | locks needed; the counter is the lock table | operator-turn, D |
| T11 | turn budgets (wall, run ledger, tokens) | `turn_budget.py`, `run_budget.py`, `record/turn_token_budget.py` | N | spend within one turn | chat-turn / turn-engine |
| T12 | operator gateway session actors | `operator_gateway_*.py` | N | a chat's attachment to the in-process engine | operator-turn, D |
| T13 | native execution record | `engine/gateway/session_execution.py` | ? | question 2 | operator-turn, D |
| T14 | prewarm workers, readiness set | `chat_turn/warmup/` | N | warm queue of this process | chat-warmup, C |
| T15 | chat-root lease | `chats/…/persona_chat_continuity/lease.py` | N | the cross-process "a turn runs here" | chats |
| T16 | resident-actor registry | `…/runtime_registry.py` | N | the live agent kept per chat | chats |
| T17 | presence events | `chat_turn_presence.py` | N | emits only | turn-engine, D |
| C1 | Home's ready next chat | `chats/sessions/home_next_chat.py` | N | which empty chat is ready | chat-open, C |
| C2 | clarify ticket | `clarify_tickets.py` | N | question ↔ answer binding | chats |
| C3 | clarify open-ticket index | `clarify_index.py` | R | the ticket files | chats |
| C4 | chat-root mint receipt | `persona_chat_mints.py` | N | idempotent create | chat-actions, E |
| C5 | dispatch leads, dispatched turns, approval deadlines | `session_controls.py` | N | per-process approval routing | chat-actions, E |
| C6 | saved chat controls | `session_control_store.py` | N | approval mode, tier | chat-actions, E |
| C7 | worker conversation turns | `conversations/store.py` | R | nothing writes it | chat-actions, E |
| C8 | worker peers, process index | `conversations/native_peer.py`, `process_index.py` | N | child processes Eternia reaps | chat-actions, E |
| C9 | chat head pointer | `chat_head_records.py` | N | where chats live | chats |
| C10 | undo / redo record, history receipt, fence | `chats/history/operator_undo.py` … | N | a destructive multi-store step | chat-history, E |
| C11 | checkpoint restore receipt | `checkpoint_reviewed_restore.py` | N | restore outcome and pins | chat-history, E |
| C12 | chat live-log mirror | `chats/live_log/chat_live_log/` | R | the transcript | chat-actions, E |
| C13 | shared-chat export cursor, fold offsets | `workspace_shared/` | N | what was already published | work, A |
| C14 | chat-moves ledger | `agents/…/chat_moves.py` | N | who holds a moved chat | agents |
| L1 | promoted tool-call rows | `chat_tools/long_tool_calls.py` | N | a call that outlived its turn | chat-tools |
| L2 | MCP job wake rows | `chat_tools/mcp_job_wake.py` | D | same machine as L1 | chat-tools |
| L3 | MCP progress relay, foreground watch | `mcp_progress_relay.py`, `foreground_watch.py` | N | live progress of this process | chat-tools |
| L4 | chat tool permission records | `tool_permissions.py` | N | a timed elevation | chat-tools |
| L5 | app-function catalogs | `app_functions/launcher_app_functions.py` | N | what each connection declared | chat-tools |
| A1 | agent-create reservation, placement claim | `agents/create/agent_create_reservations.py`, `recovery.py`, `resume.py` | N | resume of a multi-step create | agent-lifecycle, C |
| A2 | agent edit receipt, review marker | `identity/edits/receipts.py` | N | reviewed edit replay | agent-lifecycle, C |
| A3 | retire tombstone and receipt | `persona_assignments/retire*.py` | N | an agent is retired | agents / agent-lifecycle |
| A4 | agent delete receipt | `create/agent_copy_delete.py` | N | delete replay | agent-lifecycle, C |
| A5 | instance lane state | `vocabulary/states.py`, instance row | R | the turn journal | vocabulary, agents |
| A6 | charsheet draft stage, revisions, lock, slots | `agents/characters/charsheet/` | N | a drawing in progress | characters, E |
| A7 | character assignment record | `character_assignment.py` | N | revisioned choice | agents |
| A8 | skill lends | `subagents/skill_lends.py` | N | what a child was lent | agents |
| A9 | subagent command receipts, spawn pause | `subagents/commands.py`, `spawning.py` | N | idempotent child commands | agents |
| A10 | seed receipts and markers | `create/persona_seed_defaults.py`, `fresh_install_seed.py` | N | what the seed owns | agent-lifecycle, C |
| V1 | run, incident, task vocabulary and stores | `vocabulary/states.py`, `run_records.py`, `store/base.py`, `observability/health.py` | R | no writer | vocabulary, store, observability |
| V2 | event log, rotation, cursor | `store/events.py`, `event_rotation.py`, `event_cursor.py` | N | the journal | store |
| V3 | active pointer, archive flags, delete ledger, conflict sidecars | `store/base.py`, `ledgers.py`, `conflicts.py` | N | scope and merge facts | store |
| V4 | client requests, parent watch | `vocabulary/client_requests.py`, `parent_watch.py` | N | open requests to Eternia | vocabulary |
| D1 | dispatch row (link, outcome, delivered) | `running_work/dispatch/dispatch_store/` | N | who asked whom and whether they were told | dispatch-records, C |
| D2 | dispatch target-run supervision | `agent_chat_dispatch/local.py`, `cancel_watch.py`, `supervision.py` | D | the queued-send runner | dispatch, C |
| D3 | delivery attempts on the row | `dispatch_store/delivery.py:37-97` | D | the delivery entry's attempts in the queue | dispatch-records, C |
| D4 | delivery drain, telemetry, mirror file | `dispatch_delivery/drain.py`, `accounting.py` | R | drain needed; mirror is the owner serve's record | dispatch, C |
| D5 | build rows: registry, sweep, history, restart marks | `running_work/running/builds/` | N | builds outside any turn | running-work |
| D6 | running-work projection | `running_work/running/` | N | derived on read | running-work |
| D7 | approval presence, process presence | `approval_presence.py`, `process_presence.py` | N | pending approvals of this process | running-work |
| X1 | discussion runs, members, commands | `discussions/run_store.py` | N | a group chat's phases | discussions |
| X2 | discussion attempts | `discussions/attempt_store.py` | N | waiting-for-input and continuation (running / terminal overlap T13) | discussions |
| P1 | peer grants, accepts, offers, reverse lanes | `peer_calls/grants.py`, `reverse_lane/` | N | who may call whom | peer-calls |
| P2 | pair calls, dialers | `peer_calls/pair_call/` | N | live calls | peer-calls |
| P3 | messaging lane, status feed, approval cards | `messaging/platforms/` | N | bot bridge state | messaging |
| P4 | launcher supervision, game watch | `launcher_supervision/` | N | relaunch budget, play sessions | launcher-supervision |
| S1 | serve lifetime and drain | `harness_parts/serve/session.py`, `drain.py` | N | this process | serve-process, B |
| S2 | inflight request table | `serve/argv_lane.py`, `lanes.py` | N | requests in this process | serve-process, B |
| S3 | busy / idle holds | `serve/lifecycle/serve_idle.py` | N | derived | serve |
| S4 | `TurnClaims` | `serve/request_pool.py` | D | accept receipt, journal | serve-process, B |
| S5 | serve registry rows, ended sidecars, end reason | `serve/registry/`, `end_reason.py` | N | which serves exist and why one ended | serve / serve-process, B |
| S6 | socket owner lock and record | `serve_socket/owner_lock.py` | N | who owns the socket | serve |
| S7 | listener, admission, gateway reconciler | `serve_socket/server.py`, `admit.py`, `gateway_listener/` | N | connections | serve |
| S8 | subscriptions, instance push marks, list followers | `serve/socket/*.py` | N | who watches what | serve |
| S9 | queued-turn peers, turn requester tokens | `queued_turn_origin.py`, `turn_tokens.py` | N | reply routing | serve-process, B |
| S10 | update restart settle, bytecode sweep lock, boot marks | `hermes_cli/fork_install/` | N | install steps | install-and-update |
| R1 | re-key journal, triggers, owner binding, parked agents | `realms/rekey/` | N | an owed multi-step rename and its id map | realms, LL |
| R2 | sync status sidecar | `realm_sync/sidecar.py` | N | a cache by design (the snapshot's only sync read) | realm-kit / realm-sync, LL |
| R3 | last-pull receipt | `realm_sync/pull_receipt.py` | N | sealed pull outcome | realm-sync, LL |
| R4 | preimage journal | `realm_sync/journal.py` | N | undo of a multi-file change | realm-sync, LL |
| R5 | revocation mark, shared-from | `realm_kit/revocation.py` | N | access was lost | realm-kit |
| R6 | adopted-head marker | `realm_sync/adoption.py` | N | what the store adopted | realm-sync, LL |
| R7 | baselines, conflict parks, held ledgers, dropped steering | `realms/sync/*`, `realm_kit/realm_held.py` | N | the merge base | realm-families, LL |
| R8 | realm delete / lift ledgers | `realm_sync/ledgers.py`, `store/ledgers.py` | N | tombstones that travel | realm-sync, LL |
| K1 | slot setup runs | `workspaces/slots/workspace_slot_runs.py`, `_setup.py` | R | the process registry session | workspaces |
| K2 | slot fills, slot document, machine report, worktree ledger | `workspaces/slots/` | N | this machine's folders | workspaces |
| K3 | workspace create receipt, scope activation order | `workspaces/manage/` | N | idempotent create | scopes, LL |
| K4 | office actors and board cards (active / archived, tombstones, card receipts) | `office/`, `board/` | N | the records themselves | office, board |
| K5 | staged skill review, next-turn skill queue | `skills/review_*.py`, `queued.py` | N | pending approvals, lent skills | skills |
| K6 | MCP resident scopes, call budget | `mcp/admission/` | N | admitted servers of this process | mcp |
| M1 | provider sign-in session | `providers/signin.py` | N | a sign-in in progress | providers |
| M2 | local llama operations, server, models, leases, setup, config journal | `providers/local_llama/` | N | local model lifecycle | providers |
| M3 | model memory admission | `providers/model_admission.py` | N | memory reservations | providers |
| M4 | lens monitors, episodes, receipts, actions, digests, schedules, push door | `lens/` | N | Lens's own domain (defect 2) | lens |
| M5 | pairing codes, device rows, peer trust, peer cache | `devices/` | N | trust | devices |
| M6 | prompt-context rows and index | `prompt_observability/context_store.py` | N | a cache with a dirty flag | prompt-observability |
| M7 | console draft attempts, turn captures | `console/drafts/` | N | suggestion jobs | console |
| M8 | speech model slots, streams, synthesis jobs | `speech/` | N | loaded models | speech |

Not judged (seen, too small or not opened): `work_store/activity.py` (workspace card counts),
`chats/…/wire.py` boundary-drift records, `chats/sessions/chat_standing_rule.py`, the plugin-uses record in
`chat_turn/warmup/plugin_uses.py`.

## Order of the cuts against the landings

| when | cut | why then |
|---|---|---|
| before A (now) | W1 work run records | L1 moves `engine.py`; the lean file moves once |
| any time, not in LL or B files | V1 (vocabulary, observability, harness-cli parts), C3, K1, L2 | files stay where they are |
| after LL | A5's line in `persona_instance_sync/contract.py`; W1's lines in `realm_rekey_triggers.py` if W1 lands after LL | LL is move-only |
| after B | S4, the serve-side lines of D2, `instance_push` | B is move-only |
| before C | D2 + D3 + D4, T2, T3, A5 (agents side) | their files move in C |
| before D | T6, T8, T10; decide T13 | turn-engine and operator-turn move in D |
| before E | C7, C12 | files deleted or halved before they move |

No slimming goes inside a move landing (runbook "Move-only commits"); each is its own cut commit before the landing
that moves the file, or after it for files already moved.

Total if all 17 land: about **3,800 production lines** (D2+D3 750, A5+V1 600, C12 600, C3 400, L2 300, W1 250,
C7 200, T2 150, T3 150, K1 150, D4 80, T6 60, T8 60, S4 60, T10 20). The two undecided ones hold about 1,700 more.
