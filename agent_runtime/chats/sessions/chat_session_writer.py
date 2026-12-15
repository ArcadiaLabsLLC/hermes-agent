"""Request-owned canonical chat writers; no process-wide owner or cache."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from threading import Lock

from agent_runtime.chats.sessions.chat_scope_model import ChatSessionScope
from agent_runtime.chats.sessions.chat_session_db import open_head_writer, prepare_chat_session_writer

__layer__ = "stores"


class ChatSessionWriterLease:
    """One writer on the scope's store: a native handle sharing the
    profile's refcounted backend, released once. ``expected_db`` pins the generation that writer serves."""

    def __init__(self, scope: ChatSessionScope, *, expected_db=None):
        self.scope = scope
        self._lock = Lock()
        self.db = open_head_writer(scope)
        try:
            if expected_db is not None and not self.serves(expected_db):
                raise RuntimeError("canonical chat writer generation changed before resident pin")
            prepare_chat_session_writer(self.db, scope)
        except BaseException:
            self.db.close()
            raise
        self._released = False

    def serves(self, db) -> bool:
        """Whether ``db`` reads and writes the store generation this lease's writer does (upstream's
        ``serves_same_store``); a closed or storeless ``db`` does not."""
        from agent_runtime.upstream_doors import session_store

        try:
            return session_store(self.db).serves_same_store(session_store(db))
        except (RuntimeError, AttributeError, TypeError):
            return False

    def close(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
        self.db.close()


class ChatSessionWriterOwner:
    """A turn owns its references until finally or explicit tail transfer."""

    def __init__(self):
        self._leases = {}
        self.closed = False

    def acquire(self, scope: ChatSessionScope):
        if self.closed:
            raise RuntimeError("chat writer owner is closed")
        key = scope.db_path.resolve()
        lease = self._leases.get(key)
        if lease is None:
            lease = self._leases[key] = ChatSessionWriterLease(scope)
        return lease.db

    def owns(self, db) -> bool:
        """Whether ``db`` is a writer this request owner leased."""
        return any(lease.db is db for lease in self._leases.values())

    def resident_pin(self, db):
        """Own the exact constructor generation independently of this request."""
        for lease in self._leases.values():
            if lease.db is db:
                return ChatSessionWriterLease(lease.scope, expected_db=db)
        raise RuntimeError("resident constructor writer has no request owner")

    def transfer_to(self, deferred, db) -> bool:
        for key, lease in self._leases.items():
            if lease.db is db and deferred.attach_cleanup(lease.close):
                del self._leases[key]
                return True
        return False

    def close(self) -> None:
        self.closed = True
        leases, self._leases = self._leases, {}
        failure = None
        for lease in leases.values():
            try:
                lease.close()
            except BaseException as exc:
                failure = failure or exc
        if failure is not None:
            raise failure



_writer_owner: ContextVar[ChatSessionWriterOwner | None] = ContextVar(
    "chat_session_writer_owner", default=None
)


def current_chat_session_writer_owner() -> ChatSessionWriterOwner | None:
    owner = _writer_owner.get()
    return owner if owner is not None and not owner.closed else None


@contextmanager
def acquired_writer(db, *, suppress_close_error=False):
    """Release a standalone acquisition. Only the request owner can release a leased writer."""
    owner = current_chat_session_writer_owner()
    borrowed = owner is not None and owner.owns(db)
    try:
        yield db
    finally:
        if not borrowed:
            try:
                db.close()
            except Exception:
                if not suppress_close_error:
                    raise


@contextmanager
def chat_session_writer_owner():
    owner = ChatSessionWriterOwner()
    token = _writer_owner.set(owner)
    try:
        yield owner
    finally:
        _writer_owner.reset(token)
        owner.close()


def with_chat_session_writer_owner(function):
    """Wrap all command returns/errors without changing its admission boundary."""
    @wraps(function)
    def owned(*args, **kwargs):
        with chat_session_writer_owner():
            return function(*args, **kwargs)
    return owned
