"""The realm nouns realm sync is built from: the synced-family table, what may travel, where sync keeps its files,
the whole-document store, the revoked mark and the sync state a realm leaves here. The git steps are realm-git's and
the membership credential is realm-membership's.

The door of the fork feature ``realm-kit``, ordered below ``realms``: the nouns other features read, never a sync
verb. Upstream code, the serve's RPC methods and every other fork feature, realms included, import only the names in
``__all__``; the modules here import one another, never this door, and import no realms module. Its modules, lowest
first:

- ``locations``: where realm sync's tree sits under the store root, the folder every family's baselines go under.
- ``realm_locations``: where realm sync keeps its files under that root: each family's baselines and conflict
  sidecars, the sync and publishing clones, the level and map stores, the re-key journal, the adoption binding and
  the parked agents.
- ``sync_admission``: what may travel through a realm: the one per-entity admission guard every pull applier runs.
- ``sync_state``: the sync state a realm leaves here, as other features read it: the status sidecar.
- ``skill_change_record``: which changes of a realm's shared skills the person made here, and which agent made others.
- ``rekey_journal``: a realm re-key's journal as other features read it: its state and path, its body, and which
  realm a finished re-key made local.
- ``persona_instance_contract``: which persona-instance fields travel, are re-derived or stay local, the projection
  constants, the refusal codes and the typed pull accounting.
- ``agent_selection``: which agent definitions a realm publishes: its required and selected agents, published where
  the local catalog has them and missing where it does not.
- ``realm_held``: who archived each key of a resurrection-guard ledger, this machine or the realm.
- ``models``: realm sync's error type, the artifact record, the membership boundary, secret and state path sets and
  the LF pin.
- ``families``: the one synced-family vocabulary and the table mapping each path to its family, kind, destination and
  applier.
- ``revocation``: the revoked mark and the ``shared_from`` record a left realm's local copy keeps.
- ``realm_departures``: when a workspace left a server's realm, read from those records and the move's.
- ``document_family``: the whole-document synced family (levels, maps): one class merging one stored document per
  entity three ways.

The surface is served lazily (PEP 562, ``lazy_door``), so reading one name loads only its module.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_destination_for_sync_path": "agent_runtime.realm_kit.families",
    "_is_hard_excluded_path": "agent_runtime.realm_kit.families",
    "_kind_for_sync_path": "agent_runtime.realm_kit.families",
    "_REALM_SYNC_GITATTRIBUTES": "agent_runtime.realm_kit.models",
    "_REALM_SYNC_GITATTRIBUTES_MARKER": "agent_runtime.realm_kit.models",
    "_safe_display_path": "agent_runtime.realm_kit.models",
    "agent_wrote": "agent_runtime.realm_kit.skill_change_record",
    "copied_skills": "agent_runtime.realm_kit.skill_change_record",
    "forget_settled_marks": "agent_runtime.realm_kit.skill_change_record",
    "mark_agent_change": "agent_runtime.realm_kit.skill_change_record",
    "note_agent_wrote": "agent_runtime.realm_kit.skill_change_record",
    "note_person_adjusted": "agent_runtime.realm_kit.skill_change_record",
    "note_person_saved": "agent_runtime.realm_kit.skill_change_record",
    "note_skill_origin": "agent_runtime.realm_kit.skill_change_record",
    "own_skill_copies": "agent_runtime.realm_kit.skill_change_record",
    "person_saved": "agent_runtime.realm_kit.skill_change_record",
    "skill_place": "agent_runtime.realm_kit.skill_change_record",
    "apply_document_pull": "agent_runtime.realm_kit.document_family",
    "BACKEND_REFUSAL_REASONS": "agent_runtime.realm_kit.revocation",
    "REALM_REVOKED_CODE": "agent_runtime.realm_kit.revocation",
    "BASE_PROFILE_NAME": "agent_runtime.realm_kit.models",
    "classify_destination": "agent_runtime.realm_kit.families",
    "clear_realm_revocation": "agent_runtime.realm_kit.revocation",
    "content_hash": "agent_runtime.realm_kit.families",
    "CORE_CONTEXT_FILENAMES": "agent_runtime.realm_kit.families",
    "document_family": "agent_runtime.realm_kit.document_family",
    "document_hash": "agent_runtime.realm_kit.document_family",
    "document_publish_scan": "agent_runtime.realm_kit.document_family",
    "document_status_row": "agent_runtime.realm_kit.document_family",
    "DocumentError": "agent_runtime.realm_kit.document_family",
    "DocumentFamily": "agent_runtime.realm_kit.document_family",
    "DocumentPublishScan": "agent_runtime.realm_kit.document_family",
    "DocumentPullSummary": "agent_runtime.realm_kit.document_family",
    "projection_bytes": "agent_runtime.realm_kit.models",
    "read_projection": "agent_runtime.realm_kit.models",
    "DocumentShaMismatch": "agent_runtime.realm_kit.document_family",
    "DocumentStore": "agent_runtime.realm_kit.document_family",
    "entity_key": "agent_runtime.realm_kit.families",
    "families": "agent_runtime.realm_kit.families",
    "GENERIC_PULL": "agent_runtime.realm_kit.families",
    "HARD_EXCLUDED_PATH_PARTS": "agent_runtime.realm_kit.models",
    "HOST_STATE_REASONS": "agent_runtime.realm_kit.revocation",
    "is_realm_bookkeeping_path": "agent_runtime.realm_kit.families",
    "is_secret_file_name": "agent_runtime.realm_kit.families",
    "is_secretish_path": "agent_runtime.realm_kit.families",
    "KIND_PERSONA_PROMPT": "agent_runtime.realm_kit.families",
    "KIND_PROFILE_PORTRAIT": "agent_runtime.realm_kit.families",
    "mark_realm_revoked": "agent_runtime.realm_kit.revocation",
    "MEMBER_ACCESS_REASONS": "agent_runtime.realm_kit.revocation",
    "MembershipDecision": "agent_runtime.realm_kit.models",
    "MEMORY_DESTINATION": "agent_runtime.realm_kit.families",
    "models": "agent_runtime.realm_kit.models",
    "PROFILE_FILES_ROOT": "agent_runtime.realm_kit.families",
    "published_relative_path": "agent_runtime.realm_kit.families",
    "read_document_baseline": "agent_runtime.realm_kit.document_family",
    "departures": "agent_runtime.realm_kit.realm_departures",
    "read_realm_revocation": "agent_runtime.realm_kit.revocation",
    "read_realm_shared_from": "agent_runtime.realm_kit.revocation",
    "read_remote_documents": "agent_runtime.realm_kit.document_family",
    "realm_agent_selection": "agent_runtime.realm_kit.agent_selection",
    "realm_held": "agent_runtime.realm_kit.realm_held",
    "REALM_MANIFEST_FILENAME": "agent_runtime.realm_kit.families",
    "realm_revocation_path": "agent_runtime.realm_kit.revocation",
    "realm_shared_from_path": "agent_runtime.realm_kit.revocation",
    "REALM_SYNC_DIRNAME": "agent_runtime.realm_kit.locations",
    "realm_sync_root": "agent_runtime.realm_kit.locations",
    "RealmMembershipProvider": "agent_runtime.realm_kit.models",
    "RealmRevokedReason": "agent_runtime.realm_kit.revocation",
    "RealmSyncArtifact": "agent_runtime.realm_kit.models",
    "RealmSyncError": "agent_runtime.realm_kit.models",
    "REFUSAL_MISSING_VERSION": "agent_runtime.realm_kit.document_family",
    "REFUSAL_NOT_AN_OBJECT": "agent_runtime.realm_kit.document_family",
    "REFUSAL_TOO_LARGE": "agent_runtime.realm_kit.document_family",
    "REFUSAL_UNREADABLE_DOCUMENT": "agent_runtime.realm_kit.document_family",
    "refuse_if_revoked": "agent_runtime.realm_kit.revocation",
    "revocation": "agent_runtime.realm_kit.revocation",
    "SECRET_PATH_MARKERS": "agent_runtime.realm_kit.models",
    "split_entity_key": "agent_runtime.realm_kit.families",
    "stored_sha256": "agent_runtime.realm_kit.document_family",
    "SYNC_PATH_FAMILIES": "agent_runtime.realm_kit.families",
    "SyncFamily": "agent_runtime.realm_kit.families",
    "SyncPathFamily": "agent_runtime.realm_kit.families",
    "held_tokens": "agent_runtime.realm_kit.document_family",
    "update_document_baseline_after_publish": "agent_runtime.realm_kit.document_family",
    "validate_document": "agent_runtime.realm_kit.document_family",
    "write_document_baseline": "agent_runtime.realm_kit.document_family",
    "write_realm_shared_from": "agent_runtime.realm_kit.revocation",
    "LEVELS_DIRNAME": "agent_runtime.realm_kit.realm_locations",
    "NONPORTABLE_HINT": "agent_runtime.realm_kit.sync_admission",
    "PARKED_DIRNAME": "agent_runtime.realm_kit.realm_locations",
    "REKEY_JOURNAL_DIRNAME": "agent_runtime.realm_kit.realm_locations",
    "Refusal": "agent_runtime.realm_kit.sync_admission",
    "content_refusal": "agent_runtime.realm_kit.sync_admission",
    "file_contains": "agent_runtime.realm_kit.sync_admission",
    "file_contains_secret_assignment": "agent_runtime.realm_kit.sync_admission",
    "file_key_line": "agent_runtime.realm_kit.sync_admission",
    "key_line_of": "agent_runtime.realm_kit.sync_admission",
    "find_nonportable_values": "agent_runtime.realm_kit.sync_admission",
    "flow_graph_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "flow_graph_conflict_path": "agent_runtime.realm_kit.realm_locations",
    "level_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "level_conflict_path": "agent_runtime.realm_kit.realm_locations",
    "level_path": "agent_runtime.realm_kit.realm_locations",
    "levels_root": "agent_runtime.realm_kit.realm_locations",
    "map_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "map_conflict_path": "agent_runtime.realm_kit.realm_locations",
    "map_path": "agent_runtime.realm_kit.realm_locations",
    "maps_root": "agent_runtime.realm_kit.realm_locations",
    "office_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "parked_agents_dir": "agent_runtime.realm_kit.realm_locations",
    "path_refusal": "agent_runtime.realm_kit.sync_admission",
    "payload_refusal": "agent_runtime.realm_kit.sync_admission",
    "persona_config_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "persona_instance_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "persona_kept_here_path": "agent_runtime.realm_kit.realm_locations",
    "persona_instance_dropped_steering_path": "agent_runtime.realm_kit.realm_locations",
    "profile_artifact_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "realm_binding_path": "agent_runtime.realm_kit.realm_locations",
    "realm_publishing_clone_dir": "agent_runtime.realm_kit.realm_locations",
    "realm_sync_clone_dir": "agent_runtime.realm_kit.realm_locations",
    "record_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "record_conflict_path": "agent_runtime.realm_kit.realm_locations",
    "record_conflicts_root": "agent_runtime.realm_kit.realm_locations",
    "refuse_entity": "agent_runtime.realm_kit.sync_admission",
    "refuse_package": "agent_runtime.realm_kit.sync_admission",
    "RekeyState": "agent_runtime.realm_kit.rekey_journal",
    "read_realm_sync_sidecar": "agent_runtime.realm_kit.sync_state",
    "read_rekey_journal": "agent_runtime.realm_kit.rekey_journal",
    "realm_sync_sidecar_path": "agent_runtime.realm_kit.sync_state",
    "rekey_journal_path": "agent_runtime.realm_kit.rekey_journal",
    "rekeyed_from": "agent_runtime.realm_kit.rekey_journal",
    "PERSONA_INSTANCE_ALLOWED_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
    "PERSONA_INSTANCE_DERIVED_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
    "PERSONA_INSTANCE_LOCAL_ONLY_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
    "PERSONA_INSTANCE_MODEL_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
    "PERSONA_INSTANCE_NEVER_TRAVELS_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
    "PERSONA_INSTANCE_TRAVEL_FIELDS": "agent_runtime.realm_kit.persona_instance_contract",
    "PROJECTION_KIND": "agent_runtime.realm_kit.persona_instance_contract",
    "PROJECTION_RELATIVE_PATH": "agent_runtime.realm_kit.persona_instance_contract",
    "PROJECTION_SCHEMA_VERSION": "agent_runtime.realm_kit.persona_instance_contract",
    "PersonaInstancePullSummary": "agent_runtime.realm_kit.persona_instance_contract",
    "REFUSAL_CANONICAL_CHANNEL": "agent_runtime.realm_kit.persona_instance_contract",
    "REFUSAL_INCOMPLETE": "agent_runtime.realm_kit.persona_instance_contract",
    "REFUSAL_INVALID_INSTANCE_ID": "agent_runtime.realm_kit.persona_instance_contract",
    "REFUSAL_STEERING_SHAPE": "agent_runtime.realm_kit.persona_instance_contract",
    "REFUSAL_UNEXPECTED_KEY": "agent_runtime.realm_kit.persona_instance_contract",
    "cleared_travel_value": "agent_runtime.realm_kit.persona_instance_contract",
    "hash_spelled_body": "agent_runtime.realm_kit.persona_instance_contract",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
