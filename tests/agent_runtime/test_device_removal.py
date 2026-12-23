"""Removing a device takes its rows and its lines together, at the serve's own door.

Security. Each test names the change that reddens it at the rule itself (``MUTATION:`` comments in
``devices/removal.py``, ``devices/standing.py``'s readers, ``serve_process/removed_lines.py``, the dispatcher's
caller arms and the hello's last step).
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import threading
import time
from functools import partial
from types import SimpleNamespace

import pytest

from agent_runtime.devices import current_device, lookup_device
from agent_runtime.devices.gateway_peers import PeerPairingCode, lookup_peer, mint_peer_code, redeem_peer_code
from agent_runtime.devices.hello_address import hello_fields, install_address
from agent_runtime.devices.serve_gateway_auth import (
    DeviceCredential,
    device_store_path,
    mint_pairing_code,
    read_pairing,
    redeem_pairing_code,
    removed_here_refusal,
    revoke_device,
)
from tests.agent_runtime.peer_calls.test_pair_call import _one_shared_call, pair  # noqa: F401
from tests.agent_runtime.peer_calls._phone_and_computer import _driven, computer, phone  # noqa: F401
from tests.agent_runtime.test_lists_changed_push import _in_serve
from tests.agent_runtime.test_serve_gateway_lane import (  # noqa: F401
    _rpc,
    _store_root,
    device_client,
    gateway_on,
    running_serve,
)
from tests.agent_runtime.test_serve_gateway_peer_lane import FAR_INSTALL, peer_client
from tests.agent_runtime.test_serve_socket_lane import client

pytestmark = pytest.mark.timeout(60)

REMOVE = "runtime.gateway.devices.remove"
ACCOUNT, OTHER = "d" * 64, "e" * 64


def _pair(account_device_id: str | None = "acct_phone", *, root=None, scope: str = ACCOUNT, **kind) -> DeviceCredential:
    """One paired row; ``account_device_id=None`` is the code a person made by hand at the terminal."""

    root = root or _store_root()
    code = mint_pairing_code(root, name="a device", client_scope=scope, for_device_id=account_device_id, **kind)
    credential = redeem_pairing_code(root, code.code, **hello_fields())
    assert isinstance(credential, DeviceCredential), credential
    return credential


def _pair_computer(account_device_id: str | None = "acct_mac", install: str = FAR_INSTALL):
    root = _store_root()
    code = mint_peer_code(root, note="mac", account_device_id=account_device_id)
    assert isinstance(code, PeerPairingCode)
    return redeem_peer_code(root, code.code, peer_install_id=install, machine_id=install_address()["machine_id"])


def _remove(console, **params) -> dict:
    answer = _rpc(console, REMOVE, params)
    assert "result" in answer, answer
    return answer["result"]


def _closed_by_the_serve(line) -> bool:
    line.set_timeout(5.0)
    with contextlib.suppress(OSError):
        while line.read_frame() is not None:
            pass
        return True
    return False


def _took(account_device_id: str, devices: int = 0, peers: int = 0, closed: int = 0) -> dict:
    return {"removed": [{"account_device_id": account_device_id, "devices": devices, "peers": peers,
                         "closed": closed}], "failed": []}


def test_a_removed_devices_line_closes_and_its_token_is_refused(gateway_on):  # noqa: F811
    phone_row, kept, by_hand = _pair(), _pair("acct_tablet"), _pair(None, scope=OTHER)
    with running_serve() as handle, client(handle, name="console") as (console, _):
        with device_client(handle, phone_row) as (line, hello), device_client(handle, kept) as (other, _hello):
            assert hello["event"] == "hello_ok"
            answer = _remove(console, devices=[{"account_device_id": "acct_phone"}])
            assert answer == _took("acct_phone", devices=1, closed=1)
            assert _closed_by_the_serve(line)
            assert "result" in _rpc(other, "runtime.workspace.list"), "another device's line went too"
        with device_client(handle, phone_row) as (_line, again):
            assert again["event"] == "hello_rejected"
        # Safe to ask again, and nobody else's row went: another device's, or one paired by hand.
        assert _remove(console, devices=[{"account_device_id": "acct_phone"}]) == _took("acct_phone")
        assert lookup_device(_store_root(), kept.device_id) and lookup_device(_store_root(), by_hand.device_id)


def test_a_removed_computers_line_closes(gateway_on):  # noqa: F811
    far = _pair_computer()
    with running_serve() as handle, client(handle, name="console") as (console, _):
        with peer_client(handle, far) as (line, hello):
            assert hello["event"] == "hello_ok", hello
            assert _remove(console, devices=[{"account_device_id": "acct_mac"}]) == _took("acct_mac", peers=1, closed=1)
            assert _closed_by_the_serve(line)
        with peer_client(handle, far) as (_line, again):
            assert again["event"] == "hello_rejected"


def test_a_removed_computers_open_call_is_refused(gateway_on, monkeypatch):  # noqa: F811
    """The row is read at each call, so a line nobody closed (a removal in another process) is refused all the same."""

    from agent_runtime.devices.gateway_peers import revoke_peer

    far = _pair_computer()
    with running_serve() as handle, peer_client(handle, far) as (line, _hello):
        assert "result" in _rpc(line, "peer.ping")
        revoke_peer(_store_root(), FAR_INSTALL)
        assert _rpc(line, "peer.ping")["error"]["data"]["reason"] == "peer_install_unknown"


def test_a_notice_waits_for_nobody_unpaired(gateway_on, monkeypatch):  # noqa: F811
    from agent_runtime.store import WorkspaceStore

    phone_row, kept = _pair(), _pair("acct_tablet")
    space = WorkspaceStore().create(name="Team")
    with running_serve() as handle, client(handle, name="console") as (console, _):
        with device_client(handle, phone_row) as (line, _h), device_client(handle, kept) as (other, _h2):
            for one in (line, other):
                assert "result" in _rpc(one, "runtime.lists.subscribe")
            revoke_device(_store_root(), phone_row.device_id)
            _in_serve(console, monkeypatch, "w", lambda: WorkspaceStore().rename(space.id, "Renamed"))
            other.set_timeout(10.0)
            assert other.read_frame()["method"] == "runtime.lists.changed"
            line.set_timeout(1.0)
            with pytest.raises(socket.timeout):
                pytest.fail(f"a notice reached it: {line.read_frame()}")


def test_a_bots_remove_takes_no_screen(gateway_on, monkeypatch):  # noqa: F811
    from agent_runtime.messaging import gateway_channel

    monkeypatch.setattr(gateway_channel, "external_access_on", lambda env=None: True)
    bot, screen = _pair(None, kind="channel", bound_instances=["personainst_x"]), _pair()
    with running_serve() as handle, client(handle, name="console") as (console, _):
        with device_client(handle, bot) as (line, hello):
            assert hello["event"] == "hello_ok", hello
            answer = _remove(console, bot_device_ids=[bot.device_id, screen.device_id])
            assert answer == {
                "removed": [{"bot_device_id": bot.device_id, "devices": 1, "peers": 0, "closed": 1}],
                "failed": [{"bot_device_id": screen.device_id, "reason": "not_a_bot"}]}
            assert _closed_by_the_serve(line)
    assert lookup_device(_store_root(), screen.device_id)


def test_only_a_pairing_made_with_a_code_is_ended_by_its_id(gateway_on):  # noqa: F811
    by_code = _pair(None, scope=OTHER)
    kept = [_pair(), _pair(None, kind="channel", bound_instances=["personainst_x"])]
    with running_serve() as handle, client(handle, name="console") as (console, _):
        with device_client(handle, by_code) as (line, hello):
            assert hello["event"] == "hello_ok", hello
            ids = [by_code.device_id, *(row.device_id for row in kept)]
            assert _remove(console, code_device_ids=ids) == {
                "removed": [{"code_device_id": ids[0], "devices": 1, "peers": 0, "closed": 1}],
                "failed": [{"code_device_id": other, "reason": "not_paired_by_code"} for other in ids[1:]]}
            assert _closed_by_the_serve(line)
        assert _remove(console, code_device_ids=ids[:1])["removed"][0]["devices"] == 0  # safe to ask again
    assert all(lookup_device(_store_root(), row.device_id) for row in kept)
    # Neither the phone refused above nor the machine whose old pairing ended is shut out of the account's own pairing.
    for asker in ({"account_device_id": "acct_phone"}, {"machine_id": install_address()["machine_id"]}):
        assert removed_here_refusal(_store_root(), **asker) is None


def test_only_this_computers_own_console_may_remove(gateway_on):  # noqa: F811
    phone_row = _pair()
    with running_serve() as handle, device_client(handle, phone_row) as (line, _hello):
        answer = _rpc(line, REMOVE, {"devices": [{"account_device_id": "acct_phone"}]})
        assert answer["error"]["data"]["reason"] == "scope_denied", answer
    assert lookup_device(_store_root(), phone_row.device_id)


@pytest.mark.parametrize("params", [
    {}, {"devices": []}, {"devices": ["acct_phone"]}, {"devices": [{"account_device_id": ""}]},
    {"devices": [{"account_device_id": "a", "all": True}]}, {"devices": [{"account_device_id": "a"}], "force": True},
    {"devices": [{"account_device_id": "a"}] * 65}, {"bot_device_ids": [""]},
    {"code_device_ids": [""]},
])
def test_a_removal_that_names_nobody_plainly_is_refused(params):
    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.vocabulary import STDIO_OWNER

    answer = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "r", "method": REMOVE, "params": params},
                                      serve_rpc.RpcContext(caller=STDIO_OWNER))
    assert answer["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS, answer


def test_a_newer_device_on_the_same_install_keeps_its_row():
    """The computer signed in again as a new device of the account: removing the old one leaves it paired."""

    from agent_runtime.devices.removal import remove_account_device

    root = _store_root()
    _pair_computer("acct_new")
    _pair_computer(None, "inst_before_labels")
    assert remove_account_device(root, "acct_old", install_id=FAR_INSTALL).peers == 0
    assert not lookup_peer(root, FAR_INSTALL).revoked
    # A row from before the label is found by its install.
    assert remove_account_device(root, "acct_x", install_id="inst_before_labels").peers == 1
    assert lookup_peer(root, "inst_before_labels").revoked


def test_a_code_minted_for_the_device_goes_with_it(monkeypatch):
    """An introduction not redeemed yet: its peer row would carry the device's name, and neither half makes one now."""

    from agent_runtime.devices import gateway_devices_remove, gateway_introduce
    from agent_runtime.devices.gateway_endpoints import candidates

    monkeypatch.setattr(candidates, "gateway_listen_config", lambda: ("10.0.0.4", 8765))
    pairing = {"client_scope": ACCOUNT, "read_owner": lambda _root: {}}
    gateway_introduce(for_device="acct_mac", for_install=FAR_INSTALL, **pairing)
    code = mint_peer_code(_store_root(), note="labelled", account_device_id="acct_mac").code
    redeem_peer_code(_store_root(), code, peer_install_id=FAR_INSTALL, machine_id=install_address()["machine_id"])
    assert lookup_peer(_store_root(), FAR_INSTALL).account_device_id == "acct_mac"
    gateway_introduce(for_device="acct_other", **pairing)
    assert gateway_devices_remove(devices=[{"account_device_id": "acct_mac"}]) == _took("acct_mac", peers=1)
    left = read_pairing(_store_root())["pending"].values()
    assert {code.get("for_device_id") or code.get("account_device_id") for code in left} == {"acct_other"}


def test_a_store_that_does_not_read_is_failed():
    from agent_runtime.devices import gateway_devices_remove

    _pair()
    path = device_store_path(_store_root())
    path.write_text("{broken", encoding="utf-8")
    answer = gateway_devices_remove(devices=[{"account_device_id": "acct_phone"}], bot_device_ids=["dev_x"])
    assert answer == {"removed": [], "failed": [{"account_device_id": "acct_phone", "reason": "store_unreadable"},
                                                {"bot_device_id": "dev_x", "reason": "store_unreadable"}]}


def test_a_line_opened_as_the_row_goes_is_closed(gateway_on, monkeypatch):  # noqa: F811
    """The row goes after the hello's proof was read and before its line is held: nothing stays open."""

    from agent_runtime.serve.socket.serve_socket import handshake

    phone_row, bind = _pair(), handshake._bind_identity

    def bind_then_removed(connection, outcome):
        bind(connection, outcome)
        if connection.device_id:
            revoke_device(_store_root(), connection.device_id)

    monkeypatch.setattr(handshake, "_bind_identity", bind_then_removed)
    with running_serve() as handle, device_client(handle, phone_row) as (_line, hello):
        assert hello is None, "the hello was answered"


def test_a_call_opened_as_the_row_goes_is_closed(tmp_path):
    from agent_runtime.peer_calls.reverse_lane.lanes import ReverseLanes, handoff
    from agent_runtime.vocabulary import DEVICE_KIND_DEVICE, TIER_CONSOLE, TRANSPORT_GATEWAY

    lanes, (near, far) = ReverseLanes(tmp_path), socket.socketpair()
    gone = SimpleNamespace(transport=TRANSPORT_GATEWAY, device_id="dev_gone", device_tier=TIER_CONSOLE,
                           device_kind=DEVICE_KIND_DEVICE, peer_install_id=None, computer_id=None, sock=near,
                           machine_id="mach_" + "0" * 32, namespace=None, emit=lambda frame: None)
    reader = SimpleNamespace(take_buffered=lambda: b"")
    try:
        assert handoff(lanes, SimpleNamespace(_store_root=tmp_path), gone, reader,
                       {"pair_call": {"call": "a" * 32, "install": "far-install"}})
        far.settimeout(5.0)
        assert lanes.calls.registry.calls() == []
        while far.recv(4096):  # what the call said before it closed
            pass
    finally:
        far.close()
        lanes.close()


def test_a_file_read_beside_a_dropped_line_is_whole(tmp_path):
    """Another thread drops a line its reader is in: the descriptor's number is not handed to the next file under it."""

    import ssl

    from agent_runtime.devices.gateway_tls import ensure_certificate, server_ssl_context
    from agent_runtime.serve.socket.serve_socket.connection import SocketConnection

    assert ensure_certificate(tmp_path).ok
    serving, dialling = server_ssl_context(tmp_path), ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    dialling.check_hostname, dialling.verify_mode = False, ssl.CERT_NONE
    whole = b"x" * 400
    (tmp_path / "store.json").write_bytes(whole)

    def read_until_dropped(connection: SocketConnection, inside: threading.Event) -> None:
        with connection.reading(), contextlib.suppress(OSError, ValueError):
            inside.set()
            connection.sock.recv(4096)

    for _line in range(120):
        near, far = socket.socketpair()
        wrapped: list = []
        accept = threading.Thread(target=lambda sock=near: wrapped.append(serving.wrap_socket(sock, server_side=True)))
        accept.start()
        client_end = dialling.wrap_socket(far)
        accept.join(5.0)
        wrapped[0].settimeout(30.0)
        connection, inside = SocketConnection("c", wrapped[0], "peer", "now"), threading.Event()
        reader = threading.Thread(target=read_until_dropped, args=(connection, inside))
        reader.start()
        assert inside.wait(5.0)
        time.sleep(0.001)  # into the read itself; the race is the test, so no line is waited for
        connection.close("dropped")
        assert [(tmp_path / "store.json").read_bytes() == whole for _read in range(3)] == [True] * 3
        reader.join(5.0)
        assert not reader.is_alive() and connection.sock.fileno() == -1
        client_end.close()


def _harness(argv: list[str]) -> int:
    import argparse

    from hermes_cli.harness_parts import parser as harness_tree

    parser = argparse.ArgumentParser(prog="hermes")
    harness_tree.build_parser(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


def test_a_terminal_revoke_runs_in_the_serve_and_closes_the_line(gateway_on, monkeypatch):  # noqa: F811
    from agent_runtime.serve.socket.serve_socket import cli_route
    from hermes_cli.harness_parts.gateway_commands import on_serve

    # The serve in this process holds stdout, so the answer is taken where the terminal prints it.
    printed = []
    monkeypatch.setattr(on_serve, "emit_envelope", lambda envelope, **_kwargs: printed.append(envelope))

    phone_row, pids = _pair(), iter([-1])
    # The terminal's own process first; inside the serve the command is the serve's.
    monkeypatch.setattr(cli_route, "_this_pid", lambda: next(pids, os.getpid()))
    with running_serve(dispatch=_harness) as handle, device_client(handle, phone_row) as (line, _hello):
        assert _harness(["harness", "gateway", "devices", "revoke", phone_row.device_id, "--json"]) == 0
        assert _closed_by_the_serve(line)
    (answer,) = printed
    assert (answer["takes_effect"], answer["closed"]) == ("at_once", 1)
    assert lookup_device(_store_root(), phone_row.device_id) is None


def test_a_revoke_the_serve_did_not_answer_still_takes_the_row(monkeypatch, capsys):
    from agent_runtime.serve.socket.serve_socket import cli_route

    phone_row = _pair()
    unreached = cli_route.RelayOutcome(cli_route.RelayKind.UNREACHED, "hello_rejected")
    monkeypatch.setattr(cli_route, "relay_argv", lambda *_a, **_k: unreached)
    assert _harness(["harness", "gateway", "devices", "revoke", phone_row.device_id, "--json"]) == 0
    printed = capsys.readouterr().out
    assert json.loads(printed[printed.index("{"):])["takes_effect"] == "next_call"
    assert lookup_device(_store_root(), phone_row.device_id) is None


def test_a_removed_devices_call_is_closed(phone, computer, tmp_path):  # noqa: F811
    """Its serve is named by a link to the root here: one store by two paths is one store."""

    from agent_runtime.devices.removal import add_line_closer, close_lines
    from agent_runtime.serve_process.removed_lines import close_removed_lines
    from tests.agent_runtime.peer_calls._phone_and_computer import _rpc as lane_rpc

    with _driven(phone, computer) as (line, _hello, device, _credential):
        assert "result" in lane_rpc(line, "runtime.persona.list")
        linked = tmp_path / "linked-root"
        linked.symlink_to(computer.root)
        serve = SimpleNamespace(store_root_path=linked, lane_lock=threading.Lock(), reverse_lanes=computer.lanes)
        forget = add_line_closer(partial(close_removed_lines, serve))
        try:
            assert close_lines(computer.root, device_ids=[device.device_id]) == 1
        finally:
            forget()
        assert _closed_by_the_serve(line)


def test_the_row_read_at_each_call_costs_one_stat(monkeypatch):
    from agent_runtime.devices import standing

    phone_row, reads = _pair(), []
    whole = standing.list_devices
    monkeypatch.setattr(standing, "list_devices", lambda root: reads.append(1) or whole(root))
    for _call in range(5):
        assert current_device(_store_root(), phone_row.device_id)
    assert len(reads) == 1
    revoke_device(_store_root(), phone_row.device_id)
    assert current_device(_store_root(), phone_row.device_id) is None
    assert json.loads(device_store_path(_store_root()).read_text())["devices"] == {}


@pytest.mark.parametrize("speaks", ["the_removed_device", "this_computer"])
def test_a_call_ends_when_the_row_went_elsewhere(pair, speaks):  # noqa: F811
    device, here = pair
    device.calls.dial_once(device.way_to(here))
    _one_shared_call(device, here)
    revoke_device(here.root, device.credentials[here.name].device_id)
    held = here.call_to(device)
    with contextlib.suppress(ConnectionError):
        (device.call_to(here) if speaks == "the_removed_device" else held).open_lane()
    assert held.wait_closed(5.0) and held.closed_reason == "device_removed"


def test_a_device_removed_here_is_let_in_only_by_hand(monkeypatch):
    """Both terminal removals, and both ways in: the device asks this computer, or this computer asks the device."""

    from agent_runtime.devices import gateway_introduce, gateway_peers_join, record_peer
    from agent_runtime.devices.gateway_endpoints import candidates
    from agent_runtime.devices.gateway_verbs.refusals import GatewayVerbRefused
    from agent_runtime.devices.removal import remove_account_device, remove_device, remove_peer

    monkeypatch.setattr(candidates, "gateway_listen_config", lambda: ("10.0.0.4", 8765))
    root, here = _store_root(), install_address()["machine_id"]

    def asks(device: str, **names) -> str:
        try:
            gateway_introduce(for_device=device, client_scope=ACCOUNT, read_owner=lambda _root: {}, **names)
        except GatewayVerbRefused as refusal:
            return str(refusal.reason)
        return "let in"

    def recorded(install: str, device: str | None) -> str:
        outcome = record_peer(root, peer_install_id=install, secret="s", machine_id=here, account_device_id=device)
        return getattr(outcome, "reason", "let in")

    phone_row = _pair("acct_phone")
    old = mint_pairing_code(root, name="made before", client_scope=ACCOUNT).code
    assert remove_device(root, phone_row.device_id).devices == 1
    assert redeem_pairing_code(root, old, **hello_fields()).reason == "invalid_code"
    assert asks("acct_phone") == asks("acct_phone", for_install="inst_new") == "removed_here"
    assert asks("acct_tablet") == "let in"
    _pair("acct_tablet")
    assert asks("acct_phone") == "removed_here", "another device's pairing lifted it"
    _pair(None)
    assert asks("acct_phone") == "let in"

    _pair_computer("acct_mac")
    assert remove_peer(root, FAR_INSTALL).peers == 1
    assert asks("acct_mac") == asks("acct_again", for_install=FAR_INSTALL) == "removed_here"
    assert recorded(FAR_INSTALL, "acct_mac") == "removed_here" and lookup_peer(root, FAR_INSTALL).revoked
    dialled = []
    payload = {"host": "10.0.0.9", "port": 8765, "cert_fingerprint": "a" * 64, "peer_code": "ABCDEFGH",
               "install_id": FAR_INSTALL, "machine_id": here}
    with pytest.raises(GatewayVerbRefused) as refusal:
        gateway_peers_join(payload=json.dumps(payload), account_device_id="acct_mac", read_owner=lambda _root: {},
                           dial_hello=lambda *args, **kwargs: dialled.append(args))
    assert (refusal.value.reason, dialled) == ("removed_here", [])
    assert recorded("inst_other", None) == "let in"
    assert asks("acct_mac") == "removed_here", "another computer's join lifted it"
    assert recorded(FAR_INSTALL, None) == "let in" and asks("acct_mac", for_install=FAR_INSTALL) == "let in"

    # Removed from the account as well: what signs in there after that is a new device of the account.
    remove_peer(root, FAR_INSTALL)
    remove_account_device(root, "acct_older", install_id=FAR_INSTALL)
    assert recorded(FAR_INSTALL, "acct_newer") == "removed_here"
    _pair_computer("acct_x", "inst_x")
    remove_peer(root, "inst_x")
    remove_account_device(root, "acct_x", install_id="inst_x")
    assert recorded("inst_x", "acct_new") == "let in"
