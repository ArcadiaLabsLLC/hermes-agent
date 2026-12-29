"""The preview and the factory are one answer: the measured 45-vs-27 cannot recur.

Plan: ``docs/agent-runtime-harness/archive/tool-visibility-authority-split-2026-10-08.md`` §0
and §3 slice 4. ``persona tool-diff`` reported 45 names for Neko while the turn shipped 27 — the
preview never ran the persona's defer, availability or the bridge. Now the preview
(``permission_operations.preview_tool_surface``, on the chat-lane bundle's ``tool_contract``) and the
factory (the tool form's owner, ``chat_lane_tool_form.apply_chat_lane_defer``) call one function
on one input; this test is the join itself.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.agent_runtime.chat_tools.test_chat_lane_defer import _BUILTINS, _MCP_VERBS, NEKO_DEFER, _names
from tests.agent_runtime.chat_tools.test_tool_search_downstream import _launcher_qa_registration
from tests.tools.test_tool_search import _td

#: The fork's harness tools, by the toolset each registers into (``agent_runtime/chat_tools/toolset_manifest.json``).
HARNESS_TOOLS = {
    "agent_chat_open": "agent_chat", "agent_chat_threads": "agent_chat",
    "agent_chat_installs": "agent_chat",
    "harness_query": "agent_chat",
}
ENABLED = ["harness_core", "mcp-launcher_qa"]
_BLOCK = ("skill_manage",)


@pytest.fixture
def harness_lane(monkeypatch):
    """``SimpleNamespace(raw, build_agent, registry)``: the recorded lane as the factory reads it."""

    import tools.schemas
    import tools.deferral as ts
    from agent_runtime.chat_tools.chat_lane_tool_form import clear_tool_form_memo

    with _launcher_qa_registration() as (registry, registered):
        for name, toolset in HARNESS_TOOLS.items():
            registry.register(name=name, toolset=toolset, schema={"name": name, "description": name},
                              handler=lambda args, **kw: "{}")
        mcp = [_td(name, f"launcher_qa {name}.") for name in registered
               if any(name.endswith(f"__{verb}") for verb in _MCP_VERBS)]
        raw = [_td(name, f"{name} does its job.") for name in (*_BUILTINS, *HARNESS_TOOLS)] + mcp
        monkeypatch.setattr(tools.schemas, "get_tool_definitions", lambda **_kw: list(raw))
        monkeypatch.setattr(ts, "load_config", lambda: ts.ToolSearchConfig.from_raw(None))
        monkeypatch.setattr(ts, "_profile_config_readonly", lambda: ts.ToolSearchConfig.from_raw(None))
        clear_tool_form_memo()

        def build_agent():
            """The constructor's form: the profile-wide assembly, as upstream builds it."""
            tools = ts.assemble_tool_defs(list(raw), context_length=272_000,
                                          config=ts.ToolSearchConfig.from_raw(None)).tool_defs
            return SimpleNamespace(
                tools=tools, valid_tool_names=_names(tools), enabled_toolsets=list(ENABLED),
                disabled_toolsets=None, context_compressor=SimpleNamespace(context_length=272_000),
            )

        yield SimpleNamespace(raw=raw, build_agent=build_agent, registry=registry)
        clear_tool_form_memo()


def test_the_preview_and_the_factory_agree_on_one_input(harness_lane, monkeypatch):
    import agent_runtime.chat_tools.chat_lane_bundle as CLB
    import agent_runtime.chat_tools.permission_operations as PO
    from agent_runtime.chat_tools.chat_lane_tool_form import apply_chat_lane_defer
    from agent_runtime.chat_tools.tool_surface import AGENT_SURFACE_ATTR

    contract = {"enabled_toolsets": list(ENABLED), "blocked_tool_names": list(_BLOCK),
                "chat_lane_defer_tools": sorted(NEKO_DEFER)}
    bundle = SimpleNamespace(permission_mode="unbounded", tool_contract=lambda: dict(contract),
                             defer_tools=tuple(sorted(NEKO_DEFER)),
                             admission=SimpleNamespace(server_names=("launcher_qa",)))
    monkeypatch.setattr(CLB, "chat_lane_bundle", lambda persona, *, session_id: bundle)

    agent = harness_lane.build_agent()
    apply_chat_lane_defer(agent, contract["chat_lane_defer_tools"], blocked=contract["blocked_tool_names"])
    factory = getattr(agent, AGENT_SURFACE_ATTR)
    preview = PO.preview_tool_surface(SimpleNamespace(id="neko_supervisor", hermes_profile=None), None, "unbounded", {})

    assert preview["contract_source"] == "chat_lane_bundle"
    extra = sorted(set(preview["eager"]) - set(factory["eager"]))
    missing = sorted(set(factory["eager"]) - set(preview["eager"]))
    assert preview["eager"] == factory["eager"], f"extra={extra} missing={missing}"
    assert preview["resolution_id"] == factory["resolution_id"]
    # Anti-vacuity: the factory's eager set IS the wire it published (block pruned), and the
    # persona's defer took names off it — the join compares two non-trivial answers.
    assert set(factory["eager"]) | set(factory["mcp"]["eager"]) | set(factory["bridge"]) == {d["function"]["name"] for d in agent.tools}
    assert factory["deferred"]["memory"]["reason"] == "persona_defer"
    assert "skill_manage" in factory["blocked"]


def test_a_persona_with_no_defer_list_still_carries_the_account(harness_lane):
    """The constructor's form is the wire for a persona with no ``chat_lane_defer_tools``; its
    first settle accounts it once, so the curated and non-core defers are reported, not silent."""

    from agent_runtime.chat_tools.chat_lane_tool_form import apply_chat_lane_defer, settle_turn_tool_form
    from agent_runtime.chat_tools.tool_surface import AGENT_SURFACE_ATTR

    agent = harness_lane.build_agent()
    shipped = [d["function"]["name"] for d in agent.tools]
    assert apply_chat_lane_defer(agent, ()) is False
    settle_turn_tool_form(agent, pin=False)
    receipt = getattr(agent, AGENT_SURFACE_ATTR, None)
    assert receipt is not None and receipt.get("state") != "not_computed", receipt
    assert receipt["deferred"]["process_manage"]["reason"] == "curated_default_defer"
    assert receipt["deferred"]["agent_chat_open"]["reason"] == "non_core_rule_defer"
    assert [d["function"]["name"] for d in agent.tools] == shipped, "the account never moves the form"
    assert sorted([*receipt["eager"], *receipt["mcp"]["eager"], *receipt["bridge"]]) == sorted(shipped)


def test_a_persona_with_no_defer_list_is_accounted_at_construction(harness_lane):
    """Turn 1 of a prewarmed actor reads the receipt before any turn settle: construction
    (which the prewarm pays, off the turn) leaves it, and the first settle keeps it."""

    from agent_runtime.chat_tools.chat_lane_tool_form import apply_chat_lane_defer, settle_turn_tool_form
    from agent_runtime.chat_tools.tool_surface import AGENT_SURFACE_ATTR

    agent = harness_lane.build_agent()
    shipped = [d["function"]["name"] for d in agent.tools]
    assert apply_chat_lane_defer(agent, ()) is False
    at_construction = getattr(agent, AGENT_SURFACE_ATTR, None)
    assert at_construction is not None and at_construction.get("state") != "not_computed", at_construction
    assert sorted([*at_construction["eager"], *at_construction["mcp"]["eager"], *at_construction["bridge"]]) == sorted(shipped)
    receipt = settle_turn_tool_form(agent, pin=False)
    assert receipt is not None and receipt.source == "unchanged"
    assert getattr(agent, AGENT_SURFACE_ATTR) == at_construction


def test_a_shell_preview_without_the_live_mcp_list_agrees_with_the_factory(harness_lane, monkeypatch):
    """The live gap (2026-10-09): ``persona tool-diff neko_supervisor`` said eager 19 /
    ``toolsurf_927c...`` while the turn's prompt record said eager 22 / ``toolsurf_97fc...``: the
    serve's process held launcher_qa's three promoted tools, the shell's had no MCP connection.
    The MCP names ride apart (``mcp``), so the core eager set and the resolution id are the part
    both processes can know, and they agree on it.

    Killing mutation: drop ``not is_mcp_tool_name(d.name)`` from ``ToolSurface.resolution_id``
    (or route MCP rows into the core states in ``receipt``) => red.
    """

    import tools.schemas

    import agent_runtime.chat_tools.chat_lane_bundle as CLB
    import agent_runtime.chat_tools.permission_operations as PO
    from agent_runtime.chat_tools.chat_lane_tool_form import apply_chat_lane_defer
    from agent_runtime.chat_tools.tool_surface import AGENT_SURFACE_ATTR, is_mcp_tool_name

    contract = {"enabled_toolsets": list(ENABLED), "blocked_tool_names": list(_BLOCK),
                "chat_lane_defer_tools": sorted(NEKO_DEFER)}
    bundle = SimpleNamespace(permission_mode="unbounded", tool_contract=lambda: dict(contract),
                             defer_tools=tuple(sorted(NEKO_DEFER)),
                             admission=SimpleNamespace(server_names=("launcher_qa",)))
    monkeypatch.setattr(CLB, "chat_lane_bundle", lambda persona, *, session_id: bundle)

    agent = harness_lane.build_agent()
    apply_chat_lane_defer(agent, contract["chat_lane_defer_tools"], blocked=contract["blocked_tool_names"])
    factory = getattr(agent, AGENT_SURFACE_ATTR)
    assert factory["mcp"]["eager"], "anti-vacuity: the factory's wire carries promoted MCP tools"

    # The shell: no MCP connection, so neither the definitions nor the registry hold launcher_qa.
    raw = [td for td in harness_lane.raw if not is_mcp_tool_name(td["function"]["name"])]
    monkeypatch.setattr(tools.schemas, "get_tool_definitions", lambda **_kw: list(raw))
    for name in [n for n in harness_lane.registry.get_all_tool_names() if is_mcp_tool_name(n)]:
        harness_lane.registry.deregister(name)
    preview = PO.preview_tool_surface(SimpleNamespace(id="neko_supervisor", hermes_profile=None), None, "unbounded", {})

    assert preview["mcp"] == {state: {} for state in ("eager", "deferred", "unavailable", "blocked")}
    assert preview["eager"] == factory["eager"]
    assert preview["counts"]["eager"] == factory["counts"]["eager"]
    assert preview["resolution_id"] == factory["resolution_id"]
