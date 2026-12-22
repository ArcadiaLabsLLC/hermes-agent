"""What one persona turn cost in provider tokens: the ``provider_usage`` block of a turn record.

RT-TURN-RECORD-USAGE. ``run_budget`` counts wall seconds and MCP calls only, so a turn's input /
output / cache tokens could not be read once it ended: they reached the live result frame
(``AgentRunResult``) and evaporated. The settle writes this block beside ``phases`` on the
terminal record; ``mission_chat_turns.journal_metadata`` re-admits it through :func:`safe_turn_usage`.

The per-call rows are ``agent_runtime.chat_turn.record.usage_ledger``'s (one per provider call, in call order); the
totals are the runner's turn-cumulative counters. Cost is NOT stored: a price is a lookup against a
table that changes, so the audit read (``chat_verbs.turn_audit``) prices the stored tokens when it
is asked, and says when it could not.

``billed_lanes`` names the account or plan lanes the turn's calls billed, distinct, in call order (one,
unless the pool rotated mid-turn): each the lane ``agent_runtime.providers.billed_lane`` named for its call,
so a rotation between turns attributes each turn to the lane it actually spent
(RT-FU-A-CHATS-USAGE-NAMES-THE-EXACT-BILLED-LANE).

Absent stays absent: a turn whose runner reported no model and no tokens gets no block.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn.record.usage_ledger import CALL_FIELDS, USAGE_LEDGER_MAX_ROWS

__layer__ = "policy"

__all__ = ["TURN_USAGE_KEY", "TURN_USAGE_SCHEMA", "price_turn_usage", "safe_turn_usage", "turn_usage_block", "usage_of_calls"]

TURN_USAGE_KEY = "provider_usage"
TURN_USAGE_SCHEMA = 1

TOTAL_FIELDS = (
    "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
    "reasoning_tokens", "total_tokens",
)
#: The ledger's own bound, re-applied on read: defence in depth.
MAX_CALLS = USAGE_LEDGER_MAX_ROWS
#: A token count above this is a corrupt row, not a large turn.
_MAX_TOKENS = 10**10
_TEXT_LIMIT = 160
#: A lane's readable keys; anything else (and any non-text value) is dropped on read.
_LANE_KEYS = ("state", "provider_id", "account_id", "kind", "reason")
_MAX_LANES = 8


def _token_count(value: Any) -> int | None:
    return value if type(value) is int and 0 <= value <= _MAX_TOKENS else None


def _usage_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())[:_TEXT_LIMIT]
    return text or None


def _usage_calls(rows: Any) -> list[dict[str, int]]:
    out: list[dict[str, int]] = []
    for index, row in enumerate(rows if isinstance(rows, list) else ()):
        if len(out) >= MAX_CALLS:
            break
        if not isinstance(row, dict):
            continue
        call = {"call_index": _token_count(row.get("call_index")) or index + 1}
        for field in CALL_FIELDS:
            count = _token_count(row.get(field))
            if count is not None:
                call[field] = count
        out.append(call)
    return out


def _usage_lanes(lanes: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for lane in lanes if isinstance(lanes, list) else ():
        if not isinstance(lane, dict):
            continue
        safe = {key: text for key in _LANE_KEYS if (text := _usage_text(lane.get(key)))}
        if safe.get("state") and safe not in out:
            out.append(safe)
    return out[:_MAX_LANES]


def safe_turn_usage(value: Any) -> dict[str, Any] | None:
    """The bounded block, or ``None`` when nothing in it is readable. Drops, never defaults."""

    if not isinstance(value, dict) or value.get("schema") != TURN_USAGE_SCHEMA:
        return None
    block: dict[str, Any] = {"schema": TURN_USAGE_SCHEMA}
    for key in ("provider", "model"):
        text = _usage_text(value.get(key))
        if text:
            block[key] = text
    for key in ("api_calls", *TOTAL_FIELDS):
        count = _token_count(value.get(key))
        if count is not None:
            block[key] = count
    calls = _usage_calls(value.get("calls"))
    if calls:
        block["calls"] = calls
    lanes = _usage_lanes(value.get("billed_lanes"))
    if lanes:
        block["billed_lanes"] = lanes
    return block if len(block) > 1 else None


def turn_usage_block(result: Any) -> dict[str, Any] | None:
    """The raw block for one ``AgentRunResult`` (read by attribute; ``None`` for no result); the journal write bounds it."""

    if result is None:
        return None
    raw = {
        "schema": TURN_USAGE_SCHEMA,
        "provider": getattr(result, "provider", None),
        "model": getattr(result, "model", None),
        "api_calls": getattr(result, "api_calls", None),
        **{field: getattr(result, field, None) for field in TOTAL_FIELDS},
        "calls": list(getattr(result, "usage_ledger", None) or []),
    }
    # MUTATION: keep the first call's lane only and test_a_rotation_between_turns_bills_each_turn_to_its_own_lane
    # reddens (a mid-turn rotation loses its second lane).
    raw["billed_lanes"] = [row.get("billed_lane") for row in raw["calls"] if isinstance(row, dict)]
    _fold_uncounted_calls(raw)
    return raw


def _fold_uncounted_calls(raw: dict[str, Any]) -> None:
    """Calls the ledger saw past the runner's ``api_calls`` join the totals (RT-ITERATION-SUMMARY-CALL-UNCOUNTED).

    The runner's counters never see upstream's iteration-summary call; ``summary_call_usage`` appends
    its row to the ledger after the main-loop rows, so the rows past ``api_calls`` are those calls."""

    counted = raw.get("api_calls")
    rows = raw["calls"]
    if type(counted) is not int or counted < 0 or len(rows) <= counted:
        return
    extra = [row for row in rows[counted:] if isinstance(row, dict)]
    raw["api_calls"] = counted + len(extra)
    for field in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "reasoning_tokens"):
        if type(raw.get(field)) is int:
            raw[field] += sum(int(row.get(field) or 0) for row in extra)
    if type(raw.get("total_tokens")) is int:
        raw["total_tokens"] += sum(int(row.get("prompt_tokens") or 0) + int(row.get("output_tokens") or 0)
                                   for row in extra)


def usage_of_calls(calls: list[dict[str, Any]], *, provider: Any, model: Any) -> dict[str, Any] | None:
    """The block of a turn from its calls alone: a kept agent's own counters run on over the whole chat. Totals only,
    without the calls themselves; None for a turn that made none."""

    if not calls:
        return None
    total = {field: sum(int(call.get(field) or 0) for call in calls) for field in CALL_FIELDS}
    return safe_turn_usage({
        "schema": TURN_USAGE_SCHEMA, "provider": provider, "model": model, "api_calls": len(calls), **total,
        "total_tokens": total["prompt_tokens"] + total["output_tokens"],
        "billed_lanes": [call.get("billed_lane") for call in calls]})


def price_turn_usage(usage: dict[str, Any]) -> dict[str, Any] | None:
    """What the block's tokens cost at today's prices; None when it names no model."""

    if not usage.get("model"):
        return None
    try:
        from agent.usage_pricing import CanonicalUsage, estimate_usage_cost

        result = estimate_usage_cost(
            str(usage["model"]),
            CanonicalUsage(
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
                cache_read_tokens=int(usage.get("cache_read_tokens") or 0),
                cache_write_tokens=int(usage.get("cache_write_tokens") or 0),
                reasoning_tokens=int(usage.get("reasoning_tokens") or 0),
                request_count=int(usage.get("api_calls") or 1),
            ),
            provider=usage.get("provider"),
        )
    except Exception as exc:  # a price is a lookup; its failure is a stated unknown, never a refusal
        return {"usd": None, "status": "unknown", "label": f"pricing failed: {type(exc).__name__}"}
    amount = result.amount_usd
    return {"usd": None if amount is None else str(amount), "status": result.status, "label": result.label}
