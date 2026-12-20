"""The reviewed tips a realm operation runs against, and the fetch check every git backend makes against them.

The one ``ContextVar`` holding the pinned tips lives here, below both git backends: ``guards.pinned`` sets it for an
operation, and ``git_binary`` and ``git_dulwich_remote`` call :func:`verify_fetch` with themselves after a fetch, so
the backends never import the backend picker back.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from agent_runtime.realm_kit.models import RealmSyncError

__layer__ = "stores"

_reviewed = ContextVar("reviewed_realm_tips", default=None)


def tips_of(git):
    """``git``'s ``HEAD`` and upstream tips (the upstream ``None`` when it tracks none)."""

    tracking = git.upstream()
    return git.resolve("HEAD"), git.resolve(tracking) if tracking else None


@contextmanager
def pin(expected):
    token = _reviewed.set(expected)
    try:
        yield
    finally:
        _reviewed.reset(token)


def verify_fetch(git, *, fetch_head=False):
    """Refuses ``stale_revision`` when ``git``'s tips (or its ``FETCH_HEAD``) moved off the pinned review."""

    expected = _reviewed.get()
    if expected is None:
        return
    if tips_of(git) != expected or (fetch_head and git.resolve("FETCH_HEAD") != expected[1]):
        raise RealmSyncError("stale_revision", "The remote changed since review.")
