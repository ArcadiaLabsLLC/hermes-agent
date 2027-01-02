"""``pull_realm_sync``: overwrite the generic families, then run every applier in order.

The generic overwrite is ``pull_overwrite``, the secret scan both verbs run is ``secret_scan``, and what a pull
reports plus the workspace tombstones it applies last is ``pull_accounting``; this module holds the verb, the
applier table and its order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, NamedTuple


if TYPE_CHECKING:
    from agent_runtime.realm_membership import RealmSyncCredential

from agent_runtime.vocabulary import Realm
from agent_runtime.skills import HARNESS_SKILLS, install_harness_skills
from agent_runtime.store import RealmStore, WorkspaceStore, realm_write_lock
from .preview import preview_checkout
from agent_runtime.realm_kit import RealmMembershipProvider, RealmSyncError
from agent_runtime.realm_membership import host_refusal_reported
from agent_runtime.realm_membership import _authorize
from agent_runtime.realm_git import _git_state, _has_remote, sync_git
from agent_runtime.realm_sync.sync_repo import _ensure_sync_repo
from agent_runtime.realm_sync.first_pull import pull_team_copy
from agent_runtime.realm_git import LookedFiles, _realm_subtree
from agent_runtime.realm_sync.persona_artifacts import _artifacts_from_subtree
from agent_runtime.realm_sync.artifacts import skill_folder_artifacts
from agent_runtime.realm_sync.sidecar import _append_realm_sync_event, _sync_result, _timestamp_file, _write_sync_sidecar
from agent_runtime.realm_sync.own_skills import kept_skills
from agent_runtime.realm_sync.record_merge import held_record_keys
from agent_runtime.realm_sync.pull_overwrite import _overwrite_generic_families
from agent_runtime.realm_sync.secret_scan import _assert_no_secret_artifacts, files_with_keys
from agent_runtime.realm_sync.pull_accounting import _apply_workspace_tombstones, _pull_accounting

__layer__ = "lanes"
__all__ = [
    "ARTIFACTS_UPDATED_KEY",
    "DROPPED_LOCAL_CHANGES_KEY",
    "FILES_WITH_KEYS_KEY",
    "PULL_APPLIERS",
    "PullApplier",
    "_PullRun",
    "_pull_flow_graphs",
    "_pull_level",
    "_pull_map",
    "_pull_office",
    "_pull_persona_config",
    "_pull_persona_instances",
    "_pull_prefab",
    "_pull_profile_files",
    "_pull_shared_chats",
    "_pull_workspace_tombstones",
    "pull_realm_sync",
]

#: The pull envelope's count of the store-record artifacts this pull WROTE: 0 for a pull that brought
#: nothing new. ``artifacts`` stays the whole list the realm holds (RT-REALM-IDLE-PULL-SAYS-ARTIFACTS-UPDATED;
#: Eternia reads this count, MC-REALM-IDLE-PULL-SAYS-ARTIFACTS-UPDATED).
ARTIFACTS_UPDATED_KEY = "artifacts_updated"

#: The pull envelope's list of this member's PUBLISHED-but-not-pushed changes the team's copy replaced: a
#: publish that lost the race to a teammate who deleted (or edited) the same document, settled remote-wins
#: by the merge (``git_plumbing._merge_remote``, TASK-REALM-DELETE-MEETS-AN-EDIT). Realm-subtree-relative paths,
#: sorted; ``[]`` when nothing was dropped. The member's store copy is then decided by the family appliers
#: as any other pull's is (an edit meeting a delete is a HOLD), so this says what the clone gave up, never
#: that the store did.
DROPPED_LOCAL_CHANGES_KEY = "dropped_local_changes"

#: The pull envelope's list of the files the team holds that look like they hold a password or a key
#: (``secret_scan.files_with_keys``): a pull does not stop over them, so it says so.
FILES_WITH_KEYS_KEY = "files_with_keys"


@realm_write_lock()
def pull_realm_sync(
    realm_id: str,
    *,
    dry_run: bool = False,
    membership: RealmMembershipProvider | None = None,
    credential: RealmSyncCredential | None = None,
) -> dict[str, Any]:
    """Pull this realm: the generic overwrite loop, then every applier in
    ``PULL_APPLIERS`` order, then the skill reconcile and the report. The merge
    itself updates the realm's skills folder in place (``sync_repo.realm_skills_dir``), so
    every agent pointing there reads the new version. A clone
    or pull the git host refuses for its authorization is reported to the
    backend first (``host_refusal``, RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH)."""

    realm = RealmStore().get(realm_id)
    if dry_run:
        _authorize(realm, "pull", membership, credential, preview=True)
        with preview_checkout(realm, credential) as repo:
            return _pull_realm_sync(realm, repo, dry_run=True, credential=credential)
    from .pull_receipt import taking
    with host_refusal_reported(realm, credential):
        _authorize(realm, "pull", membership, credential)
        with taking(realm) as operation:
            repo = _ensure_sync_repo(realm, credential=credential)
            return _pull_realm_sync(realm, repo, dry_run=False, credential=credential, operation=operation)


def _pull_realm_sync(realm, repo: Path, *, dry_run: bool, credential, operation=None) -> dict[str, Any]:
    git = _git_state(repo)
    if git["conflicts"]:
        raise RealmSyncError("sync_conflict", "Realm sync repo has unresolved git conflicts.", safe_details={"conflicts": git["conflicts"]})
    dropped: tuple[str, ...] = ()
    if _has_remote(repo):
        dropped = pull_team_copy(realm, repo, credential=credential, dry_run=dry_run,
                                 published_before=any(_timestamp_file(repo, name) for name in
                                                      ("last_publish.txt", "last_local_publish.txt")))
    subtree = _realm_subtree(repo, realm.id)
    artifacts = _artifacts_from_subtree(subtree)
    # The skills folder has no destination (the folder is their home), so its files are scanned beside the
    # artifacts: a pulled skill holding a secret refuses the pull as any pulled artifact does.
    looked = LookedFiles(realm.id, subtree=subtree)
    _assert_no_secret_artifacts([*artifacts, *skill_folder_artifacts(subtree)], looked=looked)
    if dry_run:
        from .pull_receipt import last_pull
        from agent_runtime.realm_git import sync_repo_path
        return _sync_result(realm, "pull", "dry_run", artifacts, repo=sync_repo_path(realm), git=_git_state(repo), changed=False) | {
            ARTIFACTS_UPDATED_KEY: 0, "taken": False, "last_pull_outcome": last_pull(realm)}
    # A workspace record here that cannot be read stops the pull before it writes: the team's copy never replaces it.
    # MUTATION: drop this read and test_a_pull_leaves_a_broken_record_alone finds the team's bytes in the file.
    WorkspaceStore().list_all(include_archived=True)
    written, rehomed, refused = _overwrite_generic_families(artifacts, realm=realm)
    run = _PullRun(realm=realm, subtree=subtree, changed=bool(written) or rehomed)
    for applier in PULL_APPLIERS:
        if applier.apply(run):
            run.changed = True
    # Every applier finished: the store now holds what the clone holds (``adoption``). A pull that
    # raised above leaves the marker where it was, so status reads "pull", and publish refuses.
    # MUTATION: record before the appliers and
    # test_a_pull_merged_but_not_adopted_reads_pull_and_publish_refuses_until_the_pull_finishes reddens.
    from agent_runtime.realm_sync.adoption import record_adopted_head

    record_adopted_head(repo)
    if run.changed:
        from agent_runtime.work import brain_paths_changed as changed

        changed("realm.pulled")
    # Every Harness skill, once: a persona's list only points into this same set (harness_required_skills_for_persona).
    install_results = install_harness_skills(skills=sorted(HARNESS_SKILLS))
    git_after = _git_state(repo)
    result = _sync_result(run.realm, "pull", "pulled", artifacts, repo=repo, git=git_after, changed=run.changed)
    families = _pull_accounting(run, install_results)
    result.update(families)
    # MUTATION: answer len(artifacts) and test_an_idle_pull_answers_no_artifact_updated reds.
    result[ARTIFACTS_UPDATED_KEY] = written
    # MUTATION: answer [] and test_a_committed_edit_meeting_a_teammates_delete_takes_the_team_copy reddens.
    result[DROPPED_LOCAL_CHANGES_KEY] = _subtree_relative(dropped, repo=repo, subtree=subtree)
    result["kept_skills"] = kept_skills(realm.id)
    result[FILES_WITH_KEYS_KEY] = files_with_keys(subtree, looked)
    # The workspace and realm records a pull held: changed here and by the team (``record_merge``).
    result["records_held"] = held_record_keys(run.realm.id)
    # The workspace and realm records left alone: not this realm's here (``realm_families.belongs``).
    result["records_refused"] = refused
    from .pull_receipt import finish
    result.update(taken=True, last_pull_outcome=finish(run, operation, sync_git(repo).resolve("HEAD"), result, families))
    _write_sync_sidecar(
        run.realm,
        repo=repo,
        git=git_after,
        artifacts=artifacts,
        workspace_statuses=result["workspace_statuses"],
        profile_artifacts_held=sorted(set(run.profile_files.held)),
        last_pull=result["last_pull_outcome"]["at"],
    )
    _append_realm_sync_event(
        "realm.sync.pulled",
        run.realm,
        changed=run.changed,
        artifacts=len(artifacts),
    )
    return result


def _subtree_relative(dropped: tuple[str, ...], *, repo: Path, subtree: Path) -> list[str]:
    """``dropped``'s repository paths, relative to this realm's subtree where they lie under it."""

    prefix = subtree.relative_to(repo).as_posix().rstrip("/") + "/"
    return sorted(path.removeprefix(prefix) for path in dropped)


@dataclass
class _PullRun:
    """One pull's working state, handed to every applier in turn: the realm
    record the appliers decide against (re-read once the realm record arrived, see
    ``_pull_persona_config``), the pulled subtree, and each applier's summary."""

    realm: Realm
    subtree: Path
    changed: bool = False
    office: Any = None
    level: Any = None
    map: Any = None
    prefab: Any = None
    lens_recipe: Any = None
    persona: Any = None
    profile_files: Any = None
    instance: Any = None
    flow_graph: Any = None
    workspace_slots: Any = None
    shared_chats: dict[str, Any] | None = None
    workspace_tombstones: dict[str, list] | None = None


class PullApplier(NamedTuple):
    """One family's pull: ``apply`` records its summary on the run and answers
    whether it changed anything."""

    name: str
    apply: Callable[[_PullRun], bool]


def _pull_office(run: _PullRun) -> bool:
    # Mission Office: same exclusion (store/office/*), same shape — the
    # per-actor 3-way baseline merge owns the office pull (plan §5).
    from agent_runtime.realm_families import apply_office_pull

    run.office = apply_office_pull(run.realm.id, run.subtree)
    return bool(run.office.adopted or run.office.converged or run.office.archived)


def _pull_level(run: _PullRun) -> bool:
    # The workspace LEVEL: same exclusion (store/levels/* ->
    # _destination_for_sync_path None), same whole-document 3-way shape as the
    # canvas. It stands HERE — after the generic loop that materialized
    # store/workspaces/*, beside the office rather than inside its ordering
    # argument — because R7 rules a level the ENVIRONMENT and the office's
    # actors the CONTENTS placed on it, stored separately and never merged, so
    # neither applier reads the other's files and there is no order between them
    # to get wrong. What there IS an order against is the workspace records
    # above: a level is addressed BY a workspace.
    from agent_runtime.realm_families import apply_level_pull
    from agent_runtime.realm_sync.artifacts import _workspaces_for_realm

    workspace_ids = [workspace.id for workspace in _workspaces_for_realm(run.realm)]
    run.level = apply_level_pull(run.realm.id, run.subtree, workspace_ids)
    return bool(run.level.changed)


def _pull_map(run: _PullRun) -> bool:
    # The MAP CATALOGUE: same exclusion (store/maps/* ->
    # _destination_for_sync_path None), same whole-document 3-way shape. It has
    # no ordering argument against the workspace records — a map is addressed by
    # a MAP ID, not by a workspace — and none against the level pull either:
    # neither applier reads the other's files. The level's sidecar names a map
    # id and resolving that id to a display name is the LAUNCHER's step, after
    # both families have landed.
    from agent_runtime.realm_families import apply_map_pull

    run.map = apply_map_pull(run.realm.id, run.subtree)
    return bool(run.map.changed)


def _pull_prefab(run: _PullRun) -> bool:
    # SHARED PREFABS: same exclusion (store/shared_prefabs/* -> the owner applier), the
    # map family's whole-document 3-way shape, onto the realm's shelf only.
    from agent_runtime.office import apply_prefab_pull

    run.prefab = apply_prefab_pull(run.realm.id, run.subtree)
    return bool(run.prefab.changed)


def _pull_lens_recipes(run: _PullRun) -> bool:
    # SHARED LENS RECIPES: same exclusion (store/lens_recipes/* -> the owner applier), the
    # prefab family's whole-document 3-way shape, onto the SHELF only — nothing is created, sealed
    # or enabled (ruling OR-2026-11-09-lens-shared-recipes-opt-in). After the generic loop that
    # materialized store/workspaces/*: a recipe is addressed BY a workspace, and one for a
    # workspace outside this realm is refused (``recipe_outside_realm``).
    from agent_runtime.lens import apply_lens_recipe_pull
    from agent_runtime.realm_sync.artifacts import _workspaces_for_realm

    workspace_ids = [workspace.id for workspace in _workspaces_for_realm(run.realm)]
    run.lens_recipe = apply_lens_recipe_pull(run.realm.id, run.subtree, workspace_ids)
    return bool(run.lens_recipe.changed)


def _pull_workspace_slots(run: _PullRun) -> bool:
    # The repo-slot documents: same exclusion (store/workspace_slots/* ->
    # _destination_for_sync_path None); a key-wise merge, never an overwrite, so one
    # machine's pull cannot drop another machine's accounting. After the generic loop
    # that materialized store/workspaces/*: a slot document is addressed BY a workspace.
    from agent_runtime.realm_families import apply_workspace_slots_pull

    run.workspace_slots = apply_workspace_slots_pull(run.realm.id, run.subtree)
    return bool(run.workspace_slots.changed)


def _pull_shared_chats(run: _PullRun) -> bool:
    # The workspaces' shared chats: their turn logs travel by git in each workspace's chats slot,
    # not in this subtree, so the pull fans out to a bounded fetch-and-fold of every workspace of
    # this realm whose chats are shared (RT-PROJECT-CHAT-FOLD-WITHOUT-SENDING).
    # It changes no realm artifact, so it never marks the pull changed.
    from agent_runtime.shared_chats import fold_realm_workspaces

    run.shared_chats = fold_realm_workspaces(run.realm.id)
    return False


def _pull_persona_config(run: _PullRun) -> bool:
    # Persona definitions: excluded from the generic loop too
    # (profiles/<name>/config.yaml → _destination_for_sync_path None). The member's
    # config is merged key-wise against a never-synced baseline — the realm owns
    # the shared persona surface, the member keeps every machine section they
    # authored, and divergent definitions are HELD, never clobbered.
    from agent_runtime.realm_families import apply_persona_config_pull

    # Re-read first: the overwrite loop above may have replaced the realm record
    # with the publisher's snapshot, so the appliers from here on decide against
    # the record that just ARRIVED (the same reason ``_apply_workspace_tombstones``
    # re-reads). Every use of the realm after this — sidecar, result, event —
    # wants the pulled record too.
    run.realm = RealmStore().get(run.realm.id)
    run.persona = apply_persona_config_pull(run.realm.id, run.subtree)
    return bool(run.persona.changed)


def _pull_profile_files(run: _PullRun) -> bool:
    # Profile FILES (MEMORY.md, core context, persona prompts): excluded from the
    # generic loop too (``profiles/*`` and ``store/profile_files/*`` →
    # ``_destination_for_sync_path`` None). These were the last four kinds still
    # overwritten wholesale — a member's accumulated MEMORY.md included. The lane
    # merges per DESTINATION against a never-synced baseline: adopt when the
    # member has nothing (or an untouched copy), converge when identical, HOLD
    # whenever their content diverged, and never delete.
    from agent_runtime.realm_families import apply_profile_artifact_pull

    run.profile_files = apply_profile_artifact_pull(run.realm.id, run.subtree)
    return bool(run.profile_files.changed)


def _pull_persona_instances(run: _PullRun) -> bool:
    # Persona INSTANCES — THE mint door. A pulled desk whose agent does not exist
    # on this machine gets one (the operator's 2026-08-31 ruling; the
    # instance-replication plan §3.1). Excluded from the generic loop like every
    # other family here (``store/persona_instances.yaml`` →
    # ``_destination_for_sync_path`` None), because the write is a STORE door —
    # a raw file write would produce a replica no live consumer ever hears about.
    from agent_runtime.realm_families import apply_persona_instance_pull

    # §5.2 retire-follows-the-DESK: the actor keys the OFFICE lane archived in
    # THIS pull. Taken from the office summary's own outcomes rather than
    # re-derived, because only that arm knows which archives it actually took —
    # the ones it FENCED (``delete_fenced``, an unreadable remote) and the ones
    # it tried and could not are both absent from this list by construction, and
    # retiring an agent for a desk removal that did not happen is the worst
    # mistake available in this lane.
    desks_removed = [
        row["actor_key"]
        for row in (run.office.archive_outcomes or [])
        if row.get("outcome") == "archived" and row.get("actor_key")
    ]
    # A re-join's first pull: the team's agents this install parked when the realm turned local come back
    # before the mint door looks, so each is found present — its chats re-attach by id — and not minted anew.
    from agent_runtime.realm_families import read_remote_persona_instances
    from agent_runtime.realm_families import restore_parked_agents

    published, _source = read_remote_persona_instances(run.subtree)
    restore_parked_agents(run.realm.id, only=set(published or ()))
    run.instance = apply_persona_instance_pull(
        run.realm.id, run.subtree, desks_removed=desks_removed
    )
    return bool(run.instance.changed)


def _pull_flow_graphs(run: _PullRun) -> bool:
    # The CANVAS, immediately AFTER the mint door and never before it. Owner
    # liveness is what decides whether a stored canvas is an operator's drawing
    # or an orphan addressed to an agent that no longer exists, so a canvas that
    # lands before its owner is minted is indistinguishable from garbage — and
    # the pull's own ``unbound_node_agents`` accounting would name every binding
    # this same pass was about to satisfy. The ordering is pinned by a test.
    from agent_runtime.realm_families import apply_flow_graph_pull
    from agent_runtime.realm_sync.artifacts import _office_publish_scan, _workspaces_for_realm

    # The desks the next publish ships, read by the publish's own scan AFTER the
    # office lane ran: a canvas whose desk this pull archived is no longer one.
    shipped = _office_publish_scan(_workspaces_for_realm(run.realm)).instance_ids
    run.flow_graph = apply_flow_graph_pull(run.realm.id, run.subtree, published_owner_ids=shipped)
    return bool(run.flow_graph.changed)


def _pull_workspace_tombstones(run: _PullRun) -> bool:
    # Workspace deletions: honor the pulled realm's deleted_workspace_ids
    # resurrection-guard ledger so a member's surviving local copy neither
    # lingers nor republishes a workspace another member deleted.
    run.workspace_tombstones = _apply_workspace_tombstones(run.realm.id)
    return bool(run.workspace_tombstones["deleted"] or run.workspace_tombstones["archived"])


#: Every applier a pull runs after the generic overwrite loop, IN ORDER — and the
#: order is the argument, not a preference. The persona-definition lane runs first: what it settles says which
#: agents are shared with the realm, which desks and placed agents are checked against (``realm_families.belongs``).
#: It and the profile-file lane run before the instance mint, because the mint reads the
#: definition to derive ``role`` (the replica's profile is the definition's) and a mint from a definition that
#: has not landed yet builds the wrong agent. The mint runs before the canvas
#: (owner liveness decides what a canvas is) and before the workspace tombstone
#: lane, so a replica is never minted into a workspace this same pull is about
#: to archive. ``pull_realm_sync`` iterates this and nothing else.
PULL_APPLIERS: Final[tuple[PullApplier, ...]] = (
    PullApplier("persona_config_sync", _pull_persona_config),
    PullApplier("profile_artifact_sync", _pull_profile_files),
    PullApplier("office_sync", _pull_office),
    PullApplier("level_sync", _pull_level),
    PullApplier("map_sync", _pull_map),
    PullApplier("prefab_sync", _pull_prefab),
    PullApplier("lens_recipe_sync", _pull_lens_recipes),
    PullApplier("workspace_slots_sync", _pull_workspace_slots),
    PullApplier("workspace_chat_fold", _pull_shared_chats),
    PullApplier("persona_instance_sync", _pull_persona_instances),
    PullApplier("flow_graph_sync", _pull_flow_graphs),
    PullApplier("workspace_tombstones", _pull_workspace_tombstones),
)
