"""Per-turn phase spans for one Mission Control chat turn (turn record v3).

**The question this answers.** "My messaging feels slow" was, until this
module, answerable only by hand-correlating four unstructured sources across
two clocks: ``agent.log`` prose, the turn record's wall stamps, the emitter's
``ttft_ms`` (whose clock starts LATE — see below), and the launcher's dateless
local-time diag lines. The turn record now carries the breakdown itself, so a
single turn answers "how much of this was hermes admission and how much was the
provider?" without dispatching an investigation.

**What a mark is.** One integer: elapsed **milliseconds from the monotonic
anchor** taken at command-handler entry. Nothing here is ever a wall-clock
delta, and no mark is ever subtracted from a mark taken in another process.
``anchored_at`` is the single wall stamp, and it exists for ONE purpose — to
cross-reference this turn against ``agent.log`` by eye. Subtracting it from
anything is a bug.

**Honesty contract** — inherited verbatim from
``lib/features/mission_control/data/mission_boot_timeline.dart`` in the
launcher, which is the reason the boot investigation worked:

1. **an unresolved phase is ABSENT, never a fake ``0``.** A turn that died
   before it reached the provider has NO ``provider_first_byte`` key. Not
   ``0``, not ``null``, not present-and-empty. This is the rule the whole plan
   exists to protect: a zero is a measurement, and a phase that never happened
   was not measured. :func:`safe_turn_phases` drops keys it cannot read rather
   than defaulting them, and :meth:`TurnPhaseMarks.snapshot` emits only what
   was marked.
2. **monotonic clock only.** ``time.monotonic`` by construction — the anchor
   and every mark come from the same injected callable, so a unit test drives
   the whole timeline with a scripted clock and a live turn cannot be poisoned
   by an NTP step.
3. **first mark wins.** ``provider_first_byte`` is marked from the emitter's
   ``delta()`` on the first REPLY-TEXT delta (not the provider's first byte —
   the key name is historical and pinned), which fires once per token; a second mark must not move the
   first. Enforced here rather than at the call site, because "the call site
   remembered to guard" is not a property anything can assert.
4. **release-visible.** These are real accounting on the durable record, not a
   debug aid behind a flag. They ride the persists the turn already performs
   (write-ahead + terminal); this module adds no writes and no I/O of its own.

**Why the emitter's ``ttft_ms`` is not enough** (gap G1). The
``_ChatProtocolV2Emitter`` is constructed only AFTER replay checks, the native
history load, the turn-context build and the prompt-observability row build, so
its clock cannot see the several seconds of profile bootstrap that precede it
on a cold turn. ``phases`` is a SUPERSET of that measurement, not a
replacement: ``ttft_ms`` keeps its meaning and its origin.

**Cost.** One small dict and ~10 ``time.monotonic()`` reads per TURN. Nothing
per delta — the emitter's first-byte mark is guarded by a plain boolean read
before this module is ever entered.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any, Callable

from agent_runtime.vocabulary import now_iso_micro, register_process_state
import agent_runtime.chat_turn.warmup.idle_turn_keeper as idle_turn_keeper
from agent_runtime.providers import note_process_request_sent
from agent_runtime.observability import CpuAnchor, emit_send_prep_receipt

__layer__ = "policy"

#: The one key this whole module adds to a turn record.
TURN_PHASES_KEY = "phases"

#: The turn-record schema version that carries :data:`TURN_PHASES_KEY`.
#:
#: A v2 record has no ``phases`` key and is NOT migrated: records already on
#: disk stay exactly as they were written, and every reader must tolerate their
#: absence. Bumping is how a reader tells "this turn predates phase spans" from
#: "this turn was instrumented and never reached that phase" — two different
#: facts that a silent version would collapse.
TURN_RECORD_SCHEMA_VERSION = 3

#: The elapsed-ms marks, in the order a healthy turn passes through them.
#:
#: ``request_received`` is 0 BY DEFINITION — it is the anchor, not a
#: measurement, and it is the only key here that is always present.
PHASE_ORDER: tuple[str, ...] = (
    "request_received",
    "context_built",
    "observability_built",
    "emitter_created",
    "write_ahead",
    "agent_ready",
    "provider_request_started",
    # h-chatperf (2026-10-03): the hermes half of the provider span, split.
    "conversation_started",
    "turn_context_built",
    "preflight_done",
    "request_built",
    "request_assembled",
    # …and the transport half (``agent_runtime.observability.transport_phase_trace``).
    # ``tls_done`` is ABSENT on a request that rode a pooled connection.
    "client_built",
    "tls_done",
    "request_sent",
    "response_headers",
    "provider_first_byte",
    "provider_returned",
    "stream_done",
    "native_committed",
    "projected",
)

#: Booleans. Absent when the turn could not establish the fact honestly.
#:
#: ``agent_init_cold`` is NARROWER than its name: ``true`` means this turn CONSTRUCTED its agent
#: object (no resident actor was reused), nothing more. Process-level caches under construction
#: (tool definitions, the restored system prompt) can be warm on a ``true`` turn, and with
#: ``persona_chat.hot_sessions_enabled`` off (the default) there is no resident registry, so every
#: turn reads ``true``. ``agent_init_source`` below says which (RT-TURN-AGENT-INIT-COLD-ALWAYS-TRUE).
PHASE_FLAGS: tuple[str, ...] = ("agent_init_cold",)

#: Closed-set labels: name -> the values it may take. Absent when the turn did not establish it.
#: ``context_native_history_source`` says where ``_build_context`` got the native history:
#: ``resident`` (the resident actor's lineage-stamped copy, lineage-stamp S3) or ``read``
#: (SessionDB). Before it, "reused or read" was inferred from ``context_native_history_ms``.
#: ``agent_init_source`` qualifies ``agent_init_cold``: ``resident`` (a resident actor was reused),
#: ``constructed`` (a resident registry was asked and built one: a miss or a rebuild, named by the
#: ``resident_rebuild_*`` timing keys), ``constructed_no_registry`` (hot sessions are off, or the turn
#: has no chat root: nothing could have been reused).
PHASE_LABELS: dict[str, frozenset[str]] = {
    "context_native_history_source": frozenset({"resident", "read"}),
    "agent_init_source": frozenset({"resident", "constructed", "constructed_no_registry"}),
}

#: Non-negative counts (Stage 4 attribution). Absent when unobservable — see
#: the field notes in :meth:`TurnPhaseMarks.count`.
#:
#: ``visibility_bundle_builds`` is the receipt for "one chat-lane visibility
#: resolve per turn" (``agent_runtime.chat_tools.chat_lane_bundle``). Like
#: ``registry_probe_rounds`` it is a DELTA across the turn of a thread-cumulative
#: counter, and like it, ``0`` is the interesting answer: a warm steady-state
#: turn of an unchanged chat reuses the bundle and builds none. ``1`` is the
#: honest cost of the first turn after any keyed input moved; anything above ``1``
#: means something is re-resolving what the bundle was supposed to hold.
#: ``prewarm_overlapped`` is chat-turn-prep Stage 6's CP-2 recorder and is
#: sampled exactly the way ``builds_overlapped`` is — spans on one monotonic
#: clock, intersected with the turn's own window. It answers the question
#: ``builds_overlapped`` leaves open: on 2026-09-07 a chat-open actor prewarm
#: for the operator's own root ran 5,750 ms across the whole of a turn's
#: pre-admit span, and nothing on the record could say so. ``None`` (absent)
#: for a process that has never constructed one; ``0`` is a finding.
PHASE_COUNTERS: tuple[str, ...] = (
    "registry_probe_rounds",
    "builds_overlapped",
    "visibility_bundle_builds",
    "prewarm_overlapped",
)

#: Every key the block may carry, in the order a human reads the turn.
#: ``agent_init_cold`` sits next to ``agent_ready`` because it qualifies it.
#:
#: This is the order :meth:`TurnPhaseMarks.snapshot` builds and the order
#: :func:`safe_turn_phases` re-emits — NOT the order on disk. The turn store
#: serializes with ``sort_keys=True``, so a persisted block is alphabetical.
#: The join contract is the key NAMES and their meaning; nothing may depend on
#: ordering, and this tuple is also the closed set a reader is allowed to see.
_BLOCK_ORDER: tuple[str, ...] = (
    "request_received",
    "context_built",
    "context_native_history_source",
    "observability_built",
    "emitter_created",
    "write_ahead",
    "agent_ready",
    "agent_init_cold",
    "agent_init_source",
    "provider_request_started",
    "conversation_started",
    "turn_context_built",
    "preflight_done",
    "request_built",
    "request_assembled",
    "client_built",
    "tls_done",
    "request_sent",
    "response_headers",
    "provider_first_byte",
    "provider_returned",
    "stream_done",
    "native_committed",
    "projected",
    "registry_probe_rounds",
    "visibility_bundle_builds",
    "builds_overlapped",
    "prewarm_overlapped",
)

_KNOWN_MARKS = frozenset(PHASE_ORDER)

class _PhaseHooks:
    """This module's process-wide wiring and memo: the ``request_sent`` listeners and the
    trace-marker map.

    Process scope because the listeners are import-time wiring every turn in the process runs,
    and the marker map is one lazily built memo of a constant table, the same for every turn.
    """

    def __init__(self) -> None:
        #: h-warm-phases: work a turn defers to its own ``request_sent`` (the request has left; the
        #: turn waits on the network). Registered by the module that owns the work, at its import.
        self.request_sent_listeners: list[Callable[[], Any]] = []
        #: ``step`` -> mark name, built on the first marker of the first turn
        #: (:func:`_trace_marker_steps`); None until then.
        self.trace_marker_steps: dict[str, str] | None = None

    def reset(self) -> None:
        """Drop the marker memo; keep the listeners, which are import-time wiring no re-import
        puts back (declarations, not state)."""

        self.trace_marker_steps = None


_HOOKS = _PhaseHooks()
register_process_state(__name__, _HOOKS.reset, holds=("_HOOKS",))


def on_request_sent(listener: Callable[[], Any]) -> None:
    """Run ``listener`` at every turn's ``request_sent`` mark (once per listener; never raises into the turn)."""

    if listener not in _HOOKS.request_sent_listeners:
        _HOOKS.request_sent_listeners.append(listener)


def _notify_request_sent() -> None:
    for listener in tuple(_HOOKS.request_sent_listeners):
        try:
            listener()
        except Exception:
            logging.getLogger(__name__).debug("request_sent listener failed", exc_info=True)
_KNOWN_FLAGS = frozenset(PHASE_FLAGS)
_KNOWN_LABELS = PHASE_LABELS
_KNOWN_COUNTERS = frozenset(PHASE_COUNTERS)

#: A turn is bounded by its wall budget (240 s by default, minutes at worst). A
#: "phase" a full day after the anchor is not a slow turn, it is a corrupt or
#: adversarial record, and admitting it would let one bad row blow up a
#: consumer's axis. Rejected on READ only — the writer cannot produce one.
_MAX_ELAPSED_MS = 24 * 60 * 60 * 1000

#: Same reasoning for the counters: a plausible ceiling, not a semantic one.
_MAX_COUNT = 1_000_000

_ANCHORED_AT_KEY = "anchored_at"
_ANCHORED_AT_MAX_CHARS = 80


class TurnPhaseMarks:
    """The turn's monotonic timeline. Created ONCE, at command-handler entry.

    Construction IS the anchor: there is no separate ``start()`` to forget, and
    no window in which a mark could be taken against an anchor that does not
    exist yet. The instance is carried down the turn on the (frozen) turn plan
    — it is an instrument, never a decision, so nothing downstream may read a
    mark back out to change what the turn does.
    """

    __slots__ = (
        "__weakref__",
        "_anchor",
        "_anchored_at",
        "_baselines",
        "_counters",
        "_cpu_anchor",
        "_flags",
        "_labels",
        "_lock",
        "_marks",
        "_monotonic",
        "receipt_turn",
    )

    def __init__(
        self,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        wall_now: Callable[[], str] = now_iso_micro,
    ) -> None:
        self._monotonic = monotonic
        self._anchor = float(monotonic())
        self._anchored_at = str(wall_now())
        self._marks: dict[str, int] = {"request_received": 0}
        self._flags: dict[str, bool] = {}
        self._labels: dict[str, str] = {}
        self._counters: dict[str, int] = {}
        self._baselines: dict[str, int] = {}
        # Marks are taken from the turn thread with ONE exception —
        # ``provider_first_byte`` rides the stream callback, which the runtime
        # may deliver from a worker thread. The lock is per-PHASE (about eleven
        # acquisitions for a whole turn), not per delta, so first-mark-wins is
        # an actual guarantee rather than a benign-looking race.
        self._lock = threading.Lock()
        # h-prereq-window: the near end of the ``send_prep_receipt``'s ``cpu_ms``, and the
        # client message id it is keyed on (the handler stamps it once it has parsed args).
        self._cpu_anchor = CpuAnchor()
        self.receipt_turn: str | None = None
        # h-idle-turn: no memo rebuild and no keep-warm while a turn is between here and request_sent.
        idle_turn_keeper.note_window_opened(self)

    # ── reading ────────────────────────────────────────────────────────────

    @property
    def anchored_at(self) -> str:
        """The one wall stamp. For eyeballing ``agent.log``; never arithmetic."""

        return self._anchored_at

    @property
    def anchor_monotonic(self) -> float:
        """The raw monotonic origin, for callers that must compare SPANS.

        Stage 4's ``builds_overlapped`` needs "did this build's span intersect
        the turn's?", which is an interval question and cannot be answered from
        elapsed-ms alone. Exposed deliberately and used only for that.
        """

        return self._anchor

    def get(self, name: str) -> int | None:
        """The standing value of one mark, or ``None`` if it was never taken.

        The ONLY read-back the turn does, and it exists for one caller: Stage
        4's overlap window needs ``stream_done``. Nothing may branch on a mark
        — an instrument that steers the thing it measures is not an instrument.
        """

        return self._marks.get(name)

    # ── writing ────────────────────────────────────────────────────────────

    def mark(self, name: str) -> int:
        """Record ``name`` at NOW. First mark wins; returns the standing value.

        Raises on an unknown phase name on purpose. Every call site passes a
        literal from :data:`PHASE_ORDER`, so a typo is a coding error that must
        surface in the test run — the alternative (silently accepting it) is a
        phase that vanishes from the record with nothing to show it ever
        existed, which is precisely the failure this instrument exists to make
        impossible.
        """

        if name not in _KNOWN_MARKS:
            raise ValueError(f"unknown turn phase {name!r}")
        with self._lock:
            existing = self._marks.get(name)
            if existing is not None:
                return existing
            value = self._elapsed_ms_now()
            self._marks[name] = value
            marks = dict(self._marks) if name == "request_sent" else None
        if marks is not None:
            note_process_request_sent()  # h-prep-contention: the keep-warm chains stop here
            idle_turn_keeper.note_window_closed(self)  # h-idle-turn: the idle keeper takes over
            _notify_request_sent()
            emit_send_prep_receipt(
                marks, PHASE_ORDER, turn=self.receipt_turn, anchored_at=self._anchored_at, anchor=self._cpu_anchor,
            )
        return value

    def flag(self, name: str, value: bool | None) -> None:
        """Record a boolean qualifier, or record NOTHING when it is unknown.

        ``value=None`` is the honest "I could not establish this" and leaves the
        key absent. ``agent_init_cold`` uses it: the cold/warm fact comes from
        the runner's ``resident_actor_reused`` timing, and a turn whose runner
        never reported one must not be described as either.
        """

        if name not in _KNOWN_FLAGS:
            raise ValueError(f"unknown turn phase flag {name!r}")
        if value is None:
            return
        with self._lock:
            self._flags.setdefault(name, bool(value))

    def label(self, name: str, value: str | None) -> None:
        """Record a closed-set label (``PHASE_LABELS``), or NOTHING for ``None`` or a value outside it."""

        allowed = _KNOWN_LABELS.get(name)
        if allowed is None:
            raise ValueError(f"unknown turn phase label {name!r}")
        if value not in allowed:
            return
        with self._lock:
            self._labels.setdefault(name, value)

    def count(self, name: str, value: int | None) -> None:
        """Record a Stage 4 count, or record NOTHING when it is unobservable.

        Same rule as :meth:`flag`, and it matters more here because ``0`` is a
        legitimate, INTERESTING answer for both counters ("no probe rounds",
        "no builds overlapped this turn"). If "unobservable" were also written
        as ``0`` the two would be indistinguishable and the attribution these
        counters exist for would be worthless.
        """

        if name not in _KNOWN_COUNTERS:
            raise ValueError(f"unknown turn phase counter {name!r}")
        if value is None:
            return
        try:
            coerced = int(value)
        except (TypeError, ValueError):
            return
        if coerced < 0:
            return
        with self._lock:
            self._counters.setdefault(name, coerced)

    def set_baseline(self, name: str, value: int | None) -> None:
        """Pin the NEAR end of a cumulative counter, at the anchor.

        Some Stage 4 inputs are process- or thread-cumulative counters that
        nothing may reset (two overlapping observers resetting a shared counter
        would destroy each other's measurement). The turn's number is therefore
        a difference, and a difference needs both ends: this is the end that has
        to be taken before the turn does any work. ``None`` pins nothing, and
        :meth:`count_delta` then records nothing — the counter stays ABSENT
        rather than reporting the process's lifetime total as this turn's.
        """

        if name not in _KNOWN_COUNTERS:
            raise ValueError(f"unknown turn phase counter {name!r}")
        if value is None:
            return
        try:
            coerced = int(value)
        except (TypeError, ValueError):
            return
        with self._lock:
            self._baselines.setdefault(name, coerced)

    def count_delta(self, name: str, current: int | None) -> None:
        """Record ``current - baseline``. Records nothing if either end is unknown."""

        if current is None:
            return
        with self._lock:
            baseline = self._baselines.get(name)
        if baseline is None:
            return
        try:
            coerced = int(current)
        except (TypeError, ValueError):
            return
        self.count(name, max(0, coerced - baseline))

    # ── serialization ──────────────────────────────────────────────────────

    def snapshot(self) -> dict[str, Any]:
        """The ``phases`` block as it goes onto the record.

        Cumulative and idempotent: every persist writes the fullest block known
        at that moment, and a later persist simply carries more keys. Nothing
        that was not marked appears. Never raises — an instrument may not be
        the reason a turn fails to persist.
        """

        with self._lock:
            marks = dict(self._marks)
            flags = dict(self._flags)
            labels = dict(self._labels)
            counters = dict(self._counters)
        block: dict[str, Any] = {_ANCHORED_AT_KEY: self._anchored_at}
        for key in _BLOCK_ORDER:
            if key in marks:
                block[key] = marks[key]
            elif key in flags:
                block[key] = flags[key]
            elif key in labels:
                block[key] = labels[key]
            elif key in counters:
                block[key] = counters[key]
        return block

    # ── internals ──────────────────────────────────────────────────────────

    def _elapsed_ms_now(self) -> int:
        # Clamped at zero rather than trusted: an injected test clock is free to
        # be silly, and a negative "elapsed" is not a fact about any turn.
        return max(0, int((float(self._monotonic()) - self._anchor) * 1000))


#: The ``phase`` value that identifies a payload on the progress callback as a
#: phase-timing INSTRUMENT rather than a Trace-lane event. See
#: :func:`phase_timing_marker_step`.
PHASE_TIMING_PHASE = "timing"

def _trace_marker_steps() -> dict[str, str]:
    """``step`` → mark name, for the trace payloads this module converts.

    Built lazily: the turn store imports this module on every read of a turn
    record, and ``hermes_constants`` is not something a read path should pay
    for. One dict per process, built on the first marker of the first turn.
    """

    if _HOOKS.trace_marker_steps is None:
        from agent_runtime.observability import CONVERSATION_MARKER_STEPS

        # Only steps naming a KNOWN mark: ``mark()`` raises on an unknown name,
        # and a table drift must not become a turn failure on the progress path.
        _HOOKS.trace_marker_steps = {
            step: mark
            for step, mark in CONVERSATION_MARKER_STEPS.items()
            if mark in _KNOWN_MARKS
        }
    return _HOOKS.trace_marker_steps


def phase_timing_marker_step(payload: Any) -> str | None:
    """The recognized marker ``step`` this payload carries, or ``None``.

    ONE authority for "is this progress payload a phase-timing marker?", read
    by two callers that must never disagree:

    * :func:`mark_from_trace_payload` — the consumer that converts it;
    * :meth:`agent_runtime.agents.identity.progress.ChatProgressSink.emit` — the redaction
      boundary the marker has to cross to REACH that consumer.

    The second caller is here because of a live defect (2026-08-23): the sink
    drops any ``run.progress`` payload carrying none of its Trace-lane signal
    keys, and a timing marker carries none of them by construction. Every live
    turn record therefore lacked ``request_assembled`` while the marker was
    firing correctly one layer down. The sink now recognizes a marker through
    this function and forwards it past that filter — as an instrument, not as a
    Trace event.

    Returns the payload's own step (not the mark name) so a caller can re-emit
    a minimal marker shape built from a value it has just validated against a
    closed set, rather than passing arbitrary payload text through.
    """

    if not isinstance(payload, dict):
        return None
    if payload.get("phase") != PHASE_TIMING_PHASE:
        return None
    step = payload.get("step")
    if not isinstance(step, str):
        return None
    return step if step in _trace_marker_steps() else None


def mark_from_trace_payload(marks: TurnPhaseMarks, payload: Any) -> None:
    """Take the phase mark a conversation trace payload names, or take nothing.

    **Why this mark rides a payload instead of a call.** The span the launcher
    audit renders as "provider first_byte" opens at ``provider_request_started``
    — the instant the runner's ready-callback returns — but the conversation
    loop then does real hermes work INSIDE that span before any byte leaves the
    process: the turn-context prologue, tool-schema serialization, prompt-cache
    decoration, request middleware, the ``pre_api_request`` hook, and the
    per-request client build. Measured live (turn ``c59ab99e``, 2026-08-22):
    1,762 ms of the 13,532 ms "provider" span elapsed before the request client
    even existed. The loop sits a layer below the harness and cannot hold this
    turn's :class:`TurnPhaseMarks`, so it announces the dispatch instant as a
    ``run.progress`` timing payload and the mission-chat handler — which does
    hold the marks — converts it here. ``request_assembled`` therefore splits
    the old span honestly: ``provider_request_started → request_assembled`` is
    hermes assembly, ``request_assembled → provider_first_byte`` is client
    init + network + provider + everything the model does before its first
    reply-text delta (reasoning, tool rounds) — the mark is that delta.

    First-mark-wins (enforced by :meth:`TurnPhaseMarks.mark`) keeps the FIRST
    dispatch attempt's instant when the loop's retry ladder re-dispatches.
    Unknown or malformed payloads take nothing — this is an instrument, and an
    instrument must not be a reason a turn fails.

    **The payload has to survive the sink to get here.** On the mission-chat
    lane the loop's marker travels
    ``status_callback → profile_runner._profile_status_callback →
    ChatProgressSink.emit → on_trace``; the sink is a redaction AND a noise
    boundary, and it dropped the marker for lack of Trace-lane signal keys
    until 2026-08-23. :func:`phase_timing_marker_step` is the shared
    recognition both sides now use.
    """

    step = phase_timing_marker_step(payload)
    if step is None:
        return
    marks.mark(_trace_marker_steps()[step])


def safe_handler_anchor(value: Any) -> str | None:
    """One bounded timezone-aware ISO handler wall stamp, never a clock fallback."""
    if not isinstance(value, str) or len(value) > _ANCHORED_AT_MAX_CHARS:
        return None
    text = value.strip()
    if not text or "T" not in text:
        return None
    try:
        stamp = datetime.fromisoformat(text)
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            return None
    except (ValueError, OverflowError):
        return None
    return text


def safe_turn_phases(value: Any) -> dict[str, Any] | None:
    """Sanitize a ``phases`` block for the durable record. ``None`` = no block.

    Defensive in ONE direction only: it drops what it cannot read. It never
    supplies a default, never coerces an absence into ``0``, and never invents
    ``request_received`` for a record that does not carry one — a record
    written before phase spans existed reads back as having none, which is the
    truth about it.
    """

    if not isinstance(value, dict):
        return None
    block: dict[str, Any] = {}
    anchored_at = safe_handler_anchor(value.get(_ANCHORED_AT_KEY))
    if anchored_at is not None:
        block[_ANCHORED_AT_KEY] = anchored_at
    for key in _BLOCK_ORDER:
        if key not in value:
            continue
        raw = value[key]
        if key in _KNOWN_FLAGS:
            if isinstance(raw, bool):
                block[key] = raw
            continue
        if key in _KNOWN_LABELS:
            if isinstance(raw, str) and raw in _KNOWN_LABELS[key]:
                block[key] = raw
            continue
        ceiling = _MAX_ELAPSED_MS if key in _KNOWN_MARKS else _MAX_COUNT
        # bool is an int subclass; a True that landed in an elapsed-ms slot is
        # corruption, not a one-millisecond phase.
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        coerced = int(raw)
        if coerced < 0 or coerced > ceiling:
            continue
        block[key] = coerced
    return block or None


# ── RO-7: the turn's own split, on the wire ─────────────────────────────────
#
# The durable record has carried this breakdown since ``phases`` landed, and on
# 2026-09-06 it answered the operator's question exactly once — by a
# hand-written script that joined the launcher's ``[MissionChatTiming]`` line to
# the ledger file on the turn id. That join said the extra seconds of a local
# turn were spent BEFORE the provider (context assembly, correlated with
# overlapping visibility-bundle builds), which is the opposite of what the
# launcher's line alone suggested. An operator cannot write that script, and the
# timing line is the only thing their log has.
#
# So the terminal payload of a chat turn carries a small, closed projection of
# the same numbers. It is ADDITIVE in the strict sense (the set-plus-integer
# rule's additive case): no existing key moves, no contract integer moves, and a
# consumer that has never heard of it reads the payload exactly as before.

#: The key the block rides under on a chat turn's terminal payload.
TURN_TIMING_KEY = "timing"

#: wire key → the ``phases`` mark/counter it copies. Elapsed-ms marks, so the
#: same ceiling and the same absent-never-zero rule as the block they come from.
_TIMING_FROM_PHASES: tuple[tuple[str, str], ...] = (
    ("request_assembled_ms", "request_assembled"),
    ("provider_first_byte_ms", "provider_first_byte"),
    ("builds_overlapped", "builds_overlapped"),
    # chat-turn-prep Stage 6 item 1 — the PRE-ADMIT half. RO-7's first cut
    # projected the provider boundary and the post-admit durations, which is
    # everything EXCEPT the span the operator's "twice as slow as the Mac"
    # lives in: ``request_received → write_ahead`` measured 906 ms uncontended
    # and 2,796–3,172 ms with a snapshot build beside it, against ~0.2–0.55 s
    # inferred for the Mac (plan §0.1, §0.4). ``write_ahead_ms`` IS the number
    # CP-1 judges this plan on; the two marks before it say which half moved,
    # and ``agent_ready_ms`` closes the post-admit bootstrap the same way.
    ("context_built_ms", "context_built"),
    ("observability_built_ms", "observability_built"),
    ("write_ahead_ms", "write_ahead"),
    ("agent_ready_ms", "agent_ready"),
    # The rebuild receipt CP-7 names the moved component for. It read ≥ 1 on
    # all fifteen agent-chat turns since 2026-08-29 and 2 on any turn
    # overlapping a prewarm, so it is the second fact that explains an outlier
    # — and a MEASURED ``0`` is the answer that acquits the bundle.
    ("visibility_bundle_builds", "visibility_bundle_builds"),
    # h-chatperf (2026-10-03): the stamps inside the provider span. Cold turn
    # 1e4c06ba spent 12.4 s between ``provider_request_started`` and its first
    # byte with ONE mark inside it; these say which of hermes assembly, client
    # build, TLS, upload or the provider's own wait each second went to.
    ("conversation_started_ms", "conversation_started"),
    ("turn_context_built_ms", "turn_context_built"),
    ("preflight_done_ms", "preflight_done"),
    ("request_built_ms", "request_built"),
    ("client_built_ms", "client_built"),
    ("tls_done_ms", "tls_done"),
    ("request_sent_ms", "request_sent"),
    ("response_headers_ms", "response_headers"),
    ("provider_returned_ms", "provider_returned"),
)

#: The wire keys above that are COUNTS rather than elapsed ms, and therefore
#: take the count ceiling. A set beside the pairs so the projection has one
#: place to ask instead of a name comparison inline.
_TIMING_COUNT_KEYS = frozenset({"builds_overlapped", "visibility_bundle_builds"})

#: wire key → the ``profile_timing`` key it copies. The ``profile_`` prefix is
#: the runner's own namespacing (``profile_runner._profile_status_callback``);
#: it is dropped here because the block's names are read by a person looking at
#: one turn, not by a caller walking the runner's namespace.
_TIMING_FROM_PROFILE: tuple[tuple[str, str], ...] = (
    ("turn_context_ms", "profile_conversation_turn_context_ms"),
    # The provider span. It was ``responses_create_ms`` <- ``profile_provider_responses_create_ms``,
    # which nothing writes since the Codex phase stamps moved onto the plugin's
    # hooks (plugin-fit §4 Q4 dropped ``client_resolve`` and the create/consume
    # split), so that key was permanently absent. What IS written is the
    # ``llm_execution`` middleware's span (``conversation_observability.
    # time_provider_dispatch``): request out to provider return, stream
    # consumption included on a streaming attempt. That is a different quantity
    # from the old create call, so it rides under its own name rather than the
    # old one. One span per physical attempt; a retried turn keeps the last.
    ("provider_dispatch_ms", "profile_conversation_provider_dispatch_ms"),
    ("stream_consume_ms", "profile_provider_stream_consume_ms"),
    # Stage 6 item 1, from the runner's own namespace rather than the marks:
    # the credential resolve inside ``write_ahead → agent_ready``. It bills 0
    # when its memo hits and 566–1,221 ms when the memo's write-time TTL has
    # expired under a turn (plan §0.5) — the site Stage 10 refreshes off the
    # turn. Written by the runner WITHOUT the ``profile_`` prefix, so unlike
    # its three neighbours above the wire name and the source name coincide.
    ("runtime_resolve_ms", "runtime_resolve_ms"),
    # The FIRST-TURN split (2026-10-01, launcher FIRST_CHAT_STARTUP_OWNER_REPORT
    # "Phase attribution"): a first send costs 7-9 s over a warm one and the
    # block could not say where. ``write_ahead -> agent_ready`` holds three
    # runner spans, and these are the two the block lacked: the MCP admission
    # and the agent construction, which is ABSENT on a warm turn that reused its
    # resident actor -- the block's absent-never-zero rule is what makes that
    # absence the cold/warm tell. Context assembly (``turn_context_ms``) and the
    # provider's first byte (``provider_first_byte_ms``) were already here; with
    # these, the three read apart. Same-named in the runner's namespace, like
    # the line above. (The cold-server COUNT is not copied: the durable record
    # does not keep it, and this block is a copy of the record.)
    ("mcp_admission_ms", "mcp_admission_ms"),
    ("agent_construct_ms", "agent_construct_ms"),
)

#: The runner's cold/warm receipt, copied as the BOOLEAN it means rather than
#: the ``1``/``0`` it is written as. It is the one key here that is not a
#: duration, and it is what makes the durations comparable across turns.
_TIMING_REUSED_KEY = "resident_actor_reused"

#: Every key the block may carry: RO-7's original seven — what hermes did, when
#: the request left, when the first byte came back, what the provider spent, and
#: the two facts that explain an outlier — then chat-turn-prep Stage 6's six,
#: then the first-turn split's two (MCP admission, agent construction;
#: 2026-10-01), appended the same way.
#:
#: The six are APPENDED rather than interleaved chronologically, and that is the
#: whole of the "additive in the strict sense" rule taken literally: no existing
#: key moves, in name OR in position, so a consumer written against the block as
#: it shipped reads the payload exactly as it did before. Nothing reads this
#: block positionally — the launcher's ``AgentConsoleTurnTiming`` reads it by
#: key name — so the cost of the literal reading is only that a person scanning
#: the tuple finds the pre-admit half below the post-admit half. The six are in
#: their own chronological order among themselves.
TURN_TIMING_ORDER: tuple[str, ...] = (
    "turn_context_ms",
    "request_assembled_ms",
    "provider_first_byte_ms",
    "provider_dispatch_ms",
    "stream_consume_ms",
    "builds_overlapped",
    _TIMING_REUSED_KEY,
    "context_built_ms",
    "observability_built_ms",
    "write_ahead_ms",
    "agent_ready_ms",
    "visibility_bundle_builds",
    "runtime_resolve_ms",
    "mcp_admission_ms",
    "agent_construct_ms",
    # h-chatperf (2026-10-03), appended under the same rule: the provider
    # span's stamps, in the order a turn passes them.
    "conversation_started_ms",
    "turn_context_built_ms",
    "preflight_done_ms",
    "request_built_ms",
    "client_built_ms",
    "tls_done_ms",
    "request_sent_ms",
    "response_headers_ms",
    "provider_returned_ms",
    _ANCHORED_AT_KEY,
)


def turn_timing_block(
    *, phases: Any, profile_timing: Any
) -> dict[str, Any] | None:
    """The ``timing`` block for one turn, or ``None`` when nothing is known.

    Copies — never derives. Every value here was measured by the instrument
    that owns it and is already on the durable record; this function's whole
    job is to project :data:`TURN_TIMING_ORDER`'s numbers onto the turn's
    terminal payload under names a person can read.

    **The honesty contract is the record's own, unchanged.** A phase the turn
    never reached has NO key — not ``0``, not ``null``. A turn that died before
    the provider carries no ``provider_first_byte_ms``, and a consumer that
    cannot tell that from a zero would report the fastest turn of the day.
    Non-integers, booleans in a duration slot, negatives and absurd magnitudes
    are DROPPED rather than coerced, exactly as :func:`safe_turn_phases` drops
    them: this block is read straight off a wire frame, so it is sanitized on
    the way out and not merely on the way in.
    """

    marks = phases if isinstance(phases, dict) else {}
    timing = profile_timing if isinstance(profile_timing, dict) else {}
    collected: dict[str, Any] = {}
    anchored_at = safe_handler_anchor(marks.get(_ANCHORED_AT_KEY))
    if anchored_at is not None:
        collected[_ANCHORED_AT_KEY] = anchored_at
    for wire_key, source_key in _TIMING_FROM_PHASES:
        value = _timing_int(
            marks.get(source_key),
            ceiling=_MAX_COUNT if wire_key in _TIMING_COUNT_KEYS else _MAX_ELAPSED_MS,
        )
        if value is not None:
            collected[wire_key] = value
    for wire_key, source_key in _TIMING_FROM_PROFILE:
        value = _timing_int(
            timing.get(source_key),
            ceiling=_MAX_COUNT if wire_key in _TIMING_COUNT_KEYS else _MAX_ELAPSED_MS,
        )
        if value is not None:
            collected[wire_key] = value
    reused = timing.get(_TIMING_REUSED_KEY)
    if isinstance(reused, bool):
        collected[_TIMING_REUSED_KEY] = reused
    elif isinstance(reused, int):
        collected[_TIMING_REUSED_KEY] = bool(reused)
    block = {key: collected[key] for key in TURN_TIMING_ORDER if key in collected}
    return block or None


def _timing_int(raw: Any, *, ceiling: int) -> int | None:
    """One non-negative integer under ``ceiling``, or ``None`` — never a zero
    invented for an absence. ``bool`` is an ``int`` subclass, and a ``True``
    that landed in a millisecond slot is corruption, not a one-ms phase."""

    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    coerced = int(raw)
    if coerced < 0 or coerced > ceiling:
        return None
    return coerced
