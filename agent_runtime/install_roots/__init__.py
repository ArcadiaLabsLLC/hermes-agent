"""Where this install lives: its runtime root, profile homes, machine id, namespaces and edition.

The door of the fork feature ``install-roots``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Roots and homes
- ``roots``: the runtime root, its isolation gates and the safe path-name helpers.
- ``runtime_resolution``: which runtime root this process resolved (env, config or default), with the
  probe-isolation check.
- ``machine_roots``: the machine-local root registry, which absolute path each logical root names here
  (``docs/machine_roots_path_portability.md``).
- ``root_tokens``: the one chokepoint expanding config path tokens (``${roots.<name>}``, ``${exe_suffix}``) and the
  MCP server gate over it.
- ``root_issues``: the typed reason a config path field could not be resolved, and its codes.
- ``root_platforms``: the platform words a config entry declares, and whether this machine is one of them.
- ``machine_identity``: one machine id per PC, kept with the shared namespaces folder.
- ``install_record``: where the install identity record and its folder live under a store root.
- ``install_identity``: which install a store root is (``gateway/install.json``), minted at boot.
- ``this_address``: where this process lives as a typed address (``machine:…/namespace:…``), and the
  persona-instance and turn addresses under it.
- ``root_anchor``: publishes the machine root anchor, the fact "this machine's runtime root is X".
- ``anchor_config``: adds the anchor's absent keys to the platform-default ``config.yaml``, text-level and verified.
- ``root_observability``: stamps which runtime root a ``--json`` envelope was answered from.
- ``serve_discovery``: the published serve record discovery and the owning socket lock read.
- ``serve_files``: the names of the files a serve leaves in its store root, and its registry folder's file tails.
- ``serve_liveness``: whether the process behind a serve's registry row is still that serve (the four
  classifications), read at read time through an injectable process probe.
- ``serve_listing``: which serves are registered on a store root, each row read and classified at read time;
  ``another_serve_is_live``.
- ``config_read_scope``: context-local config projections, section folds and last-good source references.
- ``profile_home``: the head home, the shared auth home and the shared roots.
- ``persona_profile``: which profile home a persona runs in, and the secrets an unscoped read in a run resolves from.
- ``profile_identity``: the serve profile beside the CLI's sticky profile.
- ``home_env_freshness``: keeps a long-lived serve's environment in step with the bound home's ``.env``.

Namespaces
- ``namespace_layout``: where a namespace lives: its id rules, its layout beside the base root, the active record and
  the typed refusals (stdlib only at import: the CLI's namespace pre-parse reads it before the app's modules import).
- ``namespace``: the store-root isolation assertion.
- ``namespace_admin``: the ``hermes namespace probe | list | reset | delete | move`` verbs.
- ``namespace_manifest``: the namespace manifest's store shape version and writer stamp, written on first resolve; an
  older build refuses a newer shape.
- ``namespace_config_guard``: on a bundled install, an agent's file tools never write a config that steers another
  profile.
- ``namespace_seed/``: ``hermes namespace seed`` (Developer Edition only): the plan and copy, hired instances
  and shipped agents.

Which build and edition this is
- ``installed_profile``: what the installed bundle profile switches off.
- ``distribution_switch``: ``config_switch``, the one reader of the switches a distribution turns off.
- ``contract_seam``: which gateway contract registry this process validates its wire against
  (``tui_gateway.pydantic_contracts``): pydantic's models on desktop, the generated catalog on the phone and in a
  conversation worker (``use_catalog_in_this_process``); ``gateway_contracts`` reads through the switch.
- ``contract_catalog``: the generated catalog as a registry, with a pure-Python validator that checks a frame's shape
  (unknown and missing keys), not value types.
- ``contract_catalog_data``: the gateway's wire contracts as plain data, generated from the pydantic models by
  ``scripts/gen_contract_catalog.py``; never edited by hand.
- ``install_switches``: the install-only switches of a bundled install, applied after the context-local projection
  on every read (``project_readonly_config``, ``with_install_switches``).
- ``runs_by_itself``: the files something on this computer runs without being asked, which an agent without the shell
  may not write.
- ``withheld_toolsets``: the toolsets this install switches off minus those a person granted to one agent, which every
  agent build goes without.
- ``module_presence``: whether a module ships in this installation, and whether git runs here.
- ``claude_code_release``: the current Claude Code release, for a device with no ``claude`` command.
- ``bundle_profiles/``: one manifest per Hermes distribution (desktop, phone), its forced tree, route gate,
  phone hint, model downloads, interpreter and wheel locks and licence texts.

The surface is exported lazily (PEP 562): upstream's ``agent``, ``hermes_cli`` and ``tui_gateway`` modules import this
door at their top while ``agent_runtime`` modules import them, so eager submodule imports here would close an
import cycle, and most importers need one module of the twenty-odd.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__. A name equal to its module's
# last segment exports the module itself (``model_downloads`` is the module under ``bundle_profiles/``).
_LAZY_EXPORTS: dict[str, str] = {
    "DISPLAY_NAME_MAX_CHARS": "agent_runtime.install_roots.install_identity",
    "GATEWAY_DIRNAME": "agent_runtime.install_roots.install_record",
    "INSTALL_RECORD_FILENAME": "agent_runtime.install_roots.install_record",
    "InstallIdentity": "agent_runtime.install_roots.install_identity",
    "clean_display_name": "agent_runtime.install_roots.install_identity",
    "default_display_name": "agent_runtime.install_roots.install_identity",
    "ensure_install_identity": "agent_runtime.install_roots.install_identity",
    "install_record_path": "agent_runtime.install_roots.install_record",
    "read_install_identity": "agent_runtime.install_roots.install_identity",
    "set_display_name": "agent_runtime.install_roots.install_identity",
    "active_profile_name": "agent_runtime.install_roots.profile_identity",
    "CANONICAL_SHARED_SKILL_IDS": "agent_runtime.install_roots.profile_home",
    "CAPABILITIES": "agent_runtime.install_roots.bundle_profiles.phone_hint",
    "cli_sticky_profile_name": "agent_runtime.install_roots.profile_identity",
    "DESKTOP_PROFILE": "agent_runtime.install_roots.installed_profile",
    "FEATURE": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "FORCED_TREE_DIR": "agent_runtime.install_roots.bundle_profiles.forced_tree",
    "HEAD_HOME_KEY": "agent_runtime.install_roots.root_anchor",
    "HeadAnchorReport": "agent_runtime.install_roots.root_anchor",
    "ISSUE_INVALID_ROOT_TOKEN": "agent_runtime.install_roots.root_issues",
    "ISSUE_MCP_TEMPLATE_DRIFT": "agent_runtime.install_roots.root_issues",
    "ISSUE_PLATFORM_UNSUPPORTED": "agent_runtime.install_roots.root_issues",
    "ISSUE_ROOT_AMBIGUOUS": "agent_runtime.install_roots.root_issues",
    "ISSUE_ROOT_TARGET_MISSING": "agent_runtime.install_roots.root_issues",
    "ISSUE_UNBOUND_ROOT": "agent_runtime.install_roots.root_issues",
    "KEYS_READ_OUTSIDE_DEFAULTS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "MACHINE_ID_PREFIX": "agent_runtime.install_roots.machine_identity",
    "MACHINE_ROOTS_FILENAME": "agent_runtime.install_roots.machine_roots",
    "MACHINE_ROOTS_SCHEMA_VERSION": "agent_runtime.install_roots.machine_roots",
    "MAX_AGE": "agent_runtime.install_roots.claude_code_release",
    "MODEL_DOWNLOAD_ROUTES": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "MachineIdentityUnavailable": "agent_runtime.install_roots.machine_identity",
    "MachineRootError": "agent_runtime.install_roots.machine_roots",
    "MachineRoots": "agent_runtime.install_roots.machine_roots",
    "NamespaceIsolationViolation": "agent_runtime.install_roots.namespace",
    "NO_SEPARATE_SERVE": "agent_runtime.install_roots.namespace_admin",
    "PACKAGING_TARGETS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "PHONE_TARGETS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "PROBE_ISOLATION_ENV": "agent_runtime.install_roots.runtime_resolution",
    "PROBE_ROOT_PREFIX": "agent_runtime.install_roots.runtime_resolution",
    "process_home_scope": "agent_runtime.install_roots.profile_home",
    "PathTokenIssue": "agent_runtime.install_roots.root_issues",
    "PersonaProfileBinding": "agent_runtime.install_roots.profile_home",
    "profile_secret_fallback": "agent_runtime.install_roots.persona_profile",
    "resolve_persona_profile": "agent_runtime.install_roots.persona_profile",
    "ServeEvidence": "agent_runtime.install_roots.namespace_admin",
    "PoolScope": "agent_runtime.install_roots.bundle_profiles.manifest",
    "ProfileManifestError": "agent_runtime.install_roots.bundle_profiles.manifest",
    "QA_ONLY_PHONE_TARGETS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "ROOT_NAME_RE": "agent_runtime.install_roots.machine_roots",
    "RootAnchorOutcome": "agent_runtime.install_roots.root_anchor",
    "RootAnchorReport": "agent_runtime.install_roots.root_anchor",
    "RouteGateError": "agent_runtime.install_roots.bundle_profiles.route_gate",
    "RuntimeResolution": "agent_runtime.install_roots.runtime_resolution",
    "SERVE_AUTH_TOKEN_FILENAME": "agent_runtime.install_roots.serve_files",
    "SERVE_INSTANCES_DIRNAME": "agent_runtime.install_roots.serve_files",
    "SOCKET_LOCK_FILENAME": "agent_runtime.install_roots.serve_files",
    "SOCKET_OWNER_FILENAME": "agent_runtime.install_roots.serve_files",
    "STORE_MARKER_DIRS": "agent_runtime.install_roots.runtime_resolution",
    "STORE_ROOT_KEY": "agent_runtime.install_roots.root_anchor",
    "anchor_config": "agent_runtime.install_roots.anchor_config",
    "apply_model_download_switch": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "apply_readonly_scopes": "agent_runtime.install_roots.config_read_scope",
    "apply_to_config": "agent_runtime.install_roots.bundle_profiles.manifest",
    "assert_namespace_isolation": "agent_runtime.install_roots.namespace",
    "assert_probe_isolation": "agent_runtime.install_roots.runtime_resolution",
    "attach_characters_home": "agent_runtime.install_roots.root_observability",
    "attach_root_observability": "agent_runtime.install_roots.root_observability",
    "available_profile_template_summaries": "agent_runtime.install_roots.profile_home",
    "claude_code_release": "agent_runtime.install_roots.claude_code_release",
    "catalog_forced_in_this_process": "agent_runtime.install_roots.contract_seam",
    "config_switch": "agent_runtime.install_roots.distribution_switch",
    "contract_catalog": "agent_runtime.install_roots.contract_catalog",
    "contract_catalog_data": "agent_runtime.install_roots.contract_catalog_data",
    "contract_registry": "agent_runtime.install_roots.contract_seam",
    "contract_seam": "agent_runtime.install_roots.contract_seam",
    "gateway_contracts": "agent_runtime.install_roots.contract_seam",
    "publish_catalog_without_pydantic": "agent_runtime.install_roots.contract_seam",
    "pydantic_contracts_enabled": "agent_runtime.install_roots.contract_seam",
    "use_catalog_in_this_process": "agent_runtime.install_roots.contract_seam",
    "configured_head_home": "agent_runtime.install_roots.profile_home",
    "contains_path_tokens": "agent_runtime.install_roots.root_tokens",
    "current_claude_code_version": "agent_runtime.install_roots.claude_code_release",
    "ensure_machine_id": "agent_runtime.install_roots.machine_identity",
    "epoch_admitted": "agent_runtime.install_roots.namespace_manifest",
    "expand_config_paths": "agent_runtime.install_roots.root_tokens",
    "gate_model_download_routes": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "get_hermes_auth_home": "agent_runtime.install_roots.profile_home",
    "get_hermes_auth_home_override": "agent_runtime.install_roots.profile_home",
    "get_hermes_background_work_home": "agent_runtime.install_roots.profile_home",
    "get_hermes_head_home": "agent_runtime.install_roots.profile_home",
    "get_shared_characters_dir": "agent_runtime.install_roots.profile_home",
    "get_shared_skills_dir": "agent_runtime.install_roots.profile_home",
    "git_resolution": "agent_runtime.install_roots.module_presence",
    "git_runs": "agent_runtime.install_roots.module_presence",
    "here": "agent_runtime.install_roots.this_address",
    "hermes_head_home_is_authoritative": "agent_runtime.install_roots.profile_home",
    "home_env_freshness": "agent_runtime.install_roots.home_env_freshness",
    "install_phone_platform_hint": "agent_runtime.install_roots.bundle_profiles.phone_hint",
    "install_route_gate": "agent_runtime.install_roots.bundle_profiles.route_gate",
    "install_stamp": "agent_runtime.install_roots.namespace",
    "install_switches": "agent_runtime.install_roots.install_switches",
    "installed_profile": "agent_runtime.install_roots.installed_profile",
    "instances": "agent_runtime.install_roots.namespace_seed.instances",
    "is_lifecycle_placeholder": "agent_runtime.install_roots.module_presence",
    "is_windows_reserved_component": "agent_runtime.install_roots.roots",
    "load_machine_roots": "agent_runtime.install_roots.machine_roots",
    "load_profile": "agent_runtime.install_roots.bundle_profiles.manifest",
    "machine_identity": "agent_runtime.install_roots.machine_identity",
    "machine_roots": "agent_runtime.install_roots.machine_roots",
    "root_issues": "agent_runtime.install_roots.root_issues",
    "root_platforms": "agent_runtime.install_roots.root_platforms",
    "root_tokens": "agent_runtime.install_roots.root_tokens",
    "machine_roots_registry_paths": "agent_runtime.install_roots.machine_roots",
    "model_downloads": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "module_presence": "agent_runtime.install_roots.module_presence",
    "mount_forced_tree": "agent_runtime.install_roots.bundle_profiles.forced_tree",
    "namespace": "agent_runtime.install_roots.namespace",
    "namespace_admin": "agent_runtime.install_roots.namespace_admin",
    "namespace_config_guard": "agent_runtime.install_roots.namespace_config_guard",
    "namespace_config_write_refusal": "agent_runtime.install_roots.namespace_config_guard",
    "namespace_roots": "agent_runtime.install_roots.namespace_config_guard",
    "namespace_seed": "agent_runtime.install_roots.namespace_seed",
    "parse_manifest": "agent_runtime.install_roots.bundle_profiles.manifest",
    "path_token_issues": "agent_runtime.install_roots.root_tokens",
    "OWNER_STATE_ABSENT": "agent_runtime.install_roots.serve_files",
    "OWNER_STATE_UNREADABLE": "agent_runtime.install_roots.serve_files",
    "OWNER_STATE_MALFORMED": "agent_runtime.install_roots.serve_files",
    "project_readonly_config": "agent_runtime.install_roots.install_switches",
    "with_install_switches": "agent_runtime.install_roots.install_switches",
    "with_withheld_toolsets": "agent_runtime.install_roots.withheld_toolsets",
    "withheld_toolsets": "agent_runtime.install_roots.withheld_toolsets",
    "TOOLSET_RECORD_PARTS": "agent_runtime.install_roots.withheld_toolsets",
    "TOOLSET_RECORD_VERSION": "agent_runtime.install_roots.withheld_toolsets",
    "approved_toolsets": "agent_runtime.install_roots.withheld_toolsets",
    "installed_toolset_profile": "agent_runtime.install_roots.withheld_toolsets",
    "no_platform": "agent_runtime.install_roots.withheld_toolsets",
    "read_approvals": "agent_runtime.install_roots.withheld_toolsets",
    "toolsets_withheld_from": "agent_runtime.install_roots.withheld_toolsets",
    "another_serve_is_live": "agent_runtime.install_roots.serve_listing",
    "list_serve_instances": "agent_runtime.install_roots.serve_listing",
    "serve_rows_in": "agent_runtime.install_roots.serve_listing",
    "CLASSIFICATION_LIVE": "agent_runtime.install_roots.serve_liveness",
    "CLASSIFICATION_STALE_DEAD_PID": "agent_runtime.install_roots.serve_liveness",
    "CLASSIFICATION_STALE_RECYCLED_PID": "agent_runtime.install_roots.serve_liveness",
    "CLASSIFICATION_UNKNOWN": "agent_runtime.install_roots.serve_liveness",
    "classify_serve_instance": "agent_runtime.install_roots.serve_liveness",
    "default_process_probe": "agent_runtime.install_roots.serve_liveness",
    "ProcessProbe": "agent_runtime.install_roots.serve_liveness",
    "pid_alive": "agent_runtime.install_roots.serve_liveness",
    "pid_from_filename": "agent_runtime.install_roots.serve_listing",
    "read_serve_row": "agent_runtime.install_roots.serve_listing",
    "serve_instances_dir": "agent_runtime.install_roots.serve_listing",
    "NON_ROW_SUFFIXES": "agent_runtime.install_roots.serve_files",
    "SERVE_ENDED_SUFFIX": "agent_runtime.install_roots.serve_files",
    "SERVE_STDERR_SUFFIX": "agent_runtime.install_roots.serve_files",
    "safe_probe": "agent_runtime.install_roots.serve_liveness",
    "read_owner_record": "agent_runtime.install_roots.serve_discovery",
    "read_socket_owner": "agent_runtime.install_roots.serve_discovery",
    "socket_owner_path": "agent_runtime.install_roots.serve_discovery",
    "roots": "agent_runtime.install_roots.roots",
    "persona_instance_address": "agent_runtime.install_roots.this_address",
    "persona_instance_address_field": "agent_runtime.install_roots.this_address",
    "phone_platform_hint": "agent_runtime.install_roots.bundle_profiles.phone_hint",
    "platform_supported": "agent_runtime.install_roots.root_platforms",
    "probe_isolation_required": "agent_runtime.install_roots.runtime_resolution",
    "process_checkpoint_path": "agent_runtime.install_roots.profile_home",
    "profile_home": "agent_runtime.install_roots.profile_home",
    "profile_is_tombstoned": "agent_runtime.install_roots.profile_home",
    "protected_reason": "agent_runtime.install_roots.namespace_config_guard",
    "publish_store_root_anchor": "agent_runtime.install_roots.root_anchor",
    "qa_blocked_push_url": "agent_runtime.install_roots.namespace",
    "qa_namespace": "agent_runtime.install_roots.namespace",
    "read_machine_id": "agent_runtime.install_roots.machine_identity",
    "readonly_config_scope": "agent_runtime.install_roots.config_read_scope",
    "readonly_section_scope": "agent_runtime.install_roots.config_read_scope",
    "record_hermes_head_home_if_unset": "agent_runtime.install_roots.profile_home",
    "refresh_home_env": "agent_runtime.install_roots.home_env_freshness",
    "remember_last_good_refs": "agent_runtime.install_roots.config_read_scope",
    "reset_hermes_auth_home_override": "agent_runtime.install_roots.profile_home",
    "reset_hermes_head_home": "agent_runtime.install_roots.profile_home",
    "resolution_payload": "agent_runtime.install_roots.runtime_resolution",
    "resolve_mcp_servers": "agent_runtime.install_roots.root_tokens",
    "resolve_runtime": "agent_runtime.install_roots.runtime_resolution",
    "root_anchor": "agent_runtime.install_roots.root_anchor",
    "runs_here": "agent_runtime.install_roots.module_presence",
    "runtime_profile_identity": "agent_runtime.install_roots.profile_identity",
    "runtime_resolution": "agent_runtime.install_roots.runtime_resolution",
    "runtime_resolution_scope": "agent_runtime.install_roots.runtime_resolution",
    "safe_path_token": "agent_runtime.install_roots.roots",
    "set_hermes_auth_home_override": "agent_runtime.install_roots.profile_home",
    "shipped": "agent_runtime.install_roots.module_presence",
    "sibling_modules": "agent_runtime.install_roots.bundle_profiles.forced_tree",
    "store_identity": "agent_runtime.install_roots.namespace",
    "store_root": "agent_runtime.install_roots.roots",
    "this_address": "agent_runtime.install_roots.this_address",
    "turn_address": "agent_runtime.install_roots.this_address",
    "unlink_quietly": "agent_runtime.install_roots.roots",
    "validate_manifest": "agent_runtime.install_roots.bundle_profiles.manifest",
    "write_machine_roots": "agent_runtime.install_roots.machine_roots",
    "namespace_manifest": "agent_runtime.install_roots.namespace_manifest",
    "ACTIVE_RECORD_NAME": "agent_runtime.install_roots.namespace_layout",
    "AUTH_HOME_ENV": "agent_runtime.install_roots.namespace_layout",
    "BASE_ID": "agent_runtime.install_roots.namespace_layout",
    "BASE_PROFILE": "agent_runtime.install_roots.namespace_layout",
    "DEPENDENCY_ENV": "agent_runtime.install_roots.namespace_layout",
    "DIR_ENV": "agent_runtime.install_roots.namespace_layout",
    "ENV": "agent_runtime.install_roots.namespace_layout",
    "FENCE_DEFAULTS": "agent_runtime.install_roots.namespace_layout",
    "KIND_PROFILE": "agent_runtime.install_roots.namespace_layout",
    "LAUNCHER_ENV": "agent_runtime.install_roots.namespace_layout",
    "Layout": "agent_runtime.install_roots.namespace_layout",
    "MANIFEST_NAME": "agent_runtime.install_roots.namespace_layout",
    "MAX_PATH_CHARS": "agent_runtime.install_roots.namespace_layout",
    "NamespaceRefused": "agent_runtime.install_roots.namespace_layout",
    "ORIGIN_ACCOUNT": "agent_runtime.install_roots.namespace_layout",
    "ORIGIN_ENV": "agent_runtime.install_roots.namespace_layout",
    "ORIGIN_LAUNCHER_PROFILE": "agent_runtime.install_roots.namespace_layout",
    "PINNED_PATH_ENVS": "agent_runtime.install_roots.namespace_layout",
    "QA_POOL_ENV": "agent_runtime.install_roots.namespace_layout",
    "QA_PREFIX": "agent_runtime.install_roots.namespace_layout",
    "ROOT_BUDGET": "agent_runtime.install_roots.namespace_layout",
    "Reason": "agent_runtime.install_roots.namespace_layout",
    "SESSION_OWNER_CHATS_ENV": "agent_runtime.install_roots.namespace_layout",
    "SOURCE_ENV": "agent_runtime.install_roots.namespace_layout",
    "STORE_DIRNAME": "agent_runtime.install_roots.namespace_layout",
    "base_root": "agent_runtime.install_roots.namespace_layout",
    "is_inside": "agent_runtime.install_roots.namespace_layout",
    "launcher_spawned": "agent_runtime.install_roots.namespace_layout",
    "session_owner_chats": "agent_runtime.install_roots.namespace_layout",
    "layout": "agent_runtime.install_roots.namespace_layout",
    "long_paths_enabled": "agent_runtime.install_roots.namespace_layout",
    "namespace_kind": "agent_runtime.install_roots.namespace_layout",
    "namespace_layout": "agent_runtime.install_roots.namespace_layout",
    "namespace_origin": "agent_runtime.install_roots.namespace_layout",
    "namespace_stamp": "agent_runtime.install_roots.namespace_layout",
    "namespaces_dir": "agent_runtime.install_roots.namespace_layout",
    "read_active_record": "agent_runtime.install_roots.namespace_layout",
    "requested_origin": "agent_runtime.install_roots.namespace_layout",
    "same_path": "agent_runtime.install_roots.namespace_layout",
    "sandbox_account": "agent_runtime.install_roots.namespace_layout",
    "validate_id": "agent_runtime.install_roots.namespace_layout",
    "ensure_manifest": "agent_runtime.install_roots.namespace_manifest",
    "probe_namespace": "agent_runtime.install_roots.namespace_admin",
}

__all__ = sorted(_LAZY_EXPORTS)


__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
