"""``runtime.gateway.peers.subscribe`` / ``list`` / ``roster`` — the gateway peer
directory verbs a local client calls — and ``runtime.gateway.listen.set``, this
machine's LAN listen pair (``agent_runtime.devices.gateway_listen_setting``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ

from agent_runtime.serve.rpc.serve_rpc.protocol import (
    DEFERRED,
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    RpcContext,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.serve.rpc.serve_rpc.params import (
    ParamRefused,
    _correlation_id_param,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_gateway_listen_get",
    "_runtime_gateway_listen_subscribe",
    "_runtime_gateway_listen_set",
    "_runtime_gateway_peers_list",
    "_runtime_gateway_peers_roster",
    "_runtime_gateway_peers_subscribe",
]


# ── runtime.gateway.peers.* ──────────────────────────────────────────────────
#
# S2d (launcher S3-R13). The serve's peer-directory door for its OWN launcher,
# and the reason it exists is one measured fact: **the launcher's hermes stream
# carries no events.** The five ``gateway.peer.*`` contracts S2c registers reach
# a stream consumer, a snapshot and an operator, and reach a launcher never — no
# matter how many are emitted, because its hydrate core has no key for them and
# its fold entities have no entity for them. Canon 03 invariant 6 names where
# new server→client push goes instead, and this is it.
#
# The shape is ``runtime.office.subscribe`` → ``runtime.office.patch``'s, minus
# the parts the office needs and this does not: no watermark, no fold-entity
# negotiation, no re-baseline receipt. An office patch is a DELTA, so a
# subscriber that misses one is out of sync; a peer-directory notification
# carries the whole row, so a dropped frame costs one row's freshness until that
# row next changes.


@method("runtime.gateway.peers.subscribe", tier=TIER_READ)
def _runtime_gateway_peers_subscribe(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """The directory AND the registration, in one call.

    Params: none.

    Result::

        {contract: 1, store_revision: [trust_ns, cache_ns],
         count, peers: [<row>], subscribed: true}

    where ``<row>`` is exactly what ``harness gateway peers list --json``
    prints — including ``usable``, ``unusable_reason``, ``ref``, ``expires_at``
    and the nested ``cache`` block with its ``roster``.

    **One call and not two**, for ``runtime.office.subscribe``'s reason: a read
    followed by a separate join is two reads of one truth with a window between
    them, and nothing tells the client whether anything moved inside it. Taking
    the directory and the registration together makes "I have the directory, now
    push me every change" a statement the runtime can honour.

    **The rows are the CLI verb's rows and not a second shape.** The launcher
    already greets by running that verb; a push lane whose rows differed would
    make every consumer branch on which door a row came through.

    **A caller with no push channel is REFUSED**, not registered and ignored: a
    subscription that can never deliver is a promise the runtime cannot keep,
    and the honest moment to say so is the call that asked for it.

    Tier ``read`` — it reads two files and mutates nothing — plus membership of
    ``LOCAL_CONSOLE_METHODS``, which is what actually narrows it. The directory
    is the operator's own map of their network: which machines they paired, what
    those are called, the addresses they answer at. A console-tier phone holds a
    real credential and has no business with that map, and the tier vocabulary
    has no word for a KIND.
    """

    from agent_runtime.devices import peer_store_root, read_peer_directory
    from agent_runtime.serve.socket.serve_peer_directory_subscriptions import subscribe_peer_directory

    key = None if context is None else context.connection_key
    emit = None if context is None else context.emit
    if not subscribe_peer_directory(key, emit):
        return err(
            rid,
            ERR_HANDLER_FAILED,
            "runtime.gateway.peers.subscribe needs a connection that can be "
            "pushed to; this caller has no notification channel, so a "
            "subscription here would be a promise nothing could keep. Read the "
            "directory with runtime.gateway.peers.list instead.",
            {"reason": "no_push_channel"},
        )
    return ok(rid, {**read_peer_directory(peer_store_root()), "subscribed": True})


@method("runtime.gateway.peers.list", tier=TIER_READ)
def _runtime_gateway_peers_list(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """The directory, read once, with no subscription.

    The same body :func:`_runtime_gateway_peers_subscribe` answers with, minus
    ``subscribed``. It exists for the caller that has no push channel — a
    one-shot probe, a test, a future non-duplex transport — because the
    alternative is that such a caller reads the directory by subscribing to it,
    which is how a registry fills with sinks nothing will ever write to.
    """

    from agent_runtime.devices import peer_store_root, read_peer_directory

    return ok(rid, read_peer_directory(peer_store_root()))


@method("runtime.gateway.peers.roster", tier=TIER_CONSOLE)
def _runtime_gateway_peers_roster(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Ask a paired install who is on it, ON THE CALLER'S BEHALF, and cache it.

    Params: ``install`` (required — a display name or install id, the same ref
    the directory prints); ``correlation_id`` (optional, echoed).

    Result: ``{contract: 1, install, workspace_id, count, truncated, roster,
    fetched_at}``.

    **This is a fetch-THROUGH and it exists because a launcher cannot do it.**
    ``peer.roster.list`` is a PEER method: its handler refuses any caller whose
    connection did not prove a peer install id, and a launcher holds a DEVICE
    credential. So the launcher asks its own hermes — which IS a peer of that
    install — and the answer lands in ``peers_cache.json``, where the next
    ``runtime.gateway.peers.changed`` frame carries it. One directory, two
    readers, and R-IP9's "B's projection shaped by B's rules" is preserved
    because only B's peer ever asks.

    **Tier ``console`` and console-KIND both**, and here they say different
    things. ``console`` is the honest strength: this verb opens a socket to
    another machine and spends this install's peer credential. The KIND gate
    (``LOCAL_CONSOLE_METHODS``) is what stops a paired device from spending that
    credential at all — a remote caller that could make this install dial its
    peers has borrowed an authority nobody granted it.

    A far install that is unreachable, revoked, expired or too old to know the
    verb answers with its own reason (``peer_unreachable`` /
    ``capability_missing`` / …) rather than an empty roster, for
    ``agent_chat_open``'s reason: an empty list over an unmade call is the most
    misleading answer available.
    """

    from agent_runtime.serve.rpc.serve_rpc.peer_roster import RosterRefused, fetch_peer_roster

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as refused:
        return refused.frame(rid)

    install = params.get("install")
    if not isinstance(install, str) or not install.strip() or len(install) > 200:
        return err(
            rid,
            ERR_INVALID_PARAMS,
            "invalid params: install is required and names a paired install by "
            "its ref or id (runtime.gateway.peers.list prints both)",
            {"reason": "unknown_peer_install"},
        )
    try:
        reply = fetch_peer_roster(install.strip())
    except RosterRefused as refused:
        return err(rid, ERR_HANDLER_FAILED, refused.message, refused.data)
    if correlation_id is not None:
        reply["correlation_id"] = correlation_id
    return ok(rid, reply)


_LISTEN_CODES = {"invalid_request": ERR_INVALID_PARAMS}


def _setting_refused(rid: Any, exc: Any, message: str) -> dict:
    """A refused listen or access write as its error frame: ``invalid_request`` -32602, the rest 4090."""
    data = {"reason": exc.reason.value, **({"field": exc.field} if exc.field else {})}
    return err(rid, _LISTEN_CODES.get(exc.reason.value, ERR_CONFLICT), message, data)


def _no_owner(rid):
    return err(rid, ERR_CONFLICT, "No desktop socket owner.", {"reason": "socket_unavailable"})


@method("runtime.gateway.listen.set", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_gateway_listen_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Persist an IP literal or false and reconcile, even when the stored values match."""
    from agent_runtime.devices import GatewayListenRefused

    if not isinstance(params, dict) or "listen" not in params or not set(params) <= {"listen", "port"}:
        return err(rid, ERR_INVALID_PARAMS, "listen is required; port is optional.", {"reason": "invalid_request"})
    if not context or not context.gateway_listener:
        return _no_owner(rid)
    try:
        return ok(rid, context.gateway_listener.set(**params))
    except GatewayListenRefused as exc:
        return _setting_refused(rid, exc, "Gateway listen request refused.")


@method("runtime.gateway.listen.get", tier=TIER_READ, takes_client_scope=False)
def _runtime_gateway_listen_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Read the current boot and revision without opening or retrying a listener."""
    if params != {}:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.", {"reason": "invalid_request"})
    if not context or not context.gateway_listener:
        return _no_owner(rid)
    return ok(rid, context.gateway_listener.snapshot())


@method("runtime.gateway.listen.subscribe", tier=TIER_READ, takes_client_scope=False)
def _runtime_gateway_listen_subscribe(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Queue the baseline and subsequent snapshots on the same ordered writer."""
    from agent_runtime.devices import GatewayListenRefused

    if params != {}:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.", {"reason": "invalid_request"})
    if not context or not context.gateway_listener or not context.emit:
        return _no_owner(rid)

    def send(item):
        baseline, snapshot = item
        if baseline:
            context.emit(ok(rid, {"subscribed": True, **snapshot}))
        else:
            context.push("runtime.gateway.listen.changed", snapshot)

    try:
        context.gateway_listener.subscribe(context.connection_key, send, context.disconnect)
    except GatewayListenRefused as exc:
        return _setting_refused(rid, exc, "Gateway subscription refused.")
    return DEFERRED


@method("runtime.gateway.access.set", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_gateway_access_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """"Allow access" — whether your paired devices and installs may USE this computer, and NOTHING else
    (hermes row ``RT-ACCOUNT-ONLY-A-COMPUTER-WITH-ALLOW-ACCESS-OFF-STAYS-REACHABLE-BUT-LETS-NONE-OF-YOUR-DEVICES-USE-IT``).

    Params: ``allow`` (required bool). Result: ``{access, changed, closed}``. Takes effect at once, no respawn:
    every later call from a device or peer reads it (``serve.authorization``'s access arm), and on a change the
    serve closes every open device, peer and channel connection (parked reverse lanes stay), so each says hello
    again, reads the new ``access`` answer, and no subscription opened while on outlives an off; ``closed`` is
    how many. Refusals: ``invalid_request`` (+ ``field``) -32602, ``config_managed`` / ``config_unreadable`` /
    ``config_write_failed`` 4090. Local console only.
    """
    from agent_runtime.devices import GatewayListenRefused, set_gateway_access

    if not isinstance(params, dict) or set(params) != {"allow"}:
        return err(rid, ERR_INVALID_PARAMS, "allow is required, and nothing else.", {"reason": "invalid_request"})
    try:
        if context and context.gateway_listener:
            return ok(rid, context.gateway_listener.access(params["allow"], context.close_remote_callers))
        answer = set_gateway_access(allow=params["allow"])
    except GatewayListenRefused as exc:
        return _setting_refused(rid, exc, "Allow access was not changed.")
    door = getattr(context, "close_remote_callers", None)
    # MUTATION: drop this close and test_turning_access_off_closes_an_open_device_subscription reddens.
    closed = door("access_changed") if answer["changed"] and door is not None else 0
    return ok(rid, {**answer, "closed": int(closed)})
