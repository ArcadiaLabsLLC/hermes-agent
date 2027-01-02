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
__all__ = ["PAST_CHATS", "as_talk", "given_to_talk", "guidance_off", "keeps_notes", "look_back", "looks_back_elsewhere",
           "only_talks_now", "remembers"]

logger = logging.getLogger(__name__)


#: The tool a chat that remembers nothing loses on any level; ``memory`` goes with the saved notes (``skip_memory``).
PAST_CHATS = ("session_search",)


def remembers(store: Any, root: str, chat: Any) -> bool:
    """Whether the chat's own switch lets it remember: read and keep its agent's notes, an outside memory's too, and search
    past chats. ``chat``: its ``ChatRecord``, None for one nobody saved yet."""
    from agent_runtime.chat_settings import chat_setup

    # MUTATION: answer True and test_the_switch_says_which_memory_tools_are_sent has both on every setting.
    return chat_setup(store, root, record=None if chat is None else chat.root)["memory"] in ("tools", "both")


def keeps_notes(persona_id: str, root: str) -> bool:
    """Whether the saved chat *root* keeps notes as things are now: its agent and its own switch both say so. Not where that
    does not read, or the chat or its agent is gone. It opens the chat's store: for after a turn and beside one."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.chats import ChatNotFound, open_chat
    from hermes_constants import get_hermes_home

    try:
        if not AgentStore().get(persona_id).include_profile_memory:
            return False
        with open_chat(root, likely_home=get_hermes_home()) as (chat, store):
            return remembers(store, root, chat)
    except (ChatNotFound, OSError, ValueError, LookupError):
        logger.warning("whether chat %s keeps notes does not read, so it keeps none", root, exc_info=True)
        return False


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
    """Which tools' guidance a system prompt made for this turn is without: ``talk`` for all, and the tools left out; None
    for a prompt with all of it."""

    return [*(["talk"] if _talks(request) else []), *left_out] or None


def look_back(*, persona_id: str, root: str, mode: str) -> Callable[[str], bool]:
    """What the look back after a turn on ``mode`` asks of each call: whether it may no longer make it. Of a chat that only
    talked it keeps notes and no more, while nobody changed the level since the turn began; on any level it keeps none once
    the person switched notes off."""
    from agent_runtime.chat_tools import permission_options_for_subject

    def level() -> str:  # the store's: a level for some replies ends with the last of them, and nobody changed it
        return permission_options_for_subject(persona_id, session_id=root, in_the_turn=False).permission_mode

    talks = only_talks(mode)
    before = level() if talks else None

    def refuses(name: str) -> bool:
        # MUTATION: leave the level out and test_the_look_back_saves_nothing_after_a_change[level] has the note.
        if talks and (name != "memory" or level() != before):
            return True
        return name == "memory" and not keeps_notes(persona_id, root)

    return refuses


def looks_back_elsewhere(agent: Any) -> bool:
    """Whether the look back after a turn is set to run on another model than the chat's. That one is built with tools of
    its own, so a chat held to some tools goes without it."""
    from agent.background_review import load_background_review_settings

    _on, task = load_background_review_settings()
    provider, model = (str(task.get(key) or "").strip() for key in ("provider", "model"))
    return bool(provider and provider != "auto" and model) and (provider, model) != (agent.provider or "", agent.model or "")
