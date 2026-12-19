"""Native room model controls share exact-session storage and admission guards."""
from contextlib import closing

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.prompt_observability import chat_context_fill, persist_prompt_observability_context
from agent_runtime.serve import RpcContext
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.install_roots import paths
from agent_runtime.discussions import NativeContext
from tests.agent_runtime.discussion_principal import call as execute
from agent_runtime.discussions import DiscussionError
from agent_runtime.discussions import DiscussionService
from agent_runtime.devices.gateway_identity import ensure_install_identity
from agent_runtime.chat_turn import persist_mission_chat_turn
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import default_persona_session_db
from agent_runtime.chats import chat_session_model_config
from agent_runtime.chats.sessions.persona_chat_session import _chat_model_override_from_config
from agent_runtime.chats import model_key
from hermes_constants import get_hermes_home
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.agent_runtime.test_discussion_runtime import room_timings, wait_until
from tests.agent_runtime.test_instance_conversation_owner import chat_head, OWNER, OTHER
from tests.agent_runtime.test_operator_session_models import catalog, PROVIDER
from tests.agent_runtime.test_serve_rpc_open_chat import qa_persona, placed_agent, PERSONA, WORKSPACE

pytestmark = pytest.mark.timeout(90)


@pytest.fixture
def native_room(placed_agent, catalog):
    second = serve_rpc.handle_request(dict(jsonrpc="2.0", id="second", method="runtime.agent.place",
        params=dict(persona_id=PERSONA, workspace_id=WORKSPACE, position=[3.0, 2.0],
                    idempotency_key="second-model-member")))["result"]
    install = ensure_install_identity(paths.store_root()).install_id
    seed_workspace_record("ws_conversations")
    context = NativeContext(paths.store_root(), get_hermes_home(), install)
    service = DiscussionService(context, **room_timings(), context_fill=chat_context_fill)
    service.start()
    try:
        run = execute(service, "run.start_room", dict(workspace_id="ws_conversations",
            idempotency_key="models", topic="", client_scope=OWNER,
            spec=dict(name="Native room", participants=[
                dict(install_id=install, instance_id=row["persona_instance_id"])
                for row in (placed_agent, second)],
                settings=dict(rounds=1, user_participates=True, allow_invitations=True,
                              moderator=None))), actor_id="operator")["run"]
        wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "open")
        yield service, run, service.runs.members(run["run_id"])
    finally:
        service.close()


def model_call(service, run, member, *, owner=OWNER, **values):
    identity = dict(workspace_id=run["workspace_id"], run_id=run["run_id"],
                    member_id=member["member_id"], client_scope=owner)
    if values:
        revision = service.runs.get(run["run_id"])["revision"]
        result = execute(service, "run.member_model", dict(identity, expect_revision=revision,
            idempotency_key=f"change-{revision}", **values), actor_id="operator")
        assert result["command_result"]["state"] == "done"
    return execute(service, "run.member_models", identity, actor_id="operator")["facts"]


def test_native_member_model_changes_only_exact_room_session(native_room):
    service, run, (first, second) = native_room
    store = PersonaInstanceStore()
    before = store.get(first["instance_id"])
    facts = model_call(service, run, first)
    peer = model_call(service, run, second)
    chosen = model_call(service, run, first, model_id=model_key(PROVIDER, "first"))
    assert chosen["session_id"] == facts["session_id"] == first["session_id"]
    assert chosen["current_model_id"] == model_key(PROVIDER, "first")
    assert model_call(service, run, second)["current_model_id"] == peer["current_model_id"]
    assert store.get(first["instance_id"]) == before
    with closing(default_persona_session_db()) as db:
        config = chat_session_model_config(db, first["session_id"])
        assert config["client_scope"] == OWNER
        assert _chat_model_override_from_config(config)["model"] == "first"
    assert not service.attempts.rows(run["run_id"])
    saved = model_call(service, run, first, model_id=model_key(PROVIDER, "second"), save_default=True)
    assert saved["default_model_id"] == model_key(PROVIDER, "second")
    after = store.get(first["instance_id"])
    assert after.model == "second"
    assert after.default_chat_session_id == before.default_chat_session_id
    assert after.workspace_id == WORKSPACE


def test_native_member_model_refuses_foreign_owner_and_unsettled_turn(native_room):
    service, run, (member, _) = native_room
    choice = dict(model_id=model_key(PROVIDER, "first"))
    with pytest.raises(DiscussionError, match="run not found"):
        model_call(service, run, member, owner=OTHER, **choice)
    with pytest.raises(DiscussionError, match="member not found"):
        model_call(service, run, {"member_id": "missing"}, **choice)
    persist_mission_chat_turn(session_id=member["session_id"], client_message_id="pending",
                             turn_id="pending", state="executing", elements=[])
    with pytest.raises(DiscussionError, match="conversation busy"):
        model_call(service, run, member, **choice)
    with closing(default_persona_session_db()) as db:
        assert _chat_model_override_from_config(chat_session_model_config(db, member["session_id"])) is None



def test_member_model_answer_says_how_full_its_context_is(native_room):
    service, run, (first, second) = native_room

    def usage(member, **values):  # through runtime.discussion.run.member_model(s), as Eternia calls it
        if values:
            values.update(expect_revision=service.runs.get(run["run_id"])["revision"], idempotency_key="usage")
        reply = serve_rpc.handle_request(dict(jsonrpc="2.0", id="m", params=dict(
            workspace_id=run["workspace_id"], run_id=run["run_id"], member_id=member["member_id"],
            client_scope=OWNER, **values), method="runtime.discussion.run.member_model" + ("" if values else "s")),
            RpcContext(caller=STDIO_OWNER, discussions=lambda: service))
        if values:
            assert reply["result"]["command_result"]["state"] == "done"
            return usage(member)
        return {k: v for k, v in reply["result"]["facts"]["usage"].items() if k.startswith("context_")}

    assert usage(first) == {}
    with service.context.scope():  # the row a member's turn persists; Details draws the same budget
        persist_prompt_observability_context({"context_id": "ctx-first", "persona_instance_id": first["instance_id"],
            "session_id": first["session_id"], "context_budget": {"used_tokens": 1200, "window_tokens": 200000}})
    fill = {"context_used": 1200, "context_max": 200000}
    assert usage(first) == usage(first, model_id=model_key(PROVIDER, "first")) == fill
    assert usage(second) == {}


def _selection(service, run, member, key, **values):
    return dict(workspace_id=run["workspace_id"], run_id=run["run_id"], member_id=member["member_id"],
                client_scope=OWNER, expect_revision=service.runs.get(run["run_id"])["revision"],
                idempotency_key=key, **values)


def test_member_selection_b13_and_replay(native_room):
    service, run, (member, _) = native_room
    pick = _selection(service, run, member, "first", model_id=model_key(PROVIDER, "first"))

    def change(**values):
        return execute(service, "run.member_model", {**pick, **values}, actor_id="operator")

    with pytest.raises(DiscussionError, match="model unavailable"):
        change(model_id=model_key(PROVIDER, "not-offered"))
    assert service.runs.commands(run["run_id"]) == []
    result = change()
    assert result["command_result"]["state"] == "done"
    with pytest.raises(DiscussionError, match="idempotency conflict"):
        change(model_id=model_key(PROVIDER, "second"))
    with pytest.raises(DiscussionError, match="stale revision"):
        change(idempotency_key="stale")
    with pytest.raises(DiscussionError, match="reasoning"):
        model_call(service, run, member, reasoning_effort="turbo")
    assert len(service.runs.commands(run["run_id"])) == 1
    saved = model_call(service, run, member, model_id=model_key(PROVIDER, "second"), save_default=True)
    assert saved["current_model_id"] == saved["default_model_id"] == model_key(PROVIDER, "second")
    assert change() == result
    assert model_call(service, run, member)["current_model_id"] == saved["default_model_id"]
    later = model_call(service, run, member, model_id=pick["model_id"])
    assert later["current_model_id"] == pick["model_id"]


@pytest.mark.parametrize("fault", ["before", "after"])
@pytest.mark.timeout(150)
def test_two_serves_atomic_default(native_room, fault):
    from tests.agent_runtime.test_discussion_processes import _pair, _request

    service, run, (member, _) = native_room
    first, second = (model_key(PROVIDER, name) for name in ("first", "second"))
    context = service.context
    before = model_call(service, run, member, model_id=first)
    params = _selection(service, run, member, "atomic", model_id=second, save_default=True)
    rpc = dict(jsonrpc="2.0", id="rpc", method="runtime.discussion.run.member_model", params=params)
    with _pair((context.root, context.home, context.install_id)) as (a, b, _, _):
        invalid = _request(a, dict(rpc, params=dict(params, model_id=model_key(PROVIDER, "missing"))))
        assert invalid.get("error", {}).get("data", {}).get("reason") == "model_unavailable", invalid
        assert _request(a, fault)
        failed = _request(a, rpc)
        assert failed["error"]["data"]["reason"] == "operation_outcome_unknown", failed
        retry = _request(b, rpc)
        assert retry["result"]["command_result"]["state"] == "unknown", retry
        read = dict(rpc, method=rpc["method"]+"s",
                    params={k: params[k] for k in ("workspace_id", "run_id", "member_id", "client_scope")})
        facts = _request(b, read)["result"]["facts"]
        expected = (first, before["default_model_id"]) if fault == "before" else (second, second)
        assert (facts["current_model_id"], facts["default_model_id"]) == expected
    with closing(default_persona_session_db()) as db:
        effective = _chat_model_override_from_config(chat_session_model_config(db, member["session_id"]))
        assert (effective or {}).get("model") == ("first" if fault == "before" else None)


def test_retained_effort_requires_positive_target_evidence(native_room, monkeypatch):
    from agent_runtime.chats.console import operator_session_models as picker
    service, run, (member, _) = native_room
    first, second = (model_key(PROVIDER, name) for name in ("first", "second"))
    model_call(service, run, member, model_id=first)
    model_call(service, run, member, reasoning_effort="low")
    revision = service.runs.get(run["run_id"])["revision"]
    original = picker.operator_model_facts

    def unavailable(params):
        result = original(params)
        for item in result["facts"]["models"]:
            if item["id"] == second:
                item["reasoning_capabilities"] = {"state": "unknown", "levels": None}
        return result

    with monkeypatch.context() as patch:
        patch.setattr(picker, "operator_model_facts", unavailable)
        with pytest.raises(DiscussionError, match="reasoning capabilities unavailable"):
            model_call(service, run, member, model_id=second, save_default=True)
    assert service.runs.get(run["run_id"])["revision"] == revision
    assert model_call(service, run, member)["current_model_id"] == first
    after = model_call(service, run, member, model_id=second, save_default=True)
    assert after["current_model_id"] == after["default_model_id"] == second
    assert after["reasoning_effort"] == "low"


def _device(service, operation, params):
    """A paired device signed in as ``params["client_scope"]`` (none: it names no account): never the operator."""
    from agent_runtime.chats import ChatPrincipal
    from agent_runtime.discussions import execute_discussion
    return execute_discussion(service, operation, params, actor_id="device",
                              principal=ChatPrincipal(client_scope=params.get("client_scope")))


def test_an_account_starts_a_room_locally_and_changes_no_local_agent(native_room):
    """Owner ruling 2026-12-18: a discussion is its owner's record in the workspace it reads, so any account starts
    one in a workspace no account owns; the agent's own record is that workspace's content, the operator's alone.

    MUTATION (``definition_rpc.workspace_access``): ask write intent there and the device's room is refused.
    MUTATION (``member_models._select``): drop the agent-default arm and the device saves the local agent's default.
    MUTATION (``discussions.rpc._principal_request``): let no ``client_scope`` read as the operator and the
    unscoped device lists every account's rooms."""
    service, run, members = native_room
    first = members[0]
    store = PersonaInstanceStore()
    room = _device(service, "run.start_room", dict(workspace_id="ws_conversations", idempotency_key="device-room",
        topic="", client_scope=OWNER, spec=dict(name="Device room", participants=[
            dict(install_id=service.context.install_id, instance_id=member["instance_id"]) for member in members],
            settings=dict(rounds=1, user_participates=True, allow_invitations=True, moderator=None))))["run"]
    assert room["workspace_id"] == "ws_conversations"
    before = store.get(first["instance_id"])
    identity = dict(workspace_id=run["workspace_id"], run_id=run["run_id"], member_id=first["member_id"],
                    client_scope=OWNER)
    revision = service.runs.get(run["run_id"])["revision"]
    with pytest.raises(DiscussionError, match="scope denied"):
        _device(service, "run.member_model", dict(identity, expect_revision=revision, idempotency_key="device-default",
                                                  model_id=model_key(PROVIDER, "second"), save_default=True))
    assert store.get(first["instance_id"]) == before
    # The room's own chat is the discussion's record: the device changes its model.
    chosen = _device(service, "run.member_model", dict(identity, expect_revision=revision,
                                                       idempotency_key="device-chat",
                                                       model_id=model_key(PROVIDER, "first")))
    assert chosen["command_result"]["state"] == "done" and store.get(first["instance_id"]) == before
    # Another account reads neither room, and naming no account makes no caller the operator.
    for key in (run["run_id"], room["run_id"]):
        with pytest.raises(DiscussionError, match="run not found"):
            _device(service, "run.get", dict(workspace_id="ws_conversations", run_id=key, client_scope=OTHER))
    assert _device(service, "run.list", dict(client_scope=OTHER))["runs"] == []
    with pytest.raises(DiscussionError, match="scope denied"):
        _device(service, "run.list", {})
    # This computer's console naming no account lists every room.
    everyone = execute(service, "run.list", {}, actor_id="operator")["runs"]
    assert {run["run_id"], room["run_id"]} <= {row["run_id"] for row in everyone}
