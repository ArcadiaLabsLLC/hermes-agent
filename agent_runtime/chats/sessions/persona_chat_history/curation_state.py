"""What curating one chat accumulates across its rows, and the steps every row shares.

Separate because it is the walk's state (one journal read, the rows so far,
the silent-turn and turn-element bookkeeping) and the row shape every curator
fills; the role-specific steps are ``role_curators.ROLE_CURATORS``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from agent_runtime.vocabulary import iso_timestamp
from agent_runtime.chat_turn import mission_chat_turn_records, session_turn_elements
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats.sessions.transcript_order import TURN_SEQ_TERMINAL
from agent_runtime.chats.sessions.persona_chat_history.markers import (
    _ordered_message_rows,
    _silent_turn_marker_row,
    _terminal_turn_marker_rows,
)
from agent_runtime.chats.sessions.persona_chat_history.role_curators import _PLACE_BY_POSITION, RoleCurator, RowContext
from agent_runtime.chats.sessions.persona_chat_history.text import (
    _curate_chat_message_text,
    safe_display_body_text,
)
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    FAILED_TURN_SURFACE_FIELDS,
    PERSONA_FAILED_TURN_KIND,
    MessageRole,
    PERSONA_CHAT_MESSAGE_TEXT_LIMIT,
    canonical_persona_chat_turn_id,
    logical_persona_chat_client_message_id,
)

__layer__ = "stores"
__all__ = [
    "CurationState",
    "stored_row_id",
]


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
        from session_rules.turns import project_compaction_message_for_display

        if raw.get("_compressed_summary") and (raw := project_compaction_message_for_display(raw)) is None:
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
        text, status = safe_display_body_text(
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
