"""What a running turn holds of a permission that counts turns, and what is left of it once the turn is over.

The count is spent before the model is asked (``turn_permission``), so the store no longer shows the right the turn
runs under: the turn's own context does. A helper copies that context and may outlive the turn. Its wider right ends
with the turn: its tool block and its command envelope then answer what the chat has without the grant.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

__layer__ = "models"
__all__ = ["TurnGrant", "ended_grant", "hold_turn_grant", "turn_grant"]


@dataclass(slots=True)
class TurnGrant:
    """``permission``: the record the turn runs under, None when it may not use the one its chat has. A wider one also
    carries the mode and the block the chat has without it."""

    subject: str
    session_id: str
    permission: Any = None
    mode_after: str | None = None
    block_after: frozenset[str] = frozenset()
    over: bool = False


_held: ContextVar[TurnGrant | None] = ContextVar("turn_counted_permission", default=None)


@contextmanager
def hold_turn_grant(grant: TurnGrant) -> Iterator[None]:
    token = _held.set(grant)
    try:
        yield
    finally:
        # MUTATION: drop this and test_a_helper_loses_the_wider_right_when_its_turn_ends runs the blocked tool.
        grant.over = True
        _held.reset(token)


def turn_grant(subject: str, session_id: str | None) -> TurnGrant | None:
    """What this turn holds for the chat; None when nothing counts turns, or its wider right is over."""

    held = _held.get()
    if held is None or (held.subject, held.session_id) != (subject, session_id) or ended_grant() is held:
        return None
    return held


def ended_grant() -> TurnGrant | None:
    """The wider right of the turn this context was copied from, once that turn is over."""

    held = _held.get()
    return held if held is not None and held.over and held.mode_after is not None else None
