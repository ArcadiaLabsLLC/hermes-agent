"""Where this install lives: its runtime root, profile homes, machine id, namespaces and edition.

The door of the fork feature ``install-roots``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Roots and homes
- ``paths``: the runtime root and the path catalogue of every store under it.
- ``runtime_resolution``: which runtime root this process resolved (env, config or default), with the
  probe-isolation check.
- ``machine_roots``: the machine-local root registry and the one chokepoint for config path tokens
  (``docs/machine_roots_path_portability.md``).
- ``machine_identity``: one machine id per PC, kept with the shared namespaces folder.
- ``this_address``: where this process lives as a typed address (``machine:…/namespace:…``), and the
  persona-instance and turn addresses under it.
- ``root_anchor``: publishes the machine root anchor, the fact "this machine's runtime root is X".
- ``anchor_config``: adds the anchor's absent keys to the platform-default ``config.yaml``, text-level and verified.
- ``root_observability``: stamps which runtime root a ``--json`` envelope was answered from.
- ``profile_home``: the head home, the shared auth home and the shared roots.
- ``profile_identity``: the serve profile beside the CLI's sticky profile.
- ``home_env_freshness``: keeps a long-lived serve's environment in step with the bound home's ``.env``.
- ``brain_paths``: the brain-path list Eternia reads, one file naming every brain on this machine.
- ``brain_remote``: the brains' remote check and its upstream count in the brain-path list.
- ``worktree_age``: the worktree-age floor ``harness doctor`` sweeps with.

Namespaces
- ``namespace``: the store-root isolation assertion.
- ``namespace_admin``: the ``hermes namespace list | reset | delete`` verbs.
- ``namespace_config_guard``: on a bundled install, an agent's file tools never write a config that steers another
  profile.
- ``namespace_seed/``: ``hermes namespace seed`` (Developer Edition only): the plan and copy, hired instances,
  shipped agents and the ``SEEDED_INTO.json`` pointer.

Which build and edition this is
- ``build_identity``: which code, not which commit, a checkout is.
- ``process_stamp``: which code this process runs (``build_stamp``), as the runtime reports it.
- ``checkout_probe``: reads the checkout behind the stamp: its root, HEAD, dirty state, code tree and baked sha.
- ``boot_code_identity``: home maintenance keyed on the code, not the commit.
- ``run_provenance``: which edition, commit and code tree ran a turn.
- ``execution_id``: identifies the executing code apart from the profile and store identity.
- ``installed_profile``: what the installed bundle profile switches off.
- ``module_presence``: whether a module ships in this installation, and whether git runs here.
- ``claude_code_release``: the current Claude Code release, for a device with no ``claude`` command.
- ``bundle_profiles/``: one manifest per Hermes distribution (desktop, phone), its forced tree, route gate,
  phone hint, model downloads, interpreter and wheel locks and licence texts.

The surface is exported lazily (PEP 562): upstream's ``agent``, ``hermes_cli`` and ``tui_gateway`` modules import this
door at their top while ``agent_runtime`` modules import them, so eager submodule imports here would close an
import cycle, and most importers need one module of the twenty-odd.
"""

import importlib

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__. A name equal to its module's
# last segment exports the module itself (``model_downloads`` is the module under ``bundle_profiles/``).
_LAZY_EXPORTS: dict[str, str] = {
    "active_profile_name": "agent_runtime.install_roots.profile_identity",
    "BASE_ID": "agent_runtime.install_roots.namespace",
    "base_root": "agent_runtime.install_roots.namespace",
    "BATCH_DISPATCHER_MODULES": "agent_runtime.install_roots.module_presence",
    "BuildStamp": "agent_runtime.install_roots.process_stamp",
    "CANONICAL_SHARED_SKILL_IDS": "agent_runtime.install_roots.profile_home",
    "CAPABILITIES": "agent_runtime.install_roots.bundle_profiles.phone_hint",
    "CHAT_TURN_RESERVATIONS_DIRNAME": "agent_runtime.install_roots.paths",
    "CHAT_TURN_SETTLES_DIRNAME": "agent_runtime.install_roots.paths",
    "cli_sticky_profile_name": "agent_runtime.install_roots.profile_identity",
    "CODE_TREE_TIMEOUT_SECONDS": "agent_runtime.install_roots.build_identity",
    "COURSES_DIRNAME": "agent_runtime.install_roots.paths",
    "CodeTree": "agent_runtime.install_roots.build_identity",
    "DEFAULT_WORKTREE_MIN_AGE_SECONDS": "agent_runtime.install_roots.worktree_age",
    "DELETED_ARCHIVE_DIRNAME": "agent_runtime.install_roots.paths",
    "DERIVED_CACHE_DIRNAME": "agent_runtime.install_roots.paths",
    "DESKTOP_PROFILE": "agent_runtime.install_roots.installed_profile",
    "FEATURE": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "FORCED_TREE_DIR": "agent_runtime.install_roots.bundle_profiles.forced_tree",
    "HEAD_HOME_KEY": "agent_runtime.install_roots.root_anchor",
    "HeadAnchorReport": "agent_runtime.install_roots.root_anchor",
    "ISSUE_INVALID_ROOT_TOKEN": "agent_runtime.install_roots.machine_roots",
    "ISSUE_MCP_TEMPLATE_DRIFT": "agent_runtime.install_roots.machine_roots",
    "ISSUE_PLATFORM_UNSUPPORTED": "agent_runtime.install_roots.machine_roots",
    "ISSUE_ROOT_AMBIGUOUS": "agent_runtime.install_roots.machine_roots",
    "ISSUE_ROOT_TARGET_MISSING": "agent_runtime.install_roots.machine_roots",
    "ISSUE_UNBOUND_ROOT": "agent_runtime.install_roots.machine_roots",
    "KEYS_READ_OUTSIDE_DEFAULTS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "layout": "agent_runtime.install_roots.namespace",
    "MACHINE_ID_PREFIX": "agent_runtime.install_roots.machine_identity",
    "MACHINE_ROOTS_FILENAME": "agent_runtime.install_roots.machine_roots",
    "MACHINE_ROOTS_MIRRORED_SCHEMA_VERSION": "agent_runtime.install_roots.machine_roots",
    "MACHINE_ROOTS_SCHEMA_VERSION": "agent_runtime.install_roots.machine_roots",
    "MAX_AGE": "agent_runtime.install_roots.claude_code_release",
    "MISSION_CHAT_STEER_DIRNAME": "agent_runtime.install_roots.paths",
    "MODEL_DOWNLOAD_ROUTES": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "MachineIdentityUnavailable": "agent_runtime.install_roots.machine_identity",
    "MachineRootError": "agent_runtime.install_roots.machine_roots",
    "MachineRoots": "agent_runtime.install_roots.machine_roots",
    "NamespaceRefused": "agent_runtime.install_roots.namespace",
    "NON_RUNTIME_PREFIXES": "agent_runtime.install_roots.build_identity",
    "NON_RUNTIME_ROOT_SUFFIXES": "agent_runtime.install_roots.build_identity",
    "NamespaceIsolationViolation": "agent_runtime.install_roots.namespace",
    "OFFICE_ARCHIVE_DIRNAME": "agent_runtime.install_roots.paths",
    "PACKAGING_TARGETS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "PERSONA_CHAT_LEASES_DIRNAME": "agent_runtime.install_roots.paths",
    "PHONE_TARGETS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "PROBE_ISOLATION_ENV": "agent_runtime.install_roots.runtime_resolution",
    "PROBE_ROOT_PREFIX": "agent_runtime.install_roots.runtime_resolution",
    "process_home_scope": "agent_runtime.install_roots.profile_home",
    "PUSH_TIMEOUT_S": "agent_runtime.install_roots.brain_remote",
    "PathTokenIssue": "agent_runtime.install_roots.machine_roots",
    "PersonaProfileBinding": "agent_runtime.install_roots.profile_home",
    "PoolScope": "agent_runtime.install_roots.bundle_profiles.manifest",
    "ProfileManifestError": "agent_runtime.install_roots.bundle_profiles.manifest",
    "QA_ONLY_PHONE_TARGETS": "agent_runtime.install_roots.bundle_profiles.manifest",
    "REALM_SYNC_DIRNAME": "agent_runtime.install_roots.paths",
    "REMOTE_TICK_S": "agent_runtime.install_roots.brain_remote",
    "ROOT_NAME_RE": "agent_runtime.install_roots.machine_roots",
    "RemoteCheck": "agent_runtime.install_roots.brain_remote",
    "RootAnchorOutcome": "agent_runtime.install_roots.root_anchor",
    "RootAnchorReport": "agent_runtime.install_roots.root_anchor",
    "RouteGateError": "agent_runtime.install_roots.bundle_profiles.route_gate",
    "RuntimeResolution": "agent_runtime.install_roots.runtime_resolution",
    "SERVE_AUTH_TOKEN_FILENAME": "agent_runtime.install_roots.paths",
    "SERVE_INSTANCES_DIRNAME": "agent_runtime.install_roots.paths",
    "SOCKET_LOCK_FILENAME": "agent_runtime.install_roots.paths",
    "SOCKET_OWNER_FILENAME": "agent_runtime.install_roots.paths",
    "SOURCE_BUILD_SHA_FILE": "agent_runtime.install_roots.process_stamp",
    "SOURCE_GIT": "agent_runtime.install_roots.process_stamp",
    "SOURCE_UNKNOWN": "agent_runtime.install_roots.process_stamp",
    "STORE_MARKER_DIRS": "agent_runtime.install_roots.runtime_resolution",
    "STORE_ROOT_KEY": "agent_runtime.install_roots.root_anchor",
    "WORK_DIRNAME": "agent_runtime.install_roots.paths",
    "anchor_config": "agent_runtime.install_roots.anchor_config",
    "apply_model_download_switch": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "apply_to_config": "agent_runtime.install_roots.bundle_profiles.manifest",
    "assert_namespace_isolation": "agent_runtime.install_roots.namespace",
    "assert_probe_isolation": "agent_runtime.install_roots.runtime_resolution",
    "attach_characters_home": "agent_runtime.install_roots.root_observability",
    "attach_root_observability": "agent_runtime.install_roots.root_observability",
    "available_profile_template_summaries": "agent_runtime.install_roots.profile_home",
    "baked_build_stamp": "agent_runtime.install_roots.process_stamp",
    "batch_dispatcher_runs_here": "agent_runtime.install_roots.module_presence",
    "brain_paths": "agent_runtime.install_roots.brain_paths",
    "brain_remote": "agent_runtime.install_roots.brain_remote",
    "build_identity": "agent_runtime.install_roots.build_identity",
    "build_stamp": "agent_runtime.install_roots.process_stamp",
    "carry_install_identity": "agent_runtime.install_roots.boot_code_identity",
    "changed": "agent_runtime.install_roots.brain_paths",
    "chat_folder": "agent_runtime.install_roots.paths",
    "check_brain": "agent_runtime.install_roots.brain_remote",
    "checkout_bound_enabled": "agent_runtime.install_roots.checkout_probe",
    "checkout_remote_state": "agent_runtime.install_roots.brain_remote",
    "claude_code_release": "agent_runtime.install_roots.claude_code_release",
    "code_tree_digest": "agent_runtime.install_roots.build_identity",
    "code_tree_for": "agent_runtime.install_roots.build_identity",
    "code_tree_from_index": "agent_runtime.install_roots.build_identity",
    "code_tree_rule": "agent_runtime.install_roots.build_identity",
    "code_tree_unchanged": "agent_runtime.install_roots.build_identity",
    "configured_head_home": "agent_runtime.install_roots.profile_home",
    "contains_path_tokens": "agent_runtime.install_roots.machine_roots",
    "current_claude_code_version": "agent_runtime.install_roots.claude_code_release",
    "ensure_machine_id": "agent_runtime.install_roots.machine_identity",
    "epoch_admitted": "agent_runtime.install_roots.namespace_admin",
    "execution_identity": "agent_runtime.install_roots.execution_id",
    "expand_config_paths": "agent_runtime.install_roots.machine_roots",
    "gate_model_download_routes": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "gateway_dir": "agent_runtime.install_roots.paths",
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
    "install_record_path": "agent_runtime.install_roots.paths",
    "install_route_gate": "agent_runtime.install_roots.bundle_profiles.route_gate",
    "install_stamp": "agent_runtime.install_roots.namespace",
    "installed_profile": "agent_runtime.install_roots.installed_profile",
    "instances": "agent_runtime.install_roots.namespace_seed.instances",
    "is_lifecycle_placeholder": "agent_runtime.install_roots.module_presence",
    "is_runtime_path": "agent_runtime.install_roots.build_identity",
    "is_windows_reserved_component": "agent_runtime.install_roots.paths",
    "known_toolset_names": "agent_runtime.install_roots.bundle_profiles.manifest",
    "load_machine_roots": "agent_runtime.install_roots.machine_roots",
    "load_profile": "agent_runtime.install_roots.bundle_profiles.manifest",
    "machine_identity": "agent_runtime.install_roots.machine_identity",
    "machine_roots": "agent_runtime.install_roots.machine_roots",
    "machine_roots_cache_clear": "agent_runtime.install_roots.machine_roots",
    "machine_roots_registry_paths": "agent_runtime.install_roots.machine_roots",
    "make_checkout_remote": "agent_runtime.install_roots.brain_remote",
    "model_downloads": "agent_runtime.install_roots.bundle_profiles.model_downloads",
    "module_presence": "agent_runtime.install_roots.module_presence",
    "mount_forced_tree": "agent_runtime.install_roots.bundle_profiles.forced_tree",
    "namespace": "agent_runtime.install_roots.namespace",
    "namespace_admin": "agent_runtime.install_roots.namespace_admin",
    "namespace_config_guard": "agent_runtime.install_roots.namespace_config_guard",
    "namespace_config_write_refusal": "agent_runtime.install_roots.namespace_config_guard",
    "namespace_kind": "agent_runtime.install_roots.namespace",
    "namespace_roots": "agent_runtime.install_roots.namespace_config_guard",
    "namespace_seed": "agent_runtime.install_roots.namespace_seed",
    "namespace_stamp": "agent_runtime.install_roots.namespace",
    "parse_ls_files_stage_z": "agent_runtime.install_roots.build_identity",
    "parse_ls_tree_z": "agent_runtime.install_roots.build_identity",
    "parse_manifest": "agent_runtime.install_roots.bundle_profiles.manifest",
    "parse_tree_list": "agent_runtime.install_roots.build_identity",
    "path_exists_safe": "agent_runtime.install_roots.paths",
    "path_token_issues": "agent_runtime.install_roots.machine_roots",
    "paths": "agent_runtime.install_roots.paths",
    "persona_instance_address": "agent_runtime.install_roots.this_address",
    "persona_instance_address_field": "agent_runtime.install_roots.this_address",
    "phone_platform_hint": "agent_runtime.install_roots.bundle_profiles.phone_hint",
    "platform_supported": "agent_runtime.install_roots.machine_roots",
    "prefetch_build_stamp": "agent_runtime.install_roots.process_stamp",
    "probe_isolation_required": "agent_runtime.install_roots.runtime_resolution",
    "process_checkpoint_path": "agent_runtime.install_roots.profile_home",
    "profile_home": "agent_runtime.install_roots.profile_home",
    "profile_is_tombstoned": "agent_runtime.install_roots.profile_home",
    "protected_reason": "agent_runtime.install_roots.namespace_config_guard",
    "publish_store_root_anchor": "agent_runtime.install_roots.root_anchor",
    "pull_checkout": "agent_runtime.install_roots.brain_remote",
    "qa_blocked_push_url": "agent_runtime.install_roots.namespace",
    "qa_namespace": "agent_runtime.install_roots.namespace",
    "ran_by": "agent_runtime.install_roots.run_provenance",
    "read_machine_id": "agent_runtime.install_roots.machine_identity",
    "record_hermes_head_home_if_unset": "agent_runtime.install_roots.profile_home",
    "refresh_home_env": "agent_runtime.install_roots.home_env_freshness",
    "reset_build_stamp_cache": "agent_runtime.install_roots.process_stamp",
    "reset_hermes_auth_home_override": "agent_runtime.install_roots.profile_home",
    "reset_hermes_head_home": "agent_runtime.install_roots.profile_home",
    "resolution_payload": "agent_runtime.install_roots.runtime_resolution",
    "resolution_table": "agent_runtime.install_roots.runtime_resolution",
    "resolve_mcp_servers": "agent_runtime.install_roots.machine_roots",
    "resolve_runtime": "agent_runtime.install_roots.runtime_resolution",
    "root_anchor": "agent_runtime.install_roots.root_anchor",
    "run_provenance": "agent_runtime.install_roots.run_provenance",
    "runs_here": "agent_runtime.install_roots.module_presence",
    "runtime_profile_identity": "agent_runtime.install_roots.profile_identity",
    "runtime_resolution": "agent_runtime.install_roots.runtime_resolution",
    "runtime_resolution_scope": "agent_runtime.install_roots.runtime_resolution",
    "safe_path_token": "agent_runtime.install_roots.paths",
    "set_hermes_auth_home_override": "agent_runtime.install_roots.profile_home",
    "shipped": "agent_runtime.install_roots.module_presence",
    "sibling_modules": "agent_runtime.install_roots.bundle_profiles.forced_tree",
    "store_identity": "agent_runtime.install_roots.namespace",
    "store_root": "agent_runtime.install_roots.paths",
    "superseded": "agent_runtime.install_roots.namespace_seed.superseded",
    "suspect_default_root": "agent_runtime.install_roots.runtime_resolution",
    "this_address": "agent_runtime.install_roots.this_address",
    "turn_address": "agent_runtime.install_roots.this_address",
    "unlink_quietly": "agent_runtime.install_roots.paths",
    "uv_lock_digest_for": "agent_runtime.install_roots.build_identity",
    "validate_manifest": "agent_runtime.install_roots.bundle_profiles.manifest",
    "write_machine_roots": "agent_runtime.install_roots.machine_roots",
}

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name: str):
    """Resolve a public name from its module on every read (PEP 562).

    Not cached here, so a test that replaces a name on its own module is what every caller of the door gets."""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(module_name)
    return module if module_name.rpartition(".")[2] == name else getattr(module, name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
