"""Installing Hermes: the fork's door (fork feature ``hermes-install``).

Installing Hermes on this machine: the ``hermes postinstall`` step, its PATH shim and Windows environment,
the launchers it pins, the default extras and the package manager's small fork seams. Upstream lines, ``pm``'s
fork lines and other fork features reach this feature only through the names below; topic modules import one
another, never this door.

Modules:

- ``default_extras``: The Developer Edition's default extra set: upstream's ``all`` plus every provider SDK, read by
  setup and ``pm install``.
- ``python_flavor``: Picks which python-build-standalone build the package manager pins and downloads per target.
- ``worker_exit``: Lets a package-manager worker that already returned its result exit slowly without failing the
  request.
- ``uv_retry``: Re-runs a ``uv`` call that failed only on a Windows sharing violation.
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
- ``base_profile_config``: the base profile settings provisioned by harness init.

The surface is served lazily (PEP 562): ``pm``'s fork lines reach this door before the dependency
environment is verified, so a name imports only its own module. A name is looked up on its module at
each access, so a test patches the module that owns it.
"""

import importlib

# public name -> the module of this package that owns it; the single source of truth for __all__.
_EXPORTS: dict[str, str] = {
    "_check_gateway_launcher_interpreter": "gateway_launcher_check",
    "add_postinstall_arguments": "postinstall_flags",
    "assert_named_profile_wrapper_is_pinned": "gateway_windows_launcher",
    "check_gateway_launcher": "gateway_launcher_check",
    "checkout_launcher": "kept_launcher_refresh",
    "cmd_postinstall": "downstream_cli",
    "DEFAULT_EXTRAS": "default_extras",
    "ensure_base_profile_runtime_config": "base_profile_config",
    "flavor_python_downloads": "python_flavor",
    "GatewayWrapperNotPinned": "gateway_windows_launcher",
    "installed_launcher_interpreter": "gateway_windows_launcher",
    "launcher_interpreter": "gateway_windows_launcher",
    "retry_sync_on_sharing_violation": "uv_retry",
    "utf8_stdout": "utf8_console",
    "wait_for_slow_exit": "worker_exit",
    "widen_target_selection": "default_extras",
    "write_task_script_or_warn": "gateway_windows_launcher",
}

# public name -> the owning module's own name for it, where the door names it differently.
_RENAMED: dict[str, str] = {
    "assert_named_profile_wrapper_is_pinned": "_assert_named_profile_wrapper_is_pinned",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str):
    """Resolve a public name on its owning module at each access (PEP 562)."""
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(f"{__name__}.{_EXPORTS[name]}"), _RENAMED.get(name, name))


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
