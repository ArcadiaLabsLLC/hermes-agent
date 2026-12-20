"""RT-FU-THE-OPERATOR-CAN-DISMISS-AN-AGENTS-QUESTION-WITHOUT-ANSWERING-IT: the operator closes an
agent's waiting question through ``runtime.chat.clarify.dismiss``; the chat stops waiting and the
agent's next turn there reads one line saying so.

Real profile stores and the RPC dispatcher; no serve or provider process. The question lives on its asking
turn's journal record: dismissing writes ``clarify.dismissed_at`` there. Killing mutations: the verb without its
"newest turn" arm -> the answered-question test reds; the verb's ``client_scope`` check skipped -> the
scoped-caller test reds; ``dismissal_note`` reading an in-flight turn as the previous one (or not reading the
newest settled turn) -> "told once" reds; ``_compose_volatile_tail`` without the ``clarify_dismissed``
contributor -> the next-turn line reds.
"""

from __future__ import annotations

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

from dataclasses import replace

from agent_runtime.serve import serve_rpc
from agent_runtime.vocabulary import LOCAL_CONSOLE
from agent_runtime.chat_turn.engine.mission_chat_tail_roster import _compose_volatile_tail
from agent_runtime.prompt_observability import chat_turn_resolvers
from agent_runtime.chats.console.operator_session_models import _require_idle
from agent_runtime.chat_turn import persist_mission_chat_turn
from agent_runtime.chat_turn.engine.clarify_waiting import waiting_clarify_ticket
from tests.agent_runtime.test_operator_conversation_attachment import ask, call, fixture

QUESTION = "Which branch should I merge into?"


def _asked(tmp_path, monkeypatch):
    chat = fixture(tmp_path / "home", monkeypatch, "Neko")
    token = ask(chat["session_id"], QUESTION, ["main", "release"], instance_id=chat["persona_instance_id"])
    return chat, token


def _next_turn_settles(session_id):
    persist_mission_chat_turn(session_id=session_id, client_message_id="next-turn", turn_id="next-turn",
                              state="projected", elements=[{"kind": "segment", "text": "Merging into main."}])


def _dismiss(session_id, token, *, caller=LOCAL_CONSOLE):
    context = serve_rpc.RpcContext(caller=caller)
    request = {"jsonrpc": "2.0", "id": "d", "method": "runtime.chat.clarify.dismiss",
               "params": {"session_id": session_id, "clarify_token": token}}
    return serve_rpc.handle_request(request, context)


def _next_turn_tail(session_id) -> str:
    resolvers = replace(chat_turn_resolvers(), admission_line=lambda *_args, **_kwargs: "")
    return _compose_volatile_tail(persona=None, session_id=session_id, wall_budget=None, capability={},
                                  resolvers=resolvers).content


def test_a_dismissed_question_stops_waiting_and_the_next_turn_is_told_once(tmp_path, monkeypatch):
    chat, token = _asked(tmp_path, monkeypatch)
    assert call("read", chat)["result"]["clarify"]["question"] == QUESTION

    result = _dismiss(chat["session_id"], token)["result"]

    assert (result["outcome"], result["dismissed"], result["state"]) == ("dismissed", True, "dismissed")
    read = call("read", chat)["result"]
    assert (read["clarify_token"], read["clarify"]) == (None, None)
    _require_idle(chat["session_id"])
    assert waiting_clarify_ticket(chat["session_id"]) is None
    tail = _next_turn_tail(chat["session_id"])
    assert f'The operator dismissed your earlier question ("{QUESTION}") without answering it' in tail
    # Stateless: the line shows while the asking turn is the newest one, and the turn after it moves past it.
    _next_turn_settles(chat["session_id"])
    assert "dismissed" not in _next_turn_tail(chat["session_id"])


def test_dismissing_again_or_an_unknown_question_answers_with_its_reason(tmp_path, monkeypatch):
    chat, token = _asked(tmp_path, monkeypatch)
    first = _dismiss(chat["session_id"], token)["result"]
    _next_turn_settles(chat["session_id"])

    again = _dismiss(chat["session_id"], token)["result"]
    unknown = _dismiss(chat["session_id"], "clarify-000000000000")["result"]

    assert (again["outcome"], again["dismissed"], again["dismissed_at"]) == (
        "already_dismissed", False, first["dismissed_at"])
    assert (unknown["outcome"], unknown["dismissed"], unknown["state"]) == ("unknown_ticket", False, None)
    # Neither left a second note for the next turn.
    assert "dismissed" not in _next_turn_tail(chat["session_id"])


def test_an_answered_question_is_not_dismissed(tmp_path, monkeypatch):
    chat, token = _asked(tmp_path, monkeypatch)
    _next_turn_settles(chat["session_id"])

    result = _dismiss(chat["session_id"], token)["result"]

    assert (result["outcome"], result["state"]) == ("already_answered", "answered")
    assert "dismissed" not in _next_turn_tail(chat["session_id"])


def test_a_question_asked_in_another_chat_is_refused(tmp_path, monkeypatch):
    chat, token = _asked(tmp_path, monkeypatch)

    frame = _dismiss(f"persona_chat_{chat['persona_instance_id']}_fedcba654321", token)

    assert frame["error"]["data"]["reason"] == "foreign_chat_session"
    assert call("read", chat)["result"]["clarify_token"] == token


def test_a_scoped_caller_cannot_dismiss_in_another_scopes_chat(tmp_path, monkeypatch):
    from contextlib import closing

    from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE
    from tests._downstream.state_db_scope import open_test_store

    target = fixture(tmp_path / "phone", monkeypatch, "Owner")
    owners = f"persona_chat_{target['persona_instance_id']}_0a0a0a000001"
    with closing(open_test_store(db_path=tmp_path / "phone" / "state.db")) as db:
        db.sessions.create(
            NewSession(
                session_id=owners, source=PERSONA_CHAT_SESSION_SOURCE, model_config={"client_scope": "a" * 64}
            )
        )
        db.messages.append(owners, NewMessage(role="user", content="hello"))
    token = ask(owners, QUESTION, instance_id=target["persona_instance_id"])

    request = {"jsonrpc": "2.0", "id": "d", "method": "runtime.chat.clarify.dismiss",
               "params": {"session_id": owners, "clarify_token": token, "client_scope": "c" * 64}}
    frame = serve_rpc.handle_request(request, serve_rpc.RpcContext(caller=LOCAL_CONSOLE))

    assert "chat root is not owned by this client scope" in str(frame), frame
    assert waiting_clarify_ticket(owners)["clarify_token"] == token
