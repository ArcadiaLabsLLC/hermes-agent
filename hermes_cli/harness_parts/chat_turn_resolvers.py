"""The chat turn's resolvers as the harness composes them: chat-turn's seams plus the readers it may not import.

``agent_runtime.chat_turn`` sits below prompt-observability, so the turn context's context-file
loader (``AGENTS.md``, declared slot files), the first turn's skill-catalog warm step and the turn's
prompt-observability writers (the row, its results, its persist and the slim frame block) are handed
in from here, above both: by the harness turn (``agent_runtime/chat_turn/engine/turn_pipeline/chat_turn_commit/run.py``) and by the serve,
which starts the chat-actor prewarm worker with them (``serve.session``).
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["chat_turn_resolvers"]


def chat_turn_resolvers() -> Any:
    """A :class:`MissionChatTurnResolvers` with prompt-observability's loader, catalog warm step and the
    turn's prompt-observability writers."""

    from agent_runtime import prompt_observability as po
    from agent_runtime.chat_turn import MissionChatTurnResolvers

    return MissionChatTurnResolvers(
        load_workspace_agents=po.load_workspace_agents_context,
        first_turn_warm_steps=(("skill_catalog", po.warm_skill_catalog),),
        mission_chat_prompt_observability=po.mission_chat_prompt_observability,
        prompt_observability_timings_key=po.PROMPT_OBSERVABILITY_TIMINGS_KEY,
        attach_prompt_observability_turn_results=po.attach_prompt_observability_turn_results,
        turn_usage_from_result=po.turn_usage_from_result,
        persist_prompt_observability_context=po.persist_prompt_observability_context,
        skill_observability_resolver=po._SkillObservabilityResolver,
        slim_chat_final_observability=po.slim_chat_final_observability,
    )
