"""The face a reply begins with (``[face:amusement]``), taken off before anybody reads the reply.

An agent that has faces (``characters.face_names``) is told to begin its reply with one. :func:`wear_faces` puts the
reader on its agent for one turn, and :func:`take_off` is the one place that knows the tag:

- The stream: upstream holds the start of each answer back while it may be an echoed summary. The same hold
  (:class:`_FaceHold`) waits for the tag, and no longer than what has come may still be one. Screens, speech and
  messaging apps are behind it.
- Whole texts (the saved message, the words before a tool call, the final answer, what a stop left): they all go through
  the agent's ``_strip_think_blocks``.
- What upstream cleans with neither, its summary at the step limit and the codex app-server's replies: the plugin's
  ``transform_llm_output`` (:func:`reply_without_face`) and the saved row (:func:`keep_face`).
- A side question, a suggestion and the look back run on a copy of the agent that was told the same: it wears them too.

Only the start of an answer is read: a tag further on is text, and so is one that never closes. An answer that is nothing
but a tag, or the beginning of one, is an empty answer.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Sequence
from typing import Any

from agent.stream_delivery import HandoffStreamHold

__layer__ = "stores"
__all__ = ["keep_face", "reply_without_face", "take_off", "wear_faces"]

NEUTRAL = "neutral"
_TAG = r"\s*\[face:[ \t]?([\w-]{1,32})[ \t]?\]"
_TAGS = re.compile(rf"(?:{_TAG})+\s*", re.IGNORECASE)
_FIRST = re.compile(_TAG, re.IGNORECASE)
_CUT_OFF = re.compile(r"\s*\[face:[ \t]?[\w-]{0,32}[ \t]?", re.IGNORECASE)
#: What may still become a tag: at most 40 characters of one, and the spaces around it.
_MAYBE = re.compile(rf"(?:{_TAG})*\s*(?:\[(?:f(?:a(?:c(?:e(?::[ \t]?[\w-]{{0,32}}[ \t]?)?)?)?)?)?)?", re.IGNORECASE)


def take_off(text: str) -> tuple[str | None, str]:
    """``(the name in the tag *text* begins with, the text without it)``; ``(None, text)`` where it begins with none."""
    if (tags := _TAGS.match(text)) is None:
        return None, "" if _CUT_OFF.fullmatch(text) else text
    before = text[: len(text) - len(text.lstrip())]  # the blank line upstream puts between an answer and the one before
    rest = text[tags.end():]
    return _FIRST.match(text)[1].lower(), before + rest if rest else ""


class _FaceHold(HandoffStreamHold):
    """Upstream's hold of an answer's start, which waits for the tag first and puts the face on the first words."""

    def __init__(self, names: Sequence[str], turn_runner: Any) -> None:
        self.names, self.face = frozenset(names), None
        #: The turn whose chat is told, its way to tell it, and the face it was not told yet.
        self._turn = None if turn_runner is None or turn_runner._ctx.mute_notification_reply else turn_runner
        self._publish, self._owed = getattr(self._turn, "_publish_execution", None), None
        super().__init__()

    def reset(self) -> None:
        super().reset()
        self._start: str | None = ""

    def feed(self, text: str) -> str:
        if self._passing:  # every word after the start
            return text
        if self._start is None:
            return super().feed(text)
        self._start += text
        # MUTATION: hold until a line ends and test_a_reply_waits_only_for_what_may_be_a_tag waits for its words.
        if _MAYBE.fullmatch(self._start):
            return ""
        return super().feed(self._begun())

    def release(self) -> str:
        if self._start:
            self._held += self._begun()
        return super().release()

    def _begun(self) -> str:
        (name, text), self._start = take_off(self._start or ""), None
        self.face = self._owed = self.known(name)
        if self._turn is not None:
            # In place for one piece: no word after it meets any of this.
            self._turn._publish_execution = self._with_the_face
        return text

    def known(self, name: str | None) -> str:
        return name if name in self.names else NEUTRAL

    def _with_the_face(self, event: str, payload: dict[str, Any]) -> Any:
        if event != "message.delta" or payload.get("text") is None or self._turn is None:
            return self._publish(event, payload)
        face, self._owed = self._owed, None
        self._turn._publish_execution = self._publish
        return self._publish(event, {**payload, "face": face} if face else payload)

    def saved(self, name: str | None) -> str:
        """The face of a whole answer. Where no stream brought it, the chat is told now, by a piece without text."""
        face = self.known(name)
        if (self._owed or self.face != face) and self._turn is not None:
            self._turn._publish_execution = self._publish
            self._publish("message.delta", {"text": "", "face": face})
        self.face = self._owed = None
        return face


def _worn(agent: Any) -> _FaceHold | None:
    hold = getattr(agent, "_stream_handoff_hold", None)
    return hold if isinstance(hold, _FaceHold) else None


def wear_faces(agent: Any, names: Sequence[str], turn_runner: Any) -> None:
    """For the turn that begins: *agent*'s answers begin with one of *names*, and its chat is told each answer's face with
    the first words of it (``face`` on that ``message.delta``). No names: nothing is put on the agent."""
    if _worn(agent) is not None:  # a kept agent's, from the turn before
        for name in ("_stream_handoff_hold", "_strip_think_blocks", "_build_assistant_message"):
            delattr(agent, name)
    if not names:
        return
    _copies_wear_them_too()
    hold = _FaceHold(names, turn_runner)
    strip, build = agent._strip_think_blocks, agent._build_assistant_message

    def strip_and_take_off(content: Any) -> str:
        return take_off(strip(content))[1]

    def build_with_face(assistant_message: Any, finish_reason: str) -> dict[str, Any]:
        message = build(assistant_message, finish_reason)
        from session_rules.turns import flatten_message_text

        name, _text = take_off(strip(flatten_message_text(getattr(assistant_message, "content", None))))
        if message.get("content"):
            _mark(message, hold.saved(name))
        return message

    agent._stream_handoff_hold = hold
    agent._strip_think_blocks, agent._build_assistant_message = strip_and_take_off, build_with_face


def _mark(message: dict[str, Any], face: str) -> None:
    message["display_metadata"] = {**(message.get("display_metadata") or {}), "face": face}


def keep_face(agent: Any, message: dict[str, Any], content: Any) -> Any:
    """*content* as it is saved; its face goes to ``display_metadata.face``, which no model is sent. Most answers were
    marked as they were built: this is for one that was stopped, and for those upstream saves by another way."""
    hold = _worn(agent)
    if hold is None or message.get("role") != "assistant" or not isinstance(content, str) or not content:
        return content
    name, text = take_off(content)
    if text and "face" not in (message.get("display_metadata") or {}):
        stopped = (message.get("display_metadata") or {}).get("interrupted")
        if name or stopped:
            _mark(message, hold.face if stopped and hold.face else hold.saved(name))
    return text


def reply_without_face(response_text: Any = None, session_id: str = "", **_context: Any) -> str | None:
    """``transform_llm_output``: the final answer where a tag is still on it, None (leave it) everywhere else."""
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    if _worn(agent) is None or session_id != agent.session_id or not isinstance(response_text, str):
        return None
    _name, text = take_off(response_text)
    return text if text != response_text else None


def _copies_wear_them_too() -> None:
    from agent import background_review

    build = background_review.build_cache_parity_fork
    if hasattr(build, "__wrapped__"):
        return

    @functools.wraps(build)
    def build_wearing(agent: Any, *args: Any, **kwargs: Any) -> Any:
        built = build(agent, *args, **kwargs)
        # MUTATION: leave it out and test_the_person_gets_the_face_and_never_its_tag reads one from /btw.
        if (hold := _worn(agent)) is not None:
            wear_faces(built[0], sorted(hold.names), None)
        return built

    background_review.build_cache_parity_fork = build_wearing
