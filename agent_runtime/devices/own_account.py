"""Which account this namespace belongs to, and whether a caller is proven to be on it, asked offline of what pairing
stored, never of the call or the hello.

The account's Eternia pairs only a device it reads in its own account's device list, through
``runtime.gateway.introduce`` (this computer's console alone): the row then holds that device's account id, its machine
and the account. A code typed at ``harness gateway pair`` stores no account id and proves nothing. Only an account's
namespace (its Developer Edition sandbox too) has one account, so the base root and a profile's never answer; nor does
one whose introduced devices name two accounts, since which is its own cannot be told. The workspace access rule
(``workspace_access.AccessReader.own``) is the one reader of this proof.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

__layer__ = "stores"

__all__ = ["namespace_account", "on_own_account"]


def _introduced() -> list[Any]:
    from agent_runtime.devices import list_devices, own_namespace, peer_store_root
    from agent_runtime.install_roots import namespace_kind

    # MUTATION: skip this and test_paired_account_writes' base-root device changes the realm unasked.
    if namespace_kind(own_namespace()) not in ("account", "account-sandbox"):
        return []
    return [row for row in list_devices(peer_store_root()) if row.account_device_id and row.machine_id]


def _sole_account(rows: list[Any]) -> str | None:
    named = {row.client_scope for row in rows}
    # MUTATION: drop this and the test's namespace holding two accounts' devices lets either change the realm.
    return named.pop() if len(named) == 1 else None


def namespace_account() -> str | None:
    """The one account every device introduced here names, or ``None`` when that cannot be told."""

    return _sole_account(_introduced())


def on_own_account(caller: Any, scope: str | None, *, grant_current: Callable[[], bool] | None = None) -> bool:
    """Whether *caller*, answered as the account *scope*, is proven to be on this namespace's own account: a device by
    its introduced row, a phone's grant to a computer by the phone's live sign-in (*grant_current*), this computer's
    own console by naming the account its introduced devices name."""

    from agent_runtime.vocabulary import (
        CALLER_COMPUTER, CALLER_DEVICE, CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, COMPUTER_GRANT_ACCOUNT,
        DEVICE_KIND_DEVICE)

    kind = getattr(caller, "kind", None)
    if not scope:
        return False
    if kind == CALLER_COMPUTER:
        from agent_runtime.devices import own_namespace
        from agent_runtime.install_roots import namespace_kind

        return (namespace_kind(own_namespace()) in ("account", "account-sandbox")
                and caller.computer_grant == COMPUTER_GRANT_ACCOUNT and grant_current is not None and grant_current())
    if kind not in (CALLER_DEVICE, CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER):
        return False
    rows = _introduced()
    if _sole_account(rows) != scope:
        return False
    if kind != CALLER_DEVICE:
        return True
    return caller.device_kind == DEVICE_KIND_DEVICE and any(
        row.device_id == caller.device_id and row.machine_id == caller.machine_id and row.kind == DEVICE_KIND_DEVICE
        and not row.revoked and not row.expired for row in rows)
