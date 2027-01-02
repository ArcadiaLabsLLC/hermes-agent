"""Whether an account may read a shared realm and is KNOWN not to publish it: what a change there is refused for, since
it could never reach the realm.

A missing answer is never one: with no answer from the backend and no word from Eternia, or a realm with no server,
this says no and the change goes on.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.workspace_access.access import Access, AccessCheck, AccessReader, Intent

__layer__ = "stores"
__all__ = ["account_may_only_read", "known_only_read", "may_only_read"]


def may_only_read(reader: Any, realm: Any) -> bool:
    """*reader* reads *realm* and is known not to publish it."""

    # MUTATION: drop the read half and test_an_add_where_you_may_only_read's stranger learns the workspace exists.
    return bool(realm.server_id) and AccessCheck(reader, intent=Intent.WRITE).realm(realm) is Access.DENIED \
        and AccessCheck(reader).realm(realm) is Access.ALLOWED


def account_may_only_read(realm: Any, scope: str | None = None) -> bool | None:
    """:func:`may_only_read` for the account *scope*, else for the one whose rights this process was told: an agent's
    own add names none, and this computer's account publishes what it adds. ``None``: nothing said so, and this
    process was told nothing, so another may know."""

    from agent_runtime.realm_membership import known_account

    told = known_account()
    account = scope or told
    if account and may_only_read(AccessReader(account, False, account == told), realm):
        return True
    return None if told is None else False


def known_only_read(realm: Any, scope: str | None = None) -> bool:
    """:func:`account_may_only_read`; a process Eternia tells nothing asks the serve."""

    from agent_runtime.realm_membership import told_only_read

    known = account_may_only_read(realm, scope)
    # MUTATION: never ask the serve and test_an_agents_own_add's tool seats an agent the realm never gets.
    return told_only_read(realm.id) if known is None else known
