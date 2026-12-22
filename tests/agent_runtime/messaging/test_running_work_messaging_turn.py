"""The ``messaging_turn`` running-work lane (p10-messaging M4): a queued platform message is a row until it settles.

Killing mutation: drop the lane's row from ``running_work.surface._COLLECTORS`` →
``test_a_queued_message_is_a_messaging_turn_row`` red.
"""

from __future__ import annotations

from agent_runtime.running_work import KIND_MESSAGING_TURN, RUNNING_WORK_SOURCES, build_running_work

def test_the_kind_is_on_the_wire_and_reports_a_source():
    assert KIND_MESSAGING_TURN == "messaging_turn" and KIND_MESSAGING_TURN in RUNNING_WORK_SOURCES
    assert build_running_work()["sources"][KIND_MESSAGING_TURN]["status"] == "ok"
