"""A room member's model is its own chat's: what a person may change from the room, and what nobody may.

The inventory, the agents and the room are real; the session authority is stood in for (``RoomAuthority``)."""
import json

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_settings import model_key
from agent_runtime.discussions import DiscussionError, NativeContext
from agent_runtime.install_roots import ensure_install_identity, roots
from agent_runtime.serve_methods import serve_rpc
from hermes_constants import get_hermes_home
from tests.agent_runtime.discussion_principal import call as execute
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.agent_runtime.placed_agent import chat_head, OWNER, OTHER  # noqa: F401  (fixtures)
from tests.agent_runtime.placed_agent import qa_persona, placed_agent, PERSONA, WORKSPACE  # noqa: F401  (fixtures)
from tests.agent_runtime.test_discussion_runtime import RoomAuthority, room_service, wait_until
from tests.agent_runtime.test_sign_in_names import EMAIL, KEY_EMAIL, NAMES, USERNAME, sign_ins  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(90)
PROVIDER = "custom:test-endpoint"


class _Context(NativeContext):
    lose_callback = False

    def member_home(self, _member):
        return self.home

    def invoke(self, turn):
        return turn.ask("clarify", question="Which?", choices=["A", "B"]) or ""


@pytest.fixture
def catalog(monkeypatch):
    """One endpoint with two models, as the agents' profile offers them; nothing listens there."""
    monkeypatch.setattr("hermes_cli.inventory._prewarm_pricing_async", lambda *_a, **_k: None)
    home = get_hermes_home()
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text(json.dumps({"providers": {"test-endpoint": {
        "name": "Test endpoint", "base_url": "http://127.0.0.1:1/v1", "key_env": "TEST_ENDPOINT_API_KEY",
        "discover_models": False, "models": {"first": {}, "second": {}}}}}), encoding="utf-8")
    (home / ".env").write_text("TEST_ENDPOINT_API_KEY=isolated-test-key\n", encoding="utf-8")


@pytest.fixture
def native_room(placed_agent, catalog):
    second = serve_rpc.handle_request(dict(jsonrpc="2.0", id="second", method="runtime.agent.place",
        params=dict(persona_id=PERSONA, workspace_id=WORKSPACE, position=[3.0, 2.0],
                    idempotency_key="second-model-member")))["result"]
    install = ensure_install_identity(roots.store_root()).install_id
    seed_workspace_record("ws_conversations")
    context = _Context(roots.store_root(), get_hermes_home(), install)
    context.authority = RoomAuthority(context)
    service = room_service(context)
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


def _selection(service, run, member, key, *, owner=OWNER, **values):
    return dict(workspace_id=run["workspace_id"], run_id=run["run_id"], member_id=member["member_id"],
                client_scope=owner, expect_revision=service.runs.get(run["run_id"])["revision"],
                idempotency_key=key, **values)


def test_a_members_model_changes_only_its_own_chat(native_room):
    service, run, (first, second) = native_room
    store, chats = PersonaInstanceStore(), service.context.authority.chats
    before = store.get(first["instance_id"])
    peer = model_call(service, run, second)
    chosen = model_call(service, run, first, model_id=model_key(PROVIDER, "first"))
    assert chosen["session_id"] == first["session_id"] and chosen["current_model_id"] == model_key(PROVIDER, "first")
    assert model_call(service, run, second)["current_model_id"] == peer["current_model_id"]
    assert chats[first["session_id"]]["info"] == {"provider": PROVIDER, "model": "first"}
    assert not chats[second["session_id"]]["info"] and not service.context.authority.turns
    assert store.get(first["instance_id"]) == before


def test_a_pick_is_refused_to_others_and_while_the_member_works(native_room):
    service, run, (member, _) = native_room
    choice = dict(model_id=model_key(PROVIDER, "first"))
    with pytest.raises(DiscussionError, match="run not found"):
        model_call(service, run, member, owner=OTHER, **choice)
    with pytest.raises(DiscussionError, match="member not found"):
        model_call(service, run, {"member_id": "missing"}, **choice)
    execute(service, "run.send", dict(workspace_id=run["workspace_id"], run_id=run["run_id"], client_scope=OWNER,
        expect_revision=service.runs.get(run["run_id"])["revision"], idempotency_key="send", message="Go"), actor_id="operator")
    wait_until(lambda: service.context.authority.turns)
    # MUTATION (``member_models._select``): drop the unresolved check and a pick lands under a running turn.
    with pytest.raises(DiscussionError, match="conversation busy"):
        model_call(service, run, member, **choice)
    assert not service.context.authority.chats[member["session_id"]]["info"]


def test_a_pick_is_checked_and_its_replay_changes_nothing_again(native_room):
    service, run, (member, _) = native_room
    pick = _selection(service, run, member, "first", model_id=model_key(PROVIDER, "first"))

    def change(**values):
        return execute(service, "run.member_model", {**pick, **values}, actor_id="operator")

    with pytest.raises(DiscussionError, match="model unavailable"):
        change(model_id=model_key(PROVIDER, "not-offered"))
    with pytest.raises(DiscussionError, match="invalid model selection"):  # an agent's default is its profile's
        change(save_default=True)
    assert service.runs.commands(run["run_id"]) == []
    result = change()
    assert result["command_result"]["state"] == "done"
    with pytest.raises(DiscussionError, match="idempotency conflict"):
        change(model_id=model_key(PROVIDER, "second"))
    with pytest.raises(DiscussionError, match="stale revision"):
        change(idempotency_key="stale")
    assert len(service.runs.commands(run["run_id"])) == 1
    second = model_call(service, run, member, model_id=model_key(PROVIDER, "second"))["current_model_id"]
    assert change() == result
    assert model_call(service, run, member)["current_model_id"] == second == model_key(PROVIDER, "second")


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
    MUTATION (``member_models._select``): let ``save_default`` by and the agent's pick is taken for the room's.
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
    with pytest.raises(DiscussionError, match="invalid model selection"):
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


def test_a_paired_device_reads_a_members_accounts_by_neutral_names(native_room, sign_ins):  # noqa: F811
    """This computer's console reads the accounts as they are named here, a paired device by neutral names."""
    service, run, (member, _) = native_room
    asked = dict(workspace_id=run["workspace_id"], run_id=run["run_id"], member_id=member["member_id"],
                 client_scope=OWNER)

    def labels(answer):
        return [row["label"] for row in answer["facts"]["provider_usage"]["deepseek"]["accounts"]]

    own = execute(service, "run.member_models", asked, actor_id="owner-console")
    assert labels(own) == [EMAIL, USERNAME, "Work key", KEY_EMAIL]
    assert labels(_device(service, "run.member_models", asked)) == NAMES
