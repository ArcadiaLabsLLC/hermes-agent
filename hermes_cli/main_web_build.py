"""Dashboard build freshness/serialization and checkout bytecode sweep.

Split out of ``hermes_cli/main.py``. Names that still live in main (``PROJECT_ROOT``, ...)
are imported lazily inside the functions that use them (avoids an import cycle).
"""

import logging
import os
import subprocess
import sys

from pathlib import Path

# Log-record parity with the origin module.
logger = logging.getLogger("hermes_cli.main")

# Checkout fingerprint the bytecode cache was last validated against. Lives next
# to the checkout (NOT in HERMES_HOME): __pycache__ is per-checkout state shared
# by every profile.
_BYTECODE_FINGERPRINT_FILE = ".bytecode-fingerprint"


from hermes_cli._bytecode_sweep import _record_bytecode_fingerprint


def _recorded_bytecode_fingerprint(root: Path) -> str:
    try:
        return (root / _BYTECODE_FINGERPRINT_FILE).read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""


def _prune_dropped_directories(root: Path, recorded_fingerprint: str) -> int:
    """Remove the directories left empty by files the checkout dropped since ``recorded_fingerprint``.

    Git deletes a dropped file but keeps its directory while ``__pycache__`` is in it, and the
    bytecode sweep then leaves it empty. An empty directory at an old package path imports as an
    empty namespace package and hides the package's new location. Run after the bytecode sweep.
    Only empty directories are removed (``rmdir``), never one reached through a symlink, so one
    holding any other file stays. Returns the number removed; nothing is removed when the recorded
    commit is unknown or no longer in the repository. Raises ``OSError`` when git cannot list the
    dropped files, so the caller keeps the old fingerprint and the next sweep retries.
    """
    from hermes_cli._early_recovery import is_object_id
    from hermes_cli._subprocess_compat import _git_argv0_unusable, windows_hide_flags

    since = recorded_fingerprint.rpartition(":")[2]
    if not is_object_id(since) or _git_argv0_unusable(["git"]):
        # macOS's CLT stub fails every call (the "commit is gone" answer below) and opens Apple's
        # install dialog when launched; raising instead would clear __pycache__ on every launch.
        return 0
    git = ["git", "-C", str(root)]
    try:
        known = subprocess.run([*git, "cat-file", "-e", f"{since}^{{commit}}"], capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=60, creationflags=windows_hide_flags(), check=False)
        if known.returncode != 0:
            return 0  # the recorded commit is gone (gc, re-clone): nothing to diff against, ever
        listed = subprocess.run(
            [*git, "diff", "--name-only", "--no-renames", "--diff-filter=D", "-z", since, "HEAD"],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
            creationflags=windows_hide_flags(), check=False)
    except subprocess.SubprocessError as exc:
        raise OSError(f"could not list the files dropped since {since[:10]}: {exc}") from exc
    if listed.returncode != 0:
        raise OSError(f"could not list the files dropped since {since[:10]}: git exited {listed.returncode}")
    real_root = root.resolve()
    directories = {parent for name in os.fsdecode(listed.stdout).split("\0") if name
                   for parent in (root / name).parents if parent != root and parent.is_relative_to(root)}
    removed = 0
    for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        try:
            if directory.resolve() == real_root / directory.relative_to(root):
                directory.rmdir()
                removed += 1
        except OSError:
            pass
    return removed


from hermes_cli._bytecode_sweep import _sweep_stale_bytecode_if_checkout_changed


def _web_project_root(web_dir: Path) -> Path:
    """Repo root for a frontend dir (``web/`` or ``apps/<name>/``)."""
    return web_dir.parent.parent if web_dir.parent.name == "apps" else web_dir.parent


def _web_dist_dir(web_dir: Path) -> Path:
    """Vite outputs to ``hermes_cli/web_dist/`` (vite.config.ts outDir), NOT ``web/dist/``."""
    return _web_project_root(web_dir) / "hermes_cli" / "web_dist"


def _web_ui_build_needed(web_dir: Path) -> bool:
    from hermes_cli.source_build import source_product_current

    return not source_product_current(_web_project_root(web_dir), "web", _web_dist_dir(web_dir))


def _write_web_ui_build_stamp(project_root: Path, web_dir: Path) -> None:
    """Historical updater entrypoint; current builders publish their own receipts."""
    from hermes_cli._old_updater import stop_historical_updater
    stop_historical_updater("hermes_cli.main_web_build._write_web_ui_build_stamp")


def _console_print(text: str) -> None:
    """print() that survives cp1252-style consoles (arrow/check glyphs) via errors="replace"."""
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(encoding, errors="replace").decode(encoding, errors="replace"))


def _run_with_idle_timeout(
    cmd: list[str], cwd: Path, *, idle_timeout_seconds: int = 180, indent: str = "    ",
    env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Stop an old updater instead of running the retired build path."""
    from hermes_cli._old_updater import stop_historical_updater
    stop_historical_updater("hermes_cli.main_web_build._run_with_idle_timeout")


def _nixos_build_env() -> dict[str, str] | None:
    """Stop an old updater instead of running the retired build path."""
    from hermes_cli._old_updater import stop_historical_updater
    stop_historical_updater("hermes_cli.main_web_build._nixos_build_env")


def _run_npm_install_deterministic(
    npm: str, cwd: Path, *, extra_args: tuple[str, ...] = (), capture_output: bool = True,
    env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Stop an old updater instead of running the retired build path."""
    from hermes_cli._old_updater import stop_historical_updater
    stop_historical_updater("hermes_cli.main_web_build._run_npm_install_deterministic")


def _build_web_ui(web_dir: Path, *, fatal: bool = False) -> bool:
    """Serialize dashboard rebuilds, checking freshness only after acquiring the lock."""
    from hermes_cli.runtime_state import _lock

    if not (web_dir / "package.json").exists():
        return True
    try:
        with (_web_project_root(web_dir) / ".web_ui_build.lock").open("ab") as lock_file:
            _lock(lock_file.fileno(), wait=True)
            return _do_build_web_ui(web_dir, fatal=fatal)
    except OSError as exc:
        _console_print(f"  ✗ Could not lock the web UI build: {exc}")
        return False


def _do_build_web_ui(web_dir: Path, *, fatal: bool = False) -> bool:
    """Build stale dashboard sources; failure is never reported as a usable build."""
    from hermes_cli.source_build import build_source_web, prepare_launch_dependencies, source_build_env

    if not (web_dir / "package.json").exists() or not _web_ui_build_needed(web_dir):
        return True
    project_root = _web_project_root(web_dir)
    _console_print("→ Building web UI...")
    try:
        env = source_build_env()
        prepare_launch_dependencies(project_root, env=env)
        build_source_web(project_root, env=env)
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        _console_print(f"  {'✗' if fatal else '⚠'} Web UI build failed: {exc}")
        return False
    _console_print("  ✓ Web UI built")
    return True
