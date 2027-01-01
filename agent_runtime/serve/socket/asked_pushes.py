"""Pushes to an account: its right is asked again as each one is sent, and never on the publisher's thread.

A publisher runs on the writer's thread, which may hold a store's lock, or on the one thread that follows the event
log; the account rule may ask the backend, which may take its whole time limit. So a watch whose right is asked
(:class:`AskedWatch`) only notes the push there, and its account's own lane asks and sends:

* one lane per account, in the order published, so an account that waits for the backend holds up no other (and one
  more for what needs no backend, where a feed has such pushes);
* what waited in a lane is one round: each realm's membership is asked once in it, whatever the number of watches;
* past :data:`MOST_WAITING` a lane keeps the newest push of each subject.

An account that may not read the workspace loses its watch of it. While the rule cannot be asked (``Access.unasked``)
nothing is sent and the watch owes the push; it is told once any ask of this process is answered
(``workspace_access.add_answer_listener``). This computer's own console waits for nobody: it has a plain watch, or,
where it names its account, one told in place because its account reads everything here unasked.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from agent_runtime.vocabulary import WorkspaceSubscriptions, register_process_state, start_serve_thread

__layer__ = "lanes"

__all__ = ["MOST_WAITING", "AskedFeed", "AskedWatch"]

logger = logging.getLogger(__name__)

#: The publish ``facts`` key under which the watches to ask about are gathered.
_ASKED = "asked"
#: How old an answer of a round may be when a push goes out on it; past it the rule is asked again.
_FRESH_SECONDS = 1.0
#: How many pushes wait in a lane before it keeps only the newest of each subject.
MOST_WAITING = 300


@dataclass(eq=False)
class AskedWatch:
    """One connection's watch, a feed's ``Accepts`` that takes nothing at once."""

    key: Any
    #: What the feed keeps the watch under: a workspace, or the feed's one key for all.
    workspace_id: str
    #: Whose lane it waits in.
    account: str
    #: Who asks, read afresh at each round; raises ``ConversationOwnerError`` once the watch may not go on.
    reader: Callable[[], Any]
    #: ``(check, params, facts) -> (Access, frame)``: the right to one push, with the frame when it is not the feed's own.
    #: None: the right to read the watched workspace.
    hears: Callable[[Any, dict[str, Any], Mapping[str, Any]], tuple[Any, dict[str, Any] | None]] | None = None
    #: Whether a refusal ends the watch: it watches one workspace, not all its account reads.
    ends: bool = True
    #: Whether a push's facts concern this account at all; asks nobody.
    wants: Callable[[Mapping[str, Any]], bool] | None = None
    #: This computer's own console: told in place whenever that needs no answer from the backend.
    console: bool = False
    #: Whether a push's right never needs the backend. Such pushes have a lane of their own, past an ask that hangs.
    here: Callable[[dict[str, Any], Mapping[str, Any]], bool] | None = None
    #: subject -> the push whose right could not be asked.
    owed: dict[str, _Push] = field(default_factory=dict)

    def __post_init__(self) -> None:
        from agent_runtime.workspace_access import add_answer_listener

        add_answer_listener(_the_rule_was_answered)

    def __call__(self, facts: Mapping[str, Any]) -> bool:
        asked = facts.get(_ASKED)
        if asked is not None and (self.wants is None or self.wants(facts)):
            asked.append(self)
        return False


@dataclass(frozen=True)
class AskedFeed:
    """One notification's feeds (a connection may watch in any of them), published into as one."""

    feeds: tuple[WorkspaceSubscriptions, ...]
    #: What a push is about: a newer one about the same thing says all an older one did.
    subject: Callable[[dict[str, Any]], str]
    #: subject -> its push as things are now (None: nothing to tell any more), for one that was owed; without it an
    #: owed push is sent as it was, which is enough where it only names what to read again.
    now: Callable[[str], dict[str, Any] | None] | None = None

    def __post_init__(self) -> None:
        _FEEDS.append(self)

    def has_subscribers(self) -> bool:
        return any(feed.has_subscribers() for feed in self.feeds)

    def watching(self, workspace_id: str) -> bool:
        return any(feed.watching(workspace_id) for feed in self.feeds)

    def publish(self, workspace_id: str, params: dict[str, Any], facts: Mapping[str, Any] | None = None) -> int:
        """Tell the plain watches and the console at once, the others through their lanes; how many plain ones were
        told."""

        asked: list[AskedWatch] = []
        told = sum(feed.publish(workspace_id, params, {**(facts or {}), _ASKED: asked}) for feed in self.feeds)
        subject = self.subject(params) if asked else ""
        waiting = []
        # The console first: a lane's thread that starts must not come before it.
        for watch in sorted(asked, key=lambda watch: not watch.console):
            push = _Push(self, watch, subject, params, facts or {})
            if not (watch.console and _tell_in_place(push)):
                waiting.append(push)
        _enqueue(waiting)
        return told

    def watches(self) -> list[AskedWatch]:
        return [watch for feed in self.feeds for watch in feed.filters() if isinstance(watch, AskedWatch)]

    def send(self, watch: AskedWatch, frame: dict[str, Any] | None, params: dict[str, Any]) -> None:
        for feed in self.feeds:
            feed.send(watch.key, watch.workspace_id, watch, frame or feed.frame(params))

    def drop(self, watch: AskedWatch) -> None:
        for feed in self.feeds:
            feed.unwatch(watch.key, watch.workspace_id, expected=watch)


@dataclass(frozen=True)
class _Push:
    feed: AskedFeed
    watch: AskedWatch
    subject: str
    #: None: read as it is when it is sent.
    params: dict[str, Any] | None
    #: What the publisher said of it beside the push, whose thing it is among them.
    facts: Mapping[str, Any]

    @property
    def lane(self) -> tuple[str, bool]:
        here = self.watch.here
        return self.watch.account, here is not None and self.params is not None and here(self.params, self.facts)


class _Lane:
    def __init__(self) -> None:
        self.waiting: deque[_Push] = deque()
        self._keep_newest_at = MOST_WAITING

    def add(self, push: _Push) -> None:
        last = next((other for other in reversed(self.waiting)
                     if other.watch is push.watch and other.subject == push.subject), None)
        # The same thing still waiting says it already.
        if last is not None and last.params == push.params:
            return
        self.waiting.append(push)
        if len(self.waiting) > self._keep_newest_at:
            newest = {(id(other.watch), other.subject): other for other in self.waiting}
            # MUTATION: keep them all and test_asked_pushes' busy agent fills the lane.
            self.waiting = deque(other for other in self.waiting if newest[id(other.watch), other.subject] is other)
            self._keep_newest_at = max(MOST_WAITING, 2 * len(self.waiting))

    def take(self) -> list[_Push]:
        taken, self.waiting = list(self.waiting), deque()
        self._keep_newest_at = MOST_WAITING
        return taken


_FEEDS: list[AskedFeed] = []
_lock = threading.Lock()
#: ``(account, whether its pushes need no backend)`` -> the lane; one that is here has a thread.
_lanes: dict[tuple[str, bool], _Lane] = {}
_someone_is_owed = False


def _enqueue(pushes: list[_Push]) -> None:
    new = []
    with _lock:
        for push in pushes:
            if push.lane not in _lanes:
                _lanes[push.lane] = _Lane()
                new.append(push.lane)
            _lanes[push.lane].add(push)
    for key in new:
        start_serve_thread(contextvars.copy_context().run, args=(_work_lane, key), name="asked-pushes")


def _work_lane(key: tuple[str, bool]) -> None:
    while True:
        with _lock:
            lane = _lanes.get(key)
            round_ = lane.take() if lane is not None else []
            if not round_:
                _lanes.pop(key, None)
                return
        checks: dict[Any, tuple[Any, float]] = {}
        for push in round_:
            _ask_and_tell_safely(push, checks)


def _tell_in_place(push: _Push) -> bool:
    """Whether the console was answered here: its reader needs no backend to read anything of this computer's."""

    from agent_runtime.chats import ConversationOwnerError

    try:
        reader = push.watch.reader()
    except ConversationOwnerError:
        push.feed.drop(push.watch)
        return True
    # MUTATION: answer True for any reader and test_asked_pushes' console waits for the backend on this thread.
    if not (reader.unbounded or reader.own):
        return False
    _ask_and_tell_safely(push, {})
    return True


def _ask_and_tell_safely(push: _Push, checks: dict[Any, tuple[Any, float]]) -> None:
    try:
        _ask_and_tell(push, checks)
    except Exception:  # health: allow BLE001 -- one push's fault must not end the others, nor the write it reports
        # Not owed: two accounts' failing pushes would wake each other for ever.
        logger.warning("a push could not be told", exc_info=True)


def _ask_and_tell(push: _Push, checks: dict[Any, tuple[Any, float]]) -> None:
    from agent_runtime.chats import ConversationOwnerError
    from agent_runtime.workspace_access import Access, AccessCheck

    watch, params = push.watch, push.params
    try:
        reader = watch.reader()
    except ConversationOwnerError:
        return push.feed.drop(watch)
    check, since = checks.get(reader) or (AccessCheck(reader), time.monotonic())
    if time.monotonic() - since > _FRESH_SECONDS:
        # What could not be asked stays so for the round: each such ask may wait for the backend's time limit.
        check, since = check.again(), time.monotonic()
    checks[reader] = check, since
    if watch.hears is None:
        answer, frame = check.workspace(watch.workspace_id), None
    else:
        answer, frame = watch.hears(check, params, push.facts)
    if answer is Access.ALLOWED:
        watch.owed.pop(push.subject, None)
        if params is None:
            params = push.feed.now(push.subject)
            if params is None or params["workspace_id"] != watch.workspace_id:
                return
        push.feed.send(watch, frame, params)
    elif answer.unasked:
        # MUTATION: return here and test_asked_pushes' phone keeps the old map when the backend is back.
        _owe(push)
    elif answer is not Access.MISSING and watch.ends:
        # MUTATION: send here and test_asked_pushes' stranger hears another account's agent.
        push.feed.drop(watch)


def _owe(push: _Push) -> None:
    global _someone_is_owed
    push.watch.owed[push.subject] = push
    _someone_is_owed = True


def _the_rule_was_answered() -> None:
    """A membership ask was answered, by whomever: what is owed is asked about again."""

    global _someone_is_owed
    if not _someone_is_owed:
        return
    _someone_is_owed = False
    owed = []
    for feed in _FEEDS:
        for watch in feed.watches():
            for subject, push in list(watch.owed.items()):
                if push.feed is feed and watch.owed.pop(subject, None):
                    owed.append(push if feed.now is None else replace(push, params=None))
    _enqueue(owed)


def _forget_lanes() -> None:
    global _someone_is_owed
    with _lock:
        _lanes.clear()
    _someone_is_owed = False


register_process_state(__name__, _forget_lanes, holds=("_lanes", "_someone_is_owed"))
