"""Workspace template copy — the create-from-template content lane.

``harness workspace create --from-workspace <id>`` copies a source
workspace's authored STRUCTURE into a freshly created workspace:

- ``office``   — Mission Office folder taxonomy + active actor placements
- ``agents``   — one more instance of each agent placed there, and the roster (create time)
- ``settings`` — isolation / max lanes / default blueprint (create time)

Everything flows through the OfficeStore write chokepoint, so
every copied artifact emits its contract event and converges under realm
sync exactly like an operator write (Stage 12 — no silent store writes).
Goals, runs, chat history, and archives are deliberately NEVER copied: a
template is structure, not history. Copying across realms is legal because
office content is keyed only by workspace id.

Per-artifact failures degrade to typed warnings instead of aborting the
create: the workspace already exists at that point, and a half-copied
template with an honest warning beats a rolled-back create with a dead
workspace id in the event log.

An instance stands in one workspace. A desk place bound to one of the source's
instances copies for that instance's copy, or, when the agents were not copied,
leaves only its desks.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

__layer__ = "stores"

COPY_SCOPES = ("office", "agents", "settings")
# Scopes materialized AFTER the workspace exists (content stores). The
# ``agents`` / ``settings`` scopes are consumed by the create verb itself.
CONTENT_COPY_SCOPES = ("office",)


def normalize_copy_scopes(raw: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """Deduped, order-preserving scope list; empty/None means ALL scopes."""
    if not raw:
        return COPY_SCOPES
    scopes = tuple(dict.fromkeys(scope for scope in raw if scope in COPY_SCOPES))
    return scopes or COPY_SCOPES


def copy_workspace_content(
    source_workspace_id: str,
    dest_workspace_id: str,
    *,
    scopes: tuple[str, ...],
    seats: Mapping[str, Mapping[str, Any]] = MappingProxyType({}),
    updated_by: str = "operator",
) -> dict[str, Any]:
    """Copy office content between workspaces via the store chokepoints.

    Returns ``{"copied": {...counts...}, "warnings": [...]}``; callers attach
    both to the create envelope so the operator sees exactly what a template
    produced (and what it could not). ``seats``: the copies already placed in the
    destination, by the id of the source instance each copies.
    """
    copied = {"office_actors": 0, "office_folders": 0}
    warnings: list[dict[str, Any]] = []
    if "office" in scopes:
        _copy_office(source_workspace_id, dest_workspace_id, seats=seats, updated_by=updated_by, copied=copied, warnings=warnings)
    return {"copied": copied, "warnings": warnings}


def _copy_office(
    source_workspace_id: str,
    dest_workspace_id: str,
    *,
    seats: Mapping[str, Mapping[str, Any]],
    updated_by: str,
    copied: dict[str, int],
    warnings: list[dict[str, Any]],
) -> None:
    from agent_runtime.office import OfficeStore

    store = OfficeStore()
    if not store.surface_exists(source_workspace_id):
        return
    try:
        surface = store.get_surface(source_workspace_id)
    except Exception as exc:  # a broken source surface degrades to a warning
        warnings.append({"code": "office_surface_copy_failed", "message": str(exc)})
        return
    store.ensure_surface(dest_workspace_id, created_by=updated_by)
    if surface.folders:
        try:
            store.update_surface(dest_workspace_id, folders=list(surface.folders), updated_by=updated_by)
            copied["office_folders"] = len(surface.folders)
        except Exception as exc:
            warnings.append({"code": "office_folders_copy_failed", "message": str(exc)})
    # Instance-BOUND actors copy first; ``scan_actors`` sorts by actor_key,
    # which would otherwise put the bare class key first purely because
    # "dev" < "personainst_dev_…".
    #
    # AX5 remainder, BUILT: an actor whose source file will not decode is
    # skipped by ``read_actor_dir`` and simply does not copy, and this was the
    # one office fault in this module that produced no ``warnings`` row — every
    # other one (a broken surface, a folder write, a failed
    # upsert) degrades to a named row rather than failing the clone. The silence
    # was worse here than elsewhere: the operator's evidence of what a template
    # produced is the ``copied`` counts, and a short count with nothing beside it
    # reads as "the source had fewer desks", not "this machine could not open
    # two of its files". The COUNT is what the scan can honestly supply
    # (``read_actor_dir`` keeps a per-class tally, not a path list) and it is
    # enough to send an operator back to the SOURCE workspace, which is why the
    # row names that id rather than the one being created.
    scan = store.scan_actors(source_workspace_id)
    if scan.unreadable:
        warnings.append(
            {
                "code": "office_actors_unreadable",
                "workspace_id": source_workspace_id,
                "unreadable": scan.unreadable,
                "message": (
                    f"{scan.unreadable} office actor file(s) in source workspace "
                    f"'{source_workspace_id}' would not decode and were not copied"
                ),
            }
        )
    source_actors = sorted(scan.actors, key=lambda a: not a.persona_instance_id)
    for actor in source_actors:
        # MUTATION: keep the source's own instance here and test_copied_agents_are_new_instances finds it in two places.
        seat = seats.get(actor.persona_instance_id or "")
        items = [item for item in actor.items if seat or not actor.persona_instance_id or item.kind == "desk"]
        if not items:
            continue
        loose = bool(actor.persona_instance_id) and not seat  # its agent stays behind: only its desks come
        payload = {
            "persona_id": items[0].item_id if loose else actor.persona_id,
            "persona_instance_id": seat["persona_instance_id"] if seat else None,
            "actor_kind": "furniture" if loose else actor.actor_kind,
            "backing_profile": actor.backing_profile,
            "items": [
                {
                    "item_id": seat["persona_instance_id"] if seat and item.kind == "agent" else item.item_id,
                    "persona_id": item.persona_id,
                    "kind": item.kind,
                    "position": list(item.position),
                    "folder": item.folder,
                    "display_name": seat["display_name"] if seat and item.kind == "agent" else item.display_name,
                    "pet_slug": item.pet_slug,
                    "scale": item.scale,
                }
                for item in items
            ],
        }
        try:
            store.upsert_actor(dest_workspace_id, payload, updated_by=updated_by)
            copied["office_actors"] += 1
        except Exception as exc:
            warnings.append(
                {
                    "code": "office_actor_copy_failed",
                    "actor_key": actor.actor_key,
                    "message": str(exc),
                }
            )
