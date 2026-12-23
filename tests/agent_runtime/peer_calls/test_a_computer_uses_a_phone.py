"""A computer uses a phone's engine over the call the two keep, as one of your own computers.

Row ``MC-PHONE-DRIVEN-THE-PHONE-DIALS-OUT-SO-A-COMPUTER-CAN-REACH-ITS-ENGINE`` (Eternia), review
w1118a.79's corrections. The phone and the computer are ``_phone_and_computer``'s: the real serve loop and two real
listeners. The computer is answered only at the account level (hermes row
``RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN``). Each killing mutation is named at its test.
"""

from __future__ import annotations

import socket

import pytest

from agent_runtime import vocabulary
from agent_runtime.devices import device_proof, revoke_device
from agent_runtime.devices.hello_address import hello_fields, install_address
from agent_runtime.devices.serve_gateway_auth.proof import reverse_lane_proof
from agent_runtime.peer_calls import grants
from agent_runtime.peer_calls.pair_call.calls import CallWay, PairCalls
from agent_runtime.serve import ServeSocketClient, hello_proof
from agent_runtime.serve_methods.authorization import callers as _callers, method_tables as _tables
from tests.agent_runtime.peer_calls._phone_and_computer import (
    ROOT_TOKEN, WAIT, _called, _driven, _phone_root, _rpc, _scope_denied, _way, computer, phone)
from tests.agent_runtime.serve_hellos import lane_hello

__all__ = ["computer", "phone"]


# ── the route ────────────────────────────────────────────────────────────────


def test_the_computer_reaches_the_phones_engine_as_one_of_your_own_computers(phone, computer):
    with _driven(phone, computer) as (client, hello_ok, _device, _credential):
        # The phone's own greeting, on the remote door's transport.
        assert hello_ok["transport"] == "gateway"
        assert "paired" not in hello_ok
        assert "result" in _rpc(client, "runtime.health")
        directory = _rpc(client, "runtime.agent.directory")
        assert not _scope_denied(directory), directory
        # A chat's verbs and any read verb: answered as a console-tier paired device is. The talk itself goes over the
        # chat link, with a phone's agents until the grant ends:
        # test_every_agent_of_the_account_chats_with_the_person_and_with_a_granted_computer.
        for verb in ("runtime.persona.chat.rule.set", "runtime.persona.chat.get", "runtime.characters.list"):
            assert not _scope_denied(_rpc(client, verb)), verb


def test_the_computer_reads_the_phone_agents_files_as_one_tree(phone, computer, tmp_path, monkeypatch):
    """Row ``MC-PHONE-FILES-AN-AGENTS-FILES-ARE-SERVED-BY-ITS-ENGINE-AS-ONE-TREE``: the account level
    browses, reads and searches the phone agent's roots over the lane, and nothing outside them."""

    from tests.agent_runtime.test_agent_files import INSTANCE, _agent, _folder

    project = _folder(tmp_path, "notes", {"todo.md": "buy milk\n", "sub/plan.md": "phone plan\n"})
    workspace = _agent(tmp_path, {"notes": project})
    from agent_runtime.workspace_access import Intent
    from agent_runtime.agent_views import agent_tree

    # Stand in only for the workspace access rule's answer. The real transport,
    # dispatcher and file handlers must supply this grant's account on every read.
    members = {"d" * 64}

    def permitted(workspace_id, reader, *, intent=Intent.READ):
        return (workspace_id == workspace and reader.scope in members and not reader.operator
                and intent == Intent.READ)

    monkeypatch.setattr(agent_tree, "workspace_permitted", permitted)
    with _driven(phone, computer) as (client, *_):
        tree = _rpc(client, "runtime.agent.files.tree", {"persona_instance_id": INSTANCE, "depth": 3})
        assert [e["path"] for e in tree["result"]["entries"]] == [
            "notes", "notes/sub", "notes/sub/plan.md", "notes/todo.md"], tree
        read = _rpc(client, "runtime.agent.files.read", {"persona_instance_id": INSTANCE, "path": "notes/todo.md"})
        assert read["result"]["content"] == "buy milk\n", read
        grep = _rpc(client, "runtime.agent.files.grep", {"persona_instance_id": INSTANCE, "pattern": "plan"})
        assert [m["path"] for m in grep["result"]["matches"]] == ["notes/sub/plan.md"], grep
        outside = _rpc(client, "runtime.agent.files.read", {"persona_instance_id": INSTANCE, "path": "/etc/hostname"})
        assert outside["error"]["data"]["reason"] == "invalid_path", outside
        members.clear()
        denied = _rpc(client, "runtime.agent.files.read", {"persona_instance_id": INSTANCE, "path": "notes/todo.md"})
        assert denied["error"]["data"]["reason"] == "not_found" and "buy milk" not in str(denied)


def test_the_computer_is_handed_a_picture_from_the_phones_chats_by_handle(phone, computer, tmp_path):
    """Hermes row RT-FU-A-COMPUTER-USING-A-PHONES-AGENTS-IS-HANDED-THE-PICTURES-IN-THE-CHATS-IT-MAY-READ:
    over the real lane, the account level lists the phone's chat picture and fetches it by handle."""

    import base64

    from agent_runtime.chat_media import digests
    from tests._downstream.state_db_scope import seed_chat_message

    digests.MEMO.clear()
    payload = b"\x89PNG\r\n\x1a\n" + b"phone-picture" * 20
    shot = tmp_path / "phone-home" / "artifacts" / "chat.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(payload)
    seed_chat_message("persona_chat_personainst_phone_0123456789ab", f"here\n\nMEDIA:{shot}",
                      model_config={"client_scope": "d" * 64})
    try:
        with _driven(phone, computer) as (client, *_):
            index = _rpc(client, "runtime.media.index")
            assert "result" in index, index
            handles = [row["handle"] for row in index["result"]["artifacts"] if row["reference"] == str(shot)]
            assert len(handles) == 1, index
            picture = _rpc(client, "runtime.media.get", {"handle": handles[0]})
            assert base64.b64decode(picture["result"]["data"]) == payload, picture
    finally:
        digests.MEMO.clear()


#: No verb on this wire reaches the secure store or a namespace switch or delete: the secure
#: store's callbacks run in-process (host calls, never frames) and a namespace is the host's
#: boot line. Sent anyway, by the names a client would guess, and never served.
NOT_ON_THE_WIRE = ("vault.get", "vault.set", "runtime.secure_store.read", "runtime.namespace.use",
                   "runtime.namespace.delete")


def test_an_account_computer_reaches_console_verbs_over_the_lane_and_never_a_local_console_verb(phone, computer):
    """Hermes row RT-PHONE-DRIVEN-A-COMPUTER-ON-THE-PHONES-OWN-ACCOUNT-…: the account level over the real lane.

    Its own pairing, dials and lanes on the phone (``LOCAL_CONSOLE_METHODS``) are refused, the secure store
    and a namespace switch are on no wire, and the remote door's ops refusals hold.

    MUTATION (``serve_methods.authorization.decision._computer_arm``): answer the account level refused, and Skills and the
    level read are refused here.
    """

    with _driven(phone, computer) as (client, *_):
        for name in sorted(_tables.LOCAL_CONSOLE_METHODS):
            frame = _rpc(client, name)
            assert _scope_denied(frame), (name, frame)
        for name in ("runtime.skills.catalog", "runtime.level.get", "runtime.provider.key.set"):
            assert not _scope_denied(_rpc(client, name, {})), name
        for name in NOT_ON_THE_WIRE:
            frame = _rpc(client, name)
            assert "result" not in frame and "error" in frame, (name, frame)
        # The remote door's ops refusals hold on the lane: no drain, no shutdown.
        client.send({"op": "drain", "id": "op-drain"})
        frame = client.read_frame()
        assert frame is not None and frame.get("error") == "op_not_available_on_gateway", frame


def test_a_proof_answered_for_another_lane_is_refused_bad_proof(phone, computer):
    """MUTATION (``call_lane_authenticator``): verify against the lane id the hello claims, not the
    binding, and this hello is admitted."""

    with _called(phone, computer) as (client, attached, _device, credential):
        wrong = "f" * 32 if attached["lane_id"] != "f" * 32 else "e" * 32
        greeting = client._challenge_nonce(3)
        client.send({"op": "hello", "client": "eternia-computer", "device_id": credential.computer_id,
                     "lane_id": wrong,
                     "proof": reverse_lane_proof(credential.token, greeting, lane_id=wrong,
                                                 device_id=credential.computer_id)})
        reply = client.read_frame()
        assert reply == {"event": "hello_rejected", "reason": "bad_proof"}


def _ended(client):
    """The computer's line on the phone closes."""

    client.set_timeout(5.0)
    try:
        while client.read_frame() is not None:
            pass
    except socket.timeout:  # noqa: UP041 - still open
        pytest.fail("the computer's line on the phone stayed open")
    except OSError:
        pass


def test_turning_the_grant_off_closes_the_computers_line_at_once(phone, computer):
    """The computer's line runs on the call the PHONE opened: the line ends, the phone's own use of that call does not.

    MUTATION (``PairCalls.drop_granted``): close only the calls the computer opened and the computer stays on."""

    with _driven(phone, computer) as (client, _hello, _device, credential):
        assert grants.revoke_grant(_phone_root(), credential.computer_id)
        _ended(client)
        assert [call["outbound"] for call in phone.rpc("runtime.gateway.call.calls")["result"]["calls"]] == [True]


def test_a_new_pairing_ends_the_grant_of_the_old_one(phone, computer):
    with _driven(phone, computer) as (client, _hello, _device, credential):
        again = computer.pair_phone()
        assert "result" in phone.rpc("runtime.gateway.call.dial", _way(computer, again))
        _ended(client)
        assert grants.lookup_grant(_phone_root(), credential.computer_id) is None


def test_a_computer_that_unpaired_this_phone_ends_its_grant(computer, tmp_path):
    root, device, machine = tmp_path / "phone-root", computer.pair_phone(), install_address()["machine_id"]

    def grant(pairing):
        return grants.grant_computer(root, phone_account_scope=lambda: "d" * 64, computer_install_id=computer.install,
                                     pairing_device_id=pairing, computer_machine_id=machine).computer_id

    grant(device.device_id)
    assert revoke_device(computer.root, device.device_id)
    calls, way = PairCalls(root), CallWay(**_way(computer, device))
    assert calls.dial_once(way) == "refused:bad_proof"
    assert grants.list_grants(root) == []
    newer = grant("dev_newer")  # paired anew while the older dial still tries
    assert calls.dial_once(way) == "refused:bad_proof"
    assert [row.computer_id for row in grants.list_grants(root)] == [newer]


def _store_retired_level(computer_id: str, level: str) -> None:
    """Write a retired level onto the phone's stored grant row, as a build before account-only left it."""

    from agent_runtime.secret_files import read_json_object, write_secure_json

    path = _phone_root() / "gateway" / grants.REVERSE_GRANTS_FILENAME
    payload = read_json_object(path)
    payload["grants"][computer_id]["level"] = level
    write_secure_json(path, payload)


def test_a_stored_grant_at_a_retired_level_reads_as_none_and_its_computers_hello_is_refused(phone, computer):
    """Hermes row RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN: a grant row an older
    build stored at Look or Run chats is no grant, with no store migration: the phone lists none, its
    computer's lane hello is refused ``bad_proof`` with the credential it was given.

    MUTATION (``vocabulary.COMPUTER_GRANTS``): add ``look`` back, and the hello is
    admitted and the phone lists the grant.
    """

    with _called(phone, computer) as (client, attached, _device, credential):
        _store_retired_level(credential.computer_id, "look")
        assert grants.list_grants(_phone_root()) == []
        reply = lane_hello(client, computer_id=credential.computer_id, token=credential.token,
                           lane_id=attached["lane_id"], client="eternia-computer")
        assert reply == {"event": "hello_rejected", "reason": "bad_proof"}, reply


# ── the computer's doors ─────────────────────────────────────────────────────


def test_only_a_paired_device_opens_a_call_and_only_the_owner_attaches(computer):
    """MUTATION (``lanes.handoff``): skip ``_is_plain_device`` or ``_is_machine_owner`` and its hello is taken."""

    device = computer.pair_phone()
    asked = []
    for port, pin, frame in (
            # A call asked on the loopback lane by the owner, and an attach asked on the gateway by a device.
            (computer.loopback_port, None, lambda nonce, port: {
                "proof": hello_proof(ROOT_TOKEN, nonce, port=port), "pair_call": {"call": "a" * 32, "install": "far"}}),
            (computer.gateway_port, computer.fingerprint, lambda nonce, port: {
                "device_id": device.device_id, "call_attach": "far", **hello_fields(),
                "proof": device_proof(device.token, nonce, port=port, device_id=device.device_id)})):
        with ServeSocketClient("127.0.0.1", port, timeout_seconds=WAIT, cert_fingerprint=pin) as client:
            client.send({"op": "hello", "client": "x", **frame(client._challenge_nonce(3), port)})
            asked.append(client.read_frame())
    assert asked == [{"event": "hello_rejected", "reason": "reverse_lane_refused"}] * 2


# ── the caller ───────────────────────────────────────────────────────────────


class _Conn:
    def __init__(self, **stamps) -> None:
        self.transport, self.key, self.authenticated = "gateway", "conn-1", True
        self.device_id = self.device_tier = self.peer_install_id = None
        self.computer_id = self.computer_grant = None
        self.__dict__.update(stamps)


def test_a_lane_connection_is_a_computer_caller_and_two_stamps_are_nobody():
    caller = _callers.caller_for_connection(_Conn(computer_id="cmp-1", computer_grant="account"))
    assert caller.kind == vocabulary.CALLER_COMPUTER and caller.computer_grant == "account"
    both = _Conn(computer_id="cmp-1", computer_grant="account", device_id="dev-1", device_tier="console")
    assert _callers.caller_for_connection(both).kind == vocabulary.CALLER_UNKNOWN
    # A grant word this build does not hold, the retired levels included, is nobody.
    for word in ("console", "look", "chat"):
        assert _callers.caller_for_connection(_Conn(computer_id="cmp-1", computer_grant=word)).kind == vocabulary.CALLER_UNKNOWN, word
    assert _callers.caller_for_connection(_Conn()).kind == vocabulary.CALLER_UNKNOWN  # gateway with no stamp
