"""The pieces realm sync is built from: the git it runs (the git program or the phone's pure-Python git), the
synced-family table, the whole-document store, the review stamps, the revoked mark and the realm membership
credential with its backend asks.

The door of the fork feature ``realm-kit``, ordered below ``realms``: the nouns other features read, never a sync
verb. Upstream code, the serve's RPC methods and every other fork feature, realms included, import only the names in
``__all__``; the modules here import one another, never this door, and import no realms module. Its modules, lowest
first:

- ``locations``: where realm sync's tree sits under the store root, the folder every family's baselines go under.
- ``realm_locations``: where realm sync keeps its files under that root: each family's baselines and conflict
  sidecars, the sync and publishing clones, the level and map stores, the re-key journal, the adoption binding and
  the parked agents.
- ``sync_admission``: what may travel through a realm: the one per-entity admission guard every pull applier runs.
- ``realm_clone``: where a realm's synced clone is on this machine and its skills folder, as other features read it.
- ``sync_state``: the sync state a realm leaves here, as other features read it: the status sidecar and the board's
  last-synced baseline.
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
- ``realm_membership``: the backend-authoritative realm sync membership and credential intake: the credential, the
  membership provider and each backend ask (permission, grants, publish notice, host refusal).
- ``document_family``: the whole-document synced family (levels, maps): one class merging one stored document per
  entity three ways.
- ``merge_theirs``: a pure-Python three-way text merge where the remote side wins overlapping hunks, for the phone's
  git.
- ``path_diff``: one changed path's diff (``HEAD`` blob against the working file), shared by both git backends.
- ``review_pin``: the reviewed tips an operation pins and the fetch check both git backends make against them.
- ``git_program``: the git program under realm sync and the step words both backends share: the commit identity, the
  runner, clone, a failed step's refusal, the push argv and its rejection tells, the credential's config.
- ``git_port``: the named git steps realm sync asks for and their typed answers: the one contract both git backends
  meet.
- ``git_plumbing``: picks which git backend answers each call and holds the steps every verb shares on top of it:
  the merge of the remote, the clone's state, revert's reset and folder restore.
- ``guards``: install-local HMAC review stamps over realm state, so an operation refuses when what was reviewed
  changed.
- ``git_binary``: the git program's answers to the git port: runs each step's argv and parses git's text.
- ``git_redaction``: makes a git step's error text safe: scrubs config values, secrets and home paths.
- ``git_authorization``: decides who may sync or publish a realm, asked by every feature that writes realm-synced
  data.
- ``host_refusal``: reports a git call the host refused for authorization to the backend, once per verb.
- ``git_dulwich``: the pure-Python git's answers to the git port for a device with no git program, starting no
  process.
- ``git_dulwich_words``: the phone git's shared words: the ref prefixes, utf-8 bytes both ways, git's refusal for a
  failed step, the sync identity, a config read.
- ``git_dulwich_worktree``: the phone git's working-tree helpers: a hard reset, git's spelling of a status listing,
  and the path filter every step shares.
- ``git_dulwich_local``: the phone git's local steps: the repository, its remotes, branches and refs, the working
  tree, the index and the commit.
- ``git_dulwich_merge``: the phone git's merges and checkouts: a three-way merge favouring one side, and moving the
  working tree to a commit.
- ``git_dulwich_remote``: the phone git's network steps: the transport, brokered smart HTTP, fetch, clone, pull, merge
  from the remote and push.
- ``git_dulwich_history``: the phone git's history: git's default ``log`` walk over a subtree, lazily, and the newest
  version of one.

The surface is served lazily (PEP 562, ``lazy_door``), so reading one name loads only its module.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_authorize": "agent_runtime.realm_kit.git_authorization",
    "_credential_git_config": "agent_runtime.realm_kit.git_program",
    "_destination_for_sync_path": "agent_runtime.realm_kit.families",
    "_git_clone": "agent_runtime.realm_kit.git_program",
    "_git_state": "agent_runtime.realm_kit.git_plumbing",
    "_has_remote": "agent_runtime.realm_kit.git_plumbing",
    "_is_hard_excluded_path": "agent_runtime.realm_kit.families",
    "_kind_for_sync_path": "agent_runtime.realm_kit.families",
    "_looks_like_remote": "agent_runtime.realm_kit.git_program",
    "_merge_remote": "agent_runtime.realm_kit.git_plumbing",
    "_push_was_rejected": "agent_runtime.realm_kit.git_program",
    "_REALM_SYNC_GITATTRIBUTES": "agent_runtime.realm_kit.models",
    "_REALM_SYNC_GITATTRIBUTES_MARKER": "agent_runtime.realm_kit.models",
    "_redact_text": "agent_runtime.realm_kit.git_redaction",
    "_refresh_remote_tracking": "agent_runtime.realm_kit.git_plumbing",
    "_REPO_CONFIG": "agent_runtime.realm_kit.git_program",
    "_reset_clone_to_team_copy": "agent_runtime.realm_kit.git_plumbing",
    "_safe_display_path": "agent_runtime.realm_kit.models",
    "_sync_git_stdout": "agent_runtime.realm_kit.git_program",
    "_sync_state": "agent_runtime.realm_kit.git_plumbing",
    "apply_document_pull": "agent_runtime.realm_kit.document_family",
    "ask_backend_permission": "agent_runtime.realm_kit.realm_membership",
    "BACKEND_REFUSAL_REASONS": "agent_runtime.realm_kit.revocation",
    "BackendRealmMembershipProvider": "agent_runtime.realm_kit.realm_membership",
    "BASE_PROFILE_NAME": "agent_runtime.realm_kit.models",
    "BinarySyncGit": "agent_runtime.realm_kit.git_binary",
    "classify_destination": "agent_runtime.realm_kit.families",
    "clear_realm_revocation": "agent_runtime.realm_kit.revocation",
    "compare": "agent_runtime.realm_kit.guards",
    "content_hash": "agent_runtime.realm_kit.families",
    "CORE_CONTEXT_FILENAMES": "agent_runtime.realm_kit.families",
    "CREDENTIAL_ENV_VAR": "agent_runtime.realm_kit.realm_membership",
    "CREDENTIAL_SCHEMA_VERSION": "agent_runtime.realm_kit.realm_membership",
    "CredentialSubject": "agent_runtime.realm_kit.realm_membership",
    "digest": "agent_runtime.realm_kit.guards",
    "document_family": "agent_runtime.realm_kit.document_family",
    "document_hash": "agent_runtime.realm_kit.document_family",
    "document_publish_scan": "agent_runtime.realm_kit.document_family",
    "document_status_row": "agent_runtime.realm_kit.document_family",
    "DocumentError": "agent_runtime.realm_kit.document_family",
    "DocumentFamily": "agent_runtime.realm_kit.document_family",
    "DocumentPublishScan": "agent_runtime.realm_kit.document_family",
    "DocumentPullSummary": "agent_runtime.realm_kit.document_family",
    "DocumentShaMismatch": "agent_runtime.realm_kit.document_family",
    "DocumentStore": "agent_runtime.realm_kit.document_family",
    "DulwichSyncGit": "agent_runtime.realm_kit.git_dulwich",
    "entity_key": "agent_runtime.realm_kit.families",
    "families": "agent_runtime.realm_kit.families",
    "fetch_realm_grants": "agent_runtime.realm_kit.realm_membership",
    "FetchOutcome": "agent_runtime.realm_kit.git_port",
    "GENERIC_PULL": "agent_runtime.realm_kit.families",
    "git_binary": "agent_runtime.realm_kit.git_binary",
    "git_dulwich": "agent_runtime.realm_kit.git_dulwich",
    "git_plumbing": "agent_runtime.realm_kit.git_plumbing",
    "git_port": "agent_runtime.realm_kit.git_port",
    "git_program": "agent_runtime.realm_kit.git_program",
    "git_redaction": "agent_runtime.realm_kit.git_redaction",
    "guards": "agent_runtime.realm_kit.guards",
    "HARD_EXCLUDED_PATH_PARTS": "agent_runtime.realm_kit.models",
    "history_budget": "agent_runtime.realm_kit.git_port",
    "host_refusal": "agent_runtime.realm_kit.host_refusal",
    "host_refusal_reported": "agent_runtime.realm_kit.host_refusal",
    "host_refusal_status": "agent_runtime.realm_kit.host_refusal",
    "host_refused_auth": "agent_runtime.realm_kit.host_refusal",
    "HOST_STATE_REASONS": "agent_runtime.realm_kit.revocation",
    "is_realm_bookkeeping_path": "agent_runtime.realm_kit.families",
    "is_secretish_path": "agent_runtime.realm_kit.families",
    "KIND_PERSONA_PROMPT": "agent_runtime.realm_kit.families",
    "KIND_PROFILE_PORTRAIT": "agent_runtime.realm_kit.families",
    "load_realm_sync_credential": "agent_runtime.realm_kit.realm_membership",
    "mark_realm_revoked": "agent_runtime.realm_kit.revocation",
    "may_publish": "agent_runtime.realm_kit.git_authorization",
    "MEMBER_ACCESS_REASONS": "agent_runtime.realm_kit.revocation",
    "MembershipDecision": "agent_runtime.realm_kit.models",
    "MEMORY_DESTINATION": "agent_runtime.realm_kit.families",
    "models": "agent_runtime.realm_kit.models",
    "notify_realm_published": "agent_runtime.realm_kit.realm_membership",
    "pinned": "agent_runtime.realm_kit.guards",
    "PROFILE_FILES_ROOT": "agent_runtime.realm_kit.families",
    "published_relative_path": "agent_runtime.realm_kit.families",
    "PushOutcome": "agent_runtime.realm_kit.git_port",
    "read_document_baseline": "agent_runtime.realm_kit.document_family",
    "read_realm_revocation": "agent_runtime.realm_kit.revocation",
    "read_realm_shared_from": "agent_runtime.realm_kit.revocation",
    "read_remote_documents": "agent_runtime.realm_kit.document_family",
    "realm_agent_selection": "agent_runtime.realm_kit.agent_selection",
    "realm_held": "agent_runtime.realm_kit.realm_held",
    "REALM_MANIFEST_FILENAME": "agent_runtime.realm_kit.families",
    "realm_membership": "agent_runtime.realm_kit.realm_membership",
    "realm_revocation_path": "agent_runtime.realm_kit.revocation",
    "realm_shared_from_path": "agent_runtime.realm_kit.revocation",
    "REALM_SYNC_DIRNAME": "agent_runtime.realm_kit.locations",
    "realm_sync_root": "agent_runtime.realm_kit.locations",
    "RealmMembershipProvider": "agent_runtime.realm_kit.models",
    "RealmRevokedReason": "agent_runtime.realm_kit.revocation",
    "RealmSyncArtifact": "agent_runtime.realm_kit.models",
    "RealmSyncCredential": "agent_runtime.realm_kit.realm_membership",
    "RealmSyncError": "agent_runtime.realm_kit.models",
    "REFUSAL_MISSING_VERSION": "agent_runtime.realm_kit.document_family",
    "REFUSAL_NOT_AN_OBJECT": "agent_runtime.realm_kit.document_family",
    "REFUSAL_TOO_LARGE": "agent_runtime.realm_kit.document_family",
    "REFUSAL_UNREADABLE_DOCUMENT": "agent_runtime.realm_kit.document_family",
    "refuse_if_revoked": "agent_runtime.realm_kit.revocation",
    "remaining_history_time": "agent_runtime.realm_kit.git_port",
    "report_host_refusal": "agent_runtime.realm_kit.host_refusal",
    "RepoState": "agent_runtime.realm_kit.git_port",
    "restore_folder_from_commit": "agent_runtime.realm_kit.git_plumbing",
    "revocation": "agent_runtime.realm_kit.revocation",
    "run_sync_git": "agent_runtime.realm_kit.git_program",
    "scrub_config_values": "agent_runtime.realm_kit.git_redaction",
    "seal": "agent_runtime.realm_kit.guards",
    "SECRET_PATH_MARKERS": "agent_runtime.realm_kit.models",
    "select_membership_provider": "agent_runtime.realm_kit.realm_membership",
    "split_entity_key": "agent_runtime.realm_kit.families",
    "state_path": "agent_runtime.realm_kit.guards",
    "stored_sha256": "agent_runtime.realm_kit.document_family",
    "sync_git": "agent_runtime.realm_kit.git_plumbing",
    "sync_git_backend": "agent_runtime.realm_kit.git_plumbing",
    "SYNC_IDENTITY": "agent_runtime.realm_kit.git_program",
    "SYNC_PATH_FAMILIES": "agent_runtime.realm_kit.families",
    "SyncFamily": "agent_runtime.realm_kit.families",
    "SyncGit": "agent_runtime.realm_kit.git_port",
    "SyncGitBackend": "agent_runtime.realm_kit.git_plumbing",
    "SyncPathFamily": "agent_runtime.realm_kit.families",
    "tips": "agent_runtime.realm_kit.guards",
    "tree_digest": "agent_runtime.realm_kit.guards",
    "update_document_baseline_after_publish": "agent_runtime.realm_kit.document_family",
    "validate_document": "agent_runtime.realm_kit.document_family",
    "verify_fetch": "agent_runtime.realm_kit.review_pin",
    "write_document_baseline": "agent_runtime.realm_kit.document_family",
    "write_realm_shared_from": "agent_runtime.realm_kit.revocation",
    "LEVELS_DIRNAME": "agent_runtime.realm_kit.realm_locations",
    "NONPORTABLE_HINT": "agent_runtime.realm_kit.sync_admission",
    "PARKED_DIRNAME": "agent_runtime.realm_kit.realm_locations",
    "REKEY_JOURNAL_DIRNAME": "agent_runtime.realm_kit.realm_locations",
    "Refusal": "agent_runtime.realm_kit.sync_admission",
    "board_baseline_path": "agent_runtime.realm_kit.realm_locations",
    "content_refusal": "agent_runtime.realm_kit.sync_admission",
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
    "_realm_subtree": "agent_runtime.realm_kit.realm_clone",
    "_review_checkout": "agent_runtime.realm_kit.realm_clone",
    "is_skill_folder_junk": "agent_runtime.realm_kit.realm_clone",
    "read_board_baseline": "agent_runtime.realm_kit.sync_state",
    "read_realm_sync_sidecar": "agent_runtime.realm_kit.sync_state",
    "read_rekey_journal": "agent_runtime.realm_kit.rekey_journal",
    "realm_has_clone": "agent_runtime.realm_kit.realm_clone",
    "realm_skills_dir": "agent_runtime.realm_kit.realm_clone",
    "realm_sync_sidecar_path": "agent_runtime.realm_kit.sync_state",
    "rekey_journal_path": "agent_runtime.realm_kit.rekey_journal",
    "rekeyed_from": "agent_runtime.realm_kit.rekey_journal",
    "sync_repo_path": "agent_runtime.realm_kit.realm_clone",
    "PERSONA_INSTANCE_ALLOWED_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
    "PERSONA_INSTANCE_DERIVED_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
    "PERSONA_INSTANCE_LOCAL_ONLY_KEYS": "agent_runtime.realm_kit.persona_instance_contract",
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
    "canonical_instance_body": "agent_runtime.realm_kit.persona_instance_contract",
    "cleared_travel_value": "agent_runtime.realm_kit.persona_instance_contract",
    "hash_spelled_body": "agent_runtime.realm_kit.persona_instance_contract",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
