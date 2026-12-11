"""Skills for agents: a workspace's own skills, and a realm's skills granted to its agents.

The door of the fork feature ``skills`` (its flat ``agent_runtime/skill_*.py`` modules move in with the
feature's extraction): upstream code, the serve's RPC methods and every other fork feature import only
the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``workspace_skills``: a workspace's own skills; adding one also puts it in the workspace's realm.
- ``realm_grant``: the realm's skills as a grant its agents may use, read at turn time, and the one
  write that gives an agent a skill from its realm (fetching the realm's copy when it is missing).
- ``refusals``: the refusal both writes raise and its reasons.
"""

from agent_runtime.skills.realm_grant import (
    RealmSkillGiven,
    agent_realm_id,
    agent_skill_grant,
    give_agent_realm_skill,
    realm_skill_grant,
)
from agent_runtime.skills.refusals import SkillGrantReason, SkillGrantRefused
from agent_runtime.skills.workspace_skills import (
    WorkspaceSkills,
    add_workspace_skill,
    remove_workspace_skill,
    workspace_skills,
)

__layer__ = "stores"

__all__ = [
    "RealmSkillGiven",
    "SkillGrantReason",
    "SkillGrantRefused",
    "WorkspaceSkills",
    "add_workspace_skill",
    "agent_realm_id",
    "agent_skill_grant",
    "give_agent_realm_skill",
    "realm_skill_grant",
    "remove_workspace_skill",
    "workspace_skills",
]
