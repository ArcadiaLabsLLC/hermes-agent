"""Windows: the eight threads that wait on the chat owner's control pipe sleep until somebody comes, and a stop comes to
them as somebody too.

Upstream's wait ends twice a second to look whether the owner stops. Here it goes on, and the stop knocks at each place
that still waits. A place somebody came to takes nobody else, and upstream lets it go without opening it again. Taking
the wait back leaves it open to a client nobody reads any more: that one hears "the pipe is being closed", and the
start of a chat then takes the owner for one that refuses it, not for one that is gone.

Who may speak on the pipe, and how one is served, is upstream's `_run` and `_peer_subject`, which are called as they are.
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any

from agent_runtime.store import ring

__layer__ = "lanes"
__all__ = ["wait_at_the_pipe_until_somebody_comes"]

logger = logging.getLogger(__name__)

_A_DAY = 86400.0
_KNOCKS_FOR = 5.0  # seconds, as long as upstream waits for a worker


def wait_at_the_pipe_until_somebody_comes(native: Any) -> None:
    """``native``: ``gateway.runtime_bootstrap_windows``, once it is whole."""
    try:
        server = native.NativeControlServer
        close, accept = server.close, native._accept
    except AttributeError:  # raised here it would leave the owner without its pipe; test_quiet_pipe says it first
        logger.warning("the control pipe keeps looking twice a second: upstream changed it", exc_info=True)
        return
    if hasattr(accept, "__wrapped__"):
        return

    @functools.wraps(accept)
    def accepts(handle: Any, _budget: float) -> bool:
        return accept(handle, _A_DAY)

    @functools.wraps(close)
    def closes(self: Any) -> None:
        self._stop.set()  # first: a worker that wakes looks at it
        until = time.monotonic() + _KNOCKS_FOR
        for thread in self._threads:
            # Only while one of its own lives: the name may be another owner's by now.
            while thread.is_alive() and time.monotonic() < until:
                # MUTATION: knock once for each worker, not until it is gone, and one that was just going to wait stays.
                if not _knock(native, self.home):
                    # The serve's standing question came back since ``let_the_askers_go``, and holds a worker again.
                    ring("ending")
                    thread.join(0.02)
        close(self)

    server.close, native._accept = closes, accepts


def _knock(native: Any, home: Any) -> bool:
    """Come to a place that waits and go again. False where none waits: each is taken, or gone."""
    from gateway.control_socket import windows_pipe_name

    win = native._native()
    try:
        # As upstream's own clients: whoever holds the pipe may know this process, never act as it.
        handle = win.CreateFile(windows_pipe_name(home), win.GENERIC_READ | win.GENERIC_WRITE, 0, win.NULL,
                                win.OPEN_EXISTING, native._PIPE_CLIENT_SQOS, win.NULL)
    except OSError:
        return False
    win.CloseHandle(handle)
    return True
