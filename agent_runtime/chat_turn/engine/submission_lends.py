"""What Eternia lends ONE message's turn beside its words on upstream's session authority: the skills picked in the
composer, the text an app surface adds for the model, and the course grant (``turn_secrets``' ``course_credential``).

``prompt.submit`` stores all it carries, so the grant may not ride it, and it has no key for skills; its ``api_text``
replaces the message after a picture's note was added to it, which loses the picture, and is stored. Eternia hands them
to the owner process first (``plugin.eternia-harness.submission.lend``), naming the chat and the submission; they stay in
this registration's memory until the turn that answers the submission takes them. Lending nothing takes a lend back (a
cancelled message); a grant nobody takes stops working at its own expiry.

A grant that is gone leaves the turn without one, and the course tools refuse. Skills or added text that are gone
refuse the turn: a message with either is submitted under a :data:`LENT_PREFIX` id, so an owner restarted in between
knows.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator

from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError

__layer__ = "lanes"
__all__ = ["LENT_PREFIX", "LendUnread", "SubmissionLends", "add_turn_text", "lent_text"]

#: The submission id of a message that was lent skills or added text starts with this.
LENT_PREFIX = "lent:"
#: The added text's cap, the one ``runtime.chat.message``'s ``surface_prompt`` has.
MAX_ADDED_TEXT = 4000
_NOTHING = ([], "", None)


class LendUnread(ProfileRunnerError):
    """The turn is refused: it would have run as if what was lent had been read. ``notice`` tells the person."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.notice = {"code": "lend_unread", "title": text, "text": text}


class SubmissionLends:
    """Per plugin registration: ``(session id, submission id)`` -> ``(skills, added text, course grant)``.
    ``read_skills`` and ``read_grant`` check what a lend carries and refuse it with their own reason (the features
    above this one)."""

    def __init__(self, read_skills: Callable[[Any], list[str]], read_grant: Callable[[Any], Any],
                 lens_turn: Callable[..., Any] | None = None) -> None:
        self._read_skills, self._read_grant = read_skills, read_grant
        #: ``lens.lent_lens_turn``, for the policy door: it sits below Lens and cannot import it.
        self.lens_turn = lens_turn
        self._lock, self._held = threading.Lock(), {}

    def lend(self, params, *, session_id=None, **_):
        """RPC ``{session_id, submission_id, skills?, model_text?, course_credential?}``; the later lend of one
        submission wins."""
        submission_id, text = params.get("submission_id"), params.get("model_text") or ""
        if not session_id or not isinstance(submission_id, str) or not submission_id or not isinstance(text, str):
            raise ValueError("submission.lend names the session and the submission it lends to; model_text is text")
        if len(text) > MAX_ADDED_TEXT:
            raise ValueError(f"model_text is longer than {MAX_ADDED_TEXT} characters")
        raw = params.get("course_credential")
        skills, grant = self._read_skills(params.get("skills")), None if raw is None else self._read_grant(raw)
        if (skills or text) and not submission_id.startswith(LENT_PREFIX):
            raise ValueError(f"a submission that is lent skills or text has an id starting with {LENT_PREFIX!r}")
        with self._lock:
            for key, (names, added, held) in list(self._held.items()):
                if held is not None and held.is_expired():
                    self._held[key] = (names, added, None)
            self._held.pop((session_id, submission_id), None)
            if skills or text or grant is not None:
                self._held[session_id, submission_id] = (skills, text, grant)
                return {"lent": True}
        return {"lent": False}

    @contextmanager
    def turn(self, session_id: str, submission_ids: list[str]) -> Iterator[tuple[list[str], str]]:
        """Takes what was lent to the submissions this turn answers: yields their skills and added texts, joined, and
        holds their course grant for the block. Grants for different courses hold none: one message's never covers
        another's."""
        from agent_runtime.chat_turn.engine import turn_secrets

        with self._lock:
            taken = {sid: self._held.pop((session_id, sid), _NOTHING) for sid in submission_ids}
        if any(sid.startswith(LENT_PREFIX) and not (skills or text) for sid, (skills, text, _grant) in taken.items()):
            raise LendUnread("What was added to this message was lost when the agent engine restarted, so it was not "
                             "answered. Send it again.")
        grants = [grant for _skills, _text, grant in taken.values() if grant is not None]
        one_course = len({grant.realm_id for grant in grants}) == 1
        secrets = {"course_credential": max(grants, key=lambda grant: grant.expires_at)} if one_course else {}
        with turn_secrets.bound(submission_ids[0] if submission_ids else "", secrets):
            yield (list(dict.fromkeys(name for skills, _text, _grant in taken.values() for name in skills)),
                   "\n\n".join(text for _skills, text, _grant in taken.values() if text))


def lent_text(skills: list[str], added: str, session_id: str) -> str:
    """What the model reads after the message: the ``added`` text, then the ``skills``, read inside the agent's
    skill scope."""
    parts = [added]
    if skills:
        from agent.skill_commands import build_preloaded_skills_prompt

        prompt, _loaded, missing = build_preloaded_skills_prompt(skills, task_id=session_id)
        if missing:
            raise LendUnread("These skills picked for this message could not be loaded, so it was not answered: "
                             f"{', '.join(missing)}.")
        parts.append(prompt)
    return "".join("\n\n" + part for part in parts if part)


def add_turn_text(request: Any, *, session_id: Any = None, api_mode: Any = None, **_context: Any) -> dict | None:
    """The provider kwargs with the running persona turn's added text after the person's message, or None. Only the
    request carries it: no row, sidecar, log or later turn has it. ``request`` is never mutated."""
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    text = getattr(agent, "_turn_added_text", "")
    if not text or session_id != agent.session_id:  # a subagent's request is not the persona's
        return None
    key = "input" if isinstance(request.get("input"), list) else "messages"
    messages = request.get(key) or []
    for index in range(len(messages) - 1, -1, -1):
        content = messages[index].get("content") if messages[index].get("role") == "user" else None
        if isinstance(content, str):
            content = content + "\n\n" + text
        elif isinstance(content, list) and not any(
                part.get("type") == "tool_result" or "toolResult" in part for part in content):
            kind = {} if api_mode == "bedrock_converse" else {"type": "input_text" if key == "input" else "text"}
            content = [*content, {**kind, "text": text}]
        else:
            continue
        agent._turn_added_text_sent = True
        return {**request, key: [*messages[:index], {**messages[index], "content": content}, *messages[index + 1:]]}
    return None
