"""A delivered result must not read as something the operator typed.

A result written into the asking chat before the session owner ran it is a ``role="user"`` row whose ``finish_reason``
is its marker: ``harness_delivery:<dispatch>:<flag>:<state>``. A row of that time still reads as a delivery, and what
Eternia draws of any delivery is typed facts, never its prose.
"""

from __future__ import annotations

import pytest

from agent_runtime.running_work import parse_harness_delivery_marker, parse_relay_sender_marker


def test_a_stored_marker_says_which_request_and_how_it_ended():
    origin = parse_harness_delivery_marker("harness_delivery:dispatch-abc123:1:error")

    assert (origin.dispatch_id, origin.notify_operator, origin.state) == ("dispatch-abc123", True, "error")
    assert origin.target_session_id is None


def test_a_marker_with_no_state_segment_never_claims_success():
    """Every row a pre-outcome build wrote. `unknown` is the only honest read."""

    assert parse_harness_delivery_marker("harness_delivery:dispatch-abc123:1").state == "unknown"


@pytest.mark.parametrize("stored", ["harness_delivery:d1:0", "harness_delivery:d1:", "harness_delivery:d1",
                                    "harness_delivery:d1:yes"])
def test_a_corrupt_flag_is_read_as_not_flagged(stored):
    """Notifying on an unreadable marker would manufacture operator interrupts."""

    assert parse_harness_delivery_marker(stored).notify_operator is False


def test_the_two_marker_vocabularies_never_answer_for_each_other():
    """A delivery is not a relay: no agent sent it and none may be named."""

    assert parse_relay_sender_marker("harness_delivery:dispatch-abc123:1") is None
    for value in ("relay_from:dev:personainst_dev", None, "", "stop", "pre_trace_ack", 17):
        assert parse_harness_delivery_marker(value) is None
