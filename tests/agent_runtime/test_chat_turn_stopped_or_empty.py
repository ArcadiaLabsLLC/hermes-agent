"""A stopped turn and a turn whose model returned nothing are not replies.

RT-STOPPED-TURN-SETTLES-AS-A-REPLY: an operator Stop reaches the agent's interrupt seam and
the run RETURNS (``interrupted: True``) with ``final_response`` ``None``, upstream's
"waiting for model response" banner, or the half-written text. The lane settled all three as
an ordinary reply (the first as the text ``None``).

RT-EMPTY-MODEL-REPLY-SETTLES-AS-A-REPLY: after its retries upstream returns the literal
``(empty)`` (also the stored assistant row), and the lane settled it as a reply.

The handler, lease, journal and history projection are the production ones; only the
provider is stubbed, with result dicts in upstream's shape passed through the runner's own
``_normalize_result``.
"""

from __future__ import annotations

import pytest

from agent_runtime.chat_turn import classify_persisted_turn_row, classify_turn_visibility

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def test_the_stored_empty_sentinel_row_reads_as_a_silent_turn():
    """Reload: upstream stores the sentinel as the assistant row; history must not show it as a reply."""

    stored = classify_persisted_turn_row(content="(empty)", finish_reason="stop")
    assert stored is not None and stored.is_silent and stored.reason.value == "empty"
    assert classify_persisted_turn_row(content="(empty) but more", finish_reason="stop").is_visible
    assert classify_turn_visibility(reply_text="(empty)").is_silent
