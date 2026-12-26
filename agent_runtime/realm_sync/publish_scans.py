"""One pass per store family over what this realm publishes: office, level, map.

Each scan returns the artifacts together with what it refused (and, where the
publish records a baseline, the hashes it read) so a family that cannot travel is a
typed row, never a silent omission.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:
    from agent_runtime.agents import InstanceVisibility

from agent_runtime.install_roots import roots
from agent_runtime.office import office_actor_path, office_surface_path
from agent_runtime.vocabulary import Workspace, to_jsonable
from agent_runtime.realm_kit import RealmSyncArtifact
from agent_runtime.realm_kit import SyncFamily
from agent_runtime.realm_kit import DocumentPublishScan, document_publish_scan

__layer__ = "stores"
__all__ = [
    "LevelPublishScan",
    "MapPublishScan",
    "OfficePublishScan",
    "_level_publish_scan",
    "_map_publish_scan",
    "_office_publish_scan",
]


class OfficePublishScan(NamedTuple):
    """What ONE pass over the office store says this realm publishes.

    Each accepted desk supplies its frozen artifact, baseline hash, required
    persona and instance in the same pass. Refused workspaces supply none of
    these and carry an explicit reason.
    """

    artifacts: list[RealmSyncArtifact]
    persona_ids: list[str]
    refused: list[dict[str, Any]]
    instance_ids: list[str]
    hashes: dict[str, str]


def _office_bytes(row) -> bytes:
    # Freeze what we checked. Reopening a mutable store file later could ship a different binding.
    return json.dumps(to_jsonable(row), indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")


def publish_visibility() -> InstanceVisibility:
    from agent_runtime.agents import scan_instance_visibility
    from agent_runtime.vocabulary import PersonaInstancesUnreadable
    from agent_runtime.realm_kit import RealmSyncError

    try:
        return scan_instance_visibility()
    except PersonaInstancesUnreadable as exc:
        raise RealmSyncError(
            "instance_visibility_unknown", "Cannot verify which agents are private. Repair unreadable instance rows."
        ) from exc


def _office_publish_scan(workspaces: list[Workspace], *, visibility: InstanceVisibility | None = None) -> OfficePublishScan:
    """Mission Office artifact family: office.json + active actor files for
    surfaces whose workspace belongs to this realm. ``archive/``,
    ``conflicts/`` and the never-synced baseline are all excluded (only
    ``office.json`` and ``actors/`` are walked). Publish replaces the realm
    subtree wholesale (see ``publish_realm_sync``), so actor removals/archives
    propagate as absences; pull applies the per-actor 3-way baseline merge via
    ``office_sync.apply_office_pull``.

    A workspace whose actor directory does not fully read publishes NOTHING and
    gets a typed refusal. Publishing only the readable rows would turn an
    unreadable desk into a removal when a peer pulled this workspace. Dropping the workspace from
    the subtree is safe where dropping one actor is not — a pull only classifies
    the office directories the subtree actually contains.
    """

    from agent_runtime.office import OfficeStore
    from agent_runtime.office import defaults as office_models
    from agent_runtime.realm_families import OfficeSyncRefusal, _actor_key, _surface_key, shared_actor, shared_surface

    visibility = visibility or publish_visibility()
    workspace_ids = {ws.id for ws in workspaces}
    store = OfficeStore()
    hashes = {}
    artifacts: list[RealmSyncArtifact] = []
    persona_ids: list[str] = []
    instance_ids: list[str] = []
    refused: list[dict[str, Any]] = []
    for workspace_token in store.list_workspaces():
        try:
            surface = store.get_surface(workspace_token)
        except Exception as exc:  # accounted, never silent
            # Cannot be realm-filtered: the workspace id lives INSIDE the file
            # that would not parse, so this row names the store token and is
            # reported to whoever publishes. Silence here published an empty
            # office for a surface that exists.
            refused.append(
                {
                    "workspace_id": str(workspace_token),
                    "reason": "surface_unreadable",
                    "error": type(exc).__name__,
                }
            )
            continue
        if surface.workspace_id not in workspace_ids:
            continue
        # ``scan.unreadable`` is what the refusal below is minted from: the rows
        # alone answer "these are the actors" for a directory this read may only
        # have partly decoded.
        scan = store.scan_actors(workspace_token)
        refusal = OfficeSyncRefusal.for_scan(surface.workspace_id, scan)
        if refusal is not None:
            refused.append(refusal.as_dict())
            continue
        ws_token = roots.safe_path_token(workspace_token)
        surface_path = office_surface_path(workspace_token)
        if surface_path.exists():
            surface = shared_surface(surface, visibility)
            hashes[_surface_key(surface.workspace_id)] = office_models.office_content_hash(surface)
            artifacts.append(
                RealmSyncArtifact(
                    kind=SyncFamily.OFFICE,
                    source=surface_path,
                    relative_path=f"store/office/{ws_token}/office.json",
                    destination=surface_path,
                    content=_office_bytes(surface),
                )
            )
        # ONE walk of ``scan.actors`` for both facts. The artifact list used to
        # come from a second ``actors_dir.glob("*.json")`` while the persona ids
        # came from the scan — two authorities over one publish, and the glob was
        # the one the refusal gate above cannot speak for. Whatever the gate let
        # through, the gate SAW: a file it never decoded into a row is a file
        # this publish has no reading of, and shipping it verbatim would put a
        # row on every peer's canvas that no local reader ever admitted existed.
        for actor in scan.actors:
            if not shared_actor(actor, visibility):
                continue
            hashes[_actor_key(surface.workspace_id, actor.actor_key)] = office_models.office_content_hash(actor)
            actor_path = office_actor_path(workspace_token, actor.actor_key)
            artifacts.append(
                RealmSyncArtifact(
                    kind=SyncFamily.OFFICE_ACTOR,
                    source=actor_path,
                    relative_path=f"store/office/{ws_token}/actors/{actor_path.name}",
                    destination=actor_path,
                    content=_office_bytes(actor),
                )
            )
            if actor.persona_id and actor.persona_id not in persona_ids:
                persona_ids.append(actor.persona_id)
            # The instance the desk is bound to, off THIS row, in THIS walk. The
            # actor key IS the canonical instance id for instance-bound actors
            # (``_canonical_actor_key``), but the payload's own field is read
            # rather than the filename-shaped key, because payload is truth and
            # the key is routing (office plan §4.3).
            if actor.persona_instance_id and actor.persona_instance_id not in instance_ids:
                instance_ids.append(actor.persona_instance_id)
    return OfficePublishScan(
        artifacts=artifacts,
        persona_ids=persona_ids,
        refused=refused,
        instance_ids=instance_ids,
        hashes=hashes,
    )


#: The level and map scans are one class (``document_family.DocumentPublishScan``):
#: the artifacts, the content hashes the publish records as its new baseline,
#: and the documents that would not travel — three facts from one walk, so the
#: published bytes and the recorded baseline cannot disagree.
LevelPublishScan = DocumentPublishScan
MapPublishScan = DocumentPublishScan


def _level_publish_scan(workspaces: list[Workspace]) -> LevelPublishScan:
    """The workspace LEVEL family: one document per workspace in this realm.

    **Scoped by TOKEN, not by an id inside the file.** hermes does not parse this
    document (``level_sync``'s module docstring says why), so the workspace it
    belongs to is named by the FILENAME. The realm filter therefore tokenizes the
    workspace ids it already holds and matches those — the token is a pure
    function of the id, so this is exact in the direction that matters: a level
    is published only if a workspace of this realm tokenizes to its name.

    **A level that will not read publishes NOTHING and is refused typed**, the
    office scan's rule for the office scan's reason. Publish copies the file
    verbatim, so an undecodable document would travel; every peer's
    :func:`apply_level_pull` then refuses it on arrival, and the operator who
    could actually fix it — the one whose disk holds the broken file — is the one
    person the silence would keep it from.
    """

    from agent_runtime.realm_families import LEVEL_FAMILY

    return document_publish_scan(LEVEL_FAMILY, {roots.safe_path_token(ws.id) for ws in workspaces})


def _maps_named(workspaces: list[Workspace]) -> set[str]:
    """The tokens of the maps the levels of *workspaces* say they were made from (their ``map``)."""

    from agent_runtime.realm_families import LEVEL_FAMILY
    from agent_runtime.realm_kit import DocumentStore, validate_document

    levels, named = DocumentStore(LEVEL_FAMILY), set()
    for workspace in workspaces:
        raw = levels.read(roots.safe_path_token(workspace.id))
        try:
            found = validate_document(LEVEL_FAMILY, raw).get("map") if raw is not None else None
        except LEVEL_FAMILY.error:
            continue  # the level scan names it
        if isinstance(found, str) and found.strip():
            named.add(roots.safe_path_token(found))
    return named


def _map_publish_scan(workspaces: list[Workspace]) -> MapPublishScan:
    """The saved maps this realm's workspaces use, and no other (owner ruling 2026-12-25: "a realm sends only the maps
    its workspaces use, every map a level names included"). A level is a whole copy of its map and names it by id in
    ``map``, so a member who gets the level also gets the map to use elsewhere. Another realm's maps and the ones nobody
    placed stay here.

    A map that will not read publishes nothing and is refused typed, the level scan's rule."""

    from agent_runtime.realm_families import MAP_FAMILY

    return document_publish_scan(MAP_FAMILY, _maps_named(workspaces))


def _lens_recipe_publish_scan(workspaces: list[Workspace]) -> DocumentPublishScan:
    """SHARED LENS RECIPES: the shelf documents of this realm's workspaces only — the level scan's
    scope rule, by the token's workspace part (``lens.recipe_shelf.lens_recipe_publish_scan``)."""

    from agent_runtime.lens import lens_recipe_publish_scan

    return lens_recipe_publish_scan(ws.id for ws in workspaces)


def _prefab_publish_scan(realm_id: str) -> DocumentPublishScan:
    """The prefabs somebody shared to this realm. Everyone's own shelf is private (owner ruling 2026-12-25, which
    replaces that of 2026-10-10, D2.12)."""

    from agent_runtime.office import shared_prefab_publish_scan

    return shared_prefab_publish_scan(realm_id)
