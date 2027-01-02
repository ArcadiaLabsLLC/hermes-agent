"""A turn of a chat on Talk only, and how a chat's memory switch holds on every level.

Which tools such a chat may use is its mode's answer (``chat_tools.only_tools``). Here is the rest of it: what describes a
tool leaves the turn with the tool. That is the skills, the workspace's guidance, the folder's own files and the tool
servers; the agent's own words about itself, the chat's rule, the situation and the channel's other rules stay.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import logging
from types import SimpleNamespace
from typing import Any

from agent_runtime.vocabulary import only_talks

__layer__ = "lanes"
__all__ = ["as_talk", "given_to_talk", "guidance_off", "look_back_refuses", "looks_back_elsewhere", "memory_left_out",
           "only_talks_now"]

logger = logging.getLogger(__name__)


def memory_left_out(store: Any, root: str) -> tuple[str, ...]:
    """The memory tools this chat's switch takes away, on any level: both or none. A switch that does not read, or says
    what nobody here knows, takes them."""
    from agent_runtime.chat_settings import chat_setup
    from agent_runtime.chat_tools import MEMORY_TOOLS

    try:
        sent = chat_setup(store, root)["memory"] in ("tools", "both")
    except ValueError:
        # MUTATION: answer () and test_a_switch_that_does_not_read_sends_no_memory_tool has both.
        logger.warning("how chat %s remembers does not read, so it has no memory tools", root, exc_info=True)
        sent = False
    return () if sent else MEMORY_TOOLS


def only_talks_now(persona: Any, root: str, *, by_a_person: bool) -> bool:
    """Whether the turn about to be composed is held to talk. A wider right for the next reply is a person's: a turn
    nobody sent is held as the chat is without it (``chat_tools.turn_permission_scope``)."""
    from agent_runtime.chat_tools import ChatToolPermissionStore, permission_options_for_chat

    chats = ChatToolPermissionStore()
    reads = (chats.get,) if by_a_person else (chats.get, chats.standing)
    return any(only_talks(permission_options_for_chat(
        persona, session_id=root, store=SimpleNamespace(get=read)).permission_mode) for read in reads)


def given_to_talk(give: Callable[..., dict[str, Any]], persona: Any, instance: Any, **turn: Any) -> dict[str, Any]:
    """``give`` (``turn_context.given_to_turn``) for such a turn. ``kept_agent``, whose tools the situation would name, is
    nobody: it may be from before the switch."""
    told = give(replace(persona, skills=[]), instance, **{**turn, "kept_agent": None})
    return {**told, "workspace_agents_content": None}


def _talks(request: Any) -> bool:
    scope = request.terminal_envelope_scope  # it carries the mode this turn's tools were resolved under
    return scope is not None and only_talks(scope.permission_mode)


def as_talk(request: Any, message: Any) -> Any:
    """``request`` without what describes tools, its own rules about them included, when its mode only talks; any other as
    it is. ``message``: the words alone, without the skill a schedule lent them."""
    from agent_runtime.turn_context import without_tool_rules

    if not _talks(request):
        return request
    return replace(request, skills=[], scoped_skill_index=False, skip_context_files=True, mcp_admission=None,
                   chat_lane_defer_tools=None, user_message=message,
                   system_message=without_tool_rules(request.system_message))


def guidance_off(request: Any, left_out: tuple[str, ...]) -> list[str] | None:
    """Which tools' guidance a system prompt made for this turn is without: ``talk`` for all, else the memory tools left
    out; None for a prompt with all of it."""

    return [*(["talk"] if _talks(request) else []), *left_out] or None


def look_back_refuses(name: str, *, persona_id: str, root: str, mode: str) -> bool:
    """Whether the look back after a turn on ``mode`` may not call ``name`` now. Of a chat that only talked it keeps notes
    and no more, while the chat is on the level it was; on any level it keeps none once the person switched notes off."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.chat_tools import MEMORY_TOOLS, permission_options_for_subject
    from agent_runtime.chats import ChatNotFound, open_chat
    from hermes_constants import get_hermes_home

    # MUTATION: leave the level out and test_the_look_back_saves_nothing_after_a_change[level] has the note.
    if only_talks(mode) and (name != "memory" or permission_options_for_subject(
            persona_id, session_id=root).permission_mode != mode):
        return True
    if name not in MEMORY_TOOLS:
        return False
    try:
        if name == "memory" and not AgentStore().get(persona_id).include_profile_memory:
            return True
        with open_chat(root, likely_home=get_hermes_home()) as (_chat, store):
            return name in memory_left_out(store, root)
    except (ChatNotFound, OSError, ValueError, LookupError):  # the chat or its agent is gone, or does not read
        logger.warning("whether chat %s still keeps notes does not read, so it keeps none", root, exc_info=True)
        return True


def looks_back_elsewhere(agent: Any) -> bool:
    """Whether the look back after a turn is set to run on another model than the chat's. That one is built with tools of
    its own, so a chat held to some tools goes without it."""
    from agent.background_review import load_background_review_settings

    _on, task = load_background_review_settings()
    provider, model = (str(task.get(key) or "").strip() for key in ("provider", "model"))
    return bool(provider and provider != "auto" and model) and (provider, model) != (agent.provider or "", agent.model or "")
