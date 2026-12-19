"""Local store drift against the never-synced baselines, itemized per row.

``store_drift_items`` is the one walk; every count the status envelope carries is
DERIVED from its rows, so a counted change is a change the revert lane can address.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from agent_runtime.agents import InstanceVisibility

from agent_runtime.install_roots import roots
from agent_runtime.board import board_conflict_path
from agent_runtime.office import office_conflict_path, office_dir
from agent_runtime.vocabulary import PersonaInstancesUnreadable, Workspace
from agent_runtime.store import RealmStore
from agent_runtime.realms.sync.realm_sync.families import SyncFamily
from agent_runtime.realms.sync.realm_sync.drift_items import (
    DRIFT_KEY_BOARD_DEF,
    DRIFT_KEY_OFFICE_SURFACE,
    DRIFT_KIND_ADDED,
    DRIFT_KIND_CHANGED,
    DRIFT_KIND_REMOVED,
    StoreDriftItem,
)
from agent_runtime.realms.sync.realm_sync.level_drift import level_store_drift_items
from agent_runtime.realms.sync.realm_sync.lens_recipe_drift import lens_recipe_store_drift_items
from agent_runtime.realms.sync.realm_sync.publish_scans import _office_publish_scan
from agent_runtime.realms.sync.realm_sync.artifacts import _flow_graph_projection

__layer__ = "stores"
__all__ = [
    "DRIFT_WALKS",
    "board_store_drift_items",
    "flow_graph_walk_scope",
    "office_store_drift_items",
    "skill_store_drift_items",
    "store_drift_items",
]


def _drift_visibility() -> InstanceVisibility | None:
    """A short read cannot establish a public addition, edit or removal."""
    from agent_runtime.agents import scan_instance_visibility

    try:
        return scan_instance_visibility()
    except PersonaInstancesUnreadable:
        return None


def _agent_drift_items(realm_id: str, workspaces: list[Workspace]) -> list[StoreDriftItem]:
    visibility = _drift_visibility()
    if visibility is None:
        return []
    walks = (office_store_drift_items, _persona_instance_store_drift_items,
             _flow_graph_store_drift_items, _persona_definition_store_drift_items)
    return [item for walk in walks for item in walk(realm_id, workspaces, visibility=visibility)]


def store_drift_items(realm_id: str, workspaces: list[Workspace]) -> list[StoreDriftItem]:
    """Every drifted store row for this realm, board families first."""

    return [item for walk in DRIFT_WALKS for item in walk(realm_id, workspaces)]


def skill_store_drift_items(realm_id: str) -> list[StoreDriftItem]:
    """The SKILL half of the drift walk, read from git: a realm's skills live in its skills folder in the
    sync clone (``sync_repo.realm_skills_dir``), so a skill has drifted when git reports uncommitted changes under
    ``realms/<realm>/skills/<slug>/`` (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES).

    One row per slug: ``added`` when ``HEAD`` holds no file of it (a new skill folder), ``removed`` when
    its folder is gone from disk (a deleted skill), ``changed`` otherwise. The slug is the folder under
    ``skills/`` holding the changed path's ``SKILL.md`` (a category folder's child for a categorized
    skill). Container blank: a skill belongs to the realm's one folder, not to a workspace. A realm with no
    clone on this machine has no rows.
    """

    from agent_runtime.realms.sync.realm_sync.git_plumbing import sync_git
    from agent_runtime.realms.sync.realm_sync.sync_repo import _realm_subtree, sync_repo_path

    realm = RealmStore().get(realm_id)
    repo = sync_repo_path(realm)
    if not (repo / ".git").exists():
        return []
    subtree_rel = f"realms/{roots.safe_path_token(realm.id)}"
    skills_rel = f"{subtree_rel}/skills"
    git = sync_git(repo)
    changed = git.changed([skills_rel], untracked_all=True)
    if not changed:
        return []
    head = git.resolve("HEAD")
    tracked = git.tree_paths(head) if head else frozenset()
    skills_dir = _realm_subtree(repo, realm.id) / "skills"
    slugs = sorted({slug for change in changed
                    if (slug := _skill_slug_of(change.path.removeprefix(f"{skills_rel}/"), skills_dir, tracked,
                                               skills_rel))})
    items: list[StoreDriftItem] = []
    for slug in slugs:
        # MUTATION: answer DRIFT_KIND_CHANGED for every slug and test_skill_drift_reads_git reddens.
        if not any(path.startswith(f"{skills_rel}/{slug}/") for path in tracked):
            kind = DRIFT_KIND_ADDED
        elif not (skills_dir.joinpath(*slug.split("/")) / "SKILL.md").is_file():
            kind = DRIFT_KIND_REMOVED
        else:
            kind = DRIFT_KIND_CHANGED
        items.append(StoreDriftItem(family=SyncFamily.SKILL, container="", item_key=slug, kind=kind))
    return items


def _skill_slug_of(rel: str, skills_dir: Path, tracked: frozenset[str], skills_rel: str) -> str | None:
    """The skill a path under the skills folder belongs to: its first folder, or ``<category>/<child>``
    when the first folder is a category (no ``SKILL.md`` of its own, on disk or at ``HEAD``)."""

    parts = rel.split("/")
    if len(parts) < 2:
        return None
    top = parts[0]
    if (skills_dir / top / "SKILL.md").is_file() or f"{skills_rel}/{top}/SKILL.md" in tracked or len(parts) < 3:
        return top
    return f"{top}/{parts[1]}"


def _persona_definition_store_drift_items(
    realm_id: str, workspaces: list[Workspace], *, visibility: InstanceVisibility | None = None
) -> list[StoreDriftItem]:
    """The persona-DEFINITION half of the drift walk.

    Scoped exactly as the publish is (``published_realm_persona_ids`` over the
    same office scan) and hashed over the same body the publish would write
    (``local_persona_bodies`` — the resolved record plus the config-only keys),
    against ``read_persona_config_baseline``, which the publish and the pull both
    advance. So a store edit (the launcher's model switcher writes the store) is
    a ``changed`` row, a persona this realm ships and has never synced is
    ``added``, and a publish or a pull that records the body clears it.
    """

    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.realms.sync.persona_config_projection import local_persona_bodies, persona_def_hash
    from agent_runtime.realms.sync.persona_config_pull import read_persona_config_baseline
    from agent_runtime.realms.sync.realm_sync.artifacts import published_realm_persona_ids

    realm = RealmStore().get(realm_id)
    records = {persona.id: persona for persona in ensure_persisted_personas(load_agent_runtime_config())}
    visibility = visibility or _drift_visibility()
    if visibility is None:
        return []
    ids = published_realm_persona_ids(
        realm, workspaces, records, office_persona_ids=_office_publish_scan(workspaces, visibility=visibility).persona_ids
    )
    bodies = local_persona_bodies(ids, records=records)
    baseline = read_persona_config_baseline(realm_id)
    items: list[StoreDriftItem] = []
    for persona_id in sorted(bodies):
        base_hash = baseline.get(persona_id)
        if base_hash is None:
            kind = DRIFT_KIND_ADDED
        elif base_hash != persona_def_hash(bodies[persona_id]):
            kind = DRIFT_KIND_CHANGED
        else:
            continue
        items.append(
            StoreDriftItem(
                family=SyncFamily.PERSONA_DEFINITION, container="", item_key=persona_id, kind=kind
            )
        )
    return items


def flow_graph_walk_scope(workspaces: list[Workspace], *, visibility: InstanceVisibility | None = None) -> set[str]:
    """The drawing walk's scope: the owner desks this realm ships (the publish's own office scan). One owner —
    the walk below and the settle that prunes baseline entries outside it
    (``realm_sync.settle.settle_flow_graph_scope``) read it here."""

    return set(_office_publish_scan(workspaces, visibility=visibility).instance_ids)


def _flow_graph_store_drift_items(
    realm_id: str, workspaces: list[Workspace], *, visibility: InstanceVisibility | None = None
) -> list[StoreDriftItem]:
    """The CANVAS half of the drift walk (canvas-replication w13/h2, revert arm).

    Scoped exactly as the publish is — ``_office_publish_scan(workspaces)
    .instance_ids``, the desks this realm ships — and resolved through
    :func:`_flow_graph_projection`, so the hash compared here is the same
    projected body the publish would have written. A second walk of the graph
    directory would report drawings this realm does not publish, and offer a
    revert whose upstream could never exist.

    Two guards, both the sibling families':

    * a canvas the projection REFUSES (unreadable, no ``graph_id``, an owner
      mismatch) contributes no row. It is already named on the top-level
      ``flow_graphs.unreadable`` list, and a drift row would offer a revert that
      reads a file this machine cannot project.
    * ``removed`` is a baselined graph id with no live canvas behind it — a
      drawing that was reaped or archived here.

    **The container is the OWNER INSTANCE id, not the workspace.** Every other
    family's container is the thing that holds the row (a workspace, a board),
    and for a canvas that is the desk — whose identity in this family IS the
    owner instance id, since graph identity is derived from it
    (``runtime_<instance id>``). It is derived from the graph id itself, so it is
    never blank — which is why the workspace was rejected: a ``removed`` row's
    desk is gone, so its workspace cannot be looked up, and the container would
    have gone blank on exactly the rows an operator most wants to revert.
    (Until 2026-09-06 that also made the row unaddressable, because
    ``parse_item_spec`` refused a blank container; it now accepts one — see that
    function — so this is a naming property, no longer a reachability one.)
    """

    from agent_runtime.board import owner_instance_id_of
    from agent_runtime.realms.sync.flow_graph_sync import flow_graph_baseline_key, read_flow_graph_baseline

    visibility = visibility or _drift_visibility()
    if visibility is None:
        return []
    projection = _flow_graph_projection(flow_graph_walk_scope(workspaces, visibility=visibility), visibility)
    baseline = read_flow_graph_baseline(realm_id)
    prefix = flow_graph_baseline_key("")
    baselined_ids = {key[len(prefix):] for key in baseline if key.startswith(prefix)}

    def _row(graph_id: str, kind: str) -> StoreDriftItem:
        return StoreDriftItem(
            family=SyncFamily.FLOW_GRAPH,
            container=owner_instance_id_of(graph_id),
            item_key=graph_id,
            kind=kind,
        )

    items: list[StoreDriftItem] = []
    current_ids: set[str] = set()
    for graph_id, body_hash in sorted(projection.hashes().items()):
        current_ids.add(graph_id)
        base_hash = baseline.get(flow_graph_baseline_key(graph_id))
        if base_hash is None:
            items.append(_row(graph_id, DRIFT_KIND_ADDED))
        elif base_hash != body_hash:
            items.append(_row(graph_id, DRIFT_KIND_CHANGED))
    for graph_id in sorted(baselined_ids - current_ids):
        if not visibility.is_local(owner_instance_id_of(graph_id)):
            items.append(_row(graph_id, DRIFT_KIND_REMOVED))
    return items


def _persona_instance_store_drift_items(
    realm_id: str, workspaces: list[Workspace], *, visibility: InstanceVisibility | None = None
) -> list[StoreDriftItem]:
    """The replicated-agent half of the drift walk (instance-replication H4).

    Scoped exactly as the mint is: PLACEMENT-BACKED rows whose ``workspace_id``
    belongs to this realm. Canonical channels are excluded, because every member
    derives its own — reporting one as ``added`` would offer the operator a
    publish that the pull door on the other end refuses by design.

    Two under-count guards, both the office family's, both preferring silence to
    a delete-shaped lie:

    * a store whose rows do not fully READ (``scan.unreadable``) contributes NO
      accounting at all. Spending only the rows would hand back a short list, and
      the baseline diff would then report N removals for agents whose files
      merely would not open here.
    * a REPLICA is not drift. That is the baseline-alignment property doing its
      job rather than a special case: the mint recorded the remote hash, so a
      fresh replica's projection equals its baseline entry and the walk below
      simply does not produce a row for it.
    """

    from agent_runtime.realms.sync.persona_instance_sync.projection import shared_instance_body
    from agent_runtime.realms.sync.persona_instance_sync import (
        instance_baseline_key,
        persona_instance_def_hash,
        project_persona_instance,
        read_dropped_steering_ledger,
        read_persona_instance_baseline,
    )
    from agent_runtime.realms.sync.persona_instance_sync.pull import body_as_pulled

    baseline = read_persona_instance_baseline(realm_id)
    ledger = read_dropped_steering_ledger(realm_id)
    visibility = visibility or _drift_visibility()
    if visibility is None:
        return []

    workspace_ids = {ws.id for ws in workspaces}
    prefix = instance_baseline_key("")
    baselined_ids = {key[len(prefix):] for key in baseline if key.startswith(prefix)}
    items: list[StoreDriftItem] = []
    current_ids: set[str] = set()
    by_id = visibility.records

    for instance in by_id.values():
        if visibility.is_local(instance.id):
            continue
        if instance.workspace_id not in workspace_ids:
            continue
        current_ids.add(instance.id)
        base_hash = baseline.get(instance_baseline_key(instance.id))
        body = shared_instance_body(project_persona_instance(instance), visibility.local_ids)
        # A replica the pull minted with an edge dropped (its parent is absent here) is counted
        # against the realm's body, read from the pull's own ledger — never as a local change
        # nobody made (RT-REALM-PULL-SHOWS-AN-UNTOUCHED-AGENT-AS-CHANGED).
        # MUTATION: drop this read and test_the_owners_three_rounds_pull_revert_all_pull_never_show_the_agent_changed reddens.
        body = body_as_pulled(ledger, baseline, instance.id, body) or body
        body_hash = persona_instance_def_hash(shared_instance_body(body, visibility.local_ids))
        if base_hash is None:
            kind = DRIFT_KIND_ADDED
        elif base_hash != body_hash:
            kind = DRIFT_KIND_CHANGED
        else:
            continue
        items.append(
            StoreDriftItem(
                family=SyncFamily.PERSONA_INSTANCE,
                container=str(instance.workspace_id or ""),
                item_key=instance.id,
                kind=kind,
            )
        )
    for instance_id in sorted(baselined_ids - current_ids - visibility.local_ids):
        # A baselined agent that is no longer live here: retired, or moved out of
        # this realm's workspaces. ``container`` comes from the row when there
        # still is one, and is empty when there is not — a guess would be worse
        # than a blank, since the revert lane addresses this family by ID.
        # The blank is ADDRESSABLE since 2026-09-06: ``parse_item_spec`` takes
        # ``persona_instance::<id>``, this row's own ``spec`` echoed back, so a
        # removal is no longer reachable only through ``--all`` (w17/hb's row).
        record = by_id.get(instance_id)
        items.append(
            StoreDriftItem(
                family=SyncFamily.PERSONA_INSTANCE,
                container=str(getattr(record, "workspace_id", "") or ""),
                item_key=instance_id,
                kind=DRIFT_KIND_REMOVED,
            )
        )
    return items


def board_store_drift_items(realm_id: str, workspaces: list[Workspace]) -> list[StoreDriftItem]:
    """The per-row half of :func:`board_store_drift` — see that docstring for
    the semantics; this function IS the walk it counts."""

    from agent_runtime.board import defaults as board_models
    from agent_runtime.board import BoardStore
    from agent_runtime.realms.sync.board_sync import read_board_baseline

    workspace_ids = {ws.id for ws in workspaces}
    baseline = read_board_baseline(realm_id)
    store = BoardStore()
    items: list[StoreDriftItem] = []
    for board in store.list_all():
        if board.workspace_id not in workspace_ids:
            continue
        board_base = baseline.get(f"{board.board_id}:board")
        if board_base != board_models.board_content_hash(board):
            items.append(
                StoreDriftItem(
                    family=SyncFamily.BOARD,
                    container=board.board_id,
                    item_key=DRIFT_KEY_BOARD_DEF,
                    kind=DRIFT_KIND_CHANGED if board_base is not None else DRIFT_KIND_ADDED,
                )
            )
        card_prefix = f"{board.board_id}:card:"
        baseline_card_ids = {key[len(card_prefix):] for key in baseline if key.startswith(card_prefix)}
        current_card_ids: set[str] = set()
        for card in store.list_cards(board.board_id):
            current_card_ids.add(card.card_id)
            if board_conflict_path(board.board_id, card.card_id).exists():
                continue  # HELD: the conflict's to resolve, never Publish's (``publish_keep``)
            base_hash = baseline.get(f"{card_prefix}{card.card_id}")
            if base_hash is None:
                kind = DRIFT_KIND_ADDED
            elif base_hash != board_models.board_content_hash(card):
                kind = DRIFT_KIND_CHANGED
            else:
                continue
            items.append(
                StoreDriftItem(
                    family=SyncFamily.BOARD_CARD,
                    container=board.board_id,
                    item_key=card.card_id,
                    kind=kind,
                )
            )
        for card_id in sorted(baseline_card_ids - current_card_ids):
            if board_conflict_path(board.board_id, card_id).exists():
                continue
            items.append(
                StoreDriftItem(
                    family=SyncFamily.BOARD_CARD,
                    container=board.board_id,
                    item_key=card_id,
                    kind=DRIFT_KIND_REMOVED,
                )
            )
    return items


def office_store_drift_items(
    realm_id: str, workspaces: list[Workspace], *, visibility: InstanceVisibility | None = None
) -> list[StoreDriftItem]:
    """The per-row half of :func:`office_store_drift` — see that docstring for
    the semantics and for both under-count guards; this function IS the walk it
    counts, guards included."""

    from agent_runtime.office import defaults as office_models
    from agent_runtime.office import OfficeStore
    from agent_runtime.realms.sync.office_sync import _actor_key, _surface_key, read_office_baseline

    from agent_runtime.realms.sync.office_sync import shared_actor, shared_surface

    visibility = visibility or _drift_visibility()
    if visibility is None:
        return []
    baseline = read_office_baseline(realm_id)
    store = OfficeStore()
    items: list[StoreDriftItem] = []
    for workspace in workspaces:
        workspace_id = workspace.id
        if not office_dir(workspace_id).exists():
            continue
        try:
            surface = store.get_surface(workspace_id)
        except Exception:  # missing or unreadable: skip the row, never guess
            surface = None
        if surface is not None:
            surface = shared_surface(surface, visibility)
            surface_base = baseline.get(_surface_key(workspace_id))
            if surface_base != office_models.office_content_hash(surface):
                items.append(
                    StoreDriftItem(
                        family=SyncFamily.OFFICE_SURFACE,
                        container=workspace_id,
                        item_key=DRIFT_KEY_OFFICE_SURFACE,
                        kind=DRIFT_KIND_CHANGED if surface_base is not None else DRIFT_KIND_ADDED,
                    )
                )
        try:
            scan = store.scan_actors(workspace_id)
        except Exception:  # unreadable listing is not evidence of removal
            continue
        if scan.unreadable:
            continue
        actor_prefix = _actor_key(workspace_id, "")
        baseline_actor_keys = {key[len(actor_prefix):] for key in baseline if key.startswith(actor_prefix)}
        current_actor_keys: set[str] = set()
        for actor in scan.actors:
            current_actor_keys.add(actor.actor_key)
            if not shared_actor(actor, visibility):
                continue
            # HELD (a pull met this desk changed on both sides, or edited here and deleted by the team): the
            # conflict is the member's to resolve, and a drift row beside it would offer Publish as the exit,
            # over the team's copy (TASK-REALM-DELETE-MEETS-AN-EDIT; the skill family's "both moved -> no row").
            # MUTATION: drop this test and test_a_held_desk_is_not_published_until_the_member_chooses reddens.
            if office_conflict_path(workspace_id, actor.actor_key).exists():
                continue
            base_hash = baseline.get(_actor_key(workspace_id, actor.actor_key))
            if base_hash is None:
                kind = DRIFT_KIND_ADDED
            elif base_hash != office_models.office_content_hash(actor):
                kind = DRIFT_KIND_CHANGED
            else:
                continue
            items.append(
                StoreDriftItem(
                    family=SyncFamily.OFFICE_ACTOR,
                    container=workspace_id,
                    item_key=actor.actor_key,
                    kind=kind,
                )
            )
        for actor_key in sorted(baseline_actor_keys - current_actor_keys - visibility.local_ids):
            if office_conflict_path(workspace_id, actor_key).exists():
                continue
            items.append(
                StoreDriftItem(
                    family=SyncFamily.OFFICE_ACTOR,
                    container=workspace_id,
                    item_key=actor_key,
                    kind=DRIFT_KIND_REMOVED,
                )
            )
    return items


def _skill_drift_walk(realm_id: str, _workspaces: list[Workspace]) -> list[StoreDriftItem]:
    """The skill walk in the table's shape: a skill package belongs to the ONE
    shared skills root, not to a workspace, so the workspaces are not asked."""

    return skill_store_drift_items(realm_id)


#: The drift walk, one family group per entry, in the order the rows are
#: reported (board families first). ``store_drift_items`` iterates this and
#: nothing else, so a family is in the walk if and only if it is listed here.
DRIFT_WALKS: Final[tuple[Callable[[str, list[Workspace]], list[StoreDriftItem]], ...]] = (
    board_store_drift_items,
    _agent_drift_items,
    _skill_drift_walk,
    level_store_drift_items,
    lens_recipe_store_drift_items,
)
