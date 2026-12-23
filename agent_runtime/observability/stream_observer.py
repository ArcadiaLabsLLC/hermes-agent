"""The plugin's ``on_stream_delta`` observer, registered only while a persona turn runs.

Upstream reads "any ``on_stream_*`` callback registered" as "this agent has a stream consumer"
(``_has_stream_consumers``), which flips its streaming, spinner and post-response-mute decisions;
registered at plugin load, the observer made every agent in the process a streaming consumer. The plugin
hands its ``register_hook`` over at load (``install_stream_observer``); the first armed turn registers
the observer, the last one out disposes it.
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

logger = logging.getLogger(__name__)

_ARM_LOCK = threading.Lock()
_ARM: dict[str, Any] = {"register_hook": None, "delta": None, "turns": 0, "lease": None}


def install_stream_observer(register_hook: Callable[[str, Callable[..., Any]], Any], delta: Callable[..., Any]) -> None:
    """The plugin's ``ctx.register_hook`` and its observer, kept for the persona lane to arm with; nothing is
    registered here. A reload hands fresh ones; turns already armed keep their lease."""
    with _ARM_LOCK:
        _ARM["register_hook"], _ARM["delta"] = register_hook, delta


def _dispose(lease: Any) -> None:
    getattr(lease, "dispose", lambda: None)()


@contextmanager
def stream_observer_armed() -> Iterator[None]:
    """Register the observer for as long as at least one persona turn is inside."""
    with _ARM_LOCK:
        _ARM["turns"] += 1
        if _ARM["turns"] == 1 and _ARM["register_hook"] is not None:
            try:
                _ARM["lease"] = _ARM["register_hook"]("on_stream_delta", _ARM["delta"])
            except Exception:  # a turn whose reply is not spoken still runs
                logger.warning("the stream observer could not be registered", exc_info=True)
    try:
        yield
    finally:
        with _ARM_LOCK:
            _ARM["turns"] -= 1
            lease = None
            if _ARM["turns"] == 0:
                lease, _ARM["lease"] = _ARM["lease"], None
        _dispose(lease)


def reset_for_tests() -> None:
    """Every global back the way a fresh import leaves it; a lease still held is disposed."""
    with _ARM_LOCK:
        lease = _ARM["lease"]
        _ARM.update(register_hook=None, delta=None, turns=0, lease=None)
    _dispose(lease)


register_process_state(__name__, reset_for_tests, holds=("_ARM",))
