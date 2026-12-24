"""The one usage answer: one provider's usage, and that answer mapped over every signed-in lane.

``provider_usage`` is the per-provider body ``runtime.provider.usage`` answers; ``usage_envelope`` maps it
over the signed-in lanes concurrently under one shared deadline, and both ``runtime.provider.usage`` with no
provider and ``hermes harness usage`` answer it. No credential value crosses: the snapshot's ``raw`` body
is dropped, a raised read is named by class or HTTP status only, ``credential_source`` is a label block.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Optional

from .detect import (
    DEFAULT_USAGE_TIMEOUT,
    USAGE_NO_SOURCE,
    USAGE_READ_FAILED,
    USAGE_SCHEMA,
    usage_failure,
    usage_lane_scope,
)
from ..provider_lanes import active_provider_id
from .table import USAGE_LANES
from .serialize import _serialize_usage_lane, _serialize_usage_window, unavailable_usage_lane

__layer__ = "lanes"
__all__ = [
    "fetch_usage_lanes",
    "provider_usage",
    "signed_in_lanes",
    "usage_answer",
    "usage_envelope",
]


def signed_in_lanes(only_provider: Optional[str]) -> list[str]:
    """The lanes in scope whose provider the operator is signed in to, read through the providers
    feature's one fenced sign-in fact (``account._signed_in``: a borrowed CLI login never counts)."""
    from agent_runtime.providers.account import _signed_in

    # MUTATION: drop the _signed_in filter and test_usage_with_no_provider_answers_only_signed_in_lanes reds.
    return [provider for provider in usage_lane_scope(only_provider) if _signed_in(provider)]


def _no_lane() -> None:
    return None


def usage_answer(provider: str, *, active_provider: Optional[str]) -> dict:
    """One provider's usage lane: fetched through its ``table.USAGE_LANES`` row under the provider's
    ``credential_source`` (``usage_source.sourced_usage``), shaped by ``serialize``.

    A provider off the table, or one whose read answered nothing while signed out, says
    ``no_usage_source``; a signed-in lane whose read answered nothing says ``usage_read_failed``; a read
    that raised says ``usage_read_failed`` with ``failure`` naming its class or HTTP status.
    """
    from agent_runtime.providers.account import _signed_in
    from agent_runtime.providers.account_metadata import usage_snapshot
    from agent_runtime.providers.usage_source import sourced_usage

    active = provider == active_provider
    lane = USAGE_LANES.get(provider)
    try:
        sourced = sourced_usage(provider, lane.fetch if lane is not None else _no_lane)
    except Exception as exc:  # class or status only, never the message
        # MUTATION: answer USAGE_NO_SOURCE here and test_a_raised_usage_read_names_its_class reds.
        view = unavailable_usage_lane(provider, USAGE_READ_FAILED, active=active)
        return view | {"failure": usage_failure(exc), "credential_source": None}
    snapshot = usage_snapshot(provider, sourced.snapshot)
    # MUTATION: answer USAGE_NO_SOURCE always and test_a_signed_in_provider_whose_read_failed_says_so reds.
    reason = USAGE_READ_FAILED if lane is not None and snapshot is None and _signed_in(provider) else USAGE_NO_SOURCE
    view = _serialize_usage_lane(provider, snapshot, active=active, reason=reason)
    view["credential_source"] = sourced.credential_source
    if sourced.spends_api_key:
        view["plan_windows"] = [
            w for w in (_serialize_usage_window(win) for win in getattr(sourced.plan, "windows", ()))
            if w is not None
        ]
    return view


def provider_usage(provider: str, *, timeout: float = DEFAULT_USAGE_TIMEOUT) -> dict:
    """``runtime.provider.usage``'s per-provider answer: [usage_answer] with the active provider resolved,
    under the same deadline as the read of every lane."""
    (answer,) = fetch_usage_lanes([provider], active_provider=active_provider_id(), timeout=timeout)
    return answer


def fetch_usage_lanes(candidates: list[str], *, active_provider: Optional[str], timeout: float) -> list[dict]:
    """[usage_answer] for every candidate CONCURRENTLY, bounded by one overall wall-clock deadline. A lane
    past the deadline says ``usage_read_failed`` with ``failure: TimeoutError``; one lane failing never sinks
    another. Each lane runs in the caller's context, so a read for one agent stays under that agent's profile.
    Never blocks process exit on a hung fetch."""
    import concurrent.futures
    import contextvars

    if not candidates:
        return []
    answers: dict[str, dict] = {}
    deadline = time.monotonic() + max(0.0, float(timeout))
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(candidates))
    try:
        futures = {pool.submit(contextvars.copy_context().run, usage_answer, p, active_provider=active_provider): p
                   for p in candidates}
        for future, provider in futures.items():
            # A shared deadline forwarded as each future's bound keeps the whole read ≈ timeout.
            remaining = max(0.0, deadline - time.monotonic())
            try:
                answers[provider] = future.result(timeout=remaining)
            except concurrent.futures.TimeoutError as exc:
                view = unavailable_usage_lane(provider, USAGE_READ_FAILED, active=provider == active_provider)
                answers[provider] = view | {"failure": usage_failure(exc), "credential_source": None}
    finally:
        # Each fetch carries its own HTTP timeout; cancel_futures drops anything not yet started.
        pool.shutdown(wait=False, cancel_futures=True)
    return [answers[p] for p in candidates]


def usage_envelope(*, only_provider: Optional[str] = None, timeout: float = DEFAULT_USAGE_TIMEOUT) -> dict:
    """The ``hermes.account_usage/v1`` envelope: [usage_answer] for every signed-in lane (narrowed by
    ``only_provider``), in the table's order. ``runtime.provider.usage`` with no provider and
    ``hermes harness usage`` both answer it."""
    active = active_provider_id()
    candidates = signed_in_lanes(only_provider)
    return {
        "schema": USAGE_SCHEMA,
        "generated_at": datetime.now(UTC).isoformat(),
        "active_provider": active,
        "lanes": fetch_usage_lanes(candidates, active_provider=active, timeout=timeout),
    }
