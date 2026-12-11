"""The phone's outbound lane to one granted computer: dial, park, wait, serve, redial.

The phone opens every connection (D3 2026-09-30: a phone runs no listener). Each round:

1. a pinned TLS dial to the computer's gateway, the phone's own device hello with a
   fresh ``reverse_lane`` id — the computer parks the connection;
2. wait for the computer's ``reverse_attached`` (its owner's Eternia attached);
3. hand the socket to the phone's listener-less admitter, which runs the ordinary hello
   with the proof bound to this round's lane id, then serves the computer until it leaves;
4. dial again, with a new lane id.

A refused device credential (``bad_proof``) means the computer unpaired this phone: the
grant for that computer is deleted, so it never comes back with a re-pair (review
w1118a.79). A certificate that no longer matches the pin stops the dialler: it needs a
re-pair. Anything else backs off and tries again.

The loop (redial, back off 1 s doubling to 30 s, stop) is the pair call's :class:`~..pair_call.dialer.CallDialer`
with no registry; this module owns only the round (fork-same-jobs ``dial-retry``).
"""

from __future__ import annotations

import secrets
import socket
import threading
from typing import Any

from agent_runtime.devices import answer_address_refusal
from ..pair_call.dialer import CallDialer
from agent_runtime.serve_socket.client import ServeSocketClient
from agent_runtime.serve_socket.hello import ServeCertificatePinMismatch, ServeHelloProtocolError
from agent_runtime.serve_socket.vocabulary import REJECT_BAD_PROOF
from . import grants as _grants
from .lanes import _close_quietly as _close

__layer__ = "lanes"

__all__ = ["ReverseDialer"]

_DIAL_TIMEOUT = 10.0
#: How long a parked wait reads before it looks at the stop flag again.
_PARKED_POLL = 1.0
_CLIENT_NAME = "eternia-phone-reverse-lane"

STATE_PARKED = "parked"
STATE_CONNECTED = "connected"
STATE_STOPPED = "stopped"


class ReverseDialer:
    """One granted computer's dial loop, on its own thread."""

    def __init__(self, lanes: Any, *, grant: Any, host: str, port: int, cert_fingerprint: str,
                 device_id: str, token: str) -> None:
        self._lanes = lanes
        self.computer_id = grant.computer_id
        self.computer_install_id = grant.computer_install_id
        #: The computer's machine id, the grant's: each round's parked answer must name it.
        self.computer_machine_id = grant.machine_id
        self._host = str(host)
        self._port = int(port)
        self._pin = str(cert_fingerprint or "").strip().lower()
        self._device_id = str(device_id)
        #: The phone's own credential on the computer, held for the redials and never logged.
        self._token = str(token)
        self._lock = threading.Lock()
        self._client: ServeSocketClient | None = None
        # No jitter: one phone dials one computer, there is no tie to spread.
        self._loop = CallDialer(None, self.computer_install_id, self._round, jitter=lambda: 0.0,
                                name="reverse-lane-dialer", on_stopped=lambda: lanes.forget_dialer(self))

    @property
    def state(self) -> str:
        # Stopped from the moment it is told to stop, not when its thread winds down.
        return STATE_STOPPED if self._loop.stopping else self._loop.state

    @property
    def stopped_reason(self) -> str | None:
        return self._loop.stopped_reason

    @property
    def lanes_served(self) -> int:
        return self._loop.calls_made

    def start(self) -> None:
        self._loop.start()

    def stop(self, reason: str = "hung_up") -> None:
        self._loop.stop(reason)
        with self._lock:
            client = self._client
        if client is not None:
            client.close()

    def join(self, timeout: float) -> None:
        self._loop.join(timeout)

    def status(self) -> dict[str, Any]:
        return {"computer_install_id": self.computer_install_id, "computer_id": self.computer_id,
                "state": self.state, "stopped_reason": self.stopped_reason, "lanes_served": self.lanes_served}

    def _round(self) -> bool | str | None:
        """One dial. ``True`` after a lane was served and ended, ``stop:<reason>``, or None to back off."""

        grant = _grants.grant_for_install(self._lanes.store_root, self.computer_install_id)
        if grant is None or grant.computer_id != self.computer_id:
            return "stop:grant_gone"
        lane_id = secrets.token_hex(16)
        client = ServeSocketClient(self._host, self._port, timeout_seconds=_DIAL_TIMEOUT,
                                   tls=True, cert_fingerprint=self._pin)
        with self._lock:
            self._client = client
        try:
            client.connect()
            reply = client.device_hello(device_id=self._device_id, token=self._token,
                                        client=_CLIENT_NAME, reverse_lane=lane_id)
        except ServeCertificatePinMismatch:
            client.close()
            return "stop:certificate_rejected"
        except ServeHelloProtocolError as exc:
            client.close()
            return self._refused(exc.frame)
        except (OSError, ValueError):
            client.close()
            return None
        if not isinstance(reply, dict) or reply.get("event") != "reverse_lane_parked":
            client.close()
            return self._refused(reply)
        # MUTATION: drop this check and test_hello_machine_binding's
        # test_the_dialer_stops_when_the_computer_answers_from_another_machine waits on the lane.
        address = answer_address_refusal(reply, expect_machine_id=self.computer_machine_id)
        if address is not None:
            # After the pin, before the lane is used: another machine holds this computer's pin.
            client.close()
            return f"stop:{address}"
        self._loop.state = STATE_PARKED
        if not self._wait_attached(client):
            client.close()
            return None
        sock, ahead = client.detach()
        with self._lock:
            self._client = None
        if self._loop.stopping:
            _close(sock)
            return None
        self._loop.state = STATE_CONNECTED
        try:
            admitter = self._lanes.admitter()
            # Blocks while the computer is connected; the proof is bound to THIS lane id.
            admitter.admit(sock, (self._host, self._port), binding=lane_id, initial_bytes=ahead)
        finally:
            _close(sock)
        return True

    def _refused(self, frame: Any) -> str | None:
        reason = frame.get("reason") if isinstance(frame, dict) else None
        if frame is not None and isinstance(frame, dict) and frame.get("event") == "hello_rejected" \
                and reason == REJECT_BAD_PROOF:
            # The computer no longer knows this phone: it unpaired us, so the grant goes too.
            _grants.revoke_install_grants(self._lanes.store_root, self.computer_install_id)
            return "stop:unpaired"
        return None

    def _wait_attached(self, client: ServeSocketClient) -> bool:
        client.set_timeout(_PARKED_POLL)
        while not self._loop.stopping:
            try:
                frame = client.read_frame()
            except socket.timeout:  # noqa: UP041
                continue
            except OSError:
                return False
            if frame is None:
                return False
            if frame.get("event") == "reverse_attached":
                return True
        return False

