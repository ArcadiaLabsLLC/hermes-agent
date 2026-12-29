"""What a chat's agent may use and what that costs, as a person sees it beside a real turn on the session owner."""

from __future__ import annotations

import json
import math

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(90)


def _shown(persona, session_id):
    """The tool surface Eternia reads for the chat's next message."""
    from agent_runtime.chat_tools import preview_tool_surface

    return preview_tool_surface(persona, session_id, "unbounded", {})


def test_the_sizes_shown_are_the_sizes_of_the_tools_a_turn_sends(persona_turns):  # noqa: F811
    """Killing mutation: leave ``search_tools`` out of ``sent`` in ``ToolSurface.receipt``."""
    authority, model, persona = persona_turns
    turn = authority.turn()
    wire = {tool["function"]["name"]: math.ceil(len(json.dumps(tool, ensure_ascii=False, separators=(",", ":"))) / 4)
            for tool in model.requests[0]["tools"]}
    shown = _shown(persona, turn.session_id)
    assert {name: row["size_tokens"] for name, row in {**shown["eager"], **shown["search_tools"]}.items()} == wire
    assert shown["sizes"]["sent"] == sum(wire.values()) and shown["sizes"]["estimate"] is True
    assert "tool_search" in shown["search_tools"] and shown["deferred"]
    for state in ("eager", "deferred", "unavailable", "blocked"):
        assert shown["sizes"][state] == sum(row["size_tokens"] for row in shown[state].values())
        assert all(row["size_tokens"] > 0 for row in shown[state].values())
