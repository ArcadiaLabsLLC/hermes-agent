"""Removing a paired device takes its rows and its lines together.

The one way out of both credential stores for the console's method, the bot's Remove and the two terminal commands:
the rows go first, under the stores' one lock, and then every line opened with them closes. A line is the serve's, so
each serve registers what closes its own (:func:`add_line_closer`); a process with no serve has none to close.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from agent_runtime.vocabulary import (
    DEVICE_KIND_CHANNEL,
    DEVICE_KIND_DEVICE,
    HarnessLockUnavailable,
    os_error_reason,
    register_process_state,
)

from . import gateway_peers, serve_gateway_auth
from .gateway_pairing_codes import pending_codes
from .gateway_peers import PeerRecord, peer_store_path
from .serve_gateway_auth import (
    DeviceRecord, StoreRefusal, device_store_path, left_the_account, read_pairing, remember_removed, store_lock,
    write_pairing,
)
from .serve_gateway_auth.store import clean_name, read_devices, write_devices

__layer__ = "lanes"

__all__ = ["GoneLines", "Removal", "add_line_closer", "close_lines", "remove_account_device", "remove_device",
           "remove_peer"]

#: A store file that is there and does not read: what it holds is unknown, so nothing is called removed.
STORE_UNREADABLE = "store_unreadable"
NOT_A_BOT = "not_a_bot"
NOT_PAIRED_BY_CODE = "not_paired_by_code"


@dataclass(frozen=True, slots=True)
class GoneLines:
    """Whose lines close: gateway device ids, and the installs this one is paired with or calls. ``store_root`` is
    resolved, so a serve that reached its root by another path knows it."""

    store_root: Path
    device_ids: frozenset[str] = frozenset()
    install_ids: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Removal:
    """What one removal took: rows from each store, and lines."""

    devices: int = 0
    peers: int = 0
    closed: int = 0
    #: The one row a removal by its own id took, for the command that prints it.
    record: DeviceRecord | PeerRecord | None = None


_CLOSERS: list[Callable[[GoneLines], int]] = []

register_process_state(__name__, _CLOSERS.clear, holds=("_CLOSERS",))


def add_line_closer(closer: Callable[[GoneLines], int]) -> Callable[[], None]:
    """Register what closes one serve's lines and answers how many; the returned call removes it again."""

    _CLOSERS.append(closer)

    def remove() -> None:
        if closer in _CLOSERS:
            _CLOSERS.remove(closer)

    return remove


def close_lines(store_root: Path | str, *, device_ids: Iterable[str] = (), install_ids: Iterable[str] = ()) -> int:
    """Close every line of these ids on this process's serves; the count closed."""

    gone = GoneLines(Path(store_root).resolve(), frozenset(filter(None, device_ids)), frozenset(filter(None, install_ids)))
    if not gone.device_ids and not gone.install_ids:
        return 0
    return sum(closer(gone) for closer in tuple(_CLOSERS))


def _unreadable(path: Path, key: str) -> bool:
    """Whether *path* is there but does not read as this store. The lenient reads answer such a file as empty."""

    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return False
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return True
    return not isinstance(payload, dict) or not isinstance(payload.get(key, {}), dict)


def _stores_refusal(store_root: Path | str) -> StoreRefusal | None:
    for path, key in ((device_store_path(store_root), "devices"), (peer_store_path(store_root), "peers")):
        # MUTATION: skip this and test_a_store_that_does_not_read_is_failed reads a removal of nothing.
        if _unreadable(path, key):
            return StoreRefusal(STORE_UNREADABLE, f"{path.name} is there and does not read")
    return None


def remove_account_device(store_root: Path | str, account_device_id: str, *,
                          install_id: str | None = None) -> Removal | StoreRefusal:
    """Remove one of the account's devices: the codes minted for it, its peer row, its device rows, then its lines.

    ``install_id`` finds a peer row written before those carried the account's id; a row that names another
    device of the account keeps its place. Nothing paired under the id removes nothing, so a repeat is safe.
    """

    label, install = clean_name(account_device_id), str(install_id or "").strip()
    if not label:
        return StoreRefusal("invalid_device_id", "an account device id is required")

    def theirs(row: dict, install_key: str = "peer_install_id") -> bool:
        named = row.get("account_device_id")
        # MUTATION: drop ``not named`` and test_a_newer_device_on_the_same_install_keeps_its_row loses the newer row.
        return named == label or (not named and bool(install) and row.get(install_key) == install)

    try:
        with store_lock(store_root):
            refusal = _stores_refusal(store_root)
            if refusal is not None:
                return refusal
            _drop_codes(store_root, lambda code: code.get("for_device_id") == label or theirs(code, "for_install_id"))
            left_the_account(store_root, label)
            # The peer half first: a write that fails here leaves the device rows for the next try to find.
            revoked, installs = gateway_peers.revoke_matching_peers(store_root, theirs)
            rows = read_devices(store_root)
            taken = [device_id for device_id, row in rows.items()
                     if isinstance(row, dict) and row.get("account_device_id") == label]
            if taken:
                write_devices(store_root, {key: row for key, row in rows.items() if key not in taken})
    except (OSError, HarnessLockUnavailable) as exc:
        return StoreRefusal(os_error_reason(exc), str(exc))
    gateway_peers.tell_peers_revoked(store_root, revoked)
    # A call this computer placed is held by the far install's id, and a phone has no peer row to name it. Only with a
    # row that went: Eternia asks again at each read, and the install may be another of the account's devices by then.
    if taken or revoked:
        installs = [*installs, install]
    closed = close_lines(store_root, device_ids=taken, install_ids=installs)
    return Removal(devices=len(taken), peers=len(revoked), closed=closed)


def _drop_codes(store_root: Path | str, theirs: Callable[[dict], bool]) -> None:
    """Drop the codes minted for this device and not redeemed yet, so none makes a new row after this."""

    state = read_pairing(store_root)
    pending = pending_codes(state)
    dropped = [request_id for request_id, code in pending.items() if isinstance(code, dict) and theirs(code)]
    for request_id in dropped:
        del pending[request_id]
    if dropped:
        write_pairing(store_root, state)


def _not_of_this_kind(row, only: str | None) -> StoreRefusal | None:
    # MUTATION: skip this and test_a_bots_remove_takes_no_screen takes the phone's row.
    if only == "bot" and row.kind != DEVICE_KIND_CHANNEL:
        return StoreRefusal(NOT_A_BOT, "this id is a paired device, not a bot")
    # MUTATION: skip this and test_only_a_pairing_made_with_a_code_is_ended_by_its_id takes the account's phone.
    if only == "code" and (row.kind != DEVICE_KIND_DEVICE or row.account_device_id):
        return StoreRefusal(NOT_PAIRED_BY_CODE, "this id is a bot or one of the account's devices")
    return None


def remove_device(store_root: Path | str, device_id: str, *, only: str | None = None) -> Removal | StoreRefusal:
    """Remove one paired device by its own id, and close its lines. An id not paired here is ``unknown_device``. It is
    let in again only by hand (``removed_here``); a bot has no other way in, so nothing is remembered of one. *only*
    refuses every other kind of row: ``bot``, or ``code``, a person's device whose pairing names no account device.
    With ``code`` the pairing ends, not the device: nothing is remembered, and it may pair through the account."""

    try:
        with store_lock(store_root):
            refusal = _stores_refusal(store_root)
            row = None if refusal else serve_gateway_auth.lookup_device(store_root, device_id)
            if row is not None:
                refusal = _not_of_this_kind(row, only)
                # MUTATION: remember with ``only`` too and test_only_a_pairing_made_with_a_code_is_ended_by_its_id finds
                # the phone, and the machine whose old pairing ended, shut out of the account's own pairing.
                if only is None and row.kind != DEVICE_KIND_CHANNEL:
                    remember_removed(store_root, account_device_id=row.account_device_id, machine_id=row.machine_id)
    except (OSError, HarnessLockUnavailable) as exc:
        return StoreRefusal(os_error_reason(exc), str(exc))
    if refusal is not None:
        return refusal
    outcome = serve_gateway_auth.revoke_device(store_root, device_id)
    if isinstance(outcome, StoreRefusal):
        return outcome
    return Removal(devices=1, closed=close_lines(store_root, device_ids=(outcome.device_id,)), record=outcome)


def remove_peer(store_root: Path | str, peer_install_id: str, *, announced: bool = False) -> Removal | StoreRefusal:
    """Refuse one paired install from here on, and close its lines; its row is kept, marked revoked. It is let in again
    only by hand (``removed_here``)."""

    try:
        with store_lock(store_root):
            refusal = _stores_refusal(store_root)
            row = None if refusal else gateway_peers.lookup_peer(store_root, peer_install_id)
            if row is not None:
                remember_removed(store_root, account_device_id=row.account_device_id, install_id=row.peer_install_id,
                                 machine_id=row.machine_id)
    except (OSError, HarnessLockUnavailable) as exc:
        return StoreRefusal(os_error_reason(exc), str(exc))
    if refusal is not None:
        return refusal
    outcome = gateway_peers.revoke_peer(store_root, peer_install_id, announced=announced)
    if isinstance(outcome, StoreRefusal):
        return outcome
    return Removal(peers=1, closed=close_lines(store_root, install_ids=(outcome.peer_install_id,)), record=outcome)
