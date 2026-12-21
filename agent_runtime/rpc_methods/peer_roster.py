"""Who is on a paired install: asked over the peer call on this install's behalf, cached, then answered.

``runtime.gateway.peers.roster`` (``gateway_peers``) is the caller. ``peer.roster.list`` is a PEER method, so only
this install (a peer of the far one) can ask it; Eternia holds a device credential and asks its own install instead. The answer lands in the
peer cache BEFORE it is returned, so the ``changed`` notification the cache write emits and the reply describe the
same roster.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import Refusal, iso_stamp

__layer__ = "lanes"

__all__ = ["RosterRefused", "fetch_peer_roster"]


class RosterRefused(Refusal):
    """The roster was not fetched: ``message`` for a person, ``data`` (``reason`` first) for a client; ``-32000``."""

    code = "unavailable"

    def __init__(self, message: str, data: dict[str, Any]) -> None:
        super().__init__(message)
        self.message = message
        self.data = data
        self.reason = data["reason"]


def fetch_peer_roster(install: str) -> dict[str, Any]:
    """Ask the paired install ``install`` (a ref or an install id) who is on it, and cache the answer.

    Returns ``{contract, install: {install_id, display_name}, workspace_id, count, truncated, roster, fetched_at}``.
    Raises :class:`RosterRefused` for a ref that names no usable install (``reason`` and any ``candidates``) and for
    a far install that refused or could not be reached (its own ``reason`` and the ``install_id``): an empty roster
    over an unmade call would be the most misleading answer available.
    """

    # Read through the door at call time: a name is resolved from its module on every read.
    from agent_runtime.devices import (
        PEER_DIRECTORY_CONTRACT,
        TargetRefusal,
        cache_peer_roster,
        peer_store_root,
        resolve_install_ref,
    )
    from agent_runtime.vocabulary import call_peer_method

    root = peer_store_root()
    resolved = resolve_install_ref(root, install)
    if isinstance(resolved, TargetRefusal):
        data: dict[str, Any] = {"reason": resolved.reason}
        if resolved.candidates:
            data["candidates"] = list(resolved.candidates)
        raise RosterRefused(resolved.message, data)

    outcome = call_peer_method(root, resolved.peer_install_id, "peer.roster.list", {})
    refusal = outcome.get("refusal")
    if refusal:
        raise RosterRefused(
            str(refusal.get("message") or refusal.get("reason")),
            {"reason": str(refusal.get("reason")), "install_id": resolved.peer_install_id},
        )

    result = outcome.get("result") or {}
    rows = [row for row in (result.get("rows") or []) if isinstance(row, dict)]
    # MUTATION: drop this write and test_the_roster_fetch_notifies_subscribers_with_the_cached_roster reddens.
    cache_peer_roster(root, resolved.peer_install_id, workspace_id=result.get("workspace_id"), rows=rows)
    return {
        "contract": PEER_DIRECTORY_CONTRACT,
        "install": {"install_id": resolved.peer_install_id, "display_name": resolved.display_name},
        "workspace_id": result.get("workspace_id"),
        "count": len(rows),
        "truncated": bool(result.get("truncated")),
        "roster": rows,
        "fetched_at": iso_stamp(None),
    }
