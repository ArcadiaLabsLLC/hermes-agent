"""Installing, starting and updating Hermes: the fork's door (fork feature ``install-and-update``).

Upstream lines, ``pm``'s fork lines and other fork features reach this feature only through the
names below; topic modules import one another, never this facade.

Modules:

- ``boot_clock``: monotonic anchors that split the CLI's import tax into named boot segments.
- ``profile_bootstrap``: who may run the CLI's pre-argparse profile bootstrap.
- ``registry_write_fence``: a fenced (sandboxed) process never writes the real Windows registry.
- ``launch_relaunch`` / ``interpreter_abi``: the launch's relaunch step, and never activating a
  dependency generation built for another Python.
- ``child_interpreter``: the one builder of a child interpreter's leading argv.
- ``main_declared_parser``: the parser for an argv naming a manifest-declared plugin command.
- ``plugins_declared_cli_cache``: the fingerprint cache for the declared-command scan.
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

The surface is served lazily (PEP 562) because ``hermes_bootstrap`` imports this package before
the dependency environment is verified: an eager import would pull every module above (and the
packages ``runtime_environment`` and ``venv_integrity`` read) into the first lines of every boot.
A name is looked up on its module at each access, so a test patches the module that owns it.
"""

import importlib

# public name -> (module, attribute): the single source of truth for __all__ and __getattr__.
_SURFACE: dict[str, tuple[str, str]] = {
    "DEFAULT_EXTRAS": ("default_extras", "DEFAULT_EXTRAS"),
    "GatewayWrapperNotPinned": ("gateway_windows_launcher", "GatewayWrapperNotPinned"),
    "PM_EXTRA_FOR_DISTRIBUTION": ("runtime_environment", "_PM_EXTRA_FOR_DISTRIBUTION"),
    "PROVIDER_MODE_PACKAGE_REQUIREMENTS": ("runtime_environment", "_PROVIDER_MODE_PACKAGE_REQUIREMENTS"),
    "PROVIDER_PACKAGE_REQUIREMENTS": ("runtime_environment", "_PROVIDER_PACKAGE_REQUIREMENTS"),
    "add_postinstall_arguments": ("postinstall_flags", "add_postinstall_arguments"),
    "assert_named_profile_wrapper_is_pinned": ("gateway_windows_launcher", "_assert_named_profile_wrapper_is_pinned"),
    "borrowed_checkout": ("dependency_borrow", "borrowed_checkout"),
    "borrowed_dependency_root": ("dependency_borrow", "borrowed_dependency_root"),
    "borrowed_home_environment": ("borrowed_home", "borrowed_home_environment"),
    "canonical_distribution": ("venv_integrity", "canonical_distribution"),
    "checkout_launcher": ("kept_launcher_refresh", "checkout_launcher"),
    "child_python_argv": ("child_interpreter", "child_python_argv"),
    "cmd_postinstall": ("downstream_cli", "cmd_postinstall"),
    "declared_command_parser": ("main_declared_parser", "declared_command_parser"),
    "declared_cli_manifest_fingerprint": ("plugins_declared_cli_cache", "manifest_fingerprint"),
    "extend_environment": ("extra_install", "extend_environment"),
    "flavor_python_downloads": ("python_flavor", "flavor_python_downloads"),
    "guard_fork_history": ("update_history", "guard_fork_history"),
    "has_fork_ancestry": ("update_history", "has_fork_ancestry"),
    "import_tax_segments": ("boot_clock", "import_tax_segments"),
    "install_gettext_find_memo": ("gettext_find_memo", "install_gettext_find_memo"),
    "install_registry_write_fence": ("registry_write_fence", "install"),
    "install_registry_write_fence_if_requested": ("registry_write_fence", "install_if_requested"),
    "installed_launcher_interpreter": ("gateway_windows_launcher", "installed_launcher_interpreter"),
    "inventory_history": ("update_inventory_history", "inventory_history"),
    "is_hermes_cli_entrypoint": ("profile_bootstrap", "is_hermes_cli_entrypoint"),
    "launcher_interpreter": ("gateway_windows_launcher", "launcher_interpreter"),
    "lender_install_state_dir": ("dependency_borrow", "lender_install_state_dir"),
    "list_flag_or_absent": ("flag_binding", "list_flag_or_absent"),
    "list_flag_or_empty": ("flag_binding", "list_flag_or_empty"),
    "make_release_version": ("version_info_cache", "make_release_version"),
    "mark_main_entered": ("boot_clock", "mark_main_entered"),
    "mark_main_import_completed": ("boot_clock", "mark_main_import_completed"),
    "mark_main_import_started": ("boot_clock", "mark_main_import_started"),
    "memoize_run_git": ("version_info_cache", "memoize_run_git"),
    "missing_runtime_packages_for": ("runtime_environment", "missing_runtime_packages_for"),
    "print_inventory_history": ("update_inventory_history", "print_inventory_history"),
    "project_readonly_config": ("config_read_scope", "project_readonly_config"),
    "read_declared_cli_cache": ("plugins_declared_cli_cache", "read_cache"),
    "readonly_config_scope": ("config_read_scope", "readonly_config_scope"),
    "readonly_section_scope": ("config_read_scope", "readonly_section_scope"),
    "record_bytecode_sweep_ms": ("boot_clock", "record_bytecode_sweep_ms"),
    "record_harness_parser_ms": ("boot_clock", "record_harness_parser_ms"),
    "record_release": ("version_info_cache", "record_release"),
    "refuse_sync_while_borrowing": ("dependency_borrow", "refuse_sync_while_borrowing"),
    "relaunch_if_needed": ("launch_relaunch", "relaunch_if_needed"),
    "remember_last_good_refs": ("config_read_scope", "remember_last_good_refs"),
    "required_packages_for": ("runtime_environment", "required_packages_for"),
    "retry_sync_on_sharing_violation": ("uv_retry", "retry_sync_on_sharing_violation"),
    "roster_names": ("update_fleet_roster", "roster_names"),
    "runtime_environment_status": ("runtime_environment", "runtime_environment_status"),
    "runtime_environment_status_scope": ("runtime_environment", "runtime_environment_status_scope"),
    "utf8_stdout": ("utf8_console", "utf8_stdout"),
    "wait_for_slow_exit": ("worker_exit", "wait_for_slow_exit"),
    "widen_target_selection": ("default_extras", "widen_target_selection"),
    "write_declared_cli_cache": ("plugins_declared_cli_cache", "write_cache"),
    "write_task_script_or_warn": ("gateway_windows_launcher", "write_task_script_or_warn"),
    "write_tty_windows": ("windows_console", "write_tty_windows"),
}

__all__ = sorted(_SURFACE)


def __getattr__(name: str):
    """Resolve a public name on its owning module at each access (PEP 562)."""
    owner = _SURFACE.get(name)
    if owner is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module, attribute = owner
    return getattr(importlib.import_module(f"{__name__}.{module}"), attribute)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
