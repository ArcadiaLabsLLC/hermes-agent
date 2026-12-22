"""Intelligence creation owns a transcript, never the cockpit's selection."""

from agent_runtime.upstream_doors import session_record_row
from contextlib import closing

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import default_persona_session_db
from agent_runtime.chats import CREATE_CONVERSATION_METHOD
from agent_runtime.vocabulary import UNKNOWN_CALLER
from tests.agent_runtime.placed_agent import OWNER, chat_head  # noqa: F401  (fixtures)
from tests.agent_runtime.test_serve_rpc_open_chat import _call, _device
from tests.agent_runtime.placed_agent import PERSONA, WORKSPACE, qa_persona, placed_agent  # noqa: F401  (fixtures)


def create_params(instance):
    return dict(persona_id=PERSONA, persona_instance_id=instance["persona_instance_id"],
                install_id=ensure_install_identity(roots.store_root()).install_id,
                idempotency_key="independent-chat", client_scope=OWNER)


def request(method, params, context=None):
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id="create", method=method, params=params),
                                    context or serve_rpc.RpcContext())


def pointers(instance):
    row = PersonaInstanceStore().get(instance["persona_instance_id"])
    return row.default_chat_session_id


def test_creation_retry_and_send_keep_cockpit_selection(placed_agent):
    params = create_params(placed_agent)
    before = pointers(placed_agent)
    first = request(CREATE_CONVERSATION_METHOD, params)["result"]
    second = request(CREATE_CONVERSATION_METHOD, {**params, "idempotency_key": "another-chat"})["result"]
    assert first["session_id"] != second["session_id"]
    assert first["session_id"] not in before
    assert not first["selected"] and not first["selection_requested"] and not first["superseded"]
    assert pointers(placed_agent) == before
    # A newly constructed dispatcher reads the durable mint receipt after a lost acknowledgement.
    replay = request(CREATE_CONVERSATION_METHOD, params)["result"]
    assert replay["idempotent_replay"] and replay["session_id"] == first["session_id"]
    assert pointers(placed_agent) == before
    with closing(default_persona_session_db()) as db:
        assert session_record_row(db, first["session_id"]) is not None
        assert session_record_row(db, second["session_id"]) is not None
    target = {**params, "session_id": first["session_id"], "workspace_id": WORKSPACE}
    read = request("runtime.operator.conversation.read", target)
    assert read["result"]["session_id"] == first["session_id"]
    effects = []
    context = serve_rpc.RpcContext(spawn_chat_turn=lambda *args: effects.append(args))
    sent = request("runtime.operator.conversation.message",
                   {**target, "turn_request_id": "first-turn", "message": "Hello"}, context)
    assert sent["result"]["accepted"] and len(effects) == 1
    assert pointers(placed_agent) == before
    # Explicit selection remains available, and retries do not undo a later selection.
    selected = _call({**params, "session_id": first["session_id"]})
    assert selected["result"]["session_id"] == first["session_id"]
    replay = request(CREATE_CONVERSATION_METHOD, params)["result"]
    assert replay["selected"] and not replay["selection_requested"]
    assert pointers(placed_agent) == first["session_id"]


def test_mint_key_cannot_change_selection_intent(placed_agent):
    params = create_params(placed_agent)
    before = pointers(placed_agent)
    request(CREATE_CONVERSATION_METHOD, params)["result"]
    refused = _call({**params, "new_session": True})
    assert "error" in refused
    assert pointers(placed_agent) == before
    selected = _call({**params, "idempotency_key": "selecting", "new_session": True})["result"]
    refused = request(CREATE_CONVERSATION_METHOD, {**params, "idempotency_key": "selecting"})
    assert "error" in refused
    assert pointers(placed_agent) == selected["session_id"]


@pytest.mark.parametrize("field", ["persona_id", "persona_instance_id", "install_id", "client_scope"])
@pytest.mark.parametrize("invalid", [None, " ", 123])
def test_creation_requires_exact_owned_instance(placed_agent, field, invalid):
    params = create_params(placed_agent)
    before = pointers(placed_agent)
    params[field] = invalid
    assert "error" in request(CREATE_CONVERSATION_METHOD, params)
    assert pointers(placed_agent) == before


def test_creation_is_console_authorized_and_rejects_selection_flags(placed_agent, monkeypatch):
    from agent_runtime.serve.rpc.serve_rpc import caller_scope

    # The paired device below is bound to the account the request names, as account pairing binds it.
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", OWNER))
    params = create_params(placed_agent)
    before = pointers(placed_agent)
    assert CREATE_CONVERSATION_METHOD in serve_rpc.manifest()["methods"]
    for extra in ({"new_session": True}, {"kill_active": True}, {"select_session": True}):
        assert "error" in request(CREATE_CONVERSATION_METHOD, {**params, **extra})
    assert "error" in request(CREATE_CONVERSATION_METHOD, params,
                               serve_rpc.RpcContext(caller=UNKNOWN_CALLER))
    assert pointers(placed_agent) == before
    assert "result" in request(CREATE_CONVERSATION_METHOD, params,
                                serve_rpc.RpcContext(caller=_device("console")))
    assert pointers(placed_agent) == before


def test_retired_instance_cannot_create_an_independent_root(placed_agent):
    params = create_params(placed_agent)
    with closing(default_persona_session_db()) as db:
        before = db.sessions.count_sessions()
    retired = request("runtime.agent.retire", {"persona_instance_id": params["persona_instance_id"],
                                               "reason": "test"})
    assert "result" in retired
    assert "error" in request(CREATE_CONVERSATION_METHOD, params)
    with closing(default_persona_session_db()) as db:
        assert db.sessions.count_sessions() == before

