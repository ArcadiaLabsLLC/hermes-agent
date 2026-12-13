"""A workspace's own skills and a realm's folder skills: thin methods over the ``skills`` feature's door,
``agent_runtime.skills``.

Each checks its exact params, calls the door and shapes the answer; a refusal answers ``error.data.reason``
(``invalid_request``, ``workspace_not_found``, ``realm_not_found``, ``realm_not_cloned``, ``skill_not_found``,
``skill_stays_local`` with the share check's code in ``error.data.detail``, ``skill_name_taken``,
``publish_right_required`` with the realm's publish refusal code in ``error.data.detail``)."""
from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

_CODES = {"invalid_request": ERR_INVALID_PARAMS, "workspace_not_found": ERR_NOT_FOUND,
          "realm_not_found": ERR_NOT_FOUND, "skill_not_found": ERR_NOT_FOUND}


def _skill_call(rid, params, keys: frozenset[str], call, *, optional: frozenset[str] = frozenset()):
    from agent_runtime.skills import SkillGrantRefused

    if not isinstance(params, dict) or not keys <= set(params) <= keys | optional or not all(
            isinstance(params[key], str) and params[key].strip() for key in keys):
        return err(rid, ERR_INVALID_PARAMS, f"{' and '.join(sorted(keys))} required.", {"reason": "invalid_request"})
    try:
        return ok(rid, call())
    except SkillGrantRefused as exc:
        data = {"reason": exc.reason.value, **({"detail": exc.detail} if exc.detail else {})}
        return err(rid, _CODES.get(exc.reason.value, ERR_CONFLICT), exc.message, data)


def _workspace_row(answer) -> dict:
    from agent_runtime.vocabulary import skill_pointer_row

    return {"workspace_id": answer.workspace_id, "realm_id": answer.realm_id,
            "skills": [skill_pointer_row(pointer) for pointer in answer.skills]}


@method("runtime.workspace.skills.list", tier=TIER_READ, takes_client_scope=False)
def runtime_workspace_skills_list(rid, params, context=None):
    """``{workspace_id}`` -> ``{workspace_id, realm_id, skills}``: the workspace's own skills, sorted, each a
    pointer row ``{pointer, skill, source}``."""
    from agent_runtime.skills import workspace_skills

    return _skill_call(rid, params, frozenset({"workspace_id"}),
                 lambda: _workspace_row(workspace_skills(params["workspace_id"])))


def _publish_credential(params: dict):
    """The optional launcher-brokered realm credential (the realm verbs' own object), or ``invalid_request``."""
    from agent_runtime.realms import RealmSyncCredential
    from agent_runtime.realms import RealmSyncError
    from agent_runtime.skills import SkillGrantReason, SkillGrantRefused

    raw = params.get("credential")
    try:
        return None if raw is None else RealmSyncCredential.parse(raw)
    except RealmSyncError:
        raise SkillGrantRefused(SkillGrantReason.INVALID, "credential is not a realm sync credential") from None


_WORKSPACE_SKILL_KEYS, _CREDENTIAL = frozenset({"workspace_id", "skill"}), frozenset({"credential"})


@method("runtime.workspace.skills.add", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_workspace_skills_add(rid, params, context=None):
    """``{workspace_id, skill, credential?}`` -> ``{workspace_id, realm_id, skills, added}``: ``skill`` is a
    pointer (``local/<skill>`` or ``realm/<realm>/<skill>``; a bare name is ``invalid_request``, one whose skill
    is not there ``skill_not_found``) and joins the workspace's own list; its realm's folder is not touched. A
    workspace in a realm changes only for someone who may publish it (``credential``, the realm verbs' brokered
    object, for a server realm): else ``publish_right_required``."""
    from agent_runtime.skills import add_workspace_skill

    def call():
        answer = add_workspace_skill(params["workspace_id"], params["skill"], _publish_credential(params))
        return {**_workspace_row(answer), "added": answer.changed}

    return _skill_call(rid, params, _WORKSPACE_SKILL_KEYS, call, optional=_CREDENTIAL)


@method("runtime.workspace.skills.remove", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_workspace_skills_remove(rid, params, context=None):
    """``{workspace_id, skill, credential?}`` -> ``{workspace_id, realm_id, skills, removed}``: ``skill`` is a
    pointer; the publish right as for add."""
    from agent_runtime.skills import remove_workspace_skill

    def call():
        answer = remove_workspace_skill(params["workspace_id"], params["skill"], _publish_credential(params))
        return {**_workspace_row(answer), "removed": answer.changed}

    return _skill_call(rid, params, _WORKSPACE_SKILL_KEYS, call, optional=_CREDENTIAL)


@method("runtime.realm.skills.list", tier=TIER_READ, takes_client_scope=False)
def runtime_realm_skills_list(rid, params, context=None):
    """``{realm_id}`` -> ``{realm_id, skills}``: every skill package in the realm's skills folder, by name, each a
    pointer row ``{pointer, skill, source}`` plus ``description`` and ``changed`` (an uncommitted change the
    realm's next publish commits); a realm this machine holds no clone of answers ``skills: []``."""
    from agent_runtime.skills import realm_folder_skills

    return _skill_call(rid, params, frozenset({"realm_id"}),
                       lambda: {"realm_id": params["realm_id"], "skills": realm_folder_skills(params["realm_id"])})


@method("runtime.realm.skills.share", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_realm_skills_share(rid, params, context=None):
    """``{realm_id, pointer}`` -> ``{old, new, agents_repointed, workspaces_repointed}``: ``pointer`` is a local
    skill (``local/<skill>``); its folder moves into the realm's skills folder and every persona, instance and
    workspace list that pointed at it points at ``realm/<realm>/<skill>``. ``old`` and ``new`` are pointer rows.
    The move is an uncommitted change in the realm's clone, committed by its next ``runtime.realm.sync.publish``."""
    from agent_runtime.agents import repoint_agent_skill
    from agent_runtime.skills import SkillGrantReason, SkillGrantRefused, share_skill_into_realm
    from agent_runtime.vocabulary import SkillPointerError, parse_skill_pointer, skill_pointer_row

    def call():
        try:
            pointer = parse_skill_pointer(params["pointer"])
        except SkillPointerError:
            raise SkillGrantRefused(SkillGrantReason.INVALID,
                                    f"pointer must be local/<skill>: {params['pointer']!r}") from None
        shared = share_skill_into_realm(pointer, params["realm_id"], repoint_agents=repoint_agent_skill)
        return {"old": skill_pointer_row(shared.old), "new": skill_pointer_row(shared.new),
                "agents_repointed": shared.agents_repointed, "workspaces_repointed": shared.workspaces_repointed}

    return _skill_call(rid, params, frozenset({"realm_id", "pointer"}), call)
