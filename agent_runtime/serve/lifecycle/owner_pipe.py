"""Windows: the eight threads that wait on the chat owner's control pipe sleep until somebody comes or the owner stops.

Upstream's ``_accept`` gives up after half a second, takes its accept back and asks anew, only to see whether the pipe
is to stop: 960 wake-ups a minute with nobody there. Here it waits for both at once. Who may speak on the pipe, how much
and for how long is upstream's ``_run`` and ``_peer_subject``, which are called as they are.
"""

from __future__ import annotations

import functools
import logging
import threading
from typing import Any

from agent_runtime.store import ring

__layer__ = "lanes"
__all__ = ["wait_at_the_pipe_until_somebody_comes"]

logger = logging.getLogger(__name__)

_STOPS = "_eternia_stops"  # on the server: the event of Windows that stands for its ``_stop``
_FOREVER = 0xFFFFFFFF
_TAKEN_BACK = 995  # ERROR_OPERATION_ABORTED


def wait_at_the_pipe_until_somebody_comes(native: Any) -> None:
    """``native``: ``gateway.runtime_bootstrap_windows``, once it is whole. Only a server made afterwards sleeps so."""
    try:
        server = native.NativeControlServer
        start, run, close, accept = server.start, server._run, server.close, native._accept
    except AttributeError:  # raised here it would leave the owner without its pipe; test_quiet_pipe says it first
        logger.warning("the control pipe keeps looking twice a second: upstream changed it", exc_info=True)
        return
    if hasattr(accept, "__wrapped__"):
        return
    here = threading.local()

    @functools.wraps(start)
    def starts(self: Any) -> None:
        # Stays set once it is set: a worker that asks a moment later is told too.
        setattr(self, _STOPS, native._native().CreateEventW(0, True, False, None))
        start(self)

    @functools.wraps(run)
    def runs(self: Any, *args: Any, **kwargs: Any) -> None:
        here.stops = getattr(self, _STOPS, None)
        run(self, *args, **kwargs)

    @functools.wraps(accept)
    def accepts(handle: Any, budget: float) -> bool:
        if (stops := getattr(here, "stops", None)) is None:
            return accept(handle, budget)
        win = native._native()
        asked = win.ConnectNamedPipe(handle, overlapped=True)
        # Of two that are set the first is named: a client that is there is served, the owner may stop as it likes.
        if win.WaitForMultipleObjects([asked.event, stops], False, _FOREVER) != win.WAIT_OBJECT_0:
            asked.cancel()
        # A client may come between the wait's end and the cancel. The answer then is that it came, and it is served.
        # MUTATION: answer False once it is cancelled and test_a_client_that_comes_while_the_owner_stops_is_served reddens.
        _, error = asked.GetOverlappedResult(True)
        if error and error != _TAKEN_BACK:
            raise OSError(None, "runtime pipe accept failed", None, error)
        return not error

    @functools.wraps(close)
    def closes(self: Any) -> None:
        self._stop.set()  # first: a worker that wakes looks at it
        stops = getattr(self, _STOPS, None)
        if stops is not None:
            native._native().SetEvent(stops)
            # The serve's standing question came back since ``let_the_askers_go``, and holds a worker again.
            ring("ending")
        close(self)  # raises where a worker is still there: that one may yet ask for the event
        if stops is not None:
            setattr(self, _STOPS, None)
            native._native().CloseHandle(stops)

    server.start, server._run, server.close, native._accept = starts, runs, closes, accepts
