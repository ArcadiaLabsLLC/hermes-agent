"""``runtime.work.running.scoped`` rows carry what Eternia shows on a collapsed running row.

Row ``RT-PKG-THE-SCOPED-RUNNING-WORK-ROWS-CARRY-WHAT-ETERNIA-SHOWS-AT-A-GLANCE``: the console's
running tool card (its clock, limit, quiet time and last output line), Steer and the agent's live
activity read the scoped call, not the snapshot frame. Driven through the serve dispatcher over a
real turn of the session owner blocked on a real foreground command (the desk of
``test_owner_running_calls``), each key compared with the projection's own row; and a quiet
tool polled twice still answers ``unchanged``, its clocks ticking.
"""

from __future__ import annotations

import pytest

from agent_runtime.running_work import KIND_CHAT_TURN, KIND_TOOL_CALL, build_running_work
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_owner_running_calls import (  # noqa: F401  (fixtures)
    CANCEL, SCOPED, _shell, chat, desk, persona_turns, shared_owner)

pytestmark = pytest.mark.timeout(240)  # a real gateway start
MARKER = "RW2-LIVE-MARKER"
STILL_TOOL_CALL_KEYS = ("tool_call_id", "command", "tool_name", "timeout_seconds", "tail_preview")


def _by_kind(rows: list[dict]) -> dict[str, dict]:
    return {row["kind"]: row for row in rows}


def test_a_running_turn_and_its_tool_call_carry_the_cards_facts_and_a_quiet_one_reads_unchanged(desk):  # noqa: F811
    scope = {"session_id": desk.chat["session_id"]}
    running = desk.send(_shell(f"echo {MARKER}; sleep 50"), {"text": "ok"})
    wait_for(lambda: [row for row in desk.rows("tool_call") if MARKER in str(row.get("tail_preview"))], 60)
    first = desk.ask(SCOPED, **scope)["result"]
    lean, full = _by_kind(first["rows"]), _by_kind(build_running_work()["rows"])

    turn, call = lean[KIND_CHAT_TURN], lean[KIND_TOOL_CALL]
    assert turn["steerable"] is full[KIND_CHAT_TURN]["steerable"]
    tool, full_tool = turn["current_tool"], full[KIND_CHAT_TURN]["current_tool"]
    assert (tool["name"], tool["call_id"], tool["timeout_seconds"]) == ("terminal", "call_1", 60)
    assert (tool["name"], tool["call_id"], tool["timeout_seconds"]) == (
        full_tool["name"], full_tool["call_id"], full_tool["timeout_seconds"])
    assert isinstance(tool["elapsed_seconds"], int)
    # The command the current tool runs, as the projection bounded it
    # (RT-PKG-THE-SCOPED-RUNNING-ROW-CARRIES-ITS-CURRENT-TOOLS-COMMAND).
    # Mutation: drop ``preview`` from ``scoped.CURRENT_TOOL_KEYS`` -> red.
    assert tool["preview"] == full_tool["preview"] and "sleep 50" in tool["preview"]
    for key in STILL_TOOL_CALL_KEYS:
        assert call[key] == full[KIND_TOOL_CALL][key], key
    assert call["tool_call_id"] == "call_1" and MARKER in call["tail_preview"]
    assert isinstance(call["seconds_since_output"], (int, float))
    # Each kind's own keys stay on its kind; the rest of the detail stays the peek's.
    for heavy in ("command", "tail_preview", "tool_call_id", "plan", "progress", "pid"):
        assert heavy not in turn, heavy
    assert "steerable" not in call and "pid" not in call and "progress" not in call

    def ticked() -> bool:
        now = _by_kind(desk.ask(SCOPED, **scope)["result"]["rows"])
        return (now[KIND_TOOL_CALL]["seconds_since_output"] != call["seconds_since_output"]
                and now[KIND_CHAT_TURN]["current_tool"]["elapsed_seconds"] != tool["elapsed_seconds"])

    wait_for(ticked, 10, interval=0.25, what="the tool's clocks to tick between polls")
    quiet = desk.ask(SCOPED, **scope, since_revision=first["revision"])["result"]
    assert quiet == {"scope": scope, "unchanged": True, "generated_at": quiet["generated_at"],
                     "revision": first["revision"]}
    desk.ask(CANCEL, work_id=call["work_id"])
    running.join(30)
