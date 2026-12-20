"""Taking the team's copy settles every baseline it touched: one rule, beside the drift walk.

RT-REALM-ADOPTING-THE-TEAMS-COPY-SETTLES-EVERY-BASELINE (review w1118a.40 D11). An operation that only adopts
the team's copy — a pull applier, a take-remote resolve, a revert — must leave nothing to publish. The drift
walk (:mod:`.drift`) is the one definition of "unpublished": per family a hash and a scope. So every adopt
records, for each key it adopted, the hash the walk computes for the body AS WRITTEN, and drops a baseline
entry whose owner left the walk's scope. Four cases had each written their baseline their own way and three
disagreed with the walk: the remote hash for a body written differently (the surface's tombstone union), no
entry at all (take-remote before cae912bae4), and an entry outside the walk's scope (a drawing whose desk left).

The arms, one per family that needs one (the ones a family's own pull runs live in that family's module, so
the families never import back up into ``realm_sync``):

* office actor — :func:`settle_office_actor` (the take-remote resolve; cae912bae4's per-desk settle, moved here);
* office surface — ``office_sync.settle_office_surface`` (the pull's surface arm);
* flow graph — ``flow_graph_sync.settle_flow_graph_scope`` (the pull, take-remote and revert: the walk's scope),
  run here over a workspace's or realm's walk scope;
* persona instance — none here: the walk reads the pull's dropped-steering ledger
  (``persona_instance_sync.pull.body_as_pulled``, 308a54da63), and the revert takes the realm's hash
  (``realm_revert_writes.instance_baseline_after_revert``).

Rejected (D11): a fifth per-case patch, the walk skipping benign cases (a second owner of what the team has),
and subtracting the tombstone union inside the walk (two hash definitions).
"""

from __future__ import annotations

from agent_runtime.office import defaults as office_models
from agent_runtime.vocabulary import OfficeActor

__layer__ = "stores"

__all__ = [
    "OfficeTakeSettle",
    "settle_flow_graph_scope_for_realm",
    "settle_flow_graph_scope_for_workspace",
    "settle_office_actor",
]


def settle_office_actor(workspace_id: str, actor_key: str, actor: OfficeActor | None) -> str | None:
    """ONE desk's entry after the member took the team's copy of it: the adopted desk's hash as the walk computes
    it, or no entry for a desk the team removed (the pull's archive arm pops it with the row). That key only —
    re-baselining the workspace would bless the member's other unpublished office edits. A workspace with no
    realm has no baseline. Returns the realm settled, or ``None``."""

    from agent_runtime.vocabulary import NotFound
    from agent_runtime.realms.sync.office_sync import _actor_key, read_office_baseline, write_office_baseline
    from agent_runtime.store import WorkspaceStore

    try:
        realm_id = WorkspaceStore().get(workspace_id).realm_id
    except NotFound:
        return None
    if not realm_id:
        return None
    baseline = read_office_baseline(realm_id)
    key = _actor_key(workspace_id, actor_key)
    settled = dict(baseline)
    from agent_runtime.agents import scan_instance_visibility
    from agent_runtime.realms.sync.office_sync import shared_actor

    if actor is None or not shared_actor(actor, scan_instance_visibility()):
        settled.pop(key, None)
    else:
        settled[key] = office_models.office_content_hash(actor)
    if settled != baseline:
        write_office_baseline(realm_id, settled)
    return realm_id


def settle_flow_graph_scope_for_workspace(workspace_id: str) -> list[str]:
    """:func:`flow_graph_sync.settle_flow_graph_scope` for the realm a workspace is published into (the take-remote
    resolve holds only a workspace). No realm, nothing to settle."""

    from agent_runtime.vocabulary import NotFound
    from agent_runtime.store import RealmStore, WorkspaceStore

    try:
        realm_id = WorkspaceStore().get(workspace_id).realm_id
        realm = RealmStore().get(realm_id) if realm_id else None
    except NotFound:
        return []
    if realm is None:
        return []
    return settle_flow_graph_scope_for_realm(realm)


def settle_flow_graph_scope_for_realm(realm) -> list[str]:
    """:func:`flow_graph_sync.settle_flow_graph_scope` over the walk's own scope for this realm."""

    from agent_runtime.realms.sync.flow_graph_sync import settle_flow_graph_scope
    from agent_runtime.realms.sync.realm_sync.artifacts import _workspaces_for_realm
    from agent_runtime.realms.sync.realm_sync.drift import flow_graph_walk_scope

    return settle_flow_graph_scope(realm.id, flow_graph_walk_scope(_workspaces_for_realm(realm)))


class OfficeTakeSettle:
    """The settle the office's take-remote resolve is handed (``office.TakeRemoteSettle``): the desk's entry and
    the drawings whose desk left, so the team's copy is never offered back as an unpublished change."""

    actor = staticmethod(settle_office_actor)
    flow_graphs = staticmethod(settle_flow_graph_scope_for_workspace)
