"""Whether a chat's open question still waits for the operator (MC-A-QUESTION-THE-CHAT-MOVED-PAST-STILL-WAITS-FOR-YOUR-ANSWER).

The state is the turn journal's and nothing else: the asking turn's record keeps
``auxiliary_result.clarify = {question, choices}`` (``chats.sessions.auxiliary_chat``), and a question waits
in a chat while that record is the chat's NEWEST turn and carries no ``dismissed_at`` mark
(``runtime.chat.clarify.dismiss`` writes it). Any later turn in the chat is the answer, so there is nothing to
settle. The question's ``clarify_token`` is the asking turn's ``client_message_id``.

A question is also not waiting once the operator moved on in ANOTHER chat with the same agent: seen
2026-11-20, a lead's question asked at 13:14 in one chat kept Home's "Waiting for your answer" six hours after
the owner started a new chat with that agent at 15:30 and worked there.

That rule, read off the runtime's own records and never written: a question has been moved past
when its agent's current chat (``default_chat_session_id``, repointed by every committed turn) is
another chat where a turn somebody sent started after the question was asked. A turn the runtime
delivered there on its own (an agent request's answer, a background completion) is not the operator moving
on, so it does not count. Answering still binds by token; the question stops being reported as waiting.
Every reader of "is a question waiting in this chat" asks :func:`waiting_clarify_ticket`.

With chats on the session owner the owner's questions are the only ones that wait: nothing answers an old one in the
journal any more (``chats``' ``waited_messages`` shows it once).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime
from functools import lru_cache
from typing import Any

from agent_runtime.vocabulary import NotFound, safe_assignment_text

__layer__ = "stores"
__all__ = [
    "clarify_asking_turn", "clarify_question_moved_past", "dismiss_clarify_turn", "dismissal_note",
    "open_clarify_tickets", "waiting_clarify_question", "waiting_clarify_ticket",
]

logger = logging.getLogger(__name__)

#: The write refusal's kind (the verb's own ``error_kind``, not a ``ChatErrorKind``).
_STORE_UNAVAILABLE = "clarify_store_unavailable"

#: Turn ids the runtime mints for what it delivers into a chat by itself:
#: ``agent_chat_dispatch.local.delivery_client_message_id`` and the background-completion
#: forge.
_RUNTIME_DELIVERED = ("dispatch-delivery-", "bg-completion-")


def _ticket(record: dict[str, Any] | None, session_id: str | None = None, *, dismissed: bool = False) -> dict[str, Any] | None:
    """The waiting question a journal record asks, as ``{clarify_token, chat_session_id, question, choices,
    persona_instance_id, requested_by, created_at}``, else None (no question, or it was dismissed and ``dismissed``
    is not asked for)."""

    clarify = ((record or {}).get("auxiliary_result") or {}).get("clarify")
    if not isinstance(clarify, dict) or not clarify.get("question") or (clarify.get("dismissed_at") and not dismissed):
        return None
    return {
        "clarify_token": record["client_message_id"],
        "chat_session_id": session_id or record.get("session_id") or record.get("root_chat_session_id"),
        "persona_instance_id": record.get("persona_instance_id"),
        "requested_by": record.get("requested_by"),
        "question": clarify["question"],
        "choices": list(clarify.get("choices") or []),
        # When it was asked: the turn's settle (the question leaves with the reply).
        "created_at": _stamp_seconds(record.get("ended_at") or record.get("updated_at")),
    }


def waiting_clarify_ticket(chat_session_id: str | None) -> dict[str, Any] | None:
    """The chat's open question while it still waits, else None: its newest turn asked one, undismissed. ``OSError``
    when the session owner does not say."""

    from agent_runtime.install_roots import session_owner_chats

    if session_owner_chats():
        # MUTATION: read the journal here and a question of before the switch waits for good.
        try:
            return next(iter(_owner_tickets(chat_session_id)), None)
        except Exception as exc:
            raise OSError("the session owner's open question could not be read") from exc
    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import newest_mission_chat_turn_record

    ticket = _ticket(newest_mission_chat_turn_record(session_id=chat_session_id), chat_session_id)
    if ticket is None or clarify_question_moved_past(ticket):
        return None
    return ticket


def open_clarify_tickets(*, strict: bool = False) -> list[dict[str, Any]]:
    """Every chat's open question that still waits (:func:`waiting_clarify_ticket`'s rule, one journal walk), or, with
    chats on the session owner, those it holds (:func:`_owner_tickets`).

    ``strict``: a journal file or an owner that cannot be read raises, for a reader that must not call a short list
    complete."""

    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import newest_turn_record_per_chat
    from agent_runtime.install_roots import session_owner_chats

    # MUTATION: walk the journal whatever the switch says and test_an_old_question's chat waits for ever.
    records = () if session_owner_chats() else newest_turn_record_per_chat(strict=strict)
    tickets = (_ticket(record) for record in records)
    waiting = [ticket for ticket in tickets if ticket is not None and not clarify_question_moved_past(ticket)]
    try:
        return waiting + _owner_tickets()
    except Exception as exc:
        if strict:
            raise OSError("the session owner's open questions could not be read") from exc
        logger.warning("the session owner's open questions could not be read", exc_info=True)
        return waiting


def _owner_tickets(session_id: str | None = None) -> list[dict[str, Any]]:
    """The questions waiting on the session owner (in ``session_id`` alone when named), asked of it only while it says a
    chat waits for a person. The token is the prompt id ``clarify.respond`` takes. And those its last unwatched turns
    ended with (a schedule, Work), whose token is the turn's submission id: the chat's next message answers one."""

    from agent_runtime.chat_turn.engine import authority_client
    from agent_runtime.install_roots import session_owner_chats
    from agent_runtime.store import owner_work

    work = owner_work()
    if not work.answered and session_owner_chats():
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
    the person wrote since in the chat its agent has now (:func:`clarify_question_moved_past`), or the agent is gone."""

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


def clarify_asking_turn(clarify_token: str | None) -> dict[str, Any] | None:
    """The question whose asking turn's ``client_message_id`` is *clarify_token*, as
    :func:`waiting_clarify_ticket` shapes it (whether it still waits is not asked), else None."""

    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import turn_record_by_client_message_id

    record = turn_record_by_client_message_id(clarify_token)
    return _ticket(record, dismissed=True)


def dismiss_clarify_turn(
    chat_session_id: str, clarify_token: str, *, authorize: Callable[[], str | None] | None = None,
) -> tuple[str, dict[str, Any] | None]:
    """Close the question *clarify_token* names in *chat_session_id*: ``(outcome, the asking turn's question)``.

    Writes ``clarify.dismissed_at`` onto the asking turn's journal record (``transition_mission_chat_turn`` to its
    own state, which carries metadata). Outcomes: ``dismissed``, ``already_dismissed`` (the question carries the
    mark), ``already_answered`` (a later turn is the chat's newest), ``unknown_ticket`` (no such question). The
    question dict is :func:`waiting_clarify_ticket`'s shape, plus ``dismissed_at`` in epoch seconds once dismissed.

    A refusal answers its ``error_kind`` as the outcome, with ``{"error": text}`` (and ``reason``): ``invalid_request``
    (no chat or token), ``foreign_chat_session`` (``authorize`` named a reason the caller may not act in this chat, or
    the question was asked in another chat), ``clarify_store_unavailable`` (the journal did not take the write)."""

    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind
    from agent_runtime.chat_turn.engine.mission_chat_turns.journal import transition_mission_chat_turn
    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import (
        mission_chat_turn_record, newest_mission_chat_turn_record, turn_record_by_client_message_id,
    )
    from agent_runtime.chat_turn.record.turn_states import MissionChatTurnPersistOutcome
    from agent_runtime.vocabulary import now_iso_micro, parse_iso_utc, safe_assignment_text

    def seconds(stamp: Any) -> float | None:
        parsed = parse_iso_utc(stamp)
        return parsed.timestamp() if parsed else None

    session = safe_assignment_text(chat_session_id, limit=240)
    token = safe_assignment_text(clarify_token, limit=240)
    if not session or not token:
        return ChatErrorKind.INVALID_REQUEST, {"error": "session_id and clarify_token are required"}
    if (reason := authorize() if authorize else None):
        return ChatErrorKind.FOREIGN_CHAT_SESSION, {"error": "chat root is not owned by this client scope",
                                                    "reason": reason}
    asking = mission_chat_turn_record(session_id=session, client_message_id=token)
    question = _ticket(asking, session, dismissed=True)
    if question is None:
        elsewhere = _ticket(turn_record_by_client_message_id(token), dismissed=True)
        if elsewhere:
            return ChatErrorKind.FOREIGN_CHAT_SESSION, {"error": "this question was asked in another chat"}
        return "unknown_ticket", None
    clarify = asking["auxiliary_result"]["clarify"]
    if clarify.get("dismissed_at"):
        return "already_dismissed", {**question, "dismissed_at": seconds(clarify["dismissed_at"])}
    # MUTATION: drop this arm and test_an_answered_question_is_not_dismissed reddens.
    if (newest_mission_chat_turn_record(session_id=session) or {}).get("client_message_id") != token:
        return "already_answered", question
    stamp = now_iso_micro()
    written = transition_mission_chat_turn(
        session_id=session, client_message_id=token, turn_id=asking["turn_id"], state=asking["state"],
        metadata={"auxiliary_result": {"clarify": {**clarify, "dismissed_at": stamp}}})
    if written is not MissionChatTurnPersistOutcome.PERSISTED:
        return _STORE_UNAVAILABLE, {"error": f"the turn journal did not take the dismissal ({written.name})"}
    return "dismissed", {**question, "dismissed_at": seconds(stamp)}


#: The dismissal note's question, bounded for the volatile tail.
_DISMISSAL_NOTE_QUESTION_LIMIT = 200


def dismissal_note(chat_session_id: str | None) -> str:
    """The one line the chat's next turn reads about a dismissed question, ``""`` for none.

    Stateless: the newest turn before the one running now asked a question and carries the ``dismissed_at`` mark.
    That turn is the newest only until the next one settles, so the line shows once."""

    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import newest_mission_chat_turn_record

    record = newest_mission_chat_turn_record(session_id=chat_session_id, settled=True)
    clarify = ((record or {}).get("auxiliary_result") or {}).get("clarify")
    if not isinstance(clarify, dict) or not clarify.get("dismissed_at"):
        return ""
    question = " ".join(str(clarify.get("question") or "").split())
    if len(question) > _DISMISSAL_NOTE_QUESTION_LIMIT:
        question = question[: _DISMISSAL_NOTE_QUESTION_LIMIT - 1].rstrip() + "…"
    asked = f' ("{question}")' if question else ""
    return (f"The operator dismissed your earlier question{asked} without answering it; "
            "do not wait for that answer.")


def waiting_clarify_question(ticket: dict[str, Any] | None) -> dict[str, Any] | None:
    """The waiting question a chat read names: ``{clarify_token, question, choices}``, else None.

    A question asked in a turn no client waited on (an agent request's reply the runtime delivered) reaches its
    chat only through this read."""

    if not ticket or not ticket.get("clarify_token") or not ticket.get("question"):
        return None
    return {"clarify_token": ticket["clarify_token"], "question": ticket["question"],
            "choices": [choice for choice in ticket.get("choices") or [] if isinstance(choice, str)]}


def clarify_question_moved_past(ticket: dict[str, Any]) -> bool:
    """True when the ticket's agent has since run a turn in another, now current, chat. Fail-safe:
    a record that cannot be read leaves the question waiting."""

    try:
        asked = float(ticket.get("created_at") or 0.0)
        instance_id = str(ticket.get("persona_instance_id") or "")
        if not asked or not instance_id:
            return False
        from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_records

        current = _chat_of(instance_id)
        if not current or current == str(ticket.get("chat_session_id") or ""):
            return False
        # The journal's own order key: a turn's start, else its settle time (``mission_chat_turn_records``).
        return any(_stamp_seconds(turn.get("started_at") or turn.get("updated_at")) > asked
                   and not str(turn.get("client_message_id") or "").startswith(_RUNTIME_DELIVERED)
                   for turn in mission_chat_turn_records(session_id=current))
    except Exception:
        return False


def _stamp_seconds(stamp: Any) -> float:
    try:
        return datetime.fromisoformat(str(stamp)).timestamp()
    except ValueError:
        return 0.0


def _clarify_token_chat(args) -> str:
    """The chat a presented ``clarify_token`` was asked in, else ``""`` (no token, binding off, or no such question).

    The token is the asking turn's ``client_message_id``; its journal record names the chat
    (:func:`clarify_asking_turn`). Only a turn that presents a
    token reads anything: the overwhelmingly common send costs nothing.

    **The token beats a conflicting ``session_id``.** Refusing would defeat the purpose: this binding exists
    precisely because agents are unreliable about session arguments, so a reply that echoes the token AND
    attaches a stale session id must still land correctly. **An unknown token degrades, it does not refuse**:
    the turn falls through to normal precedence."""

    from agent_runtime.runtime_config import mission_chat_clarify_token_binding

    token = safe_assignment_text(getattr(args, "clarify_token", None), limit=240)
    if not token or not mission_chat_clarify_token_binding():
        return ""
    return safe_assignment_text((clarify_asking_turn(token) or {}).get("chat_session_id"), limit=240) or ""
