"""The serve's hold on your other devices: the calls between them, the phone's grants and the computer's accepts.

One object per serve, for both roles. The calls themselves are :class:`~..pair_call.calls.PairCalls` (:attr:`ReverseLanes.calls`);
:func:`handoff` is the socket listeners' hello hook that hands them a socket. As a PHONE this grants a paired computer
the use of its agents (``offer``) and takes it back, and the computer's Eternia then says its own hello on a lane of
the call, checked against the grant. As a COMPUTER it holds the phones' offers and accepts (``accepts``).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..pair_call.calls import CallWay, PairCalls
from ..pair_call.changes import calls_changed
from ..pair_call.introduction import ask_for_grant
from agent_runtime.serve import REJECT_REVERSE_LANE_REFUSED
from . import accepts as _accepts
import agent_runtime.peer_calls.grants as _grants
from . import offer as _offer

__layer__ = "lanes"

__all__ = [
    "ComputerWay",
    "ReverseLanes",
    "handoff",
]


@dataclass(frozen=True, slots=True)
class ComputerWay:
    """How this phone reaches one paired computer: its address, pin and the phone's credential on it.

    Held in memory only, for the life of this serve, so the switch off can tell the computer
    (``offer.withdraw_accept``). The token is never written, logged or rendered."""

    host: str
    port: int
    cert_fingerprint: str
    device_id: str
    token: str
    #: The computer's machine id (the grant's): its answer must name it before a request is sent.
    machine_id: str = ""

    def __repr__(self) -> str:  # the token never reaches a log through a repr
        return f"ComputerWay(host={self.host!r}, port={self.port!r}, device_id={self.device_id!r})"

    def params(self) -> dict[str, Any]:
        return {"host": self.host, "port": self.port, "cert_fingerprint": self.cert_fingerprint,
                "device_id": self.device_id, "token": self.token, "machine_id": self.machine_id}


class ReverseLanes:
    """One serve's calls with your other devices, the grants it made (a phone) and the offers it holds (a computer)."""

    def __init__(self, store_root: Path | str, *, phone_account_scope: Callable[[], str | None] | None = None,
                 call_admitter_factory: Callable[[], Any] | None = None,
                 log: Callable[[dict[str, Any]], None] | None = None) -> None:
        self._store_root = Path(store_root)
        #: The calls between this engine and your other devices' (``agent_runtime.peer_calls.pair_call``).
        self.calls = PairCalls(store_root, admitter_factory=call_admitter_factory, log=log,
                               listener_options={"phone_account_scope": phone_account_scope})
        self._log = log
        self._lock = threading.Lock()
        #: The last way the owner gave to each computer (a grant or a reoffer named it), by computer install id.
        self._ways: dict[str, ComputerWay] = {}
        #: Phones' offers this computer's owner has not answered (``accepts``), in memory.
        self.offers = _accepts.ReverseOffers()
        # MUTATION: register nothing and test_turning_the_grant_off_closes_the_computers_line_at_once stays connected.
        self._remove_listener = _grants.add_revoke_listener(lambda gone: self.calls.drop_granted(set(gone)))

    @property
    def store_root(self) -> Path:
        return self._store_root

    def take_way(self, computer_install_id: str) -> ComputerWay | None:
        """The way to this computer, forgotten here as it is handed out (the switch off)."""

        with self._lock:
            return self._ways.pop(str(computer_install_id), None)

    # ── the owner's grant verbs (``runtime.gateway.reverse.*``): the serve reaches them only through these lanes ──

    def grant(self, *, level: str, computer_machine_id: str, phone_install_id: str,
              phone_account_scope: _grants.PhoneAccountScope, **way: Any) -> dict[str, Any]:
        """Grant one paired computer at *level* and offer it its credential; the way is kept on success."""

        answer = _offer.grant_and_offer(self._store_root, level=level, phone_install_id=phone_install_id,
                                        computer_machine_id=computer_machine_id,
                                        phone_account_scope=phone_account_scope, **way)
        if answer.get("ok"):
            self._keep_way(way, computer_machine_id)
        return answer

    def reoffer(self, *, computer_machine_id: str, phone_install_id: str,
                phone_account_scope: _grants.PhoneAccountScope, **way: Any) -> dict[str, Any]:
        """Offer one paired computer this phone's grant again, only when it no longer holds it (``offer.reoffer``)."""

        answer = _offer.reoffer(self._store_root, phone_install_id=phone_install_id,
                                computer_machine_id=computer_machine_id, phone_account_scope=phone_account_scope,
                                **way)
        if answer.get("ok"):
            self._keep_way(way, computer_machine_id)
        return answer

    def _keep_way(self, way: dict[str, Any], machine_id: str) -> None:
        """Keep, in memory, how to reach this computer."""

        way = dict(way)
        install = str(way.pop("computer_install_id"))
        with self._lock:
            self._ways[install] = ComputerWay(machine_id=str(machine_id), **way)

    def revoke(self, computer_install_id: str) -> tuple[list[str], ComputerWay | None]:
        """Delete this computer's grants, which closes its lines: the grant ids removed and the way to tell it, if known."""

        revoked = _grants.revoke_install_grants(self._store_root, computer_install_id)
        return revoked, self.take_way(computer_install_id)

    def withdraw(self, way: ComputerWay, computer_ids: list[str]) -> dict[str, Any]:
        """Tell the computer at *way* to forget its accept of these grant ids. ``ok`` or ``reason``."""

        return _offer.withdraw_accept(**way.params(), computer_ids=computer_ids)

    def accept_of(self, device_id: str) -> _accepts.ReverseAccept | None:
        """This computer's accept of the phone *device_id* (an unpaired or retired row is never named)."""

        return next((a for a in _accepts.list_accepts(self._store_root) if a.device_id == device_id), None)

    def record_accept(self, offer: _accepts.ReverseOffer, *, machine_id: str) -> _accepts.ReverseAccept:
        return _accepts.record_accept(self._store_root, offer, machine_id=machine_id)

    def introduce(self, **device: Any) -> dict[str, Any] | None:
        """A code for another of your phones and where to show it, or None while this phone does not listen."""

        listening = self.calls.status()["listening"]
        if listening is None:
            return None
        return {**self.calls.introductions.make(**device), "port": listening["port"],
                "cert_fingerprint": listening["cert_fingerprint"], "phone_install_id": self.calls.own.install_id}

    def join(self, *, account_device_id: str, machine_id: str, install_id: str, **way: Any) -> dict[str, Any]:
        """Show another phone's code for a grant and write down the accept: the token once, or ``reason``."""

        answer = ask_for_grant(machine_id=machine_id, install_id=install_id, own_install=self.calls.own.install_id, **way)
        if not answer.pop("ok"):
            return {"ok": False, **answer}
        offer = _accepts.ReverseOffers().hold(device_id=account_device_id, phone_install_id=install_id, **answer)
        if offer is None:
            return {"ok": False, "reason": "refused"}
        accept = _accepts.record_accept(self._store_root, offer, machine_id=machine_id, by_code=True)
        return {"ok": True, **accept.describe(), "token": offer.token}

    def forget_accept(self, device_id: str, *, naming: list[str] | None = None) -> bool:
        return _accepts.forget_accept(self._store_root, device_id, naming=naming)

    def dial_call(self, **way: Any) -> dict[str, Any]:
        """Keep trying to call one of your other devices (:class:`~..pair_call.calls.CallWay`'s fields)."""

        return self.calls.dial(CallWay(**way))

    # ── both ────────────────────────────────────────────────────────────────

    def status(self) -> dict[str, Any]:
        """Both roles' state, and no secret: offers held, phones accepted, grants made."""

        return {
            "offers": [self._with_account(offer.describe()) for offer in self.offers.pending()],
            "accepted": [self._with_account(accept.describe())
                         for accept in _accepts.list_accepts(self._store_root)],
            "grants": [{"computer_install_id": g.computer_install_id, "computer_id": g.computer_id,
                        "level": g.level, "pairing_device_id": g.pairing_device_id}
                       for g in _grants.list_grants(self._store_root)],
        }

    def _with_account(self, row: dict[str, Any]) -> dict[str, Any]:
        """The phone's ACCOUNT device id beside its gateway device id: the label Eternia
        joins the row to the account's device list by (``DeviceRecord.account_device_id``)."""

        from agent_runtime.devices import lookup_device

        if row.get("account_device_id"):
            return row
        record = lookup_device(self._store_root, row["device_id"])
        account = getattr(record, "account_device_id", None) if record is not None else None
        return {**row, "account_device_id": account}

    def close(self, reason: str = "shutdown") -> None:
        self._remove_listener()
        self.calls.close(reason)
        self.offers.clear()
        with self._lock:
            self._ways.clear()

    def phone_moved(self, event: str, device_id: str) -> None:
        """A phone offered or took back its agents: a log line, and this computer's Eternia reads its lanes again."""

        self._emit({"event": event, "device_id": device_id})
        calls_changed()

    def _emit(self, payload: dict[str, Any]) -> None:
        if self._log is not None:
            try:
                self._log(payload)
            except Exception:
                pass


# ── the hello hook ───────────────────────────────────────────────────────────

def handoff(lanes: ReverseLanes | None, admitter: Any, connection: Any, reader: Any,
            message: dict[str, Any]) -> bool:
    """The socket lanes' hello hook: a device's ``pair_call`` (accept) and the owner's ``call_attach``, or neither.

    Runs after the credential verified, with the serve's own *lanes*. Answers True when it
    took the socket (a call, a lane of one, or refused and closed).
    """

    offer, call_attach = message.get("pair_call"), message.get("call_attach")
    if offer is None and call_attach is None:
        return False
    refusal = REJECT_REVERSE_LANE_REFUSED
    if lanes is not None and Path(admitter._store_root) == lanes.store_root:
        if offer is not None and call_attach is None and _is_plain_device(connection):
            refusal = lanes.calls.accept(connection, reader, offer)
        elif call_attach is not None and offer is None and _is_machine_owner(connection):
            refusal = lanes.calls.attach(connection, reader, call_attach)
    if refusal is not None:
        from agent_runtime.serve import reject

        reject(admitter, connection, refusal)
    elif offer is not None:
        _drop_if_removed(lanes, connection.device_id)
    return True


def _drop_if_removed(lanes: ReverseLanes, device_id: str) -> None:
    """Close the call the hello just opened when the device's row went after its proof was read: a removal
    takes the row first and closes what it finds, so a line held after that is found here."""

    from agent_runtime.devices import credential_stands

    # MUTATION: skip this and test_a_call_opened_as_the_row_goes_is_closed keeps it open.
    if not credential_stands(lanes.store_root, device_id=device_id):
        lanes.calls.drop_far({device_id}, frozenset(), reason="removed")


def _is_plain_device(connection: Any) -> bool:
    """A paired device on the gateway lane: not a channel, not a peer, not a lane caller."""

    from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL, TRANSPORT_GATEWAY

    return (connection.transport == TRANSPORT_GATEWAY and bool(connection.device_id)
            and connection.device_tier is not None and connection.device_kind != DEVICE_KIND_CHANNEL
            and connection.peer_install_id is None and connection.computer_id is None)


def _is_machine_owner(connection: Any) -> bool:
    """This root's token on the loopback lane, and nothing else."""

    return (connection.transport == "socket" and connection.device_id is None
            and connection.peer_install_id is None and connection.computer_id is None)
