"""The operator channels as Eternia reads them: one row per agent's channel, titles only.

One builder for both readers: the snapshot frame's ``operator_channels``
(``SnapshotFrameBuild.persona_chat``, which keys the rows by ``channel_id``) and
``runtime.operator.channel.list`` (``serve_rpc/reads.py``), so the call and the
frame never answer two channel lists
(RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..models import PersonaInstance
from ..persona_chat_history.chat_list import chat_list_session_db, without_inline_messages
from .summary import operator_channel_summary

__layer__ = "lanes"

__all__ = [
    "operator_channel_rows",
    "read_operator_channels",
]


def operator_channel_rows(channels: list) -> list:
    """The channel rows: each conversation without its messages.

    Titles only (owner ruling 2026-11-23, "Yes, titles only";
    RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT): a channel's
    conversation was the frame's last transcript, and a reply's overlay re-read the whole chat
    to fill it. The conversation keeps its title, state and counts, flagged
    ``messages_evicted`` like the chat-list rows, so a reader takes the chat's own read
    (``runtime.persona.chat.history``) when it is opened. The live turn still rides the
    channel's ``trace``. The chat's dispatch deliveries ride the channel as
    ``dispatch_deliveries`` (off their stored markers), the banners' source."""

    rows: list = []
    for row in channels:
        if not isinstance(row, dict):
            rows.append(row)
            continue
        framed = dict(row)
        conversation = row.get("conversation")
        if isinstance(conversation, dict):
            # MUTATION: keep the conversation's messages and test_a_frame_channel_carries_no_transcript reddens.
            framed["conversation"] = without_inline_messages(conversation)
        history = row.get("history")
        if isinstance(history, dict):
            # The selected channel is opened through its bound history row.
            framed["history"] = without_inline_messages(history)
            deliveries = history.get("dispatch_deliveries")
            if isinstance(deliveries, list):
                framed["dispatch_deliveries"] = deliveries
        rows.append(framed)
    return rows


def read_operator_channels(
    *,
    persona_instances: Iterable[PersonaInstance] | None = None,
    session_db: Any | None = None,
    event_log: Any | None = None,
) -> list[dict[str, Any]]:
    """The channel list read on its own: the rows the frame's ``operator_channels`` carries, in its order.

    The same three reads the frame's ``persona_chat`` phase makes — the bounded chat
    history (``persona_chat_frame_history``), the trace tail, the channel join — over
    the roster the frame offers (*persona_instances* defaults to it).
    """

    from ..events import CachedEventLog
    from ..persona_chat_history import persona_chat_frame_history, persona_chat_trace_summary
    from ..persona_chat_history.vocabulary import DEFAULT_PERSONA_CHAT_MESSAGE_TAIL

    if persona_instances is None:
        from ..persona_assignments.roster import offered_persona_instances

        persona_instances = offered_persona_instances()
    instances = list(persona_instances)
    omitted: set[str] = set()
    with chat_list_session_db(session_db) as db:
        history = persona_chat_frame_history(
            persona_instances=instances,
            session_db=db,
            message_tail=DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
            omitted_session_ids=omitted,
        )
    trace = persona_chat_trace_summary(
        persona_instances=instances,
        event_log=event_log if event_log is not None else CachedEventLog(),
        message_tail=DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    )
    # MUTATION: return the summary unframed and test_the_channel_list_answers_the_frames_channels reddens.
    return operator_channel_rows(
        operator_channel_summary(
            persona_instances=instances,
            persona_chat_history=history,
            persona_chat_trace=trace,
            intentionally_omitted_history_session_ids=omitted,
        )
    )
