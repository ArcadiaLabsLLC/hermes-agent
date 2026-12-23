"""The runtime root one run works under, bound for its context instead of written to ``os.environ``.

Plan: ``docs/agent-runtime-harness/archive/run-serialization-retirement-2026-10-15.md``.

* :func:`run_runtime_root_scope` binds the turn's runtime root in a ContextVar and, for
  in-process store reads, a matching ``resolution.runtime_resolution_scope``.
* :func:`runtime_root_signal` is what the terminal envelope and the harness safety block
  read instead of the raw env var: the bound root first, the process env second.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

__layer__ = "models"
__all__ = ["RUNTIME_ROOT_ENV", "bound_runtime_root", "run_runtime_root_scope", "runtime_root_signal"]

RUNTIME_ROOT_ENV = "HERMES_AGENT_RUNTIME_ROOT"

_RUN_RUNTIME_ROOT: ContextVar[str] = ContextVar("hermes_run_runtime_root", default="")


def bound_runtime_root() -> str:
    """The runtime root this context's run bound, or ``""``."""

    return _RUN_RUNTIME_ROOT.get()


def runtime_root_signal() -> str:
    """The run's runtime root for a reader that used to key on the raw env var.

    The bound root wins; the process env answers only for a context with none bound (a
    plain CLI process, or a serve pinned by its launcher).
    """

    return bound_runtime_root() or str(os.environ.get(RUNTIME_ROOT_ENV, "") or "").strip()


@contextmanager
def run_runtime_root_scope(root: Path | str | None) -> Iterator[None]:
    """Bind *root* as this context's runtime root. ``None``/empty binds nothing."""

    text = str(root or "").strip()
    if not text:
        yield
        return
    from hermes_constants import get_hermes_home

    from agent_runtime.install_roots.runtime_resolution import resolve_runtime, runtime_resolution_scope

    # The same answer ``resolve_runtime()`` gave while the root was exported: the env layer
    # wins with this root, and the Hermes home is the one bound right now (the persona's
    # under a profile binding), exactly what ``os.environ["HERMES_HOME"]`` held.
    resolution = resolve_runtime({RUNTIME_ROOT_ENV: text, "HERMES_HOME": str(get_hermes_home())})
    token = _RUN_RUNTIME_ROOT.set(text)
    try:
        with runtime_resolution_scope(resolution):
            yield
    finally:
        _RUN_RUNTIME_ROOT.reset(token)
