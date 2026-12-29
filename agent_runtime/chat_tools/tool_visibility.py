from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, UTC
import hashlib
import json
from pathlib import Path
from typing import Any

from agent_runtime.chat_tools.chat_lane_toolsets import ChatLaneDrop, chat_lane_drop_rows
from agent_runtime.mcp import admission_enabled, admission_requirement_failures, resolve_mcp_admission
from agent_runtime.mcp import LANE_MISSION_CHAT
from agent_runtime.mcp import current_entry_point_lane, mcp_lane_requirement_failures
from agent_runtime.mcp import MCP_DENIAL_CODES, machine_root_issue_codes
from agent_runtime.vocabulary import AgentPersona, persona_role
from agent_runtime.chat_tools.permission_default import cost_cut_applies
from agent_runtime.chat_tools.personas import PERSONA_BLOCKED_TOOLS, REGISTRY_HYGIENE_BLOCKED_TOOLS, ToolsetDeclaration, blocked_tool_names
from agent_runtime.chat_tools.persona_profiles import declared_lane_toolsets, effective_toolsets
from agent_runtime.mcp import declared_mcp_server_names
from agent_runtime.vocabulary import PERMISSION_MODE_READ_ONLY, effective_permission_mode, unique_texts
from agent_runtime.chat_tools.tool_surface import SIZE_METHOD, DispositionReason, blocked_reason

from agent_runtime.chat_tools.registry_population import get_toolset_for_tool
from agent_runtime.chat_tools.tool_names import (
    estimate_model_tool_tokens,
    file_write_tools,
    mutating_tools,
    tool_names_for_toolsets,
)

__layer__ = "stores"

TOOL_VISIBILITY_SCHEMA_VERSION = 2


def _default_permission_mode_for_options() -> str:
    """The runtime default, for an options object nobody threaded a mode into.

    Deferred + never-raising: ``tool_permissions`` imports this module at load time.
    ``snapshot._agent_summary`` / ``agent_views.detail.agent_tool_detail`` call
    ``resolve_tool_visibility(agent)`` with no options at all, so without this
    the agents drawer would keep rendering the pre-2026-08-09 bounded posture
    while every actual turn ran unbounded.
    """

    try:
        from agent_runtime.chat_tools.permission_default import default_permission_mode

        return default_permission_mode()
    except Exception:  # pragma: no cover - defensive; never fail a preview
        from agent_runtime.vocabulary import FALLBACK_DEFAULT_PERMISSION_MODE

        return FALLBACK_DEFAULT_PERMISSION_MODE


@dataclass(slots=True)
class ToolVisibilityOptions:
    #: Defaults to the CONFIGURED runtime default (``agent_runtime.
    #: tool_permissions.default_mode``), not a literal: an options object built
    #: without going through ``permission_options_for_chat`` must describe the
    #: same posture a real turn gets, or every no-options preview lies.
    permission_mode: str = field(default_factory=_default_permission_mode_for_options)
    permission_source: str = "runtime_default"
    permission_expired: bool = False
    repo_scope: str | None = None
    workdir: str | Path | None = None
    session_id: str | None = None
    task_id: str | None = None
    goal_id: str | None = None
    runtime_root: str | Path | None = None
    blocked_tool_names: list[str] | None = None
    enabled_toolsets: list[str] | None = None
    # Toolsets resolved from the persona's default configuration before a
    # session lane narrows them for cost/safety. When absent, the effective set
    # is also the configured set (worker/default-resolution compatibility).
    configured_toolsets: list[str] | None = None
    #: Authoritative final block set for a CHAT-lane preview (T9b). When set, it
    #: is used verbatim as ``final_blocked`` instead of the generic
    #: ``persona_blocked | requested_blocked`` union — because the chat-lane
    #: chokepoint has ALREADY resolved the true block (persona blocks + permission
    #: mode + chat-lane cost cuts + registry hygiene, minus the ``clarify``
    #: unblock the chat bridge grants). Threading it (with ``enabled_toolsets``)
    #: makes the operator-facing preview's ``final_model_tools`` byte-match the
    #: schema the chat lane actually ships. Callers that don't model a chat lane
    #: leave it ``None`` (unchanged behaviour).
    chat_lane_blocked_tool_names: list[str] | None = None
    #: Which CLI entry point is resolving this visibility ("harness", "chat",
    #: "acp", …). Only MCP-registering lanes hand a persona its declared MCP
    #: tools (see ``mcp_lane``), so the lane is what turns "no MCP tools here"
    #: from a silent absence into a typed ``requirement_failures`` row. Left
    #: ``None``, the lane is inferred from the running process.
    entry_point_lane: str | None = None
    #: Typed account of what the CHAT-lane cost policy removed for this persona
    #: (``chat_lane_toolsets.ChatLaneDrop``), threaded by the callers that model a
    #: chat lane — ``persona_runtime.apply_chat_lane_tool_scope`` and the
    #: ``persona tool-diff`` preview. Each drop becomes one typed
    #: ``requirement_failures`` row, because a list of what SURVIVED was never an
    #: account of what was removed and why (G5). Left ``None`` by callers that do
    #: not model a chat lane — a worker-lane resolve must not claim a chat-lane
    #: drop it never applied.
    chat_lane_capability_drops: tuple[ChatLaneDrop, ...] | None = None
    expires_at: str | None = None
    turns_remaining: int | None = None


# ``profile_readiness`` is the persona's readiness from a caller that shows it (``profile_readiness_for_visibility``);
# with none given ``profile_readiness`` / ``profile_readiness_summary`` are ABSENT from the answer. Nothing else here
# depends on it, and it is the expensive half (provider credentials per profile home, skill resolution; w3-perf).
def resolve_tool_visibility(
    persona: AgentPersona,
    options: ToolVisibilityOptions | None = None,
    *,
    profile_readiness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    opts = options or ToolVisibilityOptions()
    role = persona_role(persona)
    resolved_toolsets = _resolved_toolsets(persona, opts)
    configured_toolsets = list(opts.configured_toolsets or resolved_toolsets)
    role_allowed_toolsets = list(resolved_toolsets)
    declaration = declared_lane_toolsets(persona)
    # Registry hygiene NEVER yields to a permission mode: ``profile_runner``
    # unions ``REGISTRY_HYGIENE_BLOCKED_TOOLS`` at agent construction on EVERY
    # lane, unbounded included, because deregistering upstream kanban/feishu junk
    # is not a permission tier. Before 2026-08-09 this line returned an empty set
    # for unbounded, so an unbounded preview claimed 17 tools the runtime would
    # strip — the count the plan corrects from 22 to 17 rather than to 0.
    persona_blocked = blocked_tool_names() if cost_cut_applies(opts.permission_mode, source=opts.permission_source) else REGISTRY_HYGIENE_BLOCKED_TOOLS
    requested_blocked = frozenset(unique_texts(opts.blocked_tool_names or []))
    if opts.chat_lane_blocked_tool_names is not None:
        # T9b chat-lane preview parity: use the chat-lane chokepoint's already
        # resolved block verbatim (see ToolVisibilityOptions). The generic
        # ``persona_blocked | requested_blocked`` union would re-add ``clarify``
        # (a PERSONA_BLOCKED_TOOLS member the chat lane deliberately unblocks) and
        # would miss the chat-lane cost cuts, so the preview would lie.
        final_blocked = frozenset(unique_texts(opts.chat_lane_blocked_tool_names))
    else:
        final_blocked = persona_blocked | requested_blocked
    # ONE read per resolve: the live app-function half takes the Launcher link lock and builds
    # a frozenset, so it is read here and handed down, never once per tool.
    mutating = mutating_tools()
    candidate_tools = tool_names_for_toolsets(resolved_toolsets, blocked_tool_names=[])
    switched_off, held_back = (
        frozenset(tool_names_for_toolsets(toolsets, blocked_tool_names=[])) & frozenset(candidate_tools)
        for toolsets in _toolsets_kept_off(persona))
    final_blocked = final_blocked | switched_off | held_back
    final_tools = tool_names_for_toolsets(resolved_toolsets, blocked_tool_names=sorted(final_blocked))
    candidate_set = set(candidate_tools)
    blocked_entries = _shown_as_blocked(
        opts, candidate_set, final_tools, final_blocked=final_blocked, without_level=persona_blocked,
        requested=requested_blocked, mutating=mutating, switched_off=switched_off, held_back=held_back)
    withheld_tools = [entry for entry in blocked_entries if entry["name"] in candidate_set]
    policy_tools = [entry for entry in blocked_entries if entry["name"] not in candidate_set]
    excluded_toolsets = [
        {
            "name": name,
            "reason": DispositionReason.SESSION_TOOLSET_POLICY.value,
            "tools": tool_names_for_toolsets([name], blocked_tool_names=[]),
        }
        for name in configured_toolsets
        if name not in set(resolved_toolsets)
    ]
    entry_point_lane = str(opts.entry_point_lane or "").strip() or current_entry_point_lane()
    requirement_failures, admitted_mcp_servers = _requirement_failures(
        persona,
        opts,
        lane=entry_point_lane,
        role=role,
        declaration=declaration,
    )
    resolved_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    resolution_id = _tool_resolution_id(
        persona_id=persona.id,
        permission_mode=opts.permission_mode,
        configured_toolsets=configured_toolsets,
        effective_toolsets=resolved_toolsets,
        final_tools=final_tools,
        blocked_entries=blocked_entries,
    )
    token_estimate = estimate_model_tool_tokens(final_tools)
    resolution = {
        "schema_version": TOOL_VISIBILITY_SCHEMA_VERSION,
        "persona_id": persona.id,
        "display_name": persona.display_name,
        "role": role,
        "hermes_profile": getattr(persona, "hermes_profile", None),
        **({"profile_readiness": profile_readiness.get("readiness"),
            "profile_readiness_summary": profile_readiness.get("summary")} if profile_readiness else {}),
        "permission_mode": opts.permission_mode,
        "permission_source": opts.permission_source,
        "permission_expired": bool(opts.permission_expired),
        "session_id": opts.session_id,
        "task_id": opts.task_id,
        "goal_id": opts.goal_id,
        "repo_scope": opts.repo_scope or getattr(persona, "repo_scope_label", None),
        "workdir": str(opts.workdir) if opts.workdir is not None else None,
        "runtime_root": str(opts.runtime_root) if opts.runtime_root is not None else None,
        "profile_toolsets": resolved_toolsets,
        "toolset_declaration": declaration.row(),
        "configured_toolsets": configured_toolsets,
        "effective_toolsets": resolved_toolsets,
        "excluded_toolsets": excluded_toolsets,
        "role_allowed_toolsets": role_allowed_toolsets,
        "persona_candidate_tools": candidate_tools,
        "profile_candidate_tools": candidate_tools,
        "final_model_tools": final_tools,
        "callable_tools": [_tool_entry(name, mutating) for name in final_tools],
        "final_tool_count": len(final_tools),
        # Backwards-compatible scalar. New consumers use the typed estimate so
        # the UI never presents this name-length heuristic as an exact bill.
        "model_tool_tokens": token_estimate,
        "model_tool_token_estimate": {
            "value": token_estimate,
            "exact": False,
            "method": SIZE_METHOD,
        },
        "blocked_tool_names": [entry["name"] for entry in blocked_entries],
        "blocked_tools": blocked_entries,
        "withheld_tools": withheld_tools,
        "policy_tools": policy_tools,
        "availability_counts": {
            "configured_toolsets": len(configured_toolsets),
            "effective_toolsets": len(resolved_toolsets),
            "callable": len(final_tools),
            "withheld": len(withheld_tools),
            "policy": len(policy_tools),
            "excluded_toolsets": len(excluded_toolsets),
        },
        "entry_point_lane": entry_point_lane,
        # Typed capability accounting. Historically hardcoded ``[]``, which made
        # the by-design "MCP never registers on the harness lane" drop read as
        # "nothing is wrong" — see ``mcp_lane``.
        "requirement_failures": requirement_failures,
        # What admission WOULD grant this persona on this lane (R-S0a-4).
        # Additive and empty when admission is disabled; it exists so that
        # "admitted is not a failure" does not become "admitted is invisible".
        "admitted_mcp_servers": admitted_mcp_servers,
        "mutation_boundary": _mutation_boundary(final_tools, mutating),
        "expires_at": opts.expires_at,
        "turns_remaining": opts.turns_remaining,
        "resolved_at": resolved_at,
        "resolution_id": resolution_id,
    }
    return resolution


def _toolsets_kept_off(persona: AgentPersona) -> tuple[list[str], list[str]]:
    """The toolsets a person switched off for the persona, and those this install holds back from it."""

    from agent_runtime.install_roots import read_switched_off, resolve_persona_profile, withheld_by_the_install
    from hermes_constants import get_hermes_home

    home = resolve_persona_profile(persona).profile_home or get_hermes_home()
    return [str(row["toolset"]) for row in read_switched_off(home)], list(withheld_by_the_install(home))


def _requirement_failures(
    persona: AgentPersona,
    opts: ToolVisibilityOptions,
    *,
    lane: str,
    role: str = "",
    declaration: ToolsetDeclaration | None = None,
) -> list[dict[str, Any]]:
    """Typed capability accounting for this persona on this entry-point lane.

    One list, one row shape, every accounted drop — the generalization the MCP
    row proved out (see ``chat_lane_toolsets`` and the audit's G5). Composition,
    in order:

    * **MCP** — with admission disabled (the default until an operator flips the
      flag) exactly the R0 answer: one ``mcp_not_registered_on_lane`` row per
      declared server the lane never registers. With admission enabled it is
      truthful in BOTH directions: a server this persona was ADMITTED stops
      producing a drop row (R-S0a-4 — per-run registration is not the test,
      because admission is torn down after every run), and a server denied for a
      typed reason reports THAT reason instead of the generic lane row. The
      admitted names travel on the row itself as ``admitted_mcp_servers`` so
      "no failure" is not the same as "nothing happened". The admission resolve
      is skipped entirely when the flag is off, so the default path costs
      nothing beyond the R0 read it already performed.
    * **Chat-lane cost policy** — one row per toolset / tool the policy removed,
      but only for callers that actually modeled a chat lane and threaded the
      typed drops. A worker-lane resolve threads none and claims none.
    * **Mission-chat workdir** — a row only when a CONFIGURED grounding path
      could not be used (the turn still runs, in the safe cwd).
    * **Declaration issues** — the profile's ``toolsets:`` would not read
      (``config_read_failed``) or names a toolset nothing knows
      (``unknown_toolset``); ``ToolsetDeclaration.issues``, one row each.

    Rows are appended in that order so the MCP payload of an
    MCP-declaring persona stays byte-identical to what R0/R1 emitted.

    Returns ``(rows, admitted_server_names)`` — the admission is resolved here
    and threaded out rather than resolved a second time by the caller.
    """

    declared = declared_mcp_server_names(persona)
    admitted: list[str] = []
    if not declared or not admission_enabled():
        rows = mcp_lane_requirement_failures(declared_servers=declared, lane=lane)
    else:
        admission = resolve_mcp_admission(
            persona, lane=LANE_MISSION_CHAT, permission_mode=opts.permission_mode
        )
        admitted = sorted(admission.server_names)
        rows = admission_requirement_failures(
            admission, declared_servers=declared, lane=lane
        )
    rows.extend(
        chat_lane_drop_rows(
            opts.chat_lane_capability_drops,
            role=role,
            entry_point_lane=lane,
            default_mode=(
                _default_permission_mode_for_options() if opts.chat_lane_capability_drops else ""
            ),
        )
    )
    if declaration is not None:
        rows.extend(issue.row(entry_point_lane=lane) for issue in declaration.issues)
    # MUTATION: return ``rows`` unstamped and test_requirement_severity reads no severity.
    return [{**row, "severity": requirement_severity(row.get("code"))} for row in rows], admitted


# ---------------------------------------------------------------------------
# severity: how serious each requirement row is
# ---------------------------------------------------------------------------
#
# One table, keyed by the row's ``code``; every row ``_requirement_failures`` answers carries its word, so a
# client reads it instead of keeping its own per-code table
# (RT-PKG-A-MISSING-REQUIREMENT-SAYS-HOW-SERIOUS-IT-IS). The three words:
#
# * ``denied``    — the profile asked for a capability and did not get it;
# * ``by_design`` — a deliberate cut (lane policy, the build, the skill's own manifest): no setting restores it;
# * ``degraded``  — the turn runs with less than was configured, or a configured setting does nothing.
SEVERITY_DENIED = "denied"
SEVERITY_BY_DESIGN = "by_design"
SEVERITY_DEGRADED = "degraded"

_DENIED_CODES = frozenset({
    "mcp_server_not_configured", "mcp_admission_disabled",
    "mcp_sdk_unavailable",
    "envelope_command_requires_grant", "envelope_command_not_grantable",
})
_BY_DESIGN_CODES = frozenset({
    "mcp_not_registered_on_lane", "mcp_client_disabled",
    "toolset_dropped_by_chat_lane_policy", "tool_dropped_by_chat_lane_policy", "skill_dropped_by_chat_lane_surface",
})
_DEGRADED_CODES = frozenset({
    "mcp_read_only_subset_unknown", "mcp_admission_lane_busy", "mcp_admission_timeout",
    "mcp_admission_teardown_failed", "mission_chat_workdir_unresolved",
    "config_read_failed", "unknown_toolset", "root_only_knob_in_profile_config",
}) | machine_root_issue_codes()


def requirement_severity(code: Any) -> str:
    """The severity word for one requirement row's ``code``. A code no producer here emits reads ``degraded``:
    the turn still runs, with an effect the runtime cannot name."""

    word = str(code or "")
    if word in _DENIED_CODES:
        return SEVERITY_DENIED
    if word in _BY_DESIGN_CODES:
        return SEVERITY_BY_DESIGN
    return SEVERITY_DEGRADED


def _guard_every_code_decided() -> None:
    """Every code a producer here emits has one severity (asked by test_requirement_severity: an import-time call
    would close an import cycle through the agents door)."""
    from agent_runtime.chat_tools.personas import DeclarationIssueKind
    from agent_runtime.chat_tools.chat_lane_toolsets import (
        SKILL_DROPPED_BY_CHAT_LANE_SURFACE, TOOL_DROPPED_BY_CHAT_LANE_POLICY, TOOLSET_DROPPED_BY_CHAT_LANE_POLICY)

    emitted = {*MCP_DENIAL_CODES, *machine_root_issue_codes(), *(str(kind) for kind in DeclarationIssueKind),
               TOOLSET_DROPPED_BY_CHAT_LANE_POLICY,
               TOOL_DROPPED_BY_CHAT_LANE_POLICY, SKILL_DROPPED_BY_CHAT_LANE_SURFACE}
    tables = (_DENIED_CODES, _BY_DESIGN_CODES, _DEGRADED_CODES)
    undecided = sorted(emitted - set().union(*tables))
    if undecided:
        raise RuntimeError(f"requirement code(s) with no severity: {undecided}")
    if (_DENIED_CODES & _BY_DESIGN_CODES) | (_DENIED_CODES & _DEGRADED_CODES) | (_BY_DESIGN_CODES & _DEGRADED_CODES):
        raise RuntimeError("a requirement code has two severities")


def turn_tool_context_for_persona(
    persona: AgentPersona,
    options: ToolVisibilityOptions | None = None,
    *,
    visibility: dict[str, Any] | None = None,
    tool_surface: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What the next turn may use: ``preview`` says which tools, ``tool_surface`` how each reaches the model
    (``permission_operations.preview_tool_surface``, handed in by a caller that shows it)."""

    visibility = visibility or resolve_tool_visibility(persona, options)
    return {
        "schema_version": TOOL_VISIBILITY_SCHEMA_VERSION,
        "kind": "turn_tool_context",
        "persona_id": visibility["persona_id"],
        "session_id": visibility.get("session_id"),
        "task_id": visibility.get("task_id"),
        "goal_id": visibility.get("goal_id"),
        "preview": visibility,
        **({"tool_surface": tool_surface} if tool_surface else {}),
    }


def permission_state_for_persona(
    persona: AgentPersona,
    options: ToolVisibilityOptions | None = None,
    *,
    visibility: dict[str, Any] | None = None,
) -> dict[str, Any]:
    visibility = visibility or resolve_tool_visibility(persona, options)
    return {
        "schema_version": TOOL_VISIBILITY_SCHEMA_VERSION,
        "persona_id": visibility["persona_id"],
        "session_id": visibility.get("session_id"),
        "mode": visibility.get("permission_mode") or _default_permission_mode_for_options(),
        "source": visibility.get("permission_source") or "runtime_default",
        "expired": bool(visibility.get("permission_expired")),
        "repo_scope": visibility.get("repo_scope"),
        "workdir": visibility.get("workdir"),
        "can_mutate_files": bool(visibility["mutation_boundary"]["can_mutate_files"]),
        "can_run_terminal": "terminal" in set(visibility["final_model_tools"]),
        "blocked_tools": visibility["blocked_tools"],
        "expires_at": visibility.get("expires_at"),
        "turns_remaining": visibility.get("turns_remaining"),
    }


def _shown_as_blocked(
    opts: ToolVisibilityOptions, candidates: set[str], final_tools: list[str], *, final_blocked: frozenset[str],
    without_level: frozenset[str], requested: frozenset[str], mutating: frozenset[str],
    switched_off: frozenset[str], held_back: frozenset[str],
) -> list[dict[str, Any]]:
    """The blocked rows. A read-only chat's block names every tool there is that may change something; shown is what the
    chat would have without it."""

    shown, level = final_blocked, frozenset()
    if effective_permission_mode(opts.permission_mode) == PERMISSION_MODE_READ_ONLY:
        # MUTATION: show ``final_blocked`` and test_two_chats_of_one_agent_each_show_their_own_tools lists tools it never had.
        shown = frozenset(name for name in final_blocked
                          if name in candidates or name in without_level or name not in mutating)
        level, requested = (shown & candidates) - without_level, frozenset()
    return _blocked_tool_entries(
        sorted((candidates | shown) - set(final_tools)),
        role_denies=frozenset(),
        persona_denies=PERSONA_BLOCKED_TOOLS,
        requested_denies=requested,
        registry_hygiene_denies=REGISTRY_HYGIENE_BLOCKED_TOOLS,
        level_denies=level,
        mutating=mutating,
        switched_off=switched_off,
        held_back=held_back,
    )


def _blocked_tool_entries(
    names: list[str],
    *,
    role_denies: frozenset[str],
    persona_denies: frozenset[str],
    requested_denies: frozenset[str],
    registry_hygiene_denies: frozenset[str],
    level_denies: frozenset[str],
    mutating: frozenset[str],
    switched_off: frozenset[str],
    held_back: frozenset[str],
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for name in names:
        # ONE ladder (``tool_surface.blocked_reason``), read by the cost layer's surface too.
        reason = blocked_reason(
            name,
            requested_denies=requested_denies,
            registry_hygiene_denies=registry_hygiene_denies,
            role_denies=role_denies,
            persona_denies=persona_denies,
            level_denies=level_denies,
            switched_off=switched_off,
            held_back=held_back,
        ).value
        entries.append(
            {
                "name": name,
                "toolset": get_toolset_for_tool(name),
                "reason": reason,
                "mutating": name in mutating,
            }
        )
    return entries


def _tool_entry(name: str, mutating: frozenset[str]) -> dict[str, Any]:
    return {
        "name": name,
        "toolset": get_toolset_for_tool(name),
        "mutating": name in mutating,
    }


def _tool_resolution_id(
    *,
    persona_id: str,
    permission_mode: str,
    configured_toolsets: list[str],
    effective_toolsets: list[str],
    final_tools: list[str],
    blocked_entries: list[dict[str, Any]],
) -> str:
    material = {
        "persona_id": persona_id,
        "permission_mode": permission_mode,
        "configured_toolsets": configured_toolsets,
        "effective_toolsets": effective_toolsets,
        "final_tools": final_tools,
        "blocked": [
            (entry.get("name"), entry.get("reason"), entry.get("toolset"))
            for entry in blocked_entries
        ],
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"toolres_{hashlib.sha256(encoded).hexdigest()[:16]}"


def _mutation_boundary(tool_names: list[str], mutating: frozenset[str]) -> dict[str, Any]:
    names = set(tool_names)
    return {
        "can_mutate_files": bool(names & file_write_tools()),
        "can_run_terminal": "terminal" in names,
        "mutating_tools": sorted(names & mutating),
    }


def _resolved_toolsets(persona: AgentPersona, options: ToolVisibilityOptions) -> list[str]:
    """The toolsets this preview resolves for — ONE answer for both modes (S0a A1).

    ``unbounded`` used to return ``all_registered_toolsets()`` here, which is why
    an unbounded preview reported 32 configured toolsets and 79 callable tools for
    every persona alike (17 of them withheld as registry hygiene, every turn). The
    preview now walks the same declaration the chat lane admits by
    (``persona_profiles.declared_lane_toolsets`` via ``effective_toolsets``); an explicit
    ``enabled_toolsets`` from a caller that already resolved the lane still wins.
    """

    if options.enabled_toolsets is not None:
        return list(options.enabled_toolsets)
    return effective_toolsets(persona)
