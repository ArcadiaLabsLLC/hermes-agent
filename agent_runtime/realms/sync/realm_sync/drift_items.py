"""The drift vocabulary and the drifted-row shape: families, kinds, container keys, ``StoreDriftItem`` and its baseline keys."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

from agent_runtime.realms.sync.realm_sync.families import SyncFamily
from agent_runtime.realms.sync.realm_sync.level_drift import level_drift_key
from agent_runtime.realms.sync.realm_sync.lens_recipe_drift import lens_recipe_drift_key

__layer__ = "stores"
__all__ = [
    "DRIFT_FAMILY_BOARD",
    "DRIFT_FAMILY_BOARD_CARD",
    "DRIFT_FAMILY_FLOW_GRAPH",
    "DRIFT_FAMILY_LEVEL",
    "DRIFT_FAMILY_OFFICE_ACTOR",
    "DRIFT_FAMILY_OFFICE_SURFACE",
    "DRIFT_FAMILY_PERSONA_DEFINITION",
    "DRIFT_FAMILY_PERSONA_INSTANCE",
    "DRIFT_FAMILY_SKILL",
    "DRIFT_KEY_BOARD_DEF",
    "DRIFT_KEY_OFFICE_SURFACE",
    "DRIFT_KIND_ADDED",
    "DRIFT_KIND_CHANGED",
    "DRIFT_KIND_REMOVED",
    "StoreDriftItem",
]


#: The itemizable store-drift families — members of the ONE sync vocabulary,
#: ``families.SyncFamily``; these names are import-compatibility aliases for
#: ``realm_revert`` and its tests (each IS the member), and nothing in this
#: package reads them. A family is the pair (store, row granularity) — never the
#: layer — because it is what a per-item revert has to address:
#: ``board``/``office_surface`` are the CONTAINER definitions,
#: ``board_card``/``office_actor`` the rows inside them.
DRIFT_FAMILY_BOARD = SyncFamily.BOARD
DRIFT_FAMILY_BOARD_CARD = SyncFamily.BOARD_CARD
DRIFT_FAMILY_OFFICE_SURFACE = SyncFamily.OFFICE_SURFACE
DRIFT_FAMILY_OFFICE_ACTOR = SyncFamily.OFFICE_ACTOR
#: The replicated persona-INSTANCE family (instance-replication plan H4). Rows
#: here are the AGENTS behind the desks, not the desks: an actor and its
#: instance drift independently (an operator can rename an agent without moving
#: its desk), so folding the two into one family would let one row's publish
#: silently speak for the other's.
DRIFT_FAMILY_PERSONA_INSTANCE = SyncFamily.PERSONA_INSTANCE
#: The replicated CANVAS family (canvas-replication plan w13/h2). Joined the
#: drift set on 2026-09-05, in the same change as its revert arm — w14/h2
#: deliberately shipped the counts as a top-level ``flow_graphs`` key first,
#: because ``realm_revert`` subscripts ``PROCESS_ORDER[row.family]`` and a
#: drift row with no revert arm offers the operator an exit that does not exist.
#: The arm exists now, so the rows do.
DRIFT_FAMILY_FLOW_GRAPH = SyncFamily.FLOW_GRAPH
#: The SKILL PACKAGE family (2026-09-12, held-skill-publish-direction §4.5). The
#: LAST synced family to get drift rows, and the reason is the reason it had no
#: baseline: with no never-synced baseline there was nothing to compare a local
#: package against, so an operator who edited a skill got "In sync" from the sheet
#: while their canonical copy differed from what the realm carries — and no revert
#: row, because a row the revert lane cannot address is an exit that does not
#: exist. The container is EMPTY: a skill package is held by the shared skills
#: root, which is one per machine and not a realm-scoped container, so the row's
#: own spec is ``skill::<slug>`` (``parse_item_spec`` accepts a blank container —
#: see its docstring).
DRIFT_FAMILY_SKILL = SyncFamily.SKILL
#: The persona-DEFINITION family (2026-09-28, owner ruling "one authority — the
#: resolved record"). A row is a persona whose local body — what a publish would
#: ship, :func:`persona_config_projection.local_persona_bodies` — differs from the
#: last-synced baseline. The container is EMPTY: the definitions travel in ONE
#: realm-wide document, so the row's spec is ``persona_definition::<id>``.
DRIFT_FAMILY_PERSONA_DEFINITION = SyncFamily.PERSONA_DEFINITION
#: The workspace LEVEL family (2026-10-16): joined with its revert arm (``realm_sync.level_drift``).
DRIFT_FAMILY_LEVEL = SyncFamily.LEVEL

DRIFT_KIND_ADDED = "added"
DRIFT_KIND_CHANGED = "changed"
DRIFT_KIND_REMOVED = "removed"

#: The item_key a CONTAINER definition row carries. The container itself is
#: already named by ``container``, so this is the same suffix its baseline key
#: has always used (``<board_id>:board`` / ``<workspace_id>:office``) rather
#: than a second spelling invented for the wire.
DRIFT_KEY_BOARD_DEF = "board"
DRIFT_KEY_OFFICE_SURFACE = "office"


@dataclass(frozen=True, slots=True)
class StoreDriftItem:
    """ONE drifted store row, and the only thing the counts are made of.

    The counts below used to be four ``+= 1`` accumulators inside the walk, so
    the sheet could say "1 actor removed" and nothing in the runtime could say
    WHICH — the operator's only exit from unpublished changes was Publish, for
    an item the product would not name (measured 2026-08-31 on the Mac store:
    ``offices_changed 1, actors_removed 1``). Itemizing first and deriving the
    counts keeps ONE walk and ONE authority: a row that is counted is a row that
    can be reverted, by construction rather than by two loops agreeing.
    """

    family: str
    container: str  # workspace_id (office families) or board_id (board families)
    item_key: str
    kind: str  # added | changed | removed

    def as_dict(self) -> dict[str, str]:
        return {
            "family": self.family,
            "container": self.container,
            "item_key": self.item_key,
            "kind": self.kind,
        }

    @property
    def spec(self) -> str:
        """The ``FAMILY:CONTAINER:KEY`` token ``realm sync revert --item`` takes."""

        return f"{self.family}:{self.container}:{self.item_key}"

    def baseline_key(self) -> str:
        """This row's key in its family's baseline sidecar.

        Delegated to the sidecar owners' own key helpers rather than respelled:
        the revert lane realigns these exact entries, and a second spelling of a
        key is free to disagree with the first.
        """

        return _BASELINE_KEY_OF.get(self.family, _office_actor_baseline_key)(self)



def _board_baseline_key(item: StoreDriftItem) -> str:
    from agent_runtime.realms.sync.board_sync import _board_key

    return _board_key(item.container)


def _board_card_baseline_key(item: StoreDriftItem) -> str:
    from agent_runtime.realms.sync.board_sync import _card_key

    return _card_key(item.container, item.item_key)


def _office_surface_baseline_key(item: StoreDriftItem) -> str:
    from agent_runtime.realms.sync.office_sync import _surface_key

    return _surface_key(item.container)


def _office_actor_baseline_key(item: StoreDriftItem) -> str:
    from agent_runtime.realms.sync.office_sync import _actor_key

    return _actor_key(item.container, item.item_key)


def _persona_instance_drift_key(item: StoreDriftItem) -> str:
    from agent_runtime.realms.sync.persona_instance_sync import instance_baseline_key

    # Keyed on the id ALONE, with no container in it, and that is the Option A
    # ruling showing through: one shared instance id realm-wide means the id is
    # already unique across every workspace, so a workspace-qualified key would
    # be a second spelling of an identity that has only one.
    return instance_baseline_key(item.item_key)


def _skill_drift_key(item: StoreDriftItem) -> str:
    # The slug alone: a realm skill's slug is unique in its realm's skills folder, and the family keeps no
    # baseline sidecar (git's ``HEAD`` of the folder is its baseline), so the key names the row only.
    return item.item_key


def _persona_definition_drift_key(item: StoreDriftItem) -> str:
    # The persona config baseline is keyed on the bare persona id
    # (``update_persona_config_baseline_after_publish`` / the pull).
    return item.item_key


def _flow_graph_drift_key(item: StoreDriftItem) -> str:
    from agent_runtime.realms.sync.flow_graph_sync import flow_graph_baseline_key

    # Same reasoning as the instance family's, one step further along: graph
    # identity IS the owner instance's id (``runtime:<id>``), so the key is
    # already realm-unique and the container is display and scoping only.
    return flow_graph_baseline_key(item.item_key)


#: Which baseline-sidecar key a drift row realigns, per family (rule 12's table
#: for the ladder ``baseline_key`` used to be). A family missing here is keyed
#: as an office actor, which is what the ladder's last arm did.
_BASELINE_KEY_OF: Final[Mapping[str, Callable[[StoreDriftItem], str]]] = {
    SyncFamily.BOARD: _board_baseline_key,
    SyncFamily.BOARD_CARD: _board_card_baseline_key,
    SyncFamily.OFFICE_SURFACE: _office_surface_baseline_key,
    SyncFamily.OFFICE_ACTOR: _office_actor_baseline_key,
    SyncFamily.PERSONA_INSTANCE: _persona_instance_drift_key,
    SyncFamily.SKILL: _skill_drift_key,
    SyncFamily.FLOW_GRAPH: _flow_graph_drift_key,
    SyncFamily.PERSONA_DEFINITION: _persona_definition_drift_key,
    SyncFamily.LEVEL: level_drift_key,
    SyncFamily.LENS_RECIPE: lens_recipe_drift_key,
}
