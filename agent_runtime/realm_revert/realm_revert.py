"""Per-item revert-to-upstream for realm store drift — the second exit from
"unpublished changes" (``hermes harness realm sync revert``).

Plan: ``docs/archive/mission_control/realm-sync-local-changes-resolution.md``
(launcher repo), Stage H. Until this module existed the ONLY exit the product
offered an operator holding local store drift was **Publish** — pull
deliberately never clobbers local state (correct), so an operator whose local
changes are noise had no exit at all. Measured 2026-08-31 on the operator's
store: office drift ``offices_changed 1, actors_removed 1``, the one item a
baseline actor the census had archived locally and nobody ever meant to
publish.

Three rulings shape every line below.

* **A revert is DIAGNOSTIC intent, not authored deletion** (the actor-lifecycle
  wave's authored-vs-diagnostic ruling, §AX7). The operator is saying "my local
  unpublished state is noise; upstream is truth" — NOT "delete this
  realm-wide". So the ``added`` arm archives through the
  ``record_tombstone=False`` lane on BOTH stores, and **no revert ever mints a
  realm-visible tombstone**. That is a guarantee, pinned by
  ``tests/agent_runtime/test_realm_revert.py``.
* **Local-only.** No git, no network, no credential, no remote. This
  reconciles the local store against the local sync-repo subtree — the
  LAST-PULLED upstream picture. A fresher upstream is what Pull is for, and the
  verb refuses ``sync_repo_missing`` rather than inventing one.
* **Archive-never-delete stands.** Reverting a locally-added row archives it;
  nothing is unlinked, and ``actor-restore`` still
  reach it.

The write arms are the PULL lane's arms, not new ones: ``adopt_remote_actor`` /
``adopt_remote_surface`` /
``restore_actor`` / ``remove_actor``,
— and, for the SKILL family, the realm skills folder written back from the
clone's ``HEAD`` (``realm_git.git_plumbing.restore_folder_from_commit``; a skill folder
``HEAD`` never held moves to the shared skills folder's archive, ``archived_to``),
and — since the replicated persona-INSTANCE family joined on 2026-08-31 —
``replicate_instance`` / ``retire_replica``, and since the replicated CANVAS
family joined on 2026-09-05, ``FlowGraphStore.set_doc`` / ``.archive``, plus the
same admission door every pulled payload passes. A revert writes nothing a pull
could not have written.

The instance family's ``added`` arm needs no ``record_tombstone=False``
parameter, and that is not an omission: a persona-instance record carries no
realm-visible ledger at all, so the only place this lane could mint one is the
office half — and ``retire_replica`` deliberately does not run it. The canvas
family's arm is the same shape for the same reason, one step simpler:
``FlowGraphStore.archive`` moves the file into ``flow_graphs_stale/`` and writes
no ledger anywhere, so archive-never-delete holds with no parameter at all.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.realm_revert.realm_revert_decision import (
    OUTCOME_ARCHIVED_LOCAL_ONLY,
    REFUSED_ADMISSION,
    REFUSED_STORE_ERROR,
    REFUSED_UNKNOWN_ITEM,
    REFUSED_UNREADABLE_UPSTREAM,
    REVERT_EVENT_TYPE,
    RevertAction,
    RevertRow,
)
from agent_runtime.realm_revert.realm_revert_families import (
    FAMILY_ARMS,
    PROCESS_ORDER,
    Upstream,
    classify_revert,
    parse_item_spec,
)
from agent_runtime.realm_sync import DRIFT_KIND_ADDED, StoreDriftItem, _append_realm_sync_event, _workspaces_for_realm, store_drift_items
from agent_runtime.realm_git import _realm_subtree, sync_repo_path
from agent_runtime.realm_kit import RealmSyncError, SyncFamily, _safe_display_path
from agent_runtime.realm_git import _reset_clone_to_team_copy, sync_git
from agent_runtime.realm_sync import store_drift_family_counts
from agent_runtime.vocabulary import to_jsonable
from agent_runtime.store import RealmStore

__layer__ = "lanes"

__all__ = [
    "admission_refusal",
    "apply_revert",
    "check_selection",
    "keep_unsent_skills",
    "require_pulled_subtree",
    "revert_realm_sync",
    "select_items",
]


def _baseline_io() -> dict[str, tuple[Any, Any]]:
    """``{baseline: (read, write)}`` in the order a pass writes them back."""

    from agent_runtime.realm_families import read_flow_graph_baseline, write_flow_graph_baseline
    from agent_runtime.realm_families import read_office_baseline, write_office_baseline
    from agent_runtime.realm_families import read_persona_config_baseline, write_persona_config_baseline
    from agent_runtime.realm_families import read_persona_instance_baseline, write_persona_instance_baseline
    from agent_runtime.realm_families import read_level_baseline, write_level_baseline
    from agent_runtime.lens import LENS_RECIPE_FAMILY
    from agent_runtime.realm_kit import read_document_baseline, write_document_baseline

    return {
        "office": (read_office_baseline, write_office_baseline),
        "instances": (read_persona_instance_baseline, write_persona_instance_baseline),
        "flow_graphs": (read_flow_graph_baseline, write_flow_graph_baseline),
        "persona_defs": (read_persona_config_baseline, write_persona_config_baseline),
        "levels": (read_level_baseline, write_level_baseline),
        "lens_recipes": (
            lambda realm_id: read_document_baseline(LENS_RECIPE_FAMILY, realm_id),
            lambda realm_id, entries: write_document_baseline(LENS_RECIPE_FAMILY, realm_id, entries),
        ),
    }


class _Baselines:
    """The per-family baselines one revert pass realigns: read once, edited in
    memory per item, and written back only for the families a pass APPLIED to.

    The baselines are realigned the way the publish/pull lanes maintain them —
    PER ITEM and from the store's own post-write content, never by re-recording
    the whole workspace. Re-recording would zero the drift of every row the
    operator did NOT select, which is exactly the lie this accounting exists to
    prevent.
    """

    def __init__(self, realm_id: str) -> None:
        self._realm_id = realm_id
        self._io = _baseline_io()
        self._maps = {name: read(realm_id) for name, (read, _write) in self._io.items()}
        self._touched: set[str] = set()

    def for_family(self, family: str) -> dict[str, str]:
        # A family with no baseline sidecar (the skill family: git's ``HEAD`` is its baseline) edits a
        # throwaway map that is never written.
        name = FAMILY_ARMS[family].baseline
        return self._maps[name] if name is not None else {}

    def mark_applied(self, family: str) -> None:
        name = FAMILY_ARMS[family].baseline
        if name is not None:
            self._touched.add(name)

    def write_touched(self) -> None:
        for name, (_read, write) in self._io.items():
            if name in self._touched:
                write(self._realm_id, self._maps[name])


def check_selection(requested: list[str], *, revert_all: bool) -> None:
    if revert_all and requested:
        raise RealmSyncError(
            "invalid_request", "Pass --all or --item, never both — the selection must be unambiguous."
        )
    if not revert_all and not requested:
        raise RealmSyncError(
            "invalid_request", "Nothing selected: pass --all, or at least one --item FAMILY:CONTAINER:KEY."
        )


def require_pulled_subtree(realm) -> tuple[Path, Path]:
    """The local sync repo and this realm's subtree in it, or a refusal.

    The refusal is deliberately BEFORE any selection work, and it covers the
    missing SUBTREE as well as the missing clone. Without the subtree every
    item would read as "upstream does not have this", and the ``added`` arm
    would then archive the operator's whole local office on the strength of a
    directory that was never cloned.
    """

    repo = sync_repo_path(realm)
    subtree = _realm_subtree(repo, realm.id)
    if not repo.exists():
        raise RealmSyncError(
            "sync_repo_missing",
            "The realm sync repo is not present locally; pull before reverting.",
            safe_details={"missing": "sync_repo", "sync_repo": _safe_display_path(repo)},
        )
    if not subtree.exists():
        raise RealmSyncError(
            "sync_repo_missing",
            "This realm has no pulled subtree in the local sync repo; pull before reverting.",
            safe_details={"missing": "realm_subtree", "sync_repo": _safe_display_path(repo)},
        )
    return repo, subtree


def select_items(
    drift: list[StoreDriftItem], requested: list[str], *, revert_all: bool
) -> tuple[list[StoreDriftItem], list[RevertRow]]:
    """The drift rows a pass will revert, plus a refused row per ``--item``
    that names nothing in the drift set."""

    if revert_all:
        return list(drift), []
    by_spec = {item.spec: item for item in drift}
    selected: list[StoreDriftItem] = []
    rows: list[RevertRow] = []
    for raw in requested:
        family, container, item_key = parse_item_spec(raw)
        item = by_spec.get(f"{family}:{container}:{item_key}")
        if item is None:
            rows.append(
                RevertRow(
                    family=family,
                    container=container,
                    item_key=item_key,
                    kind=None,
                    outcome=REFUSED_UNKNOWN_ITEM,
                    detail="not_in_drift_set",
                )
            )
            continue
        selected.append(item)
    return selected, rows


def revert_realm_sync(
    realm_id: str,
    *,
    item_specs: list[str] | None = None,
    revert_all: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Revert the selected drifted store rows to the last-pulled upstream.

    Local-only and credential-free by construction: the only thing read from
    outside the store is the checked-out subtree already on disk.
    """

    from agent_runtime.office import OfficeStore

    requested = [spec for spec in (item_specs or []) if str(spec).strip()]
    check_selection(requested, revert_all=revert_all)

    realm = RealmStore().get(realm_id)
    repo, subtree = require_pulled_subtree(realm)
    # Revert ALL starts from the team's copy in the clone too: a clone stuck mid-merge (``sync_conflict``) or
    # holding commits the team never took drops them first, so the rows below revert to what the team has
    # (TASK-REALM-DELETE-MEETS-AN-EDIT, review w1118a.36 D1). A per-item revert never touches the clone.
    # A new skill in one of those commits is nowhere else, so it is moved away first; one that will not move keeps them.
    # MUTATION: answer [] here and test_a_new_skill_that_was_committed_but_never_sent_is_kept_by_revert_all reddens.
    unsent = keep_unsent_skills(realm.id, repo, dry_run=dry_run) if revert_all else []
    resets = revert_all and all(row.applied for row in unsent)
    clone_reset = _reset_clone_to_team_copy(repo, dry_run=dry_run) if resets else None

    workspaces = _workspaces_for_realm(realm)
    selected, rows = select_items(
        store_drift_items(realm.id, workspaces), requested, revert_all=revert_all
    )
    rows += unsent

    head = sync_git(repo).resolve("HEAD")
    upstream = Upstream(subtree, realm_id=realm.id, skill_commit=(repo, head) if head else None)
    office_store = OfficeStore()
    baselines = _Baselines(realm.id)

    for item in sorted(selected, key=lambda row: (PROCESS_ORDER[row.family], row.family, row.container, row.item_key)):
        row = _revert_one(
            item,
            upstream=upstream,
            office_store=office_store,
            baselines=baselines,
            realm_id=realm.id,
            dry_run=dry_run,
        )
        rows.append(row)
        if row.applied:
            baselines.mark_applied(item.family)

    applied = [row for row in rows if row.applied]
    if not dry_run:
        baselines.write_touched()
        # A revert takes the team's copy: what it wrote is settled within the walk's scope too
        # (RT-REALM-ADOPTING-THE-TEAMS-COPY-SETTLES-EVERY-BASELINE) — a drawing whose desk left this realm's
        # shipped desks stops reading "no longer published" the moment Revert says it restored it.
        # MUTATION: drop this call and test_reverting_a_drawing_whose_desk_left_leaves_nothing_to_publish reddens.
        from agent_runtime.realm_sync import settle_flow_graph_scope_for_realm

        settle_flow_graph_scope_for_realm(realm)
        if applied or clone_reset:
            _append_realm_sync_event(
                REVERT_EVENT_TYPE, realm, changed=True, artifacts=len(applied)
            )

    return {
        "id": realm.id,
        "realm_id": realm.id,
        "dry_run": bool(dry_run),
        "selection": "all" if revert_all else "items",
        "count": len(rows),
        "reverted": len(applied),
        "refused": len(rows) - len(applied),
        "items": [row.as_dict() for row in rows],
        # Measured AFTER the pass. On ``--dry-run`` nothing was applied, so this
        # is the unchanged current drift — ``dry_run`` above is what says which.
        # Every family ``realm sync status`` counts, from the same table, so a caller reads
        # "now clean" for the family it just reverted (RT-REVERT-DRIFT-AFTER-OMITS-FAMILIES).
        # MUTATION: count only office and test_realm_level_revert reddens.
        "store_drift_after": store_drift_family_counts(store_drift_items(realm.id, workspaces)),
        "sync_repo": _safe_display_path(repo),
        # What Revert all reset the clone from and to (``None``: it already sat on the team's copy). Additive.
        "clone_reset": clone_reset,
    }


def keep_unsent_skills(realm_id: str, repo: Path, *, dry_run: bool) -> list[RevertRow]:
    """Before Revert all resets the clone to the team's copy: a row for each skill committed here that the team's copy
    does not have, moved to the skills archive (``dry_run``: only named). None when there is nothing to reset."""

    from agent_runtime.realm_sync import unpublished_skill_places
    from agent_runtime.skills import keep_skill

    reset = _reset_clone_to_team_copy(repo, dry_run=True)
    if reset is None:
        return []
    git, skills_rel = sync_git(repo), f"realms/{roots.safe_path_token(realm_id)}/skills"
    here, theirs = git.tree_paths("HEAD"), git.tree_paths(reset["to"])
    rows = []
    for place in unpublished_skill_places(realm_id, repo):
        rel = f"{skills_rel}/{place}"
        if any(path == rel or path.startswith(f"{rel}/") for path in theirs) or not any(
                path == rel or path.startswith(f"{rel}/") for path in here):
            continue  # the team has it, or it is in no commit: the reset leaves it to its own drift row
        row = RevertRow(family=SyncFamily.SKILL, container="", item_key=place, kind=DRIFT_KIND_ADDED,
                        outcome=OUTCOME_ARCHIVED_LOCAL_ONLY)
        if not dry_run:
            try:
                row.archived_to = keep_skill(repo.joinpath(*rel.split("/")), place)
            except OSError as exc:
                row.outcome, row.detail = REFUSED_STORE_ERROR, type(exc).__name__
        rows.append(row)
    return rows


def _revert_one(
    item: StoreDriftItem,
    *,
    upstream: Upstream,
    office_store,
    baselines: _Baselines,
    realm_id: str | None = None,
    dry_run: bool,
) -> RevertRow:
    """One item, decided purely and then applied. Every store refusal is caught
    HERE and reported as a row: a realm must not stop converging because one
    file would not archive (the pull's per-entity isolation rule)."""

    entity, unreadable = upstream.lookup(item.family, item.container, item.item_key)
    row = RevertRow(
        family=item.family,
        container=item.container,
        item_key=item.item_key,
        kind=item.kind,
        outcome=REFUSED_UNREADABLE_UPSTREAM,
    )
    if unreadable:
        row.detail = "subtree_artifact_unreadable"
        return row

    decision = classify_revert(
        family=item.family, kind=item.kind, upstream_present=entity is not None
    )
    row.outcome = decision.outcome
    if decision.action is RevertAction.REFUSE:
        row.detail = "no_subtree_artifact"
        return row

    baseline = baselines.for_family(item.family)
    key = item.baseline_key()
    if decision.action is RevertAction.DROP_BASELINE:
        if not dry_run:
            baseline.pop(key, None)
        return row

    if decision.action in (RevertAction.ADOPT, RevertAction.RESTORE):
        refusal = admission_refusal(item, entity, key)
        if refusal is not None:
            row.outcome = REFUSED_ADMISSION
            row.detail = refusal.code
            return row

    if dry_run:
        return row

    try:
        row.archived_to = apply_revert(
            item, entity, decision.action,
            office_store=office_store, realm_id=realm_id,
        )
    except Exception as exc:  # accounted, never silent; the pass continues
        row.outcome = REFUSED_STORE_ERROR
        row.detail = type(exc).__name__
        return row

    _realign_baseline(
        item, decision.action, baseline, key, row,
        office_store=office_store, realm_id=realm_id,
    )
    return row


def admission_refusal(item: StoreDriftItem, entity, key: str):
    """The same door every pulled payload passes.

    A revert adopts bytes this machine did not author, so it inherits the
    pull's trust boundary rather than opening a second one beside it — and for
    a family with its own door (the instance family's allowlist totality,
    canonical-id and steering-shape refusals) that means the FAMILY's door, not
    just the shared scan, or a revert would admit a body its own pull would
    have turned away.
    """

    door = FAMILY_ARMS[item.family].refuse_door
    if door is not None:
        return door(item.item_key, entity)
    from agent_runtime.realm_kit import refuse_entity

    return refuse_entity(key, payload=to_jsonable(entity))


def apply_revert(
    item: StoreDriftItem, entity, action: RevertAction, *, office_store, realm_id: str | None
) -> str | None:
    """The one store write a decided revert makes, through the family's arm. Raises; the caller accounts. Answers
    where an item was moved to, from the arm that has a place to name (the skill's)."""

    return FAMILY_ARMS[item.family].apply(
        item, entity, action, office_store=office_store, realm_id=realm_id
    )


def _realign_baseline(
    item: StoreDriftItem,
    action: RevertAction,
    baseline: dict[str, str],
    key: str,
    row: RevertRow,
    *,
    office_store,
    realm_id: str | None = None,
) -> None:
    """Record the applied row's post-write content as its new baseline."""

    if FAMILY_ARMS[item.family].baseline is None:
        return
    if action is RevertAction.ARCHIVE_LOCAL:
        # A local-only row has no baseline entry by definition; ``pop`` states
        # that rather than assuming it.
        baseline.pop(key, None)
        return
    try:
        baseline[key] = FAMILY_ARMS[item.family].content_hash(item, office_store=office_store, realm_id=realm_id)
    except Exception as exc:  # the write landed; the receipt did not
        # The write happened, so the row is NOT reported as refused — but a
        # baseline entry that cannot be re-read is left absent rather than
        # guessed, which reclassifies the row as locally added on the next
        # status. Honest, and repairable by a publish.
        baseline.pop(key, None)
        row.detail = f"baseline_unrecorded:{type(exc).__name__}"
