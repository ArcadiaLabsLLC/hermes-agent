"""A paired device is served while its account is signed in to Eternia on this computer, and again once it is back;
this computer's own window is served all along. Over a real serve and real paired lines."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_runtime.agents.identity import account_name
from agent_runtime.devices.serve_gateway_auth import mint_pairing_code
from agent_runtime.serve.socket.serve_socket.vocabulary import AUTH_FAILURE_REJECT_REASONS
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope, registry
from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller
from tests.agent_runtime.test_device_chat_link import _ask, _until, dialed  # noqa: F401 - fixture
from tests.agent_runtime.test_device_hello_account import _pair_hello
from tests.agent_runtime.test_device_removal import ACCOUNT, _closed_by_the_serve, _pair, _pair_computer
from tests.agent_runtime.test_lists_changed_push import _in_serve
from tests.agent_runtime.test_serve_gateway_lane import (  # noqa: F401 - fixture
    _rpc, _store_root, device_client, gateway_on, running_serve)
from tests.agent_runtime.test_serve_gateway_peer_lane import peer_client
from tests.agent_runtime.test_serve_socket_lane import client

pytestmark = pytest.mark.timeout(30)
HERE, GONE = '{"display_name": "Tony"}', '{"signed_in": false}'


@pytest.fixture
def says(monkeypatch, tmp_path):
    """What Eternia says of the account whose folder this is."""

    file = tmp_path / "account_profile.json"
    monkeypatch.setattr(account_name, "account_profile_path", lambda env=None: file)

    def write(text: str) -> None:
        # As Eternia writes it: a new file in the old one's place.
        (new := tmp_path / "new").write_text(text, encoding="utf-8")
        new.replace(file)

    write(HERE)
    return write


def _told_nothing_more(line) -> bool:
    line.set_timeout(5.0)
    try:
        return line.read_frame() is None
    except TimeoutError:
        return False
    except OSError:
        return True


def _asks_in_vain(line, frame) -> bool:
    line.send(frame)
    return _told_nothing_more(line)


def test_a_paired_lines_call_is_answered_while_the_account_is_signed_in(gateway_on, says):  # noqa: F811
    phone, far = _pair(), _pair_computer()
    with running_serve() as serve, client(serve, name="console") as (console, _), \
            device_client(serve, phone) as (device, _h), peer_client(serve, far) as (computer, _h2), \
            device_client(serve, phone) as (pings, _h3):
        assert "result" in _rpc(device, "runtime.workspace.list") and "result" in _rpc(computer, "peer.ping")
        says(GONE)
        for line, frame in ((device, {"method": "runtime.workspace.list"}), (computer, {"method": "peer.ping"})):
            assert _asks_in_vain(line, {"jsonrpc": "2.0", "id": "after", "params": {}, **frame})
        assert _asks_in_vain(pings, {"op": "ping"})
        assert "result" in _rpc(console, "runtime.workspace.list")


def test_a_paired_line_hears_a_notice_while_the_account_is_signed_in(gateway_on, says, monkeypatch):  # noqa: F811
    from agent_runtime.store import WorkspaceStore

    space = WorkspaceStore().create(name="Team")
    with running_serve() as serve, client(serve, name="console") as (console, _), \
            device_client(serve, _pair()) as (device, _h):
        for line in (device, console):
            assert "result" in _rpc(line, "runtime.lists.subscribe")
        says(GONE)
        _in_serve(console, monkeypatch, "w", lambda: WorkspaceStore().rename(space.id, "Renamed"))
        console.set_timeout(10.0)
        assert console.read_frame()["method"] == "runtime.lists.changed"
        assert _told_nothing_more(device)


def test_a_paired_device_comes_in_while_the_account_is_signed_in(gateway_on, says):  # noqa: F811
    phone, far = _pair(), _pair_computer()
    code = mint_pairing_code(_store_root(), name="new phone", client_scope=ACCOUNT)
    with running_serve() as serve:
        says(GONE)
        assert "account_signed_out" not in AUTH_FAILURE_REJECT_REASONS  # trying again by itself shuts nobody out
        for connect, row in ((device_client, phone), (peer_client, far)):
            with connect(serve, row) as (_line, hello):
                assert (hello["event"], hello.get("reason")) == ("hello_rejected", "account_signed_out")
        assert _pair_hello(serve, code.code)["event"] == "hello_rejected"
        says(HERE)
        for connect, row, method in ((device_client, phone, "runtime.workspace.list"), (peer_client, far, "peer.ping")):
            with connect(serve, row) as (line, hello):
                assert hello["event"] == "hello_ok" and "result" in _rpc(line, method)
        assert _pair_hello(serve, code.code)["event"] == "hello_ok"  # the code was not used up meanwhile


def test_a_chat_link_ends_with_the_sign_in(gateway_on, says, dialed):  # noqa: F811
    with running_serve() as serve, device_client(serve, _pair()) as (line, _hello):
        _ask(line)
        assert _until(line, "gw")
        owner = dialed.get(timeout=10)
        says(GONE)
        owner.say({"jsonrpc": "2.0", "method": "event", "params": {"type": "message.delta", "session_id": "x"}})
        assert _until(line, "gw_end") == {"gw_end": "account_signed_out"}
        assert _closed_by_the_serve(line)


@pytest.fixture
def asked(monkeypatch):
    """``asked(handler)``: a paired phone's call that *handler* answers; ``asked.closed``: why its line closed."""

    monkeypatch.setattr(caller_scope, "device_identity", lambda _id: ("phone", ACCOUNT))

    def ask(handler):
        monkeypatch.setitem(registry._METHODS, "runtime.workspace.list", handler)
        return serve_rpc.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "runtime.workspace.list", "params": {}},
            RpcContext(connection_key="p", transport="socket", emit=ask.told.append, disconnect=ask.closed.append,
                       caller=RpcCaller(kind=CALLER_DEVICE, device_id="p", device_tier="console")))

    ask.closed, ask.told = [], []
    return ask


MINE = {"jsonrpc": "2.0", "id": 1, "result": {"names": ["mine"]}}


def _refused(frame) -> bool:
    return frame.get("error", {}).get("data", {}).get("reason") == "account_signed_out"


def test_an_answer_under_way_is_not_given_after_the_sign_out(says, asked):
    from agent_runtime.serve_methods.serve_rpc.protocol import deferred_reply

    def answer():
        says(GONE)
        return MINE

    later = []
    asked(lambda rid, *_: later.append(deferred_reply(rid, "runtime.workspace.list", answer)) or MINE)
    assert _refused(later[0]()) and asked.closed == ["account_signed_out"]
    says(HERE)
    assert _refused(asked(lambda *_: answer()))


def test_nothing_is_begun_or_told_after_the_sign_out(says, asked):
    begun, watch = [], []
    asked(lambda _rid, _params, context: watch.append(context.emit) or MINE)
    watch[0]({"method": "a notice"})
    says(GONE)
    watch[0]({"method": "a later one"})  # of a feed that asks no right of its own
    assert asked.told == [{"method": "a notice"}] and asked.closed == ["account_signed_out"]
    assert _refused(asked(lambda *_: begun.append(1) or MINE)) and begun == []


def test_only_a_file_that_says_so_signs_the_devices_out(monkeypatch, tmp_path):
    ours, theirs = "acct-0123456789abcdef", "acct-fedcba9876543210"
    env = {"HERMES_DEPENDENCY_ROOT": str(tmp_path / "hermes"), "HERMES_NAMESPACES_DIR": str(tmp_path / "ns"),
           "HERMES_NAMESPACE": ours}
    file, other = (tmp_path / "ns" / name / "account_profile.json" for name in (ours, theirs))
    for one in (file, other):
        one.parent.mkdir(parents=True)

    def out():
        return account_name.account_said_to_be_out(env)

    assert not out()  # no file
    for text in ("{", "", "[]", '{"signed_in": "false"}', '{"signed_in": null}', HERE):
        file.write_text(text, encoding="utf-8")
        assert not out(), text
    file.write_text(GONE, encoding="utf-8")
    other.write_text(HERE, encoding="utf-8")  # another account is in now: that lets nobody of this one in
    assert out()

    # Read once for each change; what it said last holds while it is there and cannot be read.
    read, reads, busy = Path.read_text, [], False

    def counted(self, *args, **kwargs):
        reads.append(self)
        if busy:
            raise PermissionError(13, "in use")
        return read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counted)
    assert [out() for _ in range(5)] == [True] * 5 and reads == []
    busy = True
    file.write_text(json.dumps({"signed_in": True, "display_name": "Tony"}), encoding="utf-8")
    assert out()
    busy = False
    assert not out()
    busy = True
    file.write_text(GONE, encoding="utf-8")
    assert not out()
    busy = False
    assert out()
    file.unlink()
    assert not out()
