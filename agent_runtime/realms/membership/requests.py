"""The reviewed realm operations, shared by local and served requests."""
from __future__ import annotations

import hashlib

from agent_runtime.store import realm_write_lock
from agent_runtime.realm_membership import _authorize
from agent_runtime.realm_kit import record_baseline_path
from agent_runtime.realm_git import compare, digest, pinned, seal, tips, tree_digest
from agent_runtime.realm_sync import changed_file, changed_rows, realm_sync_history, require_history_version, waiting_files
from agent_runtime.realm_sync import document_holds, live_holds, offer, resolve
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_sync import last_pull, names_told
from agent_runtime.realm_kit import MEMBER_ACCESS_REASONS
from agent_runtime.realm_git import _realm_subtree, sync_repo_path
from . import realm_verbs as verbs
from .realm_params import REALM_FIELDS, REALM_REQUIRED
from agent_runtime.realm_sync import checked_scope, check_install, invalid, realm_detail, text
from .realm_selection import publish_offer, select, show

__layer__ = "lanes"


def sync_revision(realm, scope, artifacts=None):
    """The reviewed revision of a realm's sync state: both git tips, the index, the artifacts' bytes, the realm's
    subtree and record baselines and the adopted head, sealed with this install's comparison key."""
    from agent_runtime.realm_sync import _resolve_artifacts_with_projection

    repo = sync_repo_path(realm)
    if artifacts is None:
        artifacts = _resolve_artifacts_with_projection(realm.id).artifacts
    image = sorted((item.relative_path, hashlib.sha256(item.read_bytes()).hexdigest()) for item in artifacts)
    return seal("sync", scope, tips(repo), digest(repo / ".git/index"), image, tree_digest(_realm_subtree(repo, realm.id)),
                tree_digest(record_baseline_path(realm.id).parent), digest(repo / ".git/hermes/adopted_head.txt"))


def _status(scope, p, credential, caller):
    data = verbs.realm_sync_status(scope.realm.id, credential=credential)
    scope = checked_scope(p, caller)
    realm = scope.realm
    holds, documents = live_holds(scope), document_holds(scope)
    try:
        _authorize(realm, "pull", None, credential, preview=True)
        pull = offer()
    except RealmSyncError as exc:
        pull = offer(exc.code, exc.retryable)
    blocked = "sync_conflict" if data["conflicts"] else None
    publish = blocked or ("sync_behind" if data["behind"] else None)
    if not data["store_adopted"]:
        publish = "sync_not_adopted"
    any_held = any(row["hold_revision"] for row in [*holds["items"], *documents["items"]])
    actions = dict(history=offer(), pull=offer(blocked) if blocked else pull,
                   publish=offer(publish) if publish else publish_offer(realm, credential),
                   revert=offer(), resolve=offer(None if any_held else "hold_unavailable"))
    pulled = last_pull(realm)
    return data | scope.result() | dict(sync_revision=sync_revision(realm, scope.key), actions=actions,
                                        holds=holds, document_holds=documents, last_pull_outcome=pulled,
                                        names=names_told(data["store_drift"], pulled.get("outcomes"), pulled.get("records_refused"),
                                                         holds["items"]))


def _changes(scope, p):
    realm, path = scope.realm, p.get("path")
    waiting = waiting_files(realm)
    if path is None:
        return {"realm_id": realm.id, "revision": sync_revision(realm, scope.key, waiting.artifacts),
                "changes": changed_rows(realm, waiting)}
    # MUTATION: diff any file of the clone and test_only_a_listed_file_is_shown_and_never_one_with_a_key reddens.
    if not isinstance(path, str) or path not in waiting.files:
        invalid("path")
    return {"realm_id": realm.id} | changed_file(realm, waiting.files[path])


def _revert(scope, p):
    realm = scope.realm
    items = p.get("items")
    if ("all" in p) == ("items" in p):
        invalid("items")
    if "all" in p:
        if p["all"] is not True:
            invalid("all")
    elif (not isinstance(items, list) or not 1 <= len(items) <= 200
          or any(not isinstance(v, str) or not v.strip() for v in items) or len(set(items)) != len(items)):
        invalid("items")
    if "to" in p:
        require_history_version(realm, p["to"])
    elif "all" in p:
        from agent_runtime.realm_git import _reset_clone_to_team_copy
        from agent_runtime.realm_revert import keep_unsent_skills
        from agent_runtime.realm_sync import reset_preview
        from agent_runtime.realm_kit import _safe_display_path

        live = sync_repo_path(realm)
        if _reset_clone_to_team_copy(live, dry_run=True):
            with reset_preview(realm) as clone:
                reset = _reset_clone_to_team_copy(clone)
                plan = verbs.realm_sync_revert(realm.id, revert_all=True, dry_run=True)
            compare(p["expected_sync_revision"], sync_revision(realm, scope.key))
            if p["dry_run"]:
                unsent = [row.as_dict() for row in keep_unsent_skills(realm.id, live, dry_run=True)]
                return dict(plan, clone_reset=reset, sync_repo=_safe_display_path(live), items=[*plan["items"], *unsent],
                            count=plan["count"] + len(unsent), reverted=plan["reverted"] + len(unsent))
    return verbs.realm_sync_revert(realm.id, items=items, revert_all="all" in p, to=p.get("to"), dry_run=p["dry_run"])


def _transfer(name, scope, p, credential):
    realm = scope.realm
    if name in {"sync.pull", "sync.publish"}:
        from agent_runtime.realm_kit import refuse_if_revoked
        refuse_if_revoked(realm, credential_admitted=credential is not None and credential.admits_realm(realm), preview=True)
    compare(p.get("expected_sync_revision"), sync_revision(realm, scope.key))
    with pinned(sync_repo_path(realm)):
        if name == "sync.revert":
            return scope.result() | _revert(scope, p)
        if name == "sync.pull":
            result = verbs.realm_sync_pull(realm.id, dry_run=p["dry_run"], credential=credential)
            return scope.result() | result | dict(holds=live_holds(scope), document_holds=document_holds(scope))
        seen = p.get("agent_skills", {})
        if not isinstance(seen, dict) or any(not isinstance(text, str) for pair in seen.items() for text in pair):
            invalid("agent_skills")
        result = verbs.realm_sync_publish(realm.id, dry_run=p["dry_run"], credential=credential,
                                          agent_skills=seen)
        if p["dry_run"]:
            result.update(publication="preview", commit_sha=None)
        return scope.result() | result


def _realm_operation(name, scope, p, credential, caller, authority):
    from .realm_sharing import put_back, settle_own, skills, sync_link

    handlers = {
        "sync.history": lambda: scope.result() | realm_sync_history(
            scope.realm.id, limit=p.get("limit", 50), cursor=p.get("cursor"), scope=scope.key),
        "sync.status": lambda: _status(scope, p, credential, caller),
        "sync.changes": lambda: _changes(scope, p),
        "sync.resolve": lambda: resolve(scope, p),
        "agents.show": lambda: show(scope, credential, authority),
        "agents.set": lambda: select(scope, p, credential, authority),
        "skills.list": lambda: skills(name, scope, p, credential),
        "skills.share": lambda: skills(name, scope, p, credential),
        "skills.sync": lambda: sync_link(scope, p, credential),
        "skills.settle": lambda: settle_own(scope, p),
        "skills.put_back": lambda: put_back(scope, p),
    }
    if name in {"sync.publish", "sync.pull", "sync.revert"}:
        return _transfer(name, scope, p, credential)
    return handlers[name]()


def _adoption(p, credential, owner):
    installation = check_install(p)
    result = verbs.realm_adopt(credential, server_id=text(p, "server_id"), dry_run=p["dry_run"],
                               sort=text(p, "sort") if "sort" in p else None, owner=owner)
    return dict(result, install_id=installation)


def _notice(p, owner, occurred_at):
    installation = check_install(p)
    reason = text(p, "reason")
    if verbs._revoked_reason(reason) in MEMBER_ACCESS_REASONS and occurred_at is None:
        invalid("occurred_at")
    server = text(p, "server_name") if "server_name" in p else None
    return dict(verbs.realm_mark_revoked(text(p, "realm_id"), reason=reason, server_name=server,
                                         occurred_at=occurred_at, reader=owner), install_id=installation)


@realm_write_lock()
def realm_request(name, params, *, caller=None, authority=None, owner=None, occurred_at=None, credential=None):
    """One realm verb. *authority* (the serve's ``AuthorizedCaller``) is what the agent definition reviews of
    ``agents.show`` / ``agents.set`` are offered as; *caller* scopes the rest."""
    p = params
    fields = REALM_FIELDS[name]
    if not isinstance(p, dict) or p.keys() - fields:
        invalid("params")
    if "yes" in p and type(p["yes"]) is not bool:
        invalid("yes")
    if "yes" in fields and p.get("dry_run") is not True and p.get("yes") is not True:
        raise RealmSyncError("confirmation_required", "Confirm this action.")
    if "dry_run" in fields and type(p.get("dry_run")) is not bool:
        invalid("dry_run")
    if "credential" in p:
        if not isinstance(p["credential"], dict):
            invalid("credential")
        from agent_runtime.realm_membership import RealmSyncCredential
        credential = RealmSyncCredential.parse(p["credential"])
    for key in sorted(REALM_REQUIRED[name] - p.keys()):
        invalid(key)
    boundary = {
        "get": lambda: realm_detail(p),
        "adopt": lambda: _adoption(p, credential, owner),
        "revoked": lambda: _notice(p, owner, occurred_at),
    }
    if name in boundary:
        return boundary[name]()
    scope = checked_scope(p, caller)
    return _realm_operation(name, scope, p, credential, caller, authority)


@realm_write_lock()
def local_review(name, realm_id, *, workspace_id=None, credential=None, authority=None, **options):
    """The local operator addresses the selected store directly. Never manufacture a write guard."""
    from agent_runtime.install_roots import ensure_install_identity
    from agent_runtime.install_roots import roots
    from agent_runtime.store import RealmStore
    from agent_runtime.vocabulary import STDIO_OWNER
    from agent_runtime.realm_sync import binding

    installation = ensure_install_identity(roots.store_root()).install_id
    revision = binding(RealmStore().get(realm_id), installation)["binding_revision"]
    p = dict(install_id=installation, realm_id=realm_id, workspace_id=workspace_id, expected_binding=revision)
    if name == "held":
        return live_holds(checked_scope(p, STDIO_OWNER))
    return realm_request(name, p | options, caller=STDIO_OWNER, authority=authority, credential=credential)
