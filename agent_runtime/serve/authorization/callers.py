"""Who a live serve connection is: the one place a connection becomes an ``RpcCaller``, and whether a caller is
this machine's owner (moved from ``chat_tools/call_authorization.py``, plan ``call-authorization-option-a.md``)."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import (
    CALLER_COMPUTER,
    CALLER_DEVICE,
    CALLER_LOCAL_CONSOLE,
    CALLER_PEER,
    CALLER_STDIO_OWNER,
    CALLER_UNKNOWN,
    COMPUTER_GRANT_ACCOUNT,
    COMPUTER_GRANTS,
    DEVICE_KINDS,
    DEVICE_KIND_CHANNEL,
    DEVICE_KIND_DEVICE,
    STDIO_OWNER,
    TIERS,
    TRANSPORT_GATEWAY,
    RpcCaller,
)

__layer__ = "models"

__all__ = ["CONSOLE_KINDS", "caller_for_connection", "is_machine_owner", "is_signed_in_user"]


def caller_for_connection(connection: Any) -> RpcCaller:
    """Turn a live serve connection into the one authorization fact it proves.

    ``None`` is stdio: ``serve.py``'s dispatcher passes the connection it is
    answering for, and there is no connection object on the owner's own pipe.

    ``authenticated`` is READ rather than assumed, even though
    ``ServeSocketServer`` only enters a connection into ``_connections`` after
    ``verify_hello_proof`` succeeds. The check costs one attribute read and makes
    the claim local: a future transport that hands the dispatcher a
    pre-handshake connection gets ``unknown`` instead of silently inheriting a
    guarantee it never made. Duck-typed on ``getattr`` for the same reason the
    two fields beside it are — this must not import the socket module to answer a
    question about an object it was handed.

    **Stage A5's arm, and the structural guard under it.** A gateway connection
    carries a ``device_id`` / ``device_tier`` pair the handshake stamped after
    the device's proof verified, and it becomes a :data:`CALLER_DEVICE` with the
    tier its record holds. The guard is the second half: a connection whose
    transport says ``gateway`` and which carries NO usable device stamp is
    ``unknown``, never ``local_console``. Without that line the default arm
    below would hand a remote peer the machine owner's authority the moment any
    future change let a gateway connection through with an empty stamp — and
    "the wrong default is one refactor away" is exactly the shape this lane
    keeps retiring. The grandfathered ``local_console`` therefore requires
    ``transport != "gateway"``, which is a property of the LISTENER the peer
    reached rather than of anything the peer said.

    **Stage 6's arm sits FIRST among the stamped ones, and a connection that
    carries both stamps is ``unknown``.** The gateway handshake writes exactly
    one of them — a hello naming a device credential and a hello naming a peer
    credential are different frames and the authenticator refuses a frame that
    is both — so a connection wearing two identities is a state the transport
    does not produce. It is answered anyway, and answered with the least
    authority, because the alternative is an ordering that decides which
    identity wins: a rule like "peer beats device" is a rule somebody can flip,
    and the flip would be invisible.
    """

    if connection is None:
        return STDIO_OWNER
    transport = str(getattr(connection, "transport", "stdio") or "stdio")
    key = getattr(connection, "key", None)
    key = key if isinstance(key, str) and key else None
    if not bool(getattr(connection, "authenticated", False)):
        return RpcCaller(kind=CALLER_UNKNOWN, connection_key=key, transport=transport)
    device_id = getattr(connection, "device_id", None)
    device_id = device_id if isinstance(device_id, str) and device_id else None
    device_tier = getattr(connection, "device_tier", None)
    device_tier = device_tier if device_tier in TIERS else None
    peer_install_id = getattr(connection, "peer_install_id", None)
    peer_install_id = (
        peer_install_id if isinstance(peer_install_id, str) and peer_install_id else None
    )
    computer_id = getattr(connection, "computer_id", None)
    computer_id = computer_id if isinstance(computer_id, str) and computer_id else None
    computer_grant = getattr(connection, "computer_grant", None)
    computer_grant = computer_grant if computer_grant in COMPUTER_GRANTS else None
    # The ROW's machine id the handshake stamped after the address check, never a frame's.
    machine_id = getattr(connection, "machine_id", None)
    machine_id = machine_id if isinstance(machine_id, str) and machine_id else None
    namespace = getattr(connection, "namespace", None)
    namespace = namespace if isinstance(namespace, str) and namespace else None
    stamps = sum(value is not None for value in (peer_install_id, device_id, computer_id))
    if stamps > 1 or (computer_id is not None and computer_grant is None):
        # Two identities, or a computer without a grant it may hold: the transport does
        # not produce either, and the answer is the least authority.
        return RpcCaller(kind=CALLER_UNKNOWN, connection_key=key, transport=transport)
    if computer_id is not None:
        return RpcCaller(
            kind=CALLER_COMPUTER,
            connection_key=key,
            transport=transport,
            computer_id=computer_id,
            computer_grant=computer_grant,
            machine_id=machine_id,
            namespace=namespace,
        )
    if peer_install_id is not None:
        return RpcCaller(
            kind=CALLER_PEER,
            connection_key=key,
            transport=transport,
            peer_install_id=peer_install_id,
            machine_id=machine_id,
            namespace=namespace,
        )
    if device_id is not None and device_tier is not None:
        # An unrecognised kind word reads as ``channel`` — the NARROWER one — never as a plain
        # device: least privilege, ``store.decode_device``'s rule for an unknown kind.
        kind = getattr(connection, "device_kind", None) or DEVICE_KIND_DEVICE
        kind = kind if kind in DEVICE_KINDS else DEVICE_KIND_CHANNEL
        bound = getattr(connection, "bound_instances", None) or ()
        return RpcCaller(
            kind=CALLER_DEVICE,
            connection_key=key,
            transport=transport,
            device_id=device_id,
            device_tier=device_tier,
            device_kind=kind,
            bound_instances=tuple(str(item) for item in bound if isinstance(item, str) and item),
            machine_id=machine_id,
            namespace=namespace,
        )
    if transport == TRANSPORT_GATEWAY:
        return RpcCaller(kind=CALLER_UNKNOWN, connection_key=key, transport=transport)
    return RpcCaller(
        kind=CALLER_LOCAL_CONSOLE, connection_key=key, transport=transport, machine_id=machine_id,
        namespace=namespace,
    )


#: Kinds whose authority IS their kind: the machine owner, at its own pipe or
#: over its own loopback socket. A3 landed the enforcement point with this set
#: covering every caller that existed, so nothing observable moved. Stage A5
#: does not touch it — the local launcher, the CLI and every test are as
#: grandfathered as they were — it adds a kind BESIDE it whose authority is a
#: stored tier rather than a membership.
CONSOLE_KINDS = frozenset({CALLER_STDIO_OWNER, CALLER_LOCAL_CONSOLE})


def is_machine_owner(caller: RpcCaller | None) -> bool:
    """Is *caller* the machine owner itself, at its own pipe or loopback socket?

    The one answer to "may this connection stand for this device's own Eternia"
    (``launcher_app_functions.device_local_launcher_link``): a paired device, a peer, a
    computer on the reverse lane and an unplaced caller are not."""

    return caller is not None and caller.kind in CONSOLE_KINDS


def is_signed_in_user(caller: RpcCaller | None) -> bool:
    """Is *caller* you, the signed-in user: this machine's console, one of your paired devices, or a computer on
    your account?

    Owner 2026-12-20: your own signed-in devices count as you; account pairing only means every paired device is
    yours. Wider than :func:`is_machine_owner`, which stays "this machine's own console" because its callers mean
    exactly that (the device-local Eternia link, the console's provider and realm reads, the owner's push sink). A
    ``channel`` (a bot relaying a platform's people), a peer install and an unplaced caller are not you: what they
    are held to is the ``public_access`` feature's."""

    if is_machine_owner(caller):
        return True
    if caller is None:
        return False
    # MUTATION: drop the device_kind check and test_a_channel_or_peer_turn_is_still_held sees a channel's turn
    # run unasked.
    if caller.kind == CALLER_DEVICE:
        return caller.device_kind == DEVICE_KIND_DEVICE
    return caller.kind == CALLER_COMPUTER and caller.computer_grant == COMPUTER_GRANT_ACCOUNT
