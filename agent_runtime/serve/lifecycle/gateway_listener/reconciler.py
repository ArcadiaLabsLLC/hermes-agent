"""One desktop socket owner's live gateway. No process-recovery or loopback teardown here."""

from __future__ import annotations

from threading import Lock, RLock, Timer

from agent_runtime.devices import (
    GatewayListenRefused, GatewayListenReason, set_gateway_access, set_gateway_listen,
    read_gateway_boot_setting, verified_gateway_tls, with_capabilities,
)
from agent_runtime.serve.socket.serve_socket.server import ServeSocketServer
from agent_runtime.vocabulary import TRANSPORT_GATEWAY

from .policy import bind_reason, may_keep
from .publication import Publications, gateway_block

__layer__ = "lanes"
__all__ = ["GatewayListener"]

_RECOVERY_DELAYS = (0.1, 0.5, 2.0)


class GatewayListener:
    """Serialize durable intent and publication. A newer intent can fence slow TLS/start.

    Only one candidate can bind at a time. Nothing waits for a worker or joins
    an accept thread with the state lock held. Each server admits for exactly
    one interval, from verified commit through withdrawal.
    """

    def __init__(self, root, *, boot_id, install, publish, authenticator, **transport):
        # ``authenticator(message, nonce, binding)``: the gateway hello's credential check, handed in by the serve's
        # entry (the calls between your devices own it, and the serve never imports them).
        self._root = root
        self._authenticator = authenticator
        self._identity = {"install_id": install.get("install_id"), "boot_id": boot_id}
        self._name = install.get("display_name")
        self._transport = transport
        self._lock = RLock()
        self._attempt = Lock()
        self._generation = self._revision = self._retries = 0
        self._timer = None
        self._draining = False
        self._denied = None
        self._active = self._candidate = self._drained = None
        self._facts = None
        self._desired = {"listen": False, "port": None}
        self._public = Publications(root, self._name, publish)
        self._snapshot = {}

    def boot(self, read_setting):
        with self._lock:
            try:
                host, port = read_gateway_boot_setting(read_setting)
            except GatewayListenRefused as exc:
                self._transition("failed", exc.reason.value)
                return
            self._desired = {"listen": host, "port": port or None}
            self._transition("pending" if host else "applied")
        if host:
            self._apply(0)

    @property
    def root(self):
        return self._root

    @property
    def server(self):
        with self._lock:
            return self._active or self._drained

    @property
    def block(self):
        with self._lock:
            return with_capabilities(gateway_block(self._snapshot))

    def endpoint(self):
        with self._lock:
            return self._public.endpoint

    def snapshot(self):
        with self._lock:
            return self._snapshot

    def subscribe(self, key, send, disconnect):
        with self._lock:
            if self._draining:
                raise GatewayListenRefused(GatewayListenReason.DRAINING)
            self._public.subscribe(key, send, self._snapshot, disconnect)

    def release(self, key):
        with self._lock:
            self._public.release(key)

    def _transition(self, status, reason=None):
        self._revision += 1
        effective = self._facts or {
            "state": "disabled" if not self._desired["listen"] and status == "applied" else "unavailable",
            "host": None, "port": None, "started_at": None, "cert_fingerprint": None,
        }
        snapshot = {
            **self._identity, "revision": self._revision, "desired": self._desired,
            "effective": effective, "reconciliation": {"status": status, "reason": reason},
        }
        if not self._public.publish(snapshot):
            snapshot["reconciliation"] = {"status": "failed", "reason": "socket_unavailable"}
        self._snapshot = snapshot
        self._public.notify(snapshot)

    def _fence(self):
        self._generation += 1
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if self._candidate:
            self._candidate.begin_drain()

    def _withdraw(self):
        old, self._active = self._active, None
        self._facts = None
        if old:
            old.set_admission(False)
            old.begin_drain()
        return old

    def set(self, **params):
        with self._lock:
            if self._draining:
                raise GatewayListenRefused(GatewayListenReason.DRAINING)
            saved = set_gateway_listen(**params)
            self._fence()
            generation = self._generation
            self._retries = 0
            host, port = saved["listen"], saved["port"]
            self._desired = {"listen": host, "port": port or None}
            old = None
            if self._active and not may_keep(self._facts["host"], host):
                old = self._withdraw()
            matched = self._active and self._active.accepting and (
                self._facts["host"] == host and (not port or self._active.port == port)
            )
            apply = host and not matched and not self._denied
            if self._denied and host:
                self._transition("failed", self._denied)
            else:
                self._transition("pending" if apply else "applied")
        if old:
            old.close("gateway_withdrawn")
        if apply:
            self._apply(generation)
        with self._lock:
            if self._draining:
                raise GatewayListenRefused(GatewayListenReason.DRAINING)
            if generation != self._generation:
                raise GatewayListenRefused(GatewayListenReason.SUPERSEDED)
            return {**saved, **self._snapshot}

    @property
    def access_unconfirmed(self):
        with self._lock:
            return bool(self._denied)

    def access(self, allow, close_remote):
        """A refused denial must also fence virtual callers until storage is confirmed."""
        old = None
        try:
            with self._lock:
                try:
                    answer = set_gateway_access(allow=allow)
                except GatewayListenRefused as exc:
                    if allow is False:
                        self._denied = exc.reason.value
                        self._fence()
                        old = self._withdraw()
                        self._transition("failed", self._denied)
                    raise
                resume = self._denied and not self._draining
                self._denied = None
                if resume:
                    resume = bool(self._desired["listen"])
                    self._transition("pending" if resume else "applied")
                generation = self._generation
        except GatewayListenRefused:
            if old:
                old.close("access_unconfirmed")
            if allow is False and close_remote:
                close_remote("access_unconfirmed")
            raise
        closed = close_remote("access_changed") if answer["changed"] and close_remote else 0
        if resume:
            self._apply(generation)
        return {**answer, "closed": closed}

    def _build(self, desired):
        context, pin = verified_gateway_tls(self._root, common_name=self._name)
        server = ServeSocketServer(
            self._root, boot_id=self._identity["boot_id"], **self._transport,
            host=desired["listen"], port=desired["port"] or 0, ssl_context=context,
            token_provider=lambda: None, authenticator=self._authenticator,
            transport_name=TRANSPORT_GATEWAY, admission_open=False, on_accept_exit=self._exited,
        )
        return server, pin

    def _apply(self, generation, *, recovering=False):
        with self._attempt:
            with self._lock:
                if generation != self._generation:
                    return
                desired = self._desired
            attempt = self._open_candidate(generation, desired)
            if attempt is None:
                return
            retire = self._settle_candidate(generation, desired, *attempt, recovering=recovering)
            if retire:
                retire.close("gateway_replaced")

    def _open_candidate(self, generation, desired):
        """Build, bind and start one candidate: ``(candidate, pin, reason)``, or None when superseded."""
        candidate = None
        pin = None
        reason = "certificate_unavailable"
        try:
            candidate, pin = self._build(desired)
            reason = "socket_unavailable"
            with self._lock:
                if generation != self._generation:
                    candidate.close("superseded")
                    return None
                self._candidate = candidate
                candidate.bind()
                reason = "accept_start_failed"
                candidate.start_accepting()
            if candidate.await_accepting(2.0):
                reason = None
        except Exception as exc:
            if reason == "socket_unavailable":
                reason = bind_reason(exc)
        return candidate, pin, reason

    def _settle_candidate(self, generation, desired, candidate, pin, reason, *, recovering):
        """Promote the candidate or record the failure; answers the server to retire."""
        with self._lock:
            self._candidate = None
            retire = candidate
            if generation != self._generation:
                return retire
            if reason or not candidate.accepting:
                if recovering:
                    self._schedule()
                else:
                    self._transition("failed", reason or "accept_start_failed")
                return retire
            retire = self._withdraw()
            self._active = candidate
            self._facts = {
                "state": "listening", "host": desired["listen"], "port": candidate.port,
                "started_at": candidate.started_at, "cert_fingerprint": pin,
            }
            candidate.set_admission(True)
            self._transition("applied")
            return retire

    def _exited(self, server):
        with self._lock:
            if server is not self._active:
                return
            self._withdraw()
            if self._snapshot["reconciliation"]["status"] == "pending":
                # A replacement is already in flight for the current intent.
                self._transition("pending", "accept_loop_exited")
            else:
                self._schedule()
        server.close("accept_loop_exited")

    def _schedule(self):
        if self._retries >= len(_RECOVERY_DELAYS):
            self._transition("failed", "recovery_exhausted")
            return
        self._transition("pending", "accept_loop_exited")
        delay = _RECOVERY_DELAYS[self._retries]
        self._retries += 1
        self._timer = Timer(delay, self._apply, args=(self._generation,), kwargs={"recovering": True})
        self._timer.daemon = True
        try:
            self._timer.start()
        except RuntimeError:
            self._timer = None
            self._transition("failed", "recovery_exhausted")

    def begin_drain(self):
        with self._lock:
            if not self._draining:
                self._draining = True
                self._fence()
                self._drained = self._withdraw()
                self._transition("failed", "draining")

    def close(self, reason):
        self.begin_drain()
        if self._drained:
            self._drained.close(reason)
        with self._lock:
            self._public.close()
        self._public.finish()
