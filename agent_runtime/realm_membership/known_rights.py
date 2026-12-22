"""What this computer's Eternia last said its signed-in account may publish: ``{realm id: can publish}``, the backend's
own answer as Eternia read it, handed over ``runtime.realm.rights.set`` (this computer's console alone).

Held in memory only, for one account; a process has one namespace, and the handler takes only that namespace's account
(``devices.is_namespace_account``). A new hand-over replaces it whole and a sign-out clears it. ``workspace_access.AccessCheck`` is its one reader, and only where the backend itself cannot be
asked: a real answer always wins.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Mapping

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

__all__ = ["known_publish_right", "remember_publish_rights"]

#: ``(account, {realm id: can publish})``, replaced whole and never edited.
_KNOWN: tuple[str, Mapping[str, bool]] | None = None


def remember_publish_rights(scope: str, rights: Mapping[str, bool] | None) -> None:
    """Replace what is known by *rights*, or forget it (``None``). Forgetting another account's leaves what is known."""

    global _KNOWN
    if rights is None:
        if _KNOWN is not None and _KNOWN[0] == scope:
            _KNOWN = None
        return
    _KNOWN = (scope, MappingProxyType(dict(rights)))


def known_publish_right(scope: str, realm_id: str) -> bool | None:
    """Whether account *scope* may publish realm *realm_id*, as Eternia last said; ``None`` when it has not."""

    known = _KNOWN
    # MUTATION: drop the account's check and test_known_rights' second account runs by the first one's right.
    if known is None or known[0] != scope:
        return None
    return known[1].get(realm_id)


def _reset() -> None:
    global _KNOWN
    _KNOWN = None


register_process_state(__name__, _reset, holds=("_KNOWN",))
