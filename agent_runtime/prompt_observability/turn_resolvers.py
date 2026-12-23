"""The chat turn's resolvers: chat-turn's seams filled with prompt-observability's context-file loader (``AGENTS.md``,
declared slot files). ``agent_runtime.chat_turn`` sits below prompt-observability, so the harness binds
:func:`chat_turn_resolvers` into chat-turn's door (``hermes_cli.harness_parts.mission_chat_door_binding``)."""

from __future__ import annotations

from typing import Any

from .workspace_agents import load_workspace_agents_context

__layer__ = "lanes"
__all__ = ["chat_turn_resolvers"]


def chat_turn_resolvers() -> Any:
    """A :class:`MissionChatTurnResolvers` with prompt-observability's loader."""

    from agent_runtime.turn_context import MissionChatTurnResolvers

    return MissionChatTurnResolvers(load_workspace_agents=load_workspace_agents_context)
