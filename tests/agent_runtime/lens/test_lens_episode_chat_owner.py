"""A Lens episode inherits the monitor's first owner. An operator-only episode stays private."""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

from types import SimpleNamespace

import pytest

from agent_runtime.workspaces import ensure_default_scope

from agent_runtime import chat_history
from tests.agent_runtime.lens.test_lens_exit_door import door  # noqa: F401  (a fixture: a recorded session owner)
from tests.agent_runtime.test_instance_history import create, read_history
from tests.agent_runtime.placed_agent import PERSONA
from tests.agent_runtime.test_subscription_account_filter import connections, _subscribe_all

SCOPE = "a" * 64
OTHER = "b" * 64


@pytest.fixture
def placed_agent(door):
    ensure_default_scope(boot=True)
    return {"persona_instance_id": f"personainst_{PERSONA}_1"}


def _manifest(monitor_id="status") -> dict:
    return {"version": 1, "monitor_id": monitor_id, "persona_id": None, "rules": [],
            "feeds": [{"version": 1, "id": "api", "kind": "http_json", "interval_ms": 5000,
                       "source": {"url": "https://status.example.invalid/health", "selector": "$.cpu"}}],
            "automation": {"level": "notify", "when": "urgent", "daily_turn_cap": 0}}


def _call(method: str, params: dict) -> dict:
    from agent_runtime.serve_methods import serve_rpc

    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def _seal(params: dict, *, device_scope=None, device=False) -> dict:
    from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller
    from agent_runtime.serve_methods.serve_rpc import caller_scope
    from agent_runtime.serve_methods import RpcContext, handle_request

    if not device:
        return _call("runtime.lens.seal", params)
    original = caller_scope.device_identity
    caller_scope.device_identity = lambda device_id: ("phone", device_scope)
    try:
        caller = RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="console")
        request = {"jsonrpc": "2.0", "id": 1, "method": "runtime.lens.seal", "params": params}
        return handle_request(request, RpcContext(caller=caller))
    finally:
        caller_scope.device_identity = original


def _created(monitor_id="status", *, owner=SCOPE) -> None:
    params = {"manifest": _manifest(monitor_id)}
    if owner is not None:
        params["client_scope"] = owner
    assert _call("runtime.lens.create", params)["result"]["state"] == "draft"


def _episode(monitor_id="status"):
    return SimpleNamespace(id="ep_1", monitor_id=monitor_id, rule_id="alert", ordinal=1)


def _forged(door, **how):
    """One turn of the Episode through the forge its exit door runs: ``(ok, what it left)``."""
    from agent_runtime.chat_turn import TurnTokenBudget, armed_turn_budget

    with armed_turn_budget("lens-episode-ep_1", TurnTokenBudget(token_limit=None, call_limit=None)):
        return door.forge(manifest={"persona_id": PERSONA}, episode=_episode(), message="do it", **how)


def _mint(door, owner):
    _created(owner=owner)
    assert "result" in _seal({"monitor_id": "status"})
    ok, left = _forged(door)
    assert ok, left
    return left["session_id"]


@pytest.mark.parametrize("owner", [None, SCOPE])
def test_episode_never_borrows_the_personas_current_chat_owner(door, placed_agent, owner):
    # M17: borrowing the selected chat's OTHER digest gives it the unowned monitor's episode.
    # MUTATION: make the Episode's chat with no ``client_scope`` and the owned monitor's reads as nobody's.
    from agent_runtime.agents import placed_instance_for

    selected = create(placed_agent, "other-chat", owner=OTHER)
    assert placed_instance_for(PERSONA).default_chat_session_id == selected
    session = _mint(door, owner)
    assert chat_history.episode_chat_matches(session, "status", owner)
    assert not chat_history.episode_chat_matches(session, "status", OTHER)
    assert not chat_history.episode_chat_matches(session, "another-monitor", owner)
    with chat_history.existing_chat_session(session_id=session) as stored:
        assert stored.owner == owner


@pytest.mark.parametrize("owner", [None, SCOPE])
def test_episode_directory_reads_and_pushes_follow_the_monitor(door, placed_agent, connections, owner):
    # M13: treating an operator-only audience as an ordinary untagged chat exposes it to B.
    from agent_runtime.serve import LISTS_CHANGED_METHOD

    _subscribe_all(connections, "runtime.lists.subscribe")
    session = _mint(door, owner)

    def heard(who):
        notices = connections[who].heard(LISTS_CHANGED_METHOD)
        return [item for item in notices if item.get("session_id") == session]

    connections["operator"].wait_for_chat(session)
    assert heard("operator")
    assert all("client_scope" not in frame and "lens_monitor_id" not in frame for frame in heard("operator"))
    assert bool(heard("a")) is (owner == SCOPE)
    assert not heard("b")
    assert chat_history.read_persona_chat(session) is not None
    for account in (SCOPE, OTHER):
        allowed = account == owner
        assert (chat_history.chat_owner_refusal(session, account) is None) is allowed
        assert (chat_history.read_persona_chat(session, client_scope=account) is not None) is allowed
        page = read_history(client_scope=account, all_accounts=True)["result"]["conversations"]
        assert (session in {row["session_id"] for row in page}) is allowed


def test_a_missing_monitor_never_opens_a_chat(door, placed_agent):
    def listed():
        return [row["session_id"] for row in read_history(client_scope=SCOPE, all_accounts=True)["result"]["conversations"]]

    before = listed()  # MUTATION: go on without an owner in ``_episode_chat`` and the turn runs
    assert _forged(door) == (False, {"error_kind": "monitor_not_found"})
    assert listed() == before and door.owner.made == door.calls == []


def test_follow_up_refuses_repointed_receipt_before_permissions_or_turn(door, placed_agent, monkeypatch):
    from agent_runtime.chat_tools import ChatToolPermissionStore

    _created()
    other_chat = create(placed_agent, "other-chat", owner=OTHER)
    monkeypatch.setattr(ChatToolPermissionStore, "set", lambda *a, **kw: pytest.fail("changed another chat"))
    # MUTATION: drop ``episode_chat_mismatch`` in ``_episode_chat`` and the other chat's permission is changed.
    assert _forged(door, session_id=other_chat) == (False, {"error_kind": "episode_chat_mismatch"})
    assert door.calls == []


def test_live_tool_identity_requires_a_verified_sender_and_private_transcript(door, placed_agent):
    from agent_runtime.turn_run import AgentRunRequest
    from agent_runtime.chat_turn import lens_turn_scope, live_turn
    from agent_runtime.vocabulary import bind_persona_turn_agent

    def scope_for(session, **args):
        with chat_history.existing_chat_session(session_id=session) as stored:
            account = chat_history.verified_turn_account(stored.db, session, SimpleNamespace(**args))
        request, seat = AgentRunRequest(profile=None, turn_account=account), placed_agent["persona_instance_id"]
        agent = SimpleNamespace(_persona_chat_root_session_id=session, _persona_chat_turn_id="live")
        with bind_persona_turn_agent(agent):
            assert lens_turn_scope() is None
            with live_turn(agent=agent, turn_id="live", session_id=session, request=request,
                           persona_instance_id=seat):
                result = lens_turn_scope()
                with bind_persona_turn_agent(SimpleNamespace(**vars(agent))):
                    assert lens_turn_scope() is None
            assert lens_turn_scope() is None
            with live_turn(agent=agent, turn_id="later", session_id=session, request=request,
                           persona_instance_id=seat):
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
    episode = _mint(door, None)
    assert scope_for(episode, _lens_monitor_id="status") == (None,)
    assert scope_for(episode, _lens_monitor_id="other") is None
    assert scope_for(episode, client_scope=OTHER) is None
    assert scope_for(episode) is None


def test_scoped_automated_turn_cannot_write_operator_tool_results(door, placed_agent):
    episode = _mint(door, SCOPE)
    with chat_history.existing_chat_session(session_id=episode) as stored:
        assert chat_history.verified_turn_account(stored.db, episode, SimpleNamespace()) is None
        forge = SimpleNamespace(_lens_monitor_id="status")
        assert chat_history.verified_turn_account(stored.db, episode, forge) == (SCOPE,)


def test_an_old_owner_less_episode_chat_is_operator_only_and_an_ordinary_untagged_chat_stays_open(placed_agent):
    """A chat a Lens Episode opened before chats had owners carries only the marker on its first user row;
    the owner check holds it, and its compression child, to the operator, with no boot stamp (owner
    2026-12-20). An ordinary untagged chat stays open to a scoped account (owner 2026-12-12).
    MUTATION: leave ``LENS_EPISODE_MARKED`` unset in ``mark_lens_episodes`` and every account reads the Episode's."""
    from contextlib import closing

    from agent_runtime.vocabulary import persona_chat_session_id_for
    from tests.agent_runtime.chat_seed import chat_store, stored_chat

    with closing(chat_store()) as db:
        episode, ordinary = (stored_chat(db, persona_chat_session_id_for(placed_agent["persona_instance_id"]), PERSONA,
                                         independent_conversation=True) for _ in range(2))
        db.messages.append(episode, NewMessage(
            role="user", content="cpu high", finish_reason="lens_episode:ep_old"))
        db.messages.append(ordinary, NewMessage(role="user", content="hello"))
        db.sessions.create(NewSession(session_id="old-compression-tip", source="tool_compression_tip",
                                      parent_session_id=episode, model_config={"mission_chat_root_id": episode}))
        assert "client_scope" not in str(session_record_row(db, episode)["model_config"])
    for scope in (SCOPE, OTHER):
        assert chat_history.chat_owner_refusal(ordinary, scope) is None
        for sid in (episode, "old-compression-tip"):
            assert chat_history.chat_owner_refusal(sid, scope) is not None, (sid, scope)
    assert chat_history.chat_owner_refusal(episode, None) is None  # the operator keeps it
    rows = read_history(client_scope=SCOPE, all_accounts=True)["result"]["conversations"]
    assert {row["session_id"]: row["openable"] for row in rows if row["session_id"] in (episode, ordinary)} == {
        episode: False, ordinary: True}


def test_a_malformed_scope_is_refused_and_nothing_is_sealed():
    _created()
    for bad in ("not-a-digest", None, 7):
        refused = _seal({"monitor_id": "status", "client_scope": bad})["error"]
        assert refused["data"] == {"reason": "invalid_client_scope"}
    assert _call("runtime.lens.get", {"monitor_id": "status"})["result"]["sealed"] is None


def test_a_scoped_reseal_never_moves_another_accounts_monitor():
    from agent_runtime.lens.store import LensStore

    _created()
    _seal({"monitor_id": "status", "client_scope": SCOPE})
    _created()  # the next revision's draft
    refused = _seal({"monitor_id": "status", "client_scope": OTHER})["error"]
    assert refused["data"] == {"reason": "monitor_not_found", "detail": ""}
    assert LensStore().owner_of("status") == SCOPE
    # An unscoped native operator's re-seal keeps the recorded owner rather than clearing it.
    assert _seal({"monitor_id": "status"})["result"]["sealed"]["revision"] == 2
    assert LensStore().owner_of("status") == SCOPE


def test_a_paired_device_is_held_to_its_pairing_scope():
    from agent_runtime.lens.store import LensStore

    _created()
    # Naming another account than the one its pairing bound: refused, nothing sealed.
    refused = _seal({"monitor_id": "status", "client_scope": OTHER}, device=True, device_scope=SCOPE)["error"]
    assert refused["data"] == {"reason": "device_account_mismatch"}
    # A device whose pairing bound no account is refused, naming one or not.
    refused = _seal({"monitor_id": "status", "client_scope": SCOPE}, device=True, device_scope=None)["error"]
    assert refused["data"] == {"reason": "device_account_unbound"}
    assert LensStore().owner_of("status") == SCOPE
    # Naming nothing uses the pairing digest already recorded on the draft.
    assert _seal({"monitor_id": "status"}, device=True, device_scope=SCOPE)["result"]["sealed"]["revision"] == 1
    assert LensStore().owner_of("status") == SCOPE
