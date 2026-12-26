"""The baseline a publish of these workspaces leaves, for tests that need a realm in step without a real publish."""

from __future__ import annotations


def published_office_baseline(realm_id: str, workspace_ids: list[str]) -> None:
    from agent_runtime.agents import scan_instance_visibility
    from agent_runtime.office import OfficeStore, office_content_hash
    from agent_runtime.realm_families import (
        OfficeBaselineSummary, _actor_key, _surface_key, record_office_hashes, shared_actor, shared_surface)

    store, visibility, hashes = OfficeStore(), scan_instance_visibility(), {}
    for ws in workspace_ids:
        hashes[_surface_key(ws)] = office_content_hash(shared_surface(store.get_surface(ws), visibility))
        for actor in store.scan_actors(ws).actors:
            if shared_actor(actor, visibility):
                hashes[_actor_key(ws, actor.actor_key)] = office_content_hash(actor)
    record_office_hashes(realm_id, hashes, OfficeBaselineSummary(recorded=workspace_ids, refused=[]), visibility)
