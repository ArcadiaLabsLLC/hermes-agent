"""A workspace's own skills: thin methods over the ``skills`` feature's door, ``agent_runtime.skills``.

Each checks its exact params, calls the door and shapes the answer; a refusal answers ``error.data.reason``
(``invalid_request``, ``workspace_not_found``)."""
from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.serve_rpc.protocol import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
from agent_runtime.serve_rpc.registry import method

__layer__ = "lanes"

_CODES = {"invalid_request": ERR_INVALID_PARAMS, "workspace_not_found": ERR_NOT_FOUND}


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
    from agent_runtime.vocabulary import skill_pointer_row

    return {"workspace_id": answer.workspace_id, "realm_id": answer.realm_id,
            "skills": [skill_pointer_row(pointer) for pointer in answer.skills]}


@method("runtime.workspace.skills.list", tier=TIER_READ)
def runtime_workspace_skills_list(rid, params, context=None):
    """``{workspace_id}`` -> ``{workspace_id, realm_id, skills}``: the workspace's own skills, sorted, each a
    pointer row ``{pointer, skill, source}``."""
    from agent_runtime.skills import workspace_skills

    return _skill_call(rid, params, frozenset({"workspace_id"}),
                 lambda: _workspace_row(workspace_skills(params["workspace_id"])))


@method("runtime.workspace.skills.add", tier=TIER_CONSOLE)
def runtime_workspace_skills_add(rid, params, context=None):
    """``{workspace_id, skill}`` -> ``{workspace_id, realm_id, skills, added}``: ``skill`` is a pointer
    (``local/<skill>`` or ``realm/<realm>/<skill>``; a bare name is ``invalid_request``) and joins the workspace's
    own list; its realm is not touched."""
    from agent_runtime.skills import add_workspace_skill

    def call():
        answer = add_workspace_skill(params["workspace_id"], params["skill"])
        return {**_workspace_row(answer), "added": answer.changed}

    return _skill_call(rid, params, frozenset({"workspace_id", "skill"}), call)


@method("runtime.workspace.skills.remove", tier=TIER_CONSOLE)
def runtime_workspace_skills_remove(rid, params, context=None):
    """``{workspace_id, skill}`` -> ``{workspace_id, realm_id, skills, removed}``: ``skill`` is a pointer."""
    from agent_runtime.skills import remove_workspace_skill

    def call():
        answer = remove_workspace_skill(params["workspace_id"], params["skill"])
        return {**_workspace_row(answer), "removed": answer.changed}

    return _skill_call(rid, params, frozenset({"workspace_id", "skill"}), call)
