# 07 — Observability: the receipts, their contracts, their consumers

How this runtime is measured. Three places carry the picture: log lines in
`<HERMES_HOME>/logs/agent.log`, a turn's facts line ([05](05-chat-turn-lane.md)), and Eternia's diagnostic
log. They join by **id**, never by time.

## An unrun gate is indistinguishable from a passing one

A rule of the owner's; Eternia's copy is `EterniaLauncher/docs/mission_control/07-observability-and-qa.md`.
A green report says two things, that the gate ran and that it passed, and a reader of the verdict alone
cannot tell which one they got. So:

1. **A check over the whole tree must not depend on a list of paths.** The paths nobody listed are where it
   was needed.
2. **"Green" is evidence only when the run is named:** the command and its exit.
3. **Removing a check is a decision about coverage,** never only about speed.

## The honesty contract

Every timing surface in either repository keeps it.

1. **Absent is never zero.** A phase that did not happen has no key, or a word that says so (`na`, `-`).
   Never `0`.
2. **Monotonic clock only.** A span is never the difference of two wall times.
3. **First mark wins**, and the guard lives in the object that holds the mark. (A phase that runs twice
   adds up instead: `BootTimeline.phases`, `CreateSubphases.record`.)
4. **Visible in a release.** Ordinary INFO lines, no flag.
5. **Never subtract stamps of two processes.**
6. **Join by id:** the message's submission id, and `correlation_id` for a gesture on the map.
7. **A span's edge is a fact about bytes, not intent.** A "provider" span opened before the request was
   built bills our own work to the provider.
8. **One owner per span.** A second measurement drifts from the first.

**For a list:** one that was cut says so, in every way it can be short. The office answers
`actors_truncated`, `actors_unreadable` and `conflict_guessed_keys`
([06](06-office-and-board.md#what-the-office-rows-account-for)); an actor folder is read by one function,
`office/files.py::read_actor_dir`, for our own and for a teammate's, because a file that will not open must
never read as "removed".

**For a lane that ran and found nothing:** it still answers. Every realm pull carries
`persona_instance_sync`, with `source: null` when the other side publishes none.

**For a refusal:** name the half you could not answer. A realm's sync status with a refused sign-in still
gives the local facts, and says `remote_checked: false` with `remote_check_error`.

**For a copy:** an agent a pull made here is `persona_instance.replicated`, never
`persona_instance.created`, which means "made on this machine".

## The receipt census

### A turn

| Line (grep this) | Emitter | What it tells |
|---|---|---|
| `Turn timing: session=… received=0 admitted=… … first_delta=… (ms since received) …` | `agent/stream_diag.py::note_first_output` | one line per turn at its first visible output: every step from arrival to first word |
| `API call #N: model=… provider=… in=… out=… total=… latency=…s … hdr=…s ttfb=…s ttft=…s first=…` | `agent/turn_usage.py` | each call's tokens and time; `usage=unavailable` when the provider sent none |
| `api_call_effort call=… model=… provider=… effort=…` | `observability/conversation.py` | the reasoning effort the request really carried |
| `turn_context_receipt turn=… status=… total_ms=… unfinished_ms=… <part>_ms=…` | `observability/turn_context_timing.py` | what building the prompt cost, by part (`TURN_CONTEXT_PARTS`) |
| `send_window_receipt request=… model=… end=… conn=new/reused …` | `observability/send_window_receipt.py` | request leaving to first event |
| `stream_gap_receipt request=… model=… end=… gap_ms=… …` | `observability/stream_gap_receipt.py` | first event to first text |

The last two are written for each streamed Codex or Anthropic request, the send window first. `na` means
not seen.

**Reading `send_window_receipt`.** Times are ms from the moment the request was ready.

- `conn=reused` with `connect_ms=na tls_ms=na` is a kept connection.
- `server_wait_ms`, from body sent to headers, is the network plus the provider.
- `stall_*` is how late a sampling thread woke: a busy process shows there, and also inflates
  `connect_ms` and `upload_ms`.
- `first_event_lag_ms` is our own parse of the first event, larger in a fresh process.
- `wait_on` names the largest share and is a guess (`wait_on_is_heuristic`).
- `pool_ms` is only the time before the first trace, the same as `pre_first_trace_ms`.

**Reading `stream_gap_receipt`.** Times are ms from the first event.

- No bytes in the gap (`chunks=0`, a late `text_chunk_ms`): the provider was silent.
- Counted `kinds` with almost no lag: the provider sent something that is not reply text.
- A large `max_lag_ms` or `stall_max_ms`: this process was late.
- A long gap with few `reasoning_tokens` is not the model thinking.

### Serve request lanes: who asked, and every request counted

`serve_process/request_pool.py` times every job on the shared, read and answer lanes.

- `shared_lane_slow lane= label= queue_ms= run_ms= cpu_ms= write_ms= busy_at_submit= origin=` for one that waited or ran a
  second or more.
- `lane_rollup lane= window_s= requests= queue_ms= run_ms= cpu_ms= write_ms= max_queue_ms= methods= origins=`, one line per
  lane per 60 seconds of traffic, naming the 8 busiest methods and origins. An idle lane writes nothing.

`run_ms` is the work, `write_ms` the writing of its answer. `cpu_ms` is what the worker's own thread computed;
the rest of `run_ms` is waiting: for a file, for a lock, or for its turn in the interpreter.

`origin` is the request's optional `{action, caller, trigger}`, beside `params`: ids only, written
`<action>/<caller>/<trigger>`, `-` when absent (`serve_rpc/request_origin.py`).

Its `trigger` also ranks a request in its lane's queue (`rank_of`): what was read ahead (`launch_read_ahead`) or asked by a
clock (`timer:`) starts after work of minutes, and that after everything else. A running job is never interrupted. A
waiting read whose client hung up is dropped and recorded as cancelled.

### Create, writes, boot

- `agent_create_phases persona=… instance_ms=… phases=… pid=…` (`agent_lifecycle/agent_create_phases.py`):
  what making a seat cost, as `name:ms,…` in the order of `PHASE_ORDER`, or `-`.
- `office_write op=… corr=… …` (`rpc_methods/office_read.py::log_office_write`): each map write, with the
  gesture's token and `noop=0|1`.
- `harness serve boot timeline: <k=v …>` (`serve/registry/boot_timeline.py`, logged at `ready`, which carries
  the same values). `interpreter_ms` comes first, then its parts (`interpreter_boot_ms`, `main_import_ms`,
  `dispatch_ms`, `bytecode_sweep_ms`, `harness_parser_ms`), then each phase in the order it ended, then
  `elapsed_ms` and `total_ms`. `booting` already carries what was measured, so a boot that hangs still says
  how far it came.
- **One JSON line per write** of the boards, bots, shared chats, courses and git adoption:
  `{"kind", "at", "namespace", …}` (`observability/receipts.py::emit`).
- **A background process** appends two events, `running_work.process_started` and
  `running_work.process_ended`, with its redacted command
  (`running_work/running/process_presence.py`).

A new number goes into a log line, or into an answer whose reader already parses it.

### The launcher's lines

Eternia writes them always, but keeps a file only in a debug build or one built with
`ETERNIA_VOICE_DIAGNOSTICS=true`: `<temp>/eternia_launcher_diag[.<profile>].log`. Paths are under
`EterniaLauncher/packages/agents/`.

- `[MissionChatTiming] turn_id=…[ send=…][ locality=…][ install=…] send_to_admit_ms=…
  admit_to_first_delta_ms=… first_delta_to_end_ms=… end_to_settle_ms=…[ remote_dial_ms=…][ ui_…]`: one per
  turn, when it settles (`eternia_agent_chat/lib/data/agent_console_turn_timeline.dart`).
- `[MissionDropTiming] correlation=… persona=… layout_mutate_ms=… rpc_ms=… rpc_instance_ms=…
  roster_confirmed_ms=… sprite_ms=… first_paint_ms=…`: one per agent dropped on the map
  (`eternia_agent_map/lib/src/placing/agent_map_drop_timeline.dart`).

A phase it did not see is left out.

### What an agent was shown

`runtime.prompt_observability.agent {instance_id, session_id?}` builds one agent's prompt details when its
panel opens: context files, skills and their state (`prompt_observability/agent_section.py`). Only an
account that may read the agent gets it, and only its own chat's prompt. Nothing is stored per turn.

A chat from before the session owner may still have stored rows, which nothing writes any more:
`runtime.prompt_context.show`, or `harness prompt-context show --context-id <id>`.

## Display redaction: values, never words

What a person or a bot may see of a free text is decided by one module, `vocabulary/redaction.py`:

- `scrub_secret_values` replaces a secret VALUE where it stands and keeps every word around it. The
  operator's own redaction switch does not reach it.
- `has_secret_value` is for an id or a label: refuse it, since a scrubbed id is a wrong id.
- `mask_local_paths` shortens an absolute path to a label, once.
- `scrub_display_text` does both.

No lane hides a field because the word "token" is in it; `tests/tooling/test_no_secret_word_decisions.py`
refuses a list of such words used as a decision. Every rule is composed from `SECRET_KEY_SEPARATOR`: a
hand-written one misses secrets inside JSON.

A chat read withholds a text that assigns a secret. With `redaction_mode: observe` (or
`HERMES_REDACTION_MODE=observe`) it masks that line instead and marks the row `would_redact`
(`chat_history/text.py`).

## The consumers

A timing nobody reads is a file.

- **Eternia's `tool/mission_boot_receipt_audit.dart`** reads the `[MissionBoot]` lines and exits 3 when it
  matched nothing, so a wrong word is never a quiet green. The phase it turns on, `authoritative`, is none
  that Eternia marks today (2026-12-23), so 3 is all it can answer.

## Invariants

1. **A line's format is a contract.**
2. **It leads with its family word**, then `key=value`. A reader greps the word, never the prose.
3. **Observability is never the reason something fails.** Every instrument swallows its own fault.
4. **Timings and ids only**: no name a person gave, no tool list, no message text. The one exception is a
   background process's redacted command.
5. **A scanner that matches nothing exits nonzero.**
