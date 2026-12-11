"""A realm's skills are a grant its agents may use, and one write gives an agent a skill from its realm.

The realm's own list is ``Realm.skill_selection`` (its publish mode only decides whether a publish is
limited to that list). An agent's realm is its workspace's realm, else the realm stamped on it at
placement. The grant is read from the realm at turn time and never copied onto a persona
(RT-FU-A-WORKSPACE-HAS-ITS-OWN-SKILLS-AND-A-REALM-GRANTS-ITS-SKILLS-TO-ITS-AGENTS).
"""

from __future__ import annotations

from dataclasses import dataclass

from agent_runtime.vocabulary import NotFound
from agent_runtime.vocabulary import PersonaInstance, apply_instance_model_overrides
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.skills.promotion import realm_inbox_dir
from agent_runtime.skills.resolution import resolve_skills
from agent_runtime.skills.sync import SkillResolveError, resolve_held_skill, skill_baseline_key
from agent_runtime.skills.refusals import SkillGrantReason, SkillGrantRefused
from agent_runtime.skills.workspace import skill_slug
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.agents import AgentStore

__layer__ = "stores"


def agent_realm_id(instance: PersonaInstance) -> str | None:
    """The realm an agent belongs to: its workspace's, else the realm stamped at placement."""
    if instance.workspace_id:
        try:
            return WorkspaceStore().get(instance.workspace_id).realm_id
        except NotFound:
            pass
    return instance.realm_id


def realm_skill_grant(realm_id: str | None) -> tuple[str, ...]:
    """The skills a realm grants its agents (its own list); empty for no realm or a missing one."""
    if not realm_id:
        return ()
    try:
        return tuple(sorted(RealmStore().get(realm_id).skill_selection))
    except NotFound:
        return ()


def agent_skill_grant(persona_instance_id: str | None) -> tuple[str, ...]:
    """The skills an agent's realm grants it, read now (the turn's read beside its assigned skills)."""
    if not persona_instance_id:
        return ()
    try:
        instance = PersonaInstanceStore().get(persona_instance_id)
    except (NotFound, FileNotFoundError):  # the instance store raises the bare file error
        return ()
    return realm_skill_grant(agent_realm_id(instance))


@dataclass(frozen=True, slots=True)
class RealmSkillGiven:
    persona_instance_id: str
    realm_id: str
    skill: str
    fetched: bool
    given: bool
    skills: tuple[str, ...]


def _realm_holds(realm_id: str, skill: str) -> bool:
    return (realm_inbox_dir(realm_id) / skill / "SKILL.md").is_file()


def _installed(skill: str) -> bool:
    # A collision is installed too (two roots hold it): only a missing skill is fetched.
    return resolve_skills([skill])[skill].status != "missing"


def _fetch(realm_id: str, skill: str) -> bool:
    """Install the realm's copy when this machine has none: ``True`` when it was fetched."""
    if _installed(skill):
        return False
    if not _realm_holds(realm_id, skill):
        raise SkillGrantRefused(SkillGrantReason.SKILL_NOT_FETCHED,
                                f"the realm's copy of {skill!r} is not on this machine yet; pull the realm first")
    try:
        resolve_held_skill(realm_id, skill_baseline_key(skill), take="remote")
    except SkillResolveError as exc:
        raise SkillGrantRefused(SkillGrantReason.FETCH_REFUSED, str(exc)) from None
    return True


def give_agent_realm_skill(persona_instance_id: str, realm_id: str, skill: str) -> RealmSkillGiven:
    """Give an agent one skill from its realm: fetch the realm's copy if this machine lacks it, then add
    it to the agent's own skills (the instance's list, seeded from its persona's when it inherits)."""
    if not persona_instance_id or not realm_id:
        raise SkillGrantRefused(SkillGrantReason.INVALID, "persona_instance_id and realm_id are required")
    skill = skill_slug(skill)
    store = PersonaInstanceStore()
    try:
        instance = store.get(persona_instance_id)
        persona = AgentStore().get(instance.persona_id)
    except (NotFound, FileNotFoundError):
        raise SkillGrantRefused(SkillGrantReason.AGENT_NOT_FOUND, "no such agent") from None
    if agent_realm_id(instance) != realm_id:
        raise SkillGrantRefused(SkillGrantReason.AGENT_NOT_IN_REALM, "the agent is not in that realm")
    if skill not in realm_skill_grant(realm_id) and not _realm_holds(realm_id, skill):
        raise SkillGrantRefused(SkillGrantReason.SKILL_NOT_IN_REALM, f"the realm has no skill {skill!r}")
    fetched = _fetch(realm_id, skill)
    skills = list(apply_instance_model_overrides(persona, instance).skills)
    given = skill not in skills
    if given:
        skills.append(skill)
        store.update_profile(persona_instance_id, skills=skills, requested_by="operator")
    return RealmSkillGiven(persona_instance_id, realm_id, skill, fetched, given, tuple(skills))
