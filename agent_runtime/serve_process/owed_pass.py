"""The serve's pass, each second while something is owed, over what is owed between chats: an agent request that ended is answered to its sender,
what a Work run left is settled, a realm re-key that waited for either runs, and parsed skill files are written back."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from queue import SimpleQueue
from typing import Any

__layer__ = "lanes"
__all__ = ["start_owed_pass"]

logger = logging.getLogger(__name__)

_TICK_SECONDS = 1.0
#: With nothing owed it sleeps until a note is written, here or by the chats' process, and no longer than this. As often,
#: what this process parsed is written for the next one to read.
_REST_SECONDS = 15.0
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


def _owed() -> bool:
    from agent_runtime.realm_rekey import pending_rekeys
    from agent_runtime.turn_requests import runs_noted

    return runs_noted() or bool(pending_rekeys())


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
        from agent_runtime.store import RING_LOG, RING_OWED, flush_disk_tiers, wake_on

        noted, write_back = threading.Event(), time.monotonic() + _REST_SECONDS
        wake_on(RING_OWED, noted)
        wake_on(RING_LOG, noted)  # and the serve's end
        try:
            while not stop_event.is_set():
                noted.clear()
                _guarded(_pass, _in_background)
                if time.monotonic() >= write_back:
                    _guarded(flush_disk_tiers)
                    write_back = time.monotonic() + _REST_SECONDS
                rests = False
                try:
                    with process_home_scope(home, head_home=head_home):
                        rests = not _owed()
                except Exception:
                    logger.warning("whether anything is owed could not be read", exc_info=True)
                # MUTATION: rest although something is owed and test_an_owed_answer_is_looked_at_each_second_and_nothing_owed_is_not waits.
                (noted if rests else stop_event).wait(_REST_SECONDS if rests else _TICK_SECONDS)
        finally:
            for _ in range(_MAX_FAR_CALLS):
                calls.put(None)

    return start_serve_thread(_loop, name="harness-serve-owed")
