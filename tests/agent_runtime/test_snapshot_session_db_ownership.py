"""H2 / MCF-27 — a led build CLOSES the chat SessionDB it opened.

WHAT THIS FILE EXISTS TO STOP
=============================

``_build_snapshot_in_runtime_scope`` used to bind
``session_db = open_chat_session_db(...)`` into a local and drop it, and
``status.build_status`` did the same. Each call therefore left one live SQLite
connection behind for the life of the process, and a serve does many builds: one
per led rebuild, one per ``forceFresh`` gesture, one per hydrate.

That is not merely untidy, which is why it is gated rather than tidied. SQLite
keeps the ``-wal`` sibling on disk for exactly as long as a connection is open
and unlinks it when the last one closes. So the leak is what kept the chat WAL
PRESENT mid-session — and the read-model cache's fingerprint stats that file.
Which build in a process wrote the sidecar last therefore decided whether the
NEXT boot could hit the cache at all (the ledger's MCF-15 / MCF-27 pair).
Ownership of the handle is a cache-correctness property, not housekeeping.

WHAT MAKES THESE NON-VACUOUS
============================

Nothing here asserts an elapsed time, and nothing infers "closed" from a side
effect that a garbage collector could also produce. The seam is instrumented at
the ACQUISITION — the same function the production scope calls — and the gates
COUNT acquisitions against closes on the real handle the build used. A build that
opens nothing would fail the acquisition assertion before reaching the close one,
so "0 == 0" can never read as a pass.
"""

from __future__ import annotations


import pytest

from agent_runtime.chats.sessions import chat_session_db
# ``harness status``'s read moved home into its command part (9650e926e1); the part's map binds nothing,
# so the module that owns ``build_status`` is imported.
from hermes_cli.harness_parts.status import read as status_mod


class _Ledger:
    """Acquisitions and closes of the projection's chat SessionDB, counted."""

    def __init__(self) -> None:
        self.opened: list[object] = []
        self.closed: list[object] = []

    @property
    def open_handles(self) -> int:
        return len(self.opened) - len(self.closed)


@pytest.fixture
def session_db_ledger(monkeypatch) -> _Ledger:
    """Instrument the REAL acquisition, and the REAL handle it returns.

    The wrapper delegates to production's own ``open_chat_session_db``, so
    the object under test is the SessionDB the build actually uses — not a stand
    in that could tolerate a close the real one would not. Only ``close`` is
    shadowed, per instance, and it still calls through.
    """

    ledger = _Ledger()
    # The build's acquisition is a READ, and a READ answers None for an absent
    # store — so the store is made to exist first, or the case proves nothing.
    from agent_runtime.chats import SessionDbAccess, open_chat_session_db

    open_chat_session_db(access=SessionDbAccess.WRITE).close()
    real_acquire = chat_session_db.open_chat_session_db

    def counting_acquire(scope=None, **kwargs):
        handle = real_acquire(scope, **kwargs)
        if scope is not None:
            return handle
        ledger.opened.append(handle)
        if handle is None:
            return None
        real_close = handle.close

        def counting_close():
            ledger.closed.append(handle)
            return real_close()

        handle.close = counting_close
        return handle

    monkeypatch.setattr(chat_session_db, "open_chat_session_db", counting_acquire)
    return ledger


def _assert_one_real_acquisition(ledger: _Ledger, *, lane: str) -> None:
    assert len(ledger.opened) == 1, (
        f"the {lane} build acquired the chat SessionDB {len(ledger.opened)} "
        "times, not once, so the close count below is not about a single owned "
        "handle"
    )
    assert ledger.opened[0] is not None, (
        f"the {lane} build's acquisition answered None in this fixture, so a "
        "close count of zero would be correct and this case would prove nothing "
        "about ownership"
    )


def test_a_status_build_closes_the_session_db_it_opened(session_db_ledger):
    """The SECOND call site, with its own assertion and its own kill.

    ``status.build_status`` shares the acquisition with the snapshot build, which
    is why ownership became a scope rather than a close bolted onto one of them —
    and precisely why it needs its own case: a scope used at one site and
    forgotten at the other is the shape a single gate would miss.

    *Kill:* revert ``hermes_cli/harness_parts/status/read.py``'s ``build_status`` to
    binding ``open_chat_session_db()`` for ``_build_status_in_runtime_scope``
    without a scope. This reds.
    """

    data = status_mod.build_status()
    assert isinstance(data, dict), "build_status did not return a status payload"

    _assert_one_real_acquisition(session_db_ledger, lane="status")
    assert len(session_db_ledger.closed) == 1, (
        "the status build opened the chat SessionDB and closed it "
        f"{len(session_db_ledger.closed)} times. `harness status` is spawned "
        "fresh per call so the process exit hides it there, but the same helper "
        "is what the serve's own status lane uses."
    )
    assert session_db_ledger.open_handles == 0, (
        "the status build ended with a live chat SessionDB handle it opened"
    )


