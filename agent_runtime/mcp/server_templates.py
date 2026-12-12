"""Canonical MCP server templates, and the readiness scope that validates configured blocks.

This module states what a correct block looks like and joins it with the binding half of
readiness (token expansion and the platform gate, owned by
:func:`~agent_runtime.install_roots.machine_roots.resolve_mcp_servers`) into :func:`mcp_server_issues`.
It is report-only: nothing here writes a config.

Each walk over a config value is one typed dispatch (``functools.singledispatch``): one
implementation per value type — mapping, list/tuple, string, bool, anything else.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from functools import singledispatch
from types import MappingProxyType
from typing import Any

from agent_runtime.install_roots import ISSUE_MCP_TEMPLATE_DRIFT, MachineRoots, PathTokenIssue, resolve_mcp_servers

__layer__ = "models"


# ── Freezing: a template no caller can mutate ───────────────────────────────


@singledispatch
def _freeze(value: Any) -> Any:
    """Deep-immutable view of a plain config literal: mappings become read-only proxies, sequences tuples."""

    return value


@_freeze.register
def _freeze_frozen(value: MappingProxyType) -> Any:
    # The same object back, so a template composed of other templates keeps one identity per block.
    return value


@_freeze.register
def _freeze_mapping(value: Mapping) -> Any:
    return MappingProxyType({str(key): _freeze(item) for key, item in value.items()})


@_freeze.register(list)
@_freeze.register(tuple)
def _freeze_sequence(value: list | tuple) -> Any:
    return tuple(_freeze(item) for item in value)


# ── Canonical MCP server templates ──────────────────────────────────────────
#
# Every profile that declares a server with a template here declares it this way; drift
# from the template is a typed issue on the readiness lane.

#: The persona seed's value for ``mcp_servers.<s>.env.HERMES_HOME`` (interpolated by
#: ``_load_mcp_config`` from ``os.environ``). The template and the seed writer
#: (:mod:`agent_runtime.agents.create.persona_seed_defaults`) both name this one value, so a
#: seeded profile matches the template with zero drift.
MCP_HERMES_HOME_VALUE = "${HERMES_HOME}"

CANONICAL_LAUNCHER_QA_MCP_SERVER: Mapping[str, Any] = _freeze(
    {
        "command": (
            r"${roots.eternia_launcher}\tool\stagec_qa_mcp_server\build"
            r"\stagec_qa_mcp_server${exe_suffix}"
        ),
        "args": [],
        "env": {
            "STAGEC_QA_REPO_ROOT": "${roots.eternia_launcher}",
            "STAGEC_QA_TRANSPORT": "direct_control",
            "STAGEC_LAUNCH_HELPER": (
                r"${roots.eternia_launcher}\docs\stages\qa-reboot\scripts"
                r"\Start-StageCDirectExe.ps1"
            ),
            "STAGEC_SCREENSHOT_HELPER": (
                r"${roots.eternia_launcher}\docs\stages\qa-reboot\scripts"
                r"\Capture-StageCWindowScreenshot.ps1"
            ),
            "HERMES_HOME": MCP_HERMES_HOME_VALUE,
        },
        "platforms": ["windows"],
        "sampling": {"enabled": False},
        "connect_timeout": 60,
        "timeout": 260,
    }
)

CANONICAL_MCP_SERVER_TEMPLATES: Mapping[str, Mapping[str, Any]] = _freeze(
    {"launcher_qa": CANONICAL_LAUNCHER_QA_MCP_SERVER}
)


def canonical_mcp_server_template(name: str) -> Mapping[str, Any] | None:
    """The canonical block for ``name``, or ``None`` when none is defined."""

    return CANONICAL_MCP_SERVER_TEMPLATES.get(str(name))


# ── Comparing a configured block with its template ─────────────────────────


@singledispatch
def _normalize_for_diff(value: Any) -> Any:
    """Comparison form: key order irrelevant, path-token separators unified.

    A tail written ``/tool/x`` resolves to the same file as ``\\tool\\x`` (``_join_tail`` splits
    on both), so a byte-different but resolution-identical config is not drift.
    """

    return value


@_normalize_for_diff.register
def _normalize_mapping(value: Mapping) -> Any:
    return {str(key): _normalize_for_diff(item) for key, item in sorted(value.items(), key=lambda kv: str(kv[0]))}


@_normalize_for_diff.register(list)
@_normalize_for_diff.register(tuple)
def _normalize_sequence(value: list | tuple) -> Any:
    return [_normalize_for_diff(item) for item in value]


@_normalize_for_diff.register
def _normalize_str(value: str) -> Any:
    return re.sub(r"[\\/]+", "/", value) if "${" in value else value


@singledispatch
def _render_normalized(normalized: Any) -> str:
    return json.dumps(normalized, sort_keys=True)


@_render_normalized.register
def _render_str(normalized: str) -> str:
    return repr(normalized)


def _render(value: Any) -> str:
    return _render_normalized(_normalize_for_diff(value))


def mcp_server_template_diffs(name: str, cfg: Any) -> list[str]:
    """Field-level differences between ``cfg`` and the canonical block for ``name``.

    Empty when no template is defined for the name or the block matches. Each row names one
    field by its dotted path.
    """

    template = canonical_mcp_server_template(name)
    if template is None or not isinstance(cfg, Mapping):
        return []
    diffs: list[str] = []
    _diff_into(diffs, _normalize_for_diff(template), _normalize_for_diff(cfg), prefix="")
    return sorted(diffs)


def _diff_into(diffs: list[str], expected: Any, actual: Any, *, prefix: str) -> None:
    if isinstance(expected, Mapping) and isinstance(actual, Mapping):
        for key in sorted(set(expected) | set(actual)):
            field = f"{prefix}.{key}" if prefix else str(key)
            if key not in actual:
                diffs.append(f"{field}: missing (expected {_render(expected[key])})")
            elif key not in expected:
                diffs.append(f"{field}: unexpected ({_render(actual[key])})")
            else:
                _diff_into(diffs, expected[key], actual[key], prefix=field)
        return
    if expected != actual:
        where = prefix or "(root)"
        diffs.append(f"{where}: {_render(actual)} (expected {_render(expected)})")


# ── The canonical block as pasteable YAML ───────────────────────────────────


def canonical_mcp_server_yaml(name: str, *, indent: int = 2) -> str:
    """The canonical block rendered as the YAML an operator would paste in (used in fix hints)."""

    template = canonical_mcp_server_template(name)
    if template is None:
        return ""
    pad = " " * indent
    lines = [f"{pad}{name}:"]
    _yaml_into(lines, template, indent=indent + 2)
    return "\n".join(lines)


def _yaml_into(lines: list[str], node: Mapping[str, Any], *, indent: int) -> None:
    pad = " " * indent
    for key in node:
        _yaml_entry(node[key], lines, f"{pad}{key}", pad)


@singledispatch
def _yaml_entry(value: Any, lines: list[str], head: str, pad: str) -> None:
    lines.append(f"{head}: {_yaml_scalar(value)}")


@_yaml_entry.register
def _yaml_mapping_entry(value: Mapping, lines: list[str], head: str, pad: str) -> None:
    lines.append(f"{head}:")
    _yaml_into(lines, value, indent=len(pad) + 2)


@_yaml_entry.register(list)
@_yaml_entry.register(tuple)
def _yaml_sequence_entry(value: list | tuple, lines: list[str], head: str, pad: str) -> None:
    if not value:
        lines.append(f"{head}: []")
        return
    lines.append(f"{head}:")
    lines.extend(f"{pad}  - {_yaml_scalar(item)}" for item in value)


@singledispatch
def _yaml_scalar(value: Any) -> str:
    # Single-quoted, always: the values are Windows paths, and double-quoted YAML would read
    # ``\t``/``\s`` as escapes. Single-quoted YAML has exactly one escape ('').
    return "'" + str(value).replace("'", "''") + "'"


@_yaml_scalar.register
def _yaml_bool(value: bool) -> str:
    return "true" if value else "false"


@_yaml_scalar.register(int)
@_yaml_scalar.register(float)
def _yaml_number(value: int | float) -> str:
    return str(value)


def mcp_server_template_issues(
    servers: Mapping[str, Any],
    *,
    only: Iterable[str] | None = None,
) -> list[PathTokenIssue]:
    """Typed drift rows for every configured server that has a canonical template.

    Blocking, like the binding failures :func:`mcp_server_issues` reports (see
    :data:`ISSUE_MCP_TEMPLATE_DRIFT`). Each row names the fields and carries a pasteable block.
    """

    wanted = {str(item) for item in only} if only is not None else None
    issues: list[PathTokenIssue] = []
    for name, cfg in servers.items():
        key = str(name)
        if wanted is not None and key not in wanted:
            continue
        diffs = mcp_server_template_diffs(key, cfg)
        if not diffs:
            continue
        issues.append(
            PathTokenIssue(
                code=ISSUE_MCP_TEMPLATE_DRIFT,
                field=f"mcp_servers.{key}",
                summary=(
                    f"MCP server '{key}' differs from the canonical template in "
                    f"{len(diffs)} field(s): " + "; ".join(diffs)
                ),
                fix_hint=(
                    f"Replace mcp_servers.{key} in this profile's config.yaml with the "
                    "canonical block below (under `mcp_servers:`). Report-only — no "
                    "config is rewritten:\n"
                    f"{canonical_mcp_server_yaml(key)}"
                ),
            )
        )
    return issues


# ── Readiness scoping: which configured blocks get validated ────────────────
#
# Two scopes, one lane:
#
# * Configured scope — a declared block that is wrong (drifted from its canonical template,
#   or carrying a path token that cannot bind here) is a defect whoever requires it. This
#   scope covers only names with a canonical template, so an unrelated experimental server
#   is never a readiness failure.
# * Required scope — "this server is missing" means something only against a requirement;
#   ``profile_readiness`` derives it from the required list, not this module.


def mcp_servers_in_issue_scope(
    servers: Mapping[str, Any],
    *,
    required: Iterable[str] | None = None,
) -> dict[str, Any]:
    """The configured blocks readiness validates, over the two scopes above.

    ``required=None`` means no requirement context: every configured block is in scope.
    """

    if required is None:
        return {str(name): cfg for name, cfg in servers.items()}
    wanted = {str(item) for item in required}
    return {
        str(name): cfg
        for name, cfg in servers.items()
        if str(name) in wanted or canonical_mcp_server_template(str(name)) is not None
    }


def mcp_server_issues(
    servers: Mapping[str, Any],
    *,
    required: Iterable[str] | None = None,
    roots: MachineRoots | None = None,
    check_target_exists: bool = True,
) -> list[PathTokenIssue]:
    """Typed reasons the configured MCP servers in scope are not usable here.

    Two kinds on one lane: the block cannot bind on this machine (unbound root, missing target,
    wrong platform), or it does not match its canonical template (:data:`ISSUE_MCP_TEMPLATE_DRIFT`).
    ``required`` is a scope, not a filter: the required names are validated, and so is every
    configured block with a canonical template (see :func:`mcp_servers_in_issue_scope`).
    """

    collected: list[PathTokenIssue] = []

    def _collect(_name: str, issue: PathTokenIssue) -> None:
        collected.append(issue)

    subset = mcp_servers_in_issue_scope(servers, required=required)
    resolve_mcp_servers(
        subset,
        roots=roots,
        on_issue=_collect,
        check_target_exists=check_target_exists,
    )
    collected.extend(mcp_server_template_issues(subset))
    return collected
