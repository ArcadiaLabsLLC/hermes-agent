"""The drift vocabulary and the drifted-row shape: families, kinds, container keys, ``StoreDriftItem`` and its baseline keys."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

from agent_runtime.realm_kit import SyncFamily

__layer__ = "stores"
__all__ = [
    "DRIFT_KEY_BOARD_DEF",
    "DRIFT_KEY_OFFICE_SURFACE",
    "DRIFT_KIND_ADDED",
    "DRIFT_KIND_CHANGED",
    "DRIFT_KIND_REMOVED",
    "StoreDriftItem",
]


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


def _level_baseline_key(item: StoreDriftItem) -> str:
    from agent_runtime.realms.sync.level_sync import level_baseline_key

    return level_baseline_key(item.item_key)


def _lens_recipe_baseline_key(item: StoreDriftItem) -> str:
    from agent_runtime.lens import LENS_RECIPE_FAMILY

    return LENS_RECIPE_FAMILY.baseline_key(item.item_key)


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
    SyncFamily.LEVEL: _level_baseline_key,
    SyncFamily.LENS_RECIPE: _lens_recipe_baseline_key,
}
