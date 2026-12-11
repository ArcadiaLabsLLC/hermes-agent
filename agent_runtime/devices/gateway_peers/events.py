"""Peer-store events: telling the event log and this process's listeners that the peer stores changed.

Every write door emits its own event from its OWN process (the ``realm_sync`` precedent): a CLI ``peers join``
beside a running serve advances the EventLog watermark, and the serve's stream picks it up with no restart. The
revision memo has ONE job left: a write that emitted NOTHING (an editor on ``peers.json``, a build that predates
S2c). It is a stat taken on reads that were happening anyway, never a timer.

Both pieces of process state live on one object, :data:`PEER_EVENTS`, declared through ``process_state``:

* the listeners: who hears a peer event besides the EventLog, called at the SAME site the event is appended.
  The serve's push lane registers ``serve_peer_directory_subscriptions.publish_peer_event`` when it loads; a CLI process
  registers nothing and notifies no one. A list rather than an import, because a credential store must not
  depend on the serve's RPC surface.
* the revision this process last saw per store root. Not a cache of CONTENT (the files are re-read every
  time), only of "what revision had this process seen".
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from agent_runtime.vocabulary import register_process_state

from .models import PEER_EVENT_UPDATED, peer_cache_path, peer_store_path

__layer__ = "stores"

__all__ = [
    "PEER_EVENTS",
    "PeerEvents",
    "_emit_peer_event",
    "_note_write",
    "add_peer_event_listener",
    "note_peer_store_read",
    "peer_store_revision",
]


def peer_store_revision(store_root: Path | str) -> tuple[int, int]:
    """``(trust_mtime_ns, cache_mtime_ns)``; ``0`` for a file that is absent.

    Modification time and not a hash, deliberately: this question is asked on every gateway hello and every
    peer call, and hashing two files on that path would put I/O proportional to store size on the handshake.
    """

    def _mtime(path: Path) -> int:
        try:
            return int(path.stat().st_mtime_ns)
        except OSError:
            return 0

    return _mtime(peer_store_path(store_root)), _mtime(peer_cache_path(store_root))


class PeerEvents:
    """One process's peer-event listeners and the peer-store revision it last saw, per store root."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: list[Callable[..., None]] = []
        self._seen: dict[str, tuple[int, int]] = {}

    def add_listener(self, listener: Callable[..., None]) -> None:
        """Register *listener* for ``(event_type, payload, *, store_root)``; idempotent."""

        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def forget_revisions(self) -> None:
        """Back to a fresh process's state: no baseline seen. The listeners stay: they are registered once, when
        the module that owns each loads, and a reset that dropped them would silence that module for good."""

        with self._lock:
            self._seen.clear()

    def note_read(self, store_root: Path | str) -> None:
        """Record the revision this process is reading, and emit once if it is new.

        A FRESH process seeds on its first read and emits nothing: it has no baseline, so "this changed" is not a
        claim it can make. A long-lived process (the serve, which reads on every hello, every ``peer.*`` call and
        every connections frame) is therefore the one that notices, which is exactly the process a stream
        consumer is attached to.
        """

        key = str(Path(store_root))
        revision = peer_store_revision(store_root)
        with self._lock:
            previous = self._seen.get(key)
            self._seen[key] = revision
        if previous is None or previous == revision:
            return
        store = "trust" if previous[0] != revision[0] else "cache"
        self.emit(
            PEER_EVENT_UPDATED,
            {"store": store, "change": "external_write", "store_revision": list(revision)},
            store_root=store_root,
        )

    def note_write(self, store_root: Path | str) -> None:
        """Adopt the revision THIS process just wrote, so it never reports itself."""

        revision = peer_store_revision(store_root)
        with self._lock:
            self._seen[str(Path(store_root))] = revision

    def emit(self, event_type: str, payload: dict[str, Any], *, store_root: Path | str | None = None) -> None:
        """Append one ``gateway.peer.*`` event from THIS process, then tell the listeners. Best effort.

        ``store_root`` is the root that was actually WRITTEN, threaded from the caller rather than re-derived:
        several roots coexist on this machine, and a notification that resolved its own root could describe a
        different store from the one the write landed in. The EventLog append is per-process, not per-root.

        The stream/read-model pipeline is watermark-gated on the EventLog, so a store write that emits nothing
        is invisible to every consumer until an unrelated event advances the offset. The SAME call site feeds
        the listeners (Eternia's push lane), so the two lanes cannot disagree about WHEN something changed.

        **Never a secret, an endpoint or a roster body.** Ids and counts only.
        """

        from agent_runtime.store import EventLog
        from agent_runtime.store import emit_store_event

        from .models import PEER_EVENT_NULLABLE_KEYS

        # The one store-event rule: None dropped, except the schema's nullable keys.
        emit_store_event(EventLog(), event_type, payload, domain="gateway_peers", keep_none=PEER_EVENT_NULLABLE_KEYS)
        with self._lock:
            listeners = tuple(self._listeners)
        for listener in listeners:
            try:
                listener(event_type, dict(payload), store_root=store_root)
            except Exception:  # a notification is never the mutation
                pass


#: The process's one peer-event state.
PEER_EVENTS = PeerEvents()
register_process_state(__name__, PEER_EVENTS.forget_revisions, holds=("PEER_EVENTS",))


def add_peer_event_listener(listener: Callable[..., None]) -> None:
    """Register *listener* for ``(event_type, payload, *, store_root)``; idempotent."""

    PEER_EVENTS.add_listener(listener)


def note_peer_store_read(store_root: Path | str) -> None:
    """Record the revision this process is reading, and emit ``gateway.peer.updated`` once if it is new."""

    PEER_EVENTS.note_read(store_root)


def _note_write(store_root: Path | str) -> None:
    PEER_EVENTS.note_write(store_root)


def _emit_peer_event(event_type: str, payload: dict[str, Any], *, store_root: Path | str | None = None) -> None:
    PEER_EVENTS.emit(event_type, payload, store_root=store_root)
