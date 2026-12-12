"""When a skill moves, every agent that pointed at it follows: a persona's skill list and an instance's skill
overrides that held the old pointer hold the new one, in the same place (row
``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``: sharing a local skill into a realm moves its folder
and repoints its pointers). The skills feature moves the folder and repoints the workspaces it owns; it is handed
:func:`repoint_agent_skill` for the agents, since skills never imports this feature."""

from __future__ import annotations

from agent_runtime.agents.identity.agent_store import AgentStore
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.skills import repointed_skill_list
from agent_runtime.vocabulary import SkillPointer

__layer__ = "stores"


def repoint_agent_skill(old: SkillPointer, new: SkillPointer) -> int:
    """Rewrite ``old`` to ``new`` on every stored persona's skills and every instance's skill overrides, through
    each store's own writer; answers how many records changed."""
    changed = 0
    personas = AgentStore()
    for persona in personas.list_all():
        skills = repointed_skill_list(persona.skills or (), old, new)
        if skills is not None:
            persona.skills = skills
            personas.save(persona)
            changed += 1
    instances = PersonaInstanceStore()
    for instance in instances.list_all():
        if instance.skill_overrides is None:
            continue
        overrides = repointed_skill_list(instance.skill_overrides, old, new)
        if overrides is not None:
            instances.patch_fields(instance.id, skill_overrides=overrides)
            changed += 1
    return changed


__all__ = ["repoint_agent_skill"]
