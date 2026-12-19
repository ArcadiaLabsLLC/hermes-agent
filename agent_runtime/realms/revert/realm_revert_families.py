"""The revert's per-family arms: the last-pulled upstream reader each arm reads through, the one-row-per-family dispatch table, and the (family × kind) transition table over it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.realms.revert.realm_revert_decision import (
    DELETED_BY_THE_TEAM_FAMILIES,
    NO_LOCAL_ARCHIVE_FAMILIES,
    OUTCOME_ARCHIVED_LOCAL_ONLY,
    OUTCOME_BASELINE_DROPPED,
    OUTCOME_RESTORED,
    OUTCOME_REVERTED,
    REFUSED_NO_UPSTREAM,
    RevertAction,
    RevertDecision,
    SkillAtCommit,
)
from agent_runtime.realms.revert.realm_revert_level import apply_level, level_content_hash, read_level_upstream, refuse_level_door
from agent_runtime.realms.revert.realm_revert_writes import (
    _apply_persona_def,
    _apply_skill,
    _apply_store_row,
    _refuse_flow_graph,
    instance_baseline_after_revert,
)
from agent_runtime.realms.sync.realm_sync import (
    DRIFT_FAMILY_BOARD,
    DRIFT_FAMILY_BOARD_CARD,
    DRIFT_FAMILY_FLOW_GRAPH,
    DRIFT_FAMILY_OFFICE_ACTOR,
    DRIFT_FAMILY_OFFICE_SURFACE,
    DRIFT_FAMILY_PERSONA_DEFINITION,
    DRIFT_FAMILY_PERSONA_INSTANCE,
    DRIFT_FAMILY_SKILL,
    DRIFT_KIND_ADDED,
    DRIFT_KIND_CHANGED,
    DRIFT_KIND_REMOVED,
    RealmSyncError,
    StoreDriftItem,
)
from agent_runtime.realms.sync.realm_sync.families import SyncFamily
from agent_runtime.realms.sync.realm_sync.git_plumbing import sync_git
from agent_runtime.realms.sync.realm_sync.lens_recipe_drift import (
    apply_lens_recipe,
    lens_recipe_content_hash,
    read_lens_recipe_upstream,
    refuse_lens_recipe_door,
)

__layer__ = "lanes"

__all__ = [
    "FAMILIES",
    "FAMILY_ARMS",
    "PROCESS_ORDER",
    "FamilyArm",
    "Upstream",
    "classify_revert",
    "parse_item_spec",
]


class Upstream:
    """The last-pulled subtree, read through the PULL lane's own readers.

    Per-container and cached, for the reason ``_read_remote_office`` exists at
    all: the payload is truth and the filename is routing, so an item is looked
    up by its decoded key rather than by recomputing a filename token — and the
    directory's ``unreadable`` count travels with the rows, so an artifact that
    exists and would not decode can be told apart from one that is absent.
    """

    def __init__(self, subtree: Path, *, realm_id: str | None = None,
                 skill_commit: tuple[Path, str] | None = None) -> None:
        self._subtree = subtree
        #: The SKILL family's upstream is a COMMIT of the realm's skills folder, ``(repo, sha)``: the clone's
        #: ``HEAD`` for a plain revert, the version's sha for ``--to`` (``realm_revert_version``). The
        #: folder itself is where the realm's skills live and may hold the edits being reverted.
        self._skill_commit = skill_commit
        self._skill_tree: frozenset[str] | None = None
        self._realm_id = realm_id
        self._offices: dict[str, Any] = {}
        self._boards: dict[str, Any] = {}
        #: The instance family is ONE document for the whole realm, so it caches
        #: as one entry rather than per container.
        self._instances: tuple[dict[str, Any], str | None] | None = None
        #: So is the canvas projection.
        self._flow_graphs: tuple[dict[str, Any], str | None] | None = None
        #: And the persona-definition projection.
        self._persona_defs: tuple[dict[str, Any], bool] | None = None
        #: And the workspace levels: ``(bytes by token, unreadable tokens)``.
        self._levels: tuple[dict[str, bytes], set[str]] | None = None
        #: And the shared Lens recipes, the same shape.
        self._lens_recipes: tuple[dict[str, bytes], set[str]] | None = None

    def _office(self, workspace_id: str):
        from agent_runtime.realms.sync.office_sync import _read_remote_office

        if workspace_id not in self._offices:
            office_dir = self._subtree / "store" / "office" / roots.safe_path_token(workspace_id)
            self._offices[workspace_id] = _read_remote_office(office_dir)
        return self._offices[workspace_id]

    def _board(self, board_id: str):
        from agent_runtime.realms.sync.board_sync import _read_remote_board

        if board_id not in self._boards:
            board_dir = self._subtree / "store" / "boards" / roots.safe_path_token(board_id)
            self._boards[board_id] = _read_remote_board(board_dir)
        return self._boards[board_id]

    def _instance(self, instance_id: str) -> tuple[Any, bool]:
        """One instance BODY out of the pulled projection, and whether the
        document itself would not decode.

        The whole family lives in ONE artifact, so ``unreadable`` is a property
        of the document rather than of the row: when the projection will not
        parse, every instance is unreadable and none is absent — and absence is
        what drives the archive arm below."""

        from agent_runtime.realms.sync.persona_instance_sync import read_remote_persona_instances

        if self._instances is None:
            bodies, source = read_remote_persona_instances(self._subtree)
            self._instances = (bodies, source)
        bodies, source = self._instances
        if source == "unreadable":
            return None, True
        return bodies.get(instance_id), False

    def _flow_graph(self, graph_id: str) -> tuple[Any, bool]:
        """One canvas BODY out of the pulled projection, and whether the
        document itself would not decode.

        The instance family's shape exactly, and for the same reason: the whole
        family is ONE artifact, so ``unreadable`` is a property of the document
        rather than of the row. An ABSENT projection is not unreadable — an
        older publisher carries none, and reading that as "the realm dropped
        every drawing" would archive the operator's canvases on a version skew.
        """

        from agent_runtime.realms.sync.flow_graph_sync import read_remote_flow_graphs

        if self._flow_graphs is None:
            self._flow_graphs = read_remote_flow_graphs(self._subtree)
        bodies, source = self._flow_graphs
        if source == "unreadable":
            return None, True
        return bodies.get(graph_id), False

    def _persona_def(self, persona_id: str) -> tuple[Any, bool]:
        """One persona-definition BODY out of the pulled ``store/personas.yaml``,
        read by the pull's own reader.

        A projection file that exists and does not parse as one is UNREADABLE,
        never absent — reading the reader's empty answer as absence would drop
        the baseline on a read failure."""

        from agent_runtime.realms.sync.persona_config_projection import PROJECTION_RELATIVE_PATH
        from agent_runtime.realms.sync.persona_config_pull import read_remote_persona_defs

        if self._persona_defs is None:
            defs, _dropped, source = read_remote_persona_defs(self._subtree)
            projection = self._subtree.joinpath(*PROJECTION_RELATIVE_PATH.split("/"))
            self._persona_defs = (defs, projection.is_file() and source != "projection")
        defs, unreadable = self._persona_defs
        if unreadable:
            return None, True
        return defs.get(persona_id), False

    def _skill(self, slug: str) -> tuple[Any, bool]:
        """The skill's folder at the upstream commit (:class:`SkillAtCommit`), or ``None`` when that
        commit holds no ``SKILL.md`` for it.

        Never ``unreadable``: a skill package is a directory of files, not a document that parses, so
        there is no third state between present and absent.
        """

        if self._skill_commit is None or self._realm_id is None:
            return None, False
        repo, sha = self._skill_commit
        if self._skill_tree is None:
            self._skill_tree = sync_git(repo).tree_paths(sha)
        rel = f"realms/{roots.safe_path_token(self._realm_id)}/skills/{slug}"
        return (SkillAtCommit(repo, sha, rel) if f"{rel}/SKILL.md" in self._skill_tree else None), False

    def _office_surface(self, container: str, _item_key: str) -> tuple[Any, bool]:
        remote = self._office(container)
        return remote.surface, remote.surface_unreadable

    def _office_actor(self, container: str, item_key: str) -> tuple[Any, bool]:
        remote = self._office(container)
        actor = remote.actors.get(item_key)
        return actor, actor is None and remote.unreadable > 0

    def _board_def(self, container: str, _item_key: str) -> tuple[Any, bool]:
        remote = self._board(container)
        return remote.board, remote.board_unreadable

    def _board_card(self, container: str, item_key: str) -> tuple[Any, bool]:
        remote = self._board(container)
        card = remote.cards.get(item_key)
        return card, card is None and remote.unreadable > 0

    def _level(self, _container: str, token: str) -> tuple[Any, bool]:
        if self._levels is None:
            self._levels = read_level_upstream(self._subtree)
        levels, unreadable = self._levels
        return (None, True) if token in unreadable else (levels.get(token), False)

    def _lens_recipe(self, _container: str, token: str) -> tuple[Any, bool]:
        if self._lens_recipes is None:
            self._lens_recipes = read_lens_recipe_upstream(self._subtree)
        recipes, unreadable = self._lens_recipes
        return (None, True) if token in unreadable else (recipes.get(token), False)

    def lookup(self, family: str, container: str, item_key: str) -> tuple[Any, bool]:
        """``(entity_or_None, unreadable)``. ``unreadable`` True means the
        artifact is not decodable HERE, which is never the same answer as
        absent. The family's arm (:data:`FAMILY_ARMS`) names the reader."""

        return FAMILY_ARMS[family].upstream_lookup(self, container, item_key)


def _refuse_persona_instance_door(item_key: str, entity):
    from agent_runtime.realms.sync.persona_instance_sync import refuse_persona_instance

    return refuse_persona_instance(item_key, entity)


def _refuse_flow_graph_door(item_key: str, entity):
    # The canvas family's door is ``parse_flow_graph_doc`` and ONLY that,
    # because that is the only door ``apply_flow_graph_pull`` holds. Adding the
    # shared ``refuse_entity`` scan here would make a revert stricter than the
    # pull for the same bytes — the operator would be refused a drawing that
    # already landed on this machine through the pull, which is a worse lie
    # than either door alone.
    return _refuse_flow_graph(entity)


def _skill_door(_item_key: str, _entity):
    # The skill family adopts a commit the clone already holds: its files passed the secret scan when the
    # pull brought them in or the publish committed them (``secret_scan._assert_no_secret_artifacts`` over
    # ``skill_folder_artifacts``), so there is no further door to hold here.
    return None


def _refuse_persona_def_door(item_key: str, entity):
    # The pull's own per-definition door, for the canvas family's reason: the
    # same bytes must be admissible through a pull and a revert alike.
    from agent_runtime.realms.sync.persona_config_pull import persona_def_admission_refusal

    return persona_def_admission_refusal(item_key, entity)


@dataclass(frozen=True, slots=True)
class FamilyArm:
    """Everything the revert lane dispatches on per drift family — ONE row per family.

    ``process_order``: the band a pass sorts the family into (below);
    ``upstream_lookup``: the last-pulled subtree's reader, ``(upstream, container, key)``;
    ``baseline``: which baseline sidecar records the family's rows (:func:`realm_revert._baseline_io`), ``None``
    for a family that keeps none (the skill family: git's ``HEAD`` is its baseline);
    ``apply``: the one store write a decided revert makes; ``refuse_door``: the family's
    OWN admission door where the pull holds one (``None`` = the shared ``refuse_entity``).
    A new drift family is a new row here; ``tests/agent_runtime/test_realm_revert.py``
    reds while ``store_drift`` can emit a family this table has no row for.
    """

    process_order: int
    upstream_lookup: Callable[[Upstream, str, str], tuple[Any, bool]]
    baseline: str | None
    apply: Callable[..., None]
    refuse_door: Callable[[str, Any], Any] | None = None
    #: The post-write baseline hash, ``(item, realm_id)``; ``None`` = ``realm_revert_writes._current_content_hash``.
    content_hash: Callable[[StoreDriftItem, str | None], str] | None = None


#: Rows before containers, and the CANVAS after the agents it binds. A restored
#: actor leaves its workspace's resurrection-guard ledger, which CHANGES the
#: surface hash — so the surface arm (and the baseline realignment that follows
#: it) must run after the rows it is downstream of, or a ``--all`` pass realigns
#: the surface against a picture one write out of date.
#:
#: The canvas sits LAST for the pull lane's reason, not the surface's: a canvas
#: binds nodes to instance ids, owner-liveness reaping archives a drawing whose
#: owner is gone, and a canvas restored before its owner instance looks exactly
#: like that. ``apply_flow_graph_pull`` runs after ``apply_persona_instance_pull``
#: for this, and a ``--all`` revert that carried both would otherwise restore
#: them in family-name order — ``flow_graph`` before ``persona_instance``.
#: The SKILL family sits in the ROW band (0) and needs nothing from the others:
#: its upstream is a commit of the realm's skills folder and its container is
#: that folder, so no other family's write can change what a skill row reverts
#: to, and no skill write changes another family's hash.
FAMILY_ARMS: dict[str, FamilyArm] = {
    DRIFT_FAMILY_OFFICE_ACTOR: FamilyArm(0, Upstream._office_actor, "office", _apply_store_row),
    DRIFT_FAMILY_BOARD_CARD: FamilyArm(0, Upstream._board_card, "board", _apply_store_row),
    DRIFT_FAMILY_PERSONA_INSTANCE: FamilyArm(
        0, lambda up, _container, key: up._instance(key), "instances", _apply_store_row,
        _refuse_persona_instance_door, instance_baseline_after_revert,
    ),
    DRIFT_FAMILY_SKILL: FamilyArm(
        0, lambda up, _container, key: up._skill(key), None, _apply_skill, _skill_door
    ),
    DRIFT_FAMILY_PERSONA_DEFINITION: FamilyArm(
        0, lambda up, _container, key: up._persona_def(key), "persona_defs", _apply_persona_def,
        _refuse_persona_def_door,
    ),
    DRIFT_FAMILY_OFFICE_SURFACE: FamilyArm(1, Upstream._office_surface, "office", _apply_store_row),
    DRIFT_FAMILY_BOARD: FamilyArm(1, Upstream._board_def, "board", _apply_store_row),
    DRIFT_FAMILY_FLOW_GRAPH: FamilyArm(
        2, lambda up, _container, key: up._flow_graph(key), "flow_graphs", _apply_store_row,
        _refuse_flow_graph_door,
    ),
    SyncFamily.LEVEL: FamilyArm(
        0, Upstream._level, "levels", apply_level, refuse_level_door,
        lambda item, _realm_id: level_content_hash(item),
    ),
    SyncFamily.LENS_RECIPE: FamilyArm(
        0, Upstream._lens_recipe, "lens_recipes", apply_lens_recipe, refuse_lens_recipe_door,
        lambda item, _realm_id: lens_recipe_content_hash(item),
    ),
}
#: The revert-addressable families and their sort bands, read off the table.
FAMILIES = frozenset(FAMILY_ARMS)
PROCESS_ORDER = {family: arm.process_order for family, arm in FAMILY_ARMS.items()}


def parse_item_spec(raw: str) -> tuple[str, str, str]:
    """``FAMILY:CONTAINER:KEY`` → the triple. Raises ``RealmSyncError
    invalid_request`` for anything else: an unparseable selector is a fault in
    the REQUEST, and guessing at one is how the wrong desk gets archived.

    **The CONTAINER may be blank, and blank means blank** (w17/hb's row, fixed
    2026-09-06). A drift row whose holder is gone has no container to name — the
    persona-instance family's ``removed`` rows are exactly that: a baselined
    agent with no live record, whose ``workspace_id`` died with the record it
    was read from. The walk writes ``container=""`` there rather than guess one,
    so ``FAMILY::KEY`` is that row's own ``spec`` echoed back and refusing it
    left the family's removals reachable only through ``--all``.

    The canvas family's trick — derive the container from the item key
    (``owner_instance_id_of``) — is not available here and would not be honest
    if it were: a graph id literally CONTAINS its owner's id, while an instance
    id says nothing about the workspace that held it. And this family needs no
    container at all: ``Upstream.lookup`` reads the persona-instance projection
    (one realm-wide document) by key and never touches the container, so the
    blank is the accurate value rather than a missing one.

    A blank container is never a WILDCARD. Selection stays an exact match
    against the derived drift set (``by_spec`` in :func:`realm_revert.revert_realm_sync`), so
    ``FAMILY::KEY`` reaches only a row that itself reported a blank; a row that
    has a container is still addressed by it. Family and key stay required: a
    blank family has no transition table to dispatch on, and a blank key names
    nothing.
    """

    text = str(raw or "").strip()
    parts = text.split(":", 2)
    if len(parts) != 3 or not parts[0].strip() or not parts[2].strip():
        raise RealmSyncError(
            "invalid_request",
            "--item takes FAMILY:CONTAINER:KEY (e.g. office_actor:ws_x:dev_agent_1234); "
            "the container — and only the container — may be empty, for a row whose "
            "holder is gone (persona_instance::personainst_1234).",
            safe_details={"item": text},
        )
    family, container, item_key = (part.strip() for part in parts)
    if family not in FAMILIES:
        raise RealmSyncError(
            "invalid_request",
            f"Unknown drift family {family!r}; expected one of {sorted(FAMILIES)}.",
            safe_details={"item": text},
        )
    return family, container, item_key


_RESTORE = RevertDecision(RevertAction.RESTORE, OUTCOME_RESTORED)
_ADOPT = RevertDecision(RevertAction.ADOPT, OUTCOME_REVERTED)
_ARCHIVE_LOCAL = RevertDecision(RevertAction.ARCHIVE_LOCAL, OUTCOME_ARCHIVED_LOCAL_ONLY)
_DROP_BASELINE = RevertDecision(RevertAction.DROP_BASELINE, OUTCOME_BASELINE_DROPPED)
_REFUSE_NO_UPSTREAM = RevertDecision(RevertAction.REFUSE, REFUSED_NO_UPSTREAM)

#: ``kind → (upstream present, upstream absent)`` for a family with no exception below.
#: ``removed``: the baseline says the realm has the row and locally it is archived or gone.
#: ``added``: no baseline entry — a statement about what THIS install last published, not about
#: what the realm holds, so a row the subtree does have is adopted, never deleted.
_BY_KIND: dict[str, tuple[RevertDecision, RevertDecision]] = {
    DRIFT_KIND_REMOVED: (_RESTORE, _DROP_BASELINE),
    DRIFT_KIND_CHANGED: (_ADOPT, _DROP_BASELINE),
    DRIFT_KIND_ADDED: (_ADOPT, _ARCHIVE_LOCAL),
}
#: The (family, kind) rows whose upstream-ABSENT arm differs from :data:`_BY_KIND`.
#: A desk or card this install edited that the team's copy no longer has: a teammate deleted it, and
#: reverting to the team's copy archives it here (no tombstone), as a pull of an unedited one does;
#: dropping only the baseline left it reading "added", and the next publish put the teammate's delete
#: back (TASK-REALM-DELETE-MEETS-AN-EDIT). MUTATION: map it to _DROP_BASELINE and
#: test_transition_table reddens at the office_actor and board_card changed rows.
#: A family with no local-only archive lane refuses an ``added`` row upstream lacks.
_ABSENT_EXCEPTIONS: dict[tuple[str, str], RevertDecision] = {
    **{(family, DRIFT_KIND_CHANGED): _ARCHIVE_LOCAL for family in DELETED_BY_THE_TEAM_FAMILIES},
    **{(family, DRIFT_KIND_ADDED): _REFUSE_NO_UPSTREAM for family in NO_LOCAL_ARCHIVE_FAMILIES},
}
#: ``(family, kind) → (upstream present, upstream absent)``: the whole revert transition table.
_REVERT_TABLE: dict[tuple[str, str], tuple[RevertDecision, RevertDecision]] = {
    (family, kind): (present, _ABSENT_EXCEPTIONS.get((family, kind), absent))
    for family in FAMILIES
    for kind, (present, absent) in _BY_KIND.items()
}


def classify_revert(*, family: str, kind: str, upstream_present: bool) -> RevertDecision:
    """THE transition table (:data:`_REVERT_TABLE`), pure and total over (family × kind × upstream).

    ``upstream_present`` is "the last-pulled subtree holds a decodable artifact
    for this row" — the only fact about upstream this decision needs. The
    unreadable case never reaches here: a subtree artifact that exists and will
    not decode is refused by the caller rather than folded into ``False``,
    because ``False`` is what drives the two delete-shaped arms. A (family, kind)
    the table has no row for is a fault in the request: ``ValueError invalid_request``.
    """

    arms = _REVERT_TABLE.get((family, kind))
    if arms is None:
        raise ValueError("invalid_request")
    present, absent = arms
    return present if upstream_present else absent
