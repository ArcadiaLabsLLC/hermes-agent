"""The deferred line an agent is told reads the tool surface its kept agent SETTLED on, never a preview: a preview never
saw the run's own MCP servers (prompt record ``ctx_74748dd3f4f23190``: told 15, had 49)."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from agent_runtime.chat_tools.chat_lane_tool_form import settled_surface_receipt
from agent_runtime.chat_tools.tool_surface import AGENT_SURFACE_ATTR
from agent_runtime.vocabulary import bind_persona_turn_agent
from tests.agent_runtime.test_mission_chat_turn_context import _build, _resolvers

_RECEIPT = {
    "deferred": {"memory": {"reason": "persona_defer",
                            "restorable_via": "agent_runtime.personas.<persona>.chat_lane_defer_tools"}},
    "unavailable": {},
    "mcp": {"deferred": {"mcp__launcher_qa__a": {"reason": "mcp_defer"}, "mcp__launcher_qa__b": {"reason": "mcp_defer"}}},
}


@pytest.mark.parametrize(("agent", "told"), [
    (SimpleNamespace(**{AGENT_SURFACE_ATTR: _RECEIPT}), True),
    (SimpleNamespace(**{AGENT_SURFACE_ATTR: {"state": "not_computed"}}), False),
    (None, False),
], ids=["settled", "not-computed", "no-agent-yet"])
def test_the_agent_is_told_the_settled_surface_and_no_receipt_costs_only_the_line(agent, told):
    with bind_persona_turn_agent(agent) if agent else nullcontext():
        context = _build(resolvers=_resolvers(settled_tool_surface=settled_surface_receipt))
    assert ("- 1 tool deferred (and 2 MCP tools), reachable through tool_search" in context.volatile_tail) is told
    assert "Dropped on this lane" in context.volatile_tail
