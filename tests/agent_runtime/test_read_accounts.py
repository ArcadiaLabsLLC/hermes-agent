"""A read about a workspace answers only what the asking account may read (owner ruling 2026-12-18).

Row RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE. Through the dispatcher, real
stores: a local workspace any paired account reads, and a workspace in a server realm whose live membership the
backend answers (stood in at its one HTTP call). MEMBER holds a credential and the backend's ``pull``; STRANGER
holds none. A paired device never names its account: the dispatcher injects the one its pairing bound.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.chats.sessions.persona_chat_history.messages import ArtifactReader
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_kit import realm_membership
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.serve.rpc.serve_rpc import caller_scope
from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller
from agent_runtime.board import BoardStore
from tests.agent_runtime.realm_reviews import reviewed
from tests.agent_runtime.test_persona_instance_identity import _seed_row
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace, dev_persona, qa_persona

MEMBER, STRANGER = "a" * 64, "b" * 64
TEAM, GHOST = "ws_team_reads", "ws_nobody_here"


def _context(account, emit=None):
    if account is None:
        return RpcContext(emit=emit, connection_key="op")
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id=account, device_tier="console",
                                       connection_key=account, transport="gateway"),
                      emit=emit, connection_key=account)


def call(account, method, emit=None, **params):
    frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method,
                                      "params": reviewed(method, params)}, _context(account, emit))
    return frame


def result(account, method, **params):
    frame = call(account, method, **params)
    assert "error" not in frame, frame
    return frame["result"]


@pytest.fixture
def world(tmp_path, monkeypatch, qa_persona, dev_persona):
    """A local workspace with ``local`` (steered by ``team``), and the server realm's workspace with ``team``."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.store import RealmStore, WorkspaceStore

    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("device", device_id))
    _seed_workspace()
    _seed_workspace(TEAM)
    realm = RealmStore().create(name="Team", server_id="server")
    realm.workspace_ids = [TEAM]
    RealmStore().save(realm)
    team_ws = WorkspaceStore().get(TEAM)
    team_ws.realm_id = realm.id
    WorkspaceStore().save(team_ws)
    store = PersonaInstanceStore()
    team = store.add_instance(persona_id="dev", placement_id="team_agent_1", display_name="Team", workspace_id=TEAM)
    local = store.add_instance(persona_id="dev", placement_id="local_agent_1", display_name="Local",
                               workspace_id=WORKSPACE)
    local.steered_by = [team.id]
    store.update(local)
    # The team agent's chat, which every account here owns (the chat store's owner answer, stood in): its prompt
    # is still answered only to a reader of the team workspace.
    team.default_chat_session_id = "sess_team"
    store.update(team)
    loose = store.add_instance(persona_id="dev", placement_id="loose_agent_1", display_name="Placed nowhere")
    alias = _seed_row("persona_personainst_teamalias", persona_id="dev", display_name="Team alias")
    alias.workspace_id = TEAM
    store.update(alias)
    board = BoardStore().ensure_default_board(TEAM).board_id
    monkeypatch.setattr(ArtifactReader, "_owns", lambda self, session_id: session_id == "sess_team")
    credential = tmp_path / "bound.json"
    credential.write_text(json.dumps(dict(client_scope=MEMBER, realm_id=realm.id, api_base="https://example.invalid",
        api_token="test", git_authorization="test", git_url="https://example.invalid/test",
        expires_at="2099-01-01T00:00:00Z", schema_version=1)), encoding="utf-8")
    monkeypatch.setenv(realm_membership.CREDENTIAL_ENV_VAR, str(credential))
    backend = {"up": True}

    def backend_answer(method, url, **kw):
        if not backend["up"]:
            raise RealmSyncError("sync_remote_unreachable", "down", retryable=True)
        return 200, {"allowed": url.endswith("=pull")}

    monkeypatch.setattr(realm_membership, "_request_json", backend_answer)
    return {"realm": realm.id, "team": team.id, "local": local.id, "loose": loose.id, "board": board,
            "alias": alias.id, "backend": backend}


def _single_reads(w):
    """(method, params about the team workspace's thing, the same params naming nothing). The agent's prompt
    section (``runtime.prompt_observability.agent``) answers nothing until a prompt is stored, so it is not here:
    its workspace fence is ``console_operations._agent_refused``, which the agent's detail answers through."""

    target = {"kind": "instance", "id": w["team"], "persona_id": "dev"}
    exact = lambda agent: {"targets": [{"kind": "instance", "persona_instance_id": agent}],
                           "install_id": _install()}
    return [
        ("runtime.workspace.get", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.steering", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.list", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.list", {"realm_id": w["realm"]}, {"realm_id": "realm_ghost"}),
        ("runtime.workspace.list", {"realm_id": w["realm"]}, {"realm_id": "realm_ghost"}),
        ("runtime.board.list", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.realm.get", {"realm_id": w["realm"]}, {"realm_id": "realm_ghost"}),
        ("runtime.office.get", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.workspace.skills.list", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.detail", {"instance_id": w["team"]}, {"instance_id": "personainst_ghost"}),
        ("runtime.board.get", {"board_id": w["board"]}, {"board_id": "board_ghost"}),
        ("runtime.realm.skills.list", {"realm_id": w["realm"], "workspace_id": None},
         {"realm_id": "realm_ghost", "workspace_id": None}),
        ("runtime.persona.instance.resolve", {"persona_instance_ids": [w["alias"]]},
         {"persona_instance_ids": ["persona_personainst_ghost"]}),
        ("runtime.prompt_observability.revision", {"instance_id": w["team"]}, {"instance_id": "personainst_ghost"}),
        ("runtime.character.assignment.get", target, dict(target, id="personainst_ghost")),
        ("runtime.persona.instance.resolve", exact(w["team"]), exact("personainst_ghost")),
    ]


def _install():
    from agent_runtime.install_roots import ensure_install_identity
    from agent_runtime.install_roots import roots

    return ensure_install_identity(roots.store_root()).install_id


def _blind(frame, *values):
    """The frame with every id it was asked about made one placeholder: what a reader can tell apart."""

    text = json.dumps(frame, sort_keys=True, default=str)
    for value in sorted(set(values), key=len, reverse=True):
        text = text.replace(value, "<id>")
    return text


def test_a_stranger_reads_another_accounts_workspace_as_a_missing_one(world):
    # An agent placed in no workspace is in no server realm: like a local workspace's, every paired account's.
    for reader in (MEMBER, STRANGER, None):
        detail = result(reader, "runtime.persona.instance.detail", instance_id=world["loose"])
        assert detail["persona_instance"]["persona_instance_id"] == world["loose"]
    for method, about, nothing in _single_reads(world):
        member, stranger = call(MEMBER, method, **about), call(STRANGER, method, **about)
        operator = call(None, method, **about)
        missing = call(STRANGER, method, **nothing)
        asked = [str(value) for value in (*about.values(), *nothing.values()) if isinstance(value, str)]
        asked += [world["team"], world["loose"], world["alias"], "personainst_ghost", "persona_personainst_ghost"]
        # The member and the operator are answered; the stranger is told exactly what a missing id tells.
        assert _blind(stranger, *asked) == _blind(missing, *asked), method
        assert _blind(member, *asked) != _blind(missing, *asked) != _blind(operator, *asked), method


def test_lists_answer_only_the_readers_rows(world):
    names = lambda account: {row["id"] for row in result(account, "runtime.workspace.list")["workspaces"]}
    assert {WORKSPACE, TEAM} <= names(MEMBER) and TEAM in names(None)
    assert WORKSPACE in names(STRANGER) and TEAM not in names(STRANGER)
    unscoped = result(None, "runtime.workspace.list")
    assert unscoped["scope"]["kind"] == "install" and result(STRANGER, "runtime.workspace.list")["scope"]["kind"] == "account"
    realms = result(STRANGER, "runtime.realm.list")
    assert world["realm"] not in json.dumps(realms) and realms["complete"] is True
    assert world["realm"] in json.dumps(result(MEMBER, "runtime.realm.list"))
    assert "complete" not in result(None, "runtime.realm.list")
    for method in ("runtime.persona.instance.list", "runtime.operator.channel.list", "runtime.persona.list"):
        assert world["team"] in json.dumps(result(MEMBER, method)), method
        assert world["team"] not in json.dumps(result(STRANGER, method)), method
    assert TEAM not in json.dumps(result(STRANGER, "runtime.persona.list"))
    boards = lambda account: {row["board_id"] for row in result(account, "runtime.board.list")["boards"]}
    assert world["board"] in boards(MEMBER) and world["board"] not in boards(STRANGER)
    # The local agent's steering names its parent only to a reader of the parent's workspace.
    parents = lambda account: [p["persona_instance_id"] for row in result(
        account, "runtime.persona.instance.steering", workspace_id=WORKSPACE)["steering"] for p in row["parents"]]
    assert parents(MEMBER) == parents(None) == [world["team"]] and parents(STRANGER) == []


def test_an_unchecked_membership_is_unavailable_never_denied(world):
    world["backend"]["up"] = False
    listing = result(MEMBER, "runtime.workspace.list")
    assert listing["complete"] is False and TEAM not in json.dumps(listing["workspaces"])
    for method, params in (("runtime.workspace.get", {"workspace_id": TEAM}),
                           ("runtime.persona.instance.steering", {"workspace_id": TEAM})):
        assert call(MEMBER, method, **params)["error"]["data"]["reason"] == "membership_unavailable", method
    assert result(MEMBER, "runtime.persona.list")["complete"] is False
    assert result(None, "runtime.workspace.get", workspace_id=TEAM)["workspace"]["id"] == TEAM


def test_the_operator_is_told_a_missing_workspace_is_missing(world):
    assert call(None, "runtime.persona.instance.steering", workspace_id=GHOST)["error"]["data"]["reason"] == "not_found"


def test_a_device_cannot_name_another_accounts_scope(world):
    refused = call(STRANGER, "runtime.workspace.get", workspace_id=TEAM, client_scope=MEMBER)
    assert "error" in refused and TEAM not in json.dumps(refused.get("result"))


def test_a_stranger_hears_no_notice_of_another_accounts_workspace(world):
    from agent_runtime.serve.socket.list_changes import ListKind, publish_list_change

    heard = {MEMBER: [], STRANGER: []}
    for account, sink in heard.items():
        assert "result" in call(account, "runtime.lists.subscribe", emit=sink.append)
    try:
        publish_list_change(ListKind.WORKSPACES, {"workspace_id": TEAM, "realm_id": world["realm"],
                                                  "change": "workspace.updated"})
        publish_list_change(ListKind.AGENTS, {"persona_instance_id": world["team"], "workspace_ids": [TEAM]})
        publish_list_change(ListKind.WORKSPACES, {"workspace_id": WORKSPACE, "change": "workspace.updated"})
        # An agent placed in no workspace is every paired account's, so every one hears it.
        publish_list_change(ListKind.AGENTS, {"persona_instance_id": world["loose"], "workspace_ids": []})
    finally:
        for account in heard:
            call(account, "runtime.lists.subscribe", watch=False)
    kinds = lambda account: [(f["params"]["kind"], f["params"].get("workspace_id")) for f in heard[account]]
    assert kinds(MEMBER) == [("workspaces", TEAM), ("agents", None), ("workspaces", WORKSPACE), ("agents", None)]
    assert kinds(STRANGER) == [("workspaces", WORKSPACE), ("agents", None)]


def test_a_stranger_cannot_watch_another_accounts_agents_or_deliveries(world):
    from agent_runtime.running_work import DISPATCH_DELIVERY_SUBSCRIPTIONS, DISPATCH_DELIVERY_WATCH_KEY
    from agent_runtime.serve.socket.serve_workspace_subscriptions import PERSONA_INSTANCE_SUBSCRIPTIONS

    heard = {MEMBER: [], STRANGER: []}
    refused = call(STRANGER, "runtime.persona.instance.subscribe", emit=heard[STRANGER].append, workspace_id=TEAM)
    assert refused["error"]["data"]["reason"] == "not_found"
    assert not PERSONA_INSTANCE_SUBSCRIPTIONS.watches(STRANGER, TEAM)
    assert result(MEMBER, "runtime.persona.instance.subscribe", emit=heard[MEMBER].append, workspace_id=TEAM)
    PERSONA_INSTANCE_SUBSCRIPTIONS.unwatch(MEMBER, TEAM)
    # The delivery's chat is stored and untagged, so the chats' owner rule opens it to both: the workspace decides.
    from contextlib import closing

    from hermes_constants import get_hermes_home
    from persistence.conversation.sessions import NewSession
    from tests._downstream.state_db_scope import open_test_store

    with closing(open_test_store(db_path=get_hermes_home() / "state.db")) as db:
        db.sessions.create(NewSession(session_id="sess_team", source="mission_chat"))
    for account, sink in heard.items():
        assert result(account, "runtime.operator.channel.deliveries.subscribe", emit=sink.append)["subscribed"]
    try:
        DISPATCH_DELIVERY_SUBSCRIPTIONS.publish(DISPATCH_DELIVERY_WATCH_KEY, {
            "session_id": "sess_team", "persona_instance_id": world["team"], "dispatch_id": "d1"})
    finally:
        for account in heard:
            call(account, "runtime.operator.channel.deliveries.subscribe", watch=False)
    assert [f["params"]["dispatch_id"] for f in heard[MEMBER]] == ["d1"] and heard[STRANGER] == []


def test_every_read_says_whose_facts_it_answers():
    from agent_runtime.serve import LOCAL_CONSOLE_METHODS
    from agent_runtime.serve.rpc.serve_rpc.account_fence import READ_ACCOUNTS, Answers
    from agent_runtime.serve.rpc.serve_rpc.dispatch import _hears_client_scope
    from agent_runtime.vocabulary import TIER_READ

    reads = {name for name, tier in serve_rpc.method_tiers().items() if tier == TIER_READ}
    # MUTATION: drop a declaration and this test names the read nobody decided.
    assert reads == set(READ_ACCOUNTS)
    for name, (answers, evidence) in READ_ACCOUNTS.items():
        assert evidence, name
        if answers is Answers.WORKSPACE:
            assert _hears_client_scope(name), f"{name} never hears a paired device's account"
        if answers is Answers.LOCAL:
            assert name in LOCAL_CONSOLE_METHODS, name
