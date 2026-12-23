"""The bytes a reviewed edit was checked against, held to at the write: the edit binds them, the stores' writers check them
under their own lock.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from agent_runtime.agents.identity.edit_contracts import AgentEditRefused, fingerprint

__layer__ = "stores"
_PREIMAGE = ContextVar("agent_edit_preimage", default=None)


@contextmanager
def guard_preimage(images, *, before_write=None):
    token = _PREIMAGE.set((images, before_write))
    try:
        yield
    finally:
        _PREIMAGE.reset(token)


def check_preimage(kind, key, stored):
    """Inside the existing leaf write lock. Never acquire a second lock here."""
    guard = _PREIMAGE.get()
    if guard is None:
        return
    images, before_write = guard
    if (kind, key) not in images:
        return
    if images[kind, key] != fingerprint(stored):
        raise AgentEditRefused("review_stale")
    if before_write is not None:
        before_write()
