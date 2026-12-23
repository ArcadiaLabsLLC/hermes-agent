"""Typed payloads in the existing steer buffer; text callers retain their contract.

TimelineNotification already identifies machine-generated input. Preserve that
identity when inputs share a drain, instead of wrapping the whole drain as user
instructions. There is still one buffer, lock and delivery path.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

from agent.prompt_builder import steer_user_row

try:
    from agent.completion_notices.rendering import TimelineNotification
except ImportError:  # a wheel without the process registry (phone) has no timeline notification
    TimelineNotification = ()  # isinstance(x, ()) is False

__layer__ = "models"
__all__ = [
    "PendingSteer",
    "RUNTIME_NOTE_ENVELOPE",
    "join_pending_steer",
    "join_steer_texts",
    "keep_unread_steers",
    "pending_steer_rows",
]


#: The envelope a timeline notification's model text rides in. The operator transcript
#: strips it and shows the notice's title and note (RT-RUNTIME-NOTICE-ROW-SHIPS-RAW-NOTE).
RUNTIME_NOTE_ENVELOPE = "[Runtime note: background event, not a user instruction]\n"


@dataclass(frozen=True)
class _Input:
    text: str
    kind: str = "steer"
    title: str = ""
    category: str = ""
    code: str = ""
    platform_id: str | None = None
    metadata: dict[str, Any] | None = None
    # ``(text, mode)`` per joined part when any part was said aloud (upstream
    # ``voice_turn_route.VOICE_ASIDE_MODES``; None for a typed part); empty when all of it was typed.
    spoken: tuple[tuple[str, str | None], ...] = ()

    def row(self) -> dict[str, Any]:
        metadata = dict(self.metadata or {})
        if self.kind == "steer":
            row = steer_user_row(self.text)
            if self.platform_id:
                metadata["display_text"] = self.text
        else:
            row = {
                "role": "user", "content": f"{RUNTIME_NOTE_ENVELOPE}{self.text}",
                "display_kind": self.kind,
            }
            metadata.update(display_text=self.title, notification_category=self.category)
            if self.code:  # which harness notice (RT-RUNTIME-NOTICE-CODE-ON-ROW)
                metadata["notice_code"] = self.code
        if metadata or self.platform_id:
            row["display_metadata"] = {**metadata, "steering": True}
        if self.platform_id:
            row["platform_message_id"] = self.platform_id
        if self.spoken:
            self._frame_spoken(row)
        return row

    def _frame_spoken(self, row: dict[str, Any]) -> None:
        """Upstream's spoken steer row (``voice_turn_route.spoken_steer_row``) on this input's parts:
        spoken parts framed in ``api_content``, the row flagged a voice aside when all of it was spoken."""
        from agent.prompt_builder import format_steer_marker
        from agent.voice_turn_route import framed_steer_text, spoken_mode
        from session_rules.turns import VOICE_ASIDE_DISPLAY_METADATA_KEY

        row["api_content"] = format_steer_marker(framed_steer_text(self.spoken)).lstrip()
        if spoken_mode(mode for _, mode in self.spoken):
            row["display_metadata"] = {**(row.get("display_metadata") or {}), VOICE_ASIDE_DISPLAY_METADATA_KEY: True}

    def voiced_parts(self) -> tuple[tuple[str, str | None], ...]:
        return self.spoken or ((self.text, None),)


class PendingSteer(str):
    """String-compatible pending result, with each input's provenance intact."""

    inputs: tuple[_Input, ...]

    def __new__(cls, inputs: tuple[_Input, ...]):
        instance = super().__new__(cls, "\n".join(item.text for item in inputs))
        instance.inputs = inputs
        return instance

    @classmethod
    def from_text(cls, text: str, *, platform_id: str | None = None,
                  metadata: dict[str, Any] | None = None, voice: str | None = None) -> PendingSteer:
        if isinstance(text, cls):
            return text
        cleaned = str(text).strip()
        item = _Input(cleaned, platform_id=platform_id, metadata=metadata, spoken=((cleaned, voice),) if voice else ())
        if isinstance(text, TimelineNotification):
            item = replace(item, kind=text.display_kind, title=text.display_text,
                           category=text.notification_category, code=getattr(text, "notice_code", ""))
        return cls((item,))

    @property
    def user_intervened(self) -> bool:
        return any(item.kind == "steer" for item in self.inputs)

    def rows(self) -> list[dict[str, Any]]:
        return [item.row() for item in self.inputs]


def join_pending_steer(first: str | None, second: str) -> PendingSteer:
    right = PendingSteer.from_text(second)
    if not first:
        return right
    left = PendingSteer.from_text(first)
    a, b = left.inputs[-1], right.inputs[0]
    # Preserve the established coalescing contract for ordinary text callers.
    # Addressed messages and notifications keep their individual identities.
    if (a.kind == b.kind == "steer" and not (a.platform_id or b.platform_id or a.metadata or b.metadata)):
        spoken = a.voiced_parts() + b.voiced_parts() if (a.spoken or b.spoken) else ()
        return PendingSteer((*left.inputs[:-1], replace(a, text=a.text + "\n" + b.text, spoken=spoken),
                             *right.inputs[1:]))
    return PendingSteer(left.inputs + right.inputs)


def pending_steer_rows(text: str) -> list[dict[str, Any]]:
    return PendingSteer.from_text(text).rows()


@contextmanager
def keep_unread_steers(agent: Any, keep: Callable[[list[str]], None]) -> Iterator[None]:
    """Around one turn of ``agent``: ``keep`` gets the words a person added to it that its model never read, one text each
    time they did, when they stopped it (``_settle_turn_end_steer`` drops them then) or it ended before its first step
    (upstream leaves them for the chat's next turn, which they were not meant for). No harness notice, which waits in the
    same buffer, and nothing when upstream hands them on as the next message."""
    settle, ended = agent._settle_turn_end_steer, []

    def settled():
        waiting, end = _unread(agent), settle()
        ended.append(end)
        if end.user_stop and waiting:
            keep(waiting)
        return end

    agent._settle_turn_end_steer = settled
    try:
        yield
    finally:
        del agent._settle_turn_end_steer
        if not ended and (waiting := _unread(agent)):
            agent._drain_leftover_steer()
            keep(waiting)


def _unread(agent: Any) -> list[str]:
    # MUTATION: answer the buffer's joined text and test_words_added_before_a_stop_come_back holds the notice too.
    return [item.text for part in list(vars(agent).get("_pending_steer_parts") or ())
            for item in PendingSteer.from_text(part.text).inputs if item.kind == "steer"]


def _buffered(text: str) -> PendingSteer:
    """One buffer part as a ``PendingSteer`` of the same value. A part ``steer()`` typed already is one; a
    raw string another writer put back (``requeue_drained_steer``'s plain path) keeps its text exactly as
    written, since ``_steer_parts`` reads the buffer as its parts' plain join."""
    typed = PendingSteer.from_text(text)
    if typed == text:
        return typed
    return PendingSteer((replace(typed.inputs[0], text=str(text)),))


def join_steer_texts(texts) -> str | None:
    """The steer buffer's value for its parts, in order: their newline join, as a ``PendingSteer``
    keeping each input's provenance — a raw part beside typed steers never costs them their ids
    (RT-FU-EVERY-STEER-HERMES-DELIVERS-NAMES-THE-MESSAGE-IT-STEERED)."""
    joined = None
    for text in texts:
        if text:
            joined = join_pending_steer(joined, _buffered(text))
    return joined
