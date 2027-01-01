"""The count of a message's tokens is remembered by what the message says, not by where it lies in memory.

Upstream remembers it by the address of each text and keeps the texts, so that an address stays true. The gateway reads
a chat's history afresh for every message: new addresses, so each turn counted the whole history again and kept another
copy of it, and a closed chat's copies stayed. By its contents a message is found again, and no text is kept.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["remember_counts_by_contents"]

#: A text up to this long is its own key. A longer one is known by its length and Python's hash of it, 64 bits that no
#: sender can aim at: Python keeps it with the text, so only the first look at each costs anything.
_ITSELF = 64


def remember_counts_by_contents(metadata: Any) -> None:
    """``metadata``: ``agent.model_metadata``, once it is whole."""
    metadata._msg_fingerprint = _by_contents


def _by_contents(value: Any, pins: list) -> Any:
    """``agent.model_metadata._msg_fingerprint`` with nothing pinned. Equal for equal messages only: of a number its
    kind too, of a mapping its order, as the count goes by both."""
    if value is None or value is True or value is False:
        return value
    kind = type(value)
    if kind is str:
        # MUTATION: key by id(value) and test_a_history_read_again_is_not_counted_again counts all of it each turn.
        return value if len(value) <= _ITSELF else ("s", len(value), hash(value))
    if kind is dict:
        return "d", *[(_by_contents(key, pins), _by_contents(its, pins)) for key, its in value.items()]
    if kind is list or kind is tuple:
        return "l" if kind is list else "t", *[_by_contents(each, pins) for each in value]
    if kind is int or kind is float:
        return "n", kind.__name__, repr(value) if kind is float else value
    raise ValueError("unfingerprintable message value")
