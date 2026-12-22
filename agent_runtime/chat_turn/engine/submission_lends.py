"""What Eternia lends ONE message's turn beside its words on upstream's session authority: the skills picked in the
composer and the course grant (``turn_secrets``' ``course_credential``).

``prompt.submit`` stores all it carries, so neither may ride it. Eternia hands them to the owner process first
(``plugin.eternia-harness.submission.lend``), naming the chat and the submission; they stay in this registration's
memory, never in a file, an event or a log, until the turn that answers the submission takes them. Lending nothing
takes a lend back (a cancelled message); a grant nobody takes stops working at its own expiry.

A grant that is gone leaves the turn without one, and the course tools refuse. Skills that are gone refuse the turn:
a message with skills is submitted under a :data:`SKILLS_PREFIX` id, so an owner restarted in between knows.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator

from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError

__layer__ = "lanes"
__all__ = ["PickedSkillsUnread", "SKILLS_PREFIX", "SubmissionLends", "lent_skill_prompt", "read_and_stored"]

#: The submission id of a message whose skills were lent starts with this.
SKILLS_PREFIX = "skills:"


class PickedSkillsUnread(ProfileRunnerError):
    """The turn is refused: it would have run as if the picked skills had been read. ``notice`` tells the person."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.notice = {"code": "picked_skills_unread", "title": text, "text": text}


class SubmissionLends:
    """Per plugin registration: ``(session id, submission id)`` -> ``(skills, course grant)``. ``read_skills`` and
    ``read_grant`` check what a lend carries and refuse it with their own reason (the features above this one)."""

    def __init__(self, read_skills: Callable[[Any], list[str]], read_grant: Callable[[Any], Any]) -> None:
        self._read_skills, self._read_grant = read_skills, read_grant
        self._lock, self._held = threading.Lock(), {}

    def lend(self, params, *, session_id=None, **_):
        """RPC ``{session_id, submission_id, skills?, course_credential?}``; the later lend of one submission wins."""
        submission_id = params.get("submission_id")
        if not session_id or not isinstance(submission_id, str) or not submission_id:
            raise ValueError("submission.lend names the session and the submission it lends to")
        raw = params.get("course_credential")
        skills, grant = self._read_skills(params.get("skills")), None if raw is None else self._read_grant(raw)
        if skills and not submission_id.startswith(SKILLS_PREFIX):
            raise ValueError(f"a submission that lends skills has an id starting with {SKILLS_PREFIX!r}")
        with self._lock:
            for key, (names, held) in list(self._held.items()):
                if held is not None and held.is_expired():
                    self._held[key] = (names, None)
            self._held.pop((session_id, submission_id), None)
            if skills or grant is not None:
                self._held[session_id, submission_id] = (skills, grant)
        return {"lent": bool(skills or grant is not None)}

    @contextmanager
    def turn(self, session_id: str, submission_ids: list[str]) -> Iterator[list[str]]:
        """Takes what was lent to the submissions this turn answers: yields their skills, joined, and holds their
        course grant for the block. Grants for different courses hold none: one message's never covers another's."""
        from agent_runtime.chat_turn.engine import turn_secrets

        with self._lock:
            taken = {sid: self._held.pop((session_id, sid), ([], None)) for sid in submission_ids}
        if any(sid.startswith(SKILLS_PREFIX) and not skills for sid, (skills, _grant) in taken.items()):
            raise PickedSkillsUnread("The skills picked for this message were lost when the agent engine restarted, "
                                     "so it was not answered. Pick them again and send it again.")
        grants = [grant for _skills, grant in taken.values() if grant is not None]
        one_course = len({grant.realm_id for grant in grants}) == 1
        secrets = {"course_credential": max(grants, key=lambda grant: grant.expires_at)} if one_course else {}
        with turn_secrets.bound(submission_ids[0] if submission_ids else "", secrets):
            yield list(dict.fromkeys(name for skills, _grant in taken.values() for name in skills))


def lent_skill_prompt(skills: list[str], session_id: str) -> str:
    """The lent ``skills``' text for the turn's own message, read inside the agent's skill scope."""
    if not skills:
        return ""
    from agent.skill_commands import build_preloaded_skills_prompt

    prompt, _loaded, missing = build_preloaded_skills_prompt(skills, task_id=session_id)
    if missing:
        raise PickedSkillsUnread("These skills picked for this message could not be loaded, so it was not answered: "
                                 f"{', '.join(missing)}.")
    return "\n\n" + prompt


def read_and_stored(message: str | list, tail: str, typed: Any) -> tuple[Any, Any]:
    """``(what the model reads, what the chat keeps)``: ``message`` with ``tail`` after it, and the words as they were
    ``typed`` (None: ``message`` is those words). A message with pictures is a list of parts whose first text ends in
    the pictures' paths, which its row keeps; a plain ``typed`` would leave that whole list, added text and all."""
    if isinstance(message, str):
        return message + tail, message if typed is None else typed
    from agent.image_routing import split_image_notes

    stored = message
    if isinstance(typed, str) and message and message[0].get("type") == "text":
        text = message[0]["text"]
        stored = [{**message[0], "text": typed + text[len(split_image_notes(text)[0]):]}, *message[1:]]
    elif typed is not None:
        stored = typed
    return [*message, {"type": "text", "text": tail}] if tail else message, stored
