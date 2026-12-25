"""The devices a person removed on this computer alone: each waits outside until a person here lets it in by hand.

Kept in ``devices.json`` beside the rows (:mod:`.store`). A pairing the account starts names whose device asks, so it
is refused here; a code made by hand at this computer's terminal names nobody, so using one is the person's yes and
lifts the removal of the device that used it. Removing the device from the account ends its entry too: what signs in
after that is a new device. Every function's caller holds ``store_lock``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL

from ..gateway_pairing_codes import pending_codes
from ..hello_address import clean_machine_id
from .records import StoreRefusal
from .store import clean_name, read_pairing, read_removed_here, write_pairing, write_removed_here

__layer__ = "stores"

REMOVED_HERE = "removed_here"


def remember_removed(store_root: Path | str, *, account_device_id: Any, install_id: Any = None,
                     machine_id: Any = None) -> None:
    """A paired device or install is being removed by hand. Its unused codes go, and so do those made by
    hand for nobody in particular: only a code made from now on lets it in."""

    entry = {"account_device_id": clean_name(account_device_id) or None,
             "install_id": str(install_id or "").strip() or None,
             "machine_id": clean_machine_id(machine_id)}
    if not any(entry.values()):
        return
    kept = read_removed_here(store_root)
    if entry not in kept:
        write_removed_here(store_root, [*kept, entry])
    state = read_pairing(store_root)
    pending = pending_codes(state)
    # MUTATION: keep every code and test_a_device_removed_here_is_let_in_only_by_hand lets it in with an old one.
    for request_id in [key for key, code in pending.items() if _by_hand(code) or _names_asker(entry, *_asker(code))]:
        del pending[request_id]
    write_pairing(store_root, state)


def removed_here_refusal(store_root: Path | str, *, account_device_id: Any = None, install_id: Any = None,
                         machine_id: Any = None) -> StoreRefusal | None:
    """Why the account's own pairing may not let this device in; ``None`` when nobody removed it here."""

    asker = clean_name(account_device_id), str(install_id or "").strip(), clean_machine_id(machine_id)
    # MUTATION: answer None and test_a_device_removed_here_is_let_in_only_by_hand reddens.
    if not any(_names_asker(entry, *asker) for entry in read_removed_here(store_root)):
        return None
    return StoreRefusal(REMOVED_HERE, "this device was removed on this computer; a pairing code made here by hand "
                                      "lets it in again")


def let_in_by_hand(store_root: Path | str, code: dict[str, Any], *, install_id: Any = None,
                   machine_id: Any = None) -> None:
    """A device came in with *code*. Made by hand, it ends that device's own entries, by install where both name one,
    else by machine; made for a named device, it ends none."""

    if not _by_hand(code):
        return
    install, machine = str(install_id or "").strip(), clean_machine_id(machine_id)

    def same(entry: dict[str, Any]) -> bool:
        if install and entry.get("install_id"):
            return entry["install_id"] == install
        return bool(machine) and entry.get("machine_id") == machine

    _keep_entries(store_root, lambda entry: not same(entry))


def left_the_account(store_root: Path | str, account_device_id: str) -> None:
    """The device was removed from the account. By its own id alone: an install may be another device's by now."""

    _keep_entries(store_root, lambda entry: entry.get("account_device_id") != account_device_id)


def _keep_entries(store_root: Path | str, wanted: Any) -> None:
    held = read_removed_here(store_root)
    kept = [entry for entry in held if wanted(entry)]
    if kept != held:
        write_removed_here(store_root, kept)


def _names_asker(entry: dict[str, Any], account_device_id: str | None, install_id: str | None, machine_id: str | None) -> bool:
    """The machine alone decides only for a device that was paired by hand and carries no other name."""

    account, install = entry.get("account_device_id"), entry.get("install_id")
    if not account and not install:
        return bool(machine_id) and entry.get("machine_id") == machine_id
    return bool((account and account == account_device_id) or (install and install == install_id))


def _asker(code: Any) -> tuple[str | None, str | None, str | None]:
    if not isinstance(code, dict):
        return None, None, None
    return (code.get("for_device_id") or code.get("account_device_id"), code.get("for_install_id"),
            code.get("for_machine_id"))


def _by_hand(code: Any) -> bool:
    return isinstance(code, dict) and code.get("device_kind") != DEVICE_KIND_CHANNEL and not any(_asker(code))
