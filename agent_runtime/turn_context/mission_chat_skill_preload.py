"""The turn's skill preload: the agent's skills whose frontmatter says ``load_policy: required_preload`` for this surface,
loaded and wrapped in their envelope.

An admitted MCP surface's operating manual is not here (owner ruling L1.13, 2026-10-10): the manuals
(``mcp_admission.MCP_OPERATING_SKILLS``) stay in the chat lane's skill index and are read with ``skill_view`` when a turn
needs them; a 9k-token manual preloaded into every chat stayed in history for the life of the chat.
"""

from __future__ import annotations

from typing import Any, Iterable

from agent_runtime.turn_context.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.vocabulary import (
    render_skill_preload_envelope,
    skill_preload_delivery,
    skill_preload_revision,
)

__layer__ = "lanes"

__all__ = ["_resolve_skill_preload"]


def _resolve_skill_preload(
    *,
    persona: Any,
    session_id: str,
    native_history: Iterable[dict[str, Any]] | None,
    resolvers: MissionChatTurnResolvers,
    unread: list[str] | None = None,
) -> str:
    """The preload's text in its ``<skill_preload>`` envelope, which is what keeps the stored row projection-safe: a
    snapshot when no matching one survives in the chat's history (a cold resume, a compression), else a short
    ``unchanged`` stub that names the active skills. A required skill that did not load is added to ``unread``."""

    from agent_runtime.skills import skill_pointer_scope, skill_pointers

    assigned = getattr(persona, "skills", None)
    required = list(dict.fromkeys(resolvers.required_preload_skills(assigned or [])))
    if not required:
        return ""
    # A pointed name loads from the folder its pointer names (``skill_view`` resolves through the scope).
    with skill_pointer_scope(skill_pointers(assigned)):
        prompt, loaded, missing = resolvers.build_preloaded_skills_prompt(
            required, task_id=session_id, required_skill_names=set(required))
    # MUTATION: throw them away and test_one_unreadable_store_costs_only_itself's agent is not told of its lost skill.
    if unread is not None:
        unread.extend(f"skill {name}" for name in missing)
    revision = skill_preload_revision(prompt)
    return render_skill_preload_envelope(
        skill_names=loaded, skill_preload_content=prompt, revision=revision,
        delivery=skill_preload_delivery(native_history, revision))
