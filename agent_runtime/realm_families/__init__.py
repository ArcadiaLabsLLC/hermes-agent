"""How each synced family travels through a realm: each family's projection, pull and baseline.

The door of the fork feature ``realm-families``, ordered below ``realm-sync`` (the engine that runs each family's
applier) and ``realms``: upstream code, the serve's RPC methods and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door. Its modules and inner package:

- ``belongs``: what on this computer is a realm's, the one check every record a pull brings passes.
- ``baseline_holds``: the held rule of a sync baseline: a row a pull held keeps the baseline entry it had.
- ``kept_here``: what stays this computer's of an agent it shares with a realm, and what the realm has for it.
- ``office_sync``: the Mission Office family, a per-actor three-way baseline merge with loud conflicts.
- ``level_sync``: a workspace's level as a synced family.
- ``map_sync``: the map catalogue as a synced family.
- ``flow_graph_sync``: the operator's canvas as a synced projection.
- ``other_realms``: what a realm's copy may say of the publisher's other realms: nothing.
- ``persona_config_projection``: the portable persona-definition projection a publish ships.
- ``persona_config_local``: this machine's persona config reads (the raw ``config.yaml`` overrides, the resolved
  records).
- ``persona_config_pull``: the persona-definition pull, its adopt door and its never-synced baseline.
- ``profile_artifact_sync``: merge-on-pull for the per-profile file artifacts a persona carries.
- ``workspace_slots_sync``: the workspace slot document, merged key by key at three depths.
- ``persona_instance_sync/``: the portable persona-instance projection a realm carries, its pull and its sidecars
  (an inner package); its contract is realm-kit's.

The per-family code that registers into the engine's tables (the drift walks of six families, the record merge,
the publish keep rules, the persona artifacts) is realm-sync's: a new family touches both features.

The surface is served lazily (PEP 562, ``lazy_door``): nothing loads until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "RealmsOwn": "agent_runtime.realm_families.belongs",
    "LevelDocumentError": "agent_runtime.realm_families.level_sync",
    "LevelStore": "agent_runtime.realm_families.level_sync",
    "MapDocumentError": "agent_runtime.realm_families.map_sync",
    "MapNameTaken": "agent_runtime.realm_families.map_sync",
    "MapStore": "agent_runtime.realm_families.map_sync",
    "PROJECTION_RELATIVE_PATH": "agent_runtime.realm_families.persona_config_projection",
    "ProfileArtifactResolveError": "agent_runtime.realm_families.profile_artifact_sync",
    "REFUSAL_INVALID_REMOTE_DOCUMENT": "agent_runtime.realm_families.flow_graph_sync",
    "_read_remote_office": "agent_runtime.realm_families.office_sync",
    "adopt_persona_def": "agent_runtime.realm_families.persona_config_pull",
    "body_as_pulled": "agent_runtime.realm_families.persona_instance_sync.pull",
    "flow_graph_def_hash": "agent_runtime.realm_families.flow_graph_sync",
    "instance_baseline_key": "agent_runtime.realm_families.persona_instance_sync.sidecars",
    "files_as_the_realm_has_them": "agent_runtime.realm_families.kept_here",
    "names_here": "agent_runtime.realm_families.kept_here",
    "names_in_the_realm": "agent_runtime.realm_families.kept_here",
    "keep_other_realms_skills": "agent_runtime.realm_families.other_realms",
    "level_document_hash": "agent_runtime.realm_families.level_sync",
    "level_document_row": "agent_runtime.realm_families.level_sync",
    "local_persona_bodies": "agent_runtime.realm_families.persona_config_projection",
    "map_document_row": "agent_runtime.realm_families.map_sync",
    "persona_def_admission_refusal": "agent_runtime.realm_families.persona_config_pull",
    "persona_def_hash": "agent_runtime.realm_families.persona_config_projection",
    "persona_instance_def_hash": "agent_runtime.realm_families.persona_instance_sync",
    "project_flow_graph": "agent_runtime.realm_families.flow_graph_sync",
    "project_persona_instance": "agent_runtime.realm_families.persona_instance_sync.projection",
    "read_dropped_steering_ledger": "agent_runtime.realm_families.persona_instance_sync",
    "read_flow_graph_baseline": "agent_runtime.realm_families.flow_graph_sync",
    "read_level_baseline": "agent_runtime.realm_families.level_sync",
    "read_office_baseline": "agent_runtime.realm_families.office_sync",
    "read_persona_config_baseline": "agent_runtime.realm_families.persona_config_pull",
    "read_persona_instance_baseline": "agent_runtime.realm_families.persona_instance_sync",
    "read_remote_flow_graphs": "agent_runtime.realm_families.flow_graph_sync",
    "read_remote_levels": "agent_runtime.realm_families.level_sync",
    "read_remote_persona_defs": "agent_runtime.realm_families.persona_config_pull",
    "read_remote_persona_instances": "agent_runtime.realm_families.persona_instance_sync",
    "refuse_persona_instance": "agent_runtime.realm_families.persona_instance_sync",
    "settle_reverted_instance": "agent_runtime.realm_families.persona_instance_sync.pull",
    "apply_replicated_steering": "agent_runtime.realm_families.persona_instance_sync.replicate",
    "park_replica": "agent_runtime.realm_families.persona_instance_sync.replicate",
    "replicate_instance": "agent_runtime.realm_families.persona_instance_sync.replicate",
    "retire_replica": "agent_runtime.realm_families.persona_instance_sync.replicate",
    "unpark_replica": "agent_runtime.realm_families.persona_instance_sync.replicate",
    "write_flow_graph_baseline": "agent_runtime.realm_families.flow_graph_sync",
    "write_level_baseline": "agent_runtime.realm_families.level_sync",
    "write_office_baseline": "agent_runtime.realm_families.office_sync",
    "write_persona_config_baseline": "agent_runtime.realm_families.persona_config_pull",
    "write_persona_instance_baseline": "agent_runtime.realm_families.persona_instance_sync",
    "FLOW_GRAPH_PROJECTION_RELATIVE_PATH": "agent_runtime.realm_families.flow_graph_sync",
    "LEVEL_FAMILY": "agent_runtime.realm_families.level_sync",
    "MAP_FAMILY": "agent_runtime.realm_families.map_sync",
    "OfficeBaselineSummary": "agent_runtime.realm_families.office_sync",
    "OfficeSyncRefusal": "agent_runtime.realm_families.office_sync",
    "PUBLISHED_ROOT": "agent_runtime.realm_families.workspace_slots_sync",
    "_actor_key": "agent_runtime.realm_families.office_sync",
    "_surface_key": "agent_runtime.realm_families.office_sync",
    "apply_flow_graph_pull": "agent_runtime.realm_families.flow_graph_sync",
    "apply_level_pull": "agent_runtime.realm_families.level_sync",
    "apply_map_pull": "agent_runtime.realm_families.map_sync",
    "apply_office_pull": "agent_runtime.realm_families.office_sync",
    "apply_persona_config_pull": "agent_runtime.realm_families.persona_config_pull",
    "apply_persona_instance_pull": "agent_runtime.realm_families.persona_instance_sync",
    "apply_profile_artifact_pull": "agent_runtime.realm_families.profile_artifact_sync",
    "apply_workspace_slots_pull": "agent_runtime.realm_families.workspace_slots_sync",
    "flow_graph_baseline_key": "agent_runtime.realm_families.flow_graph_sync",
    "graph_id_for_owner": "agent_runtime.realm_families.flow_graph_sync",
    "level_baseline_key": "agent_runtime.realm_families.level_sync",
    "load_raw_config": "agent_runtime.realm_families.persona_config_local",
    "profile_artifact_sync": "agent_runtime.realm_families.profile_artifact_sync",
    "project_flow_graphs": "agent_runtime.realm_families.flow_graph_sync",
    "project_persona_definitions": "agent_runtime.realm_families.persona_config_projection",
    "project_persona_instances": "agent_runtime.realm_families.persona_instance_sync",
    "publish_artifacts": "agent_runtime.realm_families.workspace_slots_sync",
    "raw_persona_overrides": "agent_runtime.realm_families.persona_config_local",
    "record_office_hashes": "agent_runtime.realm_families.office_sync",
    "restore_parked_agents": "agent_runtime.realm_families.persona_instance_sync.pull",
    "settle_flow_graph_scope": "agent_runtime.realm_families.flow_graph_sync",
    "shared_actor": "agent_runtime.realm_families.office_sync",
    "shared_instance_body": "agent_runtime.realm_families.persona_instance_sync.projection",
    "shared_surface": "agent_runtime.realm_families.office_sync",
    "update_flow_graph_baseline_after_publish": "agent_runtime.realm_families.flow_graph_sync",
    "update_level_baseline_after_publish": "agent_runtime.realm_families.level_sync",
    "update_map_baseline_after_publish": "agent_runtime.realm_families.map_sync",
    "update_persona_config_baseline_after_publish": "agent_runtime.realm_families.persona_config_pull",
    "update_persona_instance_baseline_after_publish": "agent_runtime.realm_families.persona_instance_sync",
    "update_profile_artifact_baseline_after_publish": "agent_runtime.realm_families.profile_artifact_sync",
    "without_machine_reports": "agent_runtime.realm_families.workspace_slots_sync",
    "without_other_realms": "agent_runtime.realm_families.other_realms",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
