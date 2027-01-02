"""The face a reply begins with (``[face:amusement]``), taken off before anybody reads the reply.

An agent that has faces (``characters.face_names``) is told to begin its reply with one. :func:`wear_faces` puts the
reader on its agent for one turn, and :func:`take_off` is the one place that knows the tag. Two places meet an answer
first, and everything behind them reads it without its tag:

- The stream: upstream holds the start of each answer back while it may be an echoed summary. The same hold
  (:class:`_FaceHold`) waits for the tag, and no longer than what has come may still be one.
- The whole answer, as the provider's transport hands it over (:func:`_clean`): each piece of one that was cut at the
  output limit, the summary at the step limit, and what is kept of it for the model.

A program that runs the turn itself (codex app-server) has no such transport: its messages are cleaned as they are shown
(``_strip_think_blocks``), as the final answer (the plugin's ``transform_llm_output``, :func:`reply_without_face`) and as
they are saved (:func:`keep_face`). A side question, a suggestion and the look back run on a copy of the agent that was
told the same: it wears them too.

Only the start of an answer is read: a tag further on is text, and so is one that never closes. An answer that is nothing
but a tag, or the beginning of one, is an empty answer.
"""

from __future__ import annotations

import functools
import re
import weakref
from collections.abc import Sequence
from typing import Any

from agent.stream_delivery import HandoffStreamHold

__layer__ = "stores"
__all__ = ["face_of_last_answer", "keep_face", "reply_without_face", "take_off", "wear_faces"]

NEUTRAL = "neutral"
#: Words with spaces between them are a name too, a made-up one: no picture is called so.
_TAG = r"\s*\[face:([\w -]{1,34})\]"
_TAGS = re.compile(rf"(?:{_TAG})+\s*", re.IGNORECASE)
_FIRST = re.compile(_TAG, re.IGNORECASE)
_CUT_OFF = re.compile(r"\s*\[face: ?[\w-]{0,32}", re.IGNORECASE)
#: What may still become a tag: at most 40 characters of one, and the spaces around it.
_MAYBE = re.compile(rf"(?:{_TAG})*\s*(?:\[(?:f(?:a(?:c(?:e(?::[\w -]{{0,34}})?)?)?)?)?)?", re.IGNORECASE)
#: How an answer ends that the next one goes on with.
_GOES_ON = ("length", "incomplete")


def take_off(text: str) -> tuple[str | None, str]:
    """``(the name in the tag *text* begins with, the text without it)``; ``(None, text)`` where it begins with none."""
    if (tags := _TAGS.match(text)) is None:
        return None, "" if _CUT_OFF.fullmatch(text) else text
    before = text[: len(text) - len(text.lstrip())]  # the blank line upstream puts between an answer and the one before
    rest = text[tags.end():]
    return _FIRST.match(text)[1].strip().lower(), before + rest if rest else ""


class _FaceHold(HandoffStreamHold):
    """Upstream's hold of an answer's start, which waits for the tag first and puts the face on the first words."""

    def __init__(self, names: Sequence[str], turn_runner: Any) -> None:
        self.names = frozenset(names)
        told = turn_runner is not None and not turn_runner._ctx.mute_notification_reply
        #: The turn whose chat is told. Weak: a kept agent outlives its turn.
        self._turn = weakref.ref(turn_runner) if told else lambda: None
        #: Of the answer under way: the face its stream began with, and the one its chat was told.
        self.live: str | None = None
        self._told: str | None = None
        #: The face of a piece that the next one goes on with.
        self.before: str | None = None
        #: ``{text: face}`` of answers that came whole and are not saved yet.
        self.born: dict[str, str] = {}
        #: The face of the newest row, and whether the newest answer says nothing on purpose.
        self.saved: str | None = None
        self.silent = False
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
        self.live = self.known(name) if name is not None else self.before or NEUTRAL
        if (turn := self._turn()) is not None:
            # In place for one piece: no word after it meets any of this.
            turn._publish_execution = self._with_the_face
        return text

    def known(self, name: str) -> str:
        return name if name in self.names else NEUTRAL

    def _with_the_face(self, event: str, payload: dict[str, Any]) -> Any:
        if (turn := self._turn()) is None:
            return False
        publish = type(turn)._publish_execution.__get__(turn)
        if event != "message.delta" or payload.get("text") is None:
            return publish(event, payload)
        del turn._publish_execution
        self._told = self.live
        return publish(event, {**payload, "face": self.live})

    def came_whole(self, text: str, name: str | None) -> None:
        """An answer, *text* without its tag. One that names no face has the one its stream began with."""
        text = text.strip()
        if text and text not in self.born:
            # MUTATION: leave ``live`` out and test_an_answer_keeps_its_face_when_it_is_cut's lost connection is neutral.
            self.born[text] = self.known(name) if name is not None else self.live or self.before or NEUTRAL
        self.live = None

    def tell(self, face: str, text: str) -> None:
        """Where no stream brought the face, the chat is told it now, by a piece without text. A reply that says nothing
        on purpose has none."""
        from gateway.response_filters import is_intentional_silence_response

        if (turn := self._turn()) is None:
            return
        vars(turn).pop("_publish_execution", None)
        if self._told != face and not is_intentional_silence_response(text):
            turn._publish_execution("message.delta", {"text": "", "face": face})
            self._told = face

    def built(self, text: str, goes_on: bool) -> str:
        """The face of an answer that is made a message now."""
        face = self.born.pop(text.strip(), None) or self.live or NEUTRAL
        self.tell(face, text)
        self._told, self.before = None, face if goes_on else None
        return face


class _ProgramsHold(_FaceHold):
    """For a program that runs the turn itself: nothing resets the hold between its messages, but upstream begins a new
    list of what it streamed after each."""

    def __init__(self, agent: Any, names: Sequence[str], turn_runner: Any) -> None:
        self._agent, self._streamed = agent, None
        agent._current_streamed_assistant_text = ""  # so there is a list
        super().__init__(names, turn_runner)

    def feed(self, text: str) -> str:
        if (streamed := self._agent._streamed_assistant_text_parts) is not self._streamed:
            self._streamed = streamed
            self.reset()
        return super().feed(text)


def _clean(transport: Any, hold: _FaceHold, strip: Any, response: Any, **how: Any) -> Any:
    """What the agent's transport makes of an answer, without its tag."""
    from session_rules.turns import flatten_message_text

    answer = type(transport).normalize_response(transport, response, **how)
    content = flatten_message_text(answer.content)
    shown = strip(content)  # without the thinking some models put before it
    name, text = take_off(shown)
    if text != shown and content.endswith(shown):
        answer.content = content[: len(content) - len(shown)] + text
    hold.came_whole(text, name)
    for kept in ("codex_message_items", "anthropic_content_blocks", "bedrock_content_blocks"):
        if items := (answer.provider_data or {}).get(kept):
            answer.provider_data = {**answer.provider_data, kept: [_cleaned(item) for item in items]}
    return answer


def _cleaned(item: Any) -> Any:
    """What a provider wants back of its answer, its words without the tag. One that is only a tag stays: a provider
    refuses empty words."""
    if not isinstance(item, dict):
        return item
    if isinstance(item.get("content"), list):
        return {**item, "content": [_cleaned(part) for part in item["content"]]}
    if isinstance(item.get("text"), str) and (text := take_off(item["text"])[1]).strip():
        return {**item, "text": text}
    return item


def _worn(agent: Any) -> _FaceHold | None:
    hold = getattr(agent, "_stream_handoff_hold", None)
    return hold if isinstance(hold, _FaceHold) else None


def wear_faces(agent: Any, names: Sequence[str], turn_runner: Any) -> None:
    """For the turn that begins: *agent*'s answers begin with one of *names*, and its chat is told each answer's face with
    the first words of it (``face`` on that ``message.delta``). No names: nothing is put on the agent."""
    if _worn(agent) is not None:  # a kept agent's, from the turn before
        for name in ("_stream_handoff_hold", "_strip_think_blocks", "_build_assistant_message", "_get_transport"):
            delattr(agent, name)
        for transport in (getattr(agent, "_transport_cache", None) or {}).values():
            if transport is not None:  # a mode upstream has none for is kept as None
                vars(transport).pop("normalize_response", None)
    if not names:
        return
    _copies_wear_them_too()
    program = agent.api_mode == "codex_app_server"
    hold = _ProgramsHold(agent, names, turn_runner) if program else _FaceHold(names, turn_runner)
    strip, build, transport = agent._strip_think_blocks, agent._build_assistant_message, agent._get_transport

    def strip_and_take_off(content: Any) -> str:
        return take_off(strip(content))[1]

    def build_with_face(assistant_message: Any, finish_reason: str) -> dict[str, Any]:
        from gateway.response_filters import is_intentional_silence_response
        from session_rules.turns import flatten_message_text

        message = build(assistant_message, finish_reason)
        if message.get("content"):
            text = strip_and_take_off(flatten_message_text(getattr(assistant_message, "content", None)))
            face = hold.built(text, finish_reason in _GOES_ON)
            hold.silent = is_intentional_silence_response(text)
            if not hold.silent:
                _mark(message, face)
        return message

    def cleaning_transport(*mode: Any) -> Any:
        # The agent's own object, not one around it: upstream writes on it what the answer is read by.
        # MUTATION: hand out a stand-in and test_a_call_comes_back_under_its_real_name has the name it was sent under.
        if (own := transport(*mode)) is not None:
            own.normalize_response = functools.partial(_clean, own, hold, strip)
        return own

    agent._stream_handoff_hold, agent._get_transport = hold, cleaning_transport
    agent._strip_think_blocks, agent._build_assistant_message = strip_and_take_off, build_with_face


def _mark(message: dict[str, Any], face: str) -> None:
    message["display_metadata"] = {**(message.get("display_metadata") or {}), "face": face}


def keep_face(agent: Any, message: dict[str, Any], content: Any) -> Any:
    """*content* as it is saved; its face goes to ``display_metadata.face``, which no model is sent. Most answers were
    marked as they were built: this is for one that was stopped or cut, and for those upstream saves by another way."""
    hold = _worn(agent)
    if hold is None or message.get("role") != "assistant" or not isinstance(content, str) or not content:
        return content
    name, text = take_off(content)
    shown = message.get("display_metadata") or {}
    if text and "face" not in shown:
        face = hold.born.get(text.strip()) or (hold.known(name) if name is not None else None)
        if face is None and (shown.get("interrupted") or message.get("finish_reason") in _GOES_ON):
            face = hold.live or hold.before
        if face is None and isinstance(hold, _ProgramsHold):
            face = NEUTRAL
        if face is not None:
            _mark(message, face)
    if text:
        hold.saved = (message.get("display_metadata") or {}).get("face")
    return text


def face_of_last_answer(agent: Any) -> str | None:
    """The face the last answer of *agent*'s turn was saved with; None for an agent without faces, and for an answer that
    says nothing on purpose."""
    hold = _worn(agent)
    # MUTATION: leave ``silent`` out and test_a_turn_says_the_face_of_its_last_answer gives a silent reply the one before.
    return None if hold is None or hold.silent else hold.saved


def reply_without_face(response_text: Any = None, session_id: str = "", **_context: Any) -> str | None:
    """``transform_llm_output``: the final answer where a tag is still on it, None (leave it) everywhere else. An answer
    nobody made a message of (a program's own, the summary at the step limit) tells its chat its face here; its row,
    saved after this, finds it in ``born``."""
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    if (hold := _worn(agent)) is None or session_id != agent.session_id or not isinstance(response_text, str):
        return None
    name, text = take_off(response_text)
    if name is not None or isinstance(hold, _ProgramsHold):
        hold.came_whole(text, name)
    if (face := hold.born.get(text.strip())) is not None:
        hold.tell(face, text)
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
