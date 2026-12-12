"""The turn's own timing split on the wire: the ``timing`` block a chat turn's terminal payload carries (RO-7).

Holds :data:`TURN_TIMING_KEY`, :data:`TURN_TIMING_ORDER`, the wire-key tables it copies from the ``phases`` block and
the runner's ``profile_timing``, and :func:`turn_timing_block`, which projects them under the record's own honesty
contract: copies, never derives, and drops what it cannot read.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import (
    _ANCHORED_AT_KEY,
    _MAX_COUNT,
    _MAX_ELAPSED_MS,
    safe_handler_anchor,
)

__layer__ = "models"

__all__ = ["TURN_TIMING_KEY", "TURN_TIMING_ORDER", "turn_timing_block"]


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
