"""Known provider setup failures remain visible after Console remount."""
from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.chat_turn import persist_mission_chat_turn, transition_mission_chat_turn
from agent_runtime.chats.sessions.persona_chat_history.markers import _terminal_turn_marker_rows
from agent_runtime.chats.console.operator_channels.history_messages import _conversation_history_message


def test_unavailable_turn_projects_a_durable_setup_recovery_marker(isolate_agent_runtime_root):
    persist_mission_chat_turn(session_id="base", client_message_id="failed", turn_id="failed", elements=[], state="pending", write_ahead=True)
    transition_mission_chat_turn(session_id="base", client_message_id="failed", turn_id="failed", elements=[], state="executing")
    refusal = {"status_code": 0, "reason": "provider_unavailable"}
    transition_mission_chat_turn(session_id="base", client_message_id="failed", turn_id="failed", elements=[], state="provider_refused", metadata={"provider_refusal": refusal})
    rows = _terminal_turn_marker_rows(session_id="base", assistant_client_message_ids=set())
    assert len(rows) == 1
    marker = rows[0]
    assert marker["kind"] == "provider_refused"
    assert marker["provider_refusal"] == refusal
    assert "never left Hermes" in marker["text"]
    assert "provider setup" in marker["text"]
    message = _conversation_history_message(marker, channel_id="base", index=0, persona_id="profile_base", persona_instance_id=None)
    assert message["status"] == "provider_refused"
    assert message["provider_refusal"] == refusal
    assert message["client_message_id"] == "failed"
    assert _terminal_turn_marker_rows(session_id="base", assistant_client_message_ids={"failed"}) == []


def test_provider_http_refusal_does_not_claim_setup_was_unavailable():
    record = {"state": "provider_refused", "client_message_id": "refused", "provider_refusal": {"status_code": 429, "reason": "usage_limit_reached"}}
    rows = _terminal_turn_marker_rows(session_id="base", assistant_client_message_ids=set(), records=[record])
    assert len(rows) == 1
    assert "never left Hermes" not in rows[0]["text"]
    assert rows[0]["provider_refusal"]["status_code"] == 429


def test_uncertain_execution_does_not_project_a_setup_refusal():
    with persona_chat_root_lease("base"):  # a live turn holds the root lease for its whole run
        assert _terminal_turn_marker_rows(session_id="base", assistant_client_message_ids=set(), records=[{"state": "executing", "client_message_id": "unknown"}]) == []


def test_llama_off_refusal_marker_says_turn_llama_on_and_load_the_model():
    """RT-LLAMA-OFF-MARKER-NAMES-LLAMA: the line under the refused message names llama, not the profile."""
    llama_off = {"status_code": 0, "reason": "provider_unavailable", "provider": "llamacpp", "failure_reason": "model_not_ready"}
    other = {"status_code": 0, "reason": "provider_unavailable", "provider": "openrouter", "failure_reason": "model_not_ready"}
    records = [
        {"state": "provider_refused", "client_message_id": "off", "provider_refusal": llama_off},
        {"state": "provider_refused", "client_message_id": "other", "provider_refusal": other},
    ]
    rows = {row["client_message_id"]: row for row in _terminal_turn_marker_rows(
        session_id="base", assistant_client_message_ids=set(), records=records)}
    assert rows["off"]["text"] == (
        "This request never left Hermes because local llama is off or the model is not loaded. "
        "Turn llama on and load the model, then send a new message."
    )
    assert rows["off"]["provider_refusal"] == llama_off
    assert "provider setup" in rows["other"]["text"]


def test_a_credential_refusal_marker_says_why_the_credential_could_not_serve():
    """Review w1118a.69: read live 2026-11-21 (w1118a-sw69-keys), a turn refused for a saved key with
    a hidden character or a used-up chosen sign-in read "the model provider was unavailable" on the
    transcript. MUTATION (kill): drop the `_CREDENTIAL_MARKER_TEXT` arm — red."""
    def block(why):
        return {"status_code": 0, "reason": "provider_unavailable", "provider": "anthropic", "failure_reason": why}

    records = [
        {"state": "provider_refused", "client_message_id": "key", "provider_refusal": block("api_key_control_character")},
        {"state": "provider_refused", "client_message_id": "chosen", "provider_refusal": block("chosen_credential_unusable")},
    ]
    rows = {row["client_message_id"]: row for row in _terminal_turn_marker_rows(
        session_id="base", assistant_client_message_ids=set(), records=records)}
    assert "hidden character" in rows["key"]["text"] and "Save the key again" in rows["key"]["text"]
    assert "chosen sign-in" in rows["chosen"]["text"] and "not used unless you switch" in rows["chosen"]["text"]
