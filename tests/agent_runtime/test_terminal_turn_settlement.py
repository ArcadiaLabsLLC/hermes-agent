"""Terminal turns settle their tool rows — for EVERY terminal state, not one.

The defect this pins (2026-07-26): ``persona_chat_history`` synthesized its
terminal marker row only for the legacy ``interrupted`` state, and
``operator_channels`` settled running tool_call rows only off a
``turn_interrupted`` marker. When the wall-budget work landed the second
terminal state (``budget_exhausted``, a graceful checkpoint that needs no
operator turn-resolve), a turn could end with a ``tool_started`` trace entry and
no finish row, emit no marker, settle nothing — and spin a tool row in the
Mission Control cockpit forever.

Both halves are now table-driven. These tests pin the budget half AND assert the
legacy interrupted half is byte-for-byte what it always was, because a fix that
quietly changes the shape of the state everybody already renders is a
regression wearing a fix's clothes.
"""


from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.chat_views import operator_channel_summary
from agent_runtime.chats.console.operator_channels.vocabulary import (
    SETTLED_TOOL_CALL_STATUS,
)
from agent_runtime.chats import (
    PERSONA_TURN_BUDGET_EXHAUSTED_KIND,
    PERSONA_TURN_INTERRUPTED_KIND,
)


def _instance(instance_id: str, *, session_id: str, updated_at: str) -> PersonaInstance:
    return PersonaInstance(
        id=instance_id,
        persona_id="profile:alice",
        role="profile",
        display_name="Alice Agent",
        runtime_root="test-runtime",
        mode="chat",
        default_chat_session_id=session_id,
        updated_at=updated_at,
    )


# ── the marker table itself ──────────────────────────────────────────────────


# ── history layer: the marker row ────────────────────────────────────────────


# ── conversation layer: projection + tool settlement ─────────────────────────


def _channel_with_marker(*, session_id: str, kind: str, settled_state: str | None):
    marker_row = {
        "id": f"{session_id}:marker:agent-chat-send-9",
        "role": "system",
        "kind": kind,
        "text": "the turn is over",
        "timestamp": "2026-07-26T09:00:30Z",
        "redaction_status": "safe",
        "client_message_id": "agent-chat-send-9",
        "turn_id": "agent-chat-send-9",
    }
    if settled_state is not None:
        marker_row["settled_state"] = settled_state
    return operator_channel_summary(
        persona_instances=[
            _instance(
                "personainst_profile_alice",
                session_id=session_id,
                updated_at="2026-07-26T09:00:00Z",
            ),
        ],
        persona_chat_history=[
            {
                "session_id": session_id,
                "persona_id": "profile:alice",
                "persona_instance_id": "personainst_profile_alice",
                "title": "Alice Agent chat",
                "message_count": 1,
                "messages": [
                    {
                        "id": "operator_1",
                        "role": "operator",
                        "text": "run the long proof",
                        "client_message_id": "agent-chat-send-9",
                        "timestamp": "2026-07-26T09:00:00Z",
                    },
                    marker_row,
                ],
                "updated_at": "2026-07-26T09:00:30Z",
            }
        ],
        persona_chat_trace=[
            {
                "session_id": session_id,
                "persona_id": "profile:alice",
                "persona_instance_id": "personainst_profile_alice",
                "entries": [
                    {
                        "event": "tool_started",
                        "tool_name": "terminal",
                        "summary": "Started terminal",
                        "status": "started",
                        "turn_id": "agent-chat-send-9",
                        "ts": "2026-07-26T09:00:05Z",
                    },
                ],
            }
        ],
    )


def test_budget_exhausted_marker_projects_and_settles_its_running_tool():
    channels = _channel_with_marker(
        session_id="persona_chat_personainst_profile_alice_budget",
        kind=PERSONA_TURN_BUDGET_EXHAUSTED_KIND,
        settled_state="budget_exhausted",
    )
    messages = channels[0]["conversation"]["messages"]
    marker = next(m for m in messages if m["kind"] == PERSONA_TURN_BUDGET_EXHAUSTED_KIND)
    tool_call = next(m for m in messages if m["kind"] == "tool_call")

    # The marker keeps the wire vocabulary the Launcher's adapter already reads
    # (`_budgetExhaustedFlowMessage`) — a graceful checkpoint, not an interrupt.
    assert marker["role"] == "system"
    assert marker["status"] == "budget_exhausted"
    assert marker["display_title"] == "Wall budget reached"
    assert marker["settled_state"] == "budget_exhausted"
    assert marker["turn_id"] == "agent-chat-send-9"

    # THE BUG: this tool_started has no finish row and used to project "running"
    # forever, because only `turn_interrupted` settled anything.
    assert tool_call["status"] == SETTLED_TOOL_CALL_STATUS
    assert tool_call["tool"]["status"] == SETTLED_TOOL_CALL_STATUS
    # …and it says WHY it stopped, in the turn store's own vocabulary, so the
    # settled call never has to pretend the turn was killed.
    assert tool_call["settled_reason"] == "budget_exhausted"
    assert tool_call["tool"]["settled_reason"] == "budget_exhausted"


def test_interrupted_marker_settlement_is_unchanged():
    channels = _channel_with_marker(
        session_id="persona_chat_personainst_profile_alice_interrupted",
        kind=PERSONA_TURN_INTERRUPTED_KIND,
        settled_state="interrupted",
    )
    messages = channels[0]["conversation"]["messages"]
    marker = next(m for m in messages if m["kind"] == PERSONA_TURN_INTERRUPTED_KIND)
    tool_call = next(m for m in messages if m["kind"] == "tool_call")

    assert marker["status"] == "interrupted"
    assert marker["display_title"] == "Turn interrupted"
    assert tool_call["status"] == "interrupted"
    assert tool_call["tool"]["status"] == "interrupted"
    assert tool_call["settled_reason"] == "interrupted"


def test_marker_row_without_settled_state_still_settles():
    """Archive-never-delete: rows persisted before ``settled_state`` existed must
    still settle their tools, falling back to the marker kind as the reason."""

    channels = _channel_with_marker(
        session_id="persona_chat_personainst_profile_alice_legacy",
        kind=PERSONA_TURN_INTERRUPTED_KIND,
        settled_state=None,
    )
    messages = channels[0]["conversation"]["messages"]
    tool_call = next(m for m in messages if m["kind"] == "tool_call")

    assert tool_call["status"] == SETTLED_TOOL_CALL_STATUS
    assert tool_call["settled_reason"] == PERSONA_TURN_INTERRUPTED_KIND


def test_a_finished_tool_call_is_never_re_settled():
    """Settlement only touches rows that are still ``running``. A call that
    already reported ok/failed keeps its real outcome."""

    session_id = "persona_chat_personainst_profile_alice_finished"
    channels = operator_channel_summary(
        persona_instances=[
            _instance(
                "personainst_profile_alice",
                session_id=session_id,
                updated_at="2026-07-26T09:00:00Z",
            ),
        ],
        persona_chat_history=[
            {
                "session_id": session_id,
                "persona_id": "profile:alice",
                "persona_instance_id": "personainst_profile_alice",
                "title": "Alice Agent chat",
                "message_count": 1,
                "messages": [
                    {
                        "id": "operator_1",
                        "role": "operator",
                        "text": "run the long proof",
                        "client_message_id": "agent-chat-send-9",
                        "timestamp": "2026-07-26T09:00:00Z",
                    },
                    {
                        "id": f"{session_id}:turn-budget-exhausted:agent-chat-send-9",
                        "role": "system",
                        "kind": PERSONA_TURN_BUDGET_EXHAUSTED_KIND,
                        "text": "the turn reached its wall budget",
                        "timestamp": "2026-07-26T09:00:30Z",
                        "redaction_status": "safe",
                        "client_message_id": "agent-chat-send-9",
                        "turn_id": "agent-chat-send-9",
                        "settled_state": "budget_exhausted",
                    },
                ],
                "updated_at": "2026-07-26T09:00:30Z",
            }
        ],
        persona_chat_trace=[
            {
                "session_id": session_id,
                "persona_id": "profile:alice",
                "persona_instance_id": "personainst_profile_alice",
                "entries": [
                    {
                        "event": "tool_started",
                        "tool_name": "terminal",
                        "summary": "Started terminal",
                        "status": "started",
                        "turn_id": "agent-chat-send-9",
                        "ts": "2026-07-26T09:00:05Z",
                    },
                    {
                        "event": "tool_finished",
                        "tool_name": "terminal",
                        "summary": "Finished terminal",
                        "status": "ok",
                        "turn_id": "agent-chat-send-9",
                        "ts": "2026-07-26T09:00:07Z",
                    },
                ],
            }
        ],
    )

    tool_call = next(
        m for m in channels[0]["conversation"]["messages"] if m["kind"] == "tool_call"
    )

    assert tool_call["status"] == "ok"
    assert "settled_reason" not in tool_call
