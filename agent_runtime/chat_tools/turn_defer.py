"""A turn's own defer set: the names a persona's chat turn defers behind the tool-search bridge."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from typing import Iterable, Iterator

__layer__ = "models"


#: The running turn's per-persona defer extension (lane h-prompt-tools S1). The chat lane
#: re-assembles its agent's eager list with these names deferred
#: (``agent_runtime.chat_tools.chat_lane_defer``); the bridge's reads — the search catalog, the
#: ``tool_call`` resolve and scope checks — load their config through
#: ``tools.deferral.load_config_readonly``, which unions this set in, so a tool the
#: persona deferred is found and callable through the bridge exactly as a curated one is.
#: The assembly loader (``load_config``) never reads it: ``get_tool_definitions`` memoizes
#: its assembled list per toolset selection, and a persona's set must not reach that memo.
_TURN_DEFER_TOOLS: ContextVar[frozenset] = ContextVar("eternia_turn_defer_tools", default=frozenset())


@contextmanager
def scoped_turn_defer(names: Iterable[str] | None) -> Iterator[None]:
    """Bind ``names`` as this turn's defer extension for the bridge's config reads."""
    token = _TURN_DEFER_TOOLS.set(frozenset(str(n) for n in (names or ()) if str(n).strip()))
    try:
        yield
    finally:
        _TURN_DEFER_TOOLS.reset(token)


def with_turn_defer(config):
    """``config`` with the bound turn's defer extension unioned into ``defer_tools``.

    Deferring is never a grant: a name only matters if the session's own toolsets
    produced its definition, and the bridge's scope checks still require that."""
    extra = _TURN_DEFER_TOOLS.get()
    if not extra:
        return config
    return replace(config, defer_tools=frozenset(config.effective_defer_tools) | extra)
