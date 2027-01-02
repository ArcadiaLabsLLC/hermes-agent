"""What the hermes command does before it runs a command: the fork's door (fork feature ``command-start``).

Upstream lines, ``pm``'s fork lines and other fork features reach this feature only through the
names below; topic modules import one another, never this facade.

Modules:

- ``boot_clock``: monotonic anchors that split the CLI's import tax into named boot segments.
- ``bytecode_sweep``: a start after another commit removes only what was compiled from changed files; its time.
- ``profile_bootstrap``: who may run the CLI's pre-argparse profile bootstrap.
- ``registry_write_fence``: a fenced (sandboxed) process never writes the real Windows registry.
- ``launch_relaunch``: The launch's relaunch step: finishes a pending source update and re-enters the managed
  interpreter before dependencies activate.
- ``interpreter_abi``: Refuses to activate a dependency generation built for another Python version and names the
  interpreter to re-enter.
- ``own_code_compiled``: an install and an update end by compiling Hermes' own code, on Windows too.
- ``child_interpreter``: the one builder of a child interpreter's leading argv.
- ``around_upstream``: what Eternia adds around upstream's own functions, most of it for key files in the computer's store.
- ``manifests_parsed_once``: a plugin's manifest is parsed once a process, not once more for each agent.
- ``modules_looked_for_once``: Python looks at the disk about once for each module a start loads.
- ``places_asked_once``: where the program and the agents' homes really lie is worked out once a start.
- ``own_computer_dial``: on Windows a dial of this computer where nobody listens is over in a quarter of a second.
- ``main_declared_parser``: the parser for an argv naming a manifest-declared plugin command.
- ``main_plugin_cli``: attaching one plugin-provided command, and the argv-named declared command
  first, importing only its own plugin.
- ``plugins_declared_cli``: the manifest-declared plugin CLI commands, scanned without importing any
  plugin, and their ``parent``-aware command key.
- ``shipped_plugins``: the bundled edition runs only the plugins and hooks that come with it.
- ``starts_itself``: the bundled edition starts itself, never a ``hermes`` found on PATH.
- ``start_without_sweeps``: a chat owner and the Eternia service start without Python's memory sweeps.
- ``start_watch``: times what a chat owner's start does inside upstream's own functions, for Insights.
- ``wait_watch``: what such a recorded start waits for: files, folders, connections, programs, pauses.
- ``spent``: what the process and the calling thread computed so far, for the steps of a start.
- ``load_watch``: what each module costs when it loads, where Eternia records a start; else it is not imported.
- ``plugins_manifest_cli_commands``: the parser of a plugin manifest's ``cli_commands`` entries.
- ``plugins_declared_cli_cache``: the fingerprint cache for the declared-command scan.
- ``read_only_invocation``: whether this process is a read-only CLI invocation that must leave its
  ``HERMES_HOME`` untouched (stdlib-only at import: ``hermes_constants`` reads it).
- ``gettext_find_memo``: ``gettext.find`` answers remembered for one CLI process.
- ``dependency_borrow``: Lets a data root borrow another root's dependency environment read-only, and refuses syncs
  while borrowing.
- ``windows_console``: Writes terminal escapes to stdout on Windows, where there is no ``/dev/tty``.
- ``version_info_cache``: Caches the git answers behind ``hermes`` version info per commit, so a process start
  spawns no git calls.
- ``desktop_secure_store``: the bundled desktop's process-start bind of the OS secure store.
- ``secure_store_move``: the agent service takes its namespace's key files into Windows' store and keeps them in order
  there, and starts an empty store on the person's word.
- ``namespace_bootstrap``: ``HERMES_NAMESPACE`` / ``--namespace`` -> this CLI process's namespace, resolved
  before the app's modules import, by the id rules and layout of the install-roots door.

The surface is served lazily (PEP 562) because ``hermes_bootstrap`` imports this package before
the dependency environment is verified: an eager import would pull every module above into the
first lines of every boot.
A name is looked up on its module at each access, so a test patches the module that owns it.
"""

import importlib
import importlib.util
import os
import sys

# public name -> the module that owns it: a bare name is a module of this package, a dotted one is
# absolute. The single source of truth for __all__ and __getattr__ (``scripts/bundle_profile_closure.py``
# follows this table).
_EXPORTS: dict[str, str] = {
    "apply_cli_namespace": "namespace_bootstrap",
    "attach_declared_plugin_cli_command": "main_plugin_cli",
    "attach_plugin_cli_command": "main_plugin_cli",
    "bind_desktop_host_store_or_exit": "desktop_secure_store",
    "keep_the_key_files": "secure_store_move",
    "kept_in_store": "desktop_secure_store",
    "start_keys_over": "secure_store_move",
    "borrowed_checkout": "dependency_borrow",
    "borrowed_dependency_root": "dependency_borrow",
    "child_python_argv": "child_interpreter",
    "cli_command_key": "plugins_declared_cli",
    "compile_ahead": "own_code_compiled",
    "declared_cli_command_argv": "main_plugin_cli",
    "declared_cli_manifest_fingerprint": "plugins_declared_cli_cache",
    "declared_command_parser": "main_declared_parser",
    "discover_declared_cli_commands": "plugins_declared_cli",
    "env_updates": "namespace_bootstrap",
    "boot_marks": "boot_clock",
    "BootMarkAlreadyRecorded": "boot_clock",
    "import_tax_segments": "boot_clock",
    "hold_to_shipped_plugins": "shipped_plugins",
    "install_gettext_find_memo": "gettext_find_memo",
    "install_registry_write_fence": "registry_write_fence",
    "install_registry_write_fence_if_requested": "registry_write_fence",
    "is_hermes_cli_entrypoint": "profile_bootstrap",
    "is_read_only_invocation": "read_only_invocation",
    "lender_install_state_dir": "dependency_borrow",
    "make_release_version": "version_info_cache",
    "mark_main_entered": "boot_clock",
    "mark_main_import_completed": "boot_clock",
    "mark_main_import_started": "boot_clock",
    "memoize_merged_release": "version_info_cache",
    "memoize_run_git": "version_info_cache",
    "parse_cli_commands": "plugins_manifest_cli_commands",
    "read_declared_cli_cache": "plugins_declared_cli_cache",
    "record_bytecode_sweep_ms": "boot_clock",
    "record_harness_parser_ms": "boot_clock",
    "record_release": "version_info_cache",
    "refuse_sync_while_borrowing": "dependency_borrow",
    "relaunch_if_needed": "launch_relaunch",
    "resolve_cli": "namespace_bootstrap",
    "single_winner_sweep": "bytecode_sweep",
    "watch_the_start": "start_watch",
    "what_loading_cost": "load_watch",
    "write_declared_cli_cache": "plugins_declared_cli_cache",
    "write_tty_windows": "windows_console",
}

# public name -> the owning module's own name for it, where the door names it differently.
_RENAMED: dict[str, str] = {
    "start_keys_over": "start_over",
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


# Eternia asks it of this program alone, to keep no columns for the marks under a line of an error report (3 MB). What an
# agent runs in its terminal keeps them.
# MUTATION: leave it and test_what_hermes_starts_keeps_the_marks_of_its_error_reports reddens.
os.environ.pop("PYTHONNODEBUGRANGES", None)

if "HERMES_RECORD_LOADS" in os.environ:  # before the program's own packages load
    from hermes_cli.fork_install.load_watch import record_if_asked

    record_if_asked(os.environ, sys.argv)
