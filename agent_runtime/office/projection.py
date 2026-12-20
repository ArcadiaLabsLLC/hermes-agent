"""The office surface's one projection: what every reader of a workspace's office is handed.

``runtime.office.get``, the ``runtime.office.subscribe`` baseline and ``hermes harness office`` all read
:func:`project_office` (row ``RT-PKG-THE-OFFICE-HAS-ONE-SURFACE-PROJECTION``), so the actor bound
(:data:`~agent_runtime.office.defaults.MAX_OFFICE_ACTORS_PROJECTED`) and its two accountings are decided once:
``actors_truncated`` counts the cut WE chose and ``actors_unreadable`` the actor files the platform would not
decode (``ActorScan.unreadable``). Both are measured against the scan's own length, never a list already
shortened by an unreadable file, which would make the cut answer 0 for an office that is not whole (RD-H4 /
EG-1.5). The conflict list rides with the keys the scan had to GUESS from a filename (``ConflictScan``,
RD-5): for a long actor key the guess is not the key, so a reader must not present it as one.

The wire body is :meth:`OfficeProjection.wire`; the CLI re-keys the same object, and each actor through
:func:`office_actor_row`.
"""

from __future__ import annotations

from typing import NamedTuple

from agent_runtime.office.defaults import MAX_OFFICE_ACTORS_PROJECTED, office_item_wire_row
from agent_runtime.office.models import ConflictScan
from agent_runtime.vocabulary import OfficeActor, OfficeSurface, to_jsonable

__layer__ = "stores"

__all__ = ["OfficeProjection", "office_actor_row", "project_office"]


class OfficeProjection(NamedTuple):
    """One workspace's office as read once: the surface, the actors within the bound, and what was left out."""

    surface: OfficeSurface
    #: The actors within the bound, in scan order.
    actors: tuple[OfficeActor, ...]
    #: Every readable actor the workspace has, the cut ones included.
    actor_count: int
    actors_unreadable: int
    conflicts: ConflictScan

    @property
    def actors_truncated(self) -> int:
        return self.actor_count - len(self.actors)

    def wire(self) -> dict:
        """The ``runtime.office.get`` body (and the subscribe baseline's)."""

        return {
            "workspace_id": self.surface.workspace_id,
            "folders": list(self.surface.folders),
            "revision": self.surface.revision,
            "updated_at": to_jsonable(self.surface.updated_at),
            # The item shape is ``office_item_wire_row``'s, the one ``runtime.agent.create``'s ack carries too.
            "items": [office_item_wire_row(actor, item) for actor in self.actors for item in actor.items],
            "conflict_actor_keys": self.conflicts.keys,
            "conflict_review_versions": self.conflicts.review_versions,
            "conflict_guessed_keys": self.conflicts.guessed_keys,
            "conflict_kinds": {key: str(kind) for key, kind in self.conflicts.kinds.items()},
            "actors_truncated": self.actors_truncated,
            "actors_unreadable": self.actors_unreadable,
        }


def project_office(store, workspace_id: str, *, surface: OfficeSurface | None = None) -> OfficeProjection | None:
    """*workspace_id*'s office through *store* (an ``OfficeStore``), or ``None`` when it has no surface.

    *surface* stands in for the stored one (a dry run's would-be surface); actors and conflicts are read from
    disk either way. A caller that must not race a write holds the workspace's office lock.
    """

    if surface is None:
        if not store.surface_exists(workspace_id):
            return None
        surface = store.get_surface(workspace_id)
    scan = store.scan_actors(workspace_id)
    # MUTATION: count len(projected) here and test_office_full_row_accounts_its_actor_bound reddens.
    return OfficeProjection(surface=surface, actors=tuple(scan.actors[:MAX_OFFICE_ACTORS_PROJECTED]),
                            actor_count=len(scan.actors), actors_unreadable=int(scan.unreadable),
                            conflicts=store.scan_conflicts(workspace_id))


def office_actor_row(actor: OfficeActor) -> dict:
    """One actor with its items as the CLI prints it: the item fields as the store holds them (the wire's
    ``office_item_wire_row`` repeats the actor's fields onto each item and coerces floats; this row does not)."""

    return {
        "actor_key": actor.actor_key,
        "persona_id": actor.persona_id,
        "persona_instance_id": actor.persona_instance_id,
        "backing_profile": actor.backing_profile,
        "items": [
            {
                "item_id": item.item_id,
                "persona_id": item.persona_id,
                "kind": item.kind,
                "position": list(item.position),
                "folder": item.folder,
                "display_name": item.display_name,
                "pet_slug": item.pet_slug,
                "scale": item.scale,
            }
            for item in actor.items
        ],
        "revision": actor.revision,
        "updated_at": to_jsonable(actor.updated_at),
        "updated_by": actor.updated_by,
    }
