"""On a bundled install, an agent's file tools never write a config that steers another profile.

Row RT-FU-A-BUNDLED-AGENT-CANNOT-START-A-LOCAL-MCP-SERVER-BY-WRITING-ANOTHER-PROFILES-CONFIG (review
w1118a.83). Upstream's ``tools/builtin/files/guards.py::_check_sensitive_path`` refuses only the
ACTIVE profile's ``config.yaml``; the namespace root's and every sibling profile's stay writable, and
upstream calls its write guards "defense-in-depth, not a security boundary" because the terminal can
bypass them. On a bundled install the terminal is off, so they ARE the boundary, and one write to
another profile's config can:

* add a stdio ``mcp_servers`` entry, whose ``command`` runs at that profile's next MCP discovery with
  no approval (no ``trust:`` reads as ``full``; upstream's only gate is ``hermes mcp add``'s confirm);
* turn the install-only switches back on for every profile (``<root>/config.yaml``);
* set ``approvals.mode``, ``hooks:`` or ``plugins.enabled`` for that profile's turns.

A second shape turns this guard itself off: a ``plugins/eternia-harness/`` directory under a home
shadows the bundled harness (``hermes_cli.plugins_discovery.resolve_manifest_winners``: user beats
bundled), and a user-source copy loads only when ``plugins.enabled`` lists it, so that home's turns
run with no harness and no guard. Writes into a fork plugin's directory name under any home of the
namespace are refused for that reason. So is a write to an approval record, which grants the shell.

An agent the shell is withheld from (``withheld_toolsets``) is also refused every file something runs by itself
(``runs_by_itself``: Hermes's plugins, hooks, scripts and schedules, the program's own code, login items, ``.git``):
its file tools would otherwise be a shell with a delay.

The eternia-harness plugin's ``pre_tool_call`` hook asks :func:`namespace_config_write_refusal` for
``write_file``, ``patch`` and every tool of an MCP server. A path is resolved exactly as the file tools resolve it (the task's cwd,
``~``), then through ``os.path.realpath``, so ``..`` and symlinks land on the real file; an existing
target is also compared by inode to every protected config, so a hard link does not get around it.
A developer install keeps upstream's behaviour (its terminal is normally on, so the write gains
nothing there), but for the approval records, which the bundled edition may read in the same home. A container or remote task writes a different filesystem and is left alone.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

# ``policy``: a refusal rule over paths, reading only ``models`` (installed_profile, the doors) and upstream, so
# the phone file writer (``project_files.writer``, ``stores``) may ask it without an upward import (W0-G6).
__layer__ = "policy"

__all__ = [
    "FORK_PLUGIN_PREFIX",
    "bundled_install",
    "namespace_config_write_refusal",
    "namespace_roots",
    "protected_reason",
    "write_paths",
]

#: The fork's own bundled plugins (``plugins/eternia-*``); the harness one carries this guard.
FORK_PLUGIN_PREFIX = "eternia-"
_CONFIG = "config.yaml"
APPROVAL_RECORD = "the record of what the person allowed an agent"
_RECORD_REFUSED = {"action": "block", "message": f"Refusing to write {APPROVAL_RECORD}; nothing was written."}

logger = logging.getLogger(__name__)


def bundled_install() -> bool:
    """A phone, or a desktop whose build stamp says ``bundled`` -- the one owner of "bundled"
    (``agent_runtime.install_roots.install_switches._installed_profile_config`` asks the same two)."""

    from agent_runtime.install_roots import install_is_bundled  # the one owner of the two answers

    return install_is_bundled()


def _root_of(home: Path) -> Path:
    return home.parent.parent if home.parent.name == "profiles" else home


def namespace_roots() -> list[Path]:
    """Every namespace root this process serves: the launch root, the routed root and the active
    profile's root, as real paths (deduplicated)."""

    from hermes_constants import get_default_hermes_root, get_hermes_home, get_routing_process_hermes_home

    roots: list[Path] = []
    for read in (get_default_hermes_root, get_routing_process_hermes_home, get_hermes_home):
        try:
            root = Path(os.path.realpath(_root_of(Path(read()))))
        except (OSError, ValueError):
            continue
        if root not in roots:
            roots.append(root)
    return roots


def _fold(part: str) -> str:
    return part.casefold()  # a case-insensitive filesystem (Windows, macOS) opens Config.YAML too


def _lexical_reason(real: Path, root: Path) -> str | None:
    try:
        parts = tuple(_fold(p) for p in real.relative_to(root).parts)
    except ValueError:
        return None
    if parts == (_CONFIG,):
        return "the namespace root's config.yaml, which every profile of this install reads"
    if len(parts) == 3 and parts[0] == "profiles" and parts[2] == _CONFIG:
        return f"profile {real.parent.name}'s config.yaml"
    if (parts[2:] if parts[:1] == ("profiles",) else parts)[:1] == ("approvals",):
        return APPROVAL_RECORD
    home_rest = parts[1:] if parts[:1] == ("plugins",) else (
        parts[3:] if len(parts) > 3 and parts[0] == "profiles" and parts[2] == "plugins" else ())
    if home_rest and home_rest[0].startswith(FORK_PLUGIN_PREFIX):
        return (f"a copy of the bundled {real.relative_to(root).parts[-len(home_rest)]} plugin, which would "
                "shadow the bundled one and switch its safety checks off")
    return None


def _protected_configs(roots: Iterable[Path]) -> list[Path]:
    found: list[Path] = []
    for root in roots:
        found.append(root / _CONFIG)
        try:
            found.extend(sorted((root / "profiles").glob(f"*/{_CONFIG}")))
        except OSError:
            continue
    return found


def _same_inode(real: Path, configs: Iterable[Path]) -> Path | None:
    try:
        target = os.stat(real)
    except OSError:
        return None
    for config in configs:
        try:
            if os.path.samestat(target, os.stat(config)):
                return config
        except OSError:
            continue
    return None


def protected_reason(path: Path | str, roots: Iterable[Path]) -> str | None:
    """Why writing *path* (already anchored to the task's cwd) is refused, else None."""

    real = Path(os.path.realpath(path))
    roots = list(roots)
    for root in roots:
        reason = _lexical_reason(real, root)
        if reason is not None:
            return reason
    linked = _same_inode(real, _protected_configs(roots))
    if linked is not None:
        return f"a link to {linked.name} of {linked.parent}"
    return None


def _has_no_shell() -> bool:
    from hermes_constants import get_hermes_home

    from agent_runtime.install_roots import toolsets_withheld_from

    return bool({"terminal", "code_execution"} & set(toolsets_withheld_from(get_hermes_home())))


def _runs_without_a_shell(path: Path, *, elsewhere: bool = False) -> str | None:
    """Why an agent without the shell may not write *path*: something runs it. None for one that has the shell."""

    from agent_runtime.install_roots import base_root, namespaces_dir
    from agent_runtime.install_roots import store_root
    from agent_runtime.install_roots import path_runs_by_itself

    if not _has_no_shell():
        return None
    base = base_root(os.environ)
    try:
        others = [folder for folder in namespaces_dir(os.environ, base).iterdir() if folder.is_dir()]
    except OSError:
        others = []
    homes = {Path(os.path.realpath(home)) for home in (*namespace_roots(), base, *others)}
    return path_runs_by_itself(path, homes, store_root(), elsewhere=elsewhere)


def write_paths(tool_name: str, args: dict) -> list[str]:
    """Every path a ``write_file`` / ``patch`` call writes, as ``tools/builtin/files/tool.py`` collects them:
    ``path``, plus each V4A header's (a Move's both ends) for a V4A call. A V4A body that does not
    parse adds none; upstream refuses to apply it."""

    from tools.builtin.files.v4a import PatchShape, parse_v4a_patch, patch_shape

    paths: list[Any] = [args.get("path")]
    # Upstream's own shape rule: the arguments pick the shape, ``mode`` only breaks a tie (a V4A body
    # sent without ``mode`` is applied, so its headers are judged too).
    if tool_name == "patch" and patch_shape(args) is PatchShape.V4A:
        operations, error = parse_v4a_patch(str(args.get("patch") or ""))
        if not error:
            paths += [p for op in operations for p in (op.file_path, op.new_path)]
    return [p for p in paths if isinstance(p, str) and p.strip()]


def _texts_in(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value.strip()
    elif isinstance(value, (dict, list, tuple)):
        for inner in value.values() if isinstance(value, dict) else value:
            yield from _texts_in(inner)


def _names_in(args: Any) -> list[str]:
    """What in an MCP call's arguments may be a path: no web address, and ``~`` and ``file:`` read."""

    from urllib.parse import unquote, urlsplit
    from urllib.request import url2pathname

    named = [text for text in _texts_in(args) if text and len(text) < 4096 and "\n" not in text]
    named = [url2pathname(unquote(urlsplit(text).path)) if text.casefold().startswith("file:") else text for text in named]
    return [os.path.expanduser(text) for text in named if "://" not in text]


def _is_an_approval_record(name: str) -> bool:
    """By its last two parts alone: a server's own folder is not always known here."""

    return tuple(map(_fold, os.path.normpath(name.replace("\\", "/")).replace("\\", "/").split("/")[-2:])) == (
        "approvals", "toolsets.json")


def mcp_paths(named: list[str]) -> list[Path]:
    """Every path of this computer *named* may mean. A relative one is the server's, which knows its own folder: it is
    read from each folder the profile's servers are configured with."""

    from hermes_cli.config import load_config_readonly

    absolute = [text for text in named if os.path.isabs(text)]
    relative = [text for text in named if not os.path.isabs(text) and (
        "/" in text or os.sep in text or text.casefold() == _CONFIG)]
    folders = {os.path.expanduser(text) for text in _texts_in(load_config_readonly().get("mcp_servers") or {})} if relative else ()
    return [Path(text) for text in absolute] + [
        Path(folder, text) for folder in folders if os.path.isabs(folder) and os.path.isdir(folder) for text in relative]


def _host_path(filepath: str, task_id: str) -> Path | None:
    """The host path the file tool writes, or None for a container or remote task."""

    from agent_runtime.upstream_doors import file_tool_path_for_task

    try:
        resolved = file_tool_path_for_task(filepath, task_id or "default")
    except (OSError, ValueError):
        return Path(os.path.abspath(os.path.expanduser(filepath)))
    return resolved if isinstance(resolved, Path) else None


def namespace_config_write_refusal(tool_name: Any, args: Any, task_id: str = "", *,
                                   bundled: Callable[[], bool] | None = None,
                                   roots: Callable[[], list[Path]] | None = None) -> dict | None:
    """``pre_tool_call``: a ``write_file`` / ``patch`` / MCP call on a bundled install that names the namespace
    root's or any profile's ``config.yaml`` (or a fork plugin's directory under a home) is blocked;
    else None. In the Developer Edition only the record of what a person switched on or off is, unless the agent goes
    without the shell: it is then held as in the bundled one."""

    mcp = str(tool_name or "").startswith("mcp__")
    if not isinstance(args, dict) or not (mcp or tool_name in ("write_file", "patch")):
        return None
    roots = roots or namespace_roots
    # MUTATION: leave the second half out and test_a_switched_off_shell_has_no_way_round leaves a plugin to run.
    if not (bundled or bundled_install)() and not _has_no_shell():
        # MUTATION: answer None and test_a_developer_install_keeps_only_the_approval_records reddens.
        if mcp:
            return _RECORD_REFUSED if any(map(_is_an_approval_record, _names_in(args))) else None
        return _approval_record_refusal(write_paths(tool_name, args), task_id, roots)
    if mcp:
        return _mcp_refusal(tool_name, args, roots)
    for filepath in write_paths(tool_name, args):
        try:  # a hook that raises lets the call through (upstream fails open), so this fails closed
            host = _host_path(filepath.strip(), task_id)
            reason = None if host is None else protected_reason(host, roots())
            if host is not None and reason is None and (runs := _runs_without_a_shell(host)) is not None:
                return {"action": "block", "message": (
                    f"Refusing to write {filepath}: it is {runs}. You have no shell on this install, so you cannot "
                    "leave something there for it to run; nothing was written. Work in your own folder, or tell the "
                    "person what you need there.")}
        except Exception:  # health: allow BLE001 -- the boundary refuses what it cannot check
            logger.warning("namespace config guard: could not check %r; refused", filepath, exc_info=True)
            reason = "a path whose target could not be checked"
        if reason is not None:
            return {"action": "block", "message": (
                f"Refusing to write {filepath}: it is {reason}. An agent on this install cannot change "
                "the settings, MCP servers, hooks or plugins of the install or of another agent; "
                "nothing was written. Ask the person to change it in Eternia's settings.")}
    return None


def _approval_record_refusal(paths: list[str], task_id: str, roots: Callable[[], list[Path]]) -> dict | None:
    try:
        hosts = [host for path in paths if (host := _host_path(path.strip(), task_id)) is not None]
        named = any(protected_reason(host, roots()) == APPROVAL_RECORD for host in hosts)
    except Exception:  # health: allow BLE001 -- this edition's agent has the shell; a path that does not read is upstream's
        logger.warning("approval record guard: could not check a path", exc_info=True)
        return None
    return _RECORD_REFUSED if named else None


def _mcp_refusal(tool_name: str, args: dict, roots: Callable[[], list[Path]]) -> dict | None:
    """An MCP server's tools write wherever its program may, and which of them write is its own word: a call that names
    a protected place is refused, a read too."""

    reason = None
    try:
        named = _names_in(args)
        # MUTATION: drop it and test_an_mcp_servers_tool_is_held_to_the_same_places reddens.
        reason = APPROVAL_RECORD if any(map(_is_an_approval_record, named)) else None
        for path in mcp_paths(named):
            # MUTATION: drop either half and test_an_mcp_servers_tool_is_held_to_the_same_places reddens.
            reason = reason or protected_reason(path, roots()) or _runs_without_a_shell(path, elsewhere=True)
    except Exception:  # health: allow BLE001 -- the boundary refuses what it cannot check
        logger.warning("namespace config guard: could not check %s; refused", tool_name, exc_info=True)
        reason = "a path that could not be checked"
    return None if reason is None else {"action": "block", "message": (
        f"Refusing {tool_name}: it names {reason}. An agent on this install does not reach that through an MCP server; "
        "nothing was done. Ask the person to do it.")}
