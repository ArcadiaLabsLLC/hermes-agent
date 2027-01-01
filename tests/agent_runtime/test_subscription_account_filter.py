"""A connection paired to one account hears no list or Lens notice naming another account's chat or monitor.

Row RT-PKG-A-SUBSCRIBED-CONNECTION-HEARS-ONLY-OF-WHAT-ITS-ACCOUNT-MAY-READ. Subscribed through the RPC
(``runtime.lists.subscribe``, ``runtime.lens.subscribe``) as a paired device bound to account A, one bound
to account B and the unscoped operator; the writes are the stores' own. The one owner rule decides who
hears: A and the operator hear A's chat and monitor, B hears neither, and everyone hears an untagged chat.
"""

from __future__ import annotations

import threading

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.serve_methods import RpcContext
from agent_runtime.serve import LENS_CHANGED_METHOD, LISTS_CHANGED_METHOD
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests.agent_runtime.test_lens_changed_push import _manifest

ACCOUNT_A, ACCOUNT_B = "a" * 64, "b" * 64


class _Connection:
    def __init__(self, key: str, caller: RpcCaller) -> None:
        self.frames: list[dict] = []
        self.changed = threading.Condition()
        self.context = RpcContext(connection_key=key, transport="socket", emit=self._emit, caller=caller)

    def _emit(self, frame):
        with self.changed:
            self.frames.append(frame)
            self.changed.notify_all()

    def wait_for_chat(self, session_id: str) -> None:
        # List moves are read asynchronously by the event-log follower.
        with self.changed:
            assert self.changed.wait_for(
                lambda: any(item.get("session_id") == session_id for item in self.heard(LISTS_CHANGED_METHOD)),
                timeout=5,
            ), self.frames

    def call(self, method: str, params: dict) -> dict:
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                        self.context)

    def heard(self, method: str) -> list[dict]:
        return [frame["params"] for frame in self.frames if frame["method"] == method]


@pytest.fixture
def connections(monkeypatch, isolate_agent_runtime_root):
    from tests.agent_runtime.test_chat_list_moves_push import _quiet_follower

    _quiet_follower()
    bound = {"dev_a": ACCOUNT_A, "dev_b": ACCOUNT_B}
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", bound[device_id]))

    def device(device_id: str) -> _Connection:
        return _Connection(device_id, RpcCaller(kind=CALLER_DEVICE, device_id=device_id, device_tier="console"))

    made = {"a": device("dev_a"), "b": device("dev_b"),
            "operator": _Connection("op", RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="op",
                                                    transport="socket"))}
    yield made
    from agent_runtime.serve import release_all

    for connection in made.values():
        release_all(connection.context.connection_key)


def _subscribe_all(connections: dict, method: str) -> None:
    for connection in connections.values():
        assert connection.call(method, {})["result"]["subscribed"] is True


def test_a_device_hears_no_notice_of_another_accounts_chat_or_monitor(connections):
    """KILLING MUTATIONS (each seen red): ``serve_workspace_subscriptions._account_accepts``'s filter answering
    True -> account B's device hears account A's chat id; ``publish_lens_change`` publishing with no owner
    facts -> it hears A's monitor id."""

    from agent_runtime.vocabulary import persona_chat_session_id_for
    from agent_runtime.lens.store import LensStore
    from agent_runtime.lens.store_values import MonitorState
    from agent_runtime.chat_binding import durable_chat_root

    assert connections["a"].call("runtime.lens.create", {"manifest": _manifest()}).get("result")
    assert connections["a"].call("runtime.lens.seal", {"monitor_id": "status"}).get("result")
    _subscribe_all(connections, "runtime.lists.subscribe")
    _subscribe_all(connections, "runtime.lens.subscribe")

    owned = durable_chat_root(persona_chat_session_id_for("personainst_dev_1"), persona_id="dev", client_scope=ACCOUNT_A)
    untagged = durable_chat_root(persona_chat_session_id_for("personainst_dev_2"), persona_id="dev")
    other = durable_chat_root(persona_chat_session_id_for("personainst_dev_3"), persona_id="dev", client_scope=ACCOUNT_B)
    last = durable_chat_root(persona_chat_session_id_for("personainst_dev_4"), persona_id="dev", client_scope=ACCOUNT_A)
    LensStore().set_state("status", MonitorState.PAUSED)

    def chats(who: str) -> list[str]:
        return [notice["session_id"] for notice in connections[who].heard(LISTS_CHANGED_METHOD)
                if notice["kind"] == "chats"]

    def monitors(who: str) -> list[str | None]:
        return [notice["monitor_id"] for notice in connections[who].heard(LENS_CHANGED_METHOD)]

    # Each waits for a chat made after ``untagged``, which records no account and whose agent is not on file:
    # only this computer hears of it.
    connections["operator"].wait_for_chat(last)
    connections["a"].wait_for_chat(last)
    connections["b"].wait_for_chat(other)
    assert chats("a") == [owned, last]
    assert chats("operator") == [owned, untagged, other, last]
    assert chats("b") == [other]
    assert monitors("a") == ["status"]
    assert monitors("operator") == ["status"]
    assert monitors("b") == []


def test_a_chat_already_an_accounts_is_never_bound_for_another(isolate_agent_runtime_root):
    """The id of a new agent's first chat may be held already. MUTATION: drop both ``require_session_owner`` calls in
    ``ensure_persona_chat_session`` -> it is answered as the new agent's, red."""

    from agent_runtime.chats import ConversationOwnerError, open_chat
    from agent_runtime.chat_binding import PersonaChatPersistenceError, durable_chat_root
    from agent_runtime.vocabulary import persona_chat_session_id_for

    chat_id = persona_chat_session_id_for("personainst_dev_1")
    assert durable_chat_root(chat_id, persona_id="dev", client_scope=ACCOUNT_A) == chat_id
    with pytest.raises(PersonaChatPersistenceError) as refused:
        durable_chat_root(chat_id, persona_id="dev", client_scope=ACCOUNT_B)
    assert isinstance(refused.value.__cause__, ConversationOwnerError)
    with open_chat(chat_id) as (chat, _db):
        assert chat.require_owner(ACCOUNT_A) == ACCOUNT_A
