"""A workspace's own skills and the give-from-realm write (RT-FU-A-WORKSPACE-HAS-ITS-OWN-SKILLS-AND-A-REALM-
GRANTS-ITS-SKILLS-TO-ITS-AGENTS): thin methods over the ``skills`` feature's door, ``agent_runtime.skills``.

Each checks its exact params, calls the door and shapes the answer; a refusal answers ``error.data.reason``
(``invalid_request``, ``workspace_not_found``, ``realm_not_found``, ``agent_not_found``, ``agent_not_in_realm``,
``skill_not_in_realm``, ``skill_not_fetched``, ``skill_fetch_refused``)."""
from agent_runtime.serve.call_authorization import TIER_CONSOLE, TIER_READ
from agent_runtime.serve_rpc.protocol import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
from agent_runtime.serve_rpc.registry import method

__layer__ = "lanes"

_CODES = {"invalid_request": ERR_INVALID_PARAMS, "workspace_not_found": ERR_NOT_FOUND,
          "realm_not_found": ERR_NOT_FOUND, "agent_not_found": ERR_NOT_FOUND}


def _skill_call(rid, params, keys: frozenset[str], call):
    from agent_runtime.skills import SkillGrantRefused

    if not isinstance(params, dict) or set(params) != keys or not all(
            isinstance(params[key], str) and params[key].strip() for key in keys):
        return err(rid, ERR_INVALID_PARAMS, f"{' and '.join(sorted(keys))} required.", {"reason": "invalid_request"})
    try:
        return ok(rid, call())
    except SkillGrantRefused as exc:
        return err(rid, _CODES.get(exc.reason.value, ERR_CONFLICT), exc.message, {"reason": exc.reason.value})


def _workspace_row(answer) -> dict:
    return {"workspace_id": answer.workspace_id, "realm_id": answer.realm_id, "skills": list(answer.skills)}


@method("runtime.workspace.skills.list", tier=TIER_READ)
def runtime_workspace_skills_list(rid, params, context=None):
    """``{workspace_id}`` -> ``{workspace_id, realm_id, skills}``: the workspace's own skills, sorted."""
    from agent_runtime.skills import workspace_skills

    return _skill_call(rid, params, frozenset({"workspace_id"}),
                 lambda: _workspace_row(workspace_skills(params["workspace_id"])))


@method("runtime.workspace.skills.add", tier=TIER_CONSOLE)
def runtime_workspace_skills_add(rid, params, context=None):
    """``{workspace_id, skill}`` -> ``{workspace_id, realm_id, skills, added, realm_added}``: the skill is the
    workspace's and, when the workspace has a realm, in that realm's list (``runtime.realm.skills.show``'s
    ``selection``), which the realm's agents are granted."""
    from agent_runtime.skills import add_workspace_skill

    def call():
        answer = add_workspace_skill(params["workspace_id"], params["skill"])
        return {**_workspace_row(answer), "added": answer.changed, "realm_added": answer.realm_added}

    return _skill_call(rid, params, frozenset({"workspace_id", "skill"}), call)


@method("runtime.workspace.skills.remove", tier=TIER_CONSOLE)
def runtime_workspace_skills_remove(rid, params, context=None):
    """``{workspace_id, skill}`` -> ``{workspace_id, realm_id, skills, removed}``; the realm's list is left
    alone (``runtime.realm.skills.set`` changes it)."""
    from agent_runtime.skills import remove_workspace_skill

    def call():
        answer = remove_workspace_skill(params["workspace_id"], params["skill"])
        return {**_workspace_row(answer), "removed": answer.changed}

    return _skill_call(rid, params, frozenset({"workspace_id", "skill"}), call)


@method("runtime.persona.instance.skills.give_from_realm", tier=TIER_CONSOLE)
def runtime_persona_instance_skills_give_from_realm(rid, params, context=None):
    """``{persona_instance_id, realm_id, skill}`` -> ``{persona_instance_id, realm_id, skill, fetched, given,
    skills}``: the drop of a realm's skill pill on an agent. The realm's copy is installed when this machine
    lacks it (``fetched``), and the skill joins the agent's own list (``given``; ``skills`` is that list)."""
    from agent_runtime.skills import give_agent_realm_skill

    def call():
        given = give_agent_realm_skill(params["persona_instance_id"], params["realm_id"], params["skill"])
        return {"persona_instance_id": given.persona_instance_id, "realm_id": given.realm_id,
                "skill": given.skill, "fetched": given.fetched, "given": given.given, "skills": list(given.skills)}

    return _skill_call(rid, params, frozenset({"persona_instance_id", "realm_id", "skill"}), call)
