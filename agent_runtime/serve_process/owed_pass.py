"""The serve's one-second pass over what is owed between chats: an agent request that ended is answered to its sender,
what a Work run left is settled, and a realm re-key that waited for either runs."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["start_owed_pass"]

logger = logging.getLogger(__name__)

_TICK_SECONDS = 1.0
#: Calls to paired installs that may be open at the same time; one may last as long as the far turn.
_MAX_FAR_CALLS = 4


def _pass(in_background: Callable[..., Any]) -> None:
    from agent_runtime.agent_requests import settle_requests
    from agent_runtime.realm_rekey import retry_owed_rekeys
    from agent_runtime.work import engine_hooks, settle_runs

    settle_requests(in_background)
    settle_runs(**engine_hooks())
    retry_owed_rekeys(in_background)


def start_owed_pass(*, stop_event: threading.Event, home: Path | str) -> threading.Thread:
    """Run the pass on a daemon thread until *stop_event* is set. *home* is the serve's request home, captured at boot
    and bound for every pass and every background call."""

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.vocabulary import start_serve_thread

    pool = ThreadPoolExecutor(max_workers=_MAX_FAR_CALLS, thread_name_prefix="harness-serve-owed")

    def _guarded(call: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        try:
            with process_home_scope(home):
                call(*args, **kwargs)
        except Exception:
            logger.warning("what is owed between chats was not settled in this pass", exc_info=True)

    def _in_background(call: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        pool.submit(_guarded, call, *args, **kwargs)

    def _loop() -> None:
        try:
            while not stop_event.is_set():
                _guarded(_pass, _in_background)
                stop_event.wait(_TICK_SECONDS)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    return start_serve_thread(_loop, name="harness-serve-owed")
