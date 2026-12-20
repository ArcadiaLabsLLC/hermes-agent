"""Selection uses Identity's definition targets. Instance edits and independent copies stay in Identity."""
from __future__ import annotations

from agent_runtime.agents import AgentEditRefused, definition_review
from agent_runtime.store import realm_path
from agent_runtime.realms.sync.realm_sync.git_authorization import _authorize
from agent_runtime.realms.sync.realm_sync.guards import compare, digest, seal
from agent_runtime.realms.sync.realm_sync.holds import offer
from agent_runtime.realms.sync.realm_sync.models import RealmSyncError
from .realm_scope import invalid
from .realm_verbs import realm_agents_show, realm_agents_set

__layer__ = "lanes"


def publish_offer(realm, credential):
    try:
        _authorize(realm, "publish", None, credential, preview=True)
        return offer()
    except RealmSyncError as error:
        return offer(error.code, error.retryable)


def require_publish(realm, credential):
    try:
        _authorize(realm, "publish", None, credential, preview=True)
    except RealmSyncError as error:
        if error.code in {"membership_denied", "role_insufficient"}:
            raise RealmSyncError("publish_right_required", "Publishing permission is required.") from error
        raise


def _definition(key, catalog, authority):
    if key in catalog:
        try:
            target, revision = definition_review(key, authority=authority)
            return dict(persona_id=key, subject=target, profile_revision=revision, select=offer())
        except AgentEditRefused:
            pass
    return dict(persona_id=key, subject=None, profile_revision=None, select=offer("not_found"))


def show(scope, credential, authority):
    try:
        from agent_runtime.realms.sync.realm_sync.artifacts import _workspaces_for_realm
        from agent_runtime.realms.sync.realm_sync.publish_scans import _office_publish_scan
        from agent_runtime.agents import PersonaInstanceStore

        if PersonaInstanceStore().scan_all().unreadable or _office_publish_scan(_workspaces_for_realm(scope.realm)).refused:
            raise RealmSyncError("selection_unavailable", "Required references could not be verified.")
        row = realm_agents_show(scope.realm.id)
        catalog = set(row["catalog"])
        ids = sorted(catalog.union(row["missing"], row["selection"]))
        definitions = [_definition(key, catalog, authority) for key in ids]
        projection = {k: row[k] for k in ("mode", "selection", "catalog", "required")}
        revision = seal("selection", scope.key, digest(realm_path(scope.realm.id)), projection,
                        [d["subject"] for d in definitions])
        return scope.result() | row | dict(selection_revision=revision, definitions=definitions,
                                           actions={"set": publish_offer(scope.realm, credential)})
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise RealmSyncError("selection_unavailable", "Cannot verify the roster.") from exc


def _reference(ref, definitions, current):
    if not isinstance(ref, dict):
        invalid("agents")
    if set(ref) == {"persona_id", "missing"} and ref["missing"] is True:
        key = ref["persona_id"]
        if isinstance(key, str) and key in current["selection"] and key not in current["catalog"]:
            return key
        invalid("agents")
    if set(ref) != {"subject", "expected_profile_revision"} or not isinstance(ref["subject"], dict):
        invalid("agents")
    target = ref["subject"]
    key = target.get("persona_id")
    row = definitions.get(key) if isinstance(key, str) else None
    if not row or not row["subject"] or row["subject"] != target:
        raise RealmSyncError("target_mismatch", "Choose a definition in this installation.")
    compare(ref.get("expected_profile_revision"), row["profile_revision"], "stale_profile_revision")
    return key


def select(scope, p, credential, authority):
    require_publish(scope.realm, credential)
    current = show(scope, credential, authority)
    compare(p.get("expected_selection_revision"), current["selection_revision"])
    choices = p.keys() & {"agents", "workspace", "none"}
    if len(choices) != 1 or any(p[k] is not True for k in choices - {"agents"}):
        invalid("selection")
    agents = None
    if "agents" in p:
        refs = p["agents"]
        if not isinstance(refs, list) or not 1 <= len(refs) <= 200:
            invalid("agents")
        definitions = {d["persona_id"]: d for d in current["definitions"]}
        agents = [_reference(ref, definitions, current) for ref in refs]
        if len(agents) != len(set(agents)):
            invalid("agents")
    options = dict(publish_workspace="workspace" in p, publish_none="none" in p, agents=agents)
    proposed = realm_agents_set(scope.realm.id, dry_run=True, **options)
    changed = any(proposed[k] != current[k] for k in ("mode", "selection"))
    dry = p["dry_run"]
    if changed and not dry:
        realm_agents_set(scope.realm.id, **options)
        current = show(scope, credential, authority)
    elif dry:
        current.update(proposed)
    return dict(current, dry_run=dry, saved=not dry, changed=changed)
