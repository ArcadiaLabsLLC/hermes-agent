"""The store feature's live state in one serve: the store bus's listeners (``vocabulary.serve_scope``).

Owner 2026-12-20, option B: the store bus was a module list every serve in the process shared, so one serve's
listener heard another serve's writes and outlived its serve. Now each serve scope holds one
:class:`StoreOwner`, made on the first read inside that scope and cleared when the scope closes. Only this
feature reads it (:mod:`agent_runtime.store.store_events`); outside a serve there is none, so a write tells
nobody.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from typing import Any

from agent_runtime.vocabulary import owner_of

__layer__ = "stores"

__all__ = ["StoreListener", "StoreOwner", "store_owner"]

StoreListener = Callable[[str, Mapping[str, Any]], None]


class StoreOwner:
    """One serve's store listeners, each kept once, in the order they were added."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: list[StoreListener] = []

    def add_listener(self, listener: StoreListener) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def listeners(self) -> tuple[StoreListener, ...]:
        with self._lock:
            return tuple(self._listeners)

    def close(self) -> None:
        with self._lock:
            self._listeners.clear()


def store_owner() -> StoreOwner | None:
    """This serve's store owner; ``None`` outside a serve."""

    # MUTATION: answer one process-wide owner and test_two_serves_in_one_process_each_hear_only_their_own_store_writes reddens.
    return owner_of(StoreOwner)
