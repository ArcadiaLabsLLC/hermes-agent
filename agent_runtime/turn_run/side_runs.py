"""A run upstream starts beside a chat (``/bg``, the preview pane's restart; ``gateway/session_tui_side.py``,
``gateway/run_background.py``) is refused in an agent's profile. It never passes :func:`authority_policy.authority_turn`,
so none of its agent's rules would hold it: its blocked tools, its shell, its approvals, its limits. Any program of this
user can ask the session owner for one. A plain hermes profile keeps upstream's, and so does the person's own terminal,
which runs its own ``/bg`` in its own process.

``/review`` and ``/refine`` work beside the chat with all tools too, under ids of their own and of the chat's, so they are
refused before they start (:func:`hold_reviews_to_their_chat`) where the chat may use some tools only."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import functools
import logging
from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["NOTES_REFUSED", "REVIEW_REFUSED", "SIDE_RUN_REFUSED", "hold_reviews_to_their_chat", "side_run_refusal"]

logger = logging.getLogger(__name__)

SIDE_RUN_REFUSED = ("A background run beside an agent's chat would not follow that agent's rules, so it was not started. "
                    "Send it as a message in the chat instead.")
REVIEW_REFUSED = ("This chat may use some tools only, and a review works with more than those, so it was not started. "
                  "Let the chat use all tools to have it reviewed.")
NOTES_REFUSED = ("This chat is set to remember nothing, or its agent keeps no notes, so nothing was saved from it. "
                 "Change how the chat remembers to save what was said here.")
#: The session ids upstream gives such a run. ``/btw`` is not one: every tool call of its is denied.
_SIDE_RUNS = ("bg_", "preview_")


def side_run_refusal(session_id: str | None, profile_agents: Callable[[Path], Any]) -> str | None:
    """Why the run in *session_id* may not go on, or None for any other run. *profile_agents*
    (``agents.profile_personas``) answers the agents that own a profile."""

    if not str(session_id or "").startswith(_SIDE_RUNS):
        return None
    try:
        from gateway.session_cron import owner_for_home
        from hermes_constants import get_hermes_home

        home = get_hermes_home()
        # MUTATION: answer None and test_side_runs' run asks the model, with every tool.
        return SIDE_RUN_REFUSED if owner_for_home(home) is not None and profile_agents(home) else None
    except Exception:
        # MUTATION: answer None here and test_a_side_run_whose_agent_does_not_read_is_refused reddens.
        logger.warning("whose profile side run %s is in cannot be read; it is refused", session_id, exc_info=True)
        return SIDE_RUN_REFUSED


def hold_reviews_to_their_chat() -> None:
    """Wrap the gateway's ``/review`` and ``/refine`` in this process, once: typed in a chat and asked for by a button end in
    the same two, with the chat's agent loaded or gone."""
    from gateway.slash_commands_goals import GatewayGoalCommandsMixin as commands

    if hasattr(commands._handle_review_command, "_upstream"):
        return

    def held(start: Callable[..., Any], *, saves_notes: bool) -> Callable[..., Any]:
        @functools.wraps(start)
        async def asked(runner: Any, event: Any) -> str:
            # MUTATION: start it at once and test_a_review_does_not_get_round_its_chats_level has the file it made.
            refused = await asyncio.to_thread(_review_refusal, runner, event.source, saves_notes)
            return refused or await start(runner, event)

        asked._upstream = start
        return asked

    commands._handle_review_command = held(commands._handle_review_command, saves_notes=False)
    commands._handle_refine_command = held(commands._handle_refine_command, saves_notes=True)


def _review_refusal(runner: Any, source: Any, saves_notes: bool) -> str | None:
    """Why the chat *source* writes in is not reviewed, or None. What does not read is refused."""
    from agent_runtime.agents import profile_personas
    from agent_runtime.chat_tools import chat_names_its_tools
    from agent_runtime.chats import ChatNotFound, open_chat
    from agent_runtime.turn_run.talk_only import keeps_notes
    from agent_runtime.upstream_doors import session_of_route
    from hermes_constants import get_hermes_home

    try:
        route = runner._session_key_for_source(source)
        chat = session_of_route(route) or runner.session_store.peek_session_id(route)
        if not chat or not (agents := profile_personas(get_hermes_home())):
            return None  # nothing was said yet, or a plain profile's
        if chat_names_its_tools(chat):
            return REVIEW_REFUSED
        if not saves_notes:
            return None
        with open_chat(chat, likely_home=get_hermes_home()) as (record, _store):
            root = str(record.root["id"])
        return None if all(keeps_notes(agent.id, root) for agent in agents) else NOTES_REFUSED
    except ChatNotFound as gone:
        return None if gone.reason == "session_not_found" else REVIEW_REFUSED
    except Exception:  # health: allow BLE001 -- whatever kept it from being read, nothing starts beside it
        logger.warning("whether a chat may be reviewed cannot be read; it is not", exc_info=True)
        return REVIEW_REFUSED
