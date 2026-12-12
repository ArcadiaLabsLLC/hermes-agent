"""The operator channels as Eternia reads them: one row per agent's channel, titles only.

One builder for both readers: the snapshot frame's ``operator_channels``
(``SnapshotFrameBuild.persona_chat``, which keys the rows by ``channel_id``) and
``runtime.operator.channel.list`` / ``.get`` (``serve_rpc/reads.py``), so a call and
the frame never answer two channel lists
(RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.chats.sessions.persona_chat_history.chat_list import chat_list_session_db, without_inline_messages
from agent_runtime.chats.console.operator_channels.summary import operator_channel_summary

__layer__ = "lanes"

__all__ = [
    "CHANNEL_LIST_FIELDS",
    "operator_channel_list_row",
    "operator_channel_rows",
    "read_operator_channel",
    "read_operator_channel_list",
    "read_operator_channels",
]

#: The fields a channel list row shows; the rest of the frame's row (the conversation,
#: history pointer, trace, warnings) is the detail (``runtime.operator.channel.get``).
CHANNEL_LIST_FIELDS = (
    "channel_id", "persona_instance_id", "persona_id", "session_id", "display_name", "state",
    "conversation_status",
)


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

    from agent_runtime.store import CachedEventLog
    from agent_runtime.chats.sessions.persona_chat_history import persona_chat_frame_history, persona_chat_trace_summary
    from agent_runtime.chats.sessions.persona_chat_history.vocabulary import DEFAULT_PERSONA_CHAT_MESSAGE_TAIL

    if persona_instances is None:
        from agent_runtime.agents import offered_persona_instances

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
    # MUTATION: return the summary unframed and test_a_channels_detail_is_the_frames_channel reddens.
    return operator_channel_rows(
        operator_channel_summary(
            persona_instances=instances,
            persona_chat_history=history,
            persona_chat_trace=trace,
            intentionally_omitted_history_session_ids=omitted,
        )
    )


def operator_channel_list_row(row: dict) -> dict:
    """One lean channel-list row: :data:`CHANNEL_LIST_FIELDS` off the frame's own row."""

    return {key: row.get(key) for key in CHANNEL_LIST_FIELDS}


def read_operator_channel_list() -> list[dict[str, Any]]:
    """Every agent's channel as a lean row, in the frame's order (one per agent, so unscoped)."""

    return [operator_channel_list_row(row) for row in read_operator_channels() if isinstance(row, dict)]


def read_operator_channel(channel_id: str) -> dict | None:
    """One channel's detail: the frame's ``operator_channels[channel_id]`` row, or ``None``."""

    for row in read_operator_channels():
        if isinstance(row, dict) and row.get("channel_id") == channel_id:
            return row
    return None
