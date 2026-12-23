"""``runtime.gateway.devices.remove``: take the account's removed devices, and removed bots, out of this install."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from ..removal import Removal, remove_account_device, remove_device
from ..serve_gateway_auth import StoreRefusal

__layer__ = "lanes"


def gateway_devices_remove(*, devices: Iterable[Mapping[str, Any]] = (),
                           bot_device_ids: Iterable[str] = (),
                           code_device_ids: Iterable[str] = ()) -> dict[str, Any]:
    """Remove each named device: ``{"removed": [...], "failed": [...]}``, one row per id asked.

    A ``removed`` row counts the device rows, peer rows and open lines that went; an id nothing is paired under
    answers zeros, so asking again is safe. ``failed`` names the store's own reason, and that id is asked again.
    """

    from agent_runtime.install_roots import roots

    root = roots.store_root()
    answer: dict[str, Any] = {"removed": [], "failed": []}

    def take(named: dict[str, str], remove: Callable[[], Removal | StoreRefusal]) -> None:
        outcome = remove()
        # A bot already gone; a device's own removal answers zeros by itself.
        if isinstance(outcome, StoreRefusal) and outcome.reason == "unknown_device":
            outcome = Removal()
        if isinstance(outcome, StoreRefusal):
            answer["failed"].append({**named, "reason": outcome.reason})
        else:
            answer["removed"].append({**named, "devices": outcome.devices, "peers": outcome.peers,
                                      "closed": outcome.closed})

    for device in devices:
        account_device_id, install_id = device["account_device_id"], device.get("install_id")
        take({"account_device_id": account_device_id},
             lambda: remove_account_device(root, account_device_id, install_id=install_id))
    for bot_device_id in bot_device_ids:
        take({"bot_device_id": bot_device_id}, lambda: remove_device(root, bot_device_id, only="bot"))
    for code_device_id in code_device_ids:
        take({"code_device_id": code_device_id}, lambda: remove_device(root, code_device_id, only="code"))
    return answer
