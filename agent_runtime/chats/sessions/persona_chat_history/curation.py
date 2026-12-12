"""A session's persisted rows curated into the operator transcript, with its revision and cursor.

Separate because it is the transcript's one policy: which row renders, as
which role, in which order, and what the redaction verdict is. The per-role
steps are ``ROLE_CURATORS`` (one curator per transcript role); the steps every
row shares, and the accumulators across rows, are :class:`CurationState`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Protocol

from agent_runtime.vocabulary import iso_timestamp
from agent_runtime.chat_turn import CHECKPOINT_TRIGGER_TIMER, CHECKPOINT_TRIGGER_TOOL_GATE
from agent_runtime.chat_turn import mission_chat_turn_records, session_turn_elements
from agent_runtime.chat_turn import STEER_OF_FIELD, safe_steer_of
from agent_runtime.chat_turn import TERMINAL_TURN_STATES
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.running_work import parse_harness_delivery_marker, parse_lens_episode_marker, parse_relay_sender_marker
from agent_runtime.running_work import delivery_reader_parts
from agent_runtime.chats.sessions.persona_chat_history.operator_envelopes import strip_operator_envelopes
from agent_runtime.chats.sessions.transcript_order import TURN_SEQ_OPERATOR, TURN_SEQ_TERMINAL
from agent_runtime.chat_turn import persisted_row_is_reply, printable_reply_text
from agent_runtime.chats.sessions.persona_chat_history.markers import (
    _carry_run_budget,
    _carry_turn_outcome,
    _ordered_message_rows,
    _silent_turn_marker_row,
    _terminal_turn_marker_rows,
)
from agent_runtime.chats.sessions.persona_chat_history.text import (
    _curate_chat_message_text,
    _safe_display_body_text,
)
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    FAILED_TURN_SURFACE_FIELDS,
    PERSONA_FAILED_TURN_KIND,
    CHAT_READ_FAILED,
    MessageRole,
    CHAT_READ_UNAVAILABLE,
    CHAT_REDACTION_UNKNOWN,
    PERSONA_CHAT_MESSAGE_TEXT_LIMIT,
    PERSONA_HARNESS_DELIVERY_KIND,
    PERSONA_LENS_EPISODE_KIND,
    PERSONA_PRE_TRACE_ACK_FINISH_REASON,
    PERSONA_PRE_TRACE_ACK_KIND,
    PERSONA_RELAYED_MESSAGE_KIND,
    PERSONA_RUNTIME_NOTICE_KIND,
    RUNTIME_NOTICE_CODES,
    RUNTIME_NOTICE_ITERATION_LIMIT,
    RUNTIME_NOTICE_TOOL_AVAILABILITY,
    RUNTIME_NOTICE_WALL_CHECKPOINT,
    canonical_persona_chat_turn_id,
    logical_persona_chat_client_message_id,
)

__layer__ = "stores"
__all__ = [
    "ROLE_CURATORS",
    "CurationState",
    "RoleCurator",
    "RowContext",
    "_decode_history_cursor",
    "_encode_history_cursor",
    "_history_revision",
    "_safe_curated_messages",
    "stored_row_id",
]


def _safe_curated_messages(
    session_db: Any | None,
    *,
    session_id: str,
    preview: bool = True,
) -> tuple[list[dict[str, Any]], str, dict[str, Any] | None]:
    """Return every redaction-safe operator-facing row for one logical chat.

    Snapshot callers continue to take a bounded tail through
    :func:`_safe_recent_messages`; the on-demand authority pages this complete
    ordered list with opaque cursors.

    Third element: ``None`` when the transcript was READ, otherwise a typed
    ``{"error_kind", "detail"}`` block naming why it was not. It is the only
    thing separating "this chat is empty" from "this chat could not be opened" —
    both used to arrive as ``[], "safe"``. Reachable against a live SQLite file
    under a running serve: lock contention, corruption, schema drift.
    """

    if session_db is None:
        return (
            [],
            CHAT_REDACTION_UNKNOWN,
            {
                "error_kind": CHAT_READ_UNAVAILABLE,
                "detail": "no SessionDB is bound for this runtime, so this chat's transcript was never read",
            },
        )
    try:
        raw_messages = _read_raw_messages(session_db, session_id)
        try:
            memo_key = _curation_memo_key(session_db, session_id, raw_messages, preview=preview)
        except Exception:  # a key that cannot be read is no memo, never a failed transcript read
            memo_key = None
        if memo_key is not None and (hit := _CURATION_MEMO.get(session_id, memo_key)) is not None:
            return hit
        state = CurationState.for_session(session_id, session_db=session_db, raw_messages=raw_messages)
    except Exception as exc:
        return (
            [],
            CHAT_REDACTION_UNKNOWN,
            {
                "error_kind": CHAT_READ_FAILED,
                "detail": safe_assignment_text(
                    f"{type(exc).__name__}: {exc}", limit=240
                )
                or type(exc).__name__,
            },
        )
    state.preview = preview
    # Curate the agent's raw working transcript into an operator-facing one.
    # The bound session is the agent's internal session, so its raw rows are
    # verbose tick-context prompts (role=user) and serialized decision dicts
    # (role=assistant) plus tool/system noise. We surface only clean operator
    # turns and decision summaries; scaffolding/tool/system rows are dropped —
    # a role with no curator in ``ROLE_CURATORS`` is skipped by the table.
    for index, raw in enumerate(raw_messages or []):
        if not isinstance(raw, dict):
            continue
        raw = _typed_iteration_limit_nudge(raw, state.turn_records_by_message)
        role = MessageRole.from_wire(raw.get("role"))
        curator = ROLE_CURATORS.get(role) if role is not None else None
        if curator is not None:
            state.curate(index, raw, curator)
    # Third element ``None``: the transcript WAS read, so "safe" here is an
    # observation about content that actually passed through the redactor.
    result = (state.finish(), "redacted" if state.redacted else "safe", None)
    if memo_key is not None:
        _CURATION_MEMO.put(session_id, memo_key, result)
    return result


# ── the per-chat curation memo (RT-FU-THE-AGENT-LIST-REBUILD-RE-READS-EVERY-CHAT-WORD-BY-WORD-EACH-TIME) ──
#
# Every roster build curates every stored row of every listed chat, though the frame keeps
# recency pointers and a 40-row tail: an unchanged chat paid the whole curation again on each
# build. The memo keeps one chat's curated answer under a digest of EVERYTHING the curation
# reads, so a chat whose rows, journal or settings moved by one byte is curated afresh:
#
# * the stored rows exactly as ``_read_raw_messages`` returned them (read on every call — the
#   key is never a counter or a timestamp that could miss an in-place rewrite);
# * the turn journal's file bytes for the chat AND for every ``history_source_session`` it
#   inherits records from, which hold each turn's state and its live ``elements`` (a turn in
#   flight rewrites its journal file as it streams, so a mid-turn change moves the key);
# * the native tip and the archived message ids ``history_turn_records`` filters by;
# * ``preview``, the redaction mode and the local-llama gate ``markers._is_local_llama_provider`` asks.
#
# A hit hands back a deep copy, so no reader can edit the memo through its answer.

#: Chats kept; above it the least recently used chat is dropped (the roster lists 50).
_CURATION_MEMO_CHATS = 256


class _CurationMemo:
    def __init__(self, capacity: int) -> None:
        import threading
        from collections import OrderedDict

        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, bool], tuple[bytes, Any]] = OrderedDict()
        self._capacity = capacity

    def get(self, session_id: str, key: tuple[bytes, bool]) -> Any:
        import copy

        with self._lock:
            entry = self._entries.get((session_id, key[1]))
            if entry is None or entry[0] != key[0]:
                return None
            self._entries.move_to_end((session_id, key[1]))
            value = entry[1]
        return copy.deepcopy(value)

    def put(self, session_id: str, key: tuple[bytes, bool], value: Any) -> None:
        import copy

        stored = copy.deepcopy(value)
        with self._lock:
            self._entries[(session_id, key[1])] = (key[0], stored)
            self._entries.move_to_end((session_id, key[1]))
            while len(self._entries) > self._capacity:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_CURATION_MEMO = _CurationMemo(_CURATION_MEMO_CHATS)


def _curation_memo_key(session_db: Any, session_id: str, raw_messages: Any, *, preview: bool) -> tuple[bytes, bool] | None:
    """``(digest, preview)`` over everything :func:`_safe_curated_messages` reads, or ``None`` (no memo)."""

    from agent_runtime.chat_turn import session_journal_bytes
    from agent_runtime.store import redaction_observe_enabled
    from agent_runtime.chats.sessions.persona_chat_history.history_evidence import history_source_sessions
    from agent_runtime.install_roots import runs_here

    session_key = safe_assignment_text(session_id, limit=240)
    if not session_key or not isinstance(raw_messages, list):
        return None
    digest = hashlib.blake2b(digest_size=32)

    def feed(label: str, value: Any) -> None:
        data = value if isinstance(value, bytes) else repr(value).encode("utf-8", "surrogatepass")
        digest.update(label.encode() + len(data).to_bytes(8, "little") + data)

    # MUTATION: drop this feed and test_a_chats_new_row_shows_through_the_curation_memo reddens.
    feed("rows", raw_messages)
    feed("preview", bool(preview))
    feed("redaction", redaction_observe_enabled())
    feed("llama", runs_here("agent_runtime.providers.local_llama"))
    sources: list[str] = []
    from agent_runtime.chats.history import history_controls
    if history_controls.is_store(session_db) and callable(getattr(session_db, "get_session", None)):
        tip = history_controls.resume_tip(session_db, session_id)
        feed("tip", tip)
        feed("archived", sorted(str(value) for value in history_controls.archived_history_message_ids(session_db, tip)))
        sources = history_source_sessions(session_db, session_id)
    for source in [session_key, *sources]:
        # MUTATION: drop this feed and test_a_turns_new_element_shows_through_the_curation_memo_mid_turn reddens.
        feed("journal:" + str(source), session_journal_bytes(safe_assignment_text(source, limit=240) or ""))
    return digest.digest(), bool(preview)


#: How the tool-iteration limit's summary request reads in the transcript: a harness notice, not
#: the operator's own message (RT-ITERATION-LIMIT-NUDGE-STORED-AS-USER).
_ITERATION_LIMIT_NOTICE = MappingProxyType({
    "display_text": "Tool-iteration limit reached", "notification_category": "diagnostic", "steering": True,
    "notice_code": RUNTIME_NOTICE_ITERATION_LIMIT,
})

#: A runtime notice stored before ``notice_code`` existed carries only its title; this reads the code
#: off it, so a stored chat answers the same as a new one (RT-RUNTIME-NOTICE-CODE-ON-ROW). Frozen: a
#: new notice carries its code from birth and never joins this table.
_LEGACY_NOTICE_CODES = MappingProxyType({
    "Time budget checkpoint": RUNTIME_NOTICE_WALL_CHECKPOINT,
    "Tool availability update": RUNTIME_NOTICE_TOOL_AVAILABILITY,
})


def _notice_code(metadata: Mapping[str, Any], title: str) -> str:
    """The row's ``notice_code``: its stored code when it names a known notice, else (an older row)
    the code its stored title reads as, else none."""

    code = safe_assignment_token(metadata.get("notice_code")) or ""
    return code if code in RUNTIME_NOTICE_CODES else _LEGACY_NOTICE_CODES.get(title, "")


#: The journal's ``budget_trigger`` values that say the turn's wall-budget CHECKPOINT engaged — and with
#: it ``turn_budget.drain_iteration_budget``, which is what makes upstream ask for the iteration-limit
#: summary (``settle._budget_metadata``; ``wall_budget_checkpoint`` is its fallback spelling).
_CHECKPOINT_TRIGGERS = frozenset({CHECKPOINT_TRIGGER_TIMER, CHECKPOINT_TRIGGER_TOOL_GATE, "wall_budget_checkpoint"})


def _typed_iteration_limit_nudge(
    raw: dict[str, Any], turn_records_by_message: Mapping[str, Mapping[str, Any]] = MappingProxyType({}),
) -> dict[str, Any]:
    """The iteration-limit nudge row, typed as a runtime notice; any other row unchanged.

    Upstream ``handle_max_iterations`` appends the nudge as a plain role-user row whose content is
    :data:`agent.context_compressor.MAX_ITERATIONS_SUMMARY_REQUEST` — the stable key the compaction
    recognizers read it by, too. Typing it here, on read, keeps the upstream file at its own bytes
    (FH-UPSTREAM-FOOTPRINT-UNLEDGERED-AUX-UNAVAILABLE); a row already typed is left alone.

    A turn whose wall-budget checkpoint engaged drained its iteration budget to stop new tool work,
    so the summary request is the checkpoint's mechanism, not a limit the turn hit: it is hidden, and
    the checkpoint's own notice is the turn's account (RT-CHECKPOINT-DRAIN-NUDGE-TYPED-AS-ITERATION-LIMIT).
    """

    if raw.get("display_kind") or raw.get("role") != "user":
        return raw
    from agent.context_compressor import MAX_ITERATIONS_SUMMARY_REQUEST

    if raw.get("content") != MAX_ITERATIONS_SUMMARY_REQUEST:
        return raw
    turn = logical_persona_chat_client_message_id(safe_assignment_text(raw.get("platform_message_id"), limit=240))
    record = turn_records_by_message.get(str(turn or "")) or {}
    # MUTATION: drop this arm and test_runtime_notice_transcript's checkpoint-drain row reddens.
    if record.get("budget_trigger") in _CHECKPOINT_TRIGGERS:
        return {**raw, "display_kind": "hidden"}
    return {**raw, "display_kind": PERSONA_RUNTIME_NOTICE_KIND, "display_metadata": dict(_ITERATION_LIMIT_NOTICE)}


def _read_raw_messages(session_db: Any, session_id: str) -> Any:
    """The chat's persisted rows across its native compression lineage (raises on a failed read)."""

    from agent_runtime.chats.sessions.chat_session_policy import is_canonical_session_persistence

    lineage_loader = getattr(session_db, "get_messages_as_conversation", None)
    from agent_runtime.upstream_doors import session_store

    try:
        native_tip = session_store(session_db).lineage.resolve_resume_target(session_id)
    except Exception:
        native_tip = session_id
    if is_canonical_session_persistence(session_db):
        # Display history includes archived compression rows and exact stored
        # bodies. Model replay deliberately omits/normalizes those records.
        return session_db.get_messages(native_tip, include_compacted=True, include_ancestors=True)
    return (
        lineage_loader(native_tip, include_ancestors=True)
        if callable(lineage_loader)
        else session_db.get_messages(session_id)
    )


@dataclass
class RowContext:
    """One persisted row on its way to the transcript: what every curator step reads."""

    index: int
    raw: dict[str, Any]
    role: MessageRole
    client_message_id: str | None
    logical_client_message_id: str | None
    turn_id: str | None


class RoleCurator(Protocol):
    """The role-specific steps of curating one row; the shared steps live on :class:`CurationState`."""

    role: MessageRole

    def before_curation(self, state: CurationState, ctx: RowContext) -> None: ...

    def strip_envelopes(self, raw_content: Any) -> tuple[Any, Any, Any]: ...

    def printable(self, curated: Any) -> Any: ...

    def on_visible(self, state: CurationState, ctx: RowContext) -> None: ...

    def annotate(self, row: dict[str, Any], ctx: RowContext) -> bool: ...

    def turn_seq(self, is_pre_trace_ack: bool) -> int | None: ...

    def after_row(self, state: CurationState, row: dict[str, Any], ctx: RowContext) -> None: ...


class _OperatorCurator:
    role = MessageRole.OPERATOR

    def before_curation(self, state: CurationState, ctx: RowContext) -> None:
        return None

    def strip_envelopes(self, raw_content: Any) -> tuple[Any, Any, Any]:
        return strip_operator_envelopes(raw_content)

    def printable(self, curated: Any) -> Any:
        return curated

    def on_visible(self, state: CurationState, ctx: RowContext) -> None:
        return None

    def annotate(self, row: dict[str, Any], ctx: RowContext) -> bool:
        # RELAY SENDER ATTRIBUTION: an incoming role="user" row persisted by the
        # agent_chat_send relay lane carries the sending agent's identity in
        # finish_reason (relay_from:<persona>:<instance>) — the same typed-marker
        # -in-finish_reason precedent as the pre_trace_ack rows. Surface it
        # as a typed kind + sender fields so the conversation projection can
        # attribute the message to the sending AGENT rather than the operator.
        # Operator/CLI sends (finish_reason=None) parse to None → skipped, so the
        # operator row is byte-identical to today.
        # HARNESS DELIVERY ATTRIBUTION: a dispatch delivery turn is forged into
        # the SENDER's own thread as a role="user" row, so at rest it is
        # indistinguishable from an operator message — the same defect the
        # relay marker below retires, one lane over. The two facts carried are
        # what the row settles and whether the operator was flagged; both come
        # from the marker because by the time this is read the dispatch has
        # already left every live projection.
        raw = ctx.raw
        delivery = parse_harness_delivery_marker(raw.get("finish_reason"))
        lens = None if delivery is not None else parse_lens_episode_marker(raw.get("finish_reason"))
        relay_sender = (
            None
            if delivery is not None or lens is not None
            else parse_relay_sender_marker(raw.get("finish_reason"))
        )
        if lens is not None:
            # LENS ATTRIBUTION: the opening row of an Episode's forged chat; the
            # watcher sent it (plan p10-agent §5.2 decision 3).
            row["kind"] = PERSONA_LENS_EPISODE_KIND
            row["lens_episode_id"] = lens.episode_id
        elif delivery is not None:
            row["kind"] = PERSONA_HARNESS_DELIVERY_KIND
            row["delivery_dispatch_id"] = delivery.dispatch_id
            row["delivery_notify_operator"] = delivery.notify_operator
            row["delivery_state"] = delivery.state
            row["delivery_target_session_id"] = delivery.target_session_id
            row["delivery_target_name"] = delivery.target_name
            # MC-DELIVERED-RESULT-SHOWS-MODEL-INSTRUCTIONS: the parts a person reads (the reply, the
            # question, the error), apart from the block's instructions to the asking model. Read
            # off the row's DISPLAY text, so a hidden row yields nothing.
            if row.get("redaction_status") == "safe" and (
                    reader := delivery_reader_parts(str(row.get("text") or ""))) is not None:
                row["delivery_reader"] = reader
        elif relay_sender is not None:
            row["kind"] = PERSONA_RELAYED_MESSAGE_KIND
            row["relay_sender_persona_id"] = relay_sender.persona_id
            row["relay_sender_instance_id"] = relay_sender.instance_id
        return False

    def turn_seq(self, is_pre_trace_ack: bool) -> int | None:
        # C8 ordering key: the operator message opens its turn.
        return TURN_SEQ_OPERATOR

    def after_row(self, state: CurationState, row: dict[str, Any], ctx: RowContext) -> None:
        metadata = ctx.raw.get("display_metadata") or {}
        if ctx.raw.get("display_kind") == "steer" or metadata.get("steering"):
            row["steered"] = ctx.raw.get("display_kind") == "steer"
            # A steer drained into the running turn is stored as its own row, under the id it was sent with:
            # it names that message as a late steer's turn names its steers (``steer_of``), so a reader links
            # every delivered steer by the one field (RT-FU-EVERY-STEER-HERMES-DELIVERS-NAMES-THE-MESSAGE-IT-STEERED).
            # MUTATION: drop this and test_every_steer_names_its_message's mid-turn case reddens.
            if row["steered"] and (own := safe_steer_of([ctx.client_message_id])) and not (
                    _STEERED_INPUT_ID.fullmatch(own[0])):
                row[STEER_OF_FIELD] = own
            if metadata.get("turn_id"):
                row["turn_id"] = safe_assignment_token(metadata["turn_id"])
            elif ctx.client_message_id and (steered_into := _STEERED_INPUT_ID.fullmatch(ctx.client_message_id)):
                # ``native_persistence`` ids an unaddressed steer row ``<turn>:input:<n>``: it is a row OF
                # that turn, never a turn of its own (RT-RUNTIME-NOTICE-OUTSIDE-ITS-TURN-POSITION).
                row["turn_id"] = safe_assignment_token(steered_into.group(1))
            if isinstance(metadata.get("turn_seq"), int):
                row["turn_seq"] = metadata["turn_seq"]
            elif not row["steered"]:
                row[_PLACE_BY_POSITION] = ctx.index
            if not row["steered"]:
                row["role"] = MessageRole.SYSTEM
                # MUTATION: always "system_message" and test_persona_chat_history_curation's
                # "a runtime notice is typed and titled" reddens.
                row["kind"] = (PERSONA_RUNTIME_NOTICE_KIND
                               if ctx.raw.get("display_kind") == PERSONA_RUNTIME_NOTICE_KIND else "system_message")
                title = safe_assignment_text(metadata.get("display_text"), limit=160)
                if title:
                    row["display_title"] = title
                category = safe_assignment_token(metadata.get("notification_category"))
                if category:
                    row["notification_category"] = category
                # MUTATION: drop this and test_runtime_notice_transcript's notice-code rows redden.
                if row["kind"] == PERSONA_RUNTIME_NOTICE_KIND and (code := _notice_code(metadata, title)):
                    row["notice_code"] = code
            return
        # D2.04: the turn this message re-ran, read off its own journal record.
        record = state.turn_records_by_message.get(str(ctx.logical_client_message_id or ""))
        settled_state = (record or {}).get("state")
        if settled_state in TERMINAL_TURN_STATES:
            row["settled_state"] = settled_state
        retry_of = safe_assignment_text((record or {}).get("retry_of"), limit=240)
        if retry_of:
            row["retry_of"] = retry_of
        input_mode = safe_assignment_text((record or {}).get("input_mode"), limit=16)
        if input_mode:
            row["input_mode"] = input_mode
        # The operator steers this turn delivers (a late steer's own turn), off its own journal record.
        if steer_of := safe_steer_of((record or {}).get(STEER_OF_FIELD)):
            row[STEER_OF_FIELD] = steer_of


class _AgentCurator:
    role = MessageRole.AGENT

    def before_curation(self, state: CurationState, ctx: RowContext) -> None:
        # Only the turn's REPLY row answers it. A tool step, or the half reply a stop or a
        # crash left behind (upstream marks it ``interrupted``), is not one: counting those
        # hid the terminal marker of every cut-off turn that had got as far as one tool call,
        # so a crashed or stopped turn reloaded as nothing (RT-CRASHED-TURN-WAITS-FOR-NEXT-SEND).
        if ctx.logical_client_message_id and persisted_row_is_reply(ctx.raw):
            state.assistant_client_message_ids.add(ctx.logical_client_message_id)

    def strip_envelopes(self, raw_content: Any) -> tuple[Any, Any, Any]:
        return raw_content, None, None

    def printable(self, curated: Any) -> Any:
        # Upstream's "(empty)" sentinel row is the model saying nothing, not a reply: it
        # reads as a silent turn (RT-EMPTY-MODEL-REPLY-SETTLES-AS-A-REPLY).
        return curated if isinstance(curated, str) and printable_reply_text(curated).strip() else ""

    def on_visible(self, state: CurationState, ctx: RowContext) -> None:
        if ctx.logical_client_message_id:
            # This turn SPOKE. Recorded before redaction can replace the body:
            # a redacted reply is still a reply the operator was shown, and
            # marking its turn silent would be a second, worse lie.
            state.visible_agent_logical_ids.add(ctx.logical_client_message_id)

    def annotate(self, row: dict[str, Any], ctx: RowContext) -> bool:
        # PRE-C8 RESIDUE PATH: acks stopped entering SessionDB with C8 (they
        # are a presentation-only `turn.ack` stream frame now), but rows
        # persisted before that still carry the finish_reason marker
        # (archive-never-delete). Keep re-emitting the typed kind so the
        # Launcher's persisted-row render path can keep suppressing them
        # structurally. New turns can never take this branch.
        is_pre_trace_ack = (
            safe_assignment_token(ctx.raw.get("finish_reason"))
            == PERSONA_PRE_TRACE_ACK_FINISH_REASON
        )
        if is_pre_trace_ack:
            row["kind"] = PERSONA_PRE_TRACE_ACK_KIND
        return is_pre_trace_ack

    def turn_seq(self, is_pre_trace_ack: bool) -> int | None:
        # C8 ordering key: the recorded reply closes its turn. Pre-C8 ack rows
        # carry no anchor and stay on the fallback order.
        return None if is_pre_trace_ack else TURN_SEQ_TERMINAL

    def after_row(self, state: CurationState, row: dict[str, Any], ctx: RowContext) -> None:
        if row.get("turn_seq") == TURN_SEQ_TERMINAL:
            row[_PLACE_BY_POSITION] = ctx.index
        if not ctx.client_message_id:
            return
        elements = state.turn_elements_for(ctx.logical_client_message_id)
        if elements:
            # Placed on every agent row of the turn here; ``CurationState``
            # keeps it only on the turn's LAST visible agent row once that row
            # is appended (RT-CHAT-HISTORY-TURN-REPEATED).
            row["turn_elements"] = elements
        # "What bounded this turn?" — carried verbatim off the turn record
        # (see mission_chat_turns._JOURNAL_RUN_BUDGET_FIELD). The row shapes
        # here are an explicit allowlist, so an unknown key does NOT ride
        # through on its own; this is the additive extension that lets the
        # cockpit read the block the settle point persisted. Read-only: the
        # projection reads the journal, it never writes it.
        turn_record = state.turn_records_by_message.get(str(ctx.logical_client_message_id or ""))
        _carry_run_budget(row, turn_record)
        # What the turn left behind, copied off the same record (agent_runtime.chat_turn.record.turn_outcome).
        _carry_turn_outcome(row, turn_record)
        if persisted_row_is_reply(ctx.raw):
            _carry_redo(state, row, turn_record, str(ctx.logical_client_message_id or ""))
            _carry_cut_off(row, turn_record)


def _carry_cut_off(row: dict[str, Any], record: Mapping[str, Any] | None) -> None:
    """The turn's cut-off cause, off its journal record, on its reply row (``agent_runtime.chat_turn.engine.reply_cut_off``)."""

    from agent_runtime.chat_turn import CUT_OFF_KEY, safe_cut_off

    # MUTATION: return here and test_reply_cut_off's reload assertion reddens.
    if cut_off := safe_cut_off((record or {}).get(CUT_OFF_KEY)):
        row[CUT_OFF_KEY] = cut_off


def _carry_redo(state: CurationState, row: dict[str, Any], record: Mapping[str, Any] | None, turn: str) -> None:
    """RT-CHAT-TURN-MODEL-AND-REDO, on a turn's reply row: the model a redo ran on, and ``retried_as``
    on the delivered reply a redo replaced (a reply-less turn's marker carries it already)."""

    from agent_runtime.chat_turn import TURN_MODEL_FIELDS
    from agent_runtime.chats.sessions.persona_chat_history.markers import _retried_as_by_origin

    for key in TURN_MODEL_FIELDS:
        if value := safe_assignment_text((record or {}).get(key), limit=200):
            row[key] = value
    if state.retried_as is None:
        state.retried_as = _retried_as_by_origin(state.turn_records)
    if turn in state.retried_as:
        row["retried_as"] = state.retried_as[turn]


#: The transcript roles that render, each with its curator. ``MessageRole.SYSTEM``
#: has none, so a system row is skipped by the table — never by a fall-through.
ROLE_CURATORS: Mapping[MessageRole, RoleCurator] = MappingProxyType({
    MessageRole.OPERATOR: _OperatorCurator(),
    MessageRole.AGENT: _AgentCurator(),
})


@dataclass
class CurationState:
    """What curating one chat accumulates across its rows."""

    session_id: str
    # ONE read of this chat's turn journal, shared by the reply rows and by the
    # terminal-marker rows appended after them. The journal is a per-session
    # file with no read cache, so fetching it again per row — just to add one
    # small key — would have turned a bounded page into N file reads.
    turn_records: list[dict[str, Any]]
    turn_records_by_message: dict[str, dict[str, Any]]
    rows: list[dict[str, Any]] = field(default_factory=list)
    # ``origin -> newest retry naming it``, read once off ``turn_records`` when a reply row first asks.
    retried_as: dict[str, str] | None = None
    redacted: bool = False
    preview: bool = True
    assistant_client_message_ids: set[str] = field(default_factory=set)
    displayed_uids: set[str] = field(default_factory=set)
    seen_logical_rows: set[tuple[str, str, str]] = field(default_factory=set)
    # Silent-turn bookkeeping, deliberately two collections rather than one.
    #
    # A turn can persist SEVERAL empty assistant rows — the live incident has
    # one turn with three and the delivery turn after it with two, because each
    # retry writes its own row. One marker per turn is the honest projection, so
    # candidates are keyed by LOGICAL turn id and the last one wins (it is how
    # the turn actually ended).
    #
    # And a marker may only survive if the turn produced no visible reply at
    # all: a turn whose first attempt came back empty and whose retry spoke is a
    # turn the operator SAW. ``assistant_client_message_ids`` cannot answer that
    # — it is populated for every agent row including the empty ones — so
    # visible turns are tracked separately and subtract candidates at the end.
    visible_agent_logical_ids: set[str] = field(default_factory=set)
    silent_turn_candidates: dict[str, dict[str, Any]] = field(default_factory=dict)
    # A turn's element list belongs to the TURN, not to each of its text-step
    # rows: a turn that spoke three times used to ship its whole element list
    # three times, and the launcher expanded every copy into rows. The list is
    # read once per logical turn and rides only on the latest appended agent
    # row of that turn; the earlier step rows keep their text only.
    turn_elements_by_logical_id: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    turn_element_rows: dict[str, dict[str, Any]] = field(default_factory=dict)
    # A turn with no record reads its elements here: the chat's journal, read once on the first such turn.
    journal_elements: Any = None

    @classmethod
    def for_session(cls, session_id: str, *, session_db=None, raw_messages=()) -> CurationState:
        from agent_runtime.chats.sessions.persona_chat_history.history_evidence import history_turn_records
        turn_records = (history_turn_records(session_db, session_id, raw_messages)
                        if session_db is not None else mission_chat_turn_records(session_id=session_id))
        return cls(
            session_id=session_id,
            turn_records=turn_records,
            turn_records_by_message={
                str(record.get("client_message_id") or ""): record for record in turn_records
            },
        )

    def curate(self, index: int, raw: dict[str, Any], curator: RoleCurator) -> None:
        # A compression child may carry the same durable message with extra model
        # context. Keep the first visible body at its original transcript position.
        uid = raw.get("message_uid")
        if uid in self.displayed_uids or raw.get("display_kind") == "hidden":
            return
        client_message_id = safe_assignment_text(
            raw.get("platform_message_id")
            or raw.get("message_id")
            or raw.get("client_message_id"),
            limit=240,
        )
        ctx = RowContext(
            index=index,
            raw=raw,
            role=curator.role,
            client_message_id=client_message_id,
            logical_client_message_id=logical_persona_chat_client_message_id(client_message_id),
            turn_id=canonical_persona_chat_turn_id(client_message_id),
        )
        curator.before_curation(self, ctx)
        raw_content, runtime_context, skill_preload = curator.strip_envelopes(
            raw.get("content") or raw.get("text")
        )
        if raw.get("display_kind") == "steer":
            display = raw.get("display_metadata") or {}
            raw_content = display.get("display_text") or raw_content
        elif (raw.get("display_metadata") or {}).get("steering") and isinstance(raw_content, str):
            # A harness notice: the note, without the envelope the model reads it in.
            from agent_runtime.upstream_doors import RUNTIME_NOTE_ENVELOPE

            raw_content = raw_content.removeprefix(RUNTIME_NOTE_ENVELOPE)
        settled_reply = self._failed_turn_reply(ctx)
        raw_content = settled_reply or raw_content
        curated = curator.printable(_curate_chat_message_text(ctx.role, raw_content))
        if not curated:
            self._silent_candidate(ctx, raw_content)
            return
        curator.on_visible(self, ctx)
        text, status = _safe_display_body_text(
            curated,
            fallback="Message hidden by redaction boundary",
            limit=None,
            # MUTATION: pass ``masked=False`` and the redaction verdicts stay green while
            # test_curation_masks_each_row_once counts a second scrub per row.
            masked=True,
        )
        if not text:
            return
        if status == "redacted":
            self.redacted = True
        row = _message_row(ctx, session_id=self.session_id, text=text, status=status)
        if runtime_context is not None:
            row["runtime_context"] = runtime_context
        if skill_preload is not None:
            row["skill_preload"] = skill_preload
        is_pre_trace_ack = curator.annotate(row, ctx)
        if not settled_reply:
            _carry_failed_turn(row, ctx.raw)
        if client_message_id and not self._first_logical_row(row, ctx, text, curator.turn_seq(is_pre_trace_ack)):
            return
        curator.after_row(self, row, ctx)
        if self.preview:
            from agent_runtime.chats.sessions.persona_chat_history.text import message_preview
            row = message_preview(row, PERSONA_CHAT_MESSAGE_TEXT_LIMIT)
        self.rows.append(row)
        if uid:
            self.displayed_uids.add(uid)
        if "turn_elements" in row and ctx.logical_client_message_id:
            earlier = self.turn_element_rows.get(ctx.logical_client_message_id)
            if earlier is not None:
                earlier.pop("turn_elements", None)
            self.turn_element_rows[ctx.logical_client_message_id] = row

    def _failed_turn_reply(self, ctx: RowContext) -> str:
        """What the turn itself said when it failed, for the core's boundary row; ``""`` for any other row.

        A failed model call leaves the stored tail closed by the core's row ("Your request was not
        processed…", ``display_kind: failed_turn`` — every host needs the tail closed), while the Harness
        settles the turn with the loop's own words for that failure ("The model's reply was cut off before
        it finished…") and shows those live. Drawn as stored, the chat said both, and after a reload only
        the generic one (RT-CUT-OFF-REPLY-ALSO-SAYS-NOT-PROCESSED). The turn's settled reply is on its
        journal record; the row reads as that. A failed turn that settled no reply keeps the core's sentence.
        """

        if ctx.raw.get("display_kind") != _FAILED_TURN_DISPLAY_KIND:
            return ""
        record = self.turn_records_by_message.get(str(ctx.logical_client_message_id or "")) or {}
        reply = record.get("stored_reply")
        if not isinstance(reply, str) or not reply.strip():
            return ""
        # A journal that settled the core's own boundary sentence as the turn's reply (a resend, before
        # RT-FAILED-TURN-ROW-LOSES-ITS-SURFACE-ONCE-THE-TURN-SETTLES, walked a refused turn to ``projected``)
        # holds no words of the turn's own: the row keeps its kind and surface.
        from agent.turn_failure_copy import untyped_failed_turn_display_kind

        # MUTATION: drop this check and test_a_settled_boundary_sentence_keeps_the_rows_kind reds.
        return "" if untyped_failed_turn_display_kind("assistant", reply) else reply

    def turn_elements_for(self, logical_client_message_id: str | None) -> list[dict[str, Any]]:
        """The turn's element list, off the journal record this curation already read.

        ``turn_records`` is the chat's ONE journal read (``for_session``), and each
        record already carries ``_safe_elements`` of its own ``elements``: the very
        list ``mission_chat_turn_elements`` returns for the same session file and key.
        Reading the journal file again per turn re-parsed the whole file once per
        turn (w1122f-agentlist: 280 re-reads, 0.52 s of a 2.1 s profiled roster at the
        owner's scale). A turn with no record keeps the per-turn read.
        """

        key = str(logical_client_message_id or "")
        if key not in self.turn_elements_by_logical_id:
            record = self.turn_records_by_message.get(key)
            # MUTATION: always take the per-turn read (``record = None`` here) and
            # test_curation_reads_each_chats_turn_journal_once reddens.
            if record is not None:
                elements = [dict(item) for item in record.get("elements") or [] if isinstance(item, dict)]
            else:
                # MUTATION: call ``mission_chat_turn_elements`` per turn here and
                # test_curation_reads_each_chats_turn_journal_once reddens on a turn with no record.
                if self.journal_elements is None:
                    self.journal_elements = session_turn_elements(session_id=self.session_id)
                elements = self.journal_elements(logical_client_message_id)
            self.turn_elements_by_logical_id[key] = elements
        return self.turn_elements_by_logical_id[key]

    def _silent_candidate(self, ctx: RowContext, raw_content: Any) -> None:
        # The curator says "not presentable AS WRITTEN", which covers both
        # the tool-call scaffolding this drop was built for and the turn
        # that genuinely ended in silence. Only the latter earns a marker;
        # everything else keeps falling through exactly as before.
        marker = _silent_turn_marker_row(
            session_id=self.session_id,
            index=ctx.index,
            raw=ctx.raw,
            role=ctx.role,
            raw_content=raw_content,
            client_message_id=ctx.client_message_id,
            turn_id=ctx.turn_id,
        )
        if marker is not None and ctx.logical_client_message_id:
            self.silent_turn_candidates[ctx.logical_client_message_id] = marker

    def _first_logical_row(self, row: dict[str, Any], ctx: RowContext, text: str, turn_seq: int | None) -> bool:
        """Stamp the client ids and the C8 turn position; ``False`` for a repeat of a logical row."""

        logical_key = (ctx.role, ctx.logical_client_message_id or ctx.client_message_id or "", text)
        if logical_key in self.seen_logical_rows:
            return False
        self.seen_logical_rows.add(logical_key)
        row["client_message_id"] = ctx.client_message_id
        if ctx.turn_id:
            row["turn_id"] = ctx.turn_id
        # C8 ordering key: the turn anchor is the canonical logical turn id;
        # intra-turn position is stamped HERE (one authority) — the
        # operator message opens its turn, the recorded reply closes it.
        # Elements between them carry the emitter's 1..N seq. Pre-C8 ack
        # rows carry no anchor and stay on the fallback order.
        if turn_seq is not None:
            row["turn_seq"] = turn_seq
        return True

    def finish(self) -> list[dict[str, Any]]:
        _place_by_stored_position(self.rows)
        rows = list(self.rows)
        rows.extend(
            marker
            for logical_id, marker in self.silent_turn_candidates.items()
            if logical_id not in self.visible_agent_logical_ids
        )
        rows.extend(
            _terminal_turn_marker_rows(
                session_id=self.session_id,
                assistant_client_message_ids=self.assistant_client_message_ids,
                records=self.turn_records,
                operator_client_message_ids={
                    str(row["client_message_id"]) for row in self.rows
                    if row["role"] == MessageRole.OPERATOR and row.get("client_message_id")
                },
            )
        )
        return _ordered_message_rows(rows)


_FAILED_TURN_DISPLAY_KIND = PERSONA_FAILED_TURN_KIND
#: A steer row ``native_persistence`` stored without a platform id of its own: ``<turn>:input:<n>``.
_STEERED_INPUT_ID = re.compile(r"^(.+):input:\d+$")
#: Transient (popped by :func:`_place_by_stored_position`): the stored index of a row placed by it.
_PLACE_BY_POSITION = "_stored_index"


def _place_by_stored_position(rows: list[dict[str, Any]]) -> None:
    """Order a turn's agent rows and harness notices by where SessionDB stored them.

    Every agent row closes its turn (``TURN_SEQ_TERMINAL``) and a notice had no position at all, so
    a notice steered between two agent steps sorted beside the operator row or, on a clock later than
    the reply's, after the reply (RT-RUNTIME-NOTICE-OUTSIDE-ITS-TURN-POSITION). Inside one turn these
    rows now take ``TURN_SEQ_TERMINAL - k`` in stored order, k counting the rows stored after it — the
    last stays terminal, and all stay after the turn's content rows (``TURN_SEQ_CONTENT``).
    """

    by_turn: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if _PLACE_BY_POSITION in row:
            anchor = safe_assignment_token(row.get("turn_id")) or canonical_persona_chat_turn_id(
                row.get("client_message_id"))
            by_turn.setdefault(anchor or "", []).append(row)
    for anchor, members in by_turn.items():
        members.sort(key=lambda member: member[_PLACE_BY_POSITION])
        for after, member in enumerate(reversed(members)):
            del member[_PLACE_BY_POSITION]
            # MUTATION: stamp TURN_SEQ_TERMINAL for every member and test_runtime_notice_transcript's
            # in-turn notice row reddens (the notice sorts after the reply).
            if anchor:
                member["turn_seq"] = TURN_SEQ_TERMINAL - after


def _carry_failed_turn(row: dict[str, Any], raw: Mapping[str, Any]) -> None:
    """The core's failed-turn boundary row, drawn with its own words: ``kind`` and the ``error_surface`` the
    core wrote (code, provider, model, ``resets_at`` epoch seconds), so a client can say why the turn failed
    instead of "Your request was not processed" (RT-FAILED-TURN-ROW-DROPS-ITS-ERROR-SURFACE). A row whose
    turn settled a reply of its own reads as that reply, as before."""

    if raw.get("display_kind") != _FAILED_TURN_DISPLAY_KIND:
        return
    # MUTATION: return here and test_a_failed_turn_row_carries_its_kind_and_surface reds.
    row["kind"] = PERSONA_FAILED_TURN_KIND
    surface = (raw.get("display_metadata") or {}).get("error_surface")
    if not isinstance(surface, Mapping):
        return
    kept: dict[str, Any] = {}
    for key in FAILED_TURN_SURFACE_FIELDS:
        value = surface.get(key)
        if key == "resets_at":
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                kept[key] = float(value)
        elif text := safe_assignment_text(value, limit=200):
            kept[key] = text
    if kept:
        row["error_surface"] = kept


def stored_row_id(raw: dict[str, Any]) -> str | None:
    """The id a stored row is read under (its ``message_uid``, else its SQLite id); ``None`` when it has neither.

    One rule: the history read keys its rows by it and the live turn frames name their stored rows by it
    (``chat_history_writes.stored_turn_row_ids``), so both carry one id."""

    return safe_assignment_text(raw.get("message_uid") or raw.get("id"), limit=120) or None


def _message_row(ctx: RowContext, *, session_id: str, text: str, status: str) -> dict[str, Any]:
    raw = ctx.raw
    return {
        "id": stored_row_id(raw) or f"{session_id}:{ctx.index}",
        "role": ctx.role,
        "text": text,
        "timestamp": iso_timestamp(
            raw.get("created_at")
            or raw.get("timestamp")
            or raw.get("time")
            or raw.get("updated_at")
        ),
        "redaction_status": status,
    }


def _history_revision(
    session_id: str,
    messages: list[dict[str, Any]],
    *,
    session_db: Any | None = None,
) -> str:
    """Stable revision for cache invalidation without exposing transcript text."""

    if session_db is not None:
        try:
            from agent_runtime.chats.sessions.persona_chat_continuity.wire import native_history_revision

            return native_history_revision(session_db, session_id)
        except Exception:
            pass
    payload = json.dumps(messages, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"{session_id}:{digest}"


def _encode_history_cursor(session_id: str, before_id: str) -> str:
    payload = json.dumps(
        {"v": 1, "session_id": session_id, "before_id": before_id},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_history_cursor(value: str) -> dict[str, Any] | None:
    try:
        token = str(value or "").strip()
        padded = token + "=" * (-len(token) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if not isinstance(decoded, dict) or decoded.get("v") != 1:
            return None
        if not safe_assignment_text(decoded.get("before_id"), limit=160):
            return None
        return decoded
    except Exception:
        return None
