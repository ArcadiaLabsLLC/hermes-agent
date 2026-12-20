"""The tools that never defer behind tool search: the fork's promotions, the config extension and its check.

A promoted tool stays in the direct tool list on every turn whose toolsets produce it; deferring is upstream's
default for the rest. :func:`warn_unmatched_never_defer` reports a promotion that matches no registered tool.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from agent_runtime.vocabulary import register_process_state
from tools.mcp.schema import mcp_prefixed_tool_name, sanitize_mcp_name_component
from tools.tool_search_catalog import BRIDGE_TOOL_NAMES

__layer__ = "stores"  # it reads the launcher app functions store


def parse_never_defer(never_defer_raw) -> tuple[str, ...]:
    """The config's ``never_defer`` list: stripped, non-empty, never a bridge name, sorted."""
    never_defer_names: set[str] = set()
    if isinstance(never_defer_raw, (list, tuple)):
        for item in never_defer_raw:
            try:
                cleaned = str(item).strip()
            except Exception:
                continue
            if not cleaned or cleaned in BRIDGE_TOOL_NAMES:
                continue
            never_defer_names.add(cleaned)
    return tuple(sorted(never_defer_names))


#: Fork tools that stay in the direct tool list. ``skill_search`` is the eternia-harness plugin's tool
#: (toolset ``skills``); upstream defers every plugin tool, and it used to stay eager only by being
#: named in upstream's core list in ``toolsets.py`` (moved here, lane h11-fp 2026-09-29).
#: The Mission Board tools ride with them (``RT-BOARD-TOOLS-NOT-EVIDENT``): the runtime HUD tells an agent a
#: board exists (``runtime_hud.hud`` "- Board: …"), and a told agent must SEE how — never find the tools
#: only after a ``tool_search``. They are every tool registered into the ``board`` toolset
#: (``tests/tools/test_board_tools_ride_eager_downstream.py`` holds the two sets equal).
BOARD_TOOLS = frozenset({"board_card_add", "board_cards", "work_row"})
#: The opt-in ``schedule`` toolset's tools (``RT-SCHEDULE-TOOL-HIDDEN-FROM-OPTED-IN-AGENT``). A plugin tool, so
#: upstream deferred it: a persona whose profile declares ``schedule`` was sent 35 tools and not this one
#: (live, 2026-11-12). It is registered into a toolset only an opted-in profile declares, so naming it here
#: un-hides it for exactly those personas and grants nothing to anyone else
#: (``tests/agent_runtime/test_schedule_tool_sent_to_opted_in_agent.py`` holds the set equal to the toolset).
SCHEDULE_TOOLS = frozenset({"schedule_manage"})
# MUTATION: drop ``| SCHEDULE_TOOLS`` and test_schedule_tool_sent_to_opted_in_agent reddens (the tool is deferred).
#: The plan tool (``RT-PLAN-TOOL-IS-HIDDEN-BEHIND-TOOL-SEARCH``, owner 2026-11-14: "yes they should see the tool").
#: Upstream's curated ``tools.deferral.defer`` default names ``todo_list``; a direct call then answered
#: "does not exist" (live, 2026-11-14) and every Eternia plan surface reads what this tool writes. Promoted here,
#: not by editing upstream's default list, so the upstream footprint does not grow — the cost of that choice: a
#: user's own ``defer`` list cannot hide it (this set is checked first; the plan is a core surface). It grants
#: nothing: a session without the ``todo`` toolset still has no ``todo_list``. Measured 2026-11-14 (prompt_surface render):
#: +316 tool tokens a turn on every stock surface (its schema in, its catalog line out).
PLAN_TOOLS = frozenset({"todo_list"})
# MUTATION: drop ``| PLAN_TOOLS`` and test_plan_tool_rides_direct_by_default reddens (todo_list is deferred).
_BUILTIN_NEVER_DEFER = (frozenset({"agent_chat_send", "agent_chat_dispatches", "skill_search"})
                        | BOARD_TOOLS | SCHEDULE_TOOLS | PLAN_TOOLS)

#: MCP promotions, keyed by the server that produces them and spelled as that server EXPOSES each
#: tool. The registered name is derived below by the registry's own naming function — never typed by
#: hand: the first spelling of this set was the bare ``mcp_launcher_qa_open_app_tab`` while the
#: registry holds ``mcp__launcher_qa__mcp_launcher_qa_open_app_tab``, so the promotion matched
#: nothing and its pin, typed the same way, proved nothing (lane h-defer, owner run 2026-10-05).
#: The launcher_qa core verbs ride eagerly: a "screenshot news" turn spent two of its four model
#: round trips on tool_search + tool_describe before ``open_app_tab`` (owner run 2026-10-04). They
#: exist only in a run ADMITTED the ``launcher_qa`` server, so naming them here un-hides them for
#: exactly the personas that use it and grants nothing to anyone else.
#: ``capture_screenshot`` left the set (lane h-prompt-tools, ruling R2, 2026-10-05): zero calls on
#: record, and ``screenshot_window`` is the verb the screenshot skill teaches; it rides the listing.
_MCP_NEVER_DEFER_VERBS = {
    "launcher_qa": (
        "mcp_launcher_qa_open_app_tab",
        "mcp_launcher_qa_screenshot_window",
        "mcp_launcher_qa_launch_or_attach",
    ),
}
_MCP_NEVER_DEFER = {
    server: frozenset(mcp_prefixed_tool_name(server, verb) for verb in verbs)
    for server, verbs in _MCP_NEVER_DEFER_VERBS.items()
}
#: Every promoted MCP tool under its registered name: the set whose wire text is briefed
#: (``agent_runtime.chat_tools.downstream_schema.promoted_brief``), since the server's own manual rides eagerly.
PROMOTED_MCP_TOOLS: frozenset[str] = frozenset().union(*_MCP_NEVER_DEFER.values())
_NEVER_DEFER_TOOLS = _BUILTIN_NEVER_DEFER | PROMOTED_MCP_TOOLS


def never_defer_tool_names(config=None) -> frozenset[str]:
    """Promotions plus this connection's host preferences and config extension.

    Config EXTENDS the set; nothing in config can remove a hardcoded name.
    """
    if config is None:
        from tools.deferral import load_config_readonly

        config = load_config_readonly()  # no write on discovery
    from agent_runtime.chat_tools.app_functions.launcher_app_functions import always_loaded_app_function_tools

    return (_NEVER_DEFER_TOOLS | always_loaded_app_function_tools() |
            frozenset(getattr(config, "never_defer", None) or ()))


logger = logging.getLogger("tools.deferral")


@dataclass(frozen=True)
class UnmatchedNeverDefer:
    """A never-defer name that matches NO registered tool, so it un-hides nothing.

    ``source`` is ``"hardcoded"`` (this module's promotions) or ``"config"``
    (``tools.deferral.never_defer``); ``registered_as`` is the one registered name whose
    MCP tail equals it — the bare-verb spelling that hid the launcher_qa promotion for a day.
    """

    name: str
    source: str
    registered_as: Optional[str] = None

    def message(self) -> str:
        hint = (f"; the registry spells it {self.registered_as!r} — list that name"
                if self.registered_as else "")
        return (f"tool_search never_defer ({self.source}) name {self.name!r} matches no "
                f"registered tool, so it keeps nothing eager{hint}")


def _registered_spelling(name: str, registered: frozenset) -> Optional[str]:
    """The single registered MCP name whose ``__<tool>`` tail is ``name``, else None."""
    tail = "__" + sanitize_mcp_name_component(name)
    hits = sorted(r for r in registered if r.endswith(tail))
    return hits[0] if len(hits) == 1 else None


def unmatched_never_defer(registry=None, config=None) -> tuple[UnmatchedNeverDefer, ...]:
    """Every never-defer name that matches no registered tool, after registration.

    A hardcoded MCP promotion is checked only once its server registered SOMETHING in this
    process (a run that never admitted ``launcher_qa`` owes none of its names); a config name
    is always checked. The hardcoded built-in names are held by
    ``tests/agent_runtime/chat_tools/test_tool_search_downstream.py`` against the registration fixture instead:
    whether a plugin tool exists at runtime is the plugin's business, not a defect here.
    """
    if registry is None:
        from tools.registry import registry
    if config is None:
        from tools.deferral import load_config_readonly

        config = load_config_readonly()
    registered = frozenset(registry.get_all_tool_names())
    found: list[UnmatchedNeverDefer] = []
    for server, promoted in sorted(_MCP_NEVER_DEFER.items()):
        if registry.get_tool_names_for_toolset(f"mcp-{server}"):
            found += [UnmatchedNeverDefer(n, "hardcoded", _registered_spelling(n, registered))
                      for n in sorted(promoted - registered)]
    found += [UnmatchedNeverDefer(n, "config", _registered_spelling(n, registered))
              for n in config.never_defer if n not in registered]
    return tuple(found)


#: Each unmatched name already logged in this process, so a recomputation warns once.
UNMATCHED_WARNED: set[UnmatchedNeverDefer] = set()
register_process_state(__name__, UNMATCHED_WARNED.clear, holds=("UNMATCHED_WARNED",))


def warn_unmatched_never_defer(registry=None, config=None) -> tuple[UnmatchedNeverDefer, ...]:
    """Log each :class:`UnmatchedNeverDefer` once per process at WARNING; returns all of them.
    Runs on every tool-definitions recomputation, i.e. after each MCP registration change."""
    found = unmatched_never_defer(registry, config)
    for item in found:
        if item not in UNMATCHED_WARNED:
            UNMATCHED_WARNED.add(item)
            logger.warning(item.message())
    return found
