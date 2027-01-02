"""The cost layer: which schemas RIDE a turn, and for every name that does not, the one rule that moved it.

Plan: ``docs/agent-runtime-harness/archive/tool-visibility-authority-split-2026-10-08.md`` §2(b),
slice 3. The capability authority (declaration, permission, admission — ``tool_visibility``)
answers "what may this persona do"; this module answers "what does the provider see", and it
may only DEFER or DROP a name the capability already holds, never add one.

:func:`compute_tool_surface` runs the chain the agent factory runs — upstream's
``tools.schemas.get_tool_definitions(skip_tool_search_assembly=True)`` for availability, upstream's
``tools.deferral.assemble_tool_defs`` with the persona's defer for the split, the run's block —
and partitions every requested name into exactly one :class:`ToolDisposition`
(``eager | deferred | unavailable | blocked``) with one :class:`DispositionReason`. The reason
is derived by ASKING upstream's classifier (``is_deferrable_tool_name``) with controlled
arguments, never by re-spelling its ladder.

One function, two callers on one input: the factory (``chat_lane_defer.apply_chat_lane_defer``,
which attaches :meth:`ToolSurface.receipt` to the agent) and the preview (``persona tool-diff``,
from the chat-lane bundle's ``tool_contract``). That is what makes the preview and the wire
one answer instead of two equal ones.

MCP tools ride apart in the receipt (``mcp``, and ``mcp_*`` counts): the factory sees the admitted
servers' LIVE tool list and a shell preview cannot (no connection, another home), so the core
states, their counts and :attr:`ToolSurface.resolution_id` are over the non-MCP names only — the
part both sides can know — and the two agree on it.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Iterable, Mapping

from agent_runtime.chat_tools.tool_blocks import AllToolsBut, as_block, tool_definition_name as _def_name
from agent_runtime.chat_tools.tool_names import MEMORY_TOOLS

__layer__ = "stores"  # its never-defer read reaches the launcher app functions store (never_defer)

#: The agent attribute that carries the surface receipt from construction to the turn's readers.
AGENT_SURFACE_ATTR = "_hermes_tool_surface_receipt"
TOOL_SURFACE_SCHEMA_VERSION = 2
#: How ``size_tokens`` is measured: an estimate (chars/4 of the briefed schema), never a tokenizer's count.
SIZE_METHOD = "registry_wire_chars_v1"

STATE_EAGER = "eager"
STATE_DEFERRED = "deferred"
STATE_UNAVAILABLE = "unavailable"
STATE_BLOCKED = "blocked"
STATES = (STATE_EAGER, STATE_DEFERRED, STATE_UNAVAILABLE, STATE_BLOCKED)


class DispositionReason(str, Enum):
    """Why a name is where it is. The value IS the wire spelling (the preview's literals kept)."""

    # cost: deferred behind the tool_search bridge
    PERSONA_DEFER = "persona_defer"
    CURATED_DEFAULT_DEFER = "curated_default_defer"
    MCP_DEFER = "mcp_defer"
    NON_CORE_RULE_DEFER = "non_core_rule_defer"
    # eager by a decision, not by default
    PROMOTED_EAGER = "promoted_eager"
    TOOL_SEARCH_OFF = "tool_search_off"
    # availability
    CHECK_FN_UNAVAILABLE = "check_fn_unavailable"
    BACKEND_SWAP = "backend_swap"
    # the block (the preview's ladder; same spellings on the wire)
    REGISTRY_HYGIENE = "registry_hygiene"
    PERSONA_SAFETY_POLICY = "persona_safety_policy"
    ROLE_POLICY = "role_policy"
    TURN_RUNTIME_BLOCK = "turn_runtime_block"
    SESSION_TOOL_POLICY = "session_tool_policy"
    SESSION_TOOLSET_POLICY = "session_toolset_policy"
    PERMISSION_MODE = "permission_mode"
    #: A person switched its toolset off for this agent, or this install holds it back until a person allows it.
    SWITCHED_OFF = "switched_off"
    HELD_BACK_BY_INSTALL = "held_back_by_install"
    CHAT_LANE_COST_TOOLSET = "chat_lane_cost_toolset"
    CHAT_LANE_COST_TOOL = "chat_lane_cost_tool"
    ADMISSION_NOT_ADMITTED = "admission_not_admitted"


#: Where an operator changes each deferral. ``non_core_rule_defer`` has none yet: the fork has not
#: decided its own harness tools' eager set (ruling R3 — they stay deferred until call counts are
#: measured), so there is no key to name.
_RESTORABLE_VIA: Mapping[DispositionReason, str] = {
    DispositionReason.PERSONA_DEFER: "agent_runtime.personas.<persona>.chat_lane_defer_tools",
    DispositionReason.CURATED_DEFAULT_DEFER: "tools.tool_search.defer",
    DispositionReason.MCP_DEFER: "tools.tool_search.never_defer",
}


def blocked_reason(
    name: str,
    *,
    requested_denies: Iterable[str] = (),
    registry_hygiene_denies: Iterable[str] = (),
    role_denies: Iterable[str] = (),
    persona_denies: Iterable[str] = (),
    level_denies: Iterable[str] = (),
    switched_off: Iterable[str] = (),
    held_back: Iterable[str] = (),
) -> DispositionReason:
    """The block's reason ladder — ONE spelling, read by the preview and the surface alike. ``level_denies``: what
    only the chat's permission mode holds back."""

    if name in set(switched_off):
        return DispositionReason.SWITCHED_OFF
    if name in set(held_back):
        return DispositionReason.HELD_BACK_BY_INSTALL
    if name in set(level_denies):
        return DispositionReason.PERMISSION_MODE
    if name in set(requested_denies):
        return DispositionReason.TURN_RUNTIME_BLOCK
    if name in set(registry_hygiene_denies):
        return DispositionReason.REGISTRY_HYGIENE
    if name in set(role_denies):
        return DispositionReason.ROLE_POLICY
    if name in set(persona_denies):
        return DispositionReason.PERSONA_SAFETY_POLICY
    return DispositionReason.SESSION_TOOL_POLICY


def is_mcp_tool_name(name: str) -> bool:
    """Whether ``name`` is an MCP server's tool (``mcp__<server>__<tool>``, upstream's spelling)."""

    from tools.mcp.schema import MCP_TOOL_NAME_PREFIX

    return str(name).startswith(MCP_TOOL_NAME_PREFIX)


@dataclass(frozen=True, slots=True)
class ToolDisposition:
    name: str
    state: str
    reason: DispositionReason | None = None
    #: The setting that put it here, where the reason alone does not say.
    setting: str | None = None

    def row(self) -> dict[str, Any]:
        row: dict[str, Any] = {"reason": self.reason.value if self.reason is not None else None}
        via = self.setting or (_RESTORABLE_VIA.get(self.reason) if self.reason is not None else None)
        if self.reason is DispositionReason.CHECK_FN_UNAVAILABLE:
            from agent_runtime.chat_tools.tool_needs import tool_needs

            needs = tool_needs(self.name)
            via = needs.pop("restorable_via", None)
            row["needs"] = needs
        if via:
            row["restorable_via"] = via
        return row


@dataclass(frozen=True)
class ToolSurface:
    """Every requested name in exactly one state; the bridge listed apart (it is the cost layer's own)."""

    enabled_toolsets: tuple[str, ...]
    dispositions: tuple[ToolDisposition, ...]
    bridge: tuple[str, ...] = ()
    degraded: tuple[str, ...] = ()
    tool_search: str = ""
    #: The definitions to publish as ``agent.tools`` (assembled, before the block's prune).
    #: Never in the receipt — schema text is not observability material.
    tool_defs: tuple[dict[str, Any], ...] = field(default=(), repr=False, compare=False)
    #: ``{name: tokens}`` of every definition the assembly held, deferred ones in full.
    sizes: Mapping[str, int] = field(default_factory=dict, repr=False, compare=False)

    def names(self, state: str) -> list[str]:
        return sorted(d.name for d in self.dispositions if d.state == state)

    @property
    def eager(self) -> list[str]:
        return self.names(STATE_EAGER)

    @property
    def deferred(self) -> list[str]:
        return self.names(STATE_DEFERRED)

    @property
    def unavailable(self) -> list[str]:
        return self.names(STATE_UNAVAILABLE)

    @property
    def blocked(self) -> list[str]:
        return self.names(STATE_BLOCKED)

    def by_name(self) -> dict[str, ToolDisposition]:
        return {d.name: d for d in self.dispositions}

    @property
    def resolution_id(self) -> str:
        """Over the non-MCP names only (module docstring): a preview without the live MCP list
        and the factory with it hash the same material."""

        material = {
            "enabled_toolsets": sorted(self.enabled_toolsets),
            "bridge": sorted(self.bridge),
            **{
                state: sorted(
                    (d.name, d.reason.value if d.reason is not None else None)
                    for d in self.dispositions if d.state == state and not is_mcp_tool_name(d.name)
                )
                for state in STATES
            },
        }
        encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return f"toolsurf_{hashlib.sha256(encoded).hexdigest()[:16]}"

    def receipt(self) -> dict[str, Any]:
        """Schema v2 (plan §2c): names, reasons, sizes and counts — never a schema body. MCP names
        are under ``mcp`` (same state keys) and counted as ``mcp_<state>``.

        ``size_tokens`` on a row is what the tool costs in a message that carries it. ``sizes`` totals them per
        state, MCP tools included; ``sent`` is what every message carries: the eager tools and
        ``search_tools``, the ones Hermes adds itself to reach the deferred."""

        from agent_runtime.chat_tools.tool_names import registered_tool_tokens

        # A tool that cannot run has no definition in the assembly: its registered one is measured.
        sizes = {**registered_tool_tokens(d.name for d in self.dispositions if d.name not in self.sizes), **self.sizes}
        totals = {state: sum(sizes[d.name] for d in self.dispositions if d.state == state) for state in STATES}
        search_tools = {name: {"size_tokens": sizes.get(name, 0)} for name in sorted(self.bridge)}
        totals["search_tools"] = sum(row["size_tokens"] for row in search_tools.values())
        rows = {state: {} for state in STATES}
        mcp = {state: {} for state in STATES}
        for d in sorted(self.dispositions, key=lambda item: item.name):
            (mcp if is_mcp_tool_name(d.name) else rows)[d.state][d.name] = {
                **d.row(), "size_tokens": sizes[d.name]}
        counts = {state: len(rows[state]) for state in STATES}
        counts["bridge"] = len(self.bridge)
        counts["callable_by_name"] = counts[STATE_EAGER] + counts[STATE_DEFERRED] + counts[STATE_UNAVAILABLE]
        counts.update({f"mcp_{state}": len(mcp[state]) for state in STATES})
        return {
            "schema_version": TOOL_SURFACE_SCHEMA_VERSION,
            "resolution_id": self.resolution_id,
            "enabled_toolsets": list(self.enabled_toolsets),
            "tool_search": self.tool_search,
            **rows,
            "mcp": mcp,
            "bridge": sorted(self.bridge),
            "search_tools": search_tools,
            "counts": counts,
            "sizes": {"estimate": True, "method": SIZE_METHOD, **totals,
                      "sent": totals[STATE_EAGER] + totals["search_tools"]},
            "degraded": list(self.degraded),
        }

    def with_block(
        self, blocked_tool_names: Iterable[str] = (), *, admission_stripped_toolsets: Iterable[str] = (),
    ) -> ToolSurface:
        """This surface with the run's block applied: a blocked name leaves every other state. A read-only run's
        (:class:`AllToolsBut`) says of each name whether the chat would have it otherwise: one kept off without it
        too keeps that reason, and one that cannot run stays among those."""

        from agent_runtime.chat_tools.permission_default import cost_cut_applies
        from agent_runtime.chat_tools.personas import PERSONA_BLOCKED_TOOLS, REGISTRY_HYGIENE_BLOCKED_TOOLS
        from agent_runtime.vocabulary import PERMISSION_MODE_READ_ONLY

        block = as_block(blocked_tool_names)
        level: frozenset[str] = frozenset()
        if isinstance(block, AllToolsBut):
            off_anyway = REGISTRY_HYGIENE_BLOCKED_TOOLS | (
                PERSONA_BLOCKED_TOOLS if cost_cut_applies(PERMISSION_MODE_READ_ONLY) else frozenset())
            level = frozenset(d.name for d in self.dispositions if d.name in block) - off_anyway
        rows = [
            ToolDisposition(d.name, STATE_BLOCKED, blocked_reason(
                d.name, registry_hygiene_denies=REGISTRY_HYGIENE_BLOCKED_TOOLS,
                persona_denies=PERSONA_BLOCKED_TOOLS, level_denies=level,
            )) if d.name in block and d.state != STATE_BLOCKED and not (
                d.name in level and d.state == STATE_UNAVAILABLE) else d
            for d in self.dispositions
        ]
        known = {d.name for d in rows}
        for toolset in admission_stripped_toolsets or ():
            for name in sorted(requested_tool_names([str(toolset)]) - known):
                rows.append(ToolDisposition(name, STATE_BLOCKED, DispositionReason.ADMISSION_NOT_ADMITTED))
                known.add(name)
        return replace(self, dispositions=tuple(rows))

    @classmethod
    def constructor_form(
        cls, tool_defs: Iterable[dict[str, Any]], *, enabled_toolsets: Iterable[str] | None,
        degraded: Iterable[str],
    ) -> ToolSurface:
        """The surface of a list nobody re-assembled (the fault path): what stands, eager, recorded."""

        from agent_runtime.chat_tools.downstream_schema import wire_tool_tokens
        from tools.tool_labels import BRIDGE_TOOL_NAMES

        tool_defs = list(tool_defs)
        names = [_def_name(td) for td in tool_defs]
        return cls(
            enabled_toolsets=tuple(enabled_toolsets or ()),
            dispositions=tuple(
                ToolDisposition(n, STATE_EAGER) for n in dict.fromkeys(names)
                if n and n not in BRIDGE_TOOL_NAMES
            ),
            bridge=tuple(sorted({n for n in names if n in BRIDGE_TOOL_NAMES})),
            degraded=tuple(degraded),
            sizes=wire_tool_tokens(tool_defs),
        )


def registered_toolset(name: str) -> str | None:
    """The toolset a tool REGISTERS into (manifest for builtins, the live registry otherwise)."""

    from tools.registry import registry
    from agent_runtime.chat_tools.toolset_manifest import builtin_toolset_for_tool

    toolset = builtin_toolset_for_tool(name)
    if toolset is None:
        try:
            toolset = registry.get_toolset_for_tool(name)
        except Exception:
            toolset = None
    return str(toolset) if toolset else None


def _toolset_closure(enabled: Iterable[str]) -> set[str]:
    """The enabled toolsets and every toolset they include, transitively."""

    from tools import toolsets
    seen: set[str] = set()
    stack = [str(name) for name in enabled]
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        spec = toolsets.get_toolset(name) or {}
        stack.extend(str(child) for child in spec.get("includes") or ())
    return seen


def requested_tool_names(
    enabled_toolsets: Iterable[str] | None, disabled_toolsets: Iterable[str] | None = None
) -> set[str]:
    """The names the toolset selection REQUESTS, before any check_fn — upstream's definitions.

    ``toolsets.resolve_toolset`` is the definition ``tools.schemas`` selects by. The preview's
    ``tool_names.cached_tool_names_for_toolsets`` answers a different question (which tools
    REGISTER into a toolset) and so cannot see ``browser_exec``, which upstream's ``browser``
    toolset lists by name while it registers into ``browser-use`` (note §5 item 2).
    """

    from tools import toolsets
    from agent_runtime.chat_tools.harness_toolset import ensure_harness_core

    ensure_harness_core()
    names: set[str] = set()
    for toolset in (["all"] if enabled_toolsets is None else list(enabled_toolsets)):
        names.update(toolsets.resolve_toolset(str(toolset)))
    for toolset in disabled_toolsets or ():
        # A bundle re-lists the core without owning it; disabling one removes its delta only
        # (upstream's own helper for exactly this — ``tools.toolsets._apply_toolset_selection``).
        spec = toolsets.get_toolset(str(toolset)) or {}
        if str(toolset).startswith("hermes-") or spec.get("posture"):
            names.difference_update(toolsets.bundle_non_core_tools(str(toolset)))
        else:
            names.difference_update(toolsets.resolve_toolset(str(toolset)))
    try:
        for toolset in toolsets.profile_role_toolsets()[1]:
            names.difference_update(toolsets.resolve_toolset(toolset))
    except Exception:  # pragma: no cover - a profile meta read fault reserves nothing
        pass
    return names


def _family(toolset: str | None) -> str:
    return re.split(r"[-_]", str(toolset or ""), maxsplit=1)[0]


def _swap_families(available: set[str], closure: set[str]) -> set[str]:
    """Toolset families an available name entered from OUTSIDE the enabled closure — listed by
    name in a toolset it does not register into (``browser_exec``: upstream's ``browser`` toolset
    names it, it registers into ``browser-use``). That is what a backend swap looks like."""

    families: set[str] = set()
    for name in available:
        toolset = registered_toolset(name)
        if toolset and toolset not in closure:
            families.add(_family(toolset))
    families.discard("")
    return families


def _unavailable_reason(name: str, *, swap_families: set[str]) -> DispositionReason:
    """``backend_swap`` when a swap target of this name's toolset family is on the surface;
    otherwise its check_fn said no."""

    if _family(registered_toolset(name)) in swap_families:
        return DispositionReason.BACKEND_SWAP
    return DispositionReason.CHECK_FN_UNAVAILABLE


def _deferred_reason(
    name: str, *, curated: frozenset, persona: frozenset, config: Any
) -> DispositionReason | None:
    """Ask upstream's classifier which rule moved ``name``: the rule alone, the curated list, the
    persona's list — the most structural answer first (removing the persona's name would not
    un-defer a tool the rule defers)."""

    from tools.deferral import is_deferrable_tool_name

    if is_deferrable_tool_name(name, frozenset(), config=config):
        return (DispositionReason.MCP_DEFER
                if str(registered_toolset(name) or "").startswith("mcp-")
                else DispositionReason.NON_CORE_RULE_DEFER)
    if name in curated and is_deferrable_tool_name(name, curated, config=config):
        return DispositionReason.CURATED_DEFAULT_DEFER
    if name in persona and is_deferrable_tool_name(name, persona, config=config):
        return DispositionReason.PERSONA_DEFER
    return None


def _partition(
    requested: set[str], *, available: set[str], wire: set[str], closure: set[str],
    promoted: frozenset, off: bool, curated: frozenset, persona: frozenset, config: Any,
) -> list[ToolDisposition]:
    """Every requested or available name in exactly one state, with the rule that put it there."""

    from agent_runtime.chat_tools.never_defer import always_sent_tool_names
    from tools.deferral import BRIDGE_TOOL_NAMES

    always = always_sent_tool_names()
    swap_families = _swap_families(available, closure)
    dispositions: list[ToolDisposition] = []
    for name in sorted((requested | available) - BRIDGE_TOOL_NAMES):
        if name not in available:
            dispositions.append(ToolDisposition(
                name, STATE_UNAVAILABLE, _unavailable_reason(name, swap_families=swap_families)))
        elif name in wire:
            reason = setting = None
            if name in promoted:
                reason = DispositionReason.PROMOTED_EAGER
                # MUTATION: leave it out and test_a_tool_the_config_always_sends_names_the_setting has none.
                setting = None if name in always else "tools.tool_search.never_defer"
            elif off and _deferred_reason(name, curated=curated, persona=persona, config=config):
                reason = DispositionReason.TOOL_SEARCH_OFF
            dispositions.append(ToolDisposition(name, STATE_EAGER, reason, setting))
        else:
            dispositions.append(ToolDisposition(
                name, STATE_DEFERRED,
                _deferred_reason(name, curated=curated, persona=persona, config=config)))
    return dispositions


def _kept_off(enabled: list[str] | None, disabled: Iterable[str]) -> list[ToolDisposition]:
    """The tools of the enabled toolsets that a switch or this install keeps off, each with which of the two."""

    from agent_runtime.install_roots import read_switched_off, withheld_by_the_install
    from hermes_constants import get_hermes_home

    home, rows = get_hermes_home(), {}
    for reason, toolsets in (
        (DispositionReason.SWITCHED_OFF, [str(row["toolset"]) for row in read_switched_off(home)]),
        (DispositionReason.HELD_BACK_BY_INSTALL, withheld_by_the_install(home)),
    ):
        for toolset in toolsets:
            if toolset in disabled:
                gone = requested_tool_names(enabled) - requested_tool_names(enabled, [toolset])
                rows.update({name: reason for name in gone if name not in rows})
    return [ToolDisposition(name, STATE_BLOCKED, rows[name]) for name in sorted(rows)]


def assemble_surface(
    raw: Iterable[dict[str, Any]],
    *,
    enabled_toolsets: Iterable[str] | None,
    disabled_toolsets: Iterable[str] | None = None,
    defer_tools: Iterable[str] = (),
    context_length: int | None = None,
    tool_search_config: Any = None,
    extras: Iterable[dict[str, Any]] = (),
    extras_ride_eager: bool = False,
) -> ToolSurface:
    """The assembly and its account, over definitions already read: the ONE function both the
    tool form's owner (``chat_lane_tool_form``, which memoizes the read) and the preview
    (:func:`compute_tool_surface`) call. ``tool_defs`` is the form the owner publishes —
    upstream's ``assemble_tool_defs`` over raw + extras with the persona's names deferred, then
    ``ensure_tool_describe_present``; with ``tool_search.enabled: off``, raw + extras as they
    stand. The run's block is applied after (:meth:`ToolSurface.with_block`), as the owner prunes.
    ``extras_ride_eager`` is the CONSTRUCTOR's form (upstream assembles the lane's definitions and
    appends the post-build extras after it): the account of an actor the owner never re-assembled.
    """

    from tools.deferral import BRIDGE_TOOL_NAMES, assemble_tool_defs, load_config
    from agent_runtime.chat_tools.downstream_schema import wire_tool_tokens
    from agent_runtime.chat_tools.tool_describe import ensure_tool_describe_present
    from agent_runtime.chat_tools.never_defer import never_defer_tool_names

    raw = list(raw or ())
    enabled = None if enabled_toolsets is None else [str(name) for name in enabled_toolsets]
    disabled = [str(name) for name in disabled_toolsets or ()] or None
    base = tool_search_config or load_config()
    persona = frozenset(str(n).strip() for n in defer_tools or () if str(n).strip())
    curated = frozenset(base.effective_defer_tools)
    config = replace(base, defer_tools=curated | persona)
    off = base.enabled == "off"

    raw_names = {_def_name(td) for td in raw}
    extra_defs = [td for td in extras or () if _def_name(td) not in raw_names
                  and _def_name(td) not in BRIDGE_TOOL_NAMES]
    if off:
        tool_defs = raw + extra_defs
    else:
        assembled = raw if extras_ride_eager else raw + extra_defs
        assembly = assemble_tool_defs(assembled, context_length=context_length or None, config=config)
        tool_defs = ensure_tool_describe_present(assembly.tool_defs) + (extra_defs if extras_ride_eager else [])
    wire = {_def_name(td) for td in tool_defs}

    available = (raw_names | {_def_name(td) for td in extra_defs}) - BRIDGE_TOOL_NAMES
    degraded: tuple[str, ...] = ()
    try:
        dispositions = _partition(
            requested_tool_names(enabled, disabled), available=available, wire=wire,
            closure=_toolset_closure(enabled or ()), promoted=never_defer_tool_names(config),
            off=off, curated=curated, persona=persona, config=config,
        )
        dispositions += _kept_off(enabled, disabled or ())
    except Exception as exc:  # the account never costs the form its cost cut
        # The form stands; the account says it could not be taken (``account:<Exc>``) and
        # reports what it does know, the wire, eager.
        dispositions = [ToolDisposition(n, STATE_EAGER) for n in sorted(wire - BRIDGE_TOOL_NAMES)]
        degraded = (f"account:{type(exc).__name__}",)
    return ToolSurface(
        enabled_toolsets=tuple(enabled or ()),
        dispositions=tuple(dispositions),
        bridge=tuple(sorted(wire & BRIDGE_TOOL_NAMES)),
        degraded=degraded,
        tool_search=str(base.enabled),
        tool_defs=tuple(tool_defs),
        sizes=wire_tool_tokens([*raw, *extra_defs, *tool_defs]),
    )


def sends_its_memory_itself(blocked: Iterable[str] | None) -> bool:
    """Whether a run may use its memory tools and no tool search: behind a search that is not there they would be gone."""

    from tools.tool_labels import BRIDGE_TOOL_NAMES

    return isinstance(blocked, AllToolsBut) and not blocked.allowed.isdisjoint(MEMORY_TOOLS) and blocked.allowed.isdisjoint(
        BRIDGE_TOOL_NAMES)


def search_settings(blocked: Iterable[str] | None) -> Any:
    """The tool-search settings of a run with this block: the install's, but for one that :func:`sends_its_memory_itself`."""

    from tools.deferral import load_config

    base = load_config()
    # MUTATION: answer ``base`` and test_the_switch_says_which_memory_tools_are_sent has no session_search.
    return replace(base, never_defer=(*base.never_defer, *MEMORY_TOOLS)) if sends_its_memory_itself(blocked) else base


def compute_tool_surface(
    *,
    enabled_toolsets: Iterable[str] | None,
    disabled_toolsets: Iterable[str] | None = None,
    blocked_tool_names: Iterable[str] = (),
    defer_tools: Iterable[str] = (),
    context_length: int | None = None,
    tool_search_config: Any = None,
    extras: Iterable[dict[str, Any]] = (),
    admission_stripped_toolsets: Iterable[str] = (),
) -> ToolSurface:
    """The surface one agent would ship, read from scratch: the preview's door (``persona
    tool-diff``). Raises on a fault; the preview reports it.

    ``admission_stripped_toolsets`` is the caller's ``mcp_admission.resolve.admission_strips``
    answer — this module is policy, admission is a store.
    """

    import tools.schemas

    enabled = None if enabled_toolsets is None else [str(name) for name in enabled_toolsets]
    disabled = [str(name) for name in disabled_toolsets or ()] or None
    raw = tools.schemas.get_tool_definitions(
        enabled_toolsets=enabled, disabled_toolsets=disabled, quiet_mode=True,
        skip_tool_search_assembly=True,
    ) or []
    return assemble_surface(
        raw, enabled_toolsets=enabled, disabled_toolsets=disabled, defer_tools=defer_tools,
        context_length=context_length, tool_search_config=tool_search_config or search_settings(blocked_tool_names),
        extras=extras,
    ).with_block(blocked_tool_names, admission_stripped_toolsets=admission_stripped_toolsets)


def not_computed(reason: str) -> dict[str, Any]:
    """The typed absence of a surface: a reader says WHY there is no account, never nothing."""

    return {"schema_version": TOOL_SURFACE_SCHEMA_VERSION, "state": "not_computed", "reason": str(reason)}


__all__ = [
    "AGENT_SURFACE_ATTR",
    "STATES",
    "DispositionReason",
    "ToolDisposition",
    "ToolSurface",
    "assemble_surface",
    "blocked_reason",
    "compute_tool_surface",
    "is_mcp_tool_name",
    "not_computed",
    "requested_tool_names",
    "search_settings",
    "sends_its_memory_itself",
]
