"""A harness notice steered into a turn reaches the operator transcript as a typed, titled notice.

RT-RUNTIME-NOTICE-ROW-SHIPS-RAW-NOTE: a ``display_kind: runtime_notice`` row (the wall-budget
checkpoint, the MCP availability update) used to ship as a plain system message whose body was the
model-facing note, envelope and all, while its operator title went unused.
RT-ITERATION-LIMIT-NUDGE-STORED-AS-USER: the tool-iteration limit's summary request was a plain
role-user row the transcript served as the operator's own message.
"""

from __future__ import annotations


from types import SimpleNamespace

from agent_runtime.upstream_doors import PendingSteer
from tests._downstream.split_package_source import patch_where_bound

NOTE = "[harness] Wall budget nearly exhausted: 12s left. Wrap up."


def test_the_engaged_checkpoint_and_the_mcp_notice_steer_their_codes(monkeypatch):
    """The two runtime emitters stamp their codes: ``WallBudgetCheckpoint.engage`` and the MCP lane's
    execution-time admission notice.

    MUTATION: pass ``RUNTIME_NOTICE_TOOL_AVAILABILITY`` in ``budget.py``'s engage and this reddens
    (recorded red 2026-11-09); drop the ``code=`` read in ``PendingSteer.from_text`` and it reddens too."""

    import agent_runtime.mcp.admission as mcp_admission
    from agent_runtime.chat_turn import WallBudgetCheckpoint
    from agent_runtime.chat_turn.engine.profile_runner.mcp_lane import _steer_mcp_admission_notice
    from agent_runtime.chat_turn import TurnWallBudget

    steered = []
    agent = SimpleNamespace(steer=steered.append)
    checkpoint = WallBudgetCheckpoint(TurnWallBudget(total_seconds=540.0, deadline_epoch=1_540.0),
                                      clock=lambda: 1_500.0)
    checkpoint.bind(agent)
    assert checkpoint.engage(trigger="wall_budget_tool_gate")
    patch_where_bound(monkeypatch, mcp_admission, "render_mcp_admission_line", lambda *_a, **_k: "- qa: unavailable")
    assert _steer_mcp_admission_notice(agent, None, SimpleNamespace(degraded=True))
    assert [(n.display_text, n.notice_code) for n in steered] == [
        ("Time budget checkpoint", "wall_checkpoint"), ("Tool availability update", "tool_availability")]
    assert [PendingSteer.from_text(n).rows()[0]["display_metadata"]["notice_code"] for n in steered] == [
        "wall_checkpoint", "tool_availability"]
