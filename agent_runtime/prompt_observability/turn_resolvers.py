"""The chat turn's resolvers: chat-turn's seams filled with prompt-observability's readers and writers.

``agent_runtime.chat_turn`` sits below prompt-observability, so the turn context's context-file loader
(``AGENTS.md``, declared slot files), the first turn's skill-catalog warm step and the turn's
prompt-observability writers (the row, its results, its persist and the slim frame block) are handed in from
here: the harness binds :func:`chat_turn_resolvers` into chat-turn's mission-chat door
(``hermes_cli.harness_parts.mission_chat_door_binding``), and the serve starts the chat-actor prewarm worker
with them (``serve.session``).
"""

from __future__ import annotations

from typing import Any

from .catalog_store import persist_prompt_observability_context
from .mission_chat import mission_chat_prompt_observability
from .safe_views import turn_usage_from_result
from .skills_resolver import _SkillObservabilityResolver, warm_skill_catalog
from .spans import PROMPT_OBSERVABILITY_TIMINGS_KEY
from .turn_results import attach_prompt_observability_turn_results, slim_chat_final_observability
from .workspace_agents import load_workspace_agents_context

__layer__ = "lanes"
__all__ = ["chat_turn_resolvers"]


def chat_turn_resolvers() -> Any:
    """A :class:`MissionChatTurnResolvers` with prompt-observability's loader, catalog warm step and the
    turn's prompt-observability writers."""

    from agent_runtime.chat_turn import MissionChatTurnResolvers

    return MissionChatTurnResolvers(
        load_workspace_agents=load_workspace_agents_context,
        first_turn_warm_steps=(("skill_catalog", warm_skill_catalog),),
        mission_chat_prompt_observability=mission_chat_prompt_observability,
        prompt_observability_timings_key=PROMPT_OBSERVABILITY_TIMINGS_KEY,
        attach_prompt_observability_turn_results=attach_prompt_observability_turn_results,
        turn_usage_from_result=turn_usage_from_result,
        persist_prompt_observability_context=persist_prompt_observability_context,
        skill_observability_resolver=_SkillObservabilityResolver,
        slim_chat_final_observability=slim_chat_final_observability,
    )
