"""A retried turn's lineage on the transcript rows (D2.04 S2).

``retry_of`` is stored ONCE, on the retry's own journal record; the interrupted
turn's record is terminal and is never written again. ``retried_as`` on the old
turn's marker row is therefore a LOOKUP over the session's records, done where
the projection already holds them all. Plan
``docs/agent-runtime-harness/planned/design-sweep-d2-2026-10-10.md`` § D2.04.
"""

from __future__ import annotations

from agent_runtime.chat_views.history_messages import _conversation_history_message

def test_the_operator_conversation_projection_carries_both_keys():
    def project(row):
        return _conversation_history_message(
            row, channel_id="chan-1", index=0, persona_id="neko",
            persona_instance_id="personainst_neko", display_names={},
        )

    marker = project({
        "id": "s:turn-interrupted:cm-orig", "role": "system", "kind": "turn_interrupted",
        "text": "Agent turn interrupted before a reply was recorded.",
        "timestamp": "2026-10-10T10:00:00+00:00", "redaction_status": "safe",
        "client_message_id": "cm-orig", "turn_id": "cm-orig", "settled_state": "interrupted",
        "retried_as": "cm-retry",
    })
    assert marker is not None and marker["retried_as"] == "cm-retry"
    operator = project({
        "id": "op-cm-retry", "role": "operator", "text": "do the thing",
        "timestamp": "2026-10-10T10:01:00+00:00", "redaction_status": "safe",
        "client_message_id": "cm-retry", "retry_of": "cm-orig",
    })
    assert operator is not None and operator["retry_of"] == "cm-orig"
