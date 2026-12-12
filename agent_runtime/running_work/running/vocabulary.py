"""The running_work vocabulary: the projection name, the limits, the kinds and
sources, the status words, the lane and source tokens, the stale fallbacks,
the two durable store filenames and the ``_pid_identity`` verdicts.

A vocabulary module (sheet ``running_work.md`` §1): exempt from the 100-line floor."""

from __future__ import annotations

__layer__ = "models"


PROJECTION = "running_work"

#: Hard cap on the inline output preview carried on every row. Declared
#: ``by_design`` through the accountant whenever it actually truncates.
TAIL_PREVIEW_LIMIT = 200
#: Hard cap on the ``work peek`` tail. Deliberately small: the peek exists so an
#: operator can see what a process is doing without flooding an agent's context.
PEEK_TAIL_LIMIT = 2048

KIND_TERMINAL = "terminal"
KIND_DELEGATION = "delegation"
KIND_CHAT_TURN = "chat_turn"
KIND_CRON_JOB = "cron_job"
#: Detached agent-to-agent dispatches (``agent_chat_send(wait=false)``), backed
#: by :mod:`agent_runtime.running_work.dispatch.dispatch_store`. Declared in this tuple one wave
#: BEFORE its producer existed, so the wire vocabulary was complete from the
#: first landing and no consumer had to re-derive it when the lane arrived.
KIND_DISPATCH = "dispatch"
#: A tool call, in one of two shapes. In flight INSIDE a live chat turn — the
#: foreground ``terminal`` command the turn is blocked on (RW2): a child row
#: carrying ``parent_work_id`` (``chat_turn:<turn_id>``), produced by the
#: chat-turn lane from the executing process's live-turn registry, existing only
#: where that process answers. Or PROMOTED to the background past its threshold
#: (``agent_runtime/chat_tools/long_tool_calls.py``, RT-LONG-TOOL-CALLS-BACKGROUND): ``background:
#: true``, ``handle``, no parent, read durably from :data:`_TOOL_CALLS_FILENAME`
#: by the ``tool_call`` source.
KIND_TOOL_CALL = "tool_call"
#: A job an MCP server runs in the background on an agent's behalf (a QA build), from the moment
#: a tool result names it until its finish wake is settled. Written by ``agent_runtime/chat_tools/mcp_job_wake.py``
#: to :data:`_MCP_JOBS_FILENAME`; read durably, like the terminal checkpoint.
KIND_MCP_JOB = "mcp_job"
#: A build — agent-started (a terminal row the Flutter recognizer reclassifies), announced
#: by its own writer into the build registry, or detected under a bound repo slot
#: (plan ``docs/agent-runtime-harness/archive/build-running-work-2026-10-04.md`` §1).
KIND_BUILD = "build"
#: A scheduler fire (``work_store/serve_scheduler.py``) from the moment it queues on its chat root until
#: the turn settles — read durably from the send-queue entries whose origin names a schedule
#: (RT-SCHEDULE-TURN-RUNNING-WORK, RULED 2026-10-18: its own kind, not ``cron_job``).
KIND_SCHEDULED_TURN = "scheduled_turn"
#: A platform message the messaging bridge queued on a bound instance's chat root, until the turn settles —
#: read durably from the send-queue entries whose origin carries a ``messaging`` block (p10-messaging M4).
KIND_MESSAGING_TURN = "messaging_turn"

#: How far back an UNDELIVERABLE dispatch keeps surfacing on the Activity
#: projection. A day, because "your agent's answer was thrown away" is worth
#: seeing on the next session start, and not forever, because the HUD reports
#: what the machine is doing now rather than serving as an incident archive.
#:
#: BOUND, STATED: past this window the row goes silent here with no "N older"
#: affordance. That is a deliberate limit of THIS surface, not a claim that
#: nothing older happened — the drop is still in the EventLog
#: (``dispatch.dropped``), still on the store row, and still reported to the
#: dispatching agent through ``agent_chat_dispatches``. A counted-older
#: affordance belongs here eventually; until it exists, a reader must not treat
#: an empty dispatch lane as "nothing was ever abandoned".
_UNDELIVERABLE_WINDOW_SECONDS = 24 * 60 * 60

RUNNING_WORK_KINDS = (
    KIND_TERMINAL,
    KIND_DELEGATION,
    KIND_CHAT_TURN,
    KIND_CRON_JOB,
    KIND_DISPATCH,
    KIND_TOOL_CALL,
    KIND_MCP_JOB,
    KIND_BUILD,
    KIND_SCHEDULED_TURN,
    KIND_MESSAGING_TURN,
)

#: The lanes that report a ``sources`` entry on every build. ``dispatch`` joined
#: at WP-H2, when it acquired a producer (:mod:`agent_runtime.running_work.dispatch.dispatch_store`);
#: until then declaring a source for a lane nothing could write would have been
#: the dead-by-emptiness the parity rules forbid.
RUNNING_WORK_SOURCES = (
    KIND_TERMINAL,
    KIND_DELEGATION,
    KIND_CHAT_TURN,
    KIND_CRON_JOB,
    KIND_DISPATCH,
    KIND_MCP_JOB,
    KIND_TOOL_CALL,
    KIND_BUILD,
    KIND_SCHEDULED_TURN,
    KIND_MESSAGING_TURN,
)

STATUS_RUNNING = "running"

#: A ``chat_turn`` row's ``phase`` when it is not a turn but an until-done run checking the pass that ended
#: (``lanes_chat.ChatTurnLane.checking_row``); a turn's row carries no ``phase``. Additive: a client that does
#: not read it shows the row as the run's running pass, which is what holds the chat.
PHASE_CHECKING = "checking"
#: That row's ``title``.
CHECKING_TITLE = "Checking whether the task is done"
STATUS_STALLING = "stalling"
STATUS_STALLED = "stalled"
STATUS_FINALIZING = "finalizing"
STATUS_COMPLETED = "completed"
STATUS_ERROR = "error"
STATUS_UNKNOWN = "unknown"

STATUS_VALUES = (
    STATUS_RUNNING,
    STATUS_STALLING,
    STATUS_STALLED,
    STATUS_FINALIZING,
    STATUS_COMPLETED,
    STATUS_ERROR,
    STATUS_UNKNOWN,
)

SOURCE_OK = "ok"
SOURCE_UNAVAILABLE = "unavailable"

LANE_LIVE = "live"
LANE_DURABLE = "durable"

#: Reason a lane reports ``unavailable`` because its truth is a process-global
#: that only the owning process can answer.
REASON_NOT_IN_PROCESS = "not_in_process"

#: Fallback stale thresholds, used ONLY when ``agent.subagents.background`` is not
#: resident (i.e. the durable lane, where no progress token exists anyway and
#: these are therefore unreachable). When the module IS resident its constants
#: are read directly so this file never becomes a second authority for them.
_FALLBACK_STALE_IDLE_SECONDS = 450.0
_FALLBACK_STALE_IN_TOOL_SECONDS = 1200.0
#: A live chat turn is ``stalling`` once its quiet time reaches this share of
#: the stale threshold that applies to it, and ``stalled`` at the threshold.
#: The thresholds stay the delegation monitor's (one authority); this is the
#: early-warning step the delegation record words carry and a turn did not.
STALLING_FRACTION = 0.5

#: Per-lane row cap. A runaway subsystem must not be able to inflate the
#: snapshot; overflow is accounted (``lane_capped``, by design) rather than
#: dropped in silence.
_MAX_ROWS_PER_SOURCE = 200

_CHECKPOINT_FILENAME = "processes.json"
_MCP_JOBS_FILENAME = "mcp_jobs.json"
#: Promoted long tool calls, written by ``agent_runtime/chat_tools/long_tool_calls.py`` (its ``CHECKPOINT_FILENAME``).
_TOOL_CALLS_FILENAME = "tool_calls.json"
_STATE_DB_FILENAME = "state.db"
#: Where a finished background process leaves its receipt, under the home that holds the
#: checkpoint (upstream ``tools/process_registry_results.save_completed_result``: one
#: ``proc_*.json`` per process, written as it finishes). Read by the terminal lane's ended rows.
_PROCESS_RESULTS_DIR = ("logs", "process-results")


#: ``_pid_identity`` verdicts. The split between the last two matters more than
#: it looks: "a different process holds this number" and "I could not read this
#: number's start time" lead to OPPOSITE actions. The first is proof the work is
#: gone (drop the row); the second is an absence of proof (keep the row, admit
#: it is unverified). Collapsing them — which the first implementation did —
#: means a psutil hiccup or an access-denied probe silently deletes a running
#: build from the operator's HUD and files it under "recycled PID".
PID_VERIFIED = "verified"
PID_DEAD = "dead"
PID_RECYCLED = "recycled"
PID_NO_BASELINE = "no_baseline"
PID_START_TIME_UNREADABLE = "start_time_unreadable"

#: Boundary words read off the stores and seams this projection consumes, each
#: with one reader: the live process registry's ``status`` for a child that has
#: exited (``lanes_process``), the ``async_delegations.state`` a settling
#: delegation carries (``lanes_chat``), and the kill seam's answer when it held
#: no such session (``surface.cancel_work``).
REGISTRY_EXITED = "exited"
DELEGATION_STATE_FINALIZING = "finalizing"
KILL_NOT_FOUND = "not_found"
