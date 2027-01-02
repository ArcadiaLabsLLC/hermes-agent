"""Upstream install and update operations, resolved at call time.

The update parent loads this module and resolves the checkout root before moving
the tree. That first call loads update_cmd and its pre-swap completion transport.
Keep the live main lookups through upstream's _m(), including its frozen backup
and desktop hooks. The command owns admission, locking and the reviewed pins.

Startup checks import main directly to avoid loading update_cmd during boot.

Hook-PR rows:
- ``FH-UP-THE-CLI-PUBLISHES-ITS-CHECKOUT-FINGERPRINT-AND-PROVIDER-SETUP-CHECK``
- ``FH-UP-LAUNCHERS-PUBLISH-THEIR-INTERPRETER-AND-BOOTSTRAP-SCRIPT``
- ``FH-UP-THE-UPDATER-PUBLISHES-ITS-CHECKOUT-BACKUP-PAUSE-AND-COMPLETION-OPERATIONS``.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from subprocess import CompletedProcess

__layer__ = "models"
__all__ = [
    "checkout_revision_fingerprint",
    "drop_emptied_directories",
    "has_configured_provider",
    "is_serve_unit",
    "kept_launcher_interpreter",
    "known_browsers",
    "launcher_bootstrap_script",
    "update_backup_outcome",
    "update_base_git_cmd",
    "update_begin_receipt_and_plan",
    "update_checkout_move",
    "update_complete_source",
    "update_desktop_present",
    "update_git_operation_in_progress",
    "update_git_run",
    "update_interrupted_pull_marker",
    "update_is_object_id",
    "update_map_ssl_cert_file",
    "update_pause_gateways",
    "update_pre_move_backup",
    "update_project_root",
    "update_refuse_before_commit_point",
    "update_resolve_options",
    "update_resume_paused_gateways",
    "update_snapshot_stage",
    "update_source_completion_request",
]


def update_project_root() -> Path:
    from hermes_cli.update_cmd import _m

    return _m().PROJECT_ROOT


def update_git_operation_in_progress(root: Path) -> str | None:
    from hermes_cli._early_recovery import git_operation_in_progress

    return git_operation_in_progress(root)


def update_interrupted_pull_marker(root: Path) -> Path:
    from hermes_cli._early_recovery import interrupted_pull_marker

    return interrupted_pull_marker(root)


def update_is_object_id(value: str) -> bool:
    from hermes_cli._early_recovery import is_object_id

    return is_object_id(value)


def update_base_git_cmd() -> list[str]:
    from hermes_cli.update_cmd import _base_git_cmd

    return _base_git_cmd()


def update_git_run(git: list[str], args: list[str], root: Path, *, network: bool) -> CompletedProcess[str]:
    from hermes_cli.update_cmd import _git_run

    return _git_run(git, args, root, network=network)


def update_map_ssl_cert_file(git: list[str]) -> None:
    from hermes_cli.update_cmd import _map_ssl_cert_file_for_git

    _map_ssl_cert_file_for_git(git)


def update_resolve_options(args, gateway_mode: bool):
    from hermes_cli.update_cmd import _resolve_update_options

    return _resolve_update_options(args, gateway_mode)


def update_refuse_before_commit_point(git: list[str], target: str, paused: dict | None) -> None:
    from hermes_cli.update_cmd import _refuse_before_commit_point

    _refuse_before_commit_point(git, target, paused)


def update_begin_receipt_and_plan(args):
    from hermes_cli.update_cmd import _begin_update_receipt_and_plan

    return _begin_update_receipt_and_plan(args)


def update_pre_move_backup(args) -> str | None:
    from hermes_cli.update_cmd import _m

    return _m()._run_pre_update_backup(args)


def update_backup_outcome(args, snapshot: str | None) -> None:
    from hermes_cli.update_cmd import _record_pre_update_backup_outcome

    _record_pre_update_backup_outcome(args, snapshot)


def update_snapshot_stage(args, snapshot: str | None) -> None:
    from hermes_cli.update_cmd import _record_snapshot_stage

    _record_snapshot_stage(args, snapshot)


def update_desktop_present(desktop_dir: Path) -> bool:
    """Probe in upstream order, stopping at the first installed desktop."""
    from hermes_cli.update_cmd import _m

    main = _m()
    return (main._desktop_packaged_executable(desktop_dir) is not None
            or main._desktop_dist_exists(desktop_dir) or bool(main._installed_desktop_apps()))


def update_pause_gateways(opts) -> dict | None:
    from hermes_cli.update_cmd import _pause_gateways_for_update

    return _pause_gateways_for_update(opts)


def update_source_completion_request(opts, plan, snapshot: str | None, paused: dict | None,
                                     desktop: bool, gateway_mode: bool) -> dict:
    from hermes_cli.update_cmd import _source_completion_request

    return _source_completion_request(opts, plan, snapshot, paused, desktop, gateway_mode)


def update_checkout_move(paused: dict | None, target: str) -> AbstractContextManager[dict]:
    """Return the native context so its entry precedes Git and its exit sees any failure."""
    from hermes_cli.update_cmd_pause_gate import _checkout_move

    return _checkout_move(paused, target)


def update_complete_source(request: dict) -> None:
    from hermes_cli.update_cmd import _complete_source_update

    _complete_source_update(request)


def update_resume_paused_gateways(paused: dict | None, request: dict | None) -> None:
    from hermes_cli.update_cmd import _resume_paused_gateways_at_exit

    _resume_paused_gateways_at_exit(paused, request)


def checkout_revision_fingerprint(root: Path) -> str | None:
    """Read the startup fingerprint without loading the source updater."""
    from hermes_cli.main import _read_git_revision_fingerprint

    return _read_git_revision_fingerprint(root)


def drop_emptied_directories(root: Path, recorded_fingerprint: str) -> int:
    """Remove the folders left empty by files the checkout dropped since *recorded_fingerprint*."""
    from hermes_cli.main_web_build import _prune_dropped_directories

    return _prune_dropped_directories(root, recorded_fingerprint)


def known_browsers() -> tuple:
    """The browsers Hermes can drive, each with its usual folders on Windows (``win_install``)."""
    from hermes_cli.browser_connect import _BROWSERS

    return _BROWSERS


def has_configured_provider() -> bool:
    """Use the CLI's normal post-install provider scope."""
    from hermes_cli.main import _has_any_provider_configured

    return _has_any_provider_configured()


def is_serve_unit(name: object) -> bool:
    """Use fleet verification's exact serve and dashboard unit rule."""
    from hermes_cli.update_cmd_fleet_verify import _is_serve_unit

    return _is_serve_unit(name)


def kept_launcher_interpreter(target: Path) -> Path | None:
    """Return the interpreter already bound to a kept command."""
    from hermes_cli._launchers import _launcher_python

    return _launcher_python(target)


def launcher_bootstrap_script(name: str, root: Path) -> str:
    """Build the current bootstrap with no pinned site-packages directory."""
    from hermes_cli._launchers import _launcher_script

    return _launcher_script(name, root, None)
