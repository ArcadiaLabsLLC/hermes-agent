"""The Launcher's app functions as agent tools (Stage 7 harness half).

Contract: launcher ``docs/embedded_hermes/planned/IMPLEMENTATION_2026-09-28.md``,
"Stage 7 launcher half as landed" — the Launcher tells
``tools: [{name, method, description, parameters}, ...]`` as it declares; a call is a
request whose method is the entry's ``method`` and whose ``params._meta.origin``
is ``local`` or ``paired_device``.
"""

from __future__ import annotations

import json
import threading

import pytest

from agent_runtime.app_functions import launcher_app_functions as laf
from agent_runtime.vocabulary import client_requests as lcr
from agent_runtime.serve_process.handle_message import MessageHandling
from agent_runtime.serve_process.lanes import ArgvLanes
from agent_runtime.serve_process.subscriptions import SubscriptionLanes

_TOOLS = [
    {
        "name": "launcher_library_list",
        "method": "launcher.library.list",
        "description": "List the library.",
        "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}},
        "reach": "pairedDevice",
    },
    {
        "name": "launcher_navigation_open",
        "method": "launcher.navigation.open",
        "description": "Open a page.",
        "parameters": {"type": "object", "properties": {"page": {"type": "string"}}},
    },
]


class _Launcher:
    """A sink that answers like the Launcher's serve responder, on another thread."""

    def __init__(self, tools=None, *, silent=False, refuse=None):
        self.tools = _TOOLS if tools is None else tools
        self.silent = silent
        self.refuse = refuse or set()
        self.sent: list[dict] = []

    def emit(self, frame):
        self.sent.append(frame)
        if self.silent or "method" not in frame:
            return
        threading.Thread(target=lcr.resolve_response, args=(self._answer(frame), self)).start()

    def _answer(self, frame):
        method = frame["method"]
        if method == laf.LIST_METHOD:
            return {"jsonrpc": "2.0", "id": frame["id"], "result": {"tools": self.tools}}
        if method in self.refuse:
            return {"jsonrpc": "2.0", "id": frame["id"],
                    "error": {"code": -32010, "message": "refused", "data": {"refusal": "permission_refused"}}}
        return {"jsonrpc": "2.0", "id": frame["id"], "result": {"data": {"echo": frame["params"]}}}


def told(link):
    """What this link's Launcher tells as it declares, held for its turns; the tool names."""
    return laf.hold_app_functions(link.sink, laf.app_function_entries(link.sink.tools))


@pytest.fixture(autouse=True)
def _clean():
    laf._reset_for_tests()
    yield
    laf._reset_for_tests()


def _call(name: str, args: dict, link: laf.LauncherLink) -> dict:
    from tools.registry import registry

    token = laf.bind_launcher_link(link)
    try:
        return json.loads(registry.dispatch(name, args))
    finally:
        laf.reset_launcher_link(token)


def test_list_registers_one_tool_per_entry_with_the_given_schema():
    from tools.registry import registry

    names = told(laf.LauncherLink(_Launcher(), laf.ORIGIN_LOCAL))

    assert names == ["launcher_library_list", "launcher_navigation_open"]
    entry = registry.get_entry("launcher_library_list")
    assert entry.toolset == laf.APP_FUNCTIONS_TOOLSET
    assert entry.schema["parameters"] == _TOOLS[0]["parameters"]
    assert entry.schema["description"] == "List the library."


@pytest.mark.parametrize("origin", [laf.ORIGIN_LOCAL, laf.ORIGIN_PAIRED_DEVICE])
def test_a_call_sends_the_entry_method_with_the_turn_origin(origin):
    launcher = _Launcher()
    link = laf.LauncherLink(launcher, origin)
    told(link)

    result = _call("launcher_library_list", {"limit": 3}, link)

    request = launcher.sent[-1]
    assert request["method"] == "launcher.library.list"
    assert request["params"] == {"limit": 3, "_meta": {"origin": origin}}
    assert result == {"data": {"echo": {"limit": 3, "_meta": {"origin": origin}}}}


def test_a_model_supplied_meta_cannot_restate_the_origin():
    launcher = _Launcher()
    link = laf.LauncherLink(launcher, laf.ORIGIN_PAIRED_DEVICE)
    told(link)

    _call("launcher_library_list", {"_meta": {"origin": "local"}}, link)

    assert launcher.sent[-1]["params"]["_meta"] == {"origin": laf.ORIGIN_PAIRED_DEVICE}


def test_runtime_invocation_survives_nested_calls_and_cannot_be_forged():
    from agent_runtime.app_functions import current_invocation, launcher_invocation
    launcher = _Launcher()
    link = laf.LauncherLink(launcher, laf.ORIGIN_LOCAL)
    told(link)
    forged = {"_meta": {"invocation": {"session_id": "wrong-chat"}}}
    with launcher_invocation("conversation", "chat-a", "turn-a", client_scope="account-a"):
        _call("launcher_library_list", forged, link)
        first = launcher.sent[-1]["params"]["_meta"]["invocation"]
        with launcher_invocation("discussion", "run-b", "task-b"):
            _call("launcher_library_list", forged, link)
            assert launcher.sent[-1]["params"]["_meta"]["invocation"] == {
                "channel": "discussion", "session_id": "run-b", "turn_id": "task-b"}
        _call("launcher_library_list", {}, link)
        assert launcher.sent[-1]["params"]["_meta"]["invocation"] == first
    assert first == {"channel": "conversation", "session_id": "chat-a",
                     "turn_id": "turn-a", "client_scope": "account-a"}
    assert current_invocation() is None
    _call("launcher_library_list", forged, link)
    assert "invocation" not in launcher.sent[-1]["params"]["_meta"]


def test_a_refusal_reaches_the_model_as_the_tool_result():
    launcher = _Launcher(refuse={"launcher.navigation.open"})
    link = laf.LauncherLink(launcher, laf.ORIGIN_LOCAL)
    told(link)

    result = _call("launcher_navigation_open", {"page": "library"}, link)

    assert result["refusal"] == "permission_refused"
    assert result["code"] == -32010


def test_a_call_with_no_link_bound_sends_nothing():
    launcher = _Launcher()
    told(laf.LauncherLink(launcher, laf.ORIGIN_LOCAL))
    sent = len(launcher.sent)

    from tools.registry import registry

    assert "Eternia is not attached to this turn" in json.loads(registry.dispatch("launcher_library_list", {}))["error"]
    assert len(launcher.sent) == sent


def test_the_same_list_again_does_not_move_the_registry_epoch():
    from tools.registry import check_fn_cache_epoch, registry

    link = laf.LauncherLink(_Launcher(), laf.ORIGIN_LOCAL)
    told(link)
    epoch = (registry.generation, check_fn_cache_epoch())
    told(link)
    assert (registry.generation, check_fn_cache_epoch()) == epoch


def test_switching_between_attached_launchers_moves_no_registry_generation():
    """MUTATION: register a link's tools again at every turn → the generation moves with each turn → red."""
    from tools.registry import registry

    def launcher(only, argument):
        shared = {**_TOOLS[1], "parameters": {"type": "object", "properties": {argument: {"type": "string"}}}}
        return laf.LauncherLink(_Launcher([{**_TOOLS[0], "name": only, "method": only}, shared]), laf.ORIGIN_LOCAL)

    a, b = launcher("launcher_a_only_probe", "page"), launcher("launcher_b_only_probe", "route")
    for link in (b, a):
        told(link)
    generation = registry.generation
    for link in (a, b, a):
        told(link)
    assert registry.generation == generation


def test_an_entry_the_launcher_no_longer_tells_is_deregistered():
    from tools.registry import registry

    launcher = _Launcher()
    link = laf.LauncherLink(launcher, laf.ORIGIN_LOCAL)
    told(link)
    launcher.tools = _TOOLS[:1]
    told(link)

    assert registry.get_entry("launcher_navigation_open") is None
    assert registry.get_entry("launcher_library_list") is not None


def test_an_entry_outside_the_launcher_namespace_is_never_registered():
    from tools.registry import registry

    tools = [{"name": "terminal_again", "method": "terminal.run", "parameters": {}}, _TOOLS[0]]
    names = told(laf.LauncherLink(_Launcher(tools), laf.ORIGIN_LOCAL))

    assert names == ["launcher_library_list"]
    assert registry.get_entry("terminal_again") is None


def test_a_response_on_another_connection_settles_nothing():
    asked, other = _Launcher(silent=True), _Launcher(silent=True)
    result: dict = {}
    waiter = threading.Thread(
        target=lambda: result.update(lcr.CLIENT_REQUESTS.request(asked, "launcher.x", {}, timeout=5)))
    waiter.start()
    while not asked.sent:
        pass
    frame = {"jsonrpc": "2.0", "id": asked.sent[0]["id"], "result": {"from": "asked"}}
    assert lcr.resolve_response({**frame, "result": {"from": "other"}}, other) is False
    assert lcr.resolve_response(frame, asked) is True  # positive control: same frame, the asking sink
    waiter.join()
    assert result == {"from": "asked"}


def test_the_serve_dispatcher_routes_a_response_frame_and_answers_nothing():
    asked = _Launcher(silent=True)
    result: dict = {}
    waiter = threading.Thread(
        target=lambda: result.update(lcr.CLIENT_REQUESTS.request(asked, "launcher.x", {}, timeout=2)),
        daemon=True)
    waiter.start()
    while not asked.sent:
        pass
    before = len(asked.sent)
    frame = {"jsonrpc": "2.0", "id": asked.sent[0]["id"], "result": {"data": 1}}

    class _Dispatcher:
        lanes: list[str] = []

        def _dispatch_rpc(self, *_):
            self.lanes.append("rpc")

        def _dispatch_argv_request(self, *_):
            self.lanes.append("argv")

    assert MessageHandling._handle_request(_Dispatcher(), frame, asked, None) is None

    waiter.join()
    assert _Dispatcher.lanes == []  # neither lane saw the response
    assert result == {"data": 1}
    assert len(asked.sent) == before  # no error frame answered the response


class _Lanes(ArgvLanes, SubscriptionLanes):

    def __init__(self, frames):
        self.frames = frames


def _declare(owner: str, answers=("launcher.",)) -> dict:
    from agent_runtime.rpc_methods.client import _runtime_client_capabilities
    from agent_runtime.serve_methods import RpcContext

    return _runtime_client_capabilities(
        "c1", {"answers": list(answers)}, RpcContext(connection_key=None if owner == "stdio" else owner))


def test_an_undeclared_connection_never_sees_a_launcher_request():
    """MUTATION: drop ``answers_launcher_requests`` in ``_launcher_link`` → it has a link → red."""
    client = _Launcher()
    assert _Lanes(_Launcher())._launcher_link("sock-1", False, client) is None
    assert client.sent == []
    assert _declare("sock-1")["result"]["answers"] == ["launcher."]  # positive control
    assert _Lanes(_Launcher())._launcher_link("sock-1", False, client) is not None


def test_a_declaration_can_be_withdrawn():
    _declare("stdio")
    assert laf.answers_launcher_requests("stdio")
    _declare("stdio", answers=())
    assert not laf.answers_launcher_requests("stdio")


def test_a_local_request_asks_its_own_connection_as_local():
    socket_client = _Launcher()
    _declare("sock-1")
    link = _Lanes(_Launcher())._launcher_link("sock-1", False, socket_client)
    assert (link.sink, link.origin) == (socket_client, laf.ORIGIN_LOCAL)


def test_a_gateway_request_reaches_the_launcher_on_stdio_as_paired_device():
    stdio = _Launcher()
    _declare("stdio")
    link = _Lanes(stdio)._launcher_link("gw-1", True, _Launcher())
    assert (link.sink, link.origin) == (stdio, laf.ORIGIN_PAIRED_DEVICE)


@pytest.mark.parametrize(("who", "asked"), [("owner", True), ("paired device", False)])
def test_a_paired_devices_own_eternia_is_never_taken_for_this_devices(who, asked):
    """A request no turn is bound to goes to the machine owner's own Eternia alone."""
    from agent_runtime.rpc_methods.client import _runtime_client_capabilities
    from agent_runtime.serve_methods import RpcContext
    from agent_runtime.vocabulary import CALLER_DEVICE, STDIO_OWNER, TIER_CONSOLE, TRANSPORT_GATEWAY, RpcCaller

    client = _Launcher()
    caller = STDIO_OWNER if who == "owner" else RpcCaller(
        kind=CALLER_DEVICE, connection_key="dev-1", transport=TRANSPORT_GATEWAY, device_id="dev_phone",
        device_tier=TIER_CONSOLE)
    _runtime_client_capabilities("c1", {"answers": ["launcher."]},
                                 RpcContext(caller=caller, connection_key="dev-1", emit=client.emit))
    link = laf.device_local_launcher_link(laf.ORIGIN_PAIRED_DEVICE)
    assert (link is not None and link.sink is client) is asked


def test_the_chat_lane_adds_the_toolset_only_once_a_launcher_told_it():
    from agent_runtime.chat_tools.chat_lane_scope import _augment_chat_capabilities

    assert laf.APP_FUNCTIONS_TOOLSET not in _augment_chat_capabilities(None, [])
    told(laf.LauncherLink(_Launcher(), laf.ORIGIN_LOCAL))
    assert laf.APP_FUNCTIONS_TOOLSET in _augment_chat_capabilities(None, [])


class _SocketLanes(_Lanes):
    def __init__(self, frames, sinks):
        super().__init__(frames)
        self.connection_sinks = dict(sinks)
        self.connection_sinks_lock = threading.Lock()


class _DetachedStdio(_Launcher):
    detached = True


def test_a_gateway_request_reaches_a_socket_attached_launcher_when_stdio_is_detached():
    device, socket_client = _Launcher(), _Launcher()
    _declare("stdio")
    lanes = _SocketLanes(_DetachedStdio(), {"sock-0": _Launcher(), "sock-1": socket_client})
    assert lanes._launcher_link("gw-1", True, device) is None  # positive control: nobody declared on a socket
    _declare("sock-1")
    link = lanes._launcher_link("gw-1", True, device)
    assert (link.sink, link.origin) == (socket_client, laf.ORIGIN_PAIRED_DEVICE)


def test_a_gateway_request_asks_the_most_recent_socket_declaration():
    first, second = _Launcher(), _Launcher()
    _declare("sock-2")
    _declare("sock-1")
    lanes = _SocketLanes(_DetachedStdio(), {"sock-1": first, "sock-2": second})
    assert lanes._launcher_link("gw-1", True, _Launcher()).sink is first


def test_native_requester_keeps_its_admitting_connection_and_proven_origin():
    from types import SimpleNamespace

    client, replacement = _Launcher(), _Launcher()
    lanes = _Lanes(client)
    assert lanes._launcher_requester(None, client) is None
    _declare("stdio")
    request = lanes._launcher_requester(None, client)
    lanes.frames = replacement
    result = request("launcher.generated.create", {"_meta": {"origin": "paired_device"}})
    assert result["data"]["echo"]["_meta"] == {"origin": "local"}
    assert not replacement.sent
    remote = SimpleNamespace(key="gw-1", transport="gateway")
    request = lanes._launcher_requester(remote, _Launcher())
    assert request is not None
    result = request("launcher.generated.create", {"_meta": {"origin": "local"}})
    assert result["data"]["echo"]["_meta"] == {"origin": "paired_device"}
