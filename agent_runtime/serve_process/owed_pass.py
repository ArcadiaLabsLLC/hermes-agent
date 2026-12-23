"""The serve's one-second pass over what is owed between chats: an agent request that ended is answered to its sender,
what a Work run left is settled, a realm re-key that waited for either runs, and parsed skill files are written back."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from itertools import count
from pathlib import Path
from queue import SimpleQueue
from typing import Any

__layer__ = "lanes"
__all__ = ["start_owed_pass"]

logger = logging.getLogger(__name__)

_TICK_SECONDS = 1.0
#: Every this many passes, what this process parsed is written for the next one to read.
_WRITE_BACK_EVERY = 15
#: Calls to paired installs that may be open at the same time; one may last as long as the far turn.
_MAX_FAR_CALLS = 4


def _pass(in_background: Callable[..., Any]) -> None:
    from agent_runtime.agent_requests import settle_requests
    from agent_runtime.realm_rekey import retry_owed_rekeys
    from agent_runtime.running_work import build_running_work
    from agent_runtime.work import engine_hooks, settle_runs

    settle_requests(in_background, build_running_work)
    settle_runs(**engine_hooks())
    retry_owed_rekeys(in_background)


def start_owed_pass(*, stop_event: threading.Event, home: Path | str, head_home: Path | str | None = None) -> threading.Thread:
    """Run the pass on a daemon thread until *stop_event* is set. *home* is the serve's request home and *head_home* its
    head fallback, captured at boot and bound for every pass and every background call."""

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.vocabulary import start_serve_thread

    calls: SimpleQueue[tuple[Any, ...] | None] = SimpleQueue()
    workers: list[threading.Thread] = []

    def _guarded(call: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        try:
            with process_home_scope(home, head_home=head_home):
                call(*args, **kwargs)
        except Exception:
            logger.warning("what is owed between chats was not settled in this pass", exc_info=True)

    def _in_background(call: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        calls.put((call, args, kwargs))
        # MUTATION: start them as plain threads and test_serve_threads_start_bound reddens.
        if len(workers) < _MAX_FAR_CALLS:
            workers.append(start_serve_thread(_work, name="harness-serve-owed-call"))

    def _work() -> None:
        while (item := calls.get()) is not None and not stop_event.is_set():
            call, args, kwargs = item
            _guarded(call, *args, **kwargs)

    def _loop() -> None:
        from agent_runtime.store import flush_disk_tiers

        try:
            for passes in count(1):
                if stop_event.is_set():
                    break
                _guarded(_pass, _in_background)
                if passes % _WRITE_BACK_EVERY == 0:
                    _guarded(flush_disk_tiers)
                stop_event.wait(_TICK_SECONDS)
        finally:
            for _ in range(_MAX_FAR_CALLS):
                calls.put(None)

    return start_serve_thread(_loop, name="harness-serve-owed")
