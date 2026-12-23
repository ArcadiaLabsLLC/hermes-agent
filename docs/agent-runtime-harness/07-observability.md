# 07 — Observability: the receipts, their contracts, their consumers

How this runtime is measured, and by what. Every receipt below was read out of
its emitter before it was written down: it appears here in the format string the
emitter holds, with that emitter's `path:line`. Three surfaces carry the whole
picture — hermes log receipts in `<HERMES_HOME>/logs/agent.log`, a turn's facts line
([05](05-chat-turn-lane.md)), and the launcher's diag log. They join by **id**,
never by time, and each has a consumer that fails loudly when it reads nothing.

## An unrun gate is indistinguishable from a passing one

**Stated once here, as a standing PRINCIPLE, and cited thereafter** (operator
ruling 2026-09-03; the launcher's copy is
`EterniaLauncher/docs/mission_control/07-observability-and-qa.md`). It had been
the load-bearing argument in at least three plans without ever being written
down as a rule, which is the same shape it describes: a thing everybody relies
on and nobody checks.

A green report is the conjunction of two facts — the gate ran, and it passed —
and a reader who sees only the verdict cannot tell which one they got. So a
check that did not execute carries the same signal as one that executed and
found nothing, and it carries it *silently*, which is why the failure mode is
always measured in days rather than caught in minutes.

Three consequences this canon actually acts on:

1. **A check whose input is the whole tree must not depend on a trigger set.**
   A path filter turns a whole-program gate into a gate over the paths someone
   remembered, and the paths nobody remembered are exactly where it was needed.
2. **"The gate is green" is only evidence when the run is named.** A verdict in
   a report, a commit message or a hand-back cites the command and its exit, or
   it is a claim about a run that may not have happened.
3. **Removing a lane is a decision about coverage, not about speed.** Both
   repos' pre-push hooks were deleted on 2026-09-03 by ruling and the checks
   stayed as tests — which is a deliberate move of WHEN they run, recorded as
   such, not an unnoticed drift into never.

The rest of this document is about receipts that are RUN. This principle is
about the ones that are not.

## The honesty contract

This is the canonical statement. Every timing surface in either repo inherits
it; the create receipt (`agent_create_phases.py`) inherits it verbatim.

1. **Absent is never zero.** A phase that did not happen has no key — not `0`,
   not `null`, not present-and-empty. Upstream's `post_api_request` hook
   passes `first_chunk_at=None` rather than a zero when no first chunk was seen.
   **Absent-as-zero is the canonical lie of this codebase.**
2. **Monotonic only.** `time.monotonic` / `time.perf_counter` by construction,
   never a wall-clock delta: `BootTimeline` (`boot_timeline.py`). A clamped `0` beats a nonsense `-3` where a
   span must still be emitted (`boot_timeline.py:181-184`) — clamping a measured
   span is not the same act as inventing an unmeasured one.
3. **First mark wins.** A span end that fires more than once (a first byte is marked from a callback that fires per
   token) must not move, and the guard lives in the object that holds the mark, not at the call site.
4. **Release-visible.** Ordinary INFO log lines and durable records, not debug aids behind a flag.
5. **Never subtract wall stamps across processes.** A wall stamp is there to be read beside `agent.log`, nothing more.
6. **Join by id, never by time.** The keys are the message's submission id and
   `correlation_id` for the gesture chain.
7. **A span boundary is a fact about bytes, not intent.** A "provider first byte" span opened before the request was
   assembled wears the provider's name over hermes work.
8. **One authority per span.** A second measurement is a second authority, and the two will drift.

**Rule 1 has a LIST form**: a list that was shortened is as much a silent zero
as a phase that defaulted, so a row carrying a list must also carry every way
that list can be short: `OfficeProjection` carries `actors_truncated` /
`actors_unreadable` (`agent_runtime/office/projection.py`), `conflict_guessed_keys`
beside `conflict_actor_keys`, and `office_actors_unreadable` comes out of
`copy_workspace_content`. **Those, and the parity warnings that carry them, are
canon in [06 — Office and board](06-office-and-board.md) § "The parity warnings
the office raises"**.

**Rule 1 read from the other side, 2026-08-31 (the instance-replication lane).**
`result["persona_instance_sync"]` is emitted **unconditionally** on every realm
pull — including against a peer that publishes no projection, where it carries
`source: null` — because here an absent KEY and a present-but-null answer mean
two different things ("this ack came from an older hermes" vs "this peer runs
one"), and an omitted key can only say the second by accident. Where rule 1
forbids inventing a zero for a phase that did not run, this forbids the mirror:
dropping the key for a lane that DID run and found nothing. Its sibling receipt
is a domain event rather than a log line, and the honesty is the same kind: a
replication mint emits `persona_instance.replicated`
(`agent_runtime/vocabulary/event_contracts.py:109`) and never `persona_instance.created`,
because that type means "this machine authored an agent" to every consumer that
reads it, and one pull posing as N local creates is a lie no grep over the log
can detect.

**Rule 1 read a third way: a refusal is not an answer.** `realm_sync_status`
degrades on a denied credential: the authorization gates the remote half, and
the denial rides the `remote_checked` / `remote_check_error` pair rather than a
new key (01 § realms and workspaces). Name the half you could not answer, out
loud, instead of collapsing the whole answer down to the missing part.

## The receipt census

| receipt (grep this) | emitter | consumer |
|---|---|---|
| `agent_create_phases persona=… instance_ms=… phases=… pid=…` | const `agent_runtime/agent_lifecycle/agent_create_phases.py:77-79`, emitted by `log_create_subphases` | drop-latency attribution |
| `harness serve boot timeline: <k=v …>` | `agent_runtime/serve_process/session.py::ServeSession._announce_ready`, line built by `BootTimeline.log_line` (`agent_runtime/serve/registry/boot_timeline.py`) | operator grep; the same method also puts the timeline on the `ready` frame |
| `API call #N: model=… provider=… in=… out=… total=… latency=…s[ cache=…/… (…%)][ write=…][ id=…][ upstream=…][ hdr=…s ttfb=…s ttft=…s first=…]` | `agent/turn_usage.py` | provider-vs-hermes attribution; `tests/agent/test_turn_usage_log_line.py` |
| `stream_gap_receipt request=… model=… end=… gap_ms=… events=… kinds=… chunks=… bytes=… first_chunk_ms=… last_chunk_ms=… text_chunk_ms=… parse_first_ms=… parse_last_ms=… first_lag_ms=… max_lag_ms=… text_lag_ms=… stall_samples=… stall_max_ms=… stall_over50_ms=… output_tokens=… reasoning_tokens=… reasoning_summary_chars=… gap_ms_per_reasoning_token=…` | `agent_runtime/observability/stream_gap_receipt.py` (`STREAM_GAP_RECEIPT`), one line per streamed Codex request on its terminal event (just ahead of `API call #N`); byte stamps ride `install_transport_phase_trace` (the wrap goes on the first response after the receipt opens, any content type, and every hook reads the receipt off the httpx client -- h-send-window: all live receipts before it read `chunks=0`), parse stamps the fork seam in `run_codex_stream`'s `_on_event` | splits the first-event → first-text gap: no bytes in the window (`chunks=0`, late `text_chunk_ms`) is provider silence; counted `kinds` with ~0 lag is provider frames that are not reply text; large `max_lag_ms` or `stall_max_ms`/`stall_over50_ms` is this process (a GIL-starved reader or a slow parse). Window times are ms from the first parsed event; lag is a lower bound. `first_lag_ms` is the first event's own (a cold process pays the SDK's event-model build there). |
| `send_window_receipt request=… model=… end=… conn=new/reused http=… body_bytes=… content_type=… pool_ms=… connect_ms=… tls_ms=… upload_ms=… request_sent_ms=… server_wait_ms=… response_headers_ms=… first_byte_ms=… first_event_ms=… first_event_lag_ms=… stall_samples=… stall_max_ms=… stall_over50_ms=… wait_on=local/network/server` | `agent_runtime/observability/send_window_receipt.py` (`SEND_WINDOW_RECEIPT`), one line per streamed Codex request on its first parsed event (ahead of its `stream_gap_receipt`); the httpx request hook opens it, httpcore's trace events, the byte wrap and the `_on_event` seam stamp it | splits request start → first event. Times are ms from the httpx request hook. `conn=reused` with `connect_ms=na tls_ms=na` is a pooled connection; `server_wait_ms` (body sent → response headers) is the network round trip plus the provider; `stall_*` is a sampler thread's wake-up lateness over the whole window -- a GIL-starved or stalled serve shows there, and also inflates the httpcore stamps taken on the sending thread, so read `connect_ms`/`upload_ms` against it. `first_event_lag_ms` is the SDK parse of the first event (a cold process pays its event-model build). `wait_on` names the largest share. |
| `[MissionChatTiming]` / `[MissionDropTiming]` | launcher — see the launcher section below | read by eye |


**Terminal process presence (2026-10-19, `RT-EMIT-RUNNING-WORK-CHAT`).** Two EventLog events, not
log lines: `running_work.process_started` / `running_work.process_ended` (`{process_session_id,
work_id, pid, command, owner_task_id, started_at}` plus `{exit_code, completion_reason}` on the end;
`command` carries the checkpoint's redaction and the row's 400 bound), appended by
`agent_runtime/running_work/running/process_presence.py` on a background process's spawn and FIRST finish,
fail-safe (a failed append never touches the process).

### Serve request lanes: who asked, and every request counted

`agent_runtime/serve_process/request_pool.py` times every shared- and read-lane job. A job that
waited or ran at least `SHARED_LANE_SLOW_MS` (1 s) logs `shared_lane_slow lane= label= queue_ms=
run_ms= busy_at_submit= origin=`; a job held for a preparing turn logs `lane_held_for_turn … origin=`.
Every job, slow or not, is counted in `LaneRollup`: one `lane_rollup lane= window_s= requests=
queue_ms= run_ms= max_queue_ms= methods=<name:count,…> origins=<token:count,…>` line per lane per
`LANE_ROLLUP_WINDOW_S` (60 s) of traffic, the busiest 8 of each named, closed by the first job that
ends past the window (no timer, nothing for an idle lane; a record measured under 20 µs). `origin`
is the request's optional envelope member `{action, caller, trigger}` (ids only, never `params`),
reduced to `<action>/<caller>/<trigger>` by `serve_rpc/request_origin.py`, `-` when absent; an older
client sends none and an older serve ignores it (row
`RT-FU-EVERY-REQUEST-SAYS-WHO-IN-ETERNIA-ASKED-AND-HOW-LONG-IT-WAITED`).

### Create, prewarm, boot

`agent_create_phases` bills five named spans of one mint — `bindable_ms`,
`chat_root_ms`, `instance_write_ms`, `event_append_ms`, `spawned_by_write_ms`
(`agent_create_phases.py:92-105`) — rendered `name:ms,name:ms` in that order, or
the token `-` when nothing was recorded (`NO_PHASES`, `:85`), so a parser never
has to tell "no such key" from "nothing ran". Spans ride a `ContextVar`, so a
concurrent build on another thread cannot land in a create's receipt (`:44-48`).

A new observability number rides the RPC result a launcher parser already reads,
or it rides a log receipt, never a new key on the parity envelope.

`harness serve boot timeline:` renders
`BootTimeline.stamps()` as `key=value` pairs: `interpreter_ms` (psutil-derived,
ABSENT when the platform will not report a creation time), the segments that
decompose it — `interpreter_boot_ms`, `main_import_ms`, `dispatch_ms`,
`bytecode_sweep_ms`, `harness_parser_ms` (`hermes_cli/fork_install/boot_clock.py`)
— then the phases in completion order
(`head_publish_ms`, `store_root_ms`,
`service_foundations_ms`), then
`elapsed_ms` and `total_ms`. A phase recorded twice ACCUMULATES
and is stamped as it COMPLETES, so a boot that
wedges before `ready` still carries everything it finished.

### The launcher's lines

All of them ride `Logger` into `<temp>/eternia_launcher_diag.log` — the EMITTERS
run unconditionally, but the disk tee installs only in debug or opt-in support
builds (`kDebugMode || ETERNIA_VOICE_DIAGNOSTICS`); a release binary emits to a
logger nothing tees. Lines are stamped `[<UTC ISO-8601>] <level> <logger> — <message>`
(Eternia's `lib/core/telemetry/diag_log_file.dart`). Bullet paths below are
Eternia's, relative to `packages/agents/`.

* `[MissionChatTiming] turn_id=<id>[ send=…][ locality=…][ install=…]
  send_to_admit_ms=… admit_to_first_delta_ms=… first_delta_to_end_ms=…
  end_to_settle_ms=…[ remote_dial_ms=…][ ui_…]` —
  `eternia_agent_chat/lib/data/agent_console_turn_timeline.dart`, with its marker
  const. One line per turn, at settle. Absent fields omitted entirely.
* `[MissionDropTiming] correlation=… persona=… slug=… layout_mutate_ms=…
  rpc_ms=… rpc_instance_ms=… roster_confirmed_ms=… sprite_ms=…
  sprite_source=cold|warm|absent sprite_lane=serve|cli first_paint_ms=…` —
  `eternia_agent_map/lib/src/placing/agent_map_drop_timeline.dart`, with its
  marker const.

### Stored prompt rows

A chat of before the session owner may have rows of what the model was shown,
`<store>/prompt_observability/<context_id>.json` and `prompt_observability_archive/`
(`agent_runtime/prompt_observability/context_store.py`). Nothing writes one any more. They are read by
`runtime.prompt_context.show` ([03](03-transport-and-wire.md)) and `harness prompt-context show --context-id <id>`
(`hermes_cli/harness_parts/prompt_context_commands.py::_cmd_prompt_context_show`), with an honest `not_found`.

## Display redaction: values, never words

Every lane that decides what an operator or a channel reader sees of a free-text
field asks one owner, `agent_runtime/vocabulary/redaction.py`: `scrub_secret_values` replaces
a secret VALUE in place (an assignment, a bearer/header credential, a signed URL,
a token shape) and keeps every word around it; `has_secret_value` is the test a
lane asks before refusing an opaque id or a label (a scrubbed id is a wrong id);
`mask_local_paths` shortens an absolute path to a root-relative label or
`…/<name>`, once — a path already shortened by another lane (`…/a/b/c`) is not cut again,
and a generated-tree path (`/doc/…`, `/runtime/…`, `/ref/…`) is a label it keeps as written,
as the operator tool target does; `scrub_display_text` is the two together. No lane withholds a field
because a word like "token" or "password" appears in it, and none drops a field
for a slash (2026-10-16, plan `docs/agent-runtime-harness/archive/redaction-one-value-redactor-2026-10-15.md`).
Observe mode (`HERMES_REDACTION_MODE=observe`) marks `would_redact` where the value
redactor changed a field. `tests/tooling/test_no_secret_word_decisions.py` refuses
a secret-word tuple used as a decision in any fork module.

## The consumers

A timeline with no consumer is a file, not observability.

* **Eternia's `tool/mission_boot_receipt_audit.dart`**. One assertion: a boot whose
  receipt shows `spawn_to_ready` resolved while `authoritative` is still listed
  under `unresolved=` is a defect. Exit `0`/`1`/`2`/`3`/`64`, where
  `3` covers TWO guards — zero `[MissionBoot]` receipts parsed, or the audited
  phase key matched nothing anywhere in the file. One constant serves all four
  positions that token can occupy, so a misspelling produces exit 3, not a quiet
  green.

## A short list is never a complete one

The actor-directory read returns a typed `ActorScan(actors, unreadable)` so the
two facts travel together (`agent_runtime/office/` — `ActorScan` in `models.py`,
`read_actor_dir` in `files.py`, `OfficeStore.scan_actors` in `store.py`). The
realm pull's read of a PEER's actor directory (`office_sync._read_remote_office`)
delegates to the same reader, so the one place where two spellings disagreeing
would produce a DELETION rather than a wrong number cannot drift.

## Invariants

1. **A receipt's format string is a contract.**
2. **`pid=` is last; variable-length tails are last.**
3. **Every receipt leads with a family token**, then `key=value`. A census greps
   tokens, never the prose after them.
4. **Observability must never be the reason something fails.** Instruments are
   defensive by construction: the boot-timeline
   annotation is wrapped in a bare `except`, and
   `log_create_subphases` never raises and never measures
   (`agent_create_phases.py::log_create_subphases`).
5. **Receipts carry timings and ids only.** Never a display name, never a
   resolved toolset, never operator message text (`agent_create_phases.py:64-66`).
6. **A scanner that matches nothing must exit nonzero.**

## Open rows

* **Nothing schedules the boot audit**: `mission_boot_receipt_audit.dart` runs only when a human remembers.
