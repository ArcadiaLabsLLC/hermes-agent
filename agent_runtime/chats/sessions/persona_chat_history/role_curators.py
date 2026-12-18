"""The role-specific steps of curating one stored row: one curator per transcript role, by table.

Separate because each role's steps (what an operator row or an agent row
strips, annotates and carries off its turn's journal record) are their own
job; the steps every row shares live on ``curation_state.CurationState``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Mapping, Protocol

from agent_runtime.chat_turn import STEER_OF_FIELD, safe_steer_of
from agent_runtime.chat_turn import TERMINAL_TURN_STATES
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.running_work import parse_harness_delivery_marker, parse_lens_episode_marker, parse_relay_sender_marker
from agent_runtime.running_work import delivery_reader_parts
from agent_runtime.chats.sessions.persona_chat_history.operator_envelopes import strip_operator_envelopes
from agent_runtime.chats.sessions.transcript_order import TURN_SEQ_OPERATOR, TURN_SEQ_TERMINAL
from agent_runtime.chat_turn import persisted_row_is_reply, printable_reply_text
from agent_runtime.chats.sessions.persona_chat_history.markers import _carry_run_budget, _carry_turn_activity, _carry_turn_outcome
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    MessageRole,
    PERSONA_HARNESS_DELIVERY_KIND,
    PERSONA_LENS_EPISODE_KIND,
    PERSONA_PRE_TRACE_ACK_FINISH_REASON,
    PERSONA_PRE_TRACE_ACK_KIND,
    PERSONA_RELAYED_MESSAGE_KIND,
    PERSONA_RUNTIME_NOTICE_KIND,
    RUNTIME_NOTICE_CODES,
    RUNTIME_NOTICE_TOOL_AVAILABILITY,
    RUNTIME_NOTICE_WALL_CHECKPOINT,
)

if TYPE_CHECKING:
    from agent_runtime.chats.sessions.persona_chat_history.curation_state import CurationState

__layer__ = "stores"
__all__ = [
    "ROLE_CURATORS",
    "RoleCurator",
    "RowContext",
]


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


#: A steer row ``native_persistence`` stored without a platform id of its own: ``<turn>:input:<n>``.
_STEERED_INPUT_ID = re.compile(r"^(.+):input:\d+$")
#: Transient (popped by :func:`_place_by_stored_position`): the stored index of a row placed by it.
_PLACE_BY_POSITION = "_stored_index"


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
        _carry_turn_activity(row, turn_record)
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
