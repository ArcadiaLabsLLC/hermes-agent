"""A Lens episode inherits the monitor's first owner. An operator-only episode stays private."""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

from types import SimpleNamespace

import pytest

from tests.serve_authority import minted

from agent_runtime.chat_turn import DEFAULT_WORKSPACE_ID, ensure_default_scope

from agent_runtime import chats
from agent_runtime.lens import trigger
from tests.agent_runtime.test_instance_conversation_owner import chat_head
from tests.agent_runtime.test_instance_history import create, read_history
from tests.agent_runtime.persona_instance_mint import mint_placed_instance
from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, qa_persona
from tests.agent_runtime.test_subscription_account_filter import connections, _subscribe_all

SCOPE = "a" * 64
OTHER = "b" * 64


@pytest.fixture
def placed_agent(qa_persona):
    ensure_default_scope(boot=True)
    instance = mint_placed_instance(PERSONA, workspace_id=DEFAULT_WORKSPACE_ID)
    return {"persona_instance_id": instance.id}


def _manifest(monitor_id="status") -> dict:
    return {"version": 1, "monitor_id": monitor_id, "persona_id": None, "rules": [],
            "feeds": [{"version": 1, "id": "api", "kind": "http_json", "interval_ms": 5000,
                       "source": {"url": "https://status.example.invalid/health", "selector": "$.cpu"}}],
            "automation": {"level": "notify", "when": "urgent", "daily_turn_cap": 0}}


def _call(method: str, params: dict) -> dict:
    from agent_runtime.serve import serve_rpc

    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def _seal(params: dict, *, device_scope=None, device=False) -> dict:
    from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller
    from agent_runtime.serve.rpc.serve_rpc import caller_scope
    from agent_runtime.serve import _runtime_lens_seal
    from agent_runtime.serve import RpcContext

    if not device:
        return _call("runtime.lens.seal", params)
    original = caller_scope.device_identity
    caller_scope.device_identity = lambda device_id: ("phone", device_scope)
    try:
        caller = RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="console")
        return _runtime_lens_seal(1, params, RpcContext(caller=caller))
    finally:
        caller_scope.device_identity = original


def _created(monitor_id="status", *, owner=SCOPE) -> None:
    params = {"manifest": _manifest(monitor_id)}
    if owner is not None:
        params["client_scope"] = owner
    assert _call("runtime.lens.create", params)["result"]["state"] == "draft"


def _episode(monitor_id="status"):
    return SimpleNamespace(id="ep_1", monitor_id=monitor_id, rule_id="alert", ordinal=1)


def _mint(owner):
    _created(owner=owner)
    assert "result" in _seal({"monitor_id": "status"})
    session, refused = trigger._open_episode_chat(PERSONA, _episode(), "ep_1")
    assert session and not refused, refused
    return session


@pytest.mark.parametrize("owner", [None, SCOPE])
def test_episode_never_borrows_the_personas_current_chat_owner(placed_agent, owner):
    # M17: borrowing the selected chat's OTHER digest gives it the unowned monitor's episode.
    from agent_runtime.agents import placed_instance_for

    selected = create(placed_agent, "other-chat", owner=OTHER)
    assert placed_instance_for(PERSONA).default_chat_session_id == selected
    session = _mint(owner)
    assert chats.episode_chat_matches(session, "status", owner)
    assert not chats.episode_chat_matches(session, "status", OTHER)
    assert not chats.episode_chat_matches(session, "another-monitor", owner)
    with chats.existing_chat_session(session_id=session) as stored:
        assert stored.owner == owner
    assert trigger._open_episode_chat(PERSONA, _episode(), "ep_1") == (session, {})


@pytest.mark.parametrize("owner", [None, SCOPE])
def test_episode_directory_reads_and_pushes_follow_the_monitor(placed_agent, connections, owner):
    # M13: treating an operator-only audience as an ordinary untagged chat exposes it to B.
    from agent_runtime.serve import LISTS_CHANGED_METHOD

    _subscribe_all(connections, "runtime.lists.subscribe")
    session = _mint(owner)

    def heard(who):
        notices = connections[who].heard(LISTS_CHANGED_METHOD)
        return [item for item in notices if item.get("session_id") == session]

    connections["operator"].wait_for_chat(session)
    assert heard("operator")
    assert all("client_scope" not in frame and "lens_monitor_id" not in frame for frame in heard("operator"))
    assert bool(heard("a")) is (owner == SCOPE)
    assert not heard("b")
    assert chats.read_persona_chat(session) is not None
    for account in (SCOPE, OTHER):
        allowed = account == owner
        assert (chats.chat_owner_refusal(session, account) is None) is allowed
        assert (chats.read_persona_chat(session, client_scope=account) is not None) is allowed
        rows = chats.read_persona_chat_list(client_scope=account)
        assert (session in {row["session_id"] for row in rows}) is allowed
        page = read_history(client_scope=account, all_accounts=True)["result"]["conversations"]
        assert (session in {row["session_id"] for row in page}) is allowed


def test_a_missing_monitor_never_opens_a_chat(placed_agent):
    before = chats.read_persona_chat_list()
    assert trigger._open_episode_chat(PERSONA, _episode(), "ep_1") == (
        None, {"ok": False, "error_kind": "monitor_not_found"})
    assert chats.read_persona_chat_list() == before


def test_follow_up_refuses_repointed_receipt_before_permissions_or_turn(placed_agent, monkeypatch):
    from agent_runtime.chat_tools import ChatToolPermissionStore

    _created()
    other_chat = create(placed_agent, "other-chat", owner=OTHER)
    monkeypatch.setattr(ChatToolPermissionStore, "set", lambda *a, **kw: pytest.fail("changed another chat"))
    assert trigger.forge_episode_turn(manifest={"persona_id": PERSONA}, episode=_episode(),
                                      message="do it", session_id=other_chat) == (
        False, {"ok": False, "error_kind": "episode_chat_mismatch"})


def test_live_tool_identity_requires_a_verified_sender_and_private_transcript(placed_agent, qa_persona):
    from agent_runtime.agents.identity.mission_chat_turn_inputs import MissionChatTurn
    from agent_runtime.agents.identity.persona_runtime import _session_fields
    from agent_runtime.chat_turn import AgentRunRequest, lens_turn_scope, live_turn
    from agent_runtime.vocabulary import bind_persona_turn_agent

    def scope_for(session, **args):
        with chats.existing_chat_session(session_id=session) as stored:
            account = chats.verified_turn_account(stored.db, session, SimpleNamespace(**args))
        turn = MissionChatTurn(persona=qa_persona, message="read", session_id=session, turn_account=account,
                               persona_instance_id=placed_agent["persona_instance_id"])
        request = AgentRunRequest(profile=None, **_session_fields(turn))
        agent = SimpleNamespace(_persona_chat_root_session_id=session, _persona_chat_turn_id="live")
        with bind_persona_turn_agent(agent):
            assert lens_turn_scope() is None
            with live_turn(agent=agent, turn_id="live", session_id=session, request=request,
                           persona_instance_id=turn.persona_instance_id):
                result = lens_turn_scope()
                with bind_persona_turn_agent(SimpleNamespace(**vars(agent))):
                    assert lens_turn_scope() is None
            assert lens_turn_scope() is None
            with live_turn(agent=agent, turn_id="later", session_id=session, request=request,
                           persona_instance_id=turn.persona_instance_id):
                assert lens_turn_scope() is None
        return result

    ordinary = create(placed_agent, "untagged", owner=None)
    assert scope_for(ordinary, client_scope=OTHER) is None
    assert scope_for(ordinary, requested_by="lens:ep_1:status") is None
    assert scope_for(ordinary, _lens_monitor_id="status") is None
    owned = create(placed_agent, "a", owner=SCOPE)
    assert scope_for(owned, client_scope=OTHER) is None
    assert scope_for(owned, client_scope=SCOPE) == (SCOPE,)
    assert scope_for(owned) is None
    episode = _mint(None)
    assert scope_for(episode, _lens_monitor_id="status") == (None,)
    assert scope_for(episode, _lens_monitor_id="other") is None
    assert scope_for(episode, client_scope=OTHER) is None
    assert scope_for(episode) is None


def test_scoped_automated_turn_cannot_write_operator_tool_results(placed_agent):
    episode = _mint(SCOPE)
    with chats.existing_chat_session(session_id=episode) as stored:
        assert chats.verified_turn_account(stored.db, episode, SimpleNamespace()) is None
        forge = SimpleNamespace(_lens_monitor_id="status")
        assert chats.verified_turn_account(stored.db, episode, forge) == (SCOPE,)


@pytest.mark.parametrize("owner", [None, SCOPE])
def test_boot_repairs_only_corroborated_legacy_episode_chats(placed_agent, owner):
    from contextlib import closing

    from agent_runtime.lens import LensStore, migrate_episode_chat_owners
    from agent_runtime.running_work import build_lens_episode_marker
    from tests.agent_runtime.lens.test_lens_exit_door import _receipt

    _created(owner=owner)
    assert "result" in _seal({"monitor_id": "status"})

    def legacy(key):
        # The old non-selecting mint, carrying a borrowed chat owner and no monitor stamp.
        params = {"persona_id": PERSONA, **placed_agent, "idempotency_key": key, "new_session": True,
                  "client_scope": OTHER, "lens_monitor_id": "injected"}
        outcome = chats.perform_persona_instance_open_chat(
            params, select_session=False, authority=minted("runtime.persona.instance.open_chat"))
        assert outcome.refusal is None
        return outcome.result["session_id"]

    retained = legacy("lens-episode-ep_1:chat")
    ordinary = legacy("ordinary")
    expired = legacy("folded")
    store = LensStore()
    assert store.save_receipt({**_receipt("ep_1"), "session_id": retained})
    assert store.save_receipt({**_receipt("stale"), "session_id": ordinary})
    with closing(chats.default_persona_session_db()) as db:
        db.messages.append(expired, NewMessage(
            role="user", content="expired", finish_reason=build_lens_episode_marker("expired")
        ))
        assert "lens_monitor_id" not in str(session_record_row(db, retained)["model_config"])
        db.sessions.create(NewSession(
            session_id="old-compression-tip", source="tool_compression_tip", parent_session_id=retained
        ))
        db.sessions.end(retained, "compression")
    assert migrate_episode_chat_owners() == 2
    assert migrate_episode_chat_owners() == 0
    assert chats.episode_chat_matches(retained, "status", owner)
    assert chats.chat_owner_refusal(ordinary, OTHER) is None
    assert chats.chat_owner_refusal(ordinary, SCOPE) is not None
    for sid in (retained, "old-compression-tip", expired):
        assert chats.chat_owner_refusal(sid, OTHER) is not None
        assert (chats.chat_owner_refusal(sid, SCOPE) is None) is (sid != expired and owner == SCOPE)


def test_a_malformed_scope_is_refused_and_nothing_is_sealed():
    _created()
    for bad in ("not-a-digest", None, 7):
        refused = _seal({"monitor_id": "status", "client_scope": bad})["error"]
        assert refused["data"] == {"reason": "invalid_client_scope", "detail": ""}
    assert _call("runtime.lens.get", {"monitor_id": "status"})["result"]["sealed"] is None


def test_a_scoped_reseal_never_moves_another_accounts_monitor():
    from agent_runtime.lens.episode_owners import monitor_client_scope

    _created()
    _seal({"monitor_id": "status", "client_scope": SCOPE})
    _created()  # the next revision's draft
    refused = _seal({"monitor_id": "status", "client_scope": OTHER})["error"]
    assert refused["data"] == {"reason": "monitor_not_found", "detail": ""}
    assert monitor_client_scope("status") == SCOPE
    # An unscoped native operator's re-seal keeps the recorded owner rather than clearing it.
    assert _seal({"monitor_id": "status"})["result"]["sealed"]["revision"] == 2
    assert monitor_client_scope("status") == SCOPE


def test_a_paired_device_is_held_to_its_pairing_scope():
    from agent_runtime.lens.episode_owners import monitor_client_scope

    _created()
    # Naming another account than the one its pairing bound: refused, nothing sealed.
    refused = _seal({"monitor_id": "status", "client_scope": OTHER}, device=True, device_scope=SCOPE)["error"]
    assert refused["data"] == {"reason": "device_account_mismatch", "detail": ""}
    # A device whose pairing bound no account is refused, naming one or not.
    refused = _seal({"monitor_id": "status", "client_scope": SCOPE}, device=True, device_scope=None)["error"]
    assert refused["data"] == {"reason": "device_account_unbound", "detail": ""}
    assert monitor_client_scope("status") == SCOPE
    # Naming nothing uses the pairing digest already recorded on the draft.
    assert _seal({"monitor_id": "status"}, device=True, device_scope=SCOPE)["result"]["sealed"]["revision"] == 1
    assert monitor_client_scope("status") == SCOPE
