"""A resend of a turn the harness refused before it left Hermes replays the unavailable pair.

RT-DEPENDENCY-REFUSAL-RESEND-REPLAYS-REFUSED: a turn settled on ``ProviderDependencyError``
(``provider_refusal.reason`` ``runtime_dependency_*``, harness ``status_code`` 0) first answered
``chat_turn_provider_unavailable``, and its resend replayed ``chat_turn_provider_refused`` "refused by the
model provider", because the replay and the history marker keyed the unavailable arm on the reason.
"""

from __future__ import annotations


import pytest

from agent_runtime.providers import refusal_never_left_hermes
from agent_runtime.chats.sessions.persona_chat_history.markers import _terminal_turn_marker_rows

DEPENDENCY = {"status_code": 0, "reason": "runtime_dependency_missing", "provider": "anthropic",
              "missing_packages": ["anthropic"], "repair_hint": "pip install anthropic"}


@pytest.mark.parametrize("block, expected", [
    ({"status_code": 0, "reason": "anything"}, True),
    ({"status_code": False, "reason": "provider_unavailable"}, False),
    ({"status_code": 403}, False), ({}, False), (None, False),
])
def test_never_left_hermes_reads_the_status_code(block, expected):
    assert refusal_never_left_hermes(block) is expected


def test_the_history_marker_says_a_dependency_refusal_never_left_hermes():
    record = {"state": "provider_refused", "client_message_id": "dep", "provider_refusal": DEPENDENCY}
    rows = _terminal_turn_marker_rows(session_id="base", assistant_client_message_ids=set(), records=[record])
    assert len(rows) == 1 and "never left Hermes" in rows[0]["text"]
