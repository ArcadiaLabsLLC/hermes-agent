"""The chat turn's resolvers as the harness composes them: chat-turn's seams plus the readers it may not import.

``agent_runtime.chat_turn`` sits below prompt-observability, so the turn context's context-file
loader (``AGENTS.md``, declared slot files) and the first turn's skill-catalog warm step are handed
in from here, above both: by the harness turn (``agent_runtime/chat_turn/engine/turn_pipeline/chat_turn_commit/run.py``) and by the serve,
which starts the chat-actor prewarm worker with them (``serve.session``).
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["chat_turn_resolvers"]


def chat_turn_resolvers() -> Any:
    """A :class:`MissionChatTurnResolvers` with prompt-observability's loader and catalog warm step."""

    from agent_runtime.chat_turn import MissionChatTurnResolvers
    from agent_runtime.prompt_observability import load_workspace_agents_context, warm_skill_catalog

    return MissionChatTurnResolvers(
        load_workspace_agents=load_workspace_agents_context,
        first_turn_warm_steps=(("skill_catalog", warm_skill_catalog),),
    )
