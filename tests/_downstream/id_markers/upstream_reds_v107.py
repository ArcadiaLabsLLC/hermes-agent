"""Rows (Linux only): upstream's OWN Linux reds at release tag v1.0.7 -- retired by an upstream fix.

Every id here was red on the pure tag ``v1.0.7`` (``364f658202``, a detached worktree, no fork code,
upstream's own ``scripts/run_tests.sh`` under the 12G cap, 2026-12-19, lane w1219at-hmreds) AND on Hermes
main. A per-test strict xfail, so an upstream fix turns the row into an XPASS(strict) red that retires it.
Registered in ``hooks._merge`` and the map ``tests/_downstream/id_markers/__init__.py``. (The other pure-tag
reds of that run are machine-only: no ``keyring``, no ``python`` and no ``node`` on this box's PATH.)
"""

from __future__ import annotations

import sys

import pytest

__layer__ = "models"

_REASON = "red on pure upstream tag v1.0.7 364f658202 on Linux, Python 3.14 (2026-12-19)"

_NODES = (
    # The asyncio exception handler logs "RuntimeError exception in shielded future" for a confirmation no
    # caller waits for any more, so the test's unread-log check fails.
    'tests/gateway/status_report/test_reporter_lock.py::'
    'test_a_confirmation_no_caller_waits_for_any_more_is_read_when_it_fails',
)

ROWS: dict[str, tuple[pytest.MarkDecorator, ...]] = (
    {node: (pytest.mark.xfail(strict=True, reason=_REASON),) for node in _NODES} if sys.platform.startswith("linux") else {}
)
