"""The questions that wait for a person (MC-A-QUESTION-THE-CHAT-MOVED-PAST-STILL-WAITS-FOR-YOUR-ANSWER): those a chat's
session owner holds open, and those its last unwatched turns ended with. A question of the second kind is not waiting any
more once a turn runs in its chat or the person went on with the same agent in another chat.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from agent_runtime.vocabulary import NotFound

__layer__ = "stores"
__all__ = ["open_clarify_tickets"]

logger = logging.getLogger(__name__)


def open_clarify_tickets(*, strict: bool = False, work: Any = None) -> list[dict[str, Any]]:
    """Every open question that still waits (:func:`_owner_tickets`). ``work``: the owner's own answer, when the caller
    has it. ``strict``: an owner that cannot be read raises, for
    a reader that must not call a short list complete."""

    try:
        return _owner_tickets(work=work)
    except Exception as exc:
        if strict:
            raise OSError("the session owner's open questions could not be read") from exc
        logger.warning("the session owner's open questions could not be read", exc_info=True)
        return []


def _owner_tickets(session_id: str | None = None, *, work: Any = None) -> list[dict[str, Any]]:
    """The questions waiting on the session owner (in ``session_id`` alone when named), asked of it only while it says a
    chat waits for a person. The token is the prompt id ``clarify.respond`` takes. And those its last unwatched turns
    ended with (a schedule, Work), whose token is the turn's submission id: the chat's next message answers one."""

    from agent_runtime.turn_requests import authority_client
    from agent_runtime.store import owner_work

    work = work or owner_work()
    if not work.answered:
        # MUTATION: go on and an owner that does not answer reads as no question open.
        raise OSError("the session owner does not say what waits")
    # MUTATION: leave these out and test_an_unattended_question waits in no list.
    return _left_open(session_id, work.chats) + [{"clarify_token": prompt["prompt_id"], "chat_session_id": chat.session_id,
             "question": prompt["question"], "choices": prompt["choices"]}
            for chat in work.chats if chat.waiting and session_id in (None, chat.session_id)
            for prompt in authority_client.AuthorityClient().prompts(chat.home, chat.session_id)
            if prompt["kind"] == "clarify"]


def _left_open(session_id: str | None, working: Any) -> list[dict[str, Any]]:
    """The question of each chat (of ``session_id`` alone when named) whose last turn on the session owner, one nobody
    watched, ended with one (``authority_turn_facts`` writes a line a turn). None is open once a turn runs in its chat,
    a person skipped it (the newest line then names no question), the person wrote since in the chat its agent has now, or the agent is gone."""

    from agent_runtime.store import owner_homes

    busy, found = {chat.session_id for chat in working}, []
    for path in (path for home in owner_homes() for path in (home / "turn_facts").glob("*.jsonl")):
        if session_id not in (None, path.stem) or path.stem in busy:
            continue
        asked_at, line = _newest_turn(path)
        asked, agent = line.get("clarify_request"), line.get("persona_instance_id")
        if not isinstance(asked, dict) or not agent:
            continue
        try:
            now = _chat_of(agent)
        except (NotFound, FileNotFoundError):
            continue
        # MUTATION: skip this and test_an_unattended_question still waits when the person went on in another chat.
        if now and now != path.stem:
            ended, newest = _newest_turn(path.with_name(f"{now}.jsonl"))
            if ended > asked_at and (newest.get("origin") or {}).get("kind") == "user":
                continue
        found.append({"clarify_token": line["submission_id"], "chat_session_id": path.stem,
                      "persona_instance_id": agent, "question": asked.get("question"),
                      "choices": list(asked.get("choices") or []), "created_at": asked_at})
    return found


def _newest_turn(path: Any) -> tuple[float, dict[str, Any]]:
    """When the chat's facts file was last written and its last line; ``(0.0, {})`` for a chat that has none."""

    try:
        held = path.stat()
        return held.st_mtime, _last_line(path, held.st_mtime_ns, held.st_size)
    except FileNotFoundError:  # its chat ran no turn here, or was just deleted
        return 0.0, {}


@lru_cache(maxsize=4096)
def _last_line(path: Any, _written: int, size: int) -> dict[str, Any]:
    """Read once per write; ``{}`` when it does not read."""

    with path.open("rb") as held:
        held.seek(max(0, size - 65536))
        rows = held.read().splitlines()
    try:
        line = json.loads(rows[-1])
    except (ValueError, IndexError):
        return {}
    return line if isinstance(line, dict) else {}


def _chat_of(instance_id: str) -> str:
    """The chat the agent has now."""

    from agent_runtime.agents import PersonaInstanceStore

    return str(PersonaInstanceStore().get(instance_id).default_chat_session_id or "")
