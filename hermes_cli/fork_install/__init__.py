"""Installing, starting and updating Hermes: the fork's door (fork feature ``install-and-update``).

Upstream lines, ``pm``'s fork lines and other fork features reach this feature only through the
names below; topic modules import one another, never this facade.

Modules:

- ``boot_clock``: monotonic anchors that split the CLI's import tax into named boot segments.
- ``bytecode_sweep``: one sweeper per checkout change around upstream's launch-time bytecode sweep.
- ``profile_bootstrap``: who may run the CLI's pre-argparse profile bootstrap.
- ``registry_write_fence``: a fenced (sandboxed) process never writes the real Windows registry.
- ``launch_relaunch`` / ``interpreter_abi``: the launch's relaunch step, and never activating a
  dependency generation built for another Python.
- ``child_interpreter``: the one builder of a child interpreter's leading argv.
- ``main_declared_parser``: the parser for an argv naming a manifest-declared plugin command.
- ``main_plugin_cli``: attaching one plugin-provided command, and the argv-named declared command
  first, importing only its own plugin.
- ``plugins_declared_cli``: the manifest-declared plugin CLI commands, scanned without importing any
  plugin, and their ``parent``-aware command key.
- ``plugins_manifest_cli_commands``: the parser of a plugin manifest's ``cli_commands`` entries.
- ``plugins_declared_cli_cache``: the fingerprint cache for the declared-command scan.
- ``config_switches``: the distribution's config switches (``config_switch``) and the install-only
  switches applied after the context-local projection on every read (``project_readonly_config``).
- ``read_only_invocation``: whether this process is a read-only CLI invocation that must leave its
  ``HERMES_HOME`` untouched (stdlib-only at import: ``hermes_constants`` reads it).
- ``gettext_find_memo``: ``gettext.find`` answers remembered for one CLI process.
- ``flag_binding``: absent is not empty, the argparse-to-store seam.
- ``config_read_scope``: the context-local read projection of config.
- ``runtime_environment`` / ``venv_integrity``: typed runtime-dependency health and the
  venv-corruption shapes.
- ``extra_install``: one extra installed into the running environment.
- ``default_extras``, ``dependency_borrow``, ``borrowed_home``, ``python_flavor``, ``uv_retry``,
  ``worker_exit``, ``utf8_console``: ``pm``'s fork additions (default extra set, a borrowed
  dependency environment and home, the interpreter flavor, the sharing-violation retry, a slow
  worker exit, UTF-8 activation output).
- ``downstream_cli`` / ``postinstall_flags`` / ``install_method`` / ``path_setup`` /
  ``windows_env``: ``hermes postinstall`` (its handler, flags, install provenance, the PATH shim
  and registry-safe User environment on Windows).
- ``kept_launcher_refresh``, ``gateway_windows_launcher``, ``windows_console``: the kept shared
  launcher, the Windows gateway wrapper pin and terminal writes.
- ``update_history`` / ``update_inventory_history`` / ``update_fleet_roster`` /
  ``version_info_cache``: the updater's fork-history guard and plan block, the receipt's roster
  reading, and the per-commit version-info cache.
- ``base_profile_config``: the base profile settings provisioned by harness init.
- ``update_restart_truth``: an update whose gateway did not restart retries once and says so.
- ``desktop_secure_store``: the bundled desktop's process-start bind of the OS secure store and the
  move of old plaintext sign-ins into it.
- ``namespace_bootstrap``: ``HERMES_NAMESPACE`` -> a namespace root, resolved before the app's
  modules import: the id rules, the layout, the CLI pre-parse, the QA provider pool and the
  namespace manifest (stdlib only, so the boot loads nothing else).

The surface is served lazily (PEP 562) because ``hermes_bootstrap`` imports this package before
the dependency environment is verified: an eager import would pull every module above (and the
packages ``runtime_environment`` and ``venv_integrity`` read) into the first lines of every boot.
A name is looked up on its module at each access, so a test patches the module that owns it.
"""

import importlib
import importlib.util
import sys

# public name -> the module that owns it: a bare name is a module of this package, a dotted one is
# absolute. The single source of truth for __all__ and __getattr__ (``scripts/bundle_profile_closure.py``
# follows this table).
_EXPORTS: dict[str, str] = {
    "BASE_ID": "namespace_bootstrap",
    "BASE_PROFILE": "namespace_bootstrap",
    "DEFAULT_EXTRAS": "default_extras",
    "DEPENDENCY_ENV": "namespace_bootstrap",
    "ENV": "namespace_bootstrap",
    "GatewayWrapperNotPinned": "gateway_windows_launcher",
    "LAUNCHER_ENV": "namespace_bootstrap",
    "Layout": "namespace_bootstrap",
    "MANIFEST_NAME": "namespace_bootstrap",
    "NamespaceRefused": "namespace_bootstrap",
    "ORIGIN_ACCOUNT": "namespace_bootstrap",
    "ORIGIN_ENV": "namespace_bootstrap",
    "PM_EXTRA_FOR_DISTRIBUTION": "runtime_environment",
    "PROVIDER_MODE_PACKAGE_REQUIREMENTS": "runtime_environment",
    "PROVIDER_PACKAGE_REQUIREMENTS": "runtime_environment",
    "QA_PREFIX": "namespace_bootstrap",
    "Reason": "namespace_bootstrap",
    "STORE_DIRNAME": "namespace_bootstrap",
    "add_postinstall_arguments": "postinstall_flags",
    "apply_cli_namespace": "namespace_bootstrap",
    "assert_named_profile_wrapper_is_pinned": "gateway_windows_launcher",
    "assess_history": "update_history",
    "attach_declared_plugin_cli_command": "main_plugin_cli",
    "attach_plugin_cli_command": "main_plugin_cli",
    "base_root": "namespace_bootstrap",
    "bind_desktop_host_store_or_exit": "desktop_secure_store",
    "borrowed_checkout": "dependency_borrow",
    "borrowed_dependency_root": "dependency_borrow",
    "borrowed_home_environment": "borrowed_home",
    "canonical_distribution": "venv_integrity",
    "checkout_launcher": "kept_launcher_refresh",
    "child_python_argv": "child_interpreter",
    "cli_command_key": "plugins_declared_cli",
    "cmd_postinstall": "downstream_cli",
    "config_switch": "config_switches",
    "declared_cli_command_argv": "main_plugin_cli",
    "declared_cli_manifest_fingerprint": "plugins_declared_cli_cache",
    "declared_command_parser": "main_declared_parser",
    "discover_declared_cli_commands": "plugins_declared_cli",
    "ensure_base_profile_runtime_config": "base_profile_config",
    "ensure_manifest": "namespace_bootstrap",
    "env_updates": "namespace_bootstrap",
    "extend_environment": "extra_install",
    "flavor_python_downloads": "python_flavor",
    "guard_fork_history": "update_history",
    "has_fork_ancestry": "update_history",
    "import_tax_segments": "boot_clock",
    "install_gettext_find_memo": "gettext_find_memo",
    "install_registry_write_fence": "registry_write_fence",
    "install_registry_write_fence_if_requested": "registry_write_fence",
    "installed_launcher_interpreter": "gateway_windows_launcher",
    "inventory_history": "update_inventory_history",
    "is_hermes_cli_entrypoint": "profile_bootstrap",
    "is_read_only_invocation": "read_only_invocation",
    "launcher_interpreter": "gateway_windows_launcher",
    "launcher_spawned": "namespace_bootstrap",
    "layout": "namespace_bootstrap",
    "lender_install_state_dir": "dependency_borrow",
    "list_flag_or_absent": "flag_binding",
    "list_flag_or_empty": "flag_binding",
    "make_release_version": "version_info_cache",
    "mark_main_entered": "boot_clock",
    "mark_main_import_completed": "boot_clock",
    "mark_main_import_started": "boot_clock",
    "memoize_run_git": "version_info_cache",
    "missing_runtime_packages_for": "runtime_environment",
    "namespace_kind": "namespace_bootstrap",
    "namespace_origin": "namespace_bootstrap",
    "namespace_stamp": "namespace_bootstrap",
    "namespaces_dir": "namespace_bootstrap",
    "parse_cli_commands": "plugins_manifest_cli_commands",
    "preserve_update_tips": "update_history",
    "print_inventory_history": "update_inventory_history",
    "project_readonly_config": "config_switches",
    "read_active_record": "namespace_bootstrap",
    "read_declared_cli_cache": "plugins_declared_cli_cache",
    "readonly_config_scope": "config_read_scope",
    "readonly_section_scope": "config_read_scope",
    "record_bytecode_sweep_ms": "boot_clock",
    "record_harness_parser_ms": "boot_clock",
    "record_release": "version_info_cache",
    "refuse_sync_while_borrowing": "dependency_borrow",
    "relaunch_if_needed": "launch_relaunch",
    "remember_last_good_refs": "config_read_scope",
    "requested_origin": "namespace_bootstrap",
    "required_packages_for": "runtime_environment",
    "resolve_cli": "namespace_bootstrap",
    "retry_sync_on_sharing_violation": "uv_retry",
    "roster_names": "update_fleet_roster",
    "runtime_environment_status": "runtime_environment",
    "runtime_environment_status_scope": "runtime_environment",
    "sandbox_account": "namespace_bootstrap",
    "settle_owed_restart": "update_restart_truth",
    "single_winner_sweep": "bytecode_sweep",
    "utf8_stdout": "utf8_console",
    "validate_id": "namespace_bootstrap",
    "wait_for_slow_exit": "worker_exit",
    "widen_target_selection": "default_extras",
    "with_install_switches": "config_switches",
    "write_declared_cli_cache": "plugins_declared_cli_cache",
    "write_task_script_or_warn": "gateway_windows_launcher",
    "write_tty_windows": "windows_console",
}

# public name -> the owning module's own name for it, where the door names it differently.
_RENAMED: dict[str, str] = {
    "PM_EXTRA_FOR_DISTRIBUTION": "_PM_EXTRA_FOR_DISTRIBUTION",
    "PROVIDER_MODE_PACKAGE_REQUIREMENTS": "_PROVIDER_MODE_PACKAGE_REQUIREMENTS",
    "PROVIDER_PACKAGE_REQUIREMENTS": "_PROVIDER_PACKAGE_REQUIREMENTS",
    "assert_named_profile_wrapper_is_pinned": "_assert_named_profile_wrapper_is_pinned",
    "declared_cli_manifest_fingerprint": "manifest_fingerprint",
    "install_registry_write_fence": "install",
    "install_registry_write_fence_if_requested": "install_if_requested",
    "read_declared_cli_cache": "read_cache",
    "write_declared_cli_cache": "write_cache",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str):
    """Resolve a public name on its owning module at each access (PEP 562)."""
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    target = module if "." in module else f"{__name__}.{module}"
    # Bootstrap runs before dependency activation. Mobile boots only recover, even when
    # the desktop relaunch module is in the bundle's forced dependency set.
    if name == "relaunch_if_needed":
        mobile = sys.platform in {"android", "ios"}
        if mobile or (target not in sys.modules and importlib.util.find_spec(target) is None):
            raise ModuleNotFoundError(f"No module named {target!r}", name=target)
    return getattr(importlib.import_module(target), _RENAMED.get(name, name))


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
