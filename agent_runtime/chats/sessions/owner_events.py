"""What happens to a chat inside the session owner, told in the runtime's event log for the serve to hear.

The owner runs a chat's turn and holds its open prompts; the serve that lists chats, lights an agent and answers
webhooks is another process. The ``eternia-harness`` plugin's hooks call these in the owner, and each appends the
event the turn's engine in the serve appends for its own turns (``persona_chat.turn_*``, ``running_work.approval_*``),
marked :data:`FROM_OWNER` so the serve tells its listeners (``serve.socket.owner_activity``): events name chats and
prompts, never their text. A lost append is logged; it never touches the turn.

The hooks run around the model. A turn that ends before it (no model chosen, a refused key, a lend that is gone, a
reply stopped while it was prepared) reaches none of them, so :func:`told_when_it_ends` surrounds every message the
owner runs and tells the end nothing else told.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import Awaitable, Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_runtime.observability import A_CHATS, CANCELLED, FAILED, FINISHED, TURN, work_inside, work_opened
from agent_runtime.providers import AMBIGUOUS_400_FAILURE_REASONS
from agent_runtime.store import turn_name

__layer__ = "lanes"
__all__ = ["FROM_OWNER", "owner_prompt_opened", "owner_prompt_settled", "owner_turn_ended", "owner_turn_refused",
           "owner_turn_started", "told_when_it_ends"]

logger = logging.getLogger(__name__)

#: The payload mark of an event the owner wrote. No contract declares it, so no webhook carries it.
FROM_OWNER = "session_owner"


@dataclass
class _Execution:
    """One message the owner runs, shared with the threads its turn runs in. ``told_as``: the names its start was told
    under (:func:`_names`), for its end to say the same."""

    told_as: tuple[str, str] | None = None
    ended: bool = False
    an_agents: bool = False
    notice: Mapping[str, str] | None = None
    state: str = "interrupted"


_execution: ContextVar[_Execution | None] = ContextVar("owner_execution", default=None)

_ENDS = {"projected": FINISHED, "interrupted": CANCELLED, "failed": FAILED}  # how a turn's state is recorded

#: The failures that are no verdict of the provider on the request: it was busy, silent, or sent something unreadable.
_NOT_REFUSED = AMBIGUOUS_400_FAILURE_REASONS | {"timeout", "overloaded", "server_error", "incomplete_response", "unknown"}


def owner_turn_started(*, session_id: str = "", turn_id: str = "", **_hook: Any) -> None:
    """``pre_llm_call``: a turn of a chat began. A turn of the serve's own engine, a helper's and a side call's are
    not the owner's."""

    if _is_the_owners_turn(session_id):
        name, sent = names = _names(session_id, turn_id)
        if (execution := _execution.get()) is not None:
            execution.told_as, execution.ended = names, False
        _tell("persona_chat.turn_started", session_id, name, client_message_id=sent)


def owner_turn_ended(*, session_id: str = "", turn_id: str = "", completed: bool = False, interrupted: bool = False,
                     failure_class: str | None = None, failure_resets_at: float | None = None,
                     model: str | None = None, **_hook: Any) -> tuple[str, str] | None:
    """``on_session_end``: the turn left, by whatever exit; ``state`` is the turn records' own ended word. Its chat
    and agent, None for a turn that is not the owner's."""

    if not _is_the_owners_turn(session_id):
        return None
    execution = _execution.get() or _Execution()
    refused = failure_class is not None and failure_class not in _NOT_REFUSED
    state = "projected" if completed and not interrupted else "provider_refused" if refused else "interrupted"
    failure: dict[str, Any] = {}
    if refused:
        block = {"failure_reason": failure_class, "model": model, "reset_at": failure_resets_at}
        failure = {
            "refusal_class": "provider_refused", "provider_refusal": {k: v for k, v in block.items() if v is not None}}
    elif failure_class is not None:
        failure = {"refusal_class": failure_class}
    # MUTATION: tell it under upstream's turn_id and test_an_owners_turn_is_told_under_its_running_rows_id reddens.
    name, sent = execution.told_as or _names(session_id, turn_id)
    # MUTATION: leave it unsaid and test_a_turn_that_reached_the_model_ends_once hears its end twice.
    execution.ended = True
    return _tell("persona_chat.turn_ended", session_id, name, client_message_id=sent, state=state, **failure)


def owner_turn_refused(notice: Mapping[str, str] | None) -> None:
    """An agent's turn left its policy, with the ``notice`` its chat shows where it was refused."""

    if (execution := _execution.get()) is not None:
        execution.an_agents, execution.notice = True, notice


def told_when_it_ends(execute: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """Around the owner's run of one message, however it ends: its end is told here when no hook told it. A command's
    answer and a note nobody's turn followed are no turn, and a plain hermes's failures are its own."""

    @functools.wraps(execute)
    async def telling(authority: Any, ref: Any, row: Mapping[str, Any]) -> Any:
        work, execution = work_opened("turn", A_CHATS, TURN), _Execution()
        if work is not None:
            work.began()
        try:
            with work_inside(work):
                return await _told(execution, authority, ref.session_id, row["admission_id"], execute(authority, ref, row))
        finally:
            if work is not None:
                # A stopped or failed run returns like any other: its result says which it was.
                work.ended(_ENDS[execution.state])

    return telling


async def _told(execution: _Execution, authority: Any, session_id: str, admission_id: str, running: Awaitable[Any]) -> Any:
    from gateway.session_persistence import authority_persistence

    result: Mapping[str, Any] = {}
    token = _execution.set(execution)
    try:
        reply = await running
        result = (authority.pending_results.get(admission_id) or {}).get("result") or {}
        execution.state = "interrupted" if result.get("interrupted") else "failed" if result.get("failed") else "projected"
        return reply
    except Exception:
        execution.state = "failed"
        raise
    finally:
        _execution.reset(token)
        state = execution.state
        if not execution.ended and (execution.an_agents or state != "projected"):
            why = _why(execution.notice or {}, result) if state == "failed" else {}
            try:
                await asyncio.to_thread(_tell_the_untold_end, Path(authority_persistence(authority).scope.profile_dir),
                                        session_id, admission_id, execution, state=state, **why)
            except Exception:
                logger.warning("the end of chat %s's turn was not told", session_id, exc_info=True)


def _why(notice: Mapping[str, str], result: Mapping[str, Any]) -> dict[str, str]:
    """Why a turn failed, as a code: the refusal's own, else upstream's. The words its chat shows stay in the chat:
    this event reaches webhooks, so other people's programs."""

    return {"refusal_class": notice.get("code") or result.get("failure_reason") or "turn_failed"}


def _tell_the_untold_end(home: Path, session_id: str, admission_id: str, execution: _Execution, **how: str) -> None:
    from agent_runtime.install_roots import process_home_scope

    with process_home_scope(home):
        name, sent = execution.told_as or _names(session_id, admission_id)
        _tell("persona_chat.turn_ended", session_id, name, an_agents_only=not execution.an_agents,
              client_message_id=sent, **how)


def _names(session_id: str, turn_id: str) -> tuple[str, str]:
    """``(the turn's id, its message's submission id)`` as the running-work row of the turn says them; upstream's own id
    where the chat's store does not read."""

    try:
        from hermes_constants import get_hermes_home
        from agent_runtime.chats.sessions.chat_session_db import chat_store_reader

        with chat_store_reader(get_hermes_home()) as db:
            running = [row for row in db.admissions.list(session_id=session_id) if row.status == "started"]
        name, sent = turn_name((row.admission_id, row.request_id) for row in running)
    except Exception:
        logger.warning("the messages of chat %s's turn could not be read", session_id, exc_info=True)
        name = sent = ""
    return name or str(turn_id), sent or str(turn_id)


def owner_prompt_opened(*, session_id: str = "", kind: str = "", prompt_id: str = "", **_hook: Any) -> None:
    """``on_session_prompt``: a chat's approval or question waits for a person."""

    if kind == "approval":
        _tell("running_work.approval_raised", session_id, None, approval_id=prompt_id)
        _settle_when_its_wait_ends(session_id, prompt_id)
    elif kind == "clarify":
        _tell("persona_chat.question_asked", session_id, None, question_id=prompt_id)


def owner_prompt_settled(*, session_id: str = "", kind: str = "", prompt_id: str = "", reason: str = "",
                         **_hook: Any) -> None:
    """``on_session_prompt_settled``: it was answered, timed out or withdrawn."""

    if kind == "approval":
        _tell("running_work.approval_settled", session_id, None, approval_id=prompt_id, reason=str(reason) or None)
    elif kind == "clarify":
        _tell("persona_chat.question_settled", session_id, None, question_id=prompt_id)


def _settle_when_its_wait_ends(session_id: str, prompt_id: str) -> None:
    """Have the owner tell every viewer ``approval.settled`` the moment this approval's wait ends. Upstream looks only
    when somebody answers, opens the chat or the turn ends, so one that timed out stayed on the screen, answerable."""

    from approval.gate import observe_gateway_settle

    from agent_runtime.upstream_doors import running_authorities

    controls = next((live.controls for owner in running_authorities() if (live := owner.sessions.get(session_id))
                     and prompt_id in live.controls.pending), None)
    if controls is None:
        return

    def settle(_reason: Any = None) -> None:
        with controls.events.lock:
            waiting = [prompt["execution_generation"] for _route, prompt in controls.pending.values()]
            if prompt_id in controls.pending:
                # The newest turn's: naming an older one would withdraw what the newest asks.
                controls.snapshot(session_id, max(waiting))

    with controls.events.lock:
        route = controls.pending[prompt_id][0] if prompt_id in controls.pending else ""
    # MUTATION: observe nothing and test_an_approval_nobody_answered_leaves_every_screen waits for its end in vain.
    if not observe_gateway_settle(route, prompt_id, settle):
        settle()  # it ended before this ran


def _is_the_owners_turn(session_id: str) -> bool:
    from gateway.session_ingress import executing_admission

    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    return bool(executing_admission.get() and agent is not None and agent.session_id == session_id)


def _tell(event_type: str, session_id: str, turn_id: str | None, *, an_agents_only: bool = False,
          **facts: Any) -> tuple[str, str]:
    """Append the event under the root chat and agent the chat's own row names; those two. ``an_agents_only``: nothing
    for a chat that names no agent."""

    root, agent, persona = session_id, "", None
    try:
        from hermes_constants import get_hermes_home
        from hermes_time import now
        from agent_runtime.chats.sessions.chat_session_db import chat_store_reader

        from agent_runtime.chats.sessions.chat_record import row_metadata, chat_in
        from agent_runtime.store import EventLog
        from agent_runtime.vocabulary import Event

        with chat_store_reader(get_hermes_home()) as db:
            chat = chat_in(db, session_id)
        if chat is not None:
            root, agent, persona = chat.root["id"], chat.instance_id or "", row_metadata(chat.root).get("persona_id")
        if an_agents_only and not agent:
            return root, agent
        payload = {"persona_instance_id": agent, "root_chat_session_id": root, **facts, FROM_OWNER: True}
        if turn_id is not None:
            payload.update(turn_id=str(turn_id), active_session_id=session_id)
        EventLog().append(Event(type=event_type, task_id=None, run_id=None, persona_id=persona,
                                ts=now(), payload=payload, session_id=root, turn_id=turn_id))
    except Exception:
        logger.warning("the session owner's %s of chat %s was not told", event_type, session_id, exc_info=True)
    return root, agent
