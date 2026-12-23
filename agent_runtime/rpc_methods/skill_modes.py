"""``runtime.skills.mode.set`` — set who may change one skill: ``auto`` (an agent may) or ``manual`` (only you).

``{profile, skill, mode}`` -> ``{profile, skill, mode}``; the skill resolves as ``profile``'s turns resolve it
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


@method("runtime.skills.mode.set", tier=TIER_CONSOLE)
def _runtime_skills_mode_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.skill_review import set_skill_mode

    params = params or {}
    admin = artifact_reader(params, context).unbounded
    return ok(rid, set_skill_mode(admin=admin, profile=params.get("profile"), skill=params.get("skill"),
                                  mode=params.get("mode")))
