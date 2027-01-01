"""A paired device's chat link to this computer's session owner, over the connection it already holds; on a phone, a
computer's the phone granted, to the owner in the phone's own process.

``{"gw": <JSON-RPC frame>}`` goes both ways; ``{"gw_end": reason}`` says the link ended (``owner_gone``,
``access_off``, ``unpaired``, ``account_signed_out``, ``gateway_unavailable``). One relay per connection: the first ``gw`` line starts the
owner if none runs and dials it for the device's account, and the relay ends with either side. Nothing is kept or
retried: the next ``gw`` line opens a new one. What passes is ``gateway_gate``'s to say.
"""

from __future__ import annotations

import contextvars
import json
import logging
import queue
import threading
from collections.abc import Callable
from typing import Any

from agent_runtime.serve_process.gateway_gate import DeviceGate, GateClosed
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"
__all__ = ["GatewayRelay", "GatewayRelays"]

logger = logging.getLogger(__name__)
#: Frames a device may have waiting on the owner; past them its connection waits (TCP backpressure).
_WAITING = 64


class GatewayRelays:
    """A serve's live relays, by the connection each serves."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._live: dict[int, GatewayRelay] = {}

    @staticmethod
    def serves(connection: Any) -> bool:
        """A paired device or a granted computer alone: a peer, a channel credential and this machine's own console
        have no chat link."""

        from agent_runtime.serve_methods import caller_for_connection
        from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE, DEVICE_KIND_DEVICE

        caller = caller_for_connection(connection)
        # MUTATION: answer True and test_only_a_paired_device_has_a_chat_link lets a bot in.
        return caller.kind == CALLER_COMPUTER or (
            caller.kind == CALLER_DEVICE and caller.device_kind == DEVICE_KIND_DEVICE)

    def handle(self, frame: Any, sink: Any, connection: Any) -> None:
        with self._lock:
            relay = self._live.get(id(connection))
            if relay is None:
                relay = self._live[id(connection)] = GatewayRelay(connection, sink, self._forget)
                relay.start()
        relay.send(frame)

    def closed(self, connection: Any) -> None:
        with self._lock:
            relay = self._live.get(id(connection))
        if relay is not None:
            relay.end(None)

    def _forget(self, relay: GatewayRelay) -> None:
        with self._lock:
            if self._live.get(id(relay.connection)) is relay:
                del self._live[id(relay.connection)]


class GatewayRelay:
    def __init__(self, connection: Any, sink: Any, forget: Callable[[GatewayRelay], None]) -> None:
        self.connection, self._sink, self._forget = connection, sink, forget
        self._frames: queue.Queue[Any] = queue.Queue(_WAITING)
        self._ended, self._once, self._owner = threading.Event(), threading.Lock(), None

    def start(self) -> None:
        # Off the connection's reader: starting an owner takes seconds, and its other calls go on meanwhile.
        self._thread("gateway-relay-ask", self._ask)

    def send(self, frame: Any) -> None:
        while not self._ended.is_set():
            try:
                return self._frames.put(frame, timeout=0.5)
            except queue.Full:
                continue

    def end(self, reason: str | None) -> None:
        """Once. Forgotten first: a frame the device sends on hearing ``gw_end`` opens a new relay."""

        with self._once:
            if self._ended.is_set():
                return
            self._ended.set()
        self._forget(self)
        try:
            self._frames.put_nowait(None)  # wakes a waiting ``_pass_on``; a full queue has none
        except queue.Full:
            pass
        if self._owner is not None:
            self._owner.close()
        if reason is not None:
            self._sink.emit({"gw_end": reason})
        if reason in ("unpaired", "account_signed_out"):
            self.connection.close(reason)

    def _ask(self) -> None:
        from agent_runtime.serve import SessionOwnerUnavailable, dial_session_owner
        from agent_runtime.serve_methods import caller_for_connection
        from agent_runtime.store import owner_in_this_process
        from hermes_cli.gateway_client import GatewayUnavailableError
        from hermes_constants import get_hermes_home

        try:
            gate = DeviceGate(caller_for_connection(self.connection), grant=self.connection.computer_binding)
            here = owner_in_this_process()
            self._owner = (dial_session_owner(get_hermes_home(), subject=gate.subject) if here is None
                           else here.dial(gate.subject))
        except GateClosed as closed:
            return self.end(closed.reason)
        except (SessionOwnerUnavailable, GatewayUnavailableError, OSError) as exc:
            logger.warning("a paired device's chat link found no session owner: %s", type(exc).__name__)
            return self.end("gateway_unavailable")
        if self._ended.is_set():
            return self._owner.close()
        self._thread("gateway-relay-tell", self._tell, gate)
        self._until_end(self._introduce_and_pass_on, gate)

    def _introduce_and_pass_on(self, gate: DeviceGate) -> None:
        # Before the device's first frame, so each of its messages names it.
        self._owner.send(json.dumps({"jsonrpc": "2.0", "id": "device", "method": "client.capabilities",
                                     "params": {"client": gate.label}}))
        # Naming nobody changes no reach, which is the gate's and the subject's. It leaves out of an opened chat what
        # ``gateway_view`` would take out again: upstream's list of every tool and skill, a second's work.
        self._owner.send(json.dumps({"jsonrpc": "2.0", "id": "device", "params": {"client_scope": None},
                                     "method": "plugin.eternia-harness.chat_owner.acting"}))
        self._pass_on(gate)

    def _pass_on(self, gate: DeviceGate) -> None:
        while not self._ended.is_set():
            frame = self._frames.get()
            if self._ended.is_set():
                return
            asked, refused = gate.ask(frame)
            if asked is not None:
                self._owner.send(json.dumps(asked))
            elif refused is not None:
                self._sink.emit({"gw": refused})

    def _tell(self, gate: DeviceGate) -> None:
        self._until_end(self._pass_back, gate)

    def _pass_back(self, gate: DeviceGate) -> None:
        for line in self._owner:
            shown = gate.tell(json.loads(line))
            if shown is not None:
                self._sink.emit({"gw": shown})

    def _until_end(self, run: Callable[[DeviceGate], None], gate: DeviceGate) -> None:
        reason = "owner_gone"
        try:
            run(gate)
        except GateClosed as closed:
            reason = closed.reason
        except Exception as exc:  # fail closed, and say no more than the kind: a frame may carry a secret
            from websockets.exceptions import ConnectionClosed

            if not isinstance(exc, ConnectionClosed):
                logger.error("a paired device's chat link failed: %s", type(exc).__name__)
        self.end(reason)

    def _thread(self, name: str, run: Callable[..., None], *args: Any) -> None:
        start_serve_thread(contextvars.copy_context().run, args=(run, *args), name=name)
