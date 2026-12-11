"""Per-workspace push to this serve's own connected clients: subscribe, then ``changed``.

The shape is ``runtime.gateway.peers.subscribe`` / ``.changed``'s
(:mod:`agent_runtime.serve_peer_directory_subscriptions`): a connection registers its frame sink, a
store change fans one JSON-RPC notification out to every registered sink, a failed sink is
dropped, and the serve's connection teardown releases the connection (``release_all``). What
this adds is the WORKSPACE: a subscription names the workspace it watches, and a change is
written only to connections watching that workspace.

A notification carries ids, counters and states, never message text: it tells a client WHAT
moved so it reads the thing once, instead of asking every few seconds whether anything did.

Two feeds ride it:

* :data:`DISCUSSION_SUBSCRIPTIONS` — ``runtime.discussion.changed`` (row
  RT-FU-HERMES-TELLS-A-CONNECTED-ETERNIA-WHEN-A-WORKSPACES-DISCUSSION-CHANGES), published by
  ``discussions.service.DiscussionService``.
* :data:`PERSONA_INSTANCE_SUBSCRIPTIONS` — ``runtime.persona.instance.changed`` (row
  RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE).
* :data:`LENS_SUBSCRIPTIONS` — ``runtime.lens.changed`` (row
  RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME), published by ``lens_push``. The Lens is
  one store, so every subscription watches the one key :data:`LENS_WATCH_KEY`.
* :data:`DISPATCH_DELIVERY_SUBSCRIPTIONS` — ``runtime.operator.channel.deliveries.changed`` (row
  RT-PKG-ETERNIA-HEARS-WHEN-AN-OPERATOR-CHANNELS-DELIVERIES-CHANGE-WITHOUT-THE-FRAME), published by
  ``dispatch_delivery.forge.forge_delivery_turn``. Every agent's channel is watched at once, under
  :data:`DISPATCH_DELIVERY_WATCH_KEY`.
* :data:`LIST_SUBSCRIPTIONS` — ``runtime.lists.changed`` (rows
  RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME,
  RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME,
  RT-PKG-ETERNIA-HEARS-WHEN-A-NEW-CHAT-IS-LISTED-WITHOUT-THE-FRAME), published by
  ``serve.list_changes``. One feed for every list, under :data:`LIST_WATCH_KEY`.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Mapping

__layer__ = "lanes"

__all__ = [
    "CHAT_APPROVAL_SUBSCRIPTIONS",
    "DISCUSSION_CHANGED_METHOD",
    "DISCUSSION_SUBSCRIPTIONS",
    "DISPATCH_DELIVERIES_CHANGED_METHOD",
    "DISPATCH_DELIVERY_SUBSCRIPTIONS",
    "DISPATCH_DELIVERY_WATCH_KEY",
    "LENS_CHANGED_METHOD",
    "LENS_SUBSCRIPTIONS",
    "LENS_WATCH_KEY",
    "LISTS_CHANGED_METHOD",
    "LIST_SUBSCRIPTIONS",
    "LIST_WATCH_KEY",
    "PERSONA_INSTANCE_CHANGED_METHOD",
    "PERSONA_INSTANCE_SUBSCRIPTIONS",
    "WorkspaceSubscriptions",
    "release_all",
]

DISCUSSION_CHANGED_METHOD = "runtime.discussion.changed"
PERSONA_INSTANCE_CHANGED_METHOD = "runtime.persona.instance.changed"
LENS_CHANGED_METHOD = "runtime.lens.changed"
LENS_WATCH_KEY = "lens"
DISPATCH_DELIVERIES_CHANGED_METHOD = "runtime.operator.channel.deliveries.changed"
DISPATCH_DELIVERY_WATCH_KEY = "operator_channels"
LISTS_CHANGED_METHOD = "runtime.lists.changed"
LIST_WATCH_KEY = "lists"

#: A subscription's own test of one change's facts (e.g. a run's account scope); ``None`` takes all.
Accepts = Callable[[Mapping[str, Any]], bool]


class WorkspaceSubscriptions:
    """Which connections watch which workspaces, for one notification method."""

    def __init__(self, method: str) -> None:
        self.method = method
        self._lock = threading.Lock()
        #: connection key -> (its frame sink, workspace id -> that subscription's filter)
        self._subs: dict[str, tuple[Callable[[dict], None], dict[str, Accepts | None]]] = {}

    def register(self, key: Any, emit: Callable[[dict], None] | None, workspace_id: str,
                 accepts: Accepts | None = None) -> bool:
        """Watch one more workspace on this connection. ``False`` when it has no push channel."""

        if emit is None or key is None:
            return False
        with self._lock:
            _sink, watched = self._subs.get(str(key), (emit, {}))
            watched[workspace_id] = accepts
            self._subs[str(key)] = (emit, watched)
        return True

    def unwatch(self, key: Any, workspace_id: str) -> None:
        if key is None:
            return
        with self._lock:
            entry = self._subs.get(str(key))
            if entry is None:
                return
            watched = entry[1]
            watched.pop(workspace_id, None)
            if not watched:
                self._subs.pop(str(key), None)

    def release(self, key: Any) -> None:
        if key is None:
            return
        with self._lock:
            self._subs.pop(str(key), None)

    def has_subscribers(self) -> bool:
        with self._lock:
            return bool(self._subs)

    def watching(self, workspace_id: str) -> bool:
        """Whether any connection watches ``workspace_id``: a publisher with none to tell reads nothing."""

        with self._lock:
            return any(workspace_id in watched for _sink, watched in self._subs.values())

    def publish(self, workspace_id: str, params: dict[str, Any], facts: Mapping[str, Any] | None = None) -> int:
        """Write one notification to every connection watching ``workspace_id`` whose filter takes ``facts``.

        A sink that raises is dropped and the failure swallowed: the store write this reports on has
        already happened, and a dead socket must not undo it."""

        with self._lock:
            targets = [(key, emit, watched[workspace_id]) for key, (emit, watched) in self._subs.items()
                       if workspace_id in watched]
        frame = {"jsonrpc": "2.0", "method": self.method, "params": params}
        delivered, dead = 0, []
        for key, emit, accepts in targets:
            if accepts is not None and not accepts(facts or {}):
                continue
            try:
                emit(frame)
                delivered += 1
            except Exception:  # health: allow BLE001 -- a sink is any transport's writer; a failed one is dropped
                dead.append(key)
        if dead:
            with self._lock:
                for key in dead:
                    self._subs.pop(key, None)
        return delivered


DISCUSSION_SUBSCRIPTIONS = WorkspaceSubscriptions(DISCUSSION_CHANGED_METHOD)
PERSONA_INSTANCE_SUBSCRIPTIONS = WorkspaceSubscriptions(PERSONA_INSTANCE_CHANGED_METHOD)
CHAT_APPROVAL_SUBSCRIPTIONS = WorkspaceSubscriptions("runtime.operator.conversation.approvals.changed")
LENS_SUBSCRIPTIONS = WorkspaceSubscriptions(LENS_CHANGED_METHOD)
DISPATCH_DELIVERY_SUBSCRIPTIONS = WorkspaceSubscriptions(DISPATCH_DELIVERIES_CHANGED_METHOD)
LIST_SUBSCRIPTIONS = WorkspaceSubscriptions(LISTS_CHANGED_METHOD)
_ALL = (DISCUSSION_SUBSCRIPTIONS, PERSONA_INSTANCE_SUBSCRIPTIONS, CHAT_APPROVAL_SUBSCRIPTIONS, LENS_SUBSCRIPTIONS,
        DISPATCH_DELIVERY_SUBSCRIPTIONS, LIST_SUBSCRIPTIONS)


def release_all(key: Any) -> None:
    """A connection left: drop it from every per-workspace feed."""

    for subscriptions in _ALL:
        subscriptions.release(key)
