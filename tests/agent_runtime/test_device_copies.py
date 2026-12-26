"""A phone's agents and chats, copied to its owner's computer and brought back, through the calls the phone makes."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import types
from collections import namedtuple

import pytest

from agent_runtime.devices import device_copies
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_PEER, COMPUTER_GRANT_ACCOUNT, UNKNOWN_CALLER, RpcCaller
from hermes_constants import get_default_hermes_root
from tests.agent_runtime.test_paired_account_writes import ACCOUNT, _in_namespace, _paired

OWNER, OTHER = "a" * 64, "b" * 64
FAMILY = "runtime.device_copy."


def _ask(context, verb, **params):
    frame = serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": FAMILY + verb, "params": params}, context)
    return frame["result"] if "result" in frame else frame["error"]["data"]


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _put(phone, data, *, sha=None, offset=0, piece=None):
    return _ask(phone, "put", sha256=sha or _sha(data), size=len(data), offset=offset,
                data=base64.b64encode(data[offset:] if piece is None else piece).decode())


def _list_of(files, removed=()):
    return json.dumps({"format": 1, "removed": list(removed), "items": [
        {"key": key, "kind": key.split(":")[0], "title": key, "sha256": _sha(data), "size": len(data)}
        for key, data in files.items()]}).encode()


def _copy(phone, files, removed=(), **finish):
    """What a phone does: sends the list, then what the computer says it lacks."""
    said = _list_of(files, removed)
    _put(phone, said)
    answer = _ask(phone, "finish", list=_sha(said), **finish)
    by_hash = {_sha(data): data for data in files.values()}
    for missing in answer.get("missing", ()):
        _put(phone, by_hash[missing["sha256"]], offset=missing["have"])
    return _ask(phone, "finish", list=_sha(said), **finish) if "missing" in answer else answer


def _back(phone, copy_id):
    """``{key: bytes}``, read as a phone brings a copy back."""
    whole = lambda **which: base64.b64decode(_ask(phone, "read", copy_id=copy_id, **which)["data"])
    return {item["key"]: whole(sha256=item["sha256"]) for item in json.loads(whole())["items"]}


@pytest.fixture
def phone(monkeypatch):
    _in_namespace(monkeypatch, ACCOUNT)
    return _paired(OWNER)


CHATS = {"agent:ada": b"ada", "chat:1": b"one", "chat:2": b"two", "chat:3": b"three"}


def test_a_copy_is_whole_or_the_one_before_it(phone):
    first = _copy(phone, CHATS)
    assert (first["finished"], first["agents"], first["chats"]) == (True, 1, 3)
    grown = {**CHATS, "chat:1": b"one, and more"}
    said = _list_of(grown)
    _put(phone, said)
    assert _ask(phone, "finish", list=_sha(said))["missing"] == [{"sha256": _sha(grown["chat:1"]), "have": 0}]
    # Stopped half way through a file: the copy is still the one before.
    assert _put(phone, grown["chat:1"], piece=b"one, ")["have"] == 5
    assert _back(phone, first["copy_id"]) == CHATS
    # A lost answer and the next run go on where it stopped.
    assert _put(phone, grown["chat:1"], piece=b"one, ")["have"] == 5
    assert _copy(phone, grown)["finished"]
    assert _back(phone, first["copy_id"]) == grown
    kept = get_default_hermes_root() / "backups" / "devices" / first["copy_id"]
    assert _sha(b"one") not in os.listdir(kept / "files")
    if os.name == "posix":
        assert (kept.stat().st_mode & 0o777, (kept / "files" / _sha(b"two")).stat().st_mode & 0o777) == (0o700, 0o600)


def test_a_chats_many_pictures_do_not_hide_what_is_lost(phone):
    files = {**CHATS, **{f"media:1:{number}": b"%d" % number for number in range(9)}}
    assert _copy(phone, files)["media"] == 9
    left = {key: data for key, data in files.items() if not key.startswith("chat:")}
    asked = _copy(phone, left, removed=["chat:1", "chat:2", "chat:3"])
    assert (asked["reason"], asked["lost"], asked["held"]) == ("would_shrink", 3, 4)
    # And they are no loss of their own: they go with their one chat.
    assert _copy(phone, {key: CHATS[key] for key in list(CHATS)[:-1]}, removed=files.keys() - set(list(CHATS)[:-1]))["finished"]


def test_a_phone_that_lost_its_store_cannot_shrink_the_copy(phone):
    copy_id = _copy(phone, CHATS)["copy_id"]
    empty, half = _copy(phone, {}), _copy(phone, {"agent:ada": b"ada", "chat:1": b"one"})
    assert (empty["reason"], empty["left_out"], half["reason"]) == ("left_out", 4, "left_out")
    # Deletions the phone recorded: a few go, more than half only on the person's yes to that number.
    assert _copy(phone, {k: v for k, v in CHATS.items() if k != "chat:3"}, removed=["chat:3"])["finished"]
    asked = _copy(phone, {"agent:ada": b"ada"}, removed=["chat:1", "chat:2"])
    assert (asked["reason"], asked["gone"], asked["held"]) == ("would_shrink", 2, 3)
    assert _copy(phone, {"agent:ada": b"ada"}, removed=["chat:1", "chat:2"], confirm_lost=1)["reason"] == "would_shrink"
    assert set(_back(phone, copy_id)) == {"agent:ada", "chat:1", "chat:2"}
    assert _copy(phone, {"agent:ada": b"ada"}, removed=["chat:1", "chat:2"], confirm_lost=2)["finished"]


def test_emptied_chats_under_their_old_names_are_asked_about(phone):
    """MUTATION: count only the keys that went and the emptied chats become the copy unasked."""
    full = {f"chat:{n}": bytes([n]) * 3000 for n in range(4)}
    copy_id = _copy(phone, full)["copy_id"]
    emptied = {key: b"" if key != "chat:0" else data for key, data in full.items()}
    asked = _copy(phone, emptied)
    assert (asked["reason"], asked["gone"], asked["shrunken"], asked["lost"]) == ("would_shrink", 0, 3, 3)
    one_less = {key: data for key, data in emptied.items() if key != "chat:0"}
    assert _copy(phone, one_less, removed=["chat:0"], confirm_lost=3)["lost"] == 4
    assert _back(phone, copy_id) == full
    assert _copy(phone, {**full, "chat:1": b"short"})["finished"]


@pytest.mark.parametrize("damage", ["gone", "changed"])
def test_a_copy_whose_list_is_damaged_is_said_and_never_replaced(phone, damage):
    """What a new list would lose can not be told, so the old copy stays until the person deletes it."""
    first = _copy(phone, CHATS)
    copy_id, files = first["copy_id"], get_default_hermes_root() / "backups" / "devices" / first["copy_id"] / "files"
    said = files / first["list"]
    said.unlink() if damage == "gone" else said.write_bytes(said.read_bytes().replace(b"chat:1", b"chat:7"))
    held = sorted(os.listdir(files))
    grown = _copy(phone, {**CHATS, "chat:4": b"four"})
    assert (grown["reason"], grown["detail"]) == ("copy_unreadable", "list")
    assert set(held) <= set(os.listdir(files)) and _ask(phone, "list")["copies"][0]["finished_at"] == first["finished_at"]
    if damage == "gone":
        assert _ask(phone, "read", copy_id=copy_id)["reason"] == "copy_unreadable"
    assert _ask(phone, "delete", copy_id=copy_id) == {"deleted": True}  # the way out
    assert _back(phone, _copy(phone, CHATS)["copy_id"]) == CHATS


def test_a_copy_is_of_one_phone(phone):
    """A phone installed again is a new phone: it brings the old copy back, and never writes over it."""
    old = _copy(phone, CHATS)["copy_id"]
    again = _paired(OWNER, device="acctdev_again")
    (seen,) = _ask(again, "list")["copies"]
    assert (seen["copy_id"], seen["mine"], seen["chats"], seen["name"]) == (old, False, 3, "phone")
    assert _back(again, old) == CHATS
    new = _copy(again, {"chat:9": b"nine"})["copy_id"]
    assert new != old and _back(phone, old) == CHATS
    assert _ask(again, "delete", copy_id=old)["reason"] == "needs_confirmation"
    console = RpcContext(connection_key="op")
    assert _ask(console, "delete", copy_id=new)["reason"] == "needs_confirmation"
    assert _ask(console, "delete", copy_id=new, confirmed=True) == {"deleted": True}
    assert _ask(phone, "delete", copy_id=old) == {"deleted": True}
    assert _ask(console, "list")["copies"] == []


def test_only_the_accounts_own_phone_is_answered(phone, monkeypatch):
    copy_id = _copy(phone, CHATS)["copy_id"]
    calls = {"list": {}, "put": {"sha256": _sha(b"x"), "size": 1, "offset": 0, "data": "eA=="},
             "finish": {"list": _sha(b"x")}, "read": {"copy_id": copy_id},
             "delete": {"copy_id": copy_id, "confirmed": True}}
    computer = RpcCaller(kind=CALLER_COMPUTER, computer_id="pc", computer_grant=COMPUTER_GRANT_ACCOUNT, transport="gateway")
    binding = types.SimpleNamespace(scope_for=lambda computer, grant: OWNER, current=lambda: True)
    strangers = {"typed code": _paired(OWNER, device="acctdev_typed", introduced=False),
                 "install": RpcContext(caller=RpcCaller(kind=CALLER_PEER, peer_install_id="inst")),
                 "computer": RpcContext(connection_key="pc", caller=computer, computer_binding=binding), "nobody": RpcContext(caller=UNKNOWN_CALLER)}
    for who, context in strangers.items():
        for verb, params in calls.items():
            assert _ask(context, verb, **params).get("reason") in ("not_own_account", "scope_denied"), (who, verb)
    for verb in ("put", "finish", "read"):  # this computer's Eternia lists and deletes, no more
        assert _ask(RpcContext(connection_key="op"), verb, **calls[verb])["reason"] == "not_own_account"
    _paired(OTHER, device="acctdev_other")  # two accounts' phones: whose computer this is can not be told
    assert _ask(phone, "read", copy_id=copy_id)["reason"] == "not_own_account"
    monkeypatch.setattr("agent_runtime.rpc_methods.device_copies.sys.platform", "android")
    assert _ask(phone, "list")["reason"] == "not_a_computer"


def test_what_a_phone_sends_is_never_trusted(phone, monkeypatch):
    big = device_copies.MAX_FILE_BYTES + 1
    for params in ({"sha256": "../../config.yaml"}, {"sha256": _sha(b"x").upper()}, {"size": big}, {"offset": 2},
                   {"offset": -1}, {"size": True}, {"data": "e A=="}, {"data": "eHh4"},
                   {"data": "A" * (2 * device_copies.COPY_PIECE_BYTES)}):
        call = {"sha256": _sha(b"x"), "size": 1, "offset": 0, "data": "eA==", **params}
        assert _ask(phone, "put", **call)["reason"] == "invalid_file", params
    assert _put(phone, b"other", sha=_sha(b"x"))["detail"] == "hash"
    for said in (b"[", b"[]", b'{"format": 1, "items": [{}]}', _list_of({"virus:1": b""}), _list_of({"chat:" + "1" * 200: b""})):
        _put(phone, said)
        assert _ask(phone, "finish", list=_sha(said))["reason"] == "invalid_list", said
    assert _ask(phone, "read", copy_id="../../profiles")["reason"] == "invalid_copy"

    assert _copy(phone, CHATS)["finished"]
    free = namedtuple("usage", "total used free")(1, 1, device_copies.SPARE_BYTES)
    with monkeypatch.context() as full:
        full.setattr(device_copies.shutil, "disk_usage", lambda _path: free)
        assert _put(phone, b"new")["reason"] == "disk_full"
    monkeypatch.setattr(device_copies, "MAX_COPY_BYTES", 5)
    assert _copy(phone, CHATS)["reason"] == "copy_too_big"


@pytest.mark.skipif(os.name != "posix", reason="making a link needs a right on Windows")
def test_a_link_in_the_copys_place_is_never_followed(phone, tmp_path):
    copy_id = _copy(phone, CHATS)["copy_id"]
    files = get_default_hermes_root() / "backups" / "devices" / copy_id / "files"
    target = tmp_path / "secret"
    target.write_bytes(b"secret")
    (files / f"{_sha(b'new')}.partial").symlink_to(target)
    assert _put(phone, b"new") == {"have": 3}
    (files / _sha(b"two")).unlink()
    (files / _sha(b"two")).symlink_to(target)
    assert _ask(phone, "read", copy_id=copy_id, sha256=_sha(b"two"))["reason"] == "file_not_found"
    outside = tmp_path / "outside"
    shutil.move(files, outside)
    files.symlink_to(outside)
    assert _put(phone, b"newer")["reason"] == "copy_unreadable"
    assert _ask(phone, "delete", copy_id=copy_id)["reason"] == "copy_unreadable"
    assert target.read_bytes() == b"secret" and _sha(b"one") in os.listdir(outside)
