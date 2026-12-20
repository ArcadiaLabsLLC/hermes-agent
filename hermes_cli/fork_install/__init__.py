"""Installing, starting and updating Hermes: the fork's door (fork feature ``install-and-update``).

Upstream lines, ``pm``'s fork lines and other fork features reach this feature only through the
names below; topic modules import one another, never this facade.

Modules:

- ``boot_clock``: monotonic anchors that split the CLI's import tax into named boot segments.
- ``bytecode_sweep``: one sweeper per checkout change around upstream's launch-time bytecode sweep.
- ``profile_bootstrap``: who may run the CLI's pre-argparse profile bootstrap.
- ``registry_write_fence``: a fenced (sandboxed) process never writes the real Windows registry.
- ``launch_relaunch``: The launch's relaunch step: finishes a pending source update and re-enters the managed
  interpreter before dependencies activate.
- ``interpreter_abi``: Refuses to activate a dependency generation built for another Python version and names the
  interpreter to re-enter.
- ``child_interpreter``: the one builder of a child interpreter's leading argv.
- ``main_declared_parser``: the parser for an argv naming a manifest-declared plugin command.
- ``main_plugin_cli``: attaching one plugin-provided command, and the argv-named declared command
  first, importing only its own plugin.
- ``plugins_declared_cli``: the manifest-declared plugin CLI commands, scanned without importing any
  plugin, and their ``parent``-aware command key.
- ``plugins_manifest_cli_commands``: the parser of a plugin manifest's ``cli_commands`` entries.
- ``plugins_declared_cli_cache``: the fingerprint cache for the declared-command scan.
- ``read_only_invocation``: whether this process is a read-only CLI invocation that must leave its
  ``HERMES_HOME`` untouched (stdlib-only at import: ``hermes_constants`` reads it).
- ``gettext_find_memo``: ``gettext.find`` answers remembered for one CLI process.
- ``default_extras``: The Developer Edition's default extra set: upstream's ``all`` plus every provider SDK, read by
  setup and ``pm install``.
- ``dependency_borrow``: Lets a data root borrow another root's dependency environment read-only, and refuses syncs
  while borrowing.
- ``borrowed_home``: Finds the owner's committed environment when a checkout's launcher runs under a borrowed home
  with no install state of its own.
- ``python_flavor``: Picks which python-build-standalone build the package manager pins and downloads per target.
- ``worker_exit``: Lets a package-manager worker that already returned its result exit slowly without failing the
  request.
- ``utf8_console``: Prints the package manager's environment activation exports as UTF-8 on any console.
- ``downstream_cli``: The ``hermes postinstall`` handler: provisions Git Bash and extras through the package manager.
- ``postinstall_flags``: Declares the ``hermes postinstall`` subcommand's flags.
- ``install_method``: Stamps how this install was made, for downstream postinstall.
- ``path_setup``: Puts ``hermes`` on the user's PATH through a stable wrapper shim in one fixed folder.
- ``windows_env``: Adds a User-scope PATH entry in the Windows registry and broadcasts the change, without
  PowerShell.
- ``kept_launcher_refresh``: Rewrites a kept shared launcher so it keeps its interpreter but runs the current
  bootstrap script.
- ``gateway_windows_launcher``: Pins the named-profile Windows gateway wrapper and reads back the interpreter the
  installed launcher runs.
- ``gateway_launcher_check``: The Windows gateway launcher check upstream's ``hermes doctor`` runs first: fails when the
  launcher names an interpreter outside the Hermes environment.
- ``windows_console``: Writes terminal escapes to stdout on Windows, where there is no ``/dev/tty``.
- ``update_history``: Assesses a checkout's fork history and guards an update from rewriting a fork branch.
- ``update_inventory_history``: Shows, in ``hermes update --plan``, how a fork checkout's cached ``origin/main``
  relates to HEAD.
- ``update_fleet_roster``: Reads a gateway multiplexer's published roster for the update receipt, in either shape.
- ``version_info_cache``: Caches the git answers behind ``hermes`` version info per commit, so a process start
  spawns no git calls.
- ``base_profile_config``: the base profile settings provisioned by harness init.
- ``update_restart_truth``: an update whose gateway did not restart retries once and says so.
- ``desktop_secure_store``: the bundled desktop's process-start bind of the OS secure store and the
  move of old plaintext sign-ins into it.
- ``namespace_bootstrap``: ``HERMES_NAMESPACE`` / ``--namespace`` -> this CLI process's namespace, resolved
  before the app's modules import, by the id rules and layout of the install-roots door.
- ``qa_provider_pool``: the head home every QA namespace in one QA folder signs its providers in at.

The surface is served lazily (PEP 562) because ``hermes_bootstrap`` imports this package before
the dependency environment is verified: an eager import would pull every module above into the
first lines of every boot.
A name is looked up on its module at each access, so a test patches the module that owns it.
"""

import importlib
import importlib.util
import sys

# public name -> the module that owns it: a bare name is a module of this package, a dotted one is
# absolute. The single source of truth for __all__ and __getattr__ (``scripts/bundle_profile_closure.py``
# follows this table).
_EXPORTS: dict[str, str] = {
    "DEFAULT_EXTRAS": "default_extras",
    "_check_gateway_launcher_interpreter": "gateway_launcher_check",
    "check_gateway_launcher": "gateway_launcher_check",
    "GatewayWrapperNotPinned": "gateway_windows_launcher",
    "add_postinstall_arguments": "postinstall_flags",
    "apply_cli_namespace": "namespace_bootstrap",
    "assert_named_profile_wrapper_is_pinned": "gateway_windows_launcher",
    "assess_history": "update_history",
    "attach_declared_plugin_cli_command": "main_plugin_cli",
    "attach_plugin_cli_command": "main_plugin_cli",
    "bind_desktop_host_store_or_exit": "desktop_secure_store",
    "borrowed_checkout": "dependency_borrow",
    "borrowed_dependency_root": "dependency_borrow",
    "borrowed_home_environment": "borrowed_home",
    "checkout_launcher": "kept_launcher_refresh",
    "child_python_argv": "child_interpreter",
    "cli_command_key": "plugins_declared_cli",
    "cmd_postinstall": "downstream_cli",
    "declared_cli_command_argv": "main_plugin_cli",
    "declared_cli_manifest_fingerprint": "plugins_declared_cli_cache",
    "declared_command_parser": "main_declared_parser",
    "discover_declared_cli_commands": "plugins_declared_cli",
    "ensure_base_profile_runtime_config": "base_profile_config",
    "env_updates": "namespace_bootstrap",
    "flavor_python_downloads": "python_flavor",
    "guard_fork_history": "update_history",
    "has_fork_ancestry": "update_history",
    "boot_marks": "boot_clock",
    "BootMarkAlreadyRecorded": "boot_clock",
    "import_tax_segments": "boot_clock",
    "install_gettext_find_memo": "gettext_find_memo",
    "install_registry_write_fence": "registry_write_fence",
    "install_registry_write_fence_if_requested": "registry_write_fence",
    "installed_launcher_interpreter": "gateway_windows_launcher",
    "inventory_history": "update_inventory_history",
    "is_hermes_cli_entrypoint": "profile_bootstrap",
    "is_read_only_invocation": "read_only_invocation",
    "launcher_interpreter": "gateway_windows_launcher",
    "lender_install_state_dir": "dependency_borrow",
    "make_release_version": "version_info_cache",
    "mark_main_entered": "boot_clock",
    "mark_main_import_completed": "boot_clock",
    "mark_main_import_started": "boot_clock",
    "memoize_merged_release": "version_info_cache",
    "memoize_run_git": "version_info_cache",
    "parse_cli_commands": "plugins_manifest_cli_commands",
    "preserve_update_tips": "update_history",
    "print_inventory_history": "update_inventory_history",
    "read_declared_cli_cache": "plugins_declared_cli_cache",
    "record_bytecode_sweep_ms": "boot_clock",
    "record_harness_parser_ms": "boot_clock",
    "record_release": "version_info_cache",
    "refuse_sync_while_borrowing": "dependency_borrow",
    "relaunch_if_needed": "launch_relaunch",
    "resolve_cli": "namespace_bootstrap",
    "roster_names": "update_fleet_roster",
    "settle_owed_restart": "update_restart_truth",
    "single_winner_sweep": "bytecode_sweep",
    "utf8_stdout": "utf8_console",
    "wait_for_slow_exit": "worker_exit",
    "widen_target_selection": "default_extras",
    "write_declared_cli_cache": "plugins_declared_cli_cache",
    "write_task_script_or_warn": "gateway_windows_launcher",
    "write_tty_windows": "windows_console",
}

# public name -> the owning module's own name for it, where the door names it differently.
_RENAMED: dict[str, str] = {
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
