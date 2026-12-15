"""Bounded next-message context through native membership and existing curation.

The turn journal already retains committed operator/final-reply pairs. Native
membership fences that evidence after rewinds; no shadow transcript is written.
"""
from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row, transcript_rows
from persistence.conversation.messages import TranscriptRead, TranscriptView

from datetime import datetime, UTC
import hashlib
import json
import time

from agent_runtime.chat_turn import mission_chat_turn_records
from agent_runtime.chat_turn import TURN_STATE_PROJECTED, INFLIGHT_TURN_STATES, SETTLING_TURN_STATES
from agent_runtime.chats.console.operator_session_inspection import operator_session_read, inspection_identity
from agent_runtime.chat_turn import waiting_clarify_ticket
from agent_runtime.chats.sessions.persona_chat_history.operator_envelopes import strip_operator_envelopes
from agent_runtime.chats.sessions.persona_chat_history.text import _curate_chat_message_text
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import logical_persona_chat_client_message_id, MessageRole
from agent.redact import redact_for_egress
from agent_runtime.running_work import parse_relay_sender_marker, parse_harness_delivery_marker, parse_lens_episode_marker
from agent_runtime.upstream_doors import session_store

__layer__ = "lanes"


def clip_context(text: str) -> str:
    return text if len(text) <= 1200 else text[:300] + "\n…\n" + text[-900:]


def _logical(row):
    return logical_persona_chat_client_message_id(row.get("platform_message_id") or row.get("client_message_id") or row.get("message_id"))


def _native_tail(db, tip):
    rows, seen = [], set()
    while tip and tip not in seen and len(seen) < 8 and len(rows) < 256:
        seen.add(tip)
        rows = (
            transcript_rows(
                db, tip, TranscriptRead(limit=256 - len(rows), latest=True, view=TranscriptView.DISPLAY)
            )
            + rows
        )
        tip = (session_record_row(db, tip) or {}).get("parent_session_id")
    return [row for row in rows if row.get("display_kind") != "hidden"]


def _session_turn_is_active(db, session_id: str) -> bool:
    """Read the native turn lease without claiming it or waking an actor.

    Fork-owned (moved out of ``hermes_state_compression.SessionCompressionMixin``, lane
    hm-fp-shrink 2026-11-10): the lease table and its key are upstream's, read through the
    store holder's own connection helpers, so the lease key spelling stays upstream's (the
    coordination repository's ``turn_lease_expires_at`` reads one named holder's lease only).
    """
    from agent_runtime.upstream_doors import session_store_holder, session_turn_lease_key

    with session_store_holder(db)._read_ctx() as conn:
        row = conn.execute(
            "SELECT expires_at FROM session_turn_leases WHERE conversation_id = ?",
            (session_turn_lease_key(db, conn, session_id),),
        ).fetchone()
    return row is not None and float(row[0]) > time.time()


def suggestion_context(params: dict, window: int, *, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    with operator_session_read(params) as (_, session):
        identity = inspection_identity(params, session.owner)
        db = session.db
        tip = session_store(db).lineage.resolve_resume_target(params["session_id"])
        current = session_record_row(db, tip)
        if current is None or _session_turn_is_active(db, params["session_id"]):
            return {"identity": identity, "reason": "turn_active"}
        if waiting_clarify_ticket(params["session_id"]):
            return {"identity": identity, "reason": "manual_confirmation_required"}
        records = mission_chat_turn_records(session_id=params["session_id"])
        if not records or any(row["state"] in INFLIGHT_TURN_STATES | SETTLING_TURN_STATES for row in records):
            return {"identity": identity, "reason": "turn_active"}
        # One indexed native tail, with a hard scan budget independent of chat age.
        raw = _native_tail(db, tip)
        logical_ids = {_logical(row) for row in raw}
        visible = [record for record in records if record["client_message_id"] in logical_ids]
        if not visible:
            return {"identity": identity, "reason": "context_unavailable"}
        latest = visible[-1]
        operator_roles = {MessageRole.OPERATOR: True}
        native_users = [row for row in raw if operator_roles.get(MessageRole.from_wire(row.get("role")), False)]
        if not native_users or _logical(native_users[-1]) != latest["client_message_id"]:
            return {"identity": identity, "reason": "source_ineligible"}
        if (latest["state"] != TURN_STATE_PROJECTED or not latest.get("projection_committed")
                or not latest.get("stored_reply") or not latest.get("pending_user_message")):
            return {"identity": identity, "reason": "source_ineligible"}
        timestamp = datetime.fromisoformat(latest["updated_at"])
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        if not 0 <= now - timestamp.timestamp() <= 86400:
            return {"identity": identity, "reason": "expired"}
        members = [row for row in raw if _logical(row) == latest["client_message_id"]]
        if any(parser(row.get("finish_reason")) is not None for row in members
               for parser in (parse_relay_sender_marker, parse_harness_delivery_marker, parse_lens_episode_marker)):
            return {"identity": identity, "reason": "source_ineligible"}
        messages = []
        for record in visible[-max(1, window // 2):]:
            if record["state"] != TURN_STATE_PROJECTED:
                continue
            user = strip_operator_envelopes(record.get("pending_user_message", ""), include_media=False)[0]
            pair = [("operator", user), ("agent", record.get("stored_reply", ""))]
            curated = [_curate_chat_message_text(role, text) for role, text in pair]
            if not all(curated):
                if record is latest:
                    return {"identity": identity, "reason": "context_unavailable"}
                continue
            messages.extend({"role": role, "content": clip_context(redact_for_egress(text))}
                            for role, text in zip(("user", "assistant"), curated))
        if not messages:
            return {"identity": identity, "reason": "context_unavailable"}
        # Only bounded native state is hashed. A new turn, redo, compression or
        # membership change invalidates publication without rereading all history.
        revision = hashlib.sha256(json.dumps([tip, current.get("message_count"),
            [(row.get("id"), row.get("platform_message_id"), row.get("content")) for row in raw],
            latest.get("native_revision")], default=str).encode()).hexdigest()
        return {"identity": identity, "source_turn_id": latest["turn_id"], "source_revision": revision,
                "source_time": timestamp.timestamp(), "messages": messages}
