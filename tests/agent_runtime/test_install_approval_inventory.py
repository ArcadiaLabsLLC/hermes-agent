"""G9 B15. Only native approval candidates enter the account's install read."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from agent_runtime.chat_settings import session_approval_scope
from agent_runtime.running_work import approval_raised, collect_pending_approvals
from agent_runtime.running_work.running import approval_presence
from agent_runtime.serve import release_all
from tests.agent_runtime.test_agent_list_pushes_waits_and_approvals import _manual_approvals
from tests.agent_runtime.test_chat_list_moves_push import _Watcher
from tests.agent_runtime.placed_agent import OWNER, OTHER, chat_head  # noqa: F401  (fixtures)
from tests.agent_runtime.test_instance_history import create
from tests.agent_runtime.test_operator_session_inspection import inspect, target
from tests.agent_runtime.placed_agent import placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.waiting import wait_until


@pytest.fixture(autouse=True)
def roots(monkeypatch):
    monkeypatch.setattr(approval_presence, "_roots", {})


def _install(chat, **changes):
    return {"scope": "install", "install_id": chat["install_id"], "client_scope": OWNER, **changes}


def _guard(root):
    from approval.gate import check_all_command_guards

    with session_approval_scope(root):
        # The policy check waits for the operator. No command is executed.
        return check_all_command_guards("git reset --hard", "local")


def test_one_install_read_finds_two_chats_without_reading_a_strangers_cards(placed_agent, monkeypatch):
    from approval import gate

    _manual_approvals()
    chat = target(placed_agent["persona_instance_id"])
    first = chat["session_id"]
    second = create(placed_agent, "second")
    private = create(placed_agent, "other", OTHER)
    untagged = create(placed_agent, "native", None)
    sessions = (first, second, private, untagged)
    reader, other = _Watcher("home-reader", OWNER), _Watcher("home-other", OTHER)
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = [pool.submit(_guard, root) for root in sessions]
        try:
            wait_until(lambda: len(reader.moves()) >= 3 and len(other.moves()) >= 2, what="scoped raises")
            assert sorted(reader.moves()) == sorted((s, "approvals_changed") for s in (first, second, untagged))
            assert sorted(other.moves()) == sorted((s, "approvals_changed") for s in (private, untagged))
            real = gate.list_gateway_approvals
            queried = []

            def collect(root):
                queried.append(root)
                return real(root)

            monkeypatch.setattr(gate, "list_gateway_approvals", collect)
            page = inspect("approvals", _install(chat))["result"]
            assert sorted(queried) == sorted([first, second, untagged])
            assert set(page) == {"install_id", "scope", "read_revision", "approvals"}
            assert page["install_id"] == chat["install_id"] and page["scope"] == "install"
            assert private not in str(page) and OTHER not in str(page)
            assert len(page["approvals"]) == 3
            by_root = {row["session_id"]: row for row in page["approvals"]}
            direct = inspect("approvals", chat)["result"]["approvals"][0]
            address = {key: chat[key] for key in ("persona_id", "persona_instance_id", "workspace_id", "session_id")}
            assert by_root[first] == {**address, **direct}
            assert set(by_root) == {first, second, untagged}
            assert all("client_scope" not in row for row in by_root.values())

            response = {**chat, "approval_id": direct["id"], "choice": "deny"}
            assert "error" in inspect("approval.respond", {**response, "client_scope": OTHER})
            assert inspect("approval.respond", response)["result"]["accepted"]
            assert tasks[0].result(timeout=10)["approved"] is False
            assert inspect("approval.respond", response)["error"]["data"]["reason"] == "approval_expired"
            wait_until(lambda: reader.moves().count((first, "approvals_changed")) == 2, what="settlement")
            assert all(root != first for root, _ in other.moves())
            fresh = inspect("approvals", _install(chat))["result"]
            assert fresh["read_revision"] > page["read_revision"]
            assert {row["session_id"] for row in fresh["approvals"]} == {second, untagged}

            def broken(root):
                if root == second:
                    raise OSError("offline")
                return real(root)

            monkeypatch.setattr(gate, "list_gateway_approvals", broken)
            assert inspect("approvals", _install(chat))["error"]["data"]["reason"] == "approval_inventory_unavailable"
            assert {r["session_id"] for r in inspect("approvals", _install(chat, client_scope=OTHER))[
                "result"]["approvals"]} == {private, untagged}
        finally:
            for root in sessions:
                gate.unregister_gateway_notify(root)
            release_all("home-reader")
            release_all("home-other")


def test_install_scope_cannot_mix_with_a_target_or_expand_missing_authority(placed_agent):
    chat = target(placed_agent["persona_instance_id"])
    request = _install(chat)
    for invalid in ({**chat, "scope": "install"}, {"scope": "install", "install_id": chat["install_id"]},
                    {**request, "scope": "all"}, {**request, "client_scope": ""}):
        assert "error" in inspect("approvals", invalid)
    assert inspect("approvals", {**request, "install_id": "elsewhere"})["error"]["data"]["reason"] == "installation_changed"
    approval_raised("room-task-unresolved", {})
    assert inspect("approvals", request)["result"]["approvals"] == []


def test_a_concurrent_raise_survives_pruning_the_previous_empty_generation(isolate_agent_runtime_root):
    root = "pending-race"
    approval_raised(root, {})
    entered, resume = Event(), Event()

    def empty(session):
        assert session == root
        entered.set()
        assert resume.wait(10)
        return []

    with ThreadPoolExecutor(max_workers=1) as pool:
        read = pool.submit(collect_pending_approvals, empty)
        try:
            assert entered.wait(10)
            approval_raised(root, {})
        finally:
            resume.set()
        assert read.result() == []
    assert collect_pending_approvals(lambda _: [{"id": "new"}]) == [{"session_id": root, "id": "new"}]
    assert collect_pending_approvals(lambda _: []) == []
    assert collect_pending_approvals(lambda _: pytest.fail("proven empty root retained")) == []


def test_rebinding_a_phone_suppresses_both_old_subscriptions_and_a_late_read(placed_agent, monkeypatch):
    from dataclasses import replace

    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.serve_methods.serve_rpc import caller_scope
    from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller
    from tests.agent_runtime.asked_lanes import all_told
    from tests.agent_runtime.test_subscription_account_filter import _Connection

    chat = target(placed_agent["persona_instance_id"])
    root = chat["session_id"]
    bound = OWNER
    monkeypatch.setattr(caller_scope, "device_identity", lambda _: ("phone", bound))
    phone = _Connection("g9-phone", RpcCaller(kind=CALLER_DEVICE, device_id="g9-phone", device_tier="console"))
    method = "runtime.operator.conversation.approvals"
    try:
        assert "result" in phone.call("runtime.lists.subscribe", {})
        assert "result" in phone.call(method + ".subscribe", chat)
        approval_raised(root, {})
        all_told()
        assert {f["method"] for f in phone.frames if f["params"].get("change") != "created"} == {
            "runtime.lists.changed", method + ".changed"}
        phone.frames.clear()
        queued = []
        context = replace(phone.context, spawn_reply=lambda work: queued.append(work) or True)
        params = {"scope": "install", "install_id": chat["install_id"]}
        serve_rpc.handle_request({"jsonrpc": "2.0", "id": 22, "method": method, "params": params}, context)
        bound = OTHER
        approval_raised(root, {})
        all_told()
        assert not [f for f in phone.frames if f["params"].get("change") != "created"]
        assert queued[0]()["error"]["data"]["reason"] == "conversation_owner_changed"
        assert phone.call(method, _install(chat))["error"]["data"]["reason"] == "device_account_mismatch"
        release_all("g9-phone")
        assert "result" in phone.call("runtime.lists.subscribe", {})
        assert phone.call(method, params)["result"]["approvals"] == []
        bound = None
        assert phone.call(method, params)["error"]["data"]["reason"] == "device_account_unbound"
    finally:
        release_all("g9-phone")


def test_timeout_pushes_a_second_notice_and_removes_the_card(placed_agent):
    import json

    from hermes_constants import get_hermes_home

    chat = target(placed_agent["persona_instance_id"])
    root = chat["session_id"]
    (get_hermes_home() / "config.yaml").write_text(
        json.dumps({"approvals": {"mode": "manual", "timeout": 0}}), encoding="utf-8")
    reader = _Watcher("expired-reader", OWNER)
    try:
        assert _guard(root)["outcome"] == "timeout"
        assert reader.moves() == [(root, "approvals_changed")] * 2
        assert inspect("approvals", _install(chat))["result"]["approvals"] == []
    finally:
        release_all("expired-reader")
