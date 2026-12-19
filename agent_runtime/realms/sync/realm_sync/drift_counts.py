"""The per-family drift counts the status envelope carries, each DERIVED from the drift rows."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import Workspace
from agent_runtime.realms.sync.realm_sync.families import SyncFamily
from agent_runtime.realms.sync.realm_sync.drift_items import (
    DRIFT_KIND_ADDED,
    DRIFT_KIND_CHANGED,
    DRIFT_KIND_REMOVED,
    StoreDriftItem,
)
from agent_runtime.realms.sync.realm_sync.drift import board_store_drift_items, office_store_drift_items

__layer__ = "stores"
__all__ = [
    "BOARD_DRIFT_COUNTS",
    "FLOW_GRAPH_DRIFT_COUNTS",
    "LEVEL_DRIFT_COUNTS",
    "OFFICE_DRIFT_COUNTS",
    "PERSONA_DEFINITION_DRIFT_COUNTS",
    "PERSONA_INSTANCE_DRIFT_COUNTS",
    "SKILL_DRIFT_COUNTS",
    "any_store_drift",
    "board_store_drift",
    "drift_counts",
    "office_store_drift",
    "store_drift_family_counts",
]


#: (count name, family, kind or None for "every row of this family"). The
#: existing four-key count shapes are DERIVED through these tables — the
#: launcher parses them today, so they are additive-only contracts.
BOARD_DRIFT_COUNTS = (
    ("boards_changed", SyncFamily.BOARD, None),
    ("cards_changed", SyncFamily.BOARD_CARD, DRIFT_KIND_CHANGED),
    ("cards_added", SyncFamily.BOARD_CARD, DRIFT_KIND_ADDED),
    ("cards_removed", SyncFamily.BOARD_CARD, DRIFT_KIND_REMOVED),
)
OFFICE_DRIFT_COUNTS = (
    ("offices_changed", SyncFamily.OFFICE_SURFACE, None),
    ("actors_changed", SyncFamily.OFFICE_ACTOR, DRIFT_KIND_CHANGED),
    ("actors_added", SyncFamily.OFFICE_ACTOR, DRIFT_KIND_ADDED),
    ("actors_removed", SyncFamily.OFFICE_ACTOR, DRIFT_KIND_REMOVED),
)
#: The instance family's counts. A NEW key group under ``store_drift``, additive
#: like the ``items`` list beside it: a launcher that does not read it is
#: unaffected, and one that does can finally say WHICH agent is unpublished
#: rather than only that a desk is.
PERSONA_INSTANCE_DRIFT_COUNTS = (
    ("instances_changed", SyncFamily.PERSONA_INSTANCE, DRIFT_KIND_CHANGED),
    ("instances_added", SyncFamily.PERSONA_INSTANCE, DRIFT_KIND_ADDED),
    ("instances_removed", SyncFamily.PERSONA_INSTANCE, DRIFT_KIND_REMOVED),
)
#: The canvas family's counts, additive beside the instance family's and shaped
#: identically. The top-level ``flow_graphs`` row keeps its own ``unpublished``
#: number and the two are NOT the same total: ``unpublished`` counts drawings
#: this machine holds that the realm has not seen, so it equals
#: ``canvases_added + canvases_changed`` and says nothing about
#: ``canvases_removed`` — a graph that was reaped here still has a baseline
#: entry and nothing left to publish. One walk, two questions.
FLOW_GRAPH_DRIFT_COUNTS = (
    ("canvases_changed", SyncFamily.FLOW_GRAPH, DRIFT_KIND_CHANGED),
    ("canvases_added", SyncFamily.FLOW_GRAPH, DRIFT_KIND_ADDED),
    ("canvases_removed", SyncFamily.FLOW_GRAPH, DRIFT_KIND_REMOVED),
)
#: The skill family's counts, shaped like every family above it. ``any_store_drift``
#: sums every count dict it finds under ``store_drift``, so adding this group is
#: what makes a locally-edited skill light ``unpublished_changes`` — the operator's
#: "I have changes I can push" — instead of the sheet reading "In sync" over a
#: canonical package that differs from the realm's.
SKILL_DRIFT_COUNTS = (
    ("skills_changed", SyncFamily.SKILL, DRIFT_KIND_CHANGED),
    ("skills_added", SyncFamily.SKILL, DRIFT_KIND_ADDED),
    ("skills_removed", SyncFamily.SKILL, DRIFT_KIND_REMOVED),
)

#: The persona-definition family's counts. No ``removed`` counter, deliberately:
#: a baselined persona that no longer resolves here, or is no longer in this
#: realm's publish set, cannot be told apart from a de-selected one, and its only
#: revert would MINT a persona record — the family cannot express it honestly.
PERSONA_DEFINITION_DRIFT_COUNTS = (
    ("personas_changed", SyncFamily.PERSONA_DEFINITION, DRIFT_KIND_CHANGED),
    ("personas_added", SyncFamily.PERSONA_DEFINITION, DRIFT_KIND_ADDED),
)
#: The level family's counts, shaped like every sibling family's. :func:`any_store_drift`
#: sums them, so an unpublished level lights ``unpublished_changes`` through the
#: drift block as well as through the top-level row.
LEVEL_DRIFT_COUNTS = (
    ("levels_changed", SyncFamily.LEVEL, DRIFT_KIND_CHANGED),
    ("levels_added", SyncFamily.LEVEL, DRIFT_KIND_ADDED),
    ("levels_removed", SyncFamily.LEVEL, DRIFT_KIND_REMOVED),
)


def drift_counts(
    items: list[StoreDriftItem], spec: tuple[tuple[str, str, str | None], ...]
) -> dict[str, int]:
    """The counts, DERIVED from the rows. Every row of a family lands in exactly
    one counter and every counter counts rows, so ``any count > 0`` and
    ``items != []`` cannot disagree."""

    return {
        name: sum(
            1
            for item in items
            if item.family == family and (kind is None or item.kind == kind)
        )
        for name, family, kind in spec
    }


def store_drift_family_counts(drift_items: list) -> dict[str, Any]:
    """The per-family counts of one drift walk: ONE table for ``store_drift`` (status) and
    ``store_drift_after`` (both revert verbs), so a revert answers for every family it can
    revert (RT-REVERT-DRIFT-AFTER-OMITS-FAMILIES)."""

    return {
        "boards": drift_counts(drift_items, BOARD_DRIFT_COUNTS),
        "office": drift_counts(drift_items, OFFICE_DRIFT_COUNTS),
        # Additive third family (instance-replication H4). ``any_store_drift``
        # sums every family it finds, so a locally-authored agent nobody has
        # published now lights "unpublished changes" — which is the honest
        # answer, and exactly the reason the office family was added on 2026-08-29
        # ("the sheet kept saying In sync while the local store had drifted").
        "persona_instances": drift_counts(drift_items, PERSONA_INSTANCE_DRIFT_COUNTS),
        # Additive fourth family (canvas-replication w13/h2, revert arm w17/hb).
        # It arrives WITH its revert arm, which is why it was not here before:
        # a drift row the revert lane cannot address is an exit that does not
        # exist. ``any_store_drift`` sums it like the rest, so an unpublished
        # drawing now lights "unpublished changes" instead of being visible only
        # as a count on the ``flow_graphs`` row below.
        "flow_graphs": drift_counts(drift_items, FLOW_GRAPH_DRIFT_COUNTS),
        # Additive fifth family (held-skill-publish-direction §4.5). It arrives
        # WITH its revert arm and its resolve verb, for the canvas family's
        # reason: a drift row the operator cannot address is an exit that does
        # not exist.
        "skills": drift_counts(drift_items, SKILL_DRIFT_COUNTS),
        # Additive sixth family (2026-09-28): the persona DEFINITIONS, compared
        # as the resolved record's projection against the last-synced baseline,
        # so a local model-switcher edit lights "unpublished changes". Arrives
        # with its revert arm, for the canvas family's reason.
        "personas": drift_counts(drift_items, PERSONA_DEFINITION_DRIFT_COUNTS),
        # Additive seventh family (2026-10-16, owner ruling 2026-10-10: one count):
        # the workspace LEVEL, with its revert arm. The top-level ``levels`` row
        # stays for one release so an older launcher keeps its count.
        "levels": drift_counts(drift_items, LEVEL_DRIFT_COUNTS),
    }


def board_store_drift(realm_id: str, workspaces: list[Workspace]) -> dict[str, int]:
    """Board content drift vs the never-synced baseline sidecar, for boards whose
    ``workspace_id`` belongs to this realm's workspaces.

    Compares CURRENT ``BoardStore`` semantic content hashes (``board_content_hash``
    — revision/timestamps excluded) against ``read_board_baseline(realm_id)``: the
    exact hash/baseline machinery the publish and pull lanes already use. A
    missing/empty baseline on a server-bound realm means nothing has been
    published yet, so every board+card counts as unpublished — that is honest.

    Pure and read-only: no git, no network, no new merge rules (office plan §10
    simplicity budget). ``boards_changed`` counts board defs whose hash drifted;
    ``cards_changed`` counts active cards whose hash drifted from a known
    baseline; ``cards_added`` counts active cards with no baseline entry; and
    ``cards_removed`` counts baseline cards no longer active locally (archived /
    deleted since the last publish).

    DERIVED from :func:`board_store_drift_items` since 2026-08-31 — one walk,
    one authority. The four keys and their exact meanings are unchanged (the
    launcher parses them); what changed is that each one is now the size of a
    NAMED set of rows rather than an accumulator nothing else can see.
    """

    return drift_counts(board_store_drift_items(realm_id, workspaces), BOARD_DRIFT_COUNTS)


def office_store_drift(realm_id: str, workspaces: list[Workspace]) -> dict[str, int]:
    """Mission Office content drift vs the never-synced baseline sidecar, for the
    workspaces that belong to this realm.

    The office twin of ``board_store_drift`` directly above, and deliberately
    the same shape: compare CURRENT ``OfficeStore`` semantic content hashes
    (``office_content_hash`` — revision/timestamps excluded) against
    ``read_office_baseline(realm_id)``, the exact baseline the office publish and
    pull lanes already write and read. A missing/empty baseline on a server-bound
    realm means nothing has been published yet, so every current actor counts as
    added — that is honest, and it mirrors the board rule.

    This exists because the outbound direction had no accounting at all: git only
    knows the checked-out realm repo, and archiving every actor of a workspace
    never touches that repo until publish, so the sheet kept saying "In sync"
    while the local store had drifted away from what was published (measured
    2026-08-29 on ``ws_testv4_afb811``).

    Pure and read-only: no git, no network, no writes (office plan §10 simplicity
    budget). ``offices_changed`` counts surfaces whose hash drifted;
    ``actors_changed`` counts active actors whose hash drifted from a known
    baseline; ``actors_added`` counts active actors with no baseline entry; and
    ``actors_removed`` counts baseline actors no longer active locally (archived
    or removed since the last publish).

    Two under-count guards, both preferring silence to a delete-shaped lie:

    * an actor directory that does not fully READ (``scan.unreadable``) skips
      that workspace's ENTIRE actor accounting. ``scan_actors`` carries the
      shortfall precisely so this arm can ask; spending only its rows would hand
      back a short list and the baseline diff would then report N removals for
      actors whose files merely would not open here — the same lie
      ``update_office_baseline_after_sync`` refuses to write.
    * a workspace with no office directory contributes nothing, and a
      missing/unreadable surface only skips its own ``offices_changed`` row (the
      actor accounting still runs when the listing is readable).

    DERIVED from :func:`office_store_drift_items` since 2026-08-31 — one walk,
    one authority, the board twin's change for the board twin's reason. The four
    keys and their meanings are unchanged.
    """

    return drift_counts(office_store_drift_items(realm_id, workspaces), OFFICE_DRIFT_COUNTS)


def any_store_drift(store_drift: dict[str, Any]) -> bool:
    """True iff any drift family reports a nonzero count (drives the additive
    ``unpublished_changes`` status flag).

    Only the COUNT families are asked. ``store_drift`` also carries the additive
    ``items`` list, and a list has no counts to sum — the two can never disagree
    anyway (every row lands in exactly one counter, see :func:`drift_counts`),
    so this reads the halves it was written for rather than growing a second
    answer for the same question.
    """

    return any(
        count
        for family in store_drift.values()
        if isinstance(family, dict)
        for count in family.values()
    )
