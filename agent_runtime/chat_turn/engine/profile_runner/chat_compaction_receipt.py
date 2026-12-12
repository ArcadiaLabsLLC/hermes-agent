"""When this chat root compacts: the compaction threshold decision and its receipt, and the live compressor's read-back.

Holds :data:`CHAT_COMPACTION_RECEIPT_KIND`, ``_apply_chat_compaction_threshold`` (decide once, for a turn override
or the lane default, and return the receipt) and ``_chat_compaction_observability`` (what the live compressor will
actually compact at, read at send time for the model-input record).
"""

from __future__ import annotations

from typing import Any

__layer__ = "models"

__all__ = [
    "CHAT_COMPACTION_RECEIPT_KIND",
    "_apply_chat_compaction_threshold",
    "_chat_compaction_observability",
]


#: Receipt kind stamped on every chat-lane compaction decision, so a reader can
#: tell an intentional threshold from a default it happened to inherit.
CHAT_COMPACTION_RECEIPT_KIND = "chat_compaction_threshold"


def _apply_chat_compaction_threshold(
    compressor: Any, threshold_tokens: int, *, source: str
) -> dict[str, Any]:
    """Decide — once — when THIS chat root compacts, and return the receipt.

    Two callers, two different contracts, one function so they cannot drift:

    * ``turn_override`` — an explicit ``--compression-threshold-tokens`` on the
      turn. It is an operator instruction and wins in BOTH directions, so it is
      written the way it always was: the live threshold plus the equivalent
      ``threshold_percent``, which is what carries the intent through a model
      switch (``update_model`` recomputes from the percent).
    * ``lane_default`` — the harness-wide
      ``agent_runtime.mission_chat.compaction_threshold_tokens``. It is a CAP,
      never a floor, so it goes through ``threshold_tokens_cap``: the compressor
      takes the LOWER of its ratio-based threshold and the cap, re-applies it on
      every ``update_model``, and clamps a cap larger than the window to a no-op.
      A small-window model therefore keeps its own (already earlier) threshold —
      the lane can only make compaction fire sooner, never later.

    ``threshold_tokens <= 0`` on the lane path is the documented "no lane cap"
    spelling: the model-derived threshold stands and the receipt says so. It is
    never an error, because the rollback for this whole feature is writing a 0.

    Never raises: a compressor that does not expose these attributes (a stub, a
    future refactor) yields an ``unavailable`` receipt rather than failing a turn
    over an accounting knob.
    """

    receipt: dict[str, Any] = {
        "kind": CHAT_COMPACTION_RECEIPT_KIND,
        "schema_version": 1,
        "source": source,
        "requested_tokens": int(threshold_tokens) if threshold_tokens else 0,
    }
    try:
        model_threshold = int(getattr(compressor, "threshold_tokens", 0) or 0)
        context_length = int(getattr(compressor, "context_length", 0) or 0)
    except Exception:  # pragma: no cover - defensive; accounting must not fail a turn
        receipt["applied"] = False
        receipt["reason"] = "unavailable"
        return receipt
    receipt["model_threshold_tokens"] = model_threshold
    receipt["context_length"] = context_length

    if source == "turn_override":
        compressor.threshold_tokens = int(threshold_tokens)
        if context_length > 0:
            compressor.threshold_percent = int(threshold_tokens) / context_length
    elif int(threshold_tokens or 0) <= 0:
        receipt["applied"] = False
        receipt["reason"] = "lane_cap_disabled"
        receipt["effective_threshold_tokens"] = model_threshold
        return receipt
    else:
        # The cap is a first-class field on the compressor, not a one-time
        # patch — writing it is what makes the bound survive a model switch.
        compressor.threshold_tokens_cap = int(threshold_tokens)
        effective_cap = int(threshold_tokens)
        if context_length > 0:
            effective_cap = min(effective_cap, context_length)
        if model_threshold > 0 and effective_cap < model_threshold:
            compressor.threshold_tokens = effective_cap

    try:
        effective = int(getattr(compressor, "threshold_tokens", 0) or 0)
    except Exception:  # pragma: no cover - defensive
        effective = model_threshold
    receipt["effective_threshold_tokens"] = effective
    if source == "turn_override":
        receipt["applied"] = effective != model_threshold
        return receipt
    # ``applied`` answers "does the lane cap govern this root", NOT "did this
    # call change a number". The distinction is load-bearing on the warm serve
    # lane: a RESIDENT actor is reused across turns (T3), so from turn 2 onward
    # the compressor already holds the capped value — and a did-it-change reading
    # would report the cap as inactive, and blame the model for it, on every turn
    # after the first. The state is the fact; the write is an implementation
    # detail of the first turn that saw this actor.
    governing = min(int(threshold_tokens), context_length or int(threshold_tokens))
    receipt["applied"] = effective == governing
    if not receipt["applied"]:
        # A cap that does not govern is the healthy small-window case, not a
        # silent failure. Name it so a reader is not left inferring.
        receipt["reason"] = "model_threshold_already_lower"
    return receipt


def _chat_compaction_observability(agent: Any) -> dict[str, Any] | None:
    """What the LIVE compressor will actually compact at, read at send time.

    Separate from the decision receipt on purpose: the receipt says what this
    turn asked for, this says what the object holds when the prompt goes out.
    They are the same number on a healthy turn — and a launcher rendering
    "compaction at 892,500" while the compressor holds 150,000 is exactly the
    kind of divergence the T4 wire-vs-record work exists to make impossible.
    """

    compressor = getattr(agent, "context_compressor", None)
    if compressor is None:
        return None
    try:
        effective = int(getattr(compressor, "threshold_tokens", 0) or 0)
    except Exception:  # pragma: no cover - defensive
        return None
    if effective <= 0:
        return None
    row: dict[str, Any] = {
        "schema_version": 1,
        "effective_threshold_tokens": effective,
    }
    try:
        cap = getattr(compressor, "threshold_tokens_cap", None)
        if cap:
            row["threshold_tokens_cap"] = int(cap)
        context_length = int(getattr(compressor, "context_length", 0) or 0)
        if context_length > 0:
            row["context_length"] = context_length
        row["compression_in_place"] = bool(getattr(agent, "compression_in_place", True))
    except Exception:  # pragma: no cover - defensive
        pass
    return row
