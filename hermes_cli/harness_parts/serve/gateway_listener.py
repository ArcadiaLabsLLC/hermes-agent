"""Describe a gateway setting on a serve that does not own the desktop socket."""

from __future__ import annotations

from typing import Any

from agent_runtime.devices import gateway_listen_config

__layer__ = "lanes"

__all__ = [
    "GATEWAY_OUTCOME_SOCKET_UNAVAILABLE",
    "gateway_block_when_no_listener",
    "gateway_listen_config",
]


#: R-L1's fourth outcome word. The LAN listener is deliberately coupled to the
#: loopback lane — the serve that owns the socket for a root is the serve that
#: opens that root's doors, or two serves bind one operator-chosen port and the
#: second one loses — so every way the socket lane fails is also a way this
#: listener never starts. Until this stage all of them arrived as ``disabled``,
#: which is the word for "the operator did not ask for a listener": the launcher
#: could not tell a config it had just written from a lock it had just lost, and
#: on 2026-09-04 it did not.
GATEWAY_OUTCOME_SOCKET_UNAVAILABLE = "socket_unavailable"


def _disabled_block(port: int) -> dict[str, Any]:
    """The ``disabled`` block: the listener is off, and the STORED port rides it.

    ``port`` is present only when one is stored (> 0), so a fresh install's
    block stays ``{"outcome": "disabled"}`` and Eternia's enable still falls
    back to its default; a stored port is what Eternia's enable writes back, so
    an off/on toggle keeps it (``RT-FU-TURNING-REACHABLE-BACK-ON-KEEPS-THE-PORT-THE-COMPUTER-LISTENS-ON``).
    The port is read by ``gateway_listen_config``, the one reader of the key.
    """

    if port > 0:
        return {"outcome": "disabled", "port": port}
    return {"outcome": "disabled"}


def gateway_block_when_no_listener(
    socket_block: dict[str, Any] | None, *, root_resolved: bool
) -> dict[str, Any]:
    """The ``gateway`` block for a boot that never reached the listener (R-L1).

    Three ways to not be listening, and they are three different sentences a
    launcher has to be able to say:

    * ``error:root_unresolved`` — there is no runtime root, so there is nothing
      to open a door onto. Same word the ``auth`` and ``install`` blocks use for
      the same failure, so an operator reading ``ready`` sees one story.
    * ``disabled`` — ``remote_gateway.listen`` is off. Nobody asked for a
      listener and there is nothing wrong. This is the default, forever.
    * ``socket_unavailable`` — **the config asked for a listener and the socket
      lane is why there is none.** ``reason`` is the ``socket`` block's own
      outcome, verbatim (``disabled`` | ``lock_held_by`` | ``error:<token>``), so
      the two blocks cannot tell different stories about one boot, and ``pid`` /
      ``owner_started_at`` name the process that is holding the lane. ``host``
      and ``port`` are the config's, carried the way the ``error:*`` outcomes
      already carry them — the door the operator ASKED for, not one that opened.

    Config-off wins over socket-unavailable when both are true, and that
    ordering is deliberate: ``disabled`` is the actionable answer (turn it on),
    while ``socket_unavailable`` on a runtime nobody asked to listen would send a
    launcher chasing a lock for a door it was never told to open.

    Note that ``socket_unavailable`` can only ever ride ``ready`` and a stdio
    ``version`` reply. There is no loopback listener in this state, so no
    ``hello_ok`` exists to carry it — which is precisely why the block on
    ``ready`` has to be complete.

    """

    if not root_resolved:
        return {"outcome": "error:root_unresolved"}
    host, port = gateway_listen_config()
    if host is None:
        return _disabled_block(port)
    block = socket_block if isinstance(socket_block, dict) else {}
    pid = block.get("pid")
    started_at = block.get("owner_started_at")
    return {
        "outcome": GATEWAY_OUTCOME_SOCKET_UNAVAILABLE,
        # Always present, null when unknown, rather than absent-when-unknown:
        # this block IS the explanation, and a reader of an explanation should
        # not have to tell "the field is missing" from "the field is empty".
        "reason": str(block.get("outcome") or "unknown"),
        "pid": pid if isinstance(pid, int) else None,
        "owner_started_at": started_at if isinstance(started_at, str) else None,
        "host": host,
        "port": port,
    }
