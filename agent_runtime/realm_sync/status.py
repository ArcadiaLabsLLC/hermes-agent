"""``realm_sync_status``: the diagnostic read — remote freshness when allowed, local facts always."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..realm_membership import RealmSyncCredential

from agent_runtime.install_roots import paths
from agent_runtime.vocabulary import Realm, Workspace
from ..store import RealmStore, skill_tombstoned
from .families import SyncFamily, _is_hard_excluded_path, _kind_for_sync_path, is_realm_bookkeeping_path, is_secretish_path
from .models import RealmMembershipProvider, RealmSyncError, _safe_display_path
from .ledgers import _skill_tombstone_rows
from .host_refusal import host_refusal_reported, report_host_refusal
from .git import (
    _authorize,
    _ensure_repo_gitattributes,
    _ensure_sync_repo,
    _git_state,
    _realm_subtree,
    _refresh_remote_tracking,
    _sync_repo_path,
    _sync_state,
    sync_git,
)
from .publish_scans import _level_publish_scan, _map_publish_scan, _office_publish_scan, _prefab_publish_scan
from .artifacts import (
    _distinct_skill_package_count,
    _flow_graph_projection,
    _workspaces_for_realm,
    artifact_kind_counts,
    realm_agent_selection_state,
    resolve_realm_sync_artifacts,
)
from .drift import (
    _BOARD_DRIFT_COUNTS,
    _FLOW_GRAPH_DRIFT_COUNTS,
    _PERSONA_DEFINITION_DRIFT_COUNTS,
    _OFFICE_DRIFT_COUNTS,
    _PERSONA_INSTANCE_DRIFT_COUNTS,
    _SKILL_DRIFT_COUNTS,
    _any_store_drift,
    _drift_counts,
    store_drift_items,
)
from .level_drift import LEVEL_DRIFT_COUNTS
from .sidecar import (
    _held_profile_artifacts,
    _timestamp_file,
    _skipped_workspaces,
    _workspace_sync_statuses,
    _write_sync_sidecar,
)
from .skill_inbox import _held_skill_packages_for_realm
from .record_merge import held_record_keys
from .adoption import store_adopted
from .workspace_changes import workspace_publish_changes
from .publish import publish_set_changes

__layer__ = "lanes"
__all__ = [
    "_flow_graph_status_row",
    "_level_status_row",
    "_map_status_row",
    "_prefab_status_row",
    "_status_repo",
    "_status_store_drift",
    "realm_sync_status",
    "store_drift_family_counts",
]


#: The families this status already compares by CONTENT in its own rows, so the publish
#: compare (``publish_changes``) leaves them to those rows: ``store_drift`` (boards, office,
#: agents and their definitions, canvases, skills, levels), the ``maps`` / ``prefabs`` rows,
#: the Lens recipe count, ``workspace_changes`` and ``skill_deletes_waiting``. A member's
#: pulled board or office row differs from the team's in bytes only by
#: ``updated_by: realm_sync``, which those rows rightly ignore and a byte compare does not
#: (RT-REALM-MEMBER-TOLD-UNPUBLISHED-OVER-A-WORKSPACE-NEVER-SHARED). Every family NOT named
#: here — the realm record, the slot documents, the profile files, the next one — is counted
#: by the publish compare.
_COUNTED_BY_OWN_ROWS: frozenset[str] = frozenset(
    str(family)
    for family in (
        SyncFamily.SKILL,
        SyncFamily.WORKSPACE,
        SyncFamily.BOARD,
        SyncFamily.BOARD_CARD,
        SyncFamily.OFFICE,
        SyncFamily.OFFICE_SURFACE,
        SyncFamily.OFFICE_ACTOR,
        SyncFamily.PERSONA_CONFIG,
        SyncFamily.PERSONA_DEFINITION,
        SyncFamily.PERSONA_INSTANCE_CONFIG,
        SyncFamily.PERSONA_INSTANCE,
        SyncFamily.FLOW_GRAPH_CONFIG,
        SyncFamily.FLOW_GRAPH,
        SyncFamily.LEVEL,
        SyncFamily.MAP,
        SyncFamily.PREFAB,
        SyncFamily.LENS_RECIPE,
    )
)


def realm_sync_status(
    realm_id: str,
    *,
    membership: RealmMembershipProvider | None = None,
    credential: RealmSyncCredential | None = None,
) -> dict[str, Any]:
    """The diagnostic read: the repo (remote-refreshed when allowed), the local
    drift, the holds, the envelope. See ``_status_repo`` for the degrade."""

    realm = RealmStore().get(realm_id)
    repo, remote_check = _status_repo(realm, membership, credential)
    git = _git_state(repo)
    artifacts = resolve_realm_sync_artifacts(realm_id)
    workspaces = _workspaces_for_realm(realm)
    workspace_statuses = _workspace_sync_statuses(realm, repo)
    # Installs that predate the skill baseline sidecar (2026-09-12): record the
    # agreement between canonical and inbox as the baseline BEFORE the held read
    # and the drift walk below decide against it, so the operator's first local
    # edit after the lane landed reads ``changed`` rather than ``held``.
    from agent_runtime.skills import realm_inbox_dir as _realm_inbox_dir
    from agent_runtime.skills import record_converged_skill_baselines

    record_converged_skill_baselines(realm.id, _realm_inbox_dir(realm.id))
    skills_drift = _held_skill_packages_for_realm(realm)
    state = _sync_state(git)
    # The clone may hold a team commit the store has not adopted yet (``adoption``): then the
    # store-vs-clone compares below would name the teammate's change as this machine's, so the
    # realm reads "behind" (a pull adopts it) and nothing reads unpublished until it has
    # (RT-REALM-STATUS-READS-AN-UNADOPTED-PULL-AS-UNPUBLISHED).
    # MUTATION: answer True here and
    # test_a_pull_merged_but_not_adopted_reads_pull_and_publish_refuses_until_the_pull_finishes reddens.
    adopted = store_adopted(repo, realm.id)
    if not adopted:
        state, workspace_statuses = _behind_until_adopted(state, workspace_statuses)
    store_drift = _status_store_drift(realm.id, workspaces)
    profile_artifacts_held = _held_profile_artifacts(realm, repo)
    level_row = _level_status_row(realm.id, workspaces)
    map_row = _map_status_row(realm.id)
    prefab_row = _prefab_status_row(realm.id)
    lens_recipe_unpublished = _lens_recipe_unpublished(realm.id, workspaces)
    workspace_changes = workspace_publish_changes(realm, repo)
    skill_deletes_waiting = _skill_deletes_waiting(realm, repo)
    publish_changes = publish_set_changes(realm, repo, artifacts, counted_elsewhere=_COUNTED_BY_OWN_ROWS)
    checked_at = _write_sync_sidecar(
        realm,
        repo=repo,
        git=git,
        skills_drift=skills_drift,
        artifacts=artifacts,
        profile_artifacts_held=profile_artifacts_held,
    )
    return {
        "schema_version": 1,
        "id": realm.id,
        "kind": "realm_sync",
        "state": state,
        # Additive: whether this machine's store has adopted every commit its sync clone holds for
        # this realm. False means a pull is owed even when ``behind`` (git's count) reads 0.
        "store_adopted": adopted,
        "ahead": git["ahead"],
        "behind": git["behind"],
        # Additive honesty pair for the fetch above (absent-tolerant consumers):
        # ``remote_checked`` is True only when a remote exists AND the fetch
        # succeeded — i.e. ahead/behind reflect the real upstream right now.
        # When False, ``remote_check_error`` carries the typed code (or None for
        # a repo with no remote at all). It also carries the AUTHORIZATION code
        # (``sync_auth_failed`` / ``role_insufficient`` / …) when the remote half
        # was denied and this verb degraded to local facts — see
        # ``_status_repo`` for why a denial answers here rather than raising.
        "remote_checked": remote_check["checked"],
        "remote_check_error": remote_check["error"],
        **_skill_and_agent_rows(realm, artifacts, skills_drift),
        "conflicts": git["conflicts"],
        "last_pull": _timestamp_file(repo, "last_pull.txt"),
        "last_publish": _timestamp_file(repo, "last_publish.txt"),
        "artifacts": len(artifacts),
        # Additive: the same total by kind (RT-REALM-SYNC-STATUS-ARTIFACT-COUNTS).
        # Eternia's realm sheet reads only this map (or a list), so with the bare
        # int above it said nothing was counted after every Check now. The int
        # stays for older readers.
        "artifact_counts": artifact_kind_counts(artifacts),
        # Additive: what a pull would change, by kind — the realm artifacts the team's copy
        # (``@{u}``, refreshed above) holds differently since this clone's merge base with it,
        # deletions included (RT-FU-A-REALM-STATUS-SAYS-WHAT-A-PULL-WOULD-CHANGE). ``artifact_counts``
        # keeps its meaning (the whole realm, for the sheet); Eternia's update banner reads this.
        "incoming_artifact_counts": _incoming_artifact_counts(repo, realm.id),
        # When this realm was last checked: the stamp this read just wrote to the
        # sidecar (RT-REALM-SYNC-STATUS-CARRIES-CHECKED-AT). Without it Eternia's
        # "Last checked" went blank after every Check now.
        "checked_at": checked_at,
        "sync_repo": _safe_display_path(repo),
        "workspace_statuses": workspace_statuses,
        "skipped_workspaces": _skipped_workspaces(realm),
        # Additive honesty fields (launcher consumes these; absent-tolerant).
        # ``state``/``ahead``/``behind`` are UNCHANGED — other consumers key off
        # them — this only ADDS store-vs-baseline drift accounting on top.
        "store_drift": store_drift,
        "unpublished_changes": adopted and _has_unpublished(store_drift, (level_row, map_row, prefab_row),
                                                            lens_recipe_unpublished, workspace_changes,
                                                            skill_deletes_waiting, publish_changes),
        # The paths the next publish would add, rewrite or remove, by the publish's
        # OWN compare (``publish.publish_set_changes``): every family the publish
        # writes counts toward the flag above, so a family no row below names — the
        # workspace slot documents were one (RT-REALM-SLOTS-ADDED-WAIT-UNSEEN-UNTIL-
        # A-HAND-PUBLISH) — still says "unpublished". The rows above stay for the
        # sheet's names. Subtree-relative, sorted; additive and absent-tolerant.
        "publish_changes": publish_changes,
        # Skills deleted for the whole realm here (``skill_tombstones`` above) that the team's
        # copy in this machine's sync clone still carries: the delete travels with the next
        # publish, and until then the drift walk says nothing (a tombstoned slug has no row by
        # design). The slugs, sorted. Additive and absent-tolerant.
        "skill_deletes_waiting": skill_deletes_waiting,
        # The realm's WORKSPACES against the team's copy in this machine's sync clone
        # (``workspace_changes.workspace_publish_changes``): one row per workspace the next
        # publish adds, rewrites or REMOVES for the team — ``left`` names the realm it moved to,
        # ``deleted`` is a delete. Without it a leave or a delete waited in the realm's delete
        # ledger and the flag above read False until the publish took the workspace from
        # everyone. Additive and absent-tolerant.
        "workspace_changes": workspace_changes,
        # Held profile FILES (MEMORY.md / core context / persona prompts whose
        # member copy diverged from the realm's). A hold the operator cannot see
        # is the same as a loss, so it is surfaced here and resolvable with
        # ``hermes harness realm sync resolve <realm> --key <k> --take …``.
        "profile_artifacts_held": profile_artifacts_held,
        # Additive: the workspace and realm records a pull held (changed here and by the team), as
        # ``realm sync resolve`` keys (``record_merge``).
        "records_held": held_record_keys(realm.id),
        # The canvas family's accounting, so "this chart is empty because the
        # drawing did not travel / is held / would not read" is answerable from
        # the envelope rather than from a store walk. Additive and
        # absent-tolerant, like every honesty field above it.
        "flow_graphs": _flow_graph_status_row(realm.id, workspaces),
        # The workspace LEVEL family's accounting, same shape and same
        # absent-tolerant contract as the row above it.
        "levels": level_row,
        # The MAP CATALOGUE family's accounting. Same shape and same
        # absent-tolerant contract as the row above it, minus the workspace
        # argument: a map id is not addressed by a workspace, so the scan has no
        # realm filter to take.
        "maps": map_row,
        # USER PREFABS: the same row, the same absent-tolerant contract.
        "prefabs": prefab_row,
    }


def _skill_and_agent_rows(realm: Any, artifacts: list, skills_drift: Any) -> dict[str, Any]:
    """The status envelope's skill and agent selection rows (``realm_sync_status``)."""

    agent_state = realm_agent_selection_state(realm.id)
    return {
        "skills_drift": skills_drift,
        "skill_publish_mode": realm.skill_publish_mode,
        "skill_selection": sorted(realm.skill_selection or []),
        # Additive: the realm's skill-delete ledger as receipt rows. The
        # launcher's realm-sync sheet reads this envelope absent-tolerantly, so
        # a "deleted from realm" row with a restore affordance needs nothing
        # else from the backend.
        "skill_tombstones": _skill_tombstone_rows(realm),
        "skills_published": _distinct_skill_package_count(artifacts),
        "agent_publish_mode": agent_state["mode"],
        "agent_selection": agent_state["selection"],
        "agents_published": len(agent_state["published"]),
    }


def _incoming_artifact_counts(repo: Path, realm_id: str) -> dict[str, int]:
    """How many realm artifacts of each kind a pull would add, change or delete: the realm subtree's paths
    ``HEAD...@{u}`` changes, classified by the one path table (``families._kind_for_sync_path``), the paths
    the pull refuses left out, and a skill counted once per package. Counts only: the remote's paths are
    untrusted and never leave this function. No upstream, or no merge base with it, answers ``{}``; a fetch
    that failed answers from the last fetched ref, as ``ahead``/``behind`` do. A clone holding a team commit
    the store has not adopted (``behind`` 0) answers ``{}`` too (documented, not worked: review w1118a.72)."""

    git = sync_git(repo)
    upstream = git.upstream()
    base = git.merge_base("HEAD", upstream) if upstream else None
    if base is None:
        return {}
    prefix = _realm_subtree(repo, realm_id).relative_to(repo).as_posix() + "/"
    counts: dict[str, int] = {}
    skills: set[str] = set()
    for path in git.changed_between(base, upstream, prefix):
        rel = path[len(prefix):]
        # MUTATION: drop the bookkeeping clause and
        # test_a_publish_that_changed_one_workspace_counts_no_artifact reddens.
        if (not path.startswith(prefix) or is_realm_bookkeeping_path(rel) or is_secretish_path(rel)
                or _is_hard_excluded_path(rel)):
            continue
        kind = _kind_for_sync_path(rel)
        if kind == SyncFamily.SKILL:
            # MUTATION: count every skill file and test_a_three_file_skill_change_counts_one_skill reddens.
            package = rel.split("/")[1] if rel.count("/") >= 1 else rel
            if package in skills:
                continue
            skills.add(package)
        counts[str(kind)] = counts.get(str(kind), 0) + 1
    return counts


def _behind_until_adopted(state: str, workspace_statuses: list[dict]) -> tuple[str, list[dict]]:
    """A clone holding a team commit the store has not adopted: the realm reads ``behind`` (a pull
    adopts it), a conflict stays one, and no workspace reads ``unpublished`` until it has."""

    workspace_statuses = [
        {**row, "state": "behind"} if row.get("state") == "unpublished" else row for row in workspace_statuses]
    return (state if state == "conflict" else "behind"), workspace_statuses


def _has_unpublished(store_drift: Any, rows: tuple[dict, ...], *changes: Any) -> bool:
    """Whether the next publish has anything to carry.

    The map family is a top-level row, not a ``store_drift`` family (no revert arm yet), so the flag
    asks it directly (the level and prefab rows too, for their held/refused-free count while both
    shapes ship). Reading ``store_drift`` alone answered False over a map the launcher had just
    saved, and every consumer of this flag — the launcher's sheet, its chip, its auto-publish gate —
    then said there was nothing to publish. *changes* are the lens recipes, workspace changes,
    waiting skill deletes and the publish's own changed paths.
    """

    return bool(_any_store_drift(store_drift) or any(row["unpublished"] for row in rows) or any(changes))


def _status_repo(
    realm: Realm,
    membership: RealmMembershipProvider | None,
    credential: RealmSyncCredential | None,
) -> tuple[Path, dict[str, Any]]:
    """``(repo, remote_check)`` for the status read.

    The authorization gates the REMOTE half of this verb — the fetch, the
    clone, and therefore the freshness of ahead/behind — and nothing else.
    Everything the status reads after this (store drift, held skill packages,
    held profile artifacts, workspace publication statuses, the git state
    already on this disk) is a LOCAL read that needs no credential, and refusing
    the whole verb over the remote half deleted the diagnostic exactly when it
    was most wanted: a member whose credential expired got no drift, no
    held-artifact list and no workspace rows, only ``sync_auth_failed``. A
    diagnostic read DEGRADES; it does not vanish.

    The degrade rides the SAME honesty pair an unreachable remote already rides
    (``remote_checked`` / ``remote_check_error``) rather than a new key: from
    the launcher's side "hermes could not reach the realm remote" and "hermes
    was not allowed to" are the same fact — the state is the last known local
    picture — and it already has a renderer for it (``_RemoteUncheckedNote``).
    """

    auth_error: RealmSyncError | None = None
    try:
        _authorize(realm, "status", membership, credential)
    except RealmSyncError as exc:
        auth_error = exc
    if auth_error is None:
        with host_refusal_reported(realm, credential):
            repo = _ensure_sync_repo(realm, credential=credential)
        # Refresh the remote-tracking ref FIRST: ahead/behind below are computed
        # against ``@{u}``, and without a fetch that ref is whatever the last
        # pull/publish left behind — a member editing (or deleting) files upstream
        # stayed invisible to "Check now" forever, so the update-policy banner
        # never fired. Best-effort: an offline check still answers from the local
        # state, and says so via ``remote_checked``.
        remote_check = _refresh_remote_tracking(repo, credential=credential)
        if remote_check.get("failure") is not None:
            # A fetch the host refused for its authorization: reported, and the
            # answer's code (``realm_revoked`` once the binding is gone) is the error.
            remote_check["error"] = report_host_refusal(realm, credential, remote_check["failure"]).code
    else:
        # THE FLOOR of the degrade, and it is deliberate: a degraded read
        # answers from local facts, so where there are none it still refuses
        # with the code it refused with before. ``_ensure_sync_repo`` is not
        # called at all here — its remote branch CLONES, which is the very
        # operation just denied, and an ``init`` in its place would leave an
        # empty repo that the next ``_ensure_sync_repo`` mistakes for a
        # completed clone and never re-clones.
        repo = _sync_repo_path(realm)
        if not (repo / ".git").exists():
            raise auth_error
        _ensure_repo_gitattributes(repo)
        remote_check = {"checked": False, "error": auth_error.code}
    return repo, remote_check


def _skill_deletes_waiting(realm: Realm, repo: Path) -> list[str]:
    """The skill packages the clone's realm subtree still holds that this realm's delete ledger blocks
    (``store.skill_tombstoned``, the publish filter's own question): the next publish removes them."""

    from agent_runtime.skills import iter_skill_packages

    skills = _realm_subtree(repo, realm.id) / "skills"
    if not skills.is_dir():
        return []
    return sorted(slug for slug, _dir in iter_skill_packages(skills) if skill_tombstoned(realm, slug) is not None)


def _status_store_drift(realm_id: str, workspaces: list[Workspace]) -> dict[str, Any]:
    """Local store drift vs the never-synced baseline sidecars.

    The git state only knows the checked-out realm repo, so a local board card
    add or an archived office actor — neither of which touches the repo until
    publish — leaves git ``in_sync`` while real unpublished changes sit in the
    store. This surfaces that honestly (pure hash/baseline compare — no extra
    git/network on the status path). ONE walk per family, and the counts derived
    from its rows. ``items`` is ADDITIVE (absent-tolerant on the launcher side):
    the counts keep their exact shape, and the rows are what makes a per-item
    revert addressable at all — a count nothing can name is a change with no
    exit but Publish.
    """

    drift_items = store_drift_items(realm_id, workspaces)
    return {**store_drift_family_counts(drift_items), "items": [item.as_dict() for item in drift_items]}


def store_drift_family_counts(drift_items: list) -> dict[str, Any]:
    """The per-family counts of one drift walk: ONE table for ``store_drift`` (status) and
    ``store_drift_after`` (both revert verbs), so a revert answers for every family it can
    revert (RT-REVERT-DRIFT-AFTER-OMITS-FAMILIES)."""

    return {
        "boards": _drift_counts(drift_items, _BOARD_DRIFT_COUNTS),
        "office": _drift_counts(drift_items, _OFFICE_DRIFT_COUNTS),
        # Additive third family (instance-replication H4). ``_any_store_drift``
        # sums every family it finds, so a locally-authored agent nobody has
        # published now lights "unpublished changes" — which is the honest
        # answer, and exactly the reason the office family was added on 2026-08-29
        # ("the sheet kept saying In sync while the local store had drifted").
        "persona_instances": _drift_counts(drift_items, _PERSONA_INSTANCE_DRIFT_COUNTS),
        # Additive fourth family (canvas-replication w13/h2, revert arm w17/hb).
        # It arrives WITH its revert arm, which is why it was not here before:
        # a drift row the revert lane cannot address is an exit that does not
        # exist. ``_any_store_drift`` sums it like the rest, so an unpublished
        # drawing now lights "unpublished changes" instead of being visible only
        # as a count on the ``flow_graphs`` row below.
        "flow_graphs": _drift_counts(drift_items, _FLOW_GRAPH_DRIFT_COUNTS),
        # Additive fifth family (held-skill-publish-direction §4.5). It arrives
        # WITH its revert arm and its resolve verb, for the canvas family's
        # reason: a drift row the operator cannot address is an exit that does
        # not exist.
        "skills": _drift_counts(drift_items, _SKILL_DRIFT_COUNTS),
        # Additive sixth family (2026-09-28): the persona DEFINITIONS, compared
        # as the resolved record's projection against the last-synced baseline,
        # so a local model-switcher edit lights "unpublished changes". Arrives
        # with its revert arm, for the canvas family's reason.
        "personas": _drift_counts(drift_items, _PERSONA_DEFINITION_DRIFT_COUNTS),
        # Additive seventh family (2026-10-16, owner ruling 2026-10-10: one count):
        # the workspace LEVEL, with its revert arm. The top-level ``levels`` row
        # stays for one release so an older launcher keeps its count.
        "levels": _drift_counts(drift_items, LEVEL_DRIFT_COUNTS),
    }


def _map_status_row(realm_id: str) -> dict[str, Any]:
    """``{publishable, unpublished, held, refused}`` for the map catalogue.

    A top-level key and NOT a ``store_drift`` family, for the reason
    :func:`_level_status_row` spells out one function down: ``realm_revert``
    subscripts ``_PROCESS_ORDER[row.family]`` directly and dispatches on family
    for the upstream lookup, the baseline and the store door, so a family added
    there without a revert arm hands ``revert --all`` a ``KeyError`` and offers
    the operator an exit that does not exist. The map family's revert arm is a
    follow-up with its own row, exactly as the level family's is.
    """

    from ..map_sync import MAP_FAMILY
    from .document_family import document_status_row

    return document_status_row(MAP_FAMILY, realm_id, _map_publish_scan())


def _prefab_status_row(realm_id: str) -> dict[str, Any]:
    """``{publishable, unpublished, held, refused}`` for the USER PREFAB family.
    A top-level key, not a ``store_drift`` family: no revert arm (D2.12)."""

    from agent_runtime.office import PREFAB_FAMILY
    from .document_family import document_status_row

    return document_status_row(PREFAB_FAMILY, realm_id, _prefab_publish_scan())


def _lens_recipe_unpublished(realm_id: str, workspaces: list[Workspace]) -> int:
    """How many shared Lens recipes of this realm's workspaces differ from what the realm last
    carried: a share or a withdrawal waits for the next publish, and the flag above says so.
    Counted into ``unpublished_changes`` only — the held recipes are answered per workspace by
    ``runtime.lens.recipe.list``, so the status envelope carries no new row."""

    from ..lens.recipe_shelf import lens_recipe_status_row

    return lens_recipe_status_row(realm_id, [workspace.id for workspace in workspaces])["unpublished"]


def _level_status_row(realm_id: str, workspaces: list[Workspace]) -> dict[str, Any]:
    """``{publishable, unpublished, held, refused}`` for the workspace LEVEL family.

    **A top-level key AS WELL AS a ``store_drift`` family since 2026-10-16**, the
    canvas family's twin (``_flow_graph_status_row``): the level's revert arm
    landed with its drift rows (``realm_sync.level_drift``), and the drift COUNT
    is ``store_drift.levels``. The row stays permanently (owner ruling 2026-10-28,
    plan ``realm-level-revert-arm-2026-10-15`` "S4 re-decided"): it carries what a
    drift row cannot say — ``publishable`` (how many levels this realm ships at
    all), ``held`` (a hold is not drift) and ``refused`` (an unreadable level,
    which has no revertable row by construction).

    ``unpublished`` is the identical hash-vs-baseline compare the publish scan
    makes, spent here as a count — one walk's arithmetic in two shapes, never
    two walks.
    """

    from ..level_sync import LEVEL_FAMILY
    from .document_family import document_status_row

    return document_status_row(LEVEL_FAMILY, realm_id, _level_publish_scan(workspaces))


def _flow_graph_status_row(realm_id: str, workspaces: list[Workspace]) -> dict[str, Any]:
    """``{publishable, unpublished, held, unreadable}`` for the canvas family.

    **Why this is a top-level key AS WELL AS a ``store_drift`` family.** It was
    only this one until 2026-09-05: ``store_drift`` rows are exactly the set the
    REVERT lane addresses, ``realm_revert`` sorts them through
    ``_PROCESS_ORDER[row.family]`` — a direct subscript — and dispatches on
    family for the upstream lookup, the baseline and the store door, so a family
    added there without a revert arm would have handed ``revert --all`` a
    ``KeyError`` and offered the operator an exit that does not exist. The
    canvas revert arm landed (w17/hb) and the rows landed with it.

    What stays here is what a drift row cannot say: ``publishable`` (how many
    drawings this realm ships at all), ``held`` (conflict sidecars — a hold is
    not drift, and reverting one would discard the parked remote), and
    ``unreadable`` (a canvas the projection refuses, which has no revertable
    row by construction). ``unpublished`` is the same hash-vs-baseline compare
    ``_flow_graph_store_drift_items`` makes, spent here as a count — one walk's
    arithmetic in two shapes, never two walks.
    """

    from ..flow_graph_sync import flow_graph_baseline_key, read_flow_graph_baseline

    scan = _office_publish_scan(workspaces)
    projection = _flow_graph_projection(scan.instance_ids)
    baseline = read_flow_graph_baseline(realm_id)
    unpublished = sum(
        1
        for graph_id, body_hash in projection.hashes().items()
        if baseline.get(flow_graph_baseline_key(graph_id)) != body_hash
    )
    conflicts = paths.realm_sync_root() / paths.safe_path_token(realm_id) / "flow_graph_conflicts"
    held = sorted(path.stem for path in conflicts.glob("*.json")) if conflicts.is_dir() else []
    return {
        "publishable": len(projection.graphs),
        "unpublished": unpublished,
        "held": held,
        "unreadable": list(projection.unreadable),
    }
