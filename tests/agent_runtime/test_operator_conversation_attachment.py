"""Real profile stores and the RPC dispatcher; no serve or provider process."""

import agent_runtime.rpc_methods  # noqa: F401  (the serve process registers every RPC family at start-up; other tests call this module's helper in a fresh interpreter)
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage
from contextlib import closing

from tests.agent_runtime.peer_calls._bound_computer import caller_context
from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.serve import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import PersonaChatClarifyTicketStore
from agent_runtime.chat_turn import persist_mission_chat_turn
from agent_runtime.vocabulary import WorkerSessionState
from tests._downstream.state_db_scope import open_test_store


def fixture(home, monkeypatch, name, *, persona_id="builder"):
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(home / "runtime"))
    install = ensure_install_identity(roots.store_root()).install_id
    instance = f"personainst_{persona_id}"
    session = f"persona_chat_{instance}_123456abcdef"
    store = PersonaInstanceStore()
    store.write(PersonaInstance(id=instance, persona_id=persona_id, role="builder",
        display_name=name, runtime_root=str(roots.store_root()),
        state=WorkerSessionState.IDLE, workspace_id="ws", default_chat_session_id=session))
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.sessions.create(NewSession(session_id=session, source="mission_chat"))
        for i in range(44):
            db.messages.append(
                session, NewMessage(role="user" if i % 2 == 0 else "assistant", content=f"{name} message {i}")
            )
    # The row stands in "ws": nothing decodes a hidden copy global any more
    # (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT), so its identity names its workspace.
    return dict(install_id=install, workspace_id="ws", persona_id=persona_id,
        persona_instance_id=instance, session_id=session)


def call(operation, params, *, spawn=None):
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id="read",
        method=f"runtime.operator.conversation.{operation}", params=params),
        serve_rpc.RpcContext(spawn_chat_turn=spawn))


def test_attach_reuses_history_questions_and_send_owner_across_profiles(tmp_path, monkeypatch):
    a = fixture(tmp_path / "a", monkeypatch, "Amelia")
    ticket = PersonaChatClarifyTicketStore().mint(chat_session_id=a["session_id"],
        persona_instance_id=a["persona_instance_id"], persona_id="builder")
    persist_mission_chat_turn(session_id=a["session_id"], client_message_id="old-turn",
        turn_id="old-turn", state="running", elements=[{"kind": "segment", "text": "Partial"}])
    with persona_chat_root_lease(a["session_id"]):  # a live turn holds the root lease for its whole run
        attached = call("read", a)
    assert "result" in attached, attached
    read = attached["result"]
    assert read["clarify_token"] == ticket
    assert read["active_turns"][0]["client_message_id"] == "old-turn"
    assert len(read["messages"]) == 40 and read["next_before"]
    earlier = call("read", {**a, "before": read["next_before"]})["result"]
    assert len(earlier["messages"]) == 4
    assert not ({row["id"] for row in earlier["messages"]} & {row["id"] for row in read["messages"]})
    spawned = []
    params = {**a, "turn_request_id": "reply-one", "message": "My answer", "clarify_token": ticket}
    first = serve_rpc.handle_request(dict(jsonrpc="2.0", id="mc",
        method="runtime.chat.message", params=params),
        serve_rpc.RpcContext(spawn_chat_turn=lambda *args: spawned.append(args)))
    second = call("message", params, spawn=lambda *args: spawned.append(args))
    assert first["result"]["accepted"] and second["result"]["idempotent_replay"]
    assert len(spawned) == 1
    assert a["session_id"] in spawned[0][1] and ticket in spawned[0][1]
    assert call("read", params)["result"]["delivery_pending"]
    b = fixture(tmp_path / "b", monkeypatch, "Other")
    assert call("read", a)["error"]["data"]["reason"] == "installation_changed"
    assert call("read", b)["result"]["messages"][0]["text"].startswith("Other")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "a"))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path / "a"))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "a" / "runtime"))
    assert call("read", a)["result"]["clarify_token"] == ticket
    assert call("read", a)["result"]["messages"][0]["text"].startswith("Amelia")


def test_attachment_refuses_retargeting_or_missing_sessions_without_mint(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    spawned = []
    send = {**target, "turn_request_id": "send", "message": "Test"}
    for mutation, reason in [
        ({"workspace_id": "other"}, "workspace_changed"),
        ({"persona_id": "other"}, "agent_changed"),
        ({"session_id": "persona_chat_personainst_other_123456abcdef"}, "foreign_session"),
        ({"session_id": "persona_chat_personainst_builder_abcdef123456"}, "session_not_found"),
        ({"new_session": True}, "replace_not_allowed"),
        ({"persona_instance_id": "../../outside"}, "conversation_identity_invalid"),
    ]:
        result = call("message", {**send, **mutation}, spawn=lambda *args: spawned.append(args))
        assert result["error"]["data"]["reason"] == reason, result
    assert spawned == []
    assert PersonaInstanceStore().get(target["persona_instance_id"]).default_chat_session_id == target["session_id"]


def test_a_computer_reads_like_a_paired_console_device_and_a_retired_level_reads_nothing(tmp_path, monkeypatch):
    """A bound account computer reads the same chats as its paired device."""
    from agent_runtime.vocabulary import CALLER_COMPUTER, TRANSPORT_GATEWAY, RpcCaller

    owners = fixture(tmp_path / "phone", monkeypatch, "Owner")

    def as_computer(grant, params):
        caller = RpcCaller(kind=CALLER_COMPUTER, connection_key="c1", transport=TRANSPORT_GATEWAY,
                           computer_id="cmp_far", computer_grant=grant)
        return serve_rpc.handle_request(dict(jsonrpc="2.0", id="read",
            method="runtime.operator.conversation.read", params=params), caller_context(caller))

    assert as_computer("account", owners)["result"]["messages"][0]["text"].startswith("Owner")
    assert call("read", owners)["result"]["messages"][0]["text"].startswith("Owner")
    # The owner's chat is untagged, so a scoped read is answered too (hermes row
    # RT-PKG-A-MESSAGE-SENT-FROM-ETERNIA-INTO-A-CHAT-MADE-FROM-THE-COMMAND-LINE-GOES-THROUGH).
    scoped = as_computer("account", {**owners, "client_scope": "a" * 64})
    assert scoped["result"]["messages"][0]["text"].startswith("Owner"), scoped
    for retired in ("look", "chat"):
        assert as_computer(retired, owners)["error"]["data"]["reason"] == "scope_denied", retired


def test_read_names_a_question_asked_in_a_turn_no_client_waited_on(tmp_path, monkeypatch):
    """RT-FU-A-QUESTION-ASKED-IN-A-BACKGROUND-TURN-IS-NAMED-BY-THE-CHAT-READ: a helper's reply the
    runtime delivered asked the operator something; opening the chat must name the question.

    MUTATION: drop the read's ``"clarify": waiting_clarify_question(ticket)`` and both reads redden
    (KeyError); drop the mint's ``**_ticket_question(...)`` and the new ticket's read is None (the
    asking turn below it holds no question); drop ``_asking_turn_question``'s fallback and the
    old ticket's read is None."""
    a = fixture(tmp_path / "a", monkeypatch, "Amelia")
    store = PersonaChatClarifyTicketStore()
    question = "How should I unblock the sixth pass?"
    choices = ["Switch to smart approvals", "Keep manual approvals"]
    turn = "dispatch-delivery-dispatch-f979c7c6c48f"
    # A ticket minted before the question was stored on it: only its asking turn holds the text.
    old = store.mint(chat_session_id=a["session_id"], persona_instance_id=a["persona_instance_id"],
        persona_id="builder", asked_by_client_message_id=turn, asked_turn_id=turn)
    persist_mission_chat_turn(session_id=a["session_id"], client_message_id=turn, turn_id=turn,
        state="completed", elements=[{"kind": "segment", "text": "Pass 5 stalled."}],
        metadata={"auxiliary_result": {"clarify": {"question": question, "choices": choices}}})
    read = call("read", a)["result"]
    assert read["clarify_token"] == old
    assert read["clarify"] == {"clarify_token": old, "question": question, "choices": choices}
    store.settle(old, client_message_id="answered")
    # A ticket minted now carries its own question; its asking turn recorded none.
    new = store.mint(chat_session_id=a["session_id"], persona_instance_id=a["persona_instance_id"],
        persona_id="builder", asked_by_client_message_id="later", asked_turn_id="later",
        question="Which branch?", choices=["main", " ", "release"])
    read = call("read", a)["result"]
    assert read["clarify_token"] == new
    assert read["clarify"] == {"clarify_token": new, "question": "Which branch?", "choices": ["main", "release"]}


def test_the_turn_that_asks_mints_a_ticket_holding_its_question(tmp_path, monkeypatch):
    """The mint the settle path calls stores the turn's question on the ticket, so the read above
    needs no asking-turn record. MUTATION: drop ``question=raw.get("question")`` from
    ``_mission_chat_clarify_request_payload``'s mint and this reddens."""
    from types import SimpleNamespace

    from agent_runtime.chat_turn.engine.turn_pipeline.chat_request import _mission_chat_clarify_request_payload

    a = fixture(tmp_path / "a", monkeypatch, "Amelia")
    raw = {"clarify_request": {"question": "Which branch?", "choices": ["main", "release"]}}
    payload = _mission_chat_clarify_request_payload(SimpleNamespace(raw=raw), session_id=a["session_id"],
        persona_id="builder", persona_instance_id=a["persona_instance_id"],
        client_message_id="dispatch-delivery-x", turn_id="dispatch-delivery-x", requested_by_session=None)
    ticket = PersonaChatClarifyTicketStore().resolve(payload["clarify_token"])
    assert (ticket["question"], ticket["choices"]) == ("Which branch?", ["main", "release"])


def test_a_long_choice_reads_whole_and_the_tools_own_limit_bounds_it(tmp_path, monkeypatch):
    """RT-FU-A-QUESTIONS-CHOICE-TEXT-IS-CUT-AT-300-CHARACTERS-WHEN-ITS-TURN-IS-RECORDED: a 400-character
    choice the clarify tool accepted reads whole in the chat read, whether the ticket or its asking
    turn's record holds it; the bound is the tool's own ``MAX_CHOICE_CHARS``.

    MUTATION: restore ``choice[:300]`` in ``safe_auxiliary_result`` and both reads redden (the
    owner's ticket ``clarify-9a0145fdd7e5`` ended "Then I'd s")."""
    from tools import clarify_tool
    from agent_runtime.chats import safe_auxiliary_result

    a = fixture(tmp_path / "a", monkeypatch, "Amelia")
    store = PersonaChatClarifyTicketStore()
    long_choice = ("Keep manual approvals and raise the timeout to ten minutes. " * 7)[:400].strip() + " Then I'd stop."
    assert len(long_choice) > 400
    ticket = store.mint(chat_session_id=a["session_id"], persona_instance_id=a["persona_instance_id"],
        persona_id="builder", asked_by_client_message_id="later", asked_turn_id="later",
        question="How should I unblock the sixth pass?", choices=[long_choice, "Skip it"])
    read = call("read", a)["result"]
    assert read["clarify"]["choices"] == [long_choice, "Skip it"]
    store.settle(ticket, client_message_id="answered")
    turn = "dispatch-delivery-long"
    store.mint(chat_session_id=a["session_id"], persona_instance_id=a["persona_instance_id"],
        persona_id="builder", asked_by_client_message_id=turn, asked_turn_id=turn)
    recorded = safe_auxiliary_result({"clarify": {"question": "Which?", "choices": [long_choice]}})
    persist_mission_chat_turn(session_id=a["session_id"], client_message_id=turn, turn_id=turn,
        state="completed", elements=[{"kind": "segment", "text": "Pass 5 stalled."}],
        metadata={"auxiliary_result": recorded})
    assert call("read", a)["result"]["clarify"]["choices"] == [long_choice]
    # The bound is read from the tool, not a second literal.
    monkeypatch.setattr(clarify_tool, "MAX_CHOICE_CHARS", 50)
    bounded = safe_auxiliary_result({"clarify": {"question": "Which?", "choices": [long_choice]}})
    assert bounded["clarify"]["choices"] == [long_choice[:50]]
