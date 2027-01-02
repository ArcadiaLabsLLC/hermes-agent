"""The search for every agent's tool servers that a chat owner starts with, kept beside its start.

One search a profile, a few at once. It only gives the connections a head start: what an agent may use of them is its
turn's own admission (``registration``), which waits here a moment for a server that is still connecting.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Mapping
from contextvars import copy_context

from agent_runtime.mcp.admission.resident import registered_tool_names
from agent_runtime.mcp.admission.transport import _live_mcp_sessions
from agent_runtime.mcp.vocabulary import logger
from agent_runtime.upstream_doors import mcp_tell_starts
from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

#: A person's turn waits for a server until that has had this long since its own process started, or its connection
#: began: one of the usual kind needs 3 to 8 s. The next message has the tools of a slower one, and costs no wait.
SERVERS_START_WITHIN_S = 10.0
#: And no turn waits longer than this, for a server that waits for its own start too. A turn nobody watches waits this
#: long for each of them: nobody sees what was missing and sends it again.
TURN_WAITS_S = 30.0
_AT_ONCE = 3


class _Search:
    __slots__ = ("begun", "done", "look", "own_start")

    def __init__(self, look: Callable[[], object]) -> None:
        self.look, self.done = look, threading.Event()
        self.begun = False
        self.own_start: dict[str, float] = {}  # its servers, by name


class StartSearches:
    """The searches of this process, by ``hermes_home_key``. None in a process that is no chat owner."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._lock, self._stopped = threading.Lock(), False
        self._searches: dict[str, _Search] = {}
        self._threads: list[threading.Thread] = []

    def begin(self, looks: Mapping[str, Callable[[], object]],
              when: Callable[[Callable[[], object]], object] = lambda go: go()) -> None:
        """*when* is handed what begins the searches and calls it once. A turn that comes earlier has its own begin."""
        self._searches = {home: _Search(look) for home, look in looks.items()}

        def go() -> None:
            # MUTATION: leave the stop out and test_a_stop_before_the_chats_open_begins_no_search finds a thread.
            for _ in range(0 if self._stopped else min(_AT_ONCE, len(looks))):
                self._run_beside(self._one_after_another)

        when(go)

    def still_connecting(self, servers: Iterable[str], *, watched: bool, stopped: Callable[[], object] | None = None,
                         tell: Callable[[frozenset[str]], object] | None = None) -> frozenset[str]:
        """The ones of this turn's *servers* that the start's search is still busy with, after a wait. A profile the
        search had not come to goes first. ``stopped``: somebody ended the turn meanwhile. ``tell``: called with what
        is waited for as a wait begins, and with nothing at its end."""
        from hermes_constants import hermes_home_key

        search = self._searches.get(hermes_home_key())
        if not servers or search is None or search.done.is_set() or not (missing := _not_there(servers)):
            return frozenset()
        if self._claim(search):
            self._run_beside(self._look, search)
        until = time.monotonic() + TURN_WAITS_S

        def worth_a_wait() -> bool:
            now = time.monotonic()
            # MUTATION: wait alike and test_a_silent_tool_server_holds_up_no_chat's unattended run goes without its tool.
            # MUTATION: count from the search's start and test_a_server_has_its_time_from_its_own_start loses the first.
            return now < until and any(not watched or now < search.own_start.get(name, now) + SERVERS_START_WITHIN_S
                                       for name in missing)

        if not worth_a_wait():
            return missing
        tell = tell or (lambda _names: None)
        tell(missing)
        try:
            # MUTATION: leave the stop out and test_only_its_own_agent_waits_and_a_stop_ends_the_wait waits on.
            while worth_a_wait() and not (stopped is not None and stopped()):
                if search.done.wait(0.05):
                    return frozenset()  # what is missing now is not connecting any more: the admission's own to try
                missing = _not_there(servers)
            return missing
        finally:
            tell(frozenset())

    def stop(self) -> None:
        """No further search begins. One under way ends with its connections, which are not closed here."""
        with self._lock:
            self._stopped = True

    def ended(self, within: float) -> bool:
        """Whether no search is under way any more."""
        until = time.monotonic() + within
        for thread in list(self._threads):
            thread.join(max(0.0, until - time.monotonic()))
        return not any(thread.is_alive() for thread in self._threads)

    def _heard(self, server: str) -> None:
        """One of the current profile's servers starts. One that ended and is started again keeps its first time."""
        from hermes_constants import hermes_home_key

        if (search := self._searches.get(hermes_home_key())) is not None:
            search.own_start.setdefault(server, time.monotonic())

    def _claim(self, search: _Search) -> bool:
        with self._lock:
            mine = not search.begun and not self._stopped
            search.begun = search.begun or mine
        return mine

    def _one_after_another(self) -> None:
        for search in self._searches.values():
            if self._claim(search):
                self._look(search)

    def _look(self, search: _Search) -> None:
        try:
            mcp_tell_starts(self._heard)
            search.look()
        except Exception as exc:
            logger.warning("a profile's tool servers were not all reached: %s", exc)
        finally:
            search.done.set()

    def _run_beside(self, work: Callable[..., None], *args: object) -> None:
        thread = threading.Thread(target=copy_context().run, args=(work, *args), name="owner-tool-servers", daemon=True)
        self._threads.append(thread)
        thread.start()


def _not_there(servers: Iterable[str]) -> frozenset[str]:
    names = frozenset(servers) - _live_mcp_sessions()
    return frozenset(name for name in names if not registered_tool_names(name))


START_SEARCHES = StartSearches()
register_process_state(__name__, START_SEARCHES.reset, holds=("START_SEARCHES",))
