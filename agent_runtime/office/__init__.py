"""Where each agent sits on the office floor and its surfaces, workspace levels and maps, and the prefabs you save.

The door of the fork feature ``office``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``models``: the store's value types and caps: the actor-scan result, the typed per-actor outcome, the conflict scan.
- ``normalize``: write-time normalization of office payloads: actor refs, folders, display names, item positions.
- ``noop``: the office no-op rule: a content-equal write writes nothing.
- ``locations``: where the office keeps its files under the store root (surfaces, actors, archive, conflicts) and the
  prefab shelf's sync baseline and conflict copies under realm sync's tree.
- ``defaults``: pure helpers for the Mission Office domain: the default surface factory, the content hash, constants.
- ``layout_policy``: where a placement goes when nobody pointed at the floor.
- ``files``: the one place a surface, a live actor or an archived actor is written to disk, and ``read_actor_dir``.
- ``changes``: who hears that a workspace's office moved: the listener list every office write calls.
- ``guards``: the tombstone (archived-actor) fence for a local write.
- ``surface_writes``: surface writes: ensure (create-if-missing), the lock-held creation half, the surface update.
- ``conflicts``: sync conflicts on office actors: scan the sidecars, resolve one, and the write-path guard.
- ``actor_writes``: the actor write lane: upsert (``ActorUpsert``), remove (archive-never-delete), and restore.
- ``adoption``: realm-sync adoption: take a peer's surface and a peer's actor, the tombstone fence excepted.
- ``archive``: archival: orphaned surfaces, the actors of a retired instance, the one lock-held actor archive.
- ``store``: ``OfficeStore``, the single write chokepoint for the Mission Office domain.
- ``prefabs``: user prefabs: a profile's shelf of saved group fragments, stored verbatim.
- ``projection``: the office surface's one projection (``project_office``): the actor bound and its accounting, the
  wire body, and what the CLI re-keys.

Entry points (what calls in): ``OfficeStore`` (the single write chokepoint for
the Mission Office domain: every office verb, the office RPC lane, realm sync
and the snapshot builder), ``read_actor_dir`` / ``ActorScan`` (the actor
directory read ``office_sync`` takes), and the typed outcome
``OfficeActorOutcome`` (``models``, not on the door), the reference for typed store outcomes (rule 14).

The store is COMPOSED: ``store`` holds the reads, the event append and the
class, and each lane module holds one verb family as functions over the store,
bound onto the class as methods (``OfficeStore.upsert_actor is
actor_writes.upsert_actor``), so every caller, and every test patching a class
attribute, sees the class it always saw. The invariants the store upholds are
``store``'s module docstring.

Modules, lowest layer first (no module imports one above it — W0-G6):

==============  ======  ========================================================
module          layer   owns
==============  ======  ========================================================
locations       models  the office's file locations under the store root
defaults        models  the default surface factory, the semantic content hash, the vocabulary constants
models          models  scans, typed outcomes, the position-policy hook, caps
normalize       policy  write-time payload normalization, display-name checks
noop            policy  the content-equal no-op rule, ``WriteOutcome``
layout_policy   policy  where a placement goes when nobody pointed at the floor
files           stores  THE file writes (surface, live actor, archived actor)
changes         stores  the office change listeners (``notify_office_change``)
guards          stores  the tombstone fence
surface_writes  stores  ensure / update a surface
conflicts       stores  scan and resolve sync conflicts; the conflict guard
actor_writes    stores  ``ActorUpsert``; upsert / remove / restore an actor
adoption        stores  adopt a peer's surface or actor (realm sync)
archive         stores  orphaned surfaces, a retired instance's actors
store           stores  ``OfficeStore``: reads, events, lane bindings
prefabs         stores  a profile's shelf of saved group fragments
projection      stores  the surface's one projection: bound, accounting, wire body
==============  ======  ========================================================

Shared owners this feature spends: ``agent_runtime.store.store_events`` (the event
append), ``agent_runtime.store.conflicts`` (sidecars, the revision check),
``agent_runtime.vocabulary.serde.read_json``.

Stores written: ``office_dir(workspace)`` (``locations``) (the surface file, one JSON file
per actor, ``archive/`` and the conflict sidecars), the event log, and the profile's prefab shelf.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and the realm sync
imports this door, so eager submodule imports would close an import cycle, and most importers need one module.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "actor_file_token": "agent_runtime.office.defaults",
    "ActorKindInvalid": "agent_runtime.office.models",
    "ActorKindMismatch": "agent_runtime.office.models",
    "ActorScan": "agent_runtime.office.models",
    "add_office_change_listener": "agent_runtime.office.changes",
    "apply_prefab_pull": "agent_runtime.office.prefabs",
    "ARCHIVED_ACTOR_FILES_RETAIN": "agent_runtime.office.models",
    "ARCHIVED_LEDGER_CAP": "agent_runtime.office.models",
    "classify_orphaned_office_workspace": "agent_runtime.office.defaults",
    "defaults": "agent_runtime.office.defaults",
    "folder_for_kind": "agent_runtime.office.layout_policy",
    "item_folder": "agent_runtime.office.layout_policy",
    "lane_offset_for_kind": "agent_runtime.office.layout_policy",
    "layout_policy": "agent_runtime.office.layout_policy",
    "MAX_OFFICE_ACTORS_PROJECTED": "agent_runtime.office.defaults",
    "MAX_UNREADABLE_ACTOR_FILE_NAMES": "agent_runtime.office.models",
    "next_free_slot": "agent_runtime.office.layout_policy",
    "occupied_positions": "agent_runtime.office.layout_policy",
    "office_actor_path": "agent_runtime.office.locations",
    "office_actor_wire_row": "agent_runtime.office.defaults",
    "office_actors_dir": "agent_runtime.office.locations",
    "office_archive_dir": "agent_runtime.office.locations",
    "OFFICE_ARCHIVE_DIRNAME": "agent_runtime.office.locations",
    "office_archived_actor_path": "agent_runtime.office.locations",
    "office_archived_surface_dir": "agent_runtime.office.locations",
    "ConflictReviewChanged": "agent_runtime.office.models",
    "office_conflict_path": "agent_runtime.office.locations",
    "office_conflicts_dir": "agent_runtime.office.locations",
    "office_actor_row": "agent_runtime.office.projection",
    "office_content_hash": "agent_runtime.office.defaults",
    "office_dir": "agent_runtime.office.locations",
    "office_item_wire_row": "agent_runtime.office.defaults",
    "office_realm_held_path": "agent_runtime.office.locations",
    "office_root": "agent_runtime.office.locations",
    "office_surface_archive_root": "agent_runtime.office.locations",
    "office_surface_path": "agent_runtime.office.locations",
    "OfficeProjection": "agent_runtime.office.projection",
    "OfficeStore": "agent_runtime.office.store",
    "ORPHANED_OFFICE_REASON_UNKNOWN": "agent_runtime.office.defaults",
    "ORPHANED_OFFICE_WORKSPACE_DELETED": "agent_runtime.office.defaults",
    "ORPHANED_OFFICE_WORKSPACE_NEVER_RECORDED": "agent_runtime.office.defaults",
    "prefab_document_hash": "agent_runtime.office.prefabs",
    "prefab_document_row": "agent_runtime.office.prefabs",
    "PREFAB_FAMILY": "agent_runtime.office.prefabs",
    "prefab_baseline_path": "agent_runtime.office.locations",
    "prefab_conflict_path": "agent_runtime.office.locations",
    "prefab_conflicts_root": "agent_runtime.office.locations",
    "prefab_path": "agent_runtime.office.locations",
    "prefab_shelves_root": "agent_runtime.office.locations",
    "prefab_token": "agent_runtime.office.prefabs",
    "PrefabDocumentError": "agent_runtime.office.prefabs",
    "PrefabLabelTaken": "agent_runtime.office.prefabs",
    "PREFABS_DIRNAME": "agent_runtime.office.locations",
    "prefabs_root": "agent_runtime.office.locations",
    "PrefabShaMismatch": "agent_runtime.office.prefabs",
    "PrefabStore": "agent_runtime.office.prefabs",
    "project_office": "agent_runtime.office.projection",
    "read_actor_dir": "agent_runtime.office.files",
    "read_prefab_baseline": "agent_runtime.office.prefabs",
    "remove_office_change_listener": "agent_runtime.office.changes",
    "REFUSAL_LABEL_TAKEN": "agent_runtime.office.prefabs",
    "slot_at": "agent_runtime.office.layout_policy",
    "unchanged": "agent_runtime.office.noop",
    "UnreadableActorFiles": "agent_runtime.office.models",
    "update_prefab_baseline_after_publish": "agent_runtime.office.prefabs",
    "validate_prefab_document": "agent_runtime.office.prefabs",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
