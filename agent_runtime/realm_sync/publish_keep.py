"""Which office documents a publish writes from the store, and which keep the team copy's bytes.

A publish used to export every office document byte for byte, so it shipped what the member never
changed, and shipped over what the member had not yet chosen:

* **A document the member did not change keeps the team's bytes** (RT-REALM-PUBLISH-RESTAMPS-UNCHANGED-FILES,
  review w1118a.36 D3). A pull's adopters, and revert, stamp ``updated_by`` on what they write, and the content
  compare ignores the stamp while the byte export did not: every publish after a pull rewrote "who last edited"
  on each document a teammate had touched. "Did the member change this document" has ONE owner, the status's
  per-family content compare against the baseline (``drift.office_store_drift_items``): a document it does not name, which the team copy holds, is written as the
  team copy holds it.
* **A HELD document keeps the team's copy** (RT-REALM-LOCAL-EDIT-OUTLIVES-A-TEAMMATES-DELETE, review w1118a.36
  D1). A pull that meets an unpublished local edit of a desk the team changed or deleted holds it — a
  conflict sidecar, the member's to resolve (``office_store.conflicts``). Publishing the local
  copy over the hold re-added a desk a teammate deleted before the member chose anything. Until they do, the
  publish carries the team's copy of it (the team's bytes, or its absence), and the baseline keeps the entry it
  had (``baseline_holds.held_baseline_entries``), so the next pull still sees the two-sided change.
* **What a pull did not bring here stays the realm's** (:func:`keep_what_did_not_come_here`): a record refused because
  it is not this realm's on this computer (``realm_families.belongs``) is no delete of this person's.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import Realm, Workspace, yaml_io
from agent_runtime.realm_kit import SyncFamily
from agent_runtime.realm_kit import RealmSyncArtifact, _kind_for_sync_path, projection_bytes

__layer__ = "stores"
__all__ = ["as_a_publish_writes_it", "held_document_paths", "keep_team_copies", "keep_what_did_not_come_here"]

#: The published families whose documents the content compare decides, and where each holds its rows.
_HOLDING_FAMILIES = (("office", "actors", SyncFamily.OFFICE_ACTOR),)


def held_document_paths() -> frozenset[str]:
    """Subtree-relative paths (``store/office/<ws>/actors/<file>``) of
    every desk a pull HELD here: an unresolved conflict sidecar sits beside it, under the same file
    name (``office.office_conflict_path``)."""

    held: set[str] = set()
    for family, rows, _kind in _HOLDING_FAMILIES:
        root = roots.store_root() / family
        if not root.is_dir():
            continue
        for sidecar in root.glob("*/conflicts/*.json"):
            if not sidecar.name.endswith(".resolved.json"):
                held.add(f"store/{family}/{sidecar.parent.parent.name}/{rows}/{sidecar.name}")
    return frozenset(held)


def _drift_key(artifact: RealmSyncArtifact) -> tuple[str, str, str] | None:
    """The status's row key for an office document, read from the store file it publishes."""

    from agent_runtime.realm_sync.drift_items import DRIFT_KEY_OFFICE_SURFACE

    try:
        data = json.loads(artifact.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    kind = str(artifact.kind)
    if kind == str(SyncFamily.OFFICE):
        parts = (SyncFamily.OFFICE_SURFACE, data.get("workspace_id"), DRIFT_KEY_OFFICE_SURFACE)
    elif kind == str(SyncFamily.OFFICE_ACTOR):
        parts = (SyncFamily.OFFICE_ACTOR, data.get("workspace_id"), data.get("actor_key"))
    else:
        return None
    if not all(isinstance(part, str) and part for part in parts[1:]):
        return None
    return str(parts[0]), str(parts[1]), str(parts[2])


def keep_team_copies(
    realm_id: str, workspaces: list[Workspace], subtree: Path, artifacts: list[RealmSyncArtifact], *, visibility
) -> list[RealmSyncArtifact]:
    """``artifacts`` as the publish writes them: a held desk as the team copy has it, and an
    office document the content compare does not name as changed with the team copy's bytes."""

    from agent_runtime.realm_sync.drift import office_store_drift_items

    held = held_document_paths()
    drifted = {
        (str(item.family), item.container, item.item_key)
        for item in office_store_drift_items(realm_id, workspaces, visibility=visibility)
    }
    compared = {str(SyncFamily.OFFICE), str(SyncFamily.OFFICE_ACTOR)}
    kept: list[RealmSyncArtifact] = []
    seen: set[str] = set()
    for artifact in artifacts:
        rel = artifact.relative_path.replace("\\", "/")
        seen.add(rel)
        team = subtree / rel
        if rel in held:
            # MUTATION: append ``artifact`` here and
            # test_a_held_desk_is_not_published_until_the_member_chooses reddens at the team's tree.
            if team.is_file():
                kept.append(replace(artifact, content=team.read_bytes()))
            continue
        if str(artifact.kind) in compared and team.is_file():
            key = _drift_key(artifact)
            # MUTATION: drop the ``not in drifted`` test (always the team's bytes) and
            # test_a_publish_carries_the_members_own_edit reddens; drop this branch and
            # test_a_publish_after_a_pull_leaves_the_teammates_documents_as_they_were reddens.
            if key is not None and key not in drifted:
                kept.append(replace(artifact, content=team.read_bytes()))
                continue
        kept.append(artifact)
    for rel in sorted(held - seen):
        team = subtree / rel
        if not team.is_file():
            continue
        kind = next(kind for family, _rows, kind in _HOLDING_FAMILIES if rel.startswith(f"store/{family}/"))
        kept.append(
            RealmSyncArtifact(
                kind=kind,
                source=team,
                relative_path=rel,
                destination=roots.store_root().joinpath(*rel.split("/")[1:]),
                content=team.read_bytes(),
            )
        )
    return _filter_kept_office(kept, visibility)


def _filter_kept_office(artifacts: list[RealmSyncArtifact], visibility) -> list[RealmSyncArtifact]:
    """A team copy can carry a now-private tombstone, or reintroduce a held desk."""
    from agent_runtime.realm_families import shared_actor, shared_surface
    from agent_runtime.realm_sync.publish_scans import _office_bytes
    from agent_runtime.vocabulary import OfficeActor, OfficeSurface, from_jsonable

    result = []
    for artifact in artifacts:
        if artifact.kind == SyncFamily.OFFICE_ACTOR:
            actor = from_jsonable(OfficeActor, json.loads(artifact.read_bytes()))
            if not shared_actor(actor, visibility):
                continue
        elif artifact.kind == SyncFamily.OFFICE:
            surface = from_jsonable(OfficeSurface, json.loads(artifact.read_bytes()))
            shared = shared_surface(surface, visibility)
            if shared != surface:
                artifact = replace(artifact, content=_office_bytes(shared))
        result.append(artifact)
    return result


def as_a_publish_writes_it(realm: Realm, workspaces: list[Workspace], subtree: Path, resolved: Any) -> tuple[Any, list[RealmSyncArtifact]]:
    """``resolved`` less the files that wait for the person, which is what the baselines record, and the artifacts as they
    are written: what was not changed here, what a pull held and what did not come here stand as the team has them."""

    from agent_runtime.realm_sync.held_documents import keep_held_documents, keep_held_profile_files
    from agent_runtime.realm_sync.record_merge import keep_team_fields

    resolved, held_files = keep_held_profile_files(realm.id, subtree, resolved)
    written = [*keep_held_documents(realm.id, subtree, resolved), *held_files]
    written = keep_team_copies(realm.id, workspaces, subtree, written, visibility=resolved.visibility)
    return resolved, keep_what_did_not_come_here(realm, subtree, keep_team_fields(realm.id, written))


def _json_or_empty(path: Path) -> dict:
    try:
        value = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def keep_what_did_not_come_here(realm: Realm, subtree: Path, artifacts: list[RealmSyncArtifact]) -> list[RealmSyncArtifact]:
    """``artifacts`` and what the team's copy holds that no pull took here, as the team has it: the workspaces and
    records that are not the realm's on this computer with everything filed under them, and the desks, agents and
    drawings of its own workspaces that were refused. One this computer had and took away is on a ledger or in a
    baseline, and leaves."""

    from agent_runtime.realm_families import RealmsOwn

    own, store, left = RealmsOwn(realm.id), subtree / "store", set(realm.deleted_workspace_ids or ())
    outside = {path.stem for path in (store / "workspaces").glob("*.json")
               if (key := _json_or_empty(path).get("id")) not in own.workspaces and key not in left}
    files = [path for path in (store / "realms").glob("*.json") if path.stem != roots.safe_path_token(realm.id)]
    for family in ("workspaces", "office", "levels", "workspace_slots", "lens_recipes"):
        for token in outside:
            place = store / family / token
            files += [path for path in place.rglob("*") if path.is_file()] if place.is_dir() else []
            files += [path] if (path := store / family / f"{token}.json").is_file() else []
    desks, archived = _desks_not_taken(realm.id, own.workspaces, store)
    written = {artifact.relative_path.replace("\\", "/"): artifact for artifact in artifacts}
    for path in (*files, *desks):
        rel = path.relative_to(subtree).as_posix()
        written.setdefault(rel, RealmSyncArtifact(kind=_kind_for_sync_path(rel), source=path, relative_path=rel,
                                                  destination=path, content=path.read_bytes()))
    for rel, content in _rows_not_taken(realm.id, own, subtree, written, archived).items():
        path = subtree / rel
        written[rel] = replace(written[rel], content=content) if rel in written else RealmSyncArtifact(
            kind=_kind_for_sync_path(rel), source=path, relative_path=rel, destination=path, content=content)
    _list_what_the_team_lists(realm, store, own.workspaces | left, written)
    return list(written.values())


def _desks_not_taken(realm_id: str, workspaces, store: Path) -> tuple[list[Path], set[str]]:
    """The team's desks that never stood here, and the desks this computer took away itself."""

    from agent_runtime.office import OfficeStore, office_actor_path
    from agent_runtime.realm_families import _actor_key, read_office_baseline

    synced, office, found, archived = read_office_baseline(realm_id), OfficeStore(), [], set()
    for workspace_id in workspaces:
        mine = office.own_archived_actor_keys(workspace_id) if office.surface_exists(workspace_id) else set()
        archived |= mine
        for path in (store / "office" / roots.safe_path_token(workspace_id) / "actors").glob("*.json"):
            key = str(_json_or_empty(path).get("actor_key") or "")
            if _actor_key(workspace_id, key) not in synced and key not in mine and not office_actor_path(workspace_id, key).exists():
                found.append(path)
    return found, archived


def _rows_not_taken(realm_id: str, own, subtree: Path, written: dict[str, RealmSyncArtifact], archived: set[str]) -> dict[str, bytes]:
    """The three one-file families with the team's rows this computer never took, where there are any."""

    from agent_runtime.flow_charts import owner_instance_id_of
    from agent_runtime.realm_families import FLOW_GRAPH_PROJECTION_RELATIVE_PATH, PROJECTION_RELATIVE_PATH as DEFINITIONS
    from agent_runtime.realm_families import instance_baseline_key, read_persona_instance_baseline
    from agent_runtime.realm_kit import PROJECTION_RELATIVE_PATH as SEATS

    synced, kept_seats = read_persona_instance_baseline(realm_id), set()

    def definition(key: str) -> bool:
        return own.agent(key) is not None

    def seat(key: str) -> bool:
        kept = key not in archived and (instance_baseline_key(key) not in synced or own.seat(key) is not None)
        if kept:
            kept_seats.add(key)
        return kept

    found = {}
    for rel, name, stays in ((DEFINITIONS, "personas", definition), (SEATS, "instances", seat),
                             (FLOW_GRAPH_PROJECTION_RELATIVE_PATH, "graphs", lambda key: owner_instance_id_of(key) in kept_seats)):
        team, mine = _yaml_or_empty(subtree / rel), _yaml_of(written.get(rel))
        rows, ours = team.get(name), mine.get(name) or {}
        kept = {key: row for key, row in rows.items() if key not in ours and stays(key)} if isinstance(rows, dict) else {}
        if kept:
            # MUTATION: answer {} and test_a_placed_agent_is_one_of_the_realms finds the realm's rows gone.
            found[rel] = projection_bytes({**team, **mine, name: {**kept, **ours}})
    return found


def _yaml_or_empty(path: Path) -> dict:
    try:
        value = yaml_io.load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml_io.YAMLError):
        return {}
    return value if isinstance(value, dict) else {}


def _yaml_of(artifact: RealmSyncArtifact | None) -> dict:
    return yaml_io.load(artifact.read_bytes().decode("utf-8")) if artifact is not None else {}


def _list_what_the_team_lists(realm: Realm, store: Path, settled: set[str], written: dict[str, RealmSyncArtifact]) -> None:
    """The realm's record goes out listing the workspaces the team lists and this computer has no say in."""

    rel = f"store/realms/{roots.safe_path_token(realm.id)}.json"
    listed = _json_or_empty(store / "realms" / f"{roots.safe_path_token(realm.id)}.json").get("workspace_ids") or []
    if rel not in written or not (theirs := [key for key in listed if key not in settled]):
        return
    record = json.loads(written[rel].read_bytes())
    mine = record.get("workspace_ids") or []
    record["workspace_ids"] = [key for key in listed if key in theirs or key in mine] + [key for key in mine if key not in listed]
    written[rel] = replace(written[rel], content=json.dumps(record, indent=2, sort_keys=True, default=str).encode("utf-8"))
