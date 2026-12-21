"""``runtime.text.summarize`` — one auxiliary-task summary through the user's own model.

A translation shim over :mod:`agent_runtime.console.drafts.text_summary`; the contract a client integrates
from is ``docs/agent-runtime-harness/runtime-text-methods.md``. The completion is a model call
that can take tens of seconds, so the reply is deferred onto the transport's worker lane when
it has one. Tier ``console``: the call spends the user's inference.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve import (
    RpcContext,
    defer_or_inline,
    ok,
)
from agent_runtime.serve import method

__layer__ = "lanes"

__all__ = ["_runtime_text_summarize"]

_METHOD = "runtime.text.summarize"


@method(_METHOD, tier=TIER_CONSOLE)
def _runtime_text_summarize(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Summarize a window of lines. Params: ``task`` (``message_digest``), ``lines``
    (``[{at, speaker, text}]``), ``max_bullets``, ``locale``. Result:
    ``{contract, text, model, provider, truncated}``."""
    from agent_runtime.console import summarize

    return defer_or_inline(rid, _METHOD, context, lambda: ok(rid, summarize(params)))
