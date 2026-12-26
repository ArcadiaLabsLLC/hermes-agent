"""``runtime.device_copy.list`` / ``.put`` / ``.finish`` / ``.read`` / ``.delete``: a phone's agents and chats, kept on
its owner's computer (``devices.device_copies`` holds the rules of the store).

A phone calls them on the computer. Only a device the account itself introduced is answered
(``devices.on_own_account``); one paired with a typed code, another install, a linked bot and a computer calling a
phone are refused ``not_own_account``, and a phone keeps copies for nobody (``not_a_computer``). ``put`` and ``finish``
act on the copy of the phone that calls, never on one it names. ``list``, ``read`` and ``delete`` reach every copy of
the account: a new phone brings back an old one's. This computer's own Eternia lists and deletes. There is no harness
command for any of them, so an agent's shell has none.

* ``list`` → ``{copies: [{copy_id, name, finished_at, bytes, agents, chats, media, list, mine}], piece_bytes}``
* ``put {sha256, size, offset, data}`` (base64) → ``{have}``
* ``finish {list, confirm_lost?}`` → ``{finished: true, …the copy}`` or ``{finished: false, missing: [{sha256, have}]}``
* ``read {copy_id, sha256?, offset?}`` → ``{data, size}``; without ``sha256`` the copy's list
* ``delete {copy_id, confirmed?}`` → ``{deleted: true}``

The phone's own Eternia alone asks its engine for the phone's half (``phone_copies``): it moves the pieces between this
engine and the computer's.

* ``pack {previous?}`` → ``{list, bytes, agents, chats, media, removed, too_big, left_out: [{title, part, why}]}``; *previous*
  is the computer's last list, given with ``take`` before
* ``give {sha256, offset?}`` → ``{data, size}``: a packed file, to send on
* ``take {sha256, size, offset, data}`` → ``{have}``: a piece the computer handed back, checked against its hash
* ``bring_back {list, keys?, beside?}`` → ``{taken: [{key, title, outcome}]}``
* ``clear`` → ``{cleared: true}``: the pack is no longer needed
"""

from __future__ import annotations

import base64
import binascii
import sys
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from agent_runtime.serve_methods import RpcContext, defer_or_inline, method, ok, publish_params
from agent_runtime.vocabulary import TIER_CONSOLE

__layer__ = "lanes"
__all__: list[str] = []

LIST = "runtime.device_copy.list"
PUT = "runtime.device_copy.put"
FINISH = "runtime.device_copy.finish"
READ = "runtime.device_copy.read"
DELETE = "runtime.device_copy.delete"
PACK = "runtime.device_copy.pack"
GIVE = "runtime.device_copy.give"
TAKE = "runtime.device_copy.take"
BRING_BACK = "runtime.device_copy.bring_back"
CLEAR = "runtime.device_copy.clear"

publish_params({
    LIST: ("client_scope",),
    PUT: ("client_scope", "sha256", "size", "offset", "data"),
    FINISH: ("client_scope", "list", "confirm_lost"),
    READ: ("client_scope", "copy_id", "sha256", "offset"),
    DELETE: ("client_scope", "copy_id", "confirmed"),
    PACK: ("client_scope", "previous"),
    GIVE: ("client_scope", "sha256", "offset"),
    TAKE: ("client_scope", "sha256", "size", "offset", "data"),
    BRING_BACK: ("client_scope", "list", "keys", "beside"),
    CLEAR: ("client_scope",),
})


def _asking_device(params: dict, context: RpcContext | None, *, local: bool = False) -> Any:
    """The row of the phone that calls, proven to be of this account; ``None`` for this computer's own Eternia, where
    *local* lets it in."""

    from agent_runtime.devices import DeviceCopyRefused, current_device, peer_store_root
    from agent_runtime.install_roots import PHONE_PLATFORMS
    from agent_runtime.rpc_methods.artifact_readers import artifact_reader
    from agent_runtime.serve_methods import is_machine_owner
    from agent_runtime.vocabulary import CALLER_DEVICE

    if sys.platform in PHONE_PLATFORMS:
        raise DeviceCopyRefused("not_a_computer")
    caller = context.caller if context else None
    if local and is_machine_owner(caller):
        return None
    # MUTATION: ask only for a paired device and test_only_the_accounts_own_phone_is_answered's typed-code phone is.
    if getattr(caller, "kind", None) == CALLER_DEVICE and artifact_reader(params, context).own:
        row = current_device(peer_store_root(), caller.device_id)
        if row is not None and row.account_device_id:
            return row
    raise DeviceCopyRefused("not_own_account")


def _answer(rid: Any, name: str, params: dict, context: RpcContext | None, run: Callable[[Any], dict], *,
            local: bool = False) -> dict:
    row = _asking_device(params, context, local=local)
    return defer_or_inline(rid, name, context, lambda: ok(rid, run(row)))


@method(LIST, tier=TIER_CONSOLE)
def _runtime_device_copy_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.devices import COPY_PIECE_BYTES, list_copies

    return _answer(rid, LIST, params, context, lambda row: {
        "copies": list_copies(row and row.account_device_id), "piece_bytes": COPY_PIECE_BYTES}, local=True)


@method(PUT, tier=TIER_CONSOLE)
def _runtime_device_copy_put(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    return _answer(rid, PUT, params, context, lambda row: _add_piece(row.account_device_id, params))


def _add_piece(account_device_id: str, params: dict) -> dict:
    from agent_runtime.devices import COPY_PIECE_BYTES, DeviceCopyRefused, put_piece

    data = params.get("data")
    if not isinstance(data, str) or len(data) > COPY_PIECE_BYTES * 4 // 3 + 4:
        raise DeviceCopyRefused("invalid_file", "data")
    try:
        piece = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DeviceCopyRefused("invalid_file", "data") from exc
    return put_piece(account_device_id, params.get("sha256"), params.get("size"), params.get("offset"), piece)


@method(FINISH, tier=TIER_CONSOLE)
def _runtime_device_copy_finish(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.devices import finish_copy

    # The name is the one this computer paired the phone under, not one the call gives.
    return _answer(rid, FINISH, params, context, lambda row: finish_copy(
        row.account_device_id, row.name, params.get("list"), params.get("confirm_lost")))


@method(READ, tier=TIER_CONSOLE)
def _runtime_device_copy_read(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.devices import read_piece

    return _answer(rid, READ, params, context, lambda _row: _piece_answer(
        *read_piece(params.get("copy_id"), params.get("sha256"), params.get("offset", 0))))


def _piece_answer(data: bytes, size: int) -> dict:
    return {"data": base64.b64encode(data).decode("ascii"), "size": size}


@method(DELETE, tier=TIER_CONSOLE)
def _runtime_device_copy_delete(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.devices import delete_copy

    def run(row: Any) -> dict:
        delete_copy(row and row.account_device_id, params.get("copy_id"), confirmed=params.get("confirmed") is True)
        return {"deleted": True}

    return _answer(rid, DELETE, params, context, run, local=True)


# The phone's half. LOCAL_CONSOLE_METHODS: this device's own Eternia, never a device it answers.
@method(PACK, tier=TIER_CONSOLE)
def _runtime_device_copy_pack(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.chats import request_client_scope
    from agent_runtime.phone_copies import pack

    scope = request_client_scope(params)
    return defer_or_inline(rid, PACK, context, lambda: ok(rid, pack(scope, params.get("previous"))))


@method(GIVE, tier=TIER_CONSOLE)
def _runtime_device_copy_give(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.devices import read_pack_piece

    return defer_or_inline(rid, GIVE, context, lambda: ok(rid, _piece_answer(
        *read_pack_piece(params.get("sha256"), params.get("offset", 0)))))


@method(TAKE, tier=TIER_CONSOLE)
def _runtime_device_copy_take(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.devices import OWN_PACK

    return defer_or_inline(rid, TAKE, context, lambda: ok(rid, _add_piece(OWN_PACK, params)))


@method(BRING_BACK, tier=TIER_CONSOLE)
def _runtime_device_copy_bring_back(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.chats import request_client_scope
    from agent_runtime.devices import DeviceCopyRefused
    from agent_runtime.phone_copies import bring_back

    scope, keys, beside = request_client_scope(params), params.get("keys"), params.get("beside") or []
    for named in (keys, beside):
        if named is not None and not (isinstance(named, list) and all(isinstance(key, str) for key in named)):
            raise DeviceCopyRefused("invalid_list", "keys")
    return defer_or_inline(rid, BRING_BACK, context, lambda: ok(rid, {"taken": [
        asdict(row) for row in bring_back(scope, params.get("list"), keys, beside)]}))


@method(CLEAR, tier=TIER_CONSOLE)
def _runtime_device_copy_clear(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.devices import clear_pack

    clear_pack()
    return ok(rid, {"cleared": True})
