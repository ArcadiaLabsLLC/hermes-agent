"""The synthetic rows a transcript carries for a turn that ended without a reply, and their order.

Separate because the markers are projected from the turn journal, not from
SessionDB rows, and ordered into the transcript afterwards.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn import (
    ACCOUNTING_KEY as RUN_BUDGET_ACCOUNTING_KEY,
    LOCAL_MODEL_NOT_READY_REASON,
    TURN_COUNTS_KEY,
    TURN_ENDED_AT_KEY,
    TURN_OUTCOME_KEY,
    TURN_VISIBILITY_KEY,
    INFLIGHT_TURN_STATES,
    classify_persisted_turn_row,
    mission_chat_turn_records,
    refusal_never_left_hermes,
    TURN_STATE_INTERRUPTED,
    turn_facts,
    turn_outcome_block,
)
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    PERSONA_TURN_SILENT_KIND,
    SILENT_TURN_MARKER_TEXTS,
    STOPPED_TURN_MARKER_TEXT,
    TERMINAL_TURN_MARKERS,
    MessageRole,
    canonical_persona_chat_turn_id,
)
from agent_runtime.chats.sessions.transcript_order import TURN_SEQ_TERMINAL, order_transcript_rows
from agent_runtime.install_roots import runs_here
from agent_runtime.providers import API_KEY_CONTROL_CHARACTER, CHOSEN_CREDENTIAL_UNUSABLE, MODEL_UNSET_REASON
from agent_runtime.vocabulary import iso_timestamp, safe_assignment_text, safe_assignment_token

__layer__ = "stores"
__all__ = [
    "dead_turns_read_as_interrupted",
    "_carry_run_budget",
    "_carry_turn_activity",
    "_carry_turn_outcome",
    "_ordered_message_rows",
    "_silent_turn_marker_row",
    "_terminal_turn_marker_rows",
]


def _is_local_llama_provider(provider: Any) -> bool:
    """``provider`` is the local llama provider's id. The phone wheel ships no
    ``local_llama_adapter`` (it cannot produce that refusal), so it answers False without the import."""

    if not runs_here("agent_runtime.providers.local_llama"):
        return False
    from agent_runtime.providers import LOCAL_LLAMA_PROVIDER_ID as PROVIDER_ID

    return provider == PROVIDER_ID


#: RT-NO-MODEL-CHAT-SENDS-AND-404S: the refusal hermes records when no model is chosen.
MODEL_UNSET_MARKER_TEXT = (
    "This request never left Hermes because no model is chosen for this chat. "
    "Choose a model, then send a new message."
)
#: The marker line under a message refused because the picked local model's llama server is
#: off or its model is not loaded — it names the fix, not "review this profile's provider setup".
LLAMA_OFF_MARKER_TEXT = (
    "This request never left Hermes because local llama is off or the model is not loaded. "
    "Turn llama on and load the model, then send a new message."
)
#: A harness-authored (status 0) refusal with no named cause: provider unavailable or a runtime
#: dependency missing (RT-DEPENDENCY-REFUSAL-RESEND-REPLAYS-REFUSED).
PROVIDER_UNAVAILABLE_MARKER_TEXT = (
    "This request never left Hermes because the model provider was unavailable. "
    "Review this profile's provider setup, then send a new message."
)
#: A never-left-hermes refusal's marker words by the ``failure_reason`` hermes named, so a reload
#: does not say "the provider was unavailable": a picked local model with llama off or unloaded
#: (RT-LLAMA-OFF-MARKER-NAMES-LLAMA; only for the local llama provider), a saved key with a hidden
#: character (RT-FU-AN-API-KEY-WITH-A-HIDDEN-CONTROL-CHARACTER-IS-REFUSED-WHEN-IT-IS-SAVED) and a
#: used-up chosen sign-in while a saved key is never spent (review w1118a.69, D1).
_NEVER_LEFT_MARKER_TEXT = {
    LOCAL_MODEL_NOT_READY_REASON: LLAMA_OFF_MARKER_TEXT,
    API_KEY_CONTROL_CHARACTER: ("This request never left Hermes because the saved API key has a hidden "
                                "character in it. Save the key again, then send a new message."),
    CHOSEN_CREDENTIAL_UNUSABLE: ("This request never left Hermes because the provider's chosen sign-in "
                                 "cannot be used right now; a saved API key is not used unless you switch "
                                 "to it. Switch credentials or wait, then send a new message."),
}


def _refusal_marker_text(refusal: dict[str, Any]) -> str | None:
    """The marker words a ``provider_refused`` turn's refusal block names, or None (keep the default)."""

    if refusal.get("reason") == MODEL_UNSET_REASON:
        return MODEL_UNSET_MARKER_TEXT
    if not refusal_never_left_hermes(refusal):
        return None
    failure = refusal.get("failure_reason")
    if failure == LOCAL_MODEL_NOT_READY_REASON and not _is_local_llama_provider(refusal.get("provider")):
        failure = None
    return _NEVER_LEFT_MARKER_TEXT.get(failure, PROVIDER_UNAVAILABLE_MARKER_TEXT)


def _carry_run_budget(row: dict[str, Any], record: dict[str, Any] | None) -> None:
    """Ride the turn record's accounting block onto a projected row, or nothing.

    Absence-preserving in both directions: a record with no block (an older
    turn, or one that declared no budget) leaves the row untouched, so a reader
    can still tell "nothing bounded this turn" from "nobody accounted it". The
    block is copied verbatim — the store already bounded it through the one
    ``run_budget.safe_accounting_block`` reader.
    """

    block = (record or {}).get(RUN_BUDGET_ACCOUNTING_KEY)
    if isinstance(block, dict) and block:
        row[RUN_BUDGET_ACCOUNTING_KEY] = block


def _carry_turn_outcome(row: dict[str, Any], record: dict[str, Any] | None) -> None:
    """Ride the turn record's ``turn_outcome`` block (what the turn left behind) onto
    its row, or nothing — copied, never derived; an older record leaves the row untouched."""

    block = turn_outcome_block(record)
    if block is not None:
        row[TURN_OUTCOME_KEY] = block


def _carry_turn_activity(row: dict[str, Any], record: dict[str, Any] | None) -> None:
    """The turn record's counts and span onto its row, copied: ``turn_counts`` (``tools``, ``commands``,
    ``failures``, ``timeouts``), ``turn_started_at`` and ``turn_ended_at`` (null while the turn runs).
    A row with no record gains nothing."""

    if not record:
        return
    # MUTATION: return here and test_turn_record_counts_and_span's history row loses its counts.
    row["turn_counts"] = dict(record.get(TURN_COUNTS_KEY) or {})
    row["turn_started_at"] = record.get("started_at")
    row["turn_ended_at"] = record.get(TURN_ENDED_AT_KEY)


def _silent_turn_marker_row(
    *,
    session_id: str,
    index: int,
    raw: dict[str, Any],
    role: str,
    raw_content: Any,
    client_message_id: str | None,
    turn_id: str | None,
) -> dict[str, Any] | None:
    """The typed marker for an agent row that ended a turn saying nothing.

    Returns ``None`` for every row that is not exactly that — an operator row,
    a tool-call round, a row with content the curator merely found
    unpresentable. The classification itself is not made here: this reads
    ``turn_visibility.classify_persisted_turn_row`` and renders its verdict, so
    the projection cannot form a second opinion about what silence is.

    The row takes the identity of the assistant row it stands in for, including
    its ``turn_seq``: a turn has a reply or a marker, never both, and this
    marker IS that turn's terminal row.
    """

    if role != MessageRole.AGENT:
        return None
    visibility = classify_persisted_turn_row(
        content=raw_content,
        finish_reason=raw.get("finish_reason"),
        tool_calls=raw.get("tool_calls"),
    )
    if visibility is None or not visibility.is_silent:
        return None
    marker_row: dict[str, Any] = {
        "id": safe_assignment_text(raw.get("id"), limit=120) or f"{session_id}:{index}",
        # Not the agent speaking — the projection reporting that it did not.
        # Same role/kind shape as the terminal markers, which the Launcher
        # already renders as system-level turn status rather than as a message.
        "role": "system",
        "kind": PERSONA_TURN_SILENT_KIND,
        "text": SILENT_TURN_MARKER_TEXTS[visibility.reason],
        "timestamp": iso_timestamp(
            raw.get("created_at")
            or raw.get("timestamp")
            or raw.get("time")
            or raw.get("updated_at")
        ),
        # The body is this module's own prose about an EMPTY row. No transcript
        # content passed through it, so there is nothing a redactor could have
        # caught and nothing to claim it verified.
        "redaction_status": "safe",
        # The typed verdict rides along so a consumer can key on the cause
        # (truncated / filtered / empty) instead of matching the prose above —
        # the same discipline as every other typed kind in this projection.
        TURN_VISIBILITY_KEY: visibility.as_dict(),
    }
    if client_message_id:
        marker_row["client_message_id"] = client_message_id
        marker_row["turn_seq"] = TURN_SEQ_TERMINAL
    if turn_id:
        marker_row["turn_id"] = turn_id
    return marker_row


def _retried_as_by_origin(records: list[dict[str, Any]]) -> dict[str, str]:
    """``origin client_message_id -> the newest retry naming it`` (D2.04).

    ``retry_of`` is stored once, on the retry's own record; the origin is a
    terminal record and is never written again, so its ``retried_as`` is this
    lookup. Newest by ``updated_at``; a retry of a retry chains naturally, each
    marker naming its own successor.
    """

    newest: dict[str, tuple[str, str]] = {}
    for record in records:
        origin = safe_assignment_text(record.get("retry_of"), limit=240)
        retry = safe_assignment_text(record.get("client_message_id"), limit=240)
        if not origin or not retry:
            continue
        stamp = str(record.get("updated_at") or "")
        if origin not in newest or stamp >= newest[origin][0]:
            newest[origin] = (stamp, retry)
    return {origin: retry for origin, (_stamp, retry) in newest.items()}


def dead_turns_read_as_interrupted(session_id: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``records`` (a chat's journal read) with each in-flight one read as ``interrupted`` when no turn holds
    the chat's root lease.

    A native turn holds the OS-backed root lease for its whole run and the kernel frees it when the process
    dies, so an in-flight record whose lease is free can no longer settle itself: after a restart the chat
    reads it as interrupted (the history's typed ``turn_interrupted`` marker), never as a turn that runs
    forever. Nothing is written here: the record is flipped at the chat's next turn
    (``chat_turn_commit.stream.interrupt_dead_turns``;
    RT-SM-AN-ORPHANED-TURN-IS-READ-AS-INTERRUPTED-NOT-REPAIRED-BY-A-BOOT-SWEEP). The lease is probed only
    when a record is in flight, and a probe that fails reads as busy (nothing changes). A reader inside the
    live turn sees the lease held (the lock is per open file), so a live turn's records never change.
    """

    def in_flight(record: dict[str, Any]) -> bool:
        return str((record or {}).get("state") or "") in INFLIGHT_TURN_STATES

    if not any(in_flight(record) for record in records):
        return records
    try:
        from agent_runtime.chats.sessions.persona_chat_continuity.lease import chat_root_is_busy

        # MUTATION: answer True here and test_persona_chat_continuity's "a dead turn reads as interrupted"
        # and test_queued_message_after_restart_is_its_own_turn's first-hydrate case redden.
        if chat_root_is_busy(session_id, probe_owner="journal-read"):
            return records
    except Exception:
        return records
    return [{**record, "state": TURN_STATE_INTERRUPTED} if in_flight(record) else record for record in records]


def _terminal_turn_marker_rows(
    *,
    session_id: str,
    assistant_client_message_ids: set[str],
    records: list[dict[str, Any]] | None = None,
    operator_client_message_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Synthesize the typed marker row for every terminally-settled, reply-less turn.

    Driven by ``TERMINAL_TURN_MARKERS`` — one table, one row shape, one code
    path per terminal state. This used to test ``state != "interrupted"``, which
    made ``budget_exhausted`` (the wall-budget terminal state, 2026-07-26) a
    turn that ended and never said so: no marker, so
    ``operator_channels._settle_terminal_tool_calls`` never fired and a
    ``tool_started`` row with no finish spun in the cockpit forever.

    ``settled_state`` rides along so downstream projections carry the REASON the
    turn is over without re-deriving it from the marker kind or the prose.

    ``records`` lets the caller hand in the journal read it already did; left
    None (direct callers, tests) this reads the journal itself. The marker row
    is the ONLY row a reply-less budget-exhausted turn gets, so the accounting
    block has to ride here too — otherwise the exact turns whose bound is worth
    reading are the ones that carry no bound.
    """

    rows: list[dict[str, Any]] = []
    if records is None:
        records = mission_chat_turn_records(session_id=session_id)
    records = dead_turns_read_as_interrupted(session_id, records)
    retried_as = _retried_as_by_origin(records)
    for record in records:
        state = safe_assignment_token(record.get("state"))
        marker = TERMINAL_TURN_MARKERS.get(state or "")
        if marker is None:
            continue
        client_message_id = safe_assignment_text(record.get("client_message_id"), limit=240)
        if not client_message_id or client_message_id in assistant_client_message_ids:
            continue
        turn_id = safe_assignment_token(record.get("turn_id")) or safe_assignment_token(client_message_id)
        if not turn_id:
            continue
        marker_row: dict[str, Any] = {
            "id": f"{session_id}:{marker.id_slug}:{client_message_id}",
            "role": "system",
            # Typed marker: downstream projections (operator conversation,
            # Mission Control tiles) key on this instead of matching text.
            "kind": marker.kind,
            "text": marker.text,
            "timestamp": iso_timestamp(record.get("updated_at")),
            "redaction_status": "safe",
            "client_message_id": client_message_id,
            "turn_id": turn_id,
            # The canonical turn-store state, not a second vocabulary.
            "settled_state": state,
            "operator_message_present": client_message_id in (operator_client_message_ids or set()),
            # C8 ordering key: the terminal marker IS the turn's terminal
            # row (a turn has a reply or a marker, never both).
            "turn_seq": TURN_SEQ_TERMINAL,
        }
        # Keep terminal evidence for tool settlement; dismissal hides the card,
        # not the interrupted outcome or its unfinished tool calls.
        if record.get("resolution"):
            marker_row["resolution"] = record["resolution"]
        if state == TURN_STATE_INTERRUPTED:
            # What the cut-off turn got to: model call, stop, last tool started (``turn_facts``).
            marker_row.update(turn_facts(record))
        if record.get("stopped") is True:
            # Stopped on purpose, not cut off by a crash (RT-STOPPED-TURN-SETTLES-AS-A-REPLY).
            marker_row["stopped"] = True
            marker_row["text"] = STOPPED_TURN_MARKER_TEXT
        refusal = record.get("provider_refusal") if state == "provider_refused" else None
        if isinstance(refusal, dict):
            marker_row["provider_refusal"] = dict(refusal)
            marker_row["text"] = _refusal_marker_text(refusal) or marker_row["text"]
        if client_message_id in retried_as:
            marker_row["retried_as"] = retried_as[client_message_id]
        _carry_run_budget(marker_row, record)
        _carry_turn_outcome(marker_row, record)
        _carry_turn_activity(marker_row, record)
        rows.append(marker_row)
    return rows


def _ordered_message_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # C8: ONE ordering authority. Rows carrying the turn key (anchor =
    # canonical turn_id, position = turn_seq) sort by that key inside their
    # turn — the operator row first, elements by emitter seq, the terminal
    # reply/interrupt last — regardless of clock skew between SessionDB stamps
    # and turn-store settle times (the F17 reorder seam). Rows that predate the
    # key keep the pre-C8 fallback: timestamp order with the original index as
    # tie-breaker, a row without a parseable timestamp inheriting the preceding
    # row's so it holds its transcript position instead of front-loading.
    fallback: list[tuple[str, int]] = []
    last_timestamp = ""
    for index, row in enumerate(rows):
        timestamp = str(row.get("timestamp") or "") or last_timestamp
        last_timestamp = timestamp
        fallback.append((timestamp, index))
    return order_transcript_rows(
        rows,
        # Token-normalized so the anchor is byte-equal to the `turn_id` the
        # emitter/turn store mint from the same client_message_id.
        anchor=lambda row: (
            safe_assignment_token(row.get("turn_id"))
            or canonical_persona_chat_turn_id(row.get("client_message_id"))
        ),
        turn_seq=lambda row: row.get("turn_seq")
        if isinstance(row.get("turn_seq"), int)
        else None,
        fallback_key=lambda _row, index: fallback[index],
    )
