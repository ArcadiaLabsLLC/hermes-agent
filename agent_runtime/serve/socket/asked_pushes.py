"""Pushes about a workspace to paired accounts: the account rule is asked again as each one is sent.

A feed's publisher runs on the writer's thread, which may hold a store's lock, and the rule may ask the backend. So a
paired caller's watch (:class:`AskedWatch`) only notes the push there, and its account's own lane asks and sends:

* one lane per account, in the order published, so an account that waits for the backend holds up no other;
* what waited in a lane is one round: each realm's membership is asked once in it, whatever the number of watches.

An account that may not read the workspace loses the watch. While the rule cannot be asked (``Access.unasked``) nothing
is sent and the watch owes the push; it is told, as things are then, once any ask of this process is answered
(``workspace_access.add_answer_listener``). This computer's own console is no paired caller: it has a plain watch.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from agent_runtime.vocabulary import WorkspaceSubscriptions, register_process_state, start_serve_thread

__layer__ = "lanes"

__all__ = ["AskedFeed", "AskedWatch", "hear_answers"]

logger = logging.getLogger(__name__)

#: The publish ``facts`` key under which the watches to ask about are gathered.
_ASKED = "asked"
#: How old an answer of a round may be when a push goes out on it; past it the rule is asked again.
_FRESH_SECONDS = 1.0


@dataclass(eq=False)
class AskedWatch:
    """One paired connection's watch of one workspace: a feed's ``Accepts`` that takes nothing at once."""

    key: Any
    workspace_id: str
    #: Whose lane it waits in: the account, or the connection when it has none.
    account: str
    #: Who asks, read afresh at each round; raises ``ConversationOwnerError`` once the pairing is no longer that account's.
    reader: Callable[[], Any]
    #: subject -> the feed whose push of it could not be decided.
    owed: dict[str, AskedFeed] = field(default_factory=dict)

    def __call__(self, facts: Mapping[str, Any]) -> bool:
        asked = facts.get(_ASKED)
        if asked is not None:
            asked.append(self)
        return False


@dataclass(frozen=True)
class AskedFeed:
    """One notification's feeds (a connection may watch in any of them), and how a subject's push reads now."""

    feeds: tuple[WorkspaceSubscriptions, ...]
    #: subject -> the params to send now, or None when there is nothing to tell any more.
    now: Callable[[str], dict[str, Any] | None]

    def __post_init__(self) -> None:
        _FEEDS.append(self)

    def publish(self, workspace_id: str, subject: str, params: dict[str, Any]) -> int:
        """Tell the plain watches at once, and the paired ones through their lanes; how many were told at once."""

        asked: list[AskedWatch] = []
        told = sum(feed.publish(workspace_id, params, {_ASKED: asked}) for feed in self.feeds)
        _enqueue([_Push(self, watch, subject, params) for watch in asked])
        return told

    def watches(self) -> list[AskedWatch]:
        return [watch for feed in self.feeds for watch in feed.filters() if isinstance(watch, AskedWatch)]

    def send(self, watch: AskedWatch, params: dict[str, Any]) -> None:
        for feed in self.feeds:
            feed.send(watch.key, watch.workspace_id, watch, params)

    def drop(self, watch: AskedWatch) -> None:
        for feed in self.feeds:
            feed.unwatch(watch.key, watch.workspace_id, expected=watch)


@dataclass(frozen=True)
class _Push:
    feed: AskedFeed
    watch: AskedWatch
    subject: str
    #: None: an owed one, read as it is when it is sent.
    params: dict[str, Any] | None


_FEEDS: list[AskedFeed] = []
_lock = threading.Lock()
#: account -> what waits in its lane; a lane that is here has a thread.
_lanes: dict[str, deque[_Push]] = {}
_someone_is_owed = False


def _enqueue(pushes: list[_Push]) -> None:
    new = []
    with _lock:
        for push in pushes:
            account = push.watch.account
            lane = _lanes.get(account)
            if lane is None:
                lane = _lanes[account] = deque()
                new.append(account)
            last = next((other for other in reversed(lane)
                         if other.watch is push.watch and other.subject == push.subject), None)
            # The same thing still waiting says it already.
            if last is None or last.params != push.params:
                lane.append(push)
    for account in new:
        start_serve_thread(contextvars.copy_context().run, args=(_work_lane, account), name="asked-pushes")


def _work_lane(account: str) -> None:
    while True:
        with _lock:
            lane = _lanes.get(account)
            if not lane:
                _lanes.pop(account, None)
                return
            round_ = list(lane)
            lane.clear()
        checks: dict[Any, tuple[Any, float]] = {}
        for push in round_:
            try:
                _ask_and_tell(push, checks)
            except Exception:  # health: allow BLE001 -- one push's fault must not end the account's others
                # Not owed: two accounts' failing pushes would wake each other for ever.
                logger.warning("a push could not be told", exc_info=True)


def _ask_and_tell(push: _Push, checks: dict[Any, tuple[Any, float]]) -> None:
    from agent_runtime.chats import ConversationOwnerError
    from agent_runtime.workspace_access import Access, AccessCheck

    watch = push.watch
    try:
        reader = watch.reader()
    except ConversationOwnerError:
        return push.feed.drop(watch)
    check, since = checks.get(reader) or (AccessCheck(reader), time.monotonic())
    if time.monotonic() - since > _FRESH_SECONDS:
        # What could not be asked stays so for the round: each such ask may wait for the backend's time limit.
        check, since = check.again(), time.monotonic()
    checks[reader] = check, since
    answer = check.workspace(watch.workspace_id)
    if answer is Access.ALLOWED:
        params = push.feed.now(push.subject) if push.params is None else push.params
        watch.owed.pop(push.subject, None)
        if params is not None and params["workspace_id"] == watch.workspace_id:
            push.feed.send(watch, params)
    elif answer.unasked:
        # MUTATION: return here and test_asked_pushes' phone keeps the old map when the backend is back.
        _owe(push)
    elif answer is not Access.MISSING:
        # MUTATION: send here and test_asked_pushes' stranger hears another account's agent.
        push.feed.drop(watch)


def _owe(push: _Push) -> None:
    global _someone_is_owed
    push.watch.owed[push.subject] = push.feed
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
            for subject, owing in list(watch.owed.items()):
                if owing is feed and watch.owed.pop(subject, None):
                    owed.append(_Push(feed, watch, subject, None))
    _enqueue(owed)


def _forget_lanes() -> None:
    global _someone_is_owed
    with _lock:
        _lanes.clear()
    _someone_is_owed = False


register_process_state(__name__, _forget_lanes, holds=("_lanes", "_someone_is_owed"))


def hear_answers() -> None:
    """Tell what is owed once the rule is answered. Kept once; called where a paired caller subscribes."""

    from agent_runtime.workspace_access import add_answer_listener

    add_answer_listener(_the_rule_was_answered)
