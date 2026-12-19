"""Both sides of a pair keep trying to call each other; the first call to connect is the call.

Row ``RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST`` (owner
2026-11-23: "both devices should try" / "shouldn't they both try to call"). One :class:`CallDialer` per
far install, on its own thread, on EACH side of the pair. While the registry holds a call to that install
(whoever dialled it) the dialer waits for it to end; after a drop it dials again at once, after a little
jitter, and the first side to connect holds the call (a tie is the registry's dedupe rule). A failed dial
backs off 1 s doubling to 30 s, plus jitter. ``dial_once`` is the serve's: it answers the new
:class:`~.call.PairCall` (already offered to the registry), ``True`` after a connection that held and has
ended, ``"stop:<reason>"`` to give up, or anything else to back off and try again.

The reverse lane's dialer (:mod:`..reverse_lane.dialer`) runs on this loop too, with no registry: its round
blocks while its lane is served, so there is no held call to wait on (fork-same-jobs ``dial-retry``).
"""

from __future__ import annotations

import random
import re
import threading
from typing import Any, Callable

from .call import PairCall
from .changes import calls_changed
from .registry import CallRegistry

__layer__ = "lanes"

__all__ = ["CallDialer", "failure_word"]

_WORD = re.compile(r"[a-z_]{1,40}(:[a-z0-9_.-]{1,80})?")


def failure_word(text: str | None) -> str | None:
    """*text* when it is a failure word (``kind`` or ``kind:word``), else its kind when that is one, else
    ``dial_failed``; ``None`` stays ``None``. A free-text outcome never reaches the read."""

    if text is None:
        return None
    if _WORD.fullmatch(text):
        return text
    kind = text.partition(":")[0]
    return kind if re.fullmatch(r"[a-z_]{1,40}", kind) else "dial_failed"

_BACKOFF_FIRST = 1.0
_BACKOFF_MAX = 30.0
#: How often a dialer waiting on a held call looks at its stop flag.
_HELD_POLL = 0.5


class CallDialer:
    """One far install's dial loop."""

    def __init__(self, registry: CallRegistry | None, far_install: str, dial_once: Callable[[], Any], *,
                 backoff_first: float | None = None, backoff_max: float | None = None,
                 jitter: Callable[[], float] = random.random, name: str = "pair-call-dialer",
                 on_stopped: Callable[[], None] | None = None) -> None:
        self._registry = registry
        self.far_install = str(far_install)
        self._dial_once = dial_once
        self._first = float(_BACKOFF_FIRST if backoff_first is None else backoff_first)
        self._max = float(_BACKOFF_MAX if backoff_max is None else backoff_max)
        self._jitter = jitter
        self._stop = threading.Event()
        self._state = "dialing"
        self.stopped_reason: str | None = None
        self.calls_made = 0
        self._last_failure: str | None = None
        self._on_stopped = on_stopped
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self, reason: str = "hung_up") -> None:
        if not self._stop.is_set():
            self.stopped_reason = reason
        self._stop.set()

    @property
    def state(self) -> str:
        return self._state

    @state.setter
    def state(self, value: str) -> None:
        moved, self._state = value != self._state, value
        if moved:
            calls_changed()

    @property
    def last_failure(self) -> str | None:
        """The last dial's failure as its kind word (``unreachable``, ``refused`` or ``refused:<word>``),
        never the text of an exception: only a known word travels on ``runtime.gateway.call.calls``."""
        return self._last_failure

    @last_failure.setter
    def last_failure(self, value: str | None) -> None:
        word = failure_word(value)
        # MUTATION: notify only on a state change and test_a_subscriber_hears_open_redial_and_drop_once_each
        # reddens (a redial's new failure is silent).
        moved, self._last_failure = word != self._last_failure, word
        if moved:
            calls_changed()

    @property
    def stopping(self) -> bool:
        """True once :meth:`stop` was called or a round answered ``stop:<reason>``."""

        return self._stop.is_set()

    def join(self, timeout: float) -> None:
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout)

    @property
    def far_refusal(self) -> str | None:
        """The word the far device refused this side's last dial with (``refused:<word>``), else None."""

        kind, _, word = (self.last_failure or "").partition(":")
        return (word or None) if kind == "refused" else None

    def status(self) -> dict[str, Any]:
        return {"far_install": self.far_install, "state": self.state, "calls_made": self.calls_made,
                "last_failure": self.last_failure, "stopped_reason": self.stopped_reason}

    def _run(self) -> None:
        backoff = self._first
        try:
            while not self._stop.is_set():
                held = self._registry.get(self.far_install) if self._registry is not None else None
                if held is not None:
                    self.state = "connected"
                    while held.is_open and not self._stop.is_set():
                        held.wait_closed(_HELD_POLL)
                    if self._stop.is_set():
                        break
                    # MUTATION: ``break`` here when ``not held.outbound`` (the side that accepted the
                    # call leaves the redial to the side that dialled it) and test_pair_call's
                    # test_a_killed_call_fails_its_requests_and_both_sides_redial never gets a call back.
                    self.state = "dialing"
                    backoff = self._first
                    # Both sides redial at once; the jitter spreads them, the registry settles a tie.
                    if self._stop.wait(self._jitter() * self._first * 0.5):
                        break
                    continue
                self.state = "dialing"
                outcome = self._dial_once()
                if outcome is True or isinstance(outcome, PairCall):
                    self.calls_made += 1
                    self.last_failure = None
                    backoff = self._first
                    continue
                text = str(outcome or "dial_failed")
                if text.startswith("stop:"):
                    if not self._stop.is_set():
                        self.stopped_reason = text[5:]
                    self._stop.set()
                    break
                self.last_failure = text
                if self._stop.wait(backoff + self._jitter() * backoff * 0.5):
                    break
                backoff = min(self._max, backoff * 2)
        finally:
            self.state = "stopped"
            if self._on_stopped is not None:
                self._on_stopped()
