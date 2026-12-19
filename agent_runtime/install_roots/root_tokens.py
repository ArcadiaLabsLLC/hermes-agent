"""The one config path-token chokepoint (``${roots.<name>}``, ``${exe_suffix}``) and the MCP server gate over it.

Guarantees
----------
* **One expansion chokepoint.** :func:`expand_config_paths` and
  :func:`path_token_issues` are thin wrappers over a single private walker;
  nothing else in the tree expands these tokens.
* **Correct separators everywhere.** Tails are split on ``/`` *and* ``\\`` and
  re-joined with :meth:`pathlib.Path.joinpath`, never by concatenating a
  hardcoded separator.
* **Never a fabricated path.** An unbound root, or a root bound to a path that
  does not exist, produces a typed :class:`PathTokenIssue` that rides the
  existing readiness/preflight lanes. There is no default root, no "best
  effort" join, and no silent drop.
* **Backward compatible.** A value with no ``${roots.…}`` / ``${exe_suffix}``
  token is returned unchanged — expansion is a no-op for every plain absolute
  path already in a config today.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import root_platforms
from .machine_roots import ROOT_NAME_RE, MachineRootError, MachineRoots, load_machine_roots
from .root_issues import (
    ISSUE_INVALID_ROOT_TOKEN,
    ISSUE_PLATFORM_UNSUPPORTED,
    ISSUE_ROOT_AMBIGUOUS,
    ISSUE_ROOT_TARGET_MISSING,
    ISSUE_UNBOUND_ROOT,
    PathTokenIssue,
)
from .root_platforms import exe_suffix, normalize_platforms, platform_supported

__layer__ = "models"

__all__ = [
    "EXE_SUFFIX_TOKEN",
    "ROOT_TOKEN_RE",
    "contains_path_tokens",
    "expand_config_paths",
    "path_token_issues",
    "resolve_mcp_servers",
]

logger = logging.getLogger(__name__)


# ``${roots.<name>}`` — the logical-root token.
ROOT_TOKEN_RE = re.compile(r"\$\{roots\.([^}]*)\}")
# ``${exe_suffix}`` — ``.exe`` on Windows, empty elsewhere.
EXE_SUFFIX_TOKEN = "${exe_suffix}"

# A ``${roots.X}`` token is followed by a path tail that we must re-join with
# native separators. The tail ends at the first character that cannot belong to
# a path *in a config value* — whitespace, a quote, a shell metacharacter, or
# the start of another token. This is what lets a root token sit inside a
# larger command string (``Set-Location '${roots.x}'; dart mcp-server``) and
# still have only its path part normalized.
_TAIL_TERMINATORS = frozenset(" \t\r\n'\"`;|&<>,()$")


# ── Expansion (the single chokepoint) ───────────────────────────────────────


def contains_path_tokens(value: Any) -> bool:
    """True when ``value`` (str/dict/list) carries any token this module owns."""

    found: list[str] = []
    _map_strings(value, lambda text, _field: found.append(text) if _has_token(text) else None)
    return bool(found)


def _has_token(text: str) -> bool:
    return EXE_SUFFIX_TOKEN in text or bool(ROOT_TOKEN_RE.search(text))


def _map_strings(value: Any, leaf: Callable[[str, str], Any], field: str = "") -> Any:
    """The one walk over a config value: ``leaf(text, field)`` replaces every string, containers are rebuilt.

    A mapping's child field is ``field.key``, a list or tuple's is ``field[index]`` (a tuple comes back a
    list); any other value is returned as it is.
    """

    match value:
        case str():
            return leaf(value, field)
        case Mapping():
            return {key: _map_strings(item, leaf, f"{field}.{key}" if field else str(key)) for key, item in value.items()}
        case list() | tuple():
            return [_map_strings(item, leaf, f"{field}[{index}]") for index, item in enumerate(value)]
        case _:
            return value


def expand_config_paths(
    value: Any,
    *,
    field: str = "",
    roots: MachineRoots | None = None,
    check_target_exists: bool = True,
    workspace_id: str = "",
) -> Any:
    """Expand path tokens, raising :class:`MachineRootError` on any problem.

    Use this where a dead path must never reach a caller (spawning a process,
    handing a workdir to a subagent). Use :func:`path_token_issues` where the
    caller must report rather than raise (readiness). ``workspace_id`` names the
    workspace the config belongs to: its slot folder answers ``${roots.<slot>}``
    before any config root does.
    """

    issues: list[PathTokenIssue] = []
    expanded = _walk(
        value,
        field=field,
        roots=roots if roots is not None else load_machine_roots(),
        issues=issues,
        check_target_exists=check_target_exists,
        workspace_id=workspace_id,
    )
    if issues:
        raise MachineRootError(issues)
    return expanded


def path_token_issues(
    value: Any,
    *,
    field: str = "",
    roots: MachineRoots | None = None,
    check_target_exists: bool = True,
    workspace_id: str = "",
) -> list[PathTokenIssue]:
    """Every typed reason ``value``'s path tokens cannot resolve. Never raises."""

    issues: list[PathTokenIssue] = []
    _walk(
        value,
        field=field,
        roots=roots if roots is not None else load_machine_roots(),
        issues=issues,
        check_target_exists=check_target_exists,
        workspace_id=workspace_id,
    )
    return issues


def _walk(
    value: Any,
    *,
    field: str,
    roots: MachineRoots,
    issues: list[PathTokenIssue],
    check_target_exists: bool,
    workspace_id: str = "",
) -> Any:
    return _map_strings(
        value,
        lambda text, at: _expand_text(
            text, field=at, roots=roots, issues=issues, check_target_exists=check_target_exists,
            workspace_id=workspace_id,
        ),
        field,
    )


def _expand_text(
    text: str,
    *,
    field: str,
    roots: MachineRoots,
    issues: list[PathTokenIssue],
    check_target_exists: bool,
    workspace_id: str = "",
) -> str:
    if "${" not in text:
        return text
    # ``${exe_suffix}`` first: it is a bare suffix with no separators, so once
    # substituted it is just the tail's last path component.
    text = text.replace(EXE_SUFFIX_TOKEN, exe_suffix())
    if not ROOT_TOKEN_RE.search(text):
        return text

    out: list[str] = []
    cursor = 0
    for match in ROOT_TOKEN_RE.finditer(text):
        out.append(text[cursor:match.start()])
        tail_end = _tail_end(text, match.end())
        tail = text[match.end():tail_end]
        resolved = _resolve_root(
            match.group(1).strip(),
            field=field,
            roots=roots,
            issues=issues,
            check_target_exists=check_target_exists,
            workspace_id=workspace_id,
        )
        if resolved is None:
            # Unresolved: keep the literal token + tail. Callers that must not
            # see a dead path use the raising form (or drop the entry); the
            # typed issue is already recorded either way.
            out.append(text[match.start():tail_end])
        else:
            out.append(_join_tail(resolved, tail))
        cursor = tail_end
    out.append(text[cursor:])
    return "".join(out)


def _tail_end(text: str, start: int) -> int:
    index = start
    while index < len(text) and text[index] not in _TAIL_TERMINATORS:
        index += 1
    return index


def _join_tail(root: Path, tail: str) -> str:
    """Join ``tail`` onto ``root`` with native separators.

    The tail is split on BOTH separator styles so a config authored on Windows
    (``\\tool\\build``) and one authored on macOS (``/tool/build``) resolve
    identically, and re-joined through ``Path.joinpath`` so the emitted string
    uses whatever separator this OS actually wants. Nothing here concatenates a
    hardcoded separator.
    """

    segments = [segment for segment in re.split(r"[\\/]+", tail) if segment]
    return str(root.joinpath(*segments)) if segments else str(root)


def _resolve_root(
    name: str,
    *,
    field: str,
    roots: MachineRoots,
    issues: list[PathTokenIssue],
    check_target_exists: bool,
    workspace_id: str = "",
) -> Path | None:
    where = f" (field {field})" if field else ""
    if not ROOT_NAME_RE.match(name):
        issues.append(
            PathTokenIssue(
                code=ISSUE_INVALID_ROOT_TOKEN,
                root_name=name,
                field=field,
                summary=f"Malformed machine-root token '${{roots.{name}}}'{where}",
                fix_hint="Root names must be [A-Za-z0-9_]+ — e.g. ${roots.eternia_launcher}.",
            )
        )
        return None
    # A slot folder IS a config root, in its workspace (plan machine-roots-two-halves §2.2): the
    # reading config's own workspace first, then ``config_roots``, then a slot bound to ONE folder.
    in_workspace = roots.workspace_root(workspace_id, name) if workspace_id else None
    bound = str(in_workspace) if in_workspace is not None else roots.roots.get(name)
    if not bound:
        bindings = roots.slot_folder_bindings(name)
        folders = set(bindings.values())
        if len(folders) > 1:
            named = ", ".join(f"{ws}={bindings[ws]}" for ws in sorted(bindings))
            issues.append(
                PathTokenIssue(
                    code=ISSUE_ROOT_AMBIGUOUS,
                    root_name=name,
                    field=field,
                    summary=f"Machine root '{name}' is only a slot folder, and workspaces bind it to different "
                            f"folders{where}: {named}",
                    fix_hint=f"hermes harness roots set {name} <absolute-local-path> --yes",
                )
            )
            return None
        bound = next(iter(folders)) if folders else ""
    if not bound:
        known = ", ".join(roots.names()) or "(none bound on this machine)"
        issues.append(
            PathTokenIssue(
                code=ISSUE_UNBOUND_ROOT,
                root_name=name,
                field=field,
                summary=f"Machine root '{name}' is not bound on this machine{where}. Bound roots: {known}",
                fix_hint=f"hermes harness roots set {name} <absolute-local-path> --yes",
            )
        )
        return None
    path = Path(bound)
    if check_target_exists and not path.exists():
        issues.append(
            PathTokenIssue(
                code=ISSUE_ROOT_TARGET_MISSING,
                root_name=name,
                field=field,
                summary=f"Machine root '{name}' is bound to a path that does not exist: {bound}{where}",
                fix_hint=f"hermes harness roots set {name} <absolute-local-path> --yes",
            )
        )
        return None
    return path


# ── MCP server resolution ───────────────────────────────────────────────────


def resolve_mcp_servers(
    servers: Mapping[str, Any],
    *,
    roots: MachineRoots | None = None,
    on_issue: Callable[[str, PathTokenIssue], None] | None = None,
    check_target_exists: bool = True,
) -> dict[str, Any]:
    """Expand path tokens and apply the platform gate over an ``mcp_servers`` map.

    A server whose declared ``platforms`` excludes this OS, or whose path tokens
    cannot resolve, is DROPPED rather than handed to a spawn with a dead path —
    "the capability is unavailable" is the honest answer, and readiness/preflight
    carry the typed reason. Servers with no tokens pass through byte-identical.
    """

    resolved_roots = roots if roots is not None else load_machine_roots()
    report = on_issue if on_issue is not None else _log_issue
    out: dict[str, Any] = {}
    for name, cfg in servers.items():
        if not isinstance(cfg, Mapping):
            out[name] = cfg
            continue
        entry = {key: value for key, value in cfg.items() if key != "platforms"}
        if not platform_supported(cfg.get("platforms")):
            report(
                str(name),
                PathTokenIssue(
                    code=ISSUE_PLATFORM_UNSUPPORTED,
                    field=f"mcp_servers.{name}",
                    summary=(
                        f"MCP server '{name}' declares platforms "
                        f"{normalize_platforms(cfg.get('platforms'))}; this machine is "
                        f"{root_platforms.current_platform_key()}"
                    ),
                    fix_hint=f"Provide a {root_platforms.current_platform_key()} binding for '{name}', or use a different capability.",
                ),
            )
            continue
        issues: list[PathTokenIssue] = []
        expanded = _walk(
            entry,
            field=f"mcp_servers.{name}",
            roots=resolved_roots,
            issues=issues,
            check_target_exists=check_target_exists,
        )
        if issues:
            for issue in issues:
                report(str(name), issue)
            continue
        out[name] = expanded
    return out


def _log_issue(name: str, issue: PathTokenIssue) -> None:
    logger.error(
        "MCP server '%s' is unavailable (%s): %s | fix: %s",
        name,
        issue.code,
        issue.summary,
        issue.fix_hint,
    )
