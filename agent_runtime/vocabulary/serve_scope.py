"""One serve's scope: the live state a serve's features keep, built when the serve starts and closed when it stops.

Owner 2026-12-20, option B (row ``RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST``): a
serve's live state (listener lists, switches, threads, handles) belongs to that serve, not to the Python
process, so two serves in one process (the phone's embedded serve beside a test's, or two tests' serves) never
see each other's state and a serve's state goes when it stops.

* :class:`ServeScope` holds one owner object per feature, keyed by the feature's own owner class. An owner is
  made on its first read inside the bound scope (:meth:`ServeScope.owner`), with no arguments, and the scope
  closes its owners in reverse creation order when the serve stops (an owner's ``close()``, when it has one).
* :func:`serve_scope_bound` binds a scope to the running context. ``serve_process`` binds its serve's scope
  around the serve's run, around each frame its dispatcher answers (both transports) and around each piece of
  work its request pool runs.
* :func:`start_serve_thread` is the one way a serve-owned thread starts: the new thread runs bound to the
  scope current where it was started (``tests/tooling/test_serve_threads_start_bound.py`` refuses any other
  thread start inside ``serve_process``).
* :func:`owner_of` is what a feature's own module calls, with its own owner class only, to read its owner in
  the current scope. A feature never reads another feature's owner; it calls that feature's door.

Outside a serve (a CLI verb with no scope of its own, a unit test) no scope is bound and :func:`owner_of`
answers ``None``: a memo then does not memoize and a bus has no listeners. A closed scope answers ``None``
too, so a thread that outlived its serve reads nothing of it.

This module holds the mechanism only, no feature's state, which is why it sits in ``vocabulary`` beside
``process_state``. ``models`` layer, stdlib only.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager, nullcontext
from contextvars import ContextVar
from typing import Any, TypeVar

__layer__ = "models"

__all__ = ["ServeScope", "current_serve_scope", "owner_of", "serve_scope_bound", "start_serve_thread"]

_Owner = TypeVar("_Owner")

logger = logging.getLogger(__name__)


class ServeScope:
    """One serve's owner objects, made on first use and closed once, in reverse creation order."""

    __slots__ = ("_closed", "_lock", "_owners", "around", "name")

    def __init__(self, name: str = "", around: Callable[[], AbstractContextManager[Any]] = nullcontext) -> None:
        #: Entered with the scope, everywhere it is bound (a phone's serve: whose secrets it reads).
        self.around = around
        #: Who built it (a serve's boot id, ``"cli"``), for logs only.
        self.name = name
        self._lock = threading.Lock()
        self._owners: dict[type, Any] = {}
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def owner(self, owner_class: type[_Owner]) -> _Owner | None:
        """This scope's ``owner_class`` object, made now if this is its first read; ``None`` once closed."""

        with self._lock:
            if self._closed:
                return None
            found = self._owners.get(owner_class)
            if found is None:
                # MUTATION: make a fresh owner on every read and test_two_serves_in_one_process_each_keep_their_own_scope reddens.
                found = self._owners[owner_class] = owner_class()
            return found

    def close(self) -> None:
        """Close every owner, last made first. Idempotent; an owner whose close raises is logged and the rest
        still close (the serve is stopping, and one owner's failure must not keep another's thread alive)."""

        with self._lock:
            if self._closed:
                return
            self._closed = True
            owners = list(self._owners.values())
            self._owners.clear()
        for found in reversed(owners):
            close = getattr(found, "close", None)
            if close is None:
                continue
            try:
                close()
            except Exception:  # health: allow BLE001 -- every owner still closes; the failure is logged
                logger.warning("serve scope %s: closing %s failed", self.name, type(found).__name__, exc_info=True)

    def __repr__(self) -> str:
        return f"ServeScope({self.name!r}, closed={self._closed})"


_CURRENT: ContextVar[ServeScope | None] = ContextVar("hermes_serve_scope", default=None)


def current_serve_scope() -> ServeScope | None:
    """The scope bound to the running context; ``None`` outside a serve."""

    return _CURRENT.get()


@contextmanager
def serve_scope_bound(scope: ServeScope | None) -> Iterator[ServeScope | None]:
    """Bind ``scope`` for the ``with`` body (``None`` binds no scope), and put back what was bound before."""

    token = _CURRENT.set(scope)
    try:
        with nullcontext() if scope is None else scope.around():
            yield scope
    finally:
        _CURRENT.reset(token)


def owner_of(owner_class: type[_Owner]) -> _Owner | None:
    """The current scope's ``owner_class`` object (made on first use); ``None`` outside a serve or once its
    scope closed. Called only by ``owner_class``'s own feature."""

    scope = _CURRENT.get()
    return None if scope is None else scope.owner(owner_class)


def start_serve_thread(
    target: Callable[..., Any],
    *,
    name: str,
    args: tuple[Any, ...] = (),
    kwargs: Mapping[str, Any] | None = None,
    daemon: bool = True,
) -> threading.Thread:
    """Start a thread that runs ``target(*args, **kwargs)`` bound to the scope current HERE, and return it.

    A plain ``threading.Thread`` starts with an empty context, so a serve's thread would read no scope at all;
    this is the one helper every serve-owned thread starts through."""

    scope = _CURRENT.get()
    call_kwargs = dict(kwargs or {})

    def run() -> None:
        # MUTATION: call target without binding and test_two_serves_in_one_process_each_keep_their_own_scope reddens.
        with serve_scope_bound(scope):
            target(*args, **call_kwargs)

    thread = threading.Thread(target=run, name=name, daemon=daemon)
    thread.start()
    return thread
