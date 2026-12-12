"""A connection paired to one account hears no list or Lens notice naming another account's chat or monitor.

Row RT-PKG-A-SUBSCRIBED-CONNECTION-HEARS-ONLY-OF-WHAT-ITS-ACCOUNT-MAY-READ. Subscribed through the RPC
(``runtime.lists.subscribe``, ``runtime.lens.subscribe``) as a paired device bound to account A, one bound
to account B and the unscoped operator; the writes are the stores' own. The one owner rule decides who
hears: A and the operator hear A's chat and monitor, B hears neither, and everyone hears an untagged chat.
"""

from __future__ import annotations

import pytest

from agent_runtime import serve_rpc
from agent_runtime.serve_rpc import channel
from agent_runtime.serve_rpc.protocol import RpcContext
from agent_runtime.serve_workspace_subscriptions import LENS_CHANGED_METHOD, LISTS_CHANGED_METHOD
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests.agent_runtime.test_stream_heartbeat_lens_revision import _manifest

ACCOUNT_A, ACCOUNT_B = "a" * 64, "b" * 64


class _Connection:
    def __init__(self, key: str, caller: RpcCaller) -> None:
        self.frames: list[dict] = []
        self.context = RpcContext(connection_key=key, transport="socket", emit=self.frames.append, caller=caller)

    def call(self, method: str, params: dict) -> dict:
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                        self.context)

    def heard(self, method: str) -> list[dict]:
        return [frame["params"] for frame in self.frames if frame["method"] == method]


@pytest.fixture
def connections(monkeypatch, isolate_agent_runtime_root):
    bound = {"dev_a": ACCOUNT_A, "dev_b": ACCOUNT_B}
    monkeypatch.setattr(channel, "_device_identity", lambda device_id: ("phone", bound[device_id]))

    def device(device_id: str) -> _Connection:
        return _Connection(device_id, RpcCaller(kind=CALLER_DEVICE, device_id=device_id, device_tier="console"))

    made = {"a": device("dev_a"), "b": device("dev_b"),
            "operator": _Connection("op", RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="op",
                                                    transport="socket"))}
    yield made
    from agent_runtime.serve_workspace_subscriptions import release_all

    for connection in made.values():
        release_all(connection.context.connection_key)


def _subscribe_all(connections: dict, method: str) -> None:
    for connection in connections.values():
        assert connection.call(method, {})["result"]["subscribed"] is True


def test_a_device_hears_no_notice_of_another_accounts_chat_or_monitor(connections, tmp_path):
    """KILLING MUTATIONS (each seen red): ``serve_workspace_subscriptions._account_accepts``'s filter answering
    True -> account B's device hears account A's chat id; ``publish_lens_notice`` publishing with no owner
    facts -> it hears A's monitor id."""

    from agent_runtime.agents import persona_chat_session_id_for
    from agent_runtime.lens.store import LensStore
    from agent_runtime.lens.store import MonitorState
    from agent_runtime.persona_chat_durability import ensure_persona_chat_session
    from hermes_state import SessionDB

    assert connections["a"].call("runtime.lens.create", {"manifest": _manifest()}).get("result")
    assert connections["a"].call("runtime.lens.seal", {"monitor_id": "status"}).get("result")
    _subscribe_all(connections, "runtime.lists.subscribe")
    _subscribe_all(connections, "runtime.lens.subscribe")

    db = SessionDB(tmp_path / "state.db")
    owned = persona_chat_session_id_for("personainst_dev_1")
    untagged = persona_chat_session_id_for("personainst_dev_2")
    assert ensure_persona_chat_session(session_db=db, session_id=owned, persona_id="dev", required=True,
                                       client_scope=ACCOUNT_A)
    assert ensure_persona_chat_session(session_db=db, session_id=untagged, persona_id="dev", required=True)
    LensStore().set_state("status", MonitorState.PAUSED)

    def chats(who: str) -> list[str]:
        return [notice["session_id"] for notice in connections[who].heard(LISTS_CHANGED_METHOD)
                if notice["kind"] == "chats"]

    def monitors(who: str) -> list[str | None]:
        return [notice["monitor_id"] for notice in connections[who].heard(LENS_CHANGED_METHOD)]

    assert chats("a") == [owned, untagged]
    assert chats("operator") == [owned, untagged]
    assert chats("b") == [untagged]
    assert monitors("a") == ["status"]
    assert monitors("operator") == ["status"]
    assert monitors("b") == []
