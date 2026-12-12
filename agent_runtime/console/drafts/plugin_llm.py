"""The harness plugin's context per Hermes home: the one holder drafts and summaries read ``ctx.llm`` from.

The plugin registers its auxiliary tasks from ``register`` (:func:`agent_runtime.console.drafts.generation.register_suggestion_task`,
:func:`agent_runtime.console.drafts.text_summary.register_summary_tasks`); each hands its context here, and a
context is forgotten when the plugin unloads it. A draft or a summary asks :func:`plugin_context` for the
current home's context at call time.
"""

from __future__ import annotations

import threading
from functools import partial
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"

_lock = threading.Lock()
_contexts: dict[str, Any] = {}


def _reset() -> None:
    with _lock:
        _contexts.clear()


register_process_state(__name__, _reset, holds=("_contexts",))


def _home_key() -> str:
    from hermes_constants import get_hermes_home

    return str(get_hermes_home().resolve())


def _forget(key: str, ctx: Any) -> None:
    with _lock:
        if _contexts.get(key) is ctx:
            del _contexts[key]


def hold_plugin_context(ctx: Any) -> None:
    """Keep *ctx* for this Hermes home until the plugin unloads it."""
    key = _home_key()
    with _lock:
        _contexts[key] = ctx
    ctx.on_unload(partial(_forget, key, ctx))


def plugin_context() -> Any | None:
    """This home's plugin context, loading the plugins first; ``None`` when the harness plugin is not loaded."""
    from hermes_cli.plugins import get_plugin_manager

    get_plugin_manager().discover_and_load()
    with _lock:
        return _contexts.get(_home_key())
