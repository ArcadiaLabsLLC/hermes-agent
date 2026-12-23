"""When a chat compacts at the latest: the lane's cap on the compressor's own threshold."""

from __future__ import annotations

from typing import Any

__layer__ = "models"

__all__ = ["cap_chat_compaction"]


def cap_chat_compaction(compressor: Any, cap_tokens: int) -> None:
    """Hold *compressor* to ``agent_runtime.mission_chat.compaction_threshold_tokens``.

    A CAP, never a floor: it goes through ``threshold_tokens_cap``, which the compressor applies again on
    every ``update_model``, and a cap larger than the window or than the model's own threshold changes
    nothing. ``0`` is the documented "no cap". A compressor without these numbers (a stub) is left as it is.
    """

    try:
        own = int(getattr(compressor, "threshold_tokens", 0) or 0)
        window = int(getattr(compressor, "context_length", 0) or 0)
    except (TypeError, ValueError):
        return
    cap = int(cap_tokens or 0)
    if cap <= 0:
        return
    # The field, not only the number of now: it is what survives a model switch.
    compressor.threshold_tokens_cap = cap
    effective = min(cap, window) if window > 0 else cap
    if 0 < effective < own:
        compressor.threshold_tokens = effective
