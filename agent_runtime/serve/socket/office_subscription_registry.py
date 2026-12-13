"""Which connections are subscribed to which workspaces: registration, replacement and release.

One job: the registry of office subscriptions on the hub the serve loop binds. What a frame becomes
on the wire is ``office_frame_feed`` (whole-frame legacy); the vocabulary is
``office_subscription_envelope``.

Why a second subscribe REPLACES rather than being refused
---------------------------------------------------------
Registering and answering in one call is what makes the baseline honest, and it
has one consequence that was not thought through when the lane landed: by the
time the client has PARSED the reply the subscription already exists. A client
that reads the baseline and finds it unusable — a truncated projection, an
unreadable watermark, a workspace id it did not ask for — is right to refuse it
rather than fold a knowingly-partial office as authoritative. But refusing left
a live subscription it would never fold against, and the old
``already_subscribed`` answer meant a retry on the same connection could not
reclaim it. Short of dropping the connection, the runtime could not take that
subscriber back.

So a second subscribe for the same ``(connection, workspace)`` now TEARS DOWN
the existing registration and installs a fresh sink at a fresh baseline. The
stuck subscription stops being a state that can exist, because the cure for a
bad baseline is the same call that produced it. The refusal it replaces existed
only to stop a subscriber leaking per retry, and replacement prevents that leak
by the same mechanism — one key, one subscription — while being useful rather
than merely safe.

It is not free, and it must not look free
-----------------------------------------
:meth:`StreamHub.subscribe` restarts the producer on purpose, so every OTHER
subscriber attached to that hub pays a fresh full core when this connection
re-baselines. Under the old refusal a redundant subscribe cost nothing at all —
the hub declined the duplicate key before it ever bumped a generation — so this
is a real new cost on the path a confused client takes repeatedly. (It is one
restart and not two: the teardown below stops a producer without starting one,
and the re-subscribe starts the single new generation any first subscribe would
have started. What changed is that a REDUNDANT subscribe went from free to
costing exactly what a first one costs.)

That is why a replacement is a RECEIPT rather than a silent success: the reply
carries ``replaced`` and a bound service log is told. A client in a retry loop
taxing the whole room is something an operator must be able to see in the log
and the client must be able to see in its own answer. The one shape this
program keeps refusing to ship is the cost nobody is billed for.

Giving a subscription back without dropping the connection
----------------------------------------------------------
:meth:`OfficeSubscriptions.release_one` is the other half. ``release`` sweeps a
DEPARTING connection and is the disconnect path's; a client that merely gave up
on a workspace, or navigated away from it, needs to hand one subscription back
while keeping the socket it is still using for everything else. Releasing
something already released answers False rather than raising, because that is
precisely what a recovering client does and an error there would make recovery
indistinguishable from a fault.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from agent_runtime.serve.socket.office_frame_feed import (
    OFFICE_FOLD_ENTITIES,
    log_office_attach,
    office_drop_handler,
    office_patch_sink,
)
from agent_runtime.serve.socket.office_subscription_envelope import (
    BASELINE_UNAVAILABLE,  # noqa: F401 — the vocabulary's third member, read through the door
    NO_PUSH_LANE,
    PUSH_LANE_DRAINING,
    SUBSCRIBE_REASON_ABSENT,
    SubscribeOutcome,
    office_subscription_key,
)

__layer__ = "lanes"


class OfficeSubscriptions:
    """Which connections are subscribed to which workspaces, and the teardown.

    Process-global by the same reasoning as ``serve_rpc._METHODS``: a method
    handler is reached through a module-level registry and has no server object
    to ask, and threading a hub through :class:`~agent_runtime.serve.rpc.serve_rpc.
    RpcContext` would put a server-wide service on a per-request value that is
    documented as answering WHO called.

    The hub arrives as a FACTORY, not an instance. ``serve.py`` builds its hub
    lazily on first use and can close and replace it across a drain, so a
    captured instance would go stale exactly when a client reconnects.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hub_factory: Callable[[], Any] | None = None
        #: connection key -> the hub keys it owns. The hub is the authority on
        #: whether a subscription is live; this is only the index the release
        #: path needs, and it is pruned in the same breath as the hub call.
        self._owned: dict[str, set[str]] = {}
        #: hub key -> what THAT subscription declared it can fold. Keyed by hub
        #: key rather than by connection because two workspaces on one socket are
        #: two subscriptions and each is entitled to its own answer; the shared
        #: producer intersects over all of them either way.
        #:
        #: A key absent from here is a subscription that declared nothing, and
        #: :meth:`declarations` resolves it to :data:`OFFICE_FOLD_ENTITIES` —
        #: fail-open, so a client that has never heard of the param keeps
        #: today's wire exactly.
        self._declared: dict[str, frozenset[str]] = {}
        #: Where a re-baseline is BILLED. Optional because this registry is
        #: process-global and reachable from a runtime that has no service log
        #: (a test, a stdio probe); ``None`` means the receipt still reaches the
        #: client on its reply, just not an operator's tail.
        self._log: Callable[[dict[str, Any]], None] | None = None
        #: ``serve.py``'s ``_accepted_fold_entities``, when one was bound. The
        #: room spans both lanes and only serve.py can see both tables, so this
        #: is borrowed rather than re-derived — see :meth:`bind`.
        self._accepted: Callable[[], Any] | None = None

    # ── wiring ──────────────────────────────────────────────────────────────

    def bind(
        self,
        hub_factory: Callable[[], Any] | None,
        *,
        log: Callable[[dict[str, Any]], None] | None = None,
        accepted_fold_entities: Callable[[], Any] | None = None,
    ) -> None:
        """Point the lane at a hub factory, and optionally at a service log.

        ``log`` rides ``bind`` rather than being a constructor argument for the
        same reason the hub does: this object outlives any one serve loop, and
        the log it should write to belongs to whichever loop is currently
        running. Unbinding clears it, so a stopped loop's sink cannot be handed
        a line by the next one.

        ``accepted_fold_entities`` is ``serve.py``'s own
        ``_accepted_fold_entities``, and it is what makes a restart-free rejoin
        decidable HERE. The registry knows what each office subscription
        declared, but the room is BOTH LANES — the socket stream lane's
        declaration table lives in a serve-loop closure and is not reachable
        from a process-global registry. Passing the derivation in (rather than
        re-implementing half of it) keeps one authority for what the room
        accepts, which is the property the office lane already lost once by
        reading only one of the two tables.

        Absent — a test, a stdio probe — the lane simply keeps restarting on
        every join, i.e. today's behaviour. A missing probe must degrade to
        correct-and-expensive, never to cheap-and-wrong.
        """

        with self._lock:
            self._hub_factory = hub_factory
            self._log = log if hub_factory is not None else None
            self._accepted = accepted_fold_entities if hub_factory is not None else None
            if hub_factory is None:
                self._owned.clear()
                self._declared.clear()

    def bound(self) -> bool:
        with self._lock:
            return self._hub_factory is not None

    def service_log(self) -> Callable[[dict[str, Any]], None] | None:
        """The running serve loop's log sink, or None when nothing is bound.

        Exposed for the ONE refusal the handler decides before it ever reaches
        :meth:`subscribe` — an unreadable event log (:data:`BASELINE_UNAVAILABLE`).
        The registry writes its own receipts from inside the lock, but a refusal
        that never gets that far still has to be attributable: an operator seeing
        clients fail to subscribe needs the platform error class that caused it,
        and that class is discarded by the time the reply is on the wire.

        Read through the lock, and cleared by ``bind(None)`` like ``_log``
        itself, so a stopped loop's sink can never be handed a line.
        """

        with self._lock:
            return self._log

    # ── the lane ────────────────────────────────────────────────────────────

    def subscribe(
        self,
        *,
        connection_key: str | None,
        workspace_id: str,
        baseline_offset: int,
        emit: Callable[[dict[str, Any]], None],
        fold_entities: frozenset[str] | None = None,
        reason: str | None = None,
    ) -> SubscribeOutcome:
        """Register one subscription, REPLACING this connection's existing one.

        ``fold_entities`` is what THIS client says it can fold; ``None`` (said nothing) resolves to
        :data:`OFFICE_FOLD_ENTITIES`, and must stay distinct from "said empty". ``reason`` is the
        client's own resubscribe cause, stamped on the receipt only: evidence, never authority.

        A falsy outcome (never a raise) means no hub is bound (:data:`NO_PUSH_LANE`) or the bound hub
        is stopping (:data:`PUSH_LANE_DRAINING`); their cures are opposites (give up on pushes /
        reconnect and ask again), so the registry names them rather than leaving the handler to guess.
        """

        with self._lock:
            factory = self._hub_factory
            log = self._log
            accepted_probe = self._accepted
        hub = factory() if factory is not None else None
        if hub is None:
            return SubscribeOutcome(False, reason=NO_PUSH_LANE)
        key = office_subscription_key(connection_key, workspace_id)
        owner = str(connection_key or "stdio")
        declared = fold_entities if fold_entities is not None else OFFICE_FOLD_ENTITIES
        # Decided BEFORE the teardown and before this declaration is recorded, so the joiner
        # cannot answer its own question.
        restart_producer = self._join_needs_restart(hub, accepted_probe, declared)
        # The old registration goes FIRST (the hub refuses a duplicate key, so there is no atomic
        # swap). Safe because the caller holds ``office_lock`` across projection, watermark and
        # this call: no office write lands in the window the teardown opens.
        try:
            replaced = bool(hub.unsubscribe(key))
        except Exception:
            # A teardown that raised must not turn a re-baseline into a handler error.
            replaced = False
        # Recorded BEFORE ``hub.subscribe`` and under the lock: that call starts a producer thread
        # that asks :meth:`declarations` what it may promote, so a later write would race it.
        with self._lock:
            self._owned.setdefault(owner, set()).add(key)
            if fold_entities is None:
                self._declared.pop(key, None)
            else:
                self._declared[key] = frozenset(fold_entities)
        generation_before = self._generation(hub, default=-1)
        if not hub.subscribe(
            key,
            sink=office_patch_sink(workspace_id=workspace_id, baseline_offset=baseline_offset, emit=emit),
            on_drop=office_drop_handler(workspace_id=workspace_id, emit=emit),
            restart_producer=restart_producer,
            # The SAME value :meth:`declarations` contributes to the room.
            declared=declared,
        ):
            # The hub is stopping. ``replaced`` rides out: the teardown ran, so the client no
            # longer holds its old lane. The index loses the key in the same breath.
            self._forget(connection_key, key)
            return SubscribeOutcome(False, replaced=replaced, reason=PUSH_LANE_DRAINING)
        # What the hub ACTUALLY did (the teardown can empty the room and force a restart whatever
        # was asked), so the receipt never reports the request instead of the cost.
        restarted = self._generation(hub, default=generation_before) != generation_before
        reason = reason or SUBSCRIBE_REASON_ABSENT
        log_office_attach(
            connection=owner,
            workspace_id=workspace_id,
            baseline_offset=int(baseline_offset or 0),
            reason=reason,
            replaced=bool(replaced),
            producer_restarted=restarted,
        )
        if replaced and log is not None:
            try:
                log(
                    {
                        "event": "serve_office_subscription_rebaselined",
                        "connection": owner,
                        "workspace_id": workspace_id,
                        "key": key,
                        "baseline_offset": int(baseline_offset or 0),
                        "reason": reason,
                        "producer_restarted": restarted,
                    }
                )
            except Exception:
                pass  # a receipt must never fail the subscribe it describes
        return SubscribeOutcome(True, replaced=replaced)

    @staticmethod
    def _generation(hub: Any, *, default: int) -> int:
        try:
            return int(hub.stats().get("generation") or 0)
        except Exception:
            return default

    @staticmethod
    def _join_needs_restart(hub: Any, accepted_probe: Callable[[], Any] | None, declared: Any) -> bool:
        """Whether this join must restart the shared producer (office fold-promotion plan O-H5).

        ``StreamHub.subscribe`` restarts by contract so a late joiner opens on a hydrate this lane
        throws away. Skipping is safe only when a producer is running and the joiner's declaration
        is a superset of the accepted set in force (the join cannot narrow what the room may
        promote). A departed subscriber makes the reading wider, which only makes the test
        stricter; any failure to read it restarts (correct-and-expensive, never cheap-and-wrong).
        """

        if accepted_probe is None:
            return True
        try:
            in_force = frozenset(accepted_probe())
            producer_live = bool(hub.stats().get("producer_running"))
        except Exception:
            return True
        return not (producer_live and frozenset(declared) >= in_force)

    def _forget(self, connection_key: str | None, key: str) -> None:
        """Drop one key from the index only. Never touches the hub."""

        owner = str(connection_key or "stdio")
        with self._lock:
            # The declaration goes unconditionally, even when the index has no
            # such owner: a declaration outliving its subscription would narrow
            # (or widen) the room's intersection on behalf of a client that is
            # no longer in it.
            self._declared.pop(key, None)
            owned = self._owned.get(owner)
            if owned is None:
                return
            owned.discard(key)
            if not owned:
                self._owned.pop(owner, None)

    def release_one(self, connection_key: str | None, workspace_id: str) -> bool:
        """Give ONE workspace's subscription back, keeping the connection.

        ``release`` is the disconnect sweep and takes everything a departing
        connection owns. This is the opposite situation: the client is still
        here and still talking, it has simply stopped caring about one
        workspace — it navigated away, or it refused a baseline it could not
        use. Without this the only way to stop a push lane was to drop the
        socket carrying every other call too.

        The answer is the HUB's, not the index's. A key sitting in ``_owned``
        that the hub no longer holds is a bookkeeping error, and reporting it as
        a successful release would hide the one leak this whole registry exists
        to make visible. False therefore means "nothing was live here" — an
        answer, not a fault, because a client recovering from a half-finished
        subscribe releases what it is not sure it holds.
        """

        key = office_subscription_key(connection_key, workspace_id)
        # Pruned FIRST and unconditionally: whatever the hub says, this
        # connection is no longer claiming the key, and an index that outlived
        # the claim would have the disconnect sweep chase a phantom.
        self._forget(connection_key, key)
        with self._lock:
            factory = self._hub_factory
        hub = factory() if factory is not None else None
        if hub is None:
            return False
        try:
            return bool(hub.unsubscribe(key))
        except Exception:
            return False

    def declarations(self) -> list[frozenset[str]]:
        """What each LIVE office subscription declared it can fold.

        A list rather than a set, because the consumer (``serve.py``'s
        ``_accepted_fold_entities``) intersects a SEQUENCE of per-subscriber
        declarations, and an empty sequence is meaningfully different from one
        entry: no office subscriber at all must leave the room exactly as it
        was, contributing nothing to narrow OR to widen.

        PER-CLIENT since 2026-08-16. This returned the server-side constant for
        every subscription, which was the only answer available while nothing
        asked the client — and it is precisely why a widened launcher could never
        have its lifecycle rows promoted on this lane: the room's intersection
        could not contain a token the server never heard. A subscription that
        declared nothing still contributes :data:`OFFICE_FOLD_ENTITIES`, so a
        room of un-updated clients intersects to exactly today's set.
        """

        with self._lock:
            return [
                self._declared.get(key, OFFICE_FOLD_ENTITIES)
                for keys in self._owned.values()
                for key in keys
            ]

    def release(self, connection_key: str | None) -> int:
        """Drop every office subscription this connection owns. Returns a count.

        Called from ``serve.py``'s ``_release_subscription``, which already
        unsubscribes the STREAM lane's bare key. The office keys are namespaced
        away from that one, so neither release can take the other's
        subscription — and a connection that never subscribed here costs one
        dictionary lookup.
        """

        owner = str(connection_key or "stdio")
        with self._lock:
            keys = self._owned.pop(owner, set())
            for key in keys:
                self._declared.pop(key, None)
            factory = self._hub_factory
        if not keys:
            return 0
        hub = factory() if factory is not None else None
        released = 0
        for key in keys:
            if hub is None:
                continue
            try:
                if hub.unsubscribe(key):
                    released += 1
            except Exception:
                # Teardown never raises into a disconnect path: the client is
                # already gone and the hub's own accounting has the truth.
                pass
        return released

    def owned_keys(self, connection_key: str | None) -> set[str]:
        with self._lock:
            return set(self._owned.get(str(connection_key or "stdio"), set()))


#: The process's registry. One per runtime, like the method table beside it.
OFFICE_SUBSCRIPTIONS = OfficeSubscriptions()
