"""Per-call usage ledger for one persona turn — Mission Control's context budget.

The budget needs the FIRST call's ``prompt_tokens`` (the assembled context,
tool schemas included), which the cumulative ``session_*`` counters cannot
answer. The persona runner binds a list around ``run_conversation``
(:func:`bind_usage_ledger`); the eternia-harness plugin's ``post_api_request``
hook appends one row per API call (:func:`on_post_api_request`), reading the
token buckets upstream already puts on that hook. Nothing is recorded when no
ledger is bound, so the hook costs nothing outside a persona turn.

The Codex app-server path never fires ``post_api_request``; its accrual site in
``agent/codex_runtime.py`` calls :func:`record_usage` directly.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

__layer__ = "policy"

# ``max_iterations`` bounds an agent turn at 90 calls; the cap only guards a
# ledger bound around something longer-lived.
USAGE_LEDGER_MAX_ROWS = 256

#: The token buckets of one per-call row, in order; ``turn_usage`` re-admits a stored row through them.
CALL_FIELDS = (
    "prompt_tokens", "input_tokens", "output_tokens",
    "cache_read_tokens", "cache_write_tokens", "reasoning_tokens",
)

#: A row's billed lane when the binder gave no reader (``agent_runtime.providers.billed_lane``'s unattributed state).
NOT_RECORDED_LANE = {"state": "unattributed", "reason": "not_recorded"}

_LEDGER: ContextVar[list[dict[str, Any]] | None] = ContextVar("agent_runtime_usage_ledger", default=None)
_LANE: ContextVar[Callable[[], dict[str, Any]] | None] = ContextVar("agent_runtime_usage_lane", default=None)


@contextmanager
def bind_usage_ledger(billed_lane: Callable[[], dict[str, Any]] | None = None) -> Iterator[list[dict[str, Any]]]:
    """Collect this context's per-call usage rows into the yielded list; ``billed_lane`` names each call's
    account or plan lane as the call is recorded (RT-FU-A-CHATS-USAGE-NAMES-THE-EXACT-BILLED-LANE)."""
    rows: list[dict[str, Any]] = []
    token, lane_token = _LEDGER.set(rows), _LANE.set(billed_lane)
    try:
        yield rows
    finally:
        _LANE.reset(lane_token)
        _LEDGER.reset(token)


def _bucket(usage: Any, field: str) -> int:
    value = usage.get(field) if isinstance(usage, Mapping) else getattr(usage, field, 0)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def record_usage(usage: Any) -> None:
    """Append one row (a token-bucket mapping or a ``CanonicalUsage``) to the bound ledger."""
    from agent_runtime.chat_turn.engine.turn_token_budget import on_provider_call

    on_provider_call(usage)  # a turn's armed token ceiling sees every call (``turn_token_budget``)
    rows = _LEDGER.get()
    if rows is None or usage is None or len(rows) >= USAGE_LEDGER_MAX_ROWS:
        return
    rows.append({"call_index": len(rows) + 1, **{field: _bucket(usage, field) for field in CALL_FIELDS},
                 "billed_lane": _billed_lane()})


def _billed_lane() -> dict[str, Any]:
    lane = _LANE.get()
    if lane is None:
        return NOT_RECORDED_LANE
    try:
        return lane()
    except Exception:  # an unreadable lane must not cost the call its token row
        return {"state": "unattributed", "reason": "lane_unreadable"}


def on_post_api_request(usage: Any = None, **_context: Any) -> None:
    """``post_api_request`` hook: the call's normalized token buckets become a ledger row."""
    record_usage(usage)
