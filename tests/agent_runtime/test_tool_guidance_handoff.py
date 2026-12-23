"""The hand-off guidance line: which of delegate_task / agent_chat_send / Work to pick.

RT-DELEGATE-VS-CHAT-VS-WORK (manual ``docs/agent-runtime-harness/05-chat-turn-lane.md`` § Which hand-off an agent
picks). The line rides the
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

from agent_runtime.turn_context import (
    DELEGATION_HANDOFF_GUIDANCE, DELEGATION_HANDOFF_WORK_CLAUSE, WORK_SUBMIT_TOOLS)

_HANDOFF = ("delegate_task", "agent_chat_send")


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
