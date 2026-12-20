# Daemons, engines and recovery layers in the fork: which are redundant, which are duplicated, which are needed (hermes-agent, read-only)

Lane w1220zf-hmdaemonsweep, 2026-12-20. Read on `origin/main` `6424fcc9c4` of `hermes-agent`. Nothing was committed.
Scope: `agent_runtime/**` (with `serve_process/` and `rpc_methods/`), `hermes_cli/harness_parts/**`,
`plugins/eternia-harness`, `plugins/eternia-lens` (the only two plugin folders that are not on `upstream/main`).
Upstream files were read only to name the mechanism a fork loop runs beside.

The owner's rule (2026-12-20): no state machines in general; board work is daemonless and stateless for the most
part; the agent marks its own rows complete; a turn that breaks is the agent loop's problem, so a fork layer that
supervises, retries, recovers, watches or ticks around a turn is suspect.

How it was done: four Sonnet helpers listed every thread, timer, pool, tick or poll loop, sweep, retry loop and
dead-owner check per folder (189 inventory entries, paths and lines, no opinion). Every verdict is mine. Each cut
is marked **read** (I read the code that decides it) or **listed** (judged from the inventory and the module's own
header; the lane that cuts it reads it first). Line counts are production lines, about ±30%.
Cross-references: `docs/agent-runtime-harness/planned/state-machine-sweep-2026-12-20.md` ids (W1, D2, T4 …), filed as
`TASK-HERMES-NO-STATE-MACHINE-KEEPS-WHAT-A-TURN-ALREADY-RECORDS`; `docs/agent-runtime-harness/planned/end-state-target-map-review-2026-12-20.md` item 2.

## Headline

- **82 loops** found (a "loop" is one mechanism: its thread or timer, its pass, its sweep).
- **8 REDUNDANT, 14 DUPLICATE, 60 NEEDED.**
- **13 of the 22 are already inside a filed row**; this sweep adds lines or a missed rider to 5 of them.
  **9 are new.**
- **Lines that would go: about 1,860 new**, on top of about 1,680 that the filed rows already count for the same
  loops (D2+D3 750, L2 300, W1 250, T3 150, K1 150, D4 80). The settle-push outbox (about 1,100) stays behind its
  owner decision, and the goal continuation (about 250) behind the send-queue decision.
- A serve that owns its store runs **17 life-long threads** after `ready` (table below), nine of them ticking
  at 5 s or faster. Under the cuts here it runs 14, and 13 if the outbox goes.
- **Upstream already drains background completions in the serve.** Every chat turn now runs through upstream's
  in-process `tui_gateway`, whose per-session poller (`tui_gateway/session_notifications.py:884`
  `_notification_poller_scoped_loop`) delivers finished background work. The fork's own comment calls it "the one
  completion drain" (`chat_turn/engine/operator_gateway_door.py:213`). The fork's 5 s delivery drain still reads
  the same queue beside it. This is the largest new finding (N1).

The life-long threads of an owner serve today (`serve_process/background_workers.py:52-131`):

| thread | period | verdict |
|---|---|---|
| liveness pump | 5 s | needed (question 3) |
| settle pusher | 1 s | redundant, behind owner decision (T4) |
| build tick | 30 s | needed |
| dispatch delivery drain | 5 s, sweeps 60 s | duplicate (N1, D2, D4) |
| realm re-key ticker | 20 s | duplicate of its other triggers (N6) |
| work engine | 15 s | redundant (W1 row, ruled) |
| serve scheduler | 60 s | needed (owner ruling 2026-12-11) |
| brain remote ticker | 5 s | needed (owner ruling 2026-11-02) |
| realm-less chat fold | 300 s | needed |
| queued-send runner | 1 s or wake | needed |
| messaging lane | 5 s, 0.25 s slices | needed |
| Lens poller | 1 s | needed |
| Lens forge | 1 s | needed |
| Lens ingress + its stop thread | on request | needed |
| discussion room driver (upstream's file) | 0.5 to 2 s | needed |
| socket accept | blocking | needed |
| stdio reader | blocking | needed |

## Findings to cut, biggest first

Format per finding: what it is; what already does the job; what replaces it; what goes; what must not change; what
Eternia sees; where it lands.

### N1. The delivery drain's completion pass runs beside upstream's poller — DUPLICATE (~800 lines, **read** in part) — new

- **What:** `running_work/dispatch/dispatch_delivery/drain.py:263-297` wakes every 5 s and calls
  `completions.py:272` `drain_background_completions`: `BackgroundDrain.run` (`:375`) takes the parked events,
  then reads `process_registry.drain_notifications` itself, and for each event proves ownership, probes the sender
  idle, takes the durable claim, forges a delivery turn and settles the claim (`own`, `probe`, `claim`,
  `forge_turn`, `settle`, `:416-599`), with a process-local attempt cap (`_background_attempts`) and a telemetry
  ledger of every bounce (`accounting.py` `_DrainTelemetry`, `:118-305`).
- **Why it existed:** its docstring (`completions.py:277`): "the CLI and the gateway have drained it for a long
  time; serve never did". That stopped being true when turns moved onto the in-process `tui_gateway`.
- **What does it now:** upstream's per-session poller, started by `tui_gateway/session_registry.py:150`, drains
  the same `completion_queue`, routes by owner, drives the same `claim_event_delivery` /
  `complete_event_delivery` protocol, sweeps orphaned completions
  (`async_delegation.maybe_sweep_orphaned_completions`), and parks an event whose owner session is not open
  (`tui_gateway/notification_park.py`). The fork already receives those deliveries as operator turns
  (`operator_gateway_door.py:206-229` `_gateway_turn` → `_deliver`).
- **What only the fork lane still does:** deliver an event parked for a chat whose engine session is not open
  (`completions.py:398` `_parked`: "this lane is that return").
- **Lean:** the lane keeps one small step: claim the park through the public door
  (`upstream_doors/tui_sessions.py:77`) and enqueue a delivery send on the chat's root, the way a finished
  dispatch's delivery already rides the send queue (`DispatchDeliveryLane`, `drain.py:102-175`). The queue gives
  the busy wait, the attempt cap and the restart survival. The step runs on the queued-send runner's own pass, so
  the drain thread goes. No second reader of `completion_queue`.
- **Goes:** about 450 of `completions.py` (599), about 300 of `accounting.py` (475, beyond D4's 80), the loop in
  `drain.py` (~60), `start_delivery_drain` in `background_workers.py:102-106`.
- **Must not change:** a finished background terminal, delegation, promoted tool call or MCP job reaches its chat
  exactly once; the `async_delegations` row ends `delivered`; an event for a retired agent is dropped with a
  warning.
- **To read before cutting:** which events the fork pass wins today against the poller (both read one queue), and
  whether a chat with no open engine session can receive one from the poller at all.
- **Eternia:** `runtime.operator.channel.deliveries.changed` unchanged. `harness status --json` loses the drain's
  bounce counters (CLI output, not an RPC). `dispatch_delivery_drain_skipped` log line goes.
- **Lands:** `dispatch`, landing C. Cut **before C**, in the same lane as D2 (they share `drain.py`).

### T4. The settle pusher and its outbox — REDUNDANT (~1,100 lines, **listed**) — row `RT-SM-THE-SETTLE-PUSH-OUTBOX-IS-DECIDED-AGAINST-THE-EVENT-JOURNAL`

- The state sweep left this undecided. Under the owner's rule the verdict is REDUNDANT: the event journal already
  carries `persona_chat.turn_ended` and replays by cursor (`runtime.events.after`). It still changes Eternia's
  wire, so it stays an owner decision with an Eternia task.
- **What the row misses (the loop side):** the pusher is a thread on **every** serve, also one that does not own
  the store (`serve_process/settle_push.py:133-152`, 1 s tick); it carries its own backoff (2 to 32 s, six
  attempts), a one-hour "no listener" rule, an hourly prune and a re-arm verb; it starts one extra thread per
  direct send for the Work engine's settle (`settle_push.py:103-126` `_goal_after_direct_turn`, which goes with
  W1); and `queued_turn_origin.py:59-63` keeps a one-hour table of device sinks only so a queued turn's settle
  finds its sender.
- **Eternia:** `turn_settled` frame, `settle_ack` / `settle_acked` op, `runtime.settles.list`,
  `runtime.settles.rearm`, `harness serve settles`. All would go; nothing changes until the owner decides.
- **Lands:** `chat-turn` / `serve-process` (B landed). After landing D, as the row says.

### D2 + D3. The dispatch runner — DUPLICATE (~750 lines, **read** by the state sweep) — row `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER`

Already filed: the supervisor pool, the busy-target wait (2 s poll), the cancel-watch thread (2 s poll), the
orphaned-dispatch sweep (boot and every 60 s), the unanswered-cancel sweep (every 5 s). **What the row misses:**

- **`agent_chat_dispatch/native.py:156-230` `run_turn`** (~110 of 256 lines, **listed**): a second supervision
  loop inside the pool worker. It starts the turn on its own thread, joins it every 0.5 s, interrupts it at budget
  plus 120 s, and marks it `abandoned` after 30 s more. The send runner's turn already has the wall budget and
  Stop. It goes with D2; the row's "Goes" list does not name it.
- **`agent_chat_dispatch/remote.py:245-310`** (~120 of 524, **listed**), the cross-install retry loop: dial, 5 s
  flat backoff, eight attempts. DUPLICATE of the send queue's lane retry (`LANE_RETRY_SECONDS`, the lane's cap).
  D2 defers it ("can ride the queue later"); it should be a named follow-up, not left open.
- **The skill-lend sweep** rides the drain's 60 s pass (`drain.py:212-225` →
  `agents/subagents/skill_lends.py:102-124`, ~30 lines, **listed**): it deletes lend records of children that are
  gone. REDUNDANT as a loop: filter a gone child's record where lends are read. It must not be left without a
  caller when the drain goes.
- **Lands:** `dispatch`, landing C; before C.

### W1. The work engine's tick — REDUNDANT (~300 lines beyond W1's 250, **read**) — row `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS` (ruled)

- The owner's ruling on the row already says: no run records, no write-back table, no tick loop beyond starting the
  turn a claim or a schedule asks for. This sweep adds what hangs on the loop.
- **What the tick does today** (`work/boards/work_store/engine.py:267-284`, thread at `:642-674`, 15 s): retries
  write-backs, then **syncs every board of every workspace** (`_start_claimed` `:325-356`, a git fetch per board
  on an eight-thread pool, `work/boards/sync.py:117-122`) to find rows claimed `persona:<id>`, starts their runs,
  reaps records.
- **Replacement:** the claim starts the turn. `runtime.work.claim` (`work/boards/store.py:229`) and a schedule
  fire enqueue the agent's turn on its chat root at that moment; the agent marks its row with its own row tool.
  Nothing polls the boards.
- **Three riders on the tick need a home or go** (the row does not name them):
  1. `on_tick` → `PersonaTurnExecutor.wake_parked` (the parked-goal waker, G1 below).
  2. `after_tick` → `batch/dispatcher.py:550-561` `tick` (starts batch lanes the budget or idle box now allows).
     The batch machine is NEEDED (W4); its clock moves to the scheduler's 60 s tick, the one timer that stays.
  3. `activity.record_view` (`engine.py:352`): the workspace card's task counts are written only because "the
     tick has read every board anyway". Without the tick they are counted when the snapshot is read, or when the
     writer writes a row.
- **Also goes:** `start_work_engine` and its wiring in `serve_process/queued_turns.py:139-181`; the `_refused`
  memo; `executor.on_settle`; the engine's `last_result` write for a scheduled run (read from the chat instead).
- **To check at the cut:** a row claimed for a local agent on another machine reaches this one only by git pull.
  Today the tick finds it. Decide whether such a claim starts a turn here, and if so on which event.
- **Must not change:** a claim starts exactly one turn; the lane cap; a refused start leaves the row untouched.
- **Eternia:** `runtime.work.*` names and fields unchanged. The row's ending now comes from the agent's own edit,
  so a run cut off mid-turn leaves the row claimed until someone looks (the ruling accepts this).
- **Lands:** `work-runs`, landing A. **Before A**, with W1.

### G1. Goal continuation and the parked-goal waker — DUPLICATE of upstream (~250 lines, **read**) — `docs/agent-runtime-harness/planned/end-state-target-map-review-2026-12-20.md` item 2, row "goal continuation"

- **What:** `chat_turn/engine/chat_goal_loop.py` (204): after each turn the fork queues the goal's continuation
  as the chat's next send, or parks it (`chat_goal.py:340-360`), and `wake` (`:171-204`) continues a parked goal
  when upstream's own `goal.is_waiting()` turns false. `wake` runs only on the work engine's 15 s tick.
- **Upstream:** `tui_gateway/prompt_turn.py:517` dispatches its own continuation turn after the judge; the fork
  answers that turn with an empty one (`operator_gateway_door.py:206-229`) and re-sends through its queue.
- **Replacement:** upstream's continuation, if a continuation may bypass the fork's send queue. The review says
  it cannot while the queue stays, so this is not counted in the total.
- **What is new here:** when the engine tick goes (W1), `wake` has no caller. Until the queue question is
  settled it moves onto the queued-send runner's pass, which already visits every root each second.
- **Lands:** `turn-context` / `turn-pipeline`, landing D.

### N2. NativePeer has no production caller — REDUNDANT, dead (~120 lines, **read**) — new; corrects state-sweep C8

- `chats/sessions/conversations/native_peer.py:125-246`: the subprocess worker peer, its reader thread and its
  close thread (wait 8 s, terminate, wait 5 s, kill). Nothing in production constructs it; the only references
  are the lazy name at `chats/__init__.py:225` and two test files. The live peer is `InProcessPeer`.
- **Goes:** the class and its tests. `PeerCore` (`:63-92`) stays: `InProcessPeer` uses it. Whether
  `process_index.py` (144) has another writer is for the cutting lane to confirm.
- **Eternia:** none. **Lands:** `chat-actions`, landing E. Cut **before E**.

### N3. The Lens schedule is a second fork scheduler — DUPLICATE (~110 lines, **listed**) — new

- `lens/schedules.py` (113): slot maths of its own (`every_ms`, `offset_ms`), an arming table, one late run after
  a gap, evaluated on the Lens poller's 1 s tick (`lens/poller.py:177-200`). `ServeTickScheduler`
  (`work/boards/work_store/serve_scheduler.py`, `schedule_clock.py`) does the same job for every other scheduled
  turn: slots, "a missed slot fires once", pause, files as state.
- **Lean:** a monitor's sealed schedule arms one scheduler record whose fire opens the `schedule:run` Episode.
- **Must not change:** first run waits for its picked time; one late run after an outage; a paused monitor
  accrues nothing.
- **Eternia:** Lens receipts and `runtime.lens.*` unchanged; the run would also show in `runtime.schedule.list`,
  which is a visible addition to say out loud.
- **Lands:** `lens` (stays in place). Any time. Low priority; read both clocks first.

### N4. The boot sweep that repairs orphaned turns — REDUNDANT (~90 lines, **read**) — new (its receipt half is T3)

- **What:** `chats/sessions/persona_chat_continuity/lease.py:239-298` `repair_orphaned_chat_turns`, called from
  `serve_process/boot_sweeps.py:31-38`: for each chat with an in-flight journal record it takes the chat-root
  lease, flips the record to `interrupted`, closes the transcript, and appends a `state.reconciled` event.
- **What already holds the fact:** the lease is an OS lock the kernel frees when the process dies; the sweep's
  own docstring says "in-flight record AND acquirable lease is proof". That is a zero-wait read. The same flip
  already runs at the start of every turn (`turn_pipeline/chat_turn_commit/stream.py:204`).
- **Lean:** a chat's projection reads an in-flight record whose lease is free as interrupted. The write happens
  at the chat's next turn, as today. This is the ruling's "read from the chat when someone looks, not tracked".
- **Must not change:** after a restart Eternia's first hydrate shows a typed `turn_interrupted` marker, never a
  turn that runs forever.
- **Eternia:** the `ready` frame's `orphaned_turns_repaired` count would always be 0. Keep the key, or drop it
  and say so.
- **Lands:** `chats` (file stays) and `serve-process` (B landed). Any time.

### N5. The boot sweep that re-sends a dead turn's steers — REDUNDANT (~70 lines, **listed**) — new; touches T6

- **What:** `turn_pipeline/chat_turn_commit/leftover_steer.py:285-322` `requeue_dead_turn_steers`,
  `mission_chat_steer.py:350-376` `roots_owing_steers`, the `send_args` copy kept in `active.json` for it
  (`mission_chat_steer.py:54-60`), and `boot_sweeps.py:41-52`. A serve that died with accepted steers has them
  queued as the chat's next turn at the next boot.
- **Why it is the suspect shape:** it starts a turn nobody asked for, after a crash, from a recovery ledger.
  Upstream hands a steer left over at a normal settle back as `pending_steer`
  (`tui_gateway/prompt_turn.py:511`); a crash loses it, like the rest of that turn.
- **Lean:** nothing at boot. The settle-time requeue of a steer that arrived too late
  (`leftover_steer.py:215-241`) stays.
- **Behaviour that changes, on purpose:** a steer accepted by a turn whose serve then died is not sent again.
  The operator sees an interrupted turn and types it again. This needs the owner's yes (question 1).
- **Eternia:** `runtime.chat.steer` answers unchanged.
- **Lands:** `turn-pipeline`, landing D. Cut **before D**, with T6.

### The small ones

| id | what | verdict | of / replaced by | lines | lands |
|---|---|---|---|---:|---|
| N7 | `providers/keep_warm.py:46-74`: a Timer chain that sends HEAD requests every 15 s, up to 8 times, until an actor's first request (**listed**) | DUPLICATE | the idle turn keeper (`chat_turn/engine/idle_turn_keeper.py:227-267`) does the same HEAD every 15 s between turns, with a refresh list. Register the pre-connected target there | ~60 | `providers`; the keeper is `turn-pipeline`, D. After D |
| N6 | the re-key ticker, `realms/rekey/realm_rekey_triggers.py:300-302`, 20 s (**read**) | DUPLICATE | its four other triggers: serve start, the leave, the last turn ending, a re-join. Its docstring keeps the tick because "a Work run or a build ending is no turn boundary"; after W1 a Work run is a chat turn, and a build's end is the `build.ended` event | ~15 | `realms`, **LL file: only after LL lands**, and after W1 |
| N8 | the runner's raise-and-retry arm, `chat_turn/engine/chat_root_send_runner.py:169-182` (**read**) | REDUNDANT | a queued turn that raises is run again up to three times. A turn's failures are the agent loop's; the journal already answers `chat_turn_may_have_run`. Settle on the first raise | ~15 | `turn-pipeline`, D |
| K1+ | the slot-run watcher thread, `workspaces/slots/workspace_slot_setup.py:428-443`, 0.5 s per run (**listed**) | DUPLICATE | `settle_runs` on read does the same settle (`:414-424`; the module says both exist). Joins row K1 | ~20 | `workspaces`. Any time |
| D4 | the drain mirror's 60 s heartbeat | REDUNDANT | row D4, unchanged | 80 | `dispatch`, C |
| L1/L2 | the boot sweep of lost promoted calls, `chat_tools/long_tool_calls.py:370-420` (**listed**) | DUPLICATE | row L1+L2 ("the lost-writer sweep written once"). The build lane already reads `lost` from the writer's pid on read (`running_work/running/builds/registry.py:194-216`); the same read would retire the sweep, but the row promises the chat is woken once (question 2) | in L2's 300 | `chat-tools`. Any time |

## Not counted, and why

- **The serve scheduler's ticker** (60 s): NEEDED. The owner ruled twice (2026-10-18, 2026-12-11 "it stands")
  that this scheduler replaces upstream cron on every platform. With W1 its `RunAssignment` and `RunTask` fires
  become a plain enqueue.
- **The queued-send runner** (1 s or wake): NEEDED. Upstream's busy queue
  (`tui_gateway/session_auto_continue.py:458` `_handle_busy_submit`, `:523` `_drain_queued_prompt`) is in memory
  and cannot hold deliveries (review item 2). It becomes the one loop that starts turns; N1, D2 and G1 fold onto
  it.
- **The steer inbox watcher** (`mission_chat_steer.py:186-192`, a thread per streamed turn polling a folder every
  0.05 s): NEEDED while a chat's turn can run in a different process from the one that receives the steer (a
  second serve, or a CLI send with no serve). When turn and steer are in one process it is a disk round trip
  around `agent.steer`. A read for the lane that cuts T6.
- **The wall timers** (`operator_turn_conversation.py:105-151`): NEEDED. Upstream has no wall-clock budget; the
  timers end in `agent.interrupt()`, upstream's own stop.
- **The tool heartbeat** (5 s, one thread per streamed turn) and **the liveness pump** (5 s): NEEDED as Eternia's
  wire stands (`turn.progress`, `tool.progress`, `busy`, `request_progress`). See question 3.
- **The brain remote ticker** (a `git fetch` every 5 s, four brains a tick) and **the realm-less chat fold**
  (300 s): NEEDED; nothing else fetches. Both could be a read when Eternia opens the view, which is an Eternia
  change (question 4).
- **The three drain threads** (monitor, deadline watchdog, exit watchdog): NEEDED. The deadline watchdog watches
  the monitor because the monitor once never started (2026-09-26); it is 35 lines.
- **Warm-up workers** (persona memo, chat actor, skill catalog, skill roots): NEEDED; speed, not recovery.

## Owner questions

1. **N5:** may a steer accepted by a turn whose serve died be dropped instead of re-sent at the next boot?
2. **L1/L2:** must a chat be woken when a promoted call is found lost after a restart, or is reading `lost` when
   someone looks enough? The second retires the boot sweep.
3. **Liveness frames:** `ping` already answers with the `busy` frame (`serve_process/liveness.py:25`). Does
   Eternia need the 5 s push as well, and the 5 s `turn.progress` beat per turn? If not, two threads go, with an
   Eternia task.
4. **Brain "N new upstream" counts:** keep the 5 s background fetch, or fetch when the Work view is opened?
5. **W1:** does a row claimed on another machine for an agent that lives here start a turn here?

## Recorded defects (seen, not fixed)

1. **Two readers on one completion queue.** The fork drain and upstream's per-session poller both take events
   from `process_registry.completion_queue` in the serve (N1). Which one delivers a given event depends on timing.
   Evidence: static read of `completions.py:375-392` and `tui_gateway/session_notifications.py:905-930`.
2. **`last_heartbeat_at` has no writer.** `agents/identity/persona_instance_prune_rules.py:48` holds an instance
   with a heartbeat inside 24 h; `vocabulary/persona_records.py:378` calls the field writer-less. The hold can
   never apply. Evidence: helper inventory, not read by me.
3. **The work engine and re-key threads are not joined at stop** (`background_workers.py:145` joins four threads;
   these two only see the stop event). Evidence: helper inventory.

## All 82 loops

Verdict key: N needed, R redundant, D duplicate. "row" names the state-sweep id or review item when the loop is
already filed; "new" when it is not. Landing letters: LL lower (running now), B serve (landed), A outer, C chat
core, D turn pipeline, E chats and characters; "stays" means the file does not move.

### The serve process and the serve (B landed; cuts here are after B)

| # | loop | where | period | v | holds / replaced by | row | feature, landing |
|---:|---|---|---|---|---|---|---|
| 1 | liveness pump | `serve_process/liveness.py:42-85` | 5 s | N | `busy` and `request_progress` frames (question 3) | | serve-process, B |
| 2 | settle pusher + outbox | `serve_process/settle_push.py:138-152`, `chat_turn/engine/chat_turn_settles.py` | 1 s | R | the event journal's `turn_ended`, replayed by cursor | T4 | chat-turn / serve-process, after D |
| 3 | request pools, turn-prep hold | `serve_process/request_pool.py:122-227` | per request | N | the request workers (`TurnClaims` is S4) | S4 | serve-process, B |
| 4 | drain monitor | `serve_process/drain.py:307-414` | 0.05 s while draining | N | ends a drain once in-flight work is done | | serve-process, B |
| 5 | drain deadline watchdog | `drain.py:165-200` | once per deadline | N | ends a drain whose monitor never ran | | serve-process, B |
| 6 | drain exit watchdog, pool join | `drain.py:128-163`, `:285-305` | 0.02 s, 15 s laps | N | forces the exit | | serve-process, B |
| 7 | service park | `serve_process/serve_ending.py:217-236` | 0.5 s | N | a `--service` serve with no stdin | | serve-process, B |
| 8 | stdio reader | `serve_ending.py:35-73` | blocking | N | the request lane | | serve-process, B |
| 9 | boot prewarm thread | `serve_process/ready_frame.py:64-80` | once | N | warm-ups in order | | serve-process, B |
| 10 | default-model reconcile | `background_workers.py:171-192` | once | N | writes the default model at start | | serve-process, B |
| 11 | boot sweep: default scope | `boot_sweeps.py:21-28` | once | N | creates the Default realm and workspace | | serve-process, B |
| 12 | boot sweep: orphaned turns (journal half) | `boot_sweeps.py:31-38`, `chats/…/lease.py:239-298` | once | R | read on the chat: in-flight record with a free lease | new (N4); receipts half T3 | chats, stays |
| 13 | boot sweep: dead-turn steers | `boot_sweeps.py:41-52`, `leftover_steer.py:285-322` | once | R | nothing (question 1) | new (N5) | turn-pipeline, before D |
| 14 | boot sweep: lost promoted calls | `boot_sweeps.py:63-69`, `chat_tools/long_tool_calls.py:370-420` | once | D | the on-read `lost` verdict (question 2) | L1/L2 | chat-tools, stays |
| 15 | boot: build registry gc | `running_work/running/sweep.py:243-254` | once | N | deletes expired build records | | running-work |
| 16 | boot: serve rows, ended sidecars, revoked devices | `serve_process/boot_records.py`, `serve/registry/prune.py` | once | N | removes rows of provably dead serves | | serve, B |
| 17 | boot: skill install, root anchor | `serve_process/serve_homes.py:81-118` | once | N | repairs shipped skills after a pull | | serve-process, B |
| 18 | socket accept, connection threads | `serve/socket/serve_socket/server.py:301-441` | blocking | N | the socket lane | | serve, B |
| 19 | socket owner lock wait | `serve_socket/owner_lock.py:228-386` | 0.25 s, 25 s cap | N | one owner per root | | serve, B |
| 20 | gateway listener recovery timer, publication outbox | `serve/lifecycle/gateway_listener/reconciler.py:273-286`, `publication.py` | 0.1 / 0.5 / 2 s, 3 tries | N | re-binds the phone listener | | serve, B |
| 21 | `harness serve recover` polls | `serve/lifecycle/serve_lifecycle/recovery.py` | CLI, on request | N | restart or stop on request | | serve, B |
| 22 | list-change follower | `serve/socket/list_changes.py:165-238` | 0.5 s while subscribed | N | other processes' writes reach a subscribed Eternia | | serve, B |
| 23 | launcher beat clock, relaunch timer | `launcher_supervision/watchdog.py:194-252` | 1 s | N | watches Eternia, not a turn | | launcher-supervision |
| 24 | parent watch | `vocabulary/parent_watch.py:98-167` | 1 s | N | ends the serve when its launcher is gone | | vocabulary |
| 25 | game watch | `launcher_supervision/game_watch.py:342-370` | 5 s while a game runs | N | play sessions that survive a restart | | launcher-supervision |

### Work, schedules and dispatch

| # | loop | where | period | v | holds / replaced by | row | feature, landing |
|---:|---|---|---|---|---|---|---|
| 26 | work engine tick (with its per-send settle thread) | `work/boards/work_store/engine.py:267-284`, `:642-674` | 15 s | R | the claim or fire starts the turn; the agent marks its row | W1, ruled; riders new | work-runs, before A |
| 27 | parked-goal waker and goal continuation | `chat_turn/engine/chat_goal_loop.py`, `work_store/goal_turns.py:396-401` | on 26's tick | D | upstream `tui_gateway/prompt_turn.py:517`; until then the runner's pass | review item 2 | turn-context, D |
| 28 | batch dispatcher tick | `work/boards/batch/dispatcher.py:550-561` | on 26's tick | N | starts lanes the box allows; needs the scheduler's clock after W1 | W4 | work-runs, A |
| 29 | batch landing-gate thread | `batch/lane_executor.py:225-258` | once per landing | N | runs the landing gate | | work-runs, A |
| 30 | serve scheduler ticker | `work_store/serve_scheduler.py:470-496` | 60 s | N | armed schedules (owner ruling, not upstream cron) | W5 | work-runs, A |
| 31 | brain remote ticker | `serve_process/queued_turns.py:205-228`, `work_store/checkout_remote.py:468-521` | 5 s | N | upstream counts (question 4) | | work, A |
| 32 | realm-less chat fold | `queued_turns.py:231-255` | 300 s | N | peers' shared turns where no realm pull reaches | C13 | work, A |
| 33 | board sync pool, writer replay, index-lock heal | `work/boards/sync.py:117`, `work_store/writer.py:443`, `worktrees.py:186` | per write | N | git contention on one row write | | work, A |
| 34 | dispatch supervisor pool, guarded run, busy-target wait | `agent_chat_dispatch/local.py:36-62`, `:223-350` | 2 s wait | D | the queued-send runner | D2 | dispatch, before C |
| 35 | dispatch cancel watch | `agent_chat_dispatch/cancel_watch.py:41-72` | 2 s | D | the queue's remove and the turn's Stop | D2 | dispatch, before C |
| 36 | dispatched-turn supervision | `agent_chat_dispatch/native.py:156-230` | 0.5 s | D | the runner's turn, its wall budget and Stop | D2 (not named there) | dispatch, before C |
| 37 | cross-install retry | `agent_chat_dispatch/remote.py:245-310` | 5 s, 8 tries | D | the queue's lane retry | D2 (deferred there) | dispatch, after C |
| 38 | delivery attempts on the row | `dispatch_store/delivery.py:37-98` | per delivery | D | the queue entry's attempts | D3 | dispatch-records, before C |
| 39 | delivery drain: completion pass | `dispatch_delivery/drain.py:263-297`, `completions.py` | 5 s | D | upstream's session poller; a park claim on the runner | new (N1) | dispatch, before C |
| 40 | delivery drain: orphaned-dispatch sweep, boot restore | `dispatch_store/delivery.py:260-356`, `boot_sweeps.py:55-60` | 60 s, boot | D | the runner re-presents the entry | D2 | dispatch, before C |
| 41 | delivery drain: unanswered-cancel sweep | `delivery.py:359-412` | 5 s | D | same | D2 | dispatch, before C |
| 42 | delivery drain: skill-lend sweep | `drain.py:212-225`, `agents/subagents/skill_lends.py:102-124` | 60 s | R | filter where lends are read | new | agents, stays |
| 43 | delivery drain: mirror heartbeat | `dispatch_delivery/accounting.py:424-456` | 60 s | R | the owner serve's own record | D4 | dispatch, before C |
| 44 | build tick | `running_work/running/sweep.py:257-282` | 30 s | N | ends a stalled build, emits `build.ended` | D5 | running-work |
| 45 | slot-run watcher | `workspaces/slots/workspace_slot_setup.py:428-443` | 0.5 s per run | D | `settle_runs` on read | K1 (adds) | workspaces, stays |
| 46 | in-process clone, worktree observation threads | `workspace_slot_setup.py:200-254`, `slot_worktrees.py:150-190` | once | N | one-shot work off the turn thread | | workspaces, stays |
| 47 | realm re-key ticker | `realms/rekey/realm_rekey_triggers.py:300-302` | 20 s | D | its other four triggers | new (N6) | realms, after LL |
| 48 | re-key at boot, leave, idle, re-join | `realm_rekey_triggers.py:212-289` | on event | N | an owed rename runs when nothing is running | R1 | realms, LL |

### The chat turn

| # | loop | where | period | v | holds / replaced by | row | feature, landing |
|---:|---|---|---|---|---|---|---|
| 49 | queued-send runner | `chat_turn/engine/chat_root_send_runner.py:283-438` | 1 s or wake | N | the durable list of turns to run | T5 | chat-turn / turn-pipeline, C-D |
| 50 | runner raise-and-retry arm | `chat_root_send_runner.py:169-182` | 3 tries | R | nothing: settle on the first raise | new (N8) | turn-pipeline, D |
| 51 | steer inbox watcher, ack poll | `chat_turn/engine/mission_chat_steer.py:102-192` | 0.05 s per turn | N | a steer from another process (`active.json` is T6) | T6 | turn-pipeline, D |
| 52 | wall timers | `operator_turn_conversation.py:105-151` | per turn | N | the wall budget upstream lacks | T11 | turn-pipeline, D |
| 53 | tool heartbeat | `chat_turn/engine/tool_heartbeat.py:163-226` | 5 s per turn | N | `turn.progress`, `tool.progress` (question 3) | | turn-pipeline, D |
| 54 | idle turn keeper | `chat_turn/engine/idle_turn_keeper.py:200-267` | 15 s, 20 ticks | N | warm memos and socket between turns | T9 | turn-pipeline, D |
| 55 | keep-warm timer chain | `providers/keep_warm.py:46-74` | 15 s, 8 times | D | the idle turn keeper | new (N7) | providers, after D |
| 56 | prewarm workers (persona memo, chat actor, boot pass, link refresh) | `chat_turn/warmup/` | queue | N | builds an actor before the first message | T14 | chat-warmup, C |
| 57 | deferred finalization thread | `mission_chat_finalization.py:105-130` | once per turn | N | the post-reply tail off the lease | | turn-pipeline, D |
| 58 | long tool call bracket | `chat_tools/long_tool_calls.py:150-239` | 0.2 s per call | N | moves a slow call to the background | L1 | chat-tools, stays |
| 59 | MCP idle timeout, admission worker | `chat_tools/mcp_progress_relay.py:309-338`, `mcp/admission/registration.py:241-293` | per call | N | bounds a silent MCP call | L3, K6 | chat-tools, mcp |
| 60 | workspace chat export thread | `chats/workspace_shared/workspace_chat_turn_end.py:19-49` | once per turn | N | publishes a shared chat's turn | C13 | work, A |
| 61 | skill root re-walk, skill catalog refresh | `skills/root_freshness.py:128-160`, `prompt_observability/skills_resolver.py:453-474` | once per turn | N | refreshes caches after the request is sent | | skills, prompt-observability |
| 62 | stream stall probe | `observability/stream_gap_receipt.py:161-185` | 0.01 s per streamed request | N | measures thread starvation for one log line | | observability |
| 63 | NativePeer reader and close threads | `chats/sessions/conversations/native_peer.py:125-246` | none | R | dead: no production caller | new (N2); corrects C8 | chat-actions, before E |
| 64 | clarify ticket sweep on mint | `clarify_tickets.py:395-430` | per mint | N | seven-day expiry (the index is C3) | C3 | chats, stays |

### Lens, messaging, calls and the rest

| # | loop | where | period | v | holds / replaced by | row | feature, landing |
|---:|---|---|---|---|---|---|---|
| 65 | Lens poller | `lens/poller.py:413-424` | 1 s | N | reads feeds on a clock | M4 | lens |
| 66 | Lens schedule slots | `lens/schedules.py` | on 65's tick | D | the serve scheduler | new (N3) | lens, stays |
| 67 | Lens forge | `lens/trigger.py:662-668` | 1 s | N | admits an Episode and runs its one turn | M4 | lens |
| 68 | Lens retention pass | `lens/retention.py:91-160` | 10 min, on 65 | N | folds and deletes old readings | M4 | lens |
| 69 | Lens ingress server and its stop thread | `lens/ingress.py:223-249`, `:458-464` | on request | N | the push door | M4 | lens |
| 70 | messaging lane, status push, adapter loop | `messaging/platforms/serve_lane.py:307-322`, `status_feed.py`, `upstream_adapter_transport.py` | 5 s | N | starts and stops bot bridges; the serve does not run upstream's gateway runner | P3 | messaging |
| 71 | discussion driver wiring, start-up sweep | `discussions/service.py:44-136`, `room_state.py:163-173` | 0.5 to 2 s (upstream's `tui_gateway/hosted_room_driver.py`) | N | group-chat rooms | X1 | discussions |
| 72 | discussion member-turn pool and recover | `discussions/native.py:52-320` | per member turn | N | attempts (overlaps T13, undecided) | X2 | discussions |
| 73 | pair-call dialer, reader, lane pumps | `peer_calls/pair_call/` | 1 to 30 s backoff | N | keeps a call between two installs | P2 | peer-calls |
| 74 | reverse-lane dialer, splice threads | `peer_calls/reverse_lane/` | 1 to 30 s backoff | N | phone to computer lane | P1 | peer-calls |
| 75 | peer announce fan-out | `devices/gateway_announce.py:105-195` | 2 tries per peer | N | tells paired peers the roster moved | M5 | devices |
| 76 | provider sign-in sessions | `providers/signin.py:166-381` | per sign-in | N | a sign-in in progress | M1 | providers |
| 77 | local llama operation, setup and load poll, boot recovery | `providers/local_llama/` | per operation | N | local model lifecycle | M2 | providers |
| 78 | speech recognition and synthesis pools | `speech/recognition.py`, `synthesis.py` | per stream | N | audio jobs | M8 | speech |
| 79 | console suggestion scheduler, pool, push | `console/drafts/service.py:288-390`, `notifications.py` | on demand | N | next-prompt drafts | M7 | console |
| 80 | usage fetch pool | `providers/usage_lanes/fetch.py:88-116` | per request | N | parallel usage reads under one deadline | | providers |
| 81 | persona-instance reconciler | `agents/identity/persona_instance_identity.py:234-279` | CLI only | N | an operator repair, no timer (defect 2) | | agents |
| 82 | doctor and worktree reap | `doctor/probes.py`, `hermes_cli/harness_parts/runtime_commands.py:37-55` | CLI only | N | an operator repair | | doctor |

Not counted as loops: bounded retries around one file or lock operation (rename retries, lock polls, compare-and-set
retries), pagination and graph walks, expiry checked on access (leases, tickets, pairing codes, caches), and
`plugins/eternia-harness` and `plugins/eternia-lens`, which hold no thread, timer or sweep.

## Order of the cuts against the landings

| when | cut | why then |
|---|---|---|
| before A (now) | W1 with the tick and its three riders (loops 26, 28's clock, the activity counts) | L1 moves `engine.py`; the riders lose their caller in the same commit |
| any time (files stay, or B has landed) | N4 (loop 12), K1's watcher (45), the skill-lend sweep (42, with or before D2), N3 (66) | no move touches them |
| after LL, after W1 | N6 the re-key ticker (47) | LL is move-only, and the tick's reason ends with W1 |
| before C | N1 (39) with D2, D3, D4 (34-36, 38, 40-43) in one lane | they share `drain.py` and `local.py`, which move in C |
| after C | the cross-install retry (37) | it rides the queue once local dispatch does |
| before D | N5 (13) with T6; N8 (50) | `leftover_steer.py` and the runner move in D |
| after D | N7 keep-warm (55); T4 once the owner decides (2); G1 with the send-queue decision (27) | their homes settle in D |
| before E | N2 NativePeer (63) | deleted, not moved |

No cut goes inside a move landing; each is its own commit before the landing that moves its file, or after it for
files already moved.

Total new lines that would go: about **1,860** (N1 800, W1's tick and riders 300, N2 120, the cross-install retry
120, the dispatched-turn supervision 110, N3 110, N4 90, N5 70, N7 60, the skill-lend sweep 30, K1's watcher 20,
N6 15, N8 15). The filed rows already count about 1,680 for loops listed here; T4 holds about 1,100 and G1 about
250 behind their decisions.
