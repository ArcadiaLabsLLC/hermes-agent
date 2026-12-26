"""A workspace's own skills and a realm's folder skills: thin methods over the ``skills`` feature's door,
``agent_runtime.skills``.

Each checks its exact params, calls the door and shapes the answer; a refusal answers ``error.data.reason``
(``invalid_request``, ``workspace_not_found``, ``realm_not_found``, ``realm_not_cloned``, ``skill_not_found``,
``skill_stays_local`` with the share check's code in ``error.data.detail``, ``skill_name_taken``,
``publish_right_required`` with the realm's publish refusal code in ``error.data.detail``)."""
from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ, Refusal
from agent_runtime.serve_methods import ERR_INVALID_PARAMS, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import changes

__layer__ = "lanes"


def _skill_call(rid, params, keys: frozenset[str], call, *, optional: frozenset[str] = frozenset()):
    if not isinstance(params, dict) or not keys <= set(params) <= keys | optional or not all(
            isinstance(params[key], str) and params[key].strip() for key in keys):
        return err(rid, ERR_INVALID_PARAMS, f"{' and '.join(sorted(keys))} required.", {"reason": "invalid_request"})
    return ok(rid, call())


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
    from agent_runtime.serve_methods import defer_read
    from agent_runtime.workspace_access import Access

    def call():
        workspace_id = params["workspace_id"]
        answer = access_check(params, context).workspace(workspace_id)
        if answer is Access.UNKNOWN:
            raise _Unavailable(workspace_id)
        # MUTATION: skip this refusal and test_read_accounts' stranger lists another account's workspace skills.
        if answer is not Access.ALLOWED:
            raise SkillGrantRefused(SkillGrantReason.WORKSPACE_NOT_FOUND, "no such workspace")
        return _workspace_row(workspace_skills(workspace_id))

    return defer_read(rid, "runtime.workspace.skills.list", context,
                      lambda: _skill_call(rid, params, frozenset({"workspace_id"}), call, optional=_SCOPED))


def _publish_credential(params: dict):
    """The optional launcher-brokered realm credential (the realm verbs' own object), or ``invalid_request``."""
    from agent_runtime.realm_membership import RealmSyncCredential
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.skills import SkillGrantReason, SkillGrantRefused

    raw = params.get("credential")
    try:
        return None if raw is None else RealmSyncCredential.parse(raw)
    except RealmSyncError:
        raise SkillGrantRefused(SkillGrantReason.INVALID, "credential is not a realm sync credential") from None


_WORKSPACE_SKILL_KEYS, _CREDENTIAL = frozenset({"workspace_id", "skill"}), frozenset({"credential"})
_SCOPED = frozenset({"client_scope"})


class _Unavailable(Refusal):
    """A membership the rule could not check: ``membership_unavailable``, never "not yours"."""

    reason, code = "membership_unavailable", "unavailable"

    def __init__(self, key: str):
        super().__init__(key)
        self.data = {"id": key}


@method("runtime.workspace.skills.add", tier=TIER_CONSOLE, takes_client_scope=False)
@changes("workspace_id")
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
@changes("workspace_id")
def runtime_workspace_skills_remove(rid, params, context=None):
    """``{workspace_id, skill, credential?}`` -> ``{workspace_id, realm_id, skills, removed}``: ``skill`` is a
    pointer; the publish right as for add."""
    from agent_runtime.skills import remove_workspace_skill

    def call():
        answer = remove_workspace_skill(params["workspace_id"], params["skill"], _publish_credential(params))
        return {**_workspace_row(answer), "removed": answer.changed}

    return _skill_call(rid, params, _WORKSPACE_SKILL_KEYS, call, optional=_CREDENTIAL)


@method("runtime.realm.skills.list", tier=TIER_READ)
def runtime_realm_skills_list(rid, params, context=None):
    """A realm's folder skills; a realm the reader may not read is answered as an unknown one."""
    from .account_fence import access_check, refusal
    from agent_runtime.serve_methods import defer_read, refused_frame
    from agent_runtime.vocabulary import NotFound
    from .realm import _request

    asked = {key: value for key, value in params.items() if key != "client_scope"} if isinstance(params, dict) else params

    def answer():
        realm_id = asked.get("realm_id") if isinstance(asked, dict) else None
        if isinstance(realm_id, str):
            # MUTATION: skip this fence and test_read_accounts' stranger lists another account's realm skills.
            frame = refusal(rid, access_check(params, context).realm(realm_id), "realm_id", realm_id,
                            missing=lambda: refused_frame(rid, "runtime.realm.skills.list", NotFound("realm")))
            if frame is not None:
                return frame
        return ok(rid, _request("skills.list", asked, context=context))

    return defer_read(rid, "runtime.realm.skills.list", context, answer)


@method("runtime.skills.links.list", tier=TIER_READ)
def runtime_skills_links_list(rid, params, context=None):
    """Every skill copied into a realm on this computer: ``{links: [{copy, origin, state, copy_saved_here}], complete}``.
    A link shows only to who may read both its realms, and one of the person's own skills only at this machine."""
    from .account_fence import access_check
    from agent_runtime.realms import linked_skills
    from agent_runtime.serve_methods import defer_read
    from agent_runtime.workspace_access import Access

    def answer():
        check, told = access_check(params, context), {Access.ALLOWED: True, Access.UNKNOWN: None}
        # MUTATION: answer True for None and test_paired_account_writes' member hears of the owner's own skill.
        return ok(rid, linked_skills(lambda realm_id: check.reader.unbounded or (
            realm_id is not None and told.get(check.realm(realm_id), False))))

    return defer_read(rid, "runtime.skills.links.list", context, answer)


@method("runtime.realm.skills.share", tier=TIER_CONSOLE, takes_client_scope=False)
@changes("realm_id")
def runtime_realm_skills_share(rid, params, context=None):
    """The skill ``pointer`` names is copied into the realm and stays where it is; one of another realm only if the caller
    may read that realm."""
    return _takes_from_a_realm(rid, params, context, "runtime.realm.skills.share")


def _takes_from_a_realm(rid, params, context, name):
    from agent_runtime.serve_methods import defer_or_inline
    from .realm import _request

    def answer():
        # MUTATION: skip this fence and test_a_skill_is_copied_only_out_of_a_realm_the_account_may_read's stranger
        # copies another account's skill.
        return _unreadable_origin(rid, params, context, name) or ok(rid, _request(
            name.removeprefix("runtime.realm."), params, context=context))

    return defer_or_inline(rid, name, context, answer)


@method("runtime.realm.skills.sync", tier=TIER_CONSOLE, takes_client_scope=False)
@changes("realm_id")
def runtime_realm_skills_sync(rid, params, context=None):
    """The realm's linked skill is brought in step with the one ``pointer`` names in the other realm, on this computer:
    previewed with the difference (``dry_run``), then pressed. The right to read that realm is asked each time."""
    return _takes_from_a_realm(rid, params, context, "runtime.realm.skills.sync")


@method("runtime.realm.skills.settle", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_realm_skills_settle(rid, params, context=None):
    """The person's own skill takes what the realm's copy of it holds (``choice`` ``realm``), or keeps its own
    (``mine``): previewed with the difference (``dry_run``), then pressed."""
    return _on_this_machine(rid, params, context, "skills.settle")


@method("runtime.realm.skills.put_back", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_realm_skills_put_back(rid, params, context=None):
    """The person's version of a skill that gave way to the realm's stands where it stood again: previewed with the
    difference (``dry_run``), then pressed."""
    return _on_this_machine(rid, params, context, "skills.put_back")


def _on_this_machine(rid, params, context, name):
    from agent_runtime.serve_methods import defer_or_inline
    from .realm import _request

    return defer_or_inline(rid, "runtime.realm." + name, context, lambda: ok(rid, _request(name, params, context=context)))


def _unreadable_origin(rid, params, context, name):
    from agent_runtime.serve_methods import refused_frame
    from agent_runtime.skills import SkillGrantReason, SkillGrantRefused
    from agent_runtime.vocabulary import SkillPointerError, parse_skill_pointer
    from .account_fence import realm_read_refusal

    try:
        pointer = parse_skill_pointer(str(params.get("pointer")))
    except (SkillPointerError, AttributeError):
        return None  # the request's own check says so
    if pointer.realm_id is None:
        return None
    return realm_read_refusal(rid, context, pointer.realm_id, lambda: refused_frame(
        rid, name, SkillGrantRefused(
            SkillGrantReason.SKILL_NOT_FOUND, f"no skill package at {str(pointer)!r} on this machine")))
