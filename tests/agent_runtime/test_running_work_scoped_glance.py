"""``runtime.work.running.scoped`` rows carry what Eternia shows on a collapsed running row.

Row ``RT-PKG-THE-SCOPED-RUNNING-WORK-ROWS-CARRY-WHAT-ETERNIA-SHOWS-AT-A-GLANCE``: the console's
running tool card (its clock, limit, quiet time and last output line), Steer and the agent's live
activity read the scoped call, not the snapshot frame. Driven through the serve dispatcher over a
REAL live turn blocked on a real foreground command (the harness of
``test_running_work_live_turns``), each key compared with the projection's own row; and a quiet
tool polled twice still answers ``unchanged``, its clocks ticking.
"""

from __future__ import annotations

import time

from agent_runtime.serve import serve_rpc
from agent_runtime.running_work import KIND_CHAT_TURN, KIND_TOOL_CALL, build_running_work
from tests.agent_runtime.test_running_work_live_turns import SESSION, _build, journal

METHOD = "runtime.work.running.scoped"
STILL_TOOL_CALL_KEYS = ("tool_call_id", "command", "tool_name", "timeout_seconds", "tail_preview")


def _call(params: dict) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "g", "method": METHOD, "params": params})["result"]


def _by_kind(rows: list[dict]) -> dict[str, dict]:
    return {row["kind"]: row for row in rows}


def test_a_running_turn_and_its_tool_call_carry_the_cards_facts(journal):
    with _build(register=True):
        lean = _by_kind(_call({"session_id": SESSION})["rows"])
        full = _by_kind(build_running_work()["rows"])

    turn, call = lean[KIND_CHAT_TURN], lean[KIND_TOOL_CALL]
    assert turn["steerable"] is full[KIND_CHAT_TURN]["steerable"]
    tool, full_tool = turn["current_tool"], full[KIND_CHAT_TURN]["current_tool"]
    assert (tool["name"], tool["call_id"], tool["timeout_seconds"]) == ("terminal", "call_build", 30)
    assert (tool["name"], tool["call_id"], tool["timeout_seconds"]) == (
        full_tool["name"], full_tool["call_id"], full_tool["timeout_seconds"])
    assert isinstance(tool["elapsed_seconds"], int)
    # The command the current tool runs, as the projection bounded it
    # (RT-PKG-THE-SCOPED-RUNNING-ROW-CARRIES-ITS-CURRENT-TOOLS-COMMAND).
    # Mutation: drop ``preview`` from ``scoped.CURRENT_TOOL_KEYS`` -> red.
    assert tool["preview"] == full_tool["preview"] and "sleep 6" in tool["preview"]
    for key in STILL_TOOL_CALL_KEYS:
        assert call[key] == full[KIND_TOOL_CALL][key], key
    assert call["tool_call_id"] == "call_build" and "RW2-LIVE-MARKER" in call["tail_preview"]
    assert isinstance(call["seconds_since_output"], (int, float))
    # Each kind's own keys stay on its kind; the rest of the detail stays the peek's.
    for heavy in ("command", "tail_preview", "tool_call_id", "plan", "progress", "pid"):
        assert heavy not in turn, heavy
    assert "steerable" not in call and "pid" not in call and "progress" not in call


def test_a_quiet_tool_polled_twice_answers_unchanged_while_its_clocks_tick(journal):
    with _build(register=True):
        first = _call({"session_id": SESSION})
        before = _by_kind(first["rows"])
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            time.sleep(0.25)
            now = _by_kind(_call({"session_id": SESSION})["rows"])
            if (now[KIND_TOOL_CALL]["seconds_since_output"] != before[KIND_TOOL_CALL]["seconds_since_output"]
                    and now[KIND_CHAT_TURN]["current_tool"]["elapsed_seconds"]
                    != before[KIND_CHAT_TURN]["current_tool"]["elapsed_seconds"]):
                break
        else:
            raise AssertionError("the tool's clocks never ticked between polls")
        quiet = _call({"session_id": SESSION, "since_revision": first["revision"]})

    assert quiet == {"scope": {"session_id": SESSION}, "unchanged": True,
                     "generated_at": quiet["generated_at"], "revision": first["revision"]}
