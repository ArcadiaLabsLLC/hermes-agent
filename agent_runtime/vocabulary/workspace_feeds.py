"""Per-workspace push feeds: a connection subscribes to a workspace, a change is written to the connections watching it.

One :class:`WorkspaceSubscriptions` is one notification method's feed: a connection registers its frame sink and the
workspaces it watches, a store change fans one JSON-RPC notification out to every sink watching that workspace, a
failed sink is dropped, and the serve's connection teardown releases the connection. The feed is stdlib only, so the
feature that writes a change owns its feed and publishes into it, and the serve (above) subscribes connections to it
(``agent_runtime.serve.socket.serve_workspace_subscriptions``).
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Mapping

__layer__ = "models"

__all__ = ["Accepts", "ACCOUNT_WATCH", "WorkspaceSubscriptions"]

#: The key of a subscription to every workspace its account reads: a publisher that serves one tells it here too.
ACCOUNT_WATCH = ""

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
                 accepts: Accepts | None = None, *, most: int | None = None) -> bool:
        """Watch one more workspace on this connection. ``False`` when it has no push channel. A connection keeps
        its *most* latest watches (``None``: all); the one watched longest ago goes first."""

        if emit is None or key is None:
            return False
        with self._lock:
            _sink, watched = self._subs.get(str(key), (emit, {}))
            watched.pop(workspace_id, None)
            watched[workspace_id] = accepts
            # MUTATION: drop this loop and test_office_watch_before_the_office's made-up ids are all kept.
            while most is not None and len(watched) > most:
                watched.pop(next(iter(watched)))
            self._subs[str(key)] = (emit, watched)
        return True

    def unwatch(self, key: Any, workspace_id: str, *, expected: Accepts | None = None) -> bool:
        """Stop watching one workspace on this connection; whether it was watching it."""

        if key is None:
            return False
        with self._lock:
            entry = self._subs.get(str(key))
            if entry is None:
                return False
            watched = entry[1]
            if expected is not None and watched.get(workspace_id) is not expected:
                return False
            was_watching = workspace_id in watched
            watched.pop(workspace_id, None)
            if not watched:
                self._subs.pop(str(key), None)
            return was_watching

    def watches(self, key: Any, workspace_id: str) -> bool:
        """Whether this connection already watches ``workspace_id``."""

        if key is None:
            return False
        with self._lock:
            entry = self._subs.get(str(key))
            return entry is not None and workspace_id in entry[1]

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

    def filters(self) -> list[Accepts | None]:
        """Every subscription's filter, as it stands now."""

        with self._lock:
            return [accepts for _sink, watched in self._subs.values() for accepts in watched.values()]

    def frame(self, params: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "method": self.method, "params": params}

    def send(self, key: Any, workspace_id: str, expected: Accepts, frame: dict[str, Any]) -> bool:
        """Write one notification to one connection while *expected* is still its watch of the workspace."""

        with self._lock:
            sink, watched = self._subs.get(str(key), (None, {}))
            if sink is None or watched.get(workspace_id) is not expected:
                return False
        try:
            sink(frame)
            return True
        except Exception:  # health: allow BLE001 -- a sink is any transport's writer; a failed one is dropped
            with self._lock:
                if (current := self._subs.get(str(key))) and current[0] is sink:
                    self._subs.pop(str(key), None)
            return False

    def publish(self, workspace_id: str, params: dict[str, Any], facts: Mapping[str, Any] | None = None) -> int:
        """Write one notification to every connection watching ``workspace_id`` whose filter takes ``facts``.

        A sink that raises is dropped and the failure swallowed: the store write this reports on has
        already happened, and a dead socket must not undo it."""

        with self._lock:
            targets = [(key, emit, watched[workspace_id]) for key, (emit, watched) in self._subs.items()
                       if workspace_id in watched]
        frame = self.frame(params)
        delivered, dead = 0, []
        for key, emit, accepts in targets:
            try:
                if accepts is not None and not accepts(facts or {}):
                    continue
                with self._lock:
                    current = self._subs.get(key)
                    if (current is None or current[0] is not emit or workspace_id not in current[1]
                            or current[1][workspace_id] is not accepts):
                        continue
                emit(frame)
                delivered += 1
            except Exception:  # health: allow BLE001 -- a sink is any transport's writer; a failed one is dropped
                dead.append((key, emit, accepts))
        if dead:
            with self._lock:
                for key, emit, accepts in dead:
                    current = self._subs.get(key)
                    if current and current[0] is emit and current[1].get(workspace_id) is accepts:
                        self._subs.pop(key, None)
        return delivered
