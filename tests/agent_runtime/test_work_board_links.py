"""Work references remain on the serving installation across independent requests."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from agent_runtime.chats import ChatPrincipal, chat_principal_scope
from agent_runtime.work import Reason, WorkRefused
from tests.agent_runtime.test_work_service import work, call


def test_link_replay_and_account_boundary(work, monkeypatch):
    from agent_runtime.work.boards import links

    where = {"workspace_id": work.ws}
    view = call(work, "board_links", **where)
    assert view["limit"] == 8 and not view["linked"]
    board = view["available"][0]["board"]
    args = {**where, "request_id": "one", "revision": view["revision"], "board": board}
    first = call(work, "link_board", **args)
    assert first == call(work, "link_board", **args)
    assert first["changed"] and first["linked"][0]["board"] == board
    with pytest.raises(WorkRefused) as conflict:
        call(work, "unlink_board", **args)
    assert conflict.value.reason == Reason.CONFLICT
    assert not call(work, "board_links", **where, client_scope="b" * 64)["linked"]
    with chat_principal_scope(ChatPrincipal(client_scope="b" * 64)), pytest.raises(WorkRefused) as denied:
        call(work, "board_links", **where)
    assert denied.value.reason == Reason.DENIED
    with chat_principal_scope(ChatPrincipal(client_scope="a" * 64, computer_grant_current=lambda: False)):
        with pytest.raises(WorkRefused) as revoked:
            call(work, "board_links", **where)
        assert revoked.value.reason == Reason.DENIED
    monkeypatch.setattr(links, "binding", lambda _: "different repository")
    rebound = call(work, "board_links", **where)["linked"][0]
    assert not rebound["available_here"] and rebound["owner_label"] is None
    monkeypatch.setattr(links, "inventory", lambda *_: {})
    missing = call(work, "board_links", **where)
    assert missing["linked"][0]["unlink"]["offered"]
    unlink = dict(args, request_id="two", revision=missing["revision"])
    assert not call(work, "unlink_board", **unlink)["linked"]
    assert call(work, "unlink_board", **unlink)["changed"]


def test_eighth_link_serializes_two_writers(work, monkeypatch):
    """MUTATION: skip the limit check. A ninth fresh request then succeeds."""
    from agent_runtime.work.boards import links

    catalog = {(work.scope["install_id"], work.scope["owner"], str(i)): (str(i), "Desk") for i in range(9)}
    monkeypatch.setattr(links, "inventory", lambda *_: catalog)
    view = call(work, "board_links", workspace_id=work.ws)

    def submit(item, revision):
        return call(work, "link_board", workspace_id=work.ws, board=item["board"],
                    request_id=item["board"]["slot"], revision=revision)

    for _ in range(7):
        view = submit(view["available"][0], view["revision"])
    barrier = Barrier(2)

    def race(item):
        barrier.wait(timeout=10)
        try:
            return submit(item, view["revision"])["changed"]
        except WorkRefused as refusal:
            return refusal.reason

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(race, view["available"])) == {True, Reason.LINKS_CHANGED}
    final = call(work, "board_links", workspace_id=work.ws)
    assert len(final["linked"]) == 8
    with pytest.raises(WorkRefused) as limit:
        submit(final["available"][0], final["revision"])
    assert limit.value.reason == Reason.BOARD_LINK_LIMIT


def test_paired_session_reads_the_same_authority_and_cannot_change_accounts(work, bound_device_scope):
    from agent_runtime.serve_methods import DEFERRED, RpcContext, handle_request
    from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller, TIER_CONSOLE, TRANSPORT_GATEWAY

    where = dict(workspace_id=work.ws, client_scope=bound_device_scope)
    state = call(work, "board_links", **where)
    board = state["available"][0]["board"]
    call(work, "link_board", request_id="linked", board=board, revision=state["revision"], **where)
    jobs = []
    caller = RpcCaller(kind=CALLER_DEVICE, connection_key="phone", transport=TRANSPORT_GATEWAY,
                       device_id="phone", device_tier=TIER_CONSOLE)
    context = RpcContext(caller=caller, spawn_reply=lambda job: jobs.append(job) or True)
    params = {**work.scope, "workspace_id": work.ws}
    params.pop("client_scope")
    request = {"jsonrpc": "2.0", "id": "read", "method": "runtime.work.board_links", "params": params}
    assert handle_request(request, context) is DEFERRED
    assert jobs.pop()()["result"]["linked"][0]["board"] == board
    request["params"]["client_scope"] = "f" * 64
    assert handle_request(request, context)["error"]["data"]["reason"] == "device_account_mismatch"
    assert not jobs
