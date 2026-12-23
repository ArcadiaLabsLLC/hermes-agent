"""``runtime.skills.mode.set`` — set who may change one skill: ``auto`` (an agent may) or ``manual`` (only you).

``{profile, skill, mode}`` -> ``{profile, skill, mode}``; the skill is the one ``profile``'s agents read by that name, or a pointer
(:mod:`agent_runtime.skill_review.skill_modes`). Tier ``console``, and only a profile administrator: a shared skill's
mode is every agent's. Every refusal carries ``data.reason`` (a ``SkillModeRefusal`` value).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.rpc_methods.artifact_readers import artifact_reader
from agent_runtime.serve_methods import RpcContext, method, ok

__layer__ = "lanes"

__all__ = ["_runtime_skills_mode_set"]


def _pointers_of(profile: str) -> list:
    """Every skill pointer of ``profile``'s agents, each in the workspaces it sits in."""
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.skills import agent_skill_pointers
    from agent_runtime.vocabulary import apply_instance_model_overrides

    agents = {agent.id: agent for agent in AgentStore().list_all() if agent.hermes_profile == profile}
    lists = [(agent, None) for agent in agents.values()] + [
        (apply_instance_model_overrides(agents[seat.persona_id], seat), seat.workspace_id)
        for seat in PersonaInstanceStore().list_all() if seat.persona_id in agents]
    return [pointer for agent, workspace in lists for pointer in agent_skill_pointers(agent.skills, workspace)]


@method("runtime.skills.mode.set", tier=TIER_CONSOLE)
def _runtime_skills_mode_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.skill_review import set_skill_mode

    params = params or {}
    admin = artifact_reader(params, context).unbounded
    return ok(rid, set_skill_mode(admin=admin, profile=params.get("profile"), skill=params.get("skill"),
                                  mode=params.get("mode"), pointers_of=_pointers_of))
