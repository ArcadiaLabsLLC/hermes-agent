"""A workspace's own skills and a realm's folder skills: thin methods over the ``skills`` feature's door,
``agent_runtime.skills``.

Each checks its exact params, calls the door and shapes the answer; a refusal answers ``error.data.reason``
(``invalid_request``, ``workspace_not_found``, ``realm_not_found``, ``realm_not_cloned``, ``skill_not_found``,
``skill_stays_local`` with the share check's code in ``error.data.detail``, ``skill_name_taken``,
``publish_right_required`` with the realm's publish refusal code in ``error.data.detail``)."""
from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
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
    except _Unavailable as exc:
        return err(rid, ERR_HANDLER_FAILED, "Membership could not be checked; try again.",
                   {"reason": "membership_unavailable", "id": str(exc)})
    except SkillGrantRefused as exc:
        data = {"reason": exc.reason.value, **({"detail": exc.detail} if exc.detail else {})}
        return err(rid, _CODES.get(exc.reason.value, ERR_CONFLICT), exc.message, data)


def _workspace_row(answer) -> dict:
    from agent_runtime.vocabulary import skill_pointer_row

    return {"workspace_id": answer.workspace_id, "realm_id": answer.realm_id,
            "skills": [skill_pointer_row(pointer) for pointer in answer.skills]}


@method("runtime.workspace.skills.list", tier=TIER_READ)
def runtime_workspace_skills_list(rid, params, context=None):
    """``{workspace_id}`` -> ``{workspace_id, realm_id, skills}``: the workspace's own skills, sorted, each a
    pointer row ``{pointer, skill, source}``; a workspace the reader may not read is ``workspace_not_found``."""
    from agent_runtime.skills import SkillGrantReason, SkillGrantRefused, workspace_skills
    from .account_fence import access_check
    from .protocol import defer_read
    from agent_runtime.workspaces import Access

    def call():
        workspace_id = params["workspace_id"]
        answer = access_check(params, context).workspace(workspace_id)
        if answer is Access.UNKNOWN:
            return _unavailable(workspace_id)
        # MUTATION: skip this refusal and test_read_accounts' stranger lists another account's workspace skills.
        if answer is not Access.ALLOWED:
            raise SkillGrantRefused(SkillGrantReason.WORKSPACE_NOT_FOUND, "no such workspace")
        return _workspace_row(workspace_skills(workspace_id))

    return defer_read(rid, "runtime.workspace.skills.list", context,
                      lambda: _skill_call(rid, params, frozenset({"workspace_id"}), call, optional=_SCOPED))


def _publish_credential(params: dict):
    """The optional launcher-brokered realm credential (the realm verbs' own object), or ``invalid_request``."""
    from agent_runtime.realm_kit import RealmSyncCredential
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.skills import SkillGrantReason, SkillGrantRefused

    raw = params.get("credential")
    try:
        return None if raw is None else RealmSyncCredential.parse(raw)
    except RealmSyncError:
        raise SkillGrantRefused(SkillGrantReason.INVALID, "credential is not a realm sync credential") from None


_WORKSPACE_SKILL_KEYS, _CREDENTIAL = frozenset({"workspace_id", "skill"}), frozenset({"credential"})
_SCOPED = frozenset({"client_scope"})


class _Unavailable(Exception):
    """A membership the rule could not check: ``membership_unavailable``, never "not yours"."""


def _unavailable(key: str):
    raise _Unavailable(key)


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


def _realm_skill(name, rid, params, context):
    from .protocol import defer_or_inline
    from .realm import _request, _run_verb

    def answer():
        return _run_verb(rid, lambda: _request(name, params, context=context))

    return defer_or_inline(rid, "runtime.realm." + name, context, answer)


@method("runtime.realm.skills.list", tier=TIER_READ)
def runtime_realm_skills_list(rid, params, context=None):
    """A realm's folder skills; a realm the reader may not read is answered as an unknown one."""
    from .account_fence import access_check, refusal
    from .protocol import defer_read
    from .realm import _refusal, _request, _run_verb

    asked = {key: value for key, value in params.items() if key != "client_scope"} if isinstance(params, dict) else params

    def answer():
        realm_id = asked.get("realm_id") if isinstance(asked, dict) else None
        if isinstance(realm_id, str):
            # MUTATION: skip this fence and test_read_accounts' stranger lists another account's realm skills.
            frame = refusal(rid, access_check(params, context).realm(realm_id), "realm_id", realm_id,
                            missing=lambda: _refusal(rid, "not_found", "Realm not found."))
            if frame is not None:
                return frame
        return _run_verb(rid, lambda: _request("skills.list", asked, context=context))

    return defer_read(rid, "runtime.realm.skills.list", context, answer)


@method("runtime.realm.skills.share", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_realm_skills_share(rid, params, context=None):
    return _realm_skill("skills.share", rid, params, context)
