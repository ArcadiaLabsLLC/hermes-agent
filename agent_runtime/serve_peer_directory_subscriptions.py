"""The serve's push lane for the paired-install directory: ``runtime.gateway.peers.subscribe`` / ``.changed``.

A connection registers its frame sink; each ``gateway.peer.*`` event a peer-store write emits in this
process becomes ONE ``runtime.gateway.peers.changed`` notification to every registered sink; a failed
sink is dropped; the serve's connection teardown releases the connection. The rows, the notification's
shape and the store stay in ``devices`` (:func:`agent_runtime.devices.peer_directory_change`); this
module holds only the registry and the fan-out, so the device code never imports the serve.

Registered with the peer store's listener list when this module loads, which is exactly the processes
that can have a subscriber: a CLI write that never loads it notifies no one.
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.devices import PEER_DIRECTORY_CHANGED_METHOD, add_peer_event_listener
from agent_runtime.serve_workspace_subscriptions import WorkspaceSubscriptions

__layer__ = "lanes"

__all__ = [
    "PEER_DIRECTORY_SUBSCRIPTIONS",
    "PEER_DIRECTORY_WATCH_KEY",
    "publish_peer_event",
    "release_peer_directory",
    "subscribe_peer_directory",
]

#: The one key every peer-directory subscription watches: an install has one directory, so the
#: shared per-workspace fan-out runs it under a fixed key, as the Lens feed does. A notification
#: carries the WHOLE row it is about, so a dropped frame costs one row's freshness until that row
#: next changes: no watermark, no sequence gate, no re-baseline.
PEER_DIRECTORY_WATCH_KEY = "peer_directory"

#: The process-global registry (a method handler has no server object to ask).
PEER_DIRECTORY_SUBSCRIPTIONS = WorkspaceSubscriptions(PEER_DIRECTORY_CHANGED_METHOD)


def subscribe_peer_directory(key: Any, emit: Callable[[dict], None] | None) -> bool:
    """Subscribe one connection. ``False`` when it has no push channel: refused, never registered and ignored."""

    # MUTATION: register under another key than publish_peer_event's and
    # test_a_sink_that_raises_is_dropped_and_never_fails_the_write (with five more) reddens.
    return PEER_DIRECTORY_SUBSCRIPTIONS.register(key, emit, PEER_DIRECTORY_WATCH_KEY)


def release_peer_directory(key: Any) -> None:
    """A connection left: drop its subscription, so the fan-out never writes to a dead socket."""

    PEER_DIRECTORY_SUBSCRIPTIONS.release(key)


def publish_peer_event(event_type: str, payload: dict[str, Any], *, store_root: Any = None) -> None:
    """Turn one ``gateway.peer.*`` event into a ``changed`` notification, at the write's own call site.

    Checked for subscribers first, so a runtime with no Eternia attached pays nothing for this lane:
    not a store read, not a lock. ``store_root`` is the root the write LANDED in, threaded from the
    writer (``devices.peer_directory_change``).
    """

    if not PEER_DIRECTORY_SUBSCRIPTIONS.has_subscribers():
        return
    from agent_runtime.devices import peer_directory_change

    PEER_DIRECTORY_SUBSCRIPTIONS.publish(
        PEER_DIRECTORY_WATCH_KEY, peer_directory_change(event_type, payload, store_root=store_root)
    )


add_peer_event_listener(publish_peer_event)
