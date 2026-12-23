"""One serve's calls: dial, accept, attach, admit each lane, and the lane's credential check.

Row ``RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST``.

* **Dial** (:meth:`PairCalls.dial`): the machine owner hands this engine the far device's endpoint,
  pin, machine id and install id and this device's credential on it (a device token, held in memory
  only, as ``ComputerWay`` is). A :class:`~.dialer.CallDialer` keeps trying. Each round is a pinned TLS
  dial and this device's own hello naming ``pair_call: {"call", "install"}``; the far side answers
  ``pair_call_accepted`` with its address, checked machine first (``hello_address``) and then its
  install id, before the socket becomes a :class:`~.call.PairCall`.
* **Accept** (:meth:`PairCalls.accept`, the listeners' hello hook): a paired device's hello carrying
  ``pair_call``, after its credential passed the address order (machine, namespace, proof). The socket
  becomes a call; the hello's machine id is the ROW's, so the call's far address is the proven one.
* **Attach** (:meth:`PairCalls.attach`): this machine owner's Eternia on loopback says hello with
  ``call_attach: <far install id>``; a lane opens on the call to that install and Eternia's socket is
  bridged onto it, unread. Eternia then runs its own hello over the lane, answered by the far engine.
* **Introduce** (:mod:`.introduction`): a code this phone made lets another of your phones ask its listener for a grant.
* **Listen** (:meth:`PairCalls.listen`, a phone): while its Eternia is in front and signed in, the phone
  listens too (:mod:`.listener`), and a computer holding this phone's grant dials it with ``computer_id``
  in its :class:`CallWay` (:meth:`PairCalls.accept_granted`: the grant names the computer's install).
* **Admit** (:meth:`PairCalls._on_lane_open`): a lane the far side opened is admitted here as one more
  connection, through a socket pair, by a listener-less admitter whose check is
  :func:`call_lane_authenticator`: the lane's caller proves its OWN credential, bound to the call and
  lane ids — so carrying two directions on one socket admits nobody new.

The wire reasons are ``reverse_lane_refused`` and ``reverse_lane_absent``, two words Eternia knows. One
exception relays an existing word: an attach with no call, whose dial the far device refused with a
word only a new pairing cures (``device_account_unbound``), answers that word, so the owner's Eternia says
Pair again rather than Unreachable (row
``RT-PKG-A-DEVICE-REFUSED-BY-ITS-PAIRED-DEVICE-SAYS-PAIR-AGAIN-NOT-UNREACHABLE``).
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Set
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Callable

from agent_runtime.devices import (
    answer_address_refusal, credential_stands, hello_address_refusal, install_address, own_namespace)
from agent_runtime.serve import HelloAuthOutcome
from agent_runtime.serve import (REJECT_BAD_PROOF, REJECT_DEVICE_ACCOUNT_UNBOUND,
                                                   REJECT_REVERSE_LANE_ABSENT, REJECT_REVERSE_LANE_REFUSED)
from .call import LaneClient, PairCall, _close_quietly
from .dialer import CallDialer
from .changes import calls_changed
from .envelope import FOREIGN_CREDENTIALS, ID_PATTERN, MISMATCH_INSTALL, Endpoint, mint_id
from .introduction import Introduction, Introductions, issue_grant
from .registry import CallRegistry

__layer__ = "lanes"

__all__ = ["CallWay", "LaneBinding", "PairCalls", "call_lane_authenticator", "lane_device_hello"]

_DIAL_TIMEOUT = 10.0
_CLIENT_NAME = "hermes-pair-call"
_ID_LIMIT = 128
#: The hello fields a lane's caller may not carry: each names another credential or another lane.
_FOREIGN = (*FOREIGN_CREDENTIALS, "pair_call", "call_attach")
#: The far device's hello refusals an attach with no call relays in place of ``reverse_lane_absent``: only a
#: new pairing cures them, and none charges an auth limiter (``bad_proof`` would charge this serve's own,
#: against its owner's Eternia, so it stays absent).
_RELAYED_FAR_REFUSALS = frozenset({REJECT_DEVICE_ACCOUNT_UNBOUND})


@dataclass(frozen=True, slots=True)
class CallWay:
    """How this engine reaches one of your other devices. The token is never written or logged."""

    host: str
    port: int
    cert_fingerprint: str
    machine_id: str
    install_id: str
    device_id: str
    token: str
    #: ``device``: ``device_id`` / ``token`` are this device's pairing on the far side. ``grant``: they are the
    #: computer id and token a PHONE granted this computer, and the far side is that phone's listener.
    credential: str = "device"

    def __repr__(self) -> str:
        return f"CallWay(host={self.host!r}, port={self.port!r}, install_id={self.install_id!r})"


@dataclass(frozen=True, slots=True)
class LaneBinding:
    """What a lane's hello proof is bound to: the call, the lane, and the call's proven far end."""

    call_id: str
    lane_id: str
    far: Endpoint


def own_endpoint(store_root: Path | str) -> Endpoint:
    from agent_runtime.install_roots import ensure_install_identity

    machine = install_address().get("machine_id") or ""
    return Endpoint(str(machine), own_namespace(), ensure_install_identity(store_root).install_id)


def call_lane_authenticator(
    store_root: Path | str, *, phone_account_scope: Callable[[], str | None] | None = None,
) -> Callable[[dict[str, Any], str, Any], HelloAuthOutcome]:
    """A lane's caller: a computer holding this phone's grant, or a device paired here, on the far machine."""

    root = Path(store_root)

    def refused(detail: str | None = None) -> HelloAuthOutcome:
        return HelloAuthOutcome(ok=False, reject_reason=REJECT_BAD_PROOF, refusal_detail=detail)

    def authenticate(message: dict[str, Any], nonce: str, binding: Any) -> HelloAuthOutcome:
        if not isinstance(binding, LaneBinding) or any(message.get(name) for name in _FOREIGN):
            return refused()
        import agent_runtime.peer_calls.grants as _grants

        device_id = message.get("device_id")
        grant = _grants.lookup_grant(root, device_id)
        if grant is not None:
            # This engine is a phone and the caller a computer it granted: that computer, on this call.
            if grant.computer_install_id != binding.far.install_id:
                return refused()
            address = hello_address_refusal(message, row_machine_id=grant.machine_id)
            if address is not None:
                return refused(address)
            proved = _grants.verify_lane_proof(root, device_id, message.get("proof"), nonce,
                                               lane_id=binding.lane_id)
            proof = _grants.bind_computer(root, proved, phone_account_scope)
            if proof is None:
                return refused()
            return HelloAuthOutcome(ok=True, computer_binding=proof, computer_id=proved.computer_id, computer_grant=proved.level,
                                    machine_id=proved.machine_id)
        return _device_on_lane(root, message, nonce, binding, refused)

    return authenticate


def _device_on_lane(root: Path, message: dict[str, Any], nonce: str, binding: LaneBinding,
                    refused: Callable[..., HelloAuthOutcome]) -> HelloAuthOutcome:
    from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL
    from agent_runtime.devices import lookup_device
    from agent_runtime.devices import call_lane_proof_from_verifier, check_proof, decode_device, read_devices

    device_id = str(message.get("device_id") or "").strip()
    row = lookup_device(root, device_id)
    if row is None or row.kind == DEVICE_KIND_CHANNEL:
        return refused()
    address = hello_address_refusal(message, row_machine_id=row.machine_id)
    if address is not None:
        return refused(address)
    if row.machine_id != binding.far.machine_id:
        # A device of yours, but not on the machine at the other end of THIS call.
        return refused()
    step, _ident, _record = check_proof(
        lambda: read_devices(root), decode_device, "verifier", lambda verifier, ident: call_lane_proof_from_verifier(
            verifier, nonce, call_id=binding.call_id, lane_id=binding.lane_id, device_id=ident),
        device_id, message.get("proof"), nonce)
    if step != "ok":
        return refused()
    from ..serve_gateway_credentials import admitted_device

    return admitted_device(row)


def lane_device_hello(client: LaneClient, *, call: PairCall, device_id: str, token: str,
                      timeout: float = 10.0) -> dict[str, Any] | None:
    """This engine's own hello on a lane it opened, as the device it is paired as on the far side."""

    from agent_runtime.devices import hello_fields
    from agent_runtime.devices import call_lane_proof

    challenge = client.next_frame(timeout)
    if not isinstance(challenge, dict) or challenge.get("event") != "server_hello":
        return challenge
    nonce = str(challenge.get("nonce") or "")
    client.send({"op": "hello", "client": _CLIENT_NAME, "device_id": device_id, **hello_fields(),
                 "proof": call_lane_proof(token, nonce, call_id=call.call_id, lane_id=client.lane_id,
                                          device_id=device_id)})
    return client.next_frame(timeout)


class PairCalls:
    """The serve's calls, both ways: its registry, its dialers and its lane admitter."""

    def __init__(self, store_root: Path | str, *, admitter_factory: Callable[[], Any] | None = None,
                 log: Callable[[dict[str, Any]], None] | None = None,
                 dialer_options: dict[str, Any] | None = None,
                 listener_options: dict[str, Any] | None = None) -> None:
        self._store_root = Path(store_root)
        self._admitter_factory = admitter_factory
        self._log = log
        self._dialer_options = dict(dialer_options or {})
        self._listener_options = dict(listener_options or {})
        self._listener: Any = None
        #: The codes this phone made for your other phones, gone when its listener closes.
        self.introductions = Introductions()
        self._lock = threading.Lock()
        self._admitter: Any = None
        self._dialers: dict[str, CallDialer] = {}
        self._closed = False
        self._draining = False
        self.registry = CallRegistry(log=log)
        self._own: Endpoint | None = None

    @property
    def own(self) -> Endpoint:
        if self._own is None:
            self._own = own_endpoint(self._store_root)
        return self._own

    # ── dial ────────────────────────────────────────────────────────────────

    def dial(self, way: CallWay) -> dict[str, Any]:
        """Keep trying to call *way*'s device until :meth:`hangup`, from this side."""

        with self._lock:
            if self._closed:
                return {"ok": False, "reason": "draining"}
            old = self._dialers.pop(way.install_id, None)
        if old is not None:
            old.stop("redialed")
        if way.credential == "device":
            # This device's own dial names the pairing it has: a grant made under an older one ends. A refused dial ends
            # none: the computer answers ``bad_proof`` too while it cannot read its device list.
            import agent_runtime.peer_calls.grants as _grants

            # MUTATION: skip this and test_a_new_pairing_ends_the_grant_of_the_old_one's older line stays open.
            _grants.revoke_install_grants(self._store_root, way.install_id, keep_pairing=way.device_id)
        dialer = CallDialer(self.registry, way.install_id, lambda: self.dial_once(way), **self._dialer_options)
        with self._lock:
            self._dialers[way.install_id] = dialer
        dialer.start()
        return {"ok": True, "far_install": way.install_id}

    def hangup(self, far_install: str | None = None) -> int:
        with self._lock:
            if far_install is None:
                stopping = list(self._dialers.values())
                self._dialers.clear()
            else:
                one = self._dialers.pop(str(far_install), None)
                stopping = [one] if one is not None else []
        for dialer in stopping:
            dialer.stop()
            call = self.registry.get(dialer.far_install)
            if call is not None:
                call.close("hung_up")
        return len(stopping)

    def dial_once(self, way: CallWay) -> Any:
        """One dial: the held :class:`PairCall`, ``stop:<reason>``, or a word to back off on."""

        from agent_runtime.serve import ServeSocketClient
        from agent_runtime.serve import ServeCertificatePinMismatch, ServeHelloProtocolError

        call_id = mint_id()
        own = self.own
        client = ServeSocketClient(way.host, int(way.port), timeout_seconds=_DIAL_TIMEOUT, tls=True,
                                   cert_fingerprint=way.cert_fingerprint)
        offer = {"call": call_id, "install": own.install_id}
        try:
            client.connect()
            if way.credential == "grant":
                reply = client.grant_hello(computer_id=way.device_id, token=way.token, client=_CLIENT_NAME,
                                           pair_call=offer)
            else:
                reply = client.device_hello(device_id=way.device_id, token=way.token, client=_CLIENT_NAME,
                                            pair_call=offer)
        except ServeCertificatePinMismatch:
            client.close()
            return "stop:certificate_rejected"
        except ServeHelloProtocolError:
            client.close()
            return "refused"
        except (OSError, ValueError):
            client.close()
            return "unreachable"
        if not isinstance(reply, dict) or reply.get("event") != "pair_call_accepted" or reply.get("call") != call_id:
            client.close()
            reason = reply.get("reason") if isinstance(reply, dict) else None
            return f"refused:{reason}" if reason else "refused"
        # After the pin, before the call is used: machine, namespace, then the install id.
        address = answer_address_refusal(reply, expect_machine_id=way.machine_id)
        install = reply.get("install") if isinstance(reply.get("install"), dict) else {}
        if address is None and install.get("install_id") != way.install_id:
            address = MISMATCH_INSTALL
        if address is not None:
            client.close()
            return f"stop:{address}"
        sock, ahead = client.detach()
        far = Endpoint(way.machine_id, own.namespace, way.install_id)
        call = PairCall(sock, call_id=call_id, dialer_install=own.install_id, own=own, far=far, outbound=True,
                        initial=ahead, on_lane_open=self._on_lane_open, log=self._log)
        call.start()
        self.registry.add(call)
        return call

    # ── accept and attach (the hello hook) ──────────────────────────────────

    def accept(self, connection: Any, reader: Any, offer: Any) -> str | None:
        """A paired device's hello that names ``pair_call``: its socket becomes a call. A refusal, or None."""

        return self._accept(connection, reader, offer)

    def accept_granted(self, connection: Any, reader: Any, offer: Any) -> str | None:
        """A granted computer on this phone's listener (:mod:`.listener`): the call, if the offer names the
        install the grant was made for. A refusal, or None."""

        import agent_runtime.peer_calls.grants as _grants

        grant = _grants.lookup_grant(self._store_root, connection.computer_id)
        # MUTATION: drop the install test and test_phone_listener's other-install test is accepted.
        if grant is None or not isinstance(offer, dict) or offer.get("install") != grant.computer_install_id:
            return REJECT_REVERSE_LANE_REFUSED
        return self._accept(connection, reader, offer, far_computer_id=grant.computer_id)

    def drop_granted(self, computer_ids: set[str], reason: str = "grant_revoked") -> int:
        """End what a computer in *computer_ids* holds under a grant that is gone: every call it opened with it, and
        its lanes on a call this phone opened (that call stays: this phone uses the computer on it)."""

        dropped = [call for call in self.registry.calls() if call.far_computer_id in computer_ids]
        for call in dropped:
            call.close(reason)
        # MUTATION: leave the lanes and test_turning_the_grant_off_closes_the_computers_line_at_once stays connected.
        return len(dropped) + self.drop_lane_callers(lambda c: c.computer_id in computer_ids, reason=reason)

    def drop_far(self, device_ids: Set[str], install_ids: Set[str], *, reason: str) -> int:
        """Close every call with these devices and stop calling them: the ones they opened by the device id each said
        hello with, the ones this side placed by the far install. The count of calls and dials that ended."""

        stopped = sum(self.hangup(install) for install in install_ids)
        dropped = [call for call in self.registry.calls()
                   if call.far_device_id in device_ids
                   or (call.far_device_id is None and call.far_computer_id is None
                       and call.far.install_id in install_ids)]
        for call in dropped:
            call.close(reason)
        return stopped + len(dropped)

    # ── listen (a phone) ────────────────────────────────────────────────────

    def listen(self, *, host: str | None = None, port: int = 0) -> dict[str, Any]:
        """Open this phone's listener (:class:`~.listener.GrantListener`), or say why it did not open."""

        from .listener import DEFAULT_HOST, GrantListener

        with self._lock:
            if self._closed:
                return {"outcome": "error:draining"}
            if self._listener is None:
                self._listener = GrantListener(self._store_root, accept=self.accept_granted, log=self._log,
                                               introductions=self.introductions, introduced=self._issue_grant,
                                               **self._listener_options)
            listener = self._listener
        return listener.open(host=host or DEFAULT_HOST, port=port)

    def _issue_grant(self, connection: Any, introduction: Introduction) -> bool:
        issued = issue_grant(self._store_root, connection, introduction, own_install=self.own.install_id,
                             phone_account_scope=self._listener_options.get("phone_account_scope"))
        if issued:
            calls_changed()  # this phone's Eternia reads its grants again
        return issued

    def unlisten(self, reason: str = "unlisten") -> bool:
        # MUTATION: keep them and test_a_code_is_for_one_device_in_time's closed door grants after it opens again.
        self.introductions.clear()
        with self._lock:
            listener = self._listener
        return listener.close(reason) if listener is not None else False

    def _accept(self, connection: Any, reader: Any, offer: Any, *, far_computer_id: str | None = None) -> str | None:
        if not isinstance(offer, dict):
            return REJECT_REVERSE_LANE_REFUSED
        call_id, install = offer.get("call"), offer.get("install")
        if not isinstance(call_id, str) or not ID_PATTERN.match(call_id):
            return REJECT_REVERSE_LANE_REFUSED
        if not isinstance(install, str) or not install.strip() or len(install) > _ID_LIMIT:
            return REJECT_REVERSE_LANE_REFUSED
        with self._lock:
            if self._closed:
                return REJECT_REVERSE_LANE_REFUSED
        own = self.own
        if install == own.install_id or not connection.machine_id:
            return REJECT_REVERSE_LANE_REFUSED
        # The far machine is the credential row's (the hello was refused unless it named it).
        far = Endpoint(str(connection.machine_id), str(connection.namespace or own.namespace), install)
        try:
            connection.emit({"event": "pair_call_accepted", "call": call_id,
                             "install": {**install_address(), "install_id": own.install_id}})
        except Exception:
            return REJECT_REVERSE_LANE_REFUSED
        call = PairCall(connection.sock, call_id=call_id, dialer_install=install, own=own, far=far,
                        outbound=False, initial=reader.take_buffered(), on_lane_open=self._on_lane_open,
                        log=self._log)
        call.far_device_id = connection.device_id if far_computer_id is None else None
        call.far_computer_id = far_computer_id
        if call.far_device_id is not None:
            call.stands = partial(credential_stands, self._store_root, device_id=call.far_device_id)
        call.start()
        self.registry.add(call)
        return None

    def attach(self, connection: Any, reader: Any, far_install: Any) -> str | None:
        """The machine owner's Eternia onto a new lane of the call to *far_install*."""

        call = self.registry.get(str(far_install or ""))
        if call is None:
            return self._far_refusal(str(far_install or "")) or REJECT_REVERSE_LANE_ABSENT
        try:
            lane_id = call.open_lane("eternia")
            connection.sock.settimeout(None)
            connection.emit({"event": "call_attached", "call": call.call_id, "lane_id": lane_id,
                             "install": call.far.describe()})
        except Exception:
            return REJECT_REVERSE_LANE_ABSENT
        call.bridge(lane_id, connection.sock, reader.take_buffered())
        return None

    def _far_refusal(self, far_install: str) -> str | None:
        """The far device's last refusal of this side's dial, when it is one :data:`_RELAYED_FAR_REFUSALS` names."""

        with self._lock:
            dialer = self._dialers.get(far_install)
        word = dialer.far_refusal if dialer is not None else None
        # MUTATION: answer None here and test_pair_call's unbound-pairing attach reads reverse_lane_absent.
        return word if word in _RELAYED_FAR_REFUSALS else None

    # ── lanes the far side opens ────────────────────────────────────────────

    def admitter(self) -> Any:
        with self._lock:
            if self._admitter is None:
                if self._admitter_factory is None:
                    raise RuntimeError("this serve has no call lane admitter")
                self._admitter = self._admitter_factory()
                if self._draining:
                    self._admitter.begin_drain()
            return self._admitter

    def broadcast(self, frame: dict[str, Any]) -> int:
        """Tell every caller on a lane of a call; how many were told."""

        with self._lock:
            admitter = self._admitter
        return admitter.broadcast(frame) if admitter is not None else 0

    def begin_drain(self) -> None:
        """Admit no new lane from here on: the serve is ending. The lanes that are open are told by :meth:`broadcast`."""

        with self._lock:
            self._draining = True
            admitter = self._admitter
        if admitter is not None:
            admitter.begin_drain()

    def drop_lane_callers(self, predicate: Callable[[Any], bool], *, reason: str) -> int:
        """Close every lane connection *predicate* names on this serve's call lane admitter; the count.

        Only the lanes close: each call stays up, so the far device opens a new lane and says hello
        again. An admitter is never built here — no lane opened means none to close."""

        with self._lock:
            admitter = self._admitter
        # MUTATION: close the calls instead and test_the_call_stays_up_after_an_access_change sees it closed.
        return admitter.drop_where(predicate, reason=reason) if admitter is not None else 0

    def _on_lane_open(self, call: PairCall, lane_id: str, purpose: str) -> None:
        admitter = self.admitter()
        near, far = socket.socketpair()
        call.bridge(lane_id, near)
        binding = LaneBinding(call.call_id, lane_id, call.far)

        def serve() -> None:
            try:
                admitter.admit(far, ("pair-call", call.far.install_id), binding=binding)
            finally:
                _close_quietly(far)

        threading.Thread(target=serve, name="pair-call-admit", daemon=True).start()

    # ── both ────────────────────────────────────────────────────────────────

    def status(self) -> dict[str, Any]:
        with self._lock:
            dialers = [dialer.status() for dialer in self._dialers.values()]
            listener = self._listener
        listening = listener.status() if listener is not None else None
        return {"calls": self.registry.describe(), "dialing": dialers, "listening": listening}

    def close(self, reason: str = "shutdown") -> None:
        with self._lock:
            self._closed = True
            dialers = list(self._dialers.values())
            self._dialers.clear()
            admitter, self._admitter = self._admitter, None
            listener, self._listener = self._listener, None
        self.introductions.clear()
        if listener is not None:
            listener.close(reason)
        for dialer in dialers:
            dialer.stop(reason)
        for dialer in dialers:
            dialer.join(2.0)
        self.registry.close(reason)
        if admitter is not None:
            admitter.close(reason)
