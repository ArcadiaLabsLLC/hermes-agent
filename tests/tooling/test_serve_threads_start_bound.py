"""Gate: every thread the serve engine starts runs bound to its serve's scope.

Row ``RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST`` (owner 2026-12-20, option B). A plain
thread starts with an empty context and so reads no serve's owners; inside ``agent_runtime/serve_process/`` a
thread starts only through ``vocabulary.start_serve_thread``, which binds the scope current where it was
started. The request pool's executors are the one other thread source: ``RequestPool`` binds its serve's scope
around every job it runs (``tests/agent_runtime/test_serve_scope.py`` reads it from a pool job).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.gate

ROOT = Path(__file__).resolve().parents[2]
SERVE_PROCESS = ROOT / "agent_runtime" / "serve_process"

#: A call to one of these names starts a thread without binding a scope.
_THREAD_STARTERS = {"Thread", "Timer", "start_new_thread", "ThreadPoolExecutor"}
#: The pool's executors, whose every job runs bound (``RequestPool._timed_submit``, ``RequestPool._bound``).
_POOL = ("request_pool.py", "ThreadPoolExecutor")


def _unbound_starts(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
        if name in _THREAD_STARTERS and (path.name, name) != _POOL:
            found.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno} {name}")
    return found


def test_every_serve_thread_starts_bound_to_its_serves_scope():
    """Mutation: start the settle pusher with ``threading.Thread(target=...).start()`` and this reddens."""

    offenders = [hit for path in sorted(SERVE_PROCESS.rglob("*.py")) for hit in _unbound_starts(path)]
    assert offenders == [], (
        "start these through agent_runtime.vocabulary.start_serve_thread so they run bound to the serve's scope: "
        f"{offenders}"
    )
