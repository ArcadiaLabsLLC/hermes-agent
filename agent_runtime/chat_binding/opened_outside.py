"""The chats upstream opens itself when somebody writes to an agent's bot: whose each is, and whether it is a guest's.

What connects bots hands both answers in; without one no chat is anybody's outside.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["own_chats_opened_outside", "whose_outside", "with_a_guest"]

_answers: list[Callable[..., Any]] = [lambda home, source: None, lambda home, chat: False]


def own_chats_opened_outside(whose: Callable[..., Any], guests: Callable[..., bool]) -> None:
    _answers[:] = whose, guests


def whose_outside(home: Path, source: Any) -> dict[str, Any] | None:
    """What ``stamp_chat_owner`` is told of a new chat from ``source`` in the profile at ``home``; None: no bot's."""
    return _answers[0](home, source)


def with_a_guest(home: Path, chat: Mapping[str, Any]) -> bool:
    """Whether the chat, by its first row, is with somebody who is not marked as the owner at this moment."""
    return _answers[1](home, chat)
