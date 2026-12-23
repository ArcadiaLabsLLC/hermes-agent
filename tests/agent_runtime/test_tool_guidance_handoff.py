"""The hand-off guidance line: which of delegate_task / agent_chat_send / Work to pick.

RT-DELEGATE-VS-CHAT-VS-WORK (plan ``p10-agent-2026-10-19.md`` §4). The line rides the
``eternia-harness.tool-guidance`` plugin section, gated on BOTH hand-off tools being in
the session (``_gate_open``: every name in the gate present). The Work clause is joined
onto it only when a ``WORK_SUBMIT_TOOLS`` verb is present too — inert today, since every
persona lane blocks the kanban toolset.

Killing mutations (2026-10-19), reds recorded in the landing commit:
``_gate_open`` -> ``any`` reds ``test_the_line_renders_only_with_both_hand_off_tools``;
``_work_clause_gate`` without the Work verbs reds ``test_the_work_clause_waits_for_a_work_verb``.
"""

from __future__ import annotations

import importlib

import pytest

from agent_runtime.turn_context import (
    DELEGATION_HANDOFF_GUIDANCE, DELEGATION_HANDOFF_WORK_CLAUSE, TOOL_DESCRIBE_GUIDANCE, WORK_SUBMIT_TOOLS)

_HANDOFF = ("delegate_task", "agent_chat_send")


@pytest.fixture(autouse=True)
def _scratch_workspace(tmp_path, monkeypatch):
    """The prompt build's git probe runs in a scratch repo, never the checkout
    (FH-GIT-AUDIT-TOOL-GUIDANCE-STATUS)."""
    from tests._downstream.scratch_workspace import scratch_git_workspace

    return scratch_git_workspace(tmp_path, monkeypatch)


def _plugin():
    return importlib.import_module("plugins.eternia-harness")


def _render(*tools: str) -> str:
    return _plugin().render_tool_guidance({"tool_names": ",".join(sorted({"tool_describe", *tools}))})


def test_the_line_renders_only_with_both_hand_off_tools():
    assert _render(*_HANDOFF).count(DELEGATION_HANDOFF_GUIDANCE) == 1
    assert DELEGATION_HANDOFF_GUIDANCE not in _render("delegate_task")
    assert DELEGATION_HANDOFF_GUIDANCE not in _render("agent_chat_send")
    assert DELEGATION_HANDOFF_GUIDANCE not in _render("read_file")


def test_the_work_clause_waits_for_a_work_verb():
    assert WORK_SUBMIT_TOOLS == frozenset({"kanban_create"})
    assert "submit Work" not in _render(*_HANDOFF)
    with_work = _render(*_HANDOFF, *WORK_SUBMIT_TOOLS)
    joined = DELEGATION_HANDOFF_GUIDANCE.removesuffix(".") + DELEGATION_HANDOFF_WORK_CLAUSE
    assert joined in with_work.splitlines(), "the clause is joined onto the hand-off line, not a new line"
    # a Work verb without both hand-off tools opens nothing
    assert "submit Work" not in _render("delegate_task", *WORK_SUBMIT_TOOLS)


def test_the_four_fixed_lines_render_as_before():
    """Four since FH-BROWSER-GUIDANCE-GATED-ON-DELETED-TOOL: the browser precondition line was gated
    on browser_navigate, which upstream v0.23.1 deleted, and named its deleted per-action tools."""
    plugin = _plugin()
    assert [attr for gate, attr in plugin._TOOL_GUIDANCE[:4]] == [
        "TOOL_DESCRIBE_GUIDANCE", "SHELL_TOOL_PREFERENCE_GUIDANCE", "CLARIFY_CHOICES_GUIDANCE",
        "SKILL_MANAGE_CONFIRM_GUIDANCE"]
    assert all(isinstance(gate, str) for gate, _ in plugin._TOOL_GUIDANCE[:4])
    assert _render() == TOOL_DESCRIBE_GUIDANCE
