"""Each requirement row says how serious it is (RT-PKG-A-MISSING-REQUIREMENT-SAYS-HOW-SERIOUS-IT-IS).

Eternia reads ``severity`` off the rows ``runtime.persona.permission.preview`` sends instead of keeping its own
per-code table.
"""

from __future__ import annotations

import dataclasses

import pytest

from agent_runtime.chat_tools import tool_visibility
from agent_runtime.chat_tools.tool_visibility import ToolVisibilityOptions, requirement_severity, resolve_tool_visibility
from agent_runtime.mcp import HARNESS_LANE
from tests.agent_runtime.persona_samples import sample_personas


@pytest.fixture(autouse=True)
def _clear_lane_label(monkeypatch):
    monkeypatch.delenv("HERMES_ENTRY_POINT_LANE", raising=False)


def test_a_requirement_row_carries_its_severity():
    persona = dataclasses.replace({p.id: p for p in sample_personas()}["qa"], required_mcp_servers=["launcher_qa"])

    rows = resolve_tool_visibility(persona, ToolVisibilityOptions(entry_point_lane=HARNESS_LANE))["requirement_failures"]

    assert [(row["code"], row["severity"]) for row in rows] == [("mcp_not_registered_on_lane", "by_design")]


@pytest.mark.parametrize(
    ("code", "severity"),
    [("mcp_server_not_configured", "denied"), ("unbound_root", "degraded"), ("tool_dropped_by_chat_lane_policy",
                                                                             "by_design"), ("never_heard_of", "degraded")],
)
def test_each_code_reads_one_severity(code, severity):
    assert requirement_severity(code) == severity


def test_every_code_a_producer_emits_has_a_severity():
    tool_visibility._guard_every_code_decided()
