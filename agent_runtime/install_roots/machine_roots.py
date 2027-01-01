"""Machine-local root registry: the absolute local path each logical root names on this machine.

Why this exists
---------------
Profile ``config.yaml`` files reference on-disk locations of *other* checkouts —
the EterniaLauncher repo, the backend repo, a helper script inside one of them.
Stored as absolute paths (``X:\\Unreal Engine\\...``) those entries are unusable
on a second machine and on any non-Windows OS. Storing them *relative to the
Hermes install* does not help: the relative distance between the Hermes home and
an unrelated checkout is MORE machine-specific, not less.

The portable shape is the split the harness already uses for MCP capability vs.
MCP binding (persona ``required_mcp_servers`` is the portable capability;
``mcp_servers.<name>.command`` is the machine binding):

* the CONFIG names a LOGICAL root plus a repo-relative tail —
  ``${roots.eternia_launcher}/tool/.../stagec_qa_mcp_server${exe_suffix}``.
  That text is byte-identical on every machine and is what realm sync carries.
* THIS MACHINE binds each logical root to an absolute local path in
  ``machine_roots.json`` — a registry that is never synced (it is hard-excluded
  from realm sync exactly like ``auth.json`` and ``state.db``).
"""

from __future__ import annotations

import functools
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import read_once
from hermes_constants import get_default_hermes_root, get_hermes_home

from .former_roots import path_here
from .root_issues import ISSUE_INVALID_REGISTRY, ISSUE_UNBOUND_ROOT, PathTokenIssue, set_root_command

__layer__ = "models"

__all__ = [
    "MACHINE_ROOTS_FILENAME",
    "MACHINE_ROOTS_SCHEMA_VERSION",
    "ROOT_NAME_RE",
    "MachineRootError",
    "MachineRoots",
    "load_machine_roots",
    "machine_roots_registry_paths",
    "write_machine_roots",
]


MACHINE_ROOTS_FILENAME = "machine_roots.json"
#: The one file shape: ``config_roots`` (what ``${roots.<name>}`` expands to) and ``slot_folders``
#: (``{workspace: {slot: path}}``). A file in an older shape (``roots`` / ``workspace_roots``) is refused with a
#: re-set hint, never read or mirrored (no-legacy rule).
MACHINE_ROOTS_SCHEMA_VERSION = 3

ROOT_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


class MachineRootError(RuntimeError):
    """Raised by the strict expansion form when a path token cannot resolve."""

    def __init__(self, issues: list[PathTokenIssue]):
        self.issues = list(issues)
        super().__init__("; ".join(issue.summary for issue in self.issues) or "path token unresolved")

    @property
    def code(self) -> str:
        return self.issues[0].code if self.issues else ISSUE_UNBOUND_ROOT

    @property
    def summary(self) -> str:
        return "; ".join(issue.summary for issue in self.issues) or "path token unresolved"

    @property
    def fix_hint(self) -> str:
        return self.issues[0].fix_hint if self.issues else ""

    def rows(self) -> list[dict[str, Any]]:
        return [issue.row() for issue in self.issues]


@dataclass(frozen=True, slots=True)
class MachineRoots:
    """The resolved logical-root -> absolute-local-path bindings for this machine."""

    roots: dict[str, str] = dataclass_field(default_factory=dict)
    sources: tuple[str, ...] = ()
    issues: tuple[PathTokenIssue, ...] = ()
    #: A slot's machine fill PER WORKSPACE (file key ``slot_folders``): ``{workspace_id: {slot: abs path}}``.
    #: The ``${roots.<name>}`` expansion reads it only for a name ``roots`` (``config_roots``) lacks.
    workspace_roots: Mapping[str, Mapping[str, str]] = dataclass_field(default_factory=dict)

    def get(self, name: str) -> Path | None:
        raw = self.roots.get(name)
        return Path(raw) if raw else None

    def workspace_root(self, workspace_id: str, slot: str) -> Path | None:
        raw = (self.workspace_roots.get(workspace_id) or {}).get(slot)
        return Path(raw) if raw else None

    def slot_folder_bindings(self, name: str) -> dict[str, str]:
        """``{workspace: path}`` for every workspace whose slot ``name`` is bound here."""

        return {ws: str(slots[name]) for ws, slots in sorted(self.workspace_roots.items()) if slots.get(name)}

    def names(self) -> list[str]:
        return sorted(self.roots)

    def row(self) -> dict[str, Any]:
        return {
            "schema_version": MACHINE_ROOTS_SCHEMA_VERSION,
            "roots": {name: self.roots[name] for name in sorted(self.roots)},
            "workspace_roots": _sorted_workspace_roots(self.workspace_roots),
            "sources": list(self.sources),
            "issues": [issue.row() for issue in self.issues],
        }


# ── Registry ────────────────────────────────────────────────────────────────


def machine_roots_registry_paths() -> tuple[Path, ...]:
    """Registry lookup order: machine-wide first, then a per-profile override.

    The machine-wide file lives beside the profiles directory because the
    bindings describe THIS MACHINE, not one profile's preferences — every
    profile on the box resolves ``${roots.eternia_launcher}`` to the same
    checkout. A per-profile file is still honoured (per-key override) so a
    profile can be pointed at a different checkout without disturbing the rest.
    """

    paths: list[Path] = []
    for candidate in (get_default_hermes_root() / MACHINE_ROOTS_FILENAME, get_hermes_home() / MACHINE_ROOTS_FILENAME):
        if candidate not in paths:
            paths.append(candidate)
    return tuple(paths)


def _registry_stamp(path: Path) -> tuple[Any, ...]:
    return read_once(("machine roots", str(path)), lambda: _look(path))


def _look(path: Path) -> tuple[Any, ...]:
    try:
        stat = path.stat()
    except OSError:
        return (str(path), None, None)
    return (str(path), stat.st_mtime_ns, stat.st_size)


def load_machine_roots(*, refresh: bool = False) -> MachineRoots:
    """Read the machine-root registry, memoized on each registry file's path, mtime and size.

    ``refresh`` drops the memo first: a writer whose rewrite may keep a file's size and mtime tick reads back
    through it.
    """

    if refresh:
        _registry_at.cache_clear()
    return _registry_at(tuple(_registry_stamp(path) for path in machine_roots_registry_paths()))


@functools.lru_cache(maxsize=128)  # one per profile: fewer than there are agents and each list reads them all again
def _registry_at(stamps: tuple[tuple[Any, ...], ...]) -> MachineRoots:
    """The registry the files ``stamps`` name hold, in lookup order; a pure read of those file versions."""

    paths = [Path(stamp[0]) for stamp in stamps]
    roots: dict[str, str] = {}
    scoped: dict[str, dict[str, str]] = {}
    sources: list[str] = []
    issues: list[PathTokenIssue] = []
    for path in paths:
        parsed, parse_issues = _read_registry_file(path)
        issues.extend(parse_issues)
        if parsed is None:
            continue
        sources.append(str(path))
        roots.update(parsed.roots)
        for workspace_id, slots in parsed.workspace_roots.items():
            scoped.setdefault(workspace_id, {}).update(slots)
    return MachineRoots(roots=roots, sources=tuple(sources), issues=tuple(issues), workspace_roots=scoped)


@dataclass(frozen=True, slots=True)
class _RegistryFile:
    roots: dict[str, str]
    workspace_roots: dict[str, dict[str, str]]


def _sorted_workspace_roots(scoped: Mapping[str, Mapping[str, str]]) -> dict[str, dict[str, str]]:
    return {ws: {slot: str(scoped[ws][slot]) for slot in sorted(scoped[ws])} for ws in sorted(scoped) if scoped[ws]}


def _read_workspace_roots(node: Any, path: Path, issues: list[PathTokenIssue]) -> dict[str, dict[str, str]]:
    """``slot_folders``: a workspace key round-trips ``paths.safe_path_token``; a slot key is a root name."""

    from .roots import safe_path_token

    parsed: dict[str, dict[str, str]] = {}
    for workspace_id, slots in (node or {}).items() if isinstance(node, dict) else ():
        key = str(workspace_id or "").strip()
        if not key or safe_path_token(key) != key or not isinstance(slots, dict):
            issues.append(PathTokenIssue(code=ISSUE_INVALID_REGISTRY, root_name=key,
                                         summary=f"Workspace roots key '{key}' is not a workspace id ({path})",
                                         fix_hint="Re-bind the workspace's slots through Locate."))
            continue
        inner, inner_issues = _read_roots_node(slots, path)
        issues.extend(inner_issues)
        if inner:
            parsed[key] = inner
    return parsed


def _read_registry_file(path: Path) -> tuple[_RegistryFile | None, list[PathTokenIssue]]:
    if not path.is_file():
        return None, []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [
            PathTokenIssue(
                code=ISSUE_INVALID_REGISTRY,
                summary=f"Machine root registry is unreadable ({type(exc).__name__}): {path}",
                fix_hint=f"Repair or delete {path}, then re-run `hermes harness roots list`.",
            )
        ]
    current = (isinstance(payload, dict) and payload.get("schema_version") == MACHINE_ROOTS_SCHEMA_VERSION
               and isinstance(payload.get("config_roots"), dict)
               and isinstance(payload.get("slot_folders", {}), dict))
    if not current:
        return None, [
            PathTokenIssue(
                code=ISSUE_INVALID_REGISTRY,
                summary=f"Machine root registry is in an older shape this Hermes does not read: {path}",
                fix_hint=f"Delete {path}, then set each root again (`{set_root_command('<name>')}`) "
                         "and re-bind each workspace's slots through Locate.",
            )
        ]
    parsed, issues = _read_roots_node(payload["config_roots"], path)
    workspace_roots = _read_workspace_roots(payload.get("slot_folders"), path, issues)
    return _RegistryFile(parsed, workspace_roots), issues


def _read_roots_node(node: Mapping[str, Any], path: Path) -> tuple[dict[str, str], list[PathTokenIssue]]:
    parsed: dict[str, str] = {}
    issues: list[PathTokenIssue] = []
    for name, value in node.items():
        clean = str(name or "").strip()
        text = str(value or "").strip()
        if not ROOT_NAME_RE.match(clean):
            issues.append(
                PathTokenIssue(
                    code=ISSUE_INVALID_REGISTRY,
                    root_name=clean,
                    summary=f"Machine root name '{clean}' is not [A-Za-z0-9_]+ ({path})",
                    fix_hint="Rename the root to letters, digits, and underscores only.",
                )
            )
            continue
        if not text:
            issues.append(
                PathTokenIssue(
                    code=ISSUE_INVALID_REGISTRY,
                    root_name=clean,
                    summary=f"Machine root '{clean}' is bound to an empty path ({path})",
                    fix_hint=set_root_command(clean),
                )
            )
            continue
        parsed[clean] = path_here(text)
    return parsed, issues


def _held_registry(target: Path) -> _RegistryFile | None:
    held, _ = _read_registry_file(target)
    return held


def write_machine_roots(
    roots: Mapping[str, str],
    *,
    workspace_roots: Mapping[str, Mapping[str, str]] | None = None,
    dry_run: bool,
    path: Path | None = None,
) -> dict[str, Any]:
    """THE single write site for the registry. ``dry_run`` never touches disk.

    ``_add_stage42_global_args(mutation=True)`` auto-registers ``--dry-run`` for
    every mutation verb, and a verb that forgets to READ it silently mutates on
    a preview. Honouring it here — at the store chokepoint rather than in the
    CLI handler — makes that failure mode unreachable.
    """

    target = Path(path) if path is not None else machine_roots_registry_paths()[0]
    config = {str(name): str(value) for name, value in sorted(roots.items())}
    # ``None`` keeps the slot folders the file has; a passed map replaces them.
    if workspace_roots is None:
        held = _held_registry(target)
        workspace_roots = held.workspace_roots if held is not None else {}
    payload = {"schema_version": MACHINE_ROOTS_SCHEMA_VERSION, "config_roots": config,
               "slot_folders": _sorted_workspace_roots(workspace_roots)}
    after = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    try:
        before = target.read_text(encoding="utf-8") if target.is_file() else ""
    except OSError:
        before = ""
    changed = after != before
    result: dict[str, Any] = {
        "path": str(target),
        "dry_run": bool(dry_run),
        "changed": changed,
        "roots": config,
    }
    if dry_run or not changed:
        result["written"] = False
        return result
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(after, encoding="utf-8")
    os.replace(tmp, target)
    _registry_at.cache_clear()
    result["written"] = True
    return result
