"""``runtime.gateway.id`` / ``.introduce`` / ``.peers.join`` / ``.devices.list`` / ``.devices.remove`` / ``.attach`` / ``.turn_token`` / ``.turn_chat`` — the gateway verbs' own calls.

RT-PETS-PAIRING-GATEWAY-ID-AND-UNPAIR-HAVE-THEIR-OWN-CALLS-ON-THE-RUNNING-HERMES. Eternia handed the running serve
a command line for each of these; each is now a typed method. Thin wiring: each checks its params, calls ONE verb
on the ``devices`` door, the same body the harness CLI prints, and shapes the answer:

* ``runtime.gateway.id`` — ``harness gateway id`` (``read_install_identity`` + ``gateway_install_row``);
* ``runtime.gateway.introduce`` — ``harness gateway introduce`` (``gateway_introduce``);
* ``runtime.gateway.peers.join`` — ``harness gateway peers join`` (``gateway_peers_join``, dialling through
  ``serve.peer_join_hello``);
* ``runtime.gateway.devices.list`` — ``harness gateway devices list`` (``gateway_devices_list``);
* ``runtime.gateway.devices.remove`` — the account's removed devices and removed bots leave this install
  (``gateway_devices_remove``); no command twin;
* ``runtime.gateway.attach`` — the sessions-only session owner of this root and one host ticket to dial it
  (``serve.attach_session_owner``); no command twin;
* ``runtime.gateway.stop_other`` — the person's word to end another Hermes that runs these chats
  (``serve.stop_other_hermes``); no command twin;
* ``runtime.engines.in_use`` — which engine folders this serve and that session owner use (``serve.engines_in_use``);
  no command twin;
* ``runtime.loaded_code`` — which packages those two hold, by name and size (``serve.loaded_code``); no command twin;
* ``runtime.jobs.record`` — what those two work on while Eternia records (``serve.jobs_record``); no command twin;
* ``runtime.gateway.turn_token`` — the token that session owner puts in a turn's shell
  (``serve.TurnRequesters.lend``); no command twin;
* ``runtime.gateway.turn_chat`` — the chat such a token was lent for; no command twin.

A success answers the verb's own Stage-42 envelope, byte for byte the object ``--json`` prints. A refusal is
the verb's ``GatewayVerbRefused``: its ``code`` (the family) and ``reason`` (the store's word) ride ``error.data``. JSON-RPC code: ``invalid_payload`` -32602, ``not_found`` 4001, else 4090.

**Security (review w1118a.77).** All are in ``LOCAL_CONSOLE_METHODS``: the peer directory and pairing
are the desktop operator's own network map (the paired-device list too), and ``gateway id``'s answer carries the store root path
(``attach_root_observability``). A tier alone would let a paired console-tier device pair or unpair. The
pairing code in ``introduce``'s answer and in ``join``'s ``payload`` param is the verb's one appearance of it:
the dispatcher logs no params, and no event or receipt carries it.

Each runs on the worker lane (``defer_or_inline``): ``join`` dials another machine, and the endpoint walk in ``id`` / ``introduce`` reads the routing table.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from agent_runtime.vocabulary import (
    CALLER_DEVICE,
    DEVICE_KIND_DEVICE,
    ERR_CONFLICT,
    ERR_INVALID_PARAMS,
    LOCAL_CONSOLE,
    TIER_CONSOLE,
    TIER_READ,
    TRANSPORT_GATEWAY,
    UNKNOWN_CALLER,
    RpcCaller,
)
from agent_runtime.vocabulary import emit_json
from agent_runtime.serve_methods import read_text
from agent_runtime.serve_methods import ParamRefused
from agent_runtime.serve_methods import RpcContext, defer_or_inline, err, ok
from agent_runtime.serve_methods import RpcRefusal
from agent_runtime.serve_methods import method

__layer__ = "lanes"

__all__ = [
    "_runtime_gateway_attach",
    "_runtime_gateway_devices_list",
    "_runtime_gateway_devices_remove",
    "_runtime_gateway_id",
    "_runtime_gateway_introduce",
    "_runtime_gateway_peers_join",
    "_runtime_gateway_stop_other",
    "_runtime_gateway_turn_chat",
    "_runtime_gateway_turn_token",
]

#: A join payload is a JSON object of a few hundred bytes (``GRANT_PAYLOAD_MAX_BYTES`` bounds the grant that
#: carries it); anything near this is not one.
_PAYLOAD_LIMIT = 16 * 1024
_TEXT_LIMIT = 512
_RECORDING = re.compile("[0-9a-f]{8,32}")

def _refuse(key: str, sentence: str) -> ParamRefused:
    return ParamRefused(f"invalid params: {sentence}", RpcRefusal.PARAM_TYPE_INVALID)


def _run(rid: Any, name: str, context: RpcContext | None, verb: Callable[[], dict]) -> dict:
    return defer_or_inline(rid, name, context, lambda: ok(rid, json.loads(emit_json(verb()))))


def _texts(params: Any, *keys: str, required: tuple[str, ...] = (), limit: int = _TEXT_LIMIT) -> dict:
    params = params if isinstance(params, dict) else {}
    return {key: read_text(params, key, refuse=_refuse, required=key in required, limit=limit) for key in keys}


@method("runtime.gateway.id", tier=TIER_READ)
def _runtime_gateway_id(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness gateway id``: this install's identity, read without minting one. Params: none."""

    from agent_runtime.devices import GatewayVerbRefused, gateway_identity_error, gateway_install_row, listener_endpoint
    from agent_runtime.install_roots import read_install_identity
    from agent_runtime.install_roots import attach_root_observability, roots
    from agent_runtime.serve import read_socket_owner
    from agent_runtime.vocabulary import object_envelope

    def report():
        owner = context.gateway_listener if context else None
        identity = read_install_identity(owner.root if owner else roots.store_root())
        if not identity.ok:
            code, message = gateway_identity_error(identity)
            raise GatewayVerbRefused(code, message, reason=code)
        row = gateway_install_row(identity, endpoint=owner.endpoint() if owner else listener_endpoint(
            read_socket_owner(roots.store_root())))
        return ok(rid, attach_root_observability(object_envelope("gateway_install", row)))

    return defer_or_inline(rid, "runtime.gateway.id", context, report)


@method("runtime.gateway.introduce", tier=TIER_CONSOLE)
def _runtime_gateway_introduce(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness gateway introduce``. Params: ``for_install`` / ``for_device`` (at least one), ``for_machine``
    (the requester's machine id: the redeemed row is bound to it), ``client_scope`` (the minting
    Eternia's account digest: the redeemed device is held to it on every call), ``note``,
    ``correlation`` (the backend grant id). The answer carries the minted codes, once."""

    flags = _texts(params, "for_install", "for_device", "for_machine", "note", "correlation", "client_scope")

    def verb():
        from agent_runtime.devices import gateway_introduce
        from agent_runtime.serve import read_socket_owner

        return gateway_introduce(read_owner=read_socket_owner, **flags)

    return _run(rid, "runtime.gateway.introduce", context, verb)


@method("runtime.gateway.peers.join", tier=TIER_CONSOLE)
def _runtime_gateway_peers_join(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness gateway peers join``. Params: ``payload`` (required: the join payload or a bare code — the
    pairing secret, a typed param and never a command line), ``expect_fingerprint``, ``correlation``,
    ``account_device_id`` (whose device the far install is in the account: its row's label here),
    ``host`` + ``port`` (one candidate to dial; both or neither)."""

    params = params if isinstance(params, dict) else {}
    flags = _texts(params, "expect_fingerprint", "correlation", "account_device_id", "host")
    flags["payload"] = read_text(params, "payload", refuse=_refuse, required=True, limit=_PAYLOAD_LIMIT)
    port = params.get("port")
    if port is not None and (type(port) is not int or not 0 < port < 65536):
        raise _refuse("port", "port must be an integer from 1 to 65535")
    if (flags["host"] is None) != (port is None):
        raise _refuse("host", "host and port name one candidate together; send both or neither")
    flags["port"] = port

    def verb():
        from agent_runtime.devices import gateway_peers_join
        from agent_runtime.serve import peer_join_hello, read_socket_owner

        return gateway_peers_join(dial_hello=peer_join_hello, read_owner=read_socket_owner, **flags)

    return _run(rid, "runtime.gateway.peers.join", context, verb)


@method("runtime.gateway.devices.list", tier=TIER_READ)
def _runtime_gateway_devices_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``harness gateway devices list``: every paired device and channel credential, revoked included, as the
    verb's list envelope (no credential field exists on a row). Params: none."""

    def verb():
        from agent_runtime.devices import gateway_devices_list

        return gateway_devices_list()

    return _run(rid, "runtime.gateway.devices.list", context, verb)


@method("runtime.gateway.devices.remove", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_gateway_devices_remove(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Removed devices leave this install, their rows and their open lines together. Params: ``devices``, a list of
    ``{account_device_id, install_id?}``, ``bot_device_ids``, gateway ids of bots, and ``code_device_ids``, gateway ids
    of people's devices paired with a code, which name no account device; at least one of them, at most 64 each, any
    other key refused. ``result``: ``removed`` (``devices``, ``peers``, ``closed`` per id, zeros for an id
    nothing is paired under) and ``failed`` (``reason`` per id, ask again)."""

    params = params if isinstance(params, dict) else {}
    keys = ("devices", "bot_device_ids", "code_device_ids")
    if set(params) - set(keys):
        raise _refuse("params", f"only {', '.join(keys)} are taken")
    asked = {key: _removal_rows(params, key) for key in keys}
    if not any(asked.values()):
        raise _refuse("devices", "name at least one device or bot")
    devices = [_removed_device(row) for row in asked["devices"]]
    bots, codes = ([read_text({key: each}, key, refuse=_refuse, required=True, limit=_TEXT_LIMIT)
                    for each in asked[key]] for key in keys[1:])

    def verb():
        from agent_runtime.devices import gateway_devices_remove

        return gateway_devices_remove(devices=devices, bot_device_ids=bots, code_device_ids=codes)

    return _run(rid, "runtime.gateway.devices.remove", context, verb)


#: How many devices, and how many bots, one removal names.
_REMOVE_LIMIT = 64


def _removal_rows(params: dict, key: str) -> list:
    rows = params.get(key)
    if rows is None:
        return []
    if not isinstance(rows, list) or not 1 <= len(rows) <= _REMOVE_LIMIT:
        raise _refuse(key, f"{key} must be a list of 1 to {_REMOVE_LIMIT}")
    return rows


def _removed_device(row: Any) -> dict:
    if not isinstance(row, dict) or set(row) - {"account_device_id", "install_id"}:
        raise _refuse("devices", "each device is account_device_id and, when known, install_id")
    return _texts(row, "account_device_id", "install_id", required=("account_device_id",))


@method("runtime.gateway.attach", tier=TIER_CONSOLE)
def _runtime_gateway_attach(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Ensure this root's sessions-only session owner and hand back where to dial it: ``url``, ``protocol``, one
    single-use ``ticket`` (host scope, 30 s) and the owner's ``endpoint``. Params: none. A root with no owner to
    dial is a ``4090`` whose ``data`` names upstream's ``state``, ``reason`` and ``detail``, and with the reason
    ``owner_not_ours`` the ``owner`` that keeps them: ``kind`` (``service`` | ``terminal``), ``pid``, ``started_at``, ``chats``. The ticket is a
    credential: the dispatcher logs no result, and the method is local-console only."""

    def attach():
        from agent_runtime.serve import SessionOwnerUnavailable, attach_session_owner
        from hermes_constants import get_hermes_home

        try:
            return ok(rid, attach_session_owner(get_hermes_home()))
        except SessionOwnerUnavailable as exc:
            return err(rid, ERR_CONFLICT, str(exc), {
                "state": exc.state, "reason": exc.reason, "detail": exc.detail,
                **({} if exc.other is None else {"owner": exc.other._asdict()})})

    return defer_or_inline(rid, "runtime.gateway.attach", context, attach)


@method("runtime.gateway.stop_other", tier=TIER_CONSOLE)
def _runtime_gateway_stop_other(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """End the Hermes that an attach named as the ``owner`` of these chats, which the person agreed to. Params: its ``pid``
    and ``started_at``, and ``force`` (cut off what it answers). Answers ``state``: ``gone`` (attach again),
    ``replying`` with its ``chats`` (nothing was done; ask again with ``force``), ``changed`` (another one is there:
    attach again and ask the person again) or ``still_here`` with a ``reason``. Local-console only."""

    pid, started_at, force = params.get("pid"), params.get("started_at"), params.get("force", False)
    if (type(pid) is not int or type(started_at) not in (int, float, type(None)) or type(force) is not bool
            or set(params) - {"pid", "started_at", "force"}):
        return err(rid, ERR_INVALID_PARAMS, "pid and started_at name the owner an attach answered; force is true or false")

    def stop():
        from agent_runtime.serve import stop_other_hermes
        from hermes_constants import get_default_hermes_root, get_hermes_home

        done = stop_other_hermes(get_default_hermes_root(home=get_hermes_home()), pid=pid, started_at=started_at, force=force)
        return ok(rid, {"state": done.state, "chats": done.chats, "reason": done.reason})

    return defer_or_inline(rid, "runtime.gateway.stop_other", context, stop)


@method("runtime.engines.in_use", tier=TIER_CONSOLE)
def _runtime_engines_in_use(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Which folder this program imports each engine pack from. Params:
    none. It names places on this machine's disk, so the method is local-console only."""

    def read():
        from agent_runtime.serve import engines_in_use

        return ok(rid, engines_in_use())

    return defer_or_inline(rid, "runtime.engines.in_use", context, read)


@method("runtime.loaded_code", tier=TIER_READ)
def _runtime_loaded_code(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """What this program has loaded, by package. Params: none. Read by this machine's profiler;
    local-console only."""

    def read():
        from agent_runtime.serve import loaded_code

        return ok(rid, loaded_code())

    return defer_or_inline(rid, "runtime.loaded_code", context, read)


@method("runtime.jobs.record", tier=TIER_READ)
def _runtime_jobs_record(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """What this program works on, kept while Eternia's Insights records. Params: ``record``
    (``start`` | ``clock`` | ``stop``) and ``recording``, the identity whoever records gave it. Local-console only."""

    def record():
        from agent_runtime.serve import jobs_record

        return ok(rid, jobs_record(params["record"], identity))

    identity = params.get("recording")
    if params.get("record") not in ("start", "clock", "stop"):
        return err(rid, ERR_INVALID_PARAMS, "record is start, clock or stop")
    if identity is not None and not (isinstance(identity, str) and _RECORDING.fullmatch(identity)):
        return err(rid, ERR_INVALID_PARAMS, "recording is 8 to 32 digits and letters a to f")
    return defer_or_inline(rid, "runtime.jobs.record", context, record)


#: Who a lent token stands for, by the turn's origin word; anybody else's turn is ``nobody``'s.
_LENT_FOR = {
    "local": LOCAL_CONSOLE,
    "paired_device": RpcCaller(kind=CALLER_DEVICE, transport=TRANSPORT_GATEWAY, device_tier=TIER_CONSOLE,
                               device_kind=DEVICE_KIND_DEVICE),
    "nobody": UNKNOWN_CALLER,
}


@method("runtime.gateway.turn_token", tier=TIER_CONSOLE)
def _runtime_gateway_turn_token(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The session owner's own call (``serve.lent_turn_token``), never Eternia's: a ``token`` for a turn running in
    its process, whose ``harness`` commands then relay here as whoever started it. Params: ``origin`` (required),
    ``local`` for the machine owner's turn, ``paired_device`` for one of their devices', ``nobody`` for a guest's,
    another agent's request or a scheduled job's (it only says which chat the shell is in and relays nothing), and
    ``session_id`` (required), the chat the turn runs in, which its commands act in whatever their shell says. It dies
    with this connection, so a caller without one is refused. No ``harness`` command reaches this call, so a turn's shell cannot
    ask for one that way; a shell that reads ``serve_auth_token`` and speaks the socket protocol by hand is the
    machine owner to this serve already (``serve_methods.authorization.turn_tokens``), and gains nothing here. The token is a
    credential: the dispatcher logs no result."""

    asked = _texts(params, "origin", "session_id", required=("origin", "session_id"))
    requester = _LENT_FOR.get(asked["origin"])
    if requester is None:
        raise _refuse("origin", "origin must be local, paired_device or nobody")
    if context is None or context.lend_turn_token is None:
        return err(rid, ERR_CONFLICT, "a turn token lives as long as its connection, and this caller has none", {})
    return ok(rid, {"token": context.lend_turn_token(requester, asked["session_id"])})


@method("runtime.gateway.turn_chat", tier=TIER_CONSOLE)
def _runtime_gateway_turn_chat(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """A ``harness`` command's own call from a turn's shell, never Eternia's: the ``session_id`` of the chat ``token``
    was lent for and ``started_by``, the kind of caller who started the turn; both ``""`` once that turn has ended or
    for a token this serve never lent."""

    token = _texts(params, "token", required=("token",))["token"]
    if context is None or context.turn_chat is None:
        return err(rid, ERR_CONFLICT, "only a running serve knows its turns", {})
    chat, started_by = context.turn_chat(token)
    return ok(rid, {"session_id": chat, "started_by": started_by})
