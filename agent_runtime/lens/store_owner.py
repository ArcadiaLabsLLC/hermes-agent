"""Lens principals and the single admission rule for monitor rows, children and pushes.

A verified local operator has no scope. An account must match a recorded,
well-formed owner. A missing monitor or unreadable owner confers no authority.
"""

import re
from dataclasses import dataclass
from enum import Enum

from .store_values import LensStoreError, StoreRefusal
from .wire_value import LensRefusal

__layer__ = "stores"


class OwnerRefusal(str, Enum):
    """Why a caller's account scope is refused: the words ``conversation_owner`` already speaks."""

    TURN_UNBOUND = "lens_turn_unbound"
    OPERATOR_REQUIRED = "lens_operator_required"
    INVALID_CLIENT_SCOPE = "invalid_client_scope"
    DEVICE_UNBOUND = "device_account_unbound"
    DEVICE_MISMATCH = "device_account_mismatch"


class LensOwnerError(LensRefusal):
    """The request's scope refused: ``reason`` is an :class:`OwnerRefusal`."""

    reasons = OwnerRefusal
    summary = "Invalid conversation owner."


def valid_owner(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


@dataclass(frozen=True, slots=True)
class LensPrincipal:
    """Created only at verified caller boundaries. No implicit unscoped constructor."""

    scope: str | None

    def __post_init__(self) -> None:
        if self.scope is not None and not valid_owner(self.scope):
            raise LensOwnerError(OwnerRefusal.INVALID_CLIENT_SCOPE)

    def admits(self, owner: object) -> bool:
        if owner is not None and not valid_owner(owner):
            return False
        return self.scope is None or self.scope == owner

    def require_owner(self, owner: str | None) -> None:
        if not self.admits(owner):
            raise LensStoreError(StoreRefusal.NOT_FOUND)

    def require_operator(self) -> None:
        if self.scope is not None:
            raise LensOwnerError(OwnerRefusal.OPERATOR_REQUIRED)

    def predicate(self, column: str) -> tuple[str, tuple[str, ...]]:
        """SQL form of admission, before grouping, cursors and limits. Column is code-owned."""
        if self.scope is None:
            return "1", ()
        return f"{column} IN (SELECT monitor_id FROM monitors WHERE client_scope = ?)", (self.scope,)

    def accepts_change(self, facts: dict) -> bool:
        if facts.get("shared_recipe") is True:
            return True
        return "client_scope" in facts and self.admits(facts["client_scope"])
