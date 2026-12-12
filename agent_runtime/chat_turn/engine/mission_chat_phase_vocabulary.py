"""The ``phases`` block's closed vocabulary: its keys, their bounds and the read-side sanitizer.

Holds the record key and schema version (:data:`TURN_PHASES_KEY`, :data:`TURN_RECORD_SCHEMA_VERSION`), the marks,
flags, labels and counters in reading order (:data:`PHASE_ORDER` and its siblings, ``_BLOCK_ORDER`` and the
``_KNOWN_*`` sets), the read ceilings, and :func:`safe_turn_phases` / :func:`safe_handler_anchor`, which drop what
they cannot read and never invent a value. The writer is ``mission_chat_phases.TurnPhaseMarks``; the turn store
reads through this module alone.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

__layer__ = "models"

__all__ = [
    "PHASE_COUNTERS",
    "PHASE_FLAGS",
    "PHASE_LABELS",
    "PHASE_ORDER",
    "TURN_PHASES_KEY",
    "TURN_RECORD_SCHEMA_VERSION",
    "_ANCHORED_AT_KEY",
    "_BLOCK_ORDER",
    "_KNOWN_COUNTERS",
    "_KNOWN_FLAGS",
    "_KNOWN_LABELS",
    "_KNOWN_MARKS",
    "_MAX_COUNT",
    "_MAX_ELAPSED_MS",
    "safe_handler_anchor",
    "safe_turn_phases",
]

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

