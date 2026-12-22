"""Which account this namespace belongs to, and whether a caller is proven to be on it, asked offline of what pairing
stored, never of the call or the hello.

The account's Eternia pairs only a device it reads in its own account's device list, through
``runtime.gateway.introduce`` (this computer's console alone): the row then holds that device's account id, its machine
and the account. A code typed at ``harness gateway pair`` stores no account id and proves nothing. That console is
itself taken at its word, so an account with no device paired yet has its shared workspaces too. Only an account's
namespace (its Developer Edition sandbox too) has one account, so the base root and a profile's never answer; nor does
one whose introduced devices name two accounts, since which is its own cannot be told. The workspace access rule
(``workspace_access.AccessReader.own``) is the one reader of this proof.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

__layer__ = "stores"

__all__ = ["is_namespace_account", "on_own_account"]


def _in_an_accounts_namespace() -> bool:
    from agent_runtime.devices import own_namespace
    from agent_runtime.install_roots import namespace_kind

    # MUTATION: answer True and test_paired_account_writes' base-root device changes the realm unasked.
    return namespace_kind(own_namespace()) in ("account", "account-sandbox")


def _introduced() -> list[Any]:
    from agent_runtime.devices import list_devices, peer_store_root

    return [row for row in list_devices(peer_store_root()) if row.account_device_id and row.machine_id]


def is_namespace_account(scope: str | None) -> bool:
    """Whether the account *scope*, as this computer's own code or console names it, is this namespace's: an account's
    namespace, whose introduced devices (none is needed) name no other. Never asked of what a device states."""

    # MUTATION: drop the last arm and test_paired_account_reads' console naming another account reads the realm.
    return bool(scope) and _in_an_accounts_namespace() and {row.client_scope for row in _introduced()} <= {scope}


def on_own_account(caller: Any, scope: str | None, *, grant_current: Callable[[], bool] | None = None) -> bool:
    """Whether *caller*, answered as the account *scope*, is proven to be on this namespace's own account: a device by
    its introduced row, a phone's grant to a computer by the phone's live sign-in (*grant_current*). This computer's
    own console is who introduces devices, so its word is what an introduction would rest on: it needs none."""

    from agent_runtime.vocabulary import (
        CALLER_COMPUTER, CALLER_DEVICE, CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, COMPUTER_GRANT_ACCOUNT,
        DEVICE_KIND_DEVICE)

    kind = getattr(caller, "kind", None)
    if kind == CALLER_COMPUTER:
        return (bool(scope) and _in_an_accounts_namespace() and caller.computer_grant == COMPUTER_GRANT_ACCOUNT
                and grant_current is not None and grant_current())
    if kind in (CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER):
        return is_namespace_account(scope)
    # MUTATION: drop the namespace's arm and the test's namespace holding two accounts' devices lets either change it.
    return (kind == CALLER_DEVICE and caller.device_kind == DEVICE_KIND_DEVICE and is_namespace_account(scope) and any(
        row.device_id == caller.device_id and row.machine_id == caller.machine_id and row.kind == DEVICE_KIND_DEVICE
        and not row.revoked and not row.expired for row in _introduced()))
