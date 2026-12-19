"""Who sent a queued chat send, and where its turn answers when it runs.

Owner ruling 2026-10-10 (``docs/agent-runtime-harness/archive/busy-root-queue-2026-10-10.md``
§ "Origin"): a send that queued behind a busy root runs later, with no serve request of its
own, yet must get what a direct run of the same send gets:

- the same app-function link (``ArgvLanes._bind_launcher_link``), so the same tool set: the
  sender's own Launcher connection when it is still attached and answers ``launcher.``
  requests, else the rule a gateway turn already uses (the stdio starter, else the most
  recent local socket connection that declared it answers), else none;
- a paired-device sender hears back: the turn's frames and its ``turn_settled`` go to the
  gateway connection that sent it (the control channel excludes the gateway door), while
  that connection is still attached.

The origin is persisted on the queued entry (``chat_root_send_queue.ORIGIN_ARG``) as
``{"owner": <route owner> | "stdio" | None, "gateway": bool}``; ``owner`` is ``None`` for
a send that reached the door with no serve request (a one-shot CLI).
"""

from __future__ import annotations

import logging
import time
from typing import Any

from agent_runtime.chat_tools import (
    ORIGIN_LOCAL,
    ORIGIN_PAIRED_DEVICE,
    LauncherLink,
    answers_launcher_requests,
    refresh_app_function_tools,
)
from hermes_cli.harness_parts.serve.frames import _request_id, _request_sink, current_serve_request_id
from hermes_cli.harness_parts.serve.manifest import _is_gateway

__layer__ = "lanes"

__all__ = ["deliver_to_queued_peer", "queued_turn_link", "queued_turn_peer", "send_origin", "serve_turn_request"]

logger = logging.getLogger(__name__)

#: Session attribute: queued request id -> (the paired-device sink still owed its settle,
#: when it was remembered).
_PEERS_ATTR = "_queued_turn_settle_peers"

#: A remembered peer outlives neither its connection nor this bound: a turn that requeues,
#: or whose settle is never pushed, must not keep a detached device's sink referenced.
QUEUED_PEER_TTL_SECONDS = 3600.0


def _attached(session: Any, sink: Any) -> bool:
    lock, sinks = getattr(session, "connection_sinks_lock", None), getattr(session, "connection_sinks", None)
    if lock is None or sinks is None:
        return True  # no connection table to consult: the TTL alone bounds it
    with lock:
        return any(live is sink for live in sinks.values())


def _prune_peers(session: Any, peers: dict[str, Any], *, now: float) -> None:
    """Drop every remembered peer that detached or outlived :data:`QUEUED_PEER_TTL_SECONDS`."""

    for rid, (sink, remembered_at) in list(peers.items()):
        if now - remembered_at > QUEUED_PEER_TTL_SECONDS or not _attached(session, sink):
            peers.pop(rid, None)

def send_origin() -> dict[str, Any]:
    """The origin of the send running on this thread, from the serve request it arrived on."""

    if _request_id.get() is None:
        return {"owner": None, "gateway": False}
    sink = _request_sink.get()
    if sink is None:
        return {"owner": "stdio", "gateway": False}
    connection = getattr(sink, "_target", None)
    if getattr(connection, "key", None) is None:
        return {"owner": None, "gateway": bool(_is_gateway(connection))}
    from agent_runtime.chat_tools import caller_for_connection

    # The routing key ``connection_sinks`` is filed under (``RpcCaller.route_owner``), so
    # ``_live_sink`` finds this sender's own sink and never another caller's ``conn-N``.
    owner = caller_for_connection(connection).route_owner()
    return {"owner": owner, "gateway": bool(_is_gateway(connection))}


def serve_turn_request() -> Any:
    """The ``TurnRequest`` of the turn this thread starts, read from the serve frames it runs under.

    The serve owns its frames, so it reads them for the turn and hands the result in as the turn's
    input (the chat-turn pipeline never reaches up for them). Outside a serve request (a one-shot CLI
    process) the id is ``None`` and the origin is :func:`send_origin`'s unserved one.
    """

    from agent_runtime.chat_turn import TurnRequest

    return TurnRequest(current_serve_request_id(), send_origin())


def _origin(entry: Any) -> dict[str, Any]:
    from agent_runtime.chat_turn import ORIGIN_ARG

    value = (getattr(entry, "args", None) or {}).get(ORIGIN_ARG)
    return value if isinstance(value, dict) else {}


def _live_sink(session: Any, owner: Any) -> Any:
    if owner == "stdio":
        frames = getattr(session, "frames", None)
        return None if getattr(frames, "detached", False) else frames
    lock, sinks = getattr(session, "connection_sinks_lock", None), getattr(session, "connection_sinks", None)
    if owner is None or lock is None or sinks is None:
        return None
    with lock:
        return sinks.get(str(owner))


def _fallback_sink(session: Any) -> Any:
    answerer = getattr(session, "_gateway_turn_launcher_sink", None)
    return answerer() if callable(answerer) else None


def queued_turn_link(session: Any, entry: Any) -> LauncherLink | None:
    """The link a direct run of this send would bind, refreshed as a direct turn refreshes it."""

    origin = _origin(entry)
    if not origin:
        return None
    if origin.get("gateway"):
        sink, kind = _fallback_sink(session), ORIGIN_PAIRED_DEVICE
    else:
        owner = origin.get("owner")
        sink, kind = _live_sink(session, owner), ORIGIN_LOCAL
        if sink is None:  # the sender is gone (or never had a connection): the gateway rule
            sink = _fallback_sink(session)
        elif not answers_launcher_requests(str(owner)):
            return None  # attached and not a Launcher: a direct run binds none either
    if sink is None:
        return None
    link = LauncherLink(sink, kind)
    try:
        refresh_app_function_tools(link)
    except Exception:  # a tool list must never cost the turn
        logger.warning("launcher app-function refresh failed for a queued turn", exc_info=True)
    return link


def queued_turn_peer(session: Any, entry: Any, rid: str) -> Any:
    """The paired-device sink this queued turn answers, remembered for its settle; else ``None``."""

    origin = _origin(entry)
    if not origin.get("gateway"):
        return None
    sink = _live_sink(session, origin.get("owner"))
    if sink is not None:
        peers = getattr(session, _PEERS_ATTR, None)
        if peers is None:
            peers = {}
            setattr(session, _PEERS_ATTR, peers)
        now = time.monotonic()
        _prune_peers(session, peers, now=now)
        peers[rid] = (sink, now)
    return sink


def deliver_to_queued_peer(session: Any, frame: dict[str, Any]) -> int:
    """A queued turn's ``turn_settled`` to the paired device that sent it: once, first push."""

    peers = getattr(session, _PEERS_ATTR, None)
    if not peers:
        return 0
    _prune_peers(session, peers, now=time.monotonic())
    remembered = peers.pop(str(frame.get("request_id") or ""), None)
    sink = remembered[0] if remembered else None
    if sink is None:
        return 0
    try:
        sink.emit(frame)
    except Exception:
        return 0
    return 1
