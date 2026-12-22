"""The turn's skill preload: the agent's skills whose frontmatter says ``load_policy: required_preload`` for this surface,
loaded and wrapped in their envelope.

An admitted MCP surface's operating manual is not here (owner ruling L1.13, 2026-10-10): the manuals
(``mcp_admission.MCP_OPERATING_SKILLS``) stay in the chat lane's skill index and are read with ``skill_view`` when a turn
needs them; a 9k-token manual preloaded into every chat stayed in history for the life of the chat.
"""

from __future__ import annotations

import logging
from typing import Any, Iterable

from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.vocabulary import (
    render_skill_preload_envelope,
    skill_preload_delivery,
    skill_preload_revision,
)

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = ["_resolve_skill_preload"]


def _resolve_skill_preload(
    *,
    persona: Any,
    session_id: str,
    native_history: Iterable[dict[str, Any]] | None,
    resolvers: MissionChatTurnResolvers,
) -> str:
    """The preload's text in its ``<skill_preload>`` envelope, which is what keeps the stored row projection-safe: a
    snapshot when no matching one survives in the chat's history (a cold resume, a compression), else a short
    ``unchanged`` stub that names the active skills."""

    from agent_runtime.skills import skill_pointer_scope, skill_pointers

    required = list(dict.fromkeys(resolvers.required_preload_skills(getattr(persona, "skills", []) or [])))
    prompt, loaded = "", []
    if required:
        try:
            # A pointed name loads from the folder its pointer names (``skill_view`` resolves through the scope).
            with skill_pointer_scope(skill_pointers(getattr(persona, "skills", None))):
                prompt, loaded, _missing = resolvers.build_preloaded_skills_prompt(
                    required, task_id=session_id, required_skill_names=set(required))
        except Exception:  # a preload fault degrades the turn's skills; it never fails the turn
            logger.debug("skill preload failed for this turn", exc_info=True)
            prompt, loaded = "", []
    revision = skill_preload_revision(prompt)
    return render_skill_preload_envelope(
        skill_names=loaded, skill_preload_content=prompt, revision=revision,
        delivery=skill_preload_delivery(native_history, revision))
