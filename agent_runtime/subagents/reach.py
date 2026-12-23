"""Steer, Stop and a helper's output find a chat's helper the way the chat's list finds it.

Upstream lists a helper by the chat it belongs to, but steers, stops and shows the output of only the ones below the
agent the chat has in memory. That agent goes between turns (another model or permission, a rewind, an idle clean-up),
and a helper that still ran was then shown with no output, and could not be stopped.
"""

from __future__ import annotations

import asyncio
import functools
from typing import Any

__layer__ = "stores"
__all__ = ["reach_every_listed_helper"]


def reach_every_listed_helper() -> None:
    """Called by the eternia-harness plugin's registration in a session owner, a phone's too. Once a process."""
    from gateway import session_ancillary

    control = session_ancillary.subagent_control
    if hasattr(control, "__wrapped__"):
        return

    @functools.wraps(control)
    async def reaching(connection: Any, ref: Any, params: dict[str, Any], *, steer: bool) -> dict[str, Any]:
        # Upstream's own comes first: it refuses a connection that may not control this chat, so nothing below is reached.
        # MUTATION: skip it and test_another_chats_helper_is_neither_steered_nor_stopped's reader stops the helper.
        answer = await control(connection, ref, params, steer=steer)
        if answer.get("found") or answer.get("status") == "queued":
            return answer
        reached = await asyncio.to_thread(_reached, connection.authority, ref, params["subagent_id"], params.get("text"))
        return {**answer, **({"status": "queued"} if steer else {"found": True})} if reached else answer

    session_ancillary.subagent_control = reaching
    read = session_ancillary.read

    @functools.wraps(read)
    async def showing(connection: Any, ref: Any, params: dict[str, Any], *, kind: str) -> dict[str, Any]:
        # Upstream's own comes first here too: it refuses a connection that may not read this chat.
        # MUTATION: skip it and test_its_output_still_shows's other account reads the output.
        answer = await read(connection, ref, params, kind=kind)
        if kind != "tail" or answer.get("available"):
            return answer
        return await asyncio.to_thread(_tail, connection.authority, ref, params["subagent_id"]) or answer

    session_ancillary.read = showing


def _tail(authority: Any, ref: Any, helper: str) -> dict[str, Any] | None:
    """The end of the helper's output, if this chat's list shows it."""
    from gateway.session_ancillary import subagent_tail

    record = _record_on_the_chats_list(authority, ref, helper)
    return None if record is None else subagent_tail([record], helper)


def _record_on_the_chats_list(authority: Any, ref: Any, helper: str) -> dict[str, Any] | None:
    """The running helper's record, if this chat's list shows it."""
    from gateway.session_ancillary import physical_target, subagent_records

    if (live := authority.sessions.get(ref.session_id)) is None:
        return None
    listed = subagent_records(authority.agent(ref), session_id=physical_target(authority, ref),
                              session_db=authority.persistence, route=live.route)
    return next((record for record in listed if record.get("subagent_id") == helper), None)


def _reached(authority: Any, ref: Any, helper: str, text: str | None) -> bool:
    """Steer (``text``) or stop the helper, if this chat's list shows it."""
    from agent.subagents.registry import interrupt_subagent, steer_subagent

    if (found := _record_on_the_chats_list(authority, ref, helper)) is None:
        return False
    agent = found["agent"]

    def the_listed_one(record: dict[str, Any]) -> bool:
        return record.get("agent") is agent

    if text is None:
        return interrupt_subagent(helper, authorize_record=the_listed_one)
    return steer_subagent(helper, text, authorize_record=the_listed_one)
