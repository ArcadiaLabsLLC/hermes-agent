"""Usage snapshots and envelopes as dicts: windows, lanes, the empty and the degraded envelope.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone, UTC
from typing import Optional

from agent_runtime.vocabulary import iso_timestamp
from agent_runtime.providers.account_render import account_view

from .detect import USAGE_SCHEMA, _usage_provider_label

__layer__ = "policy"
__all__ = [
    "_USAGE_LANE_SUPPRESSING_STAGES",
    "empty_usage_envelope",
    "_serialize_usage_lane",
    "_serialize_usage_window",
    "stamp_usage_degraded",
    "unavailable_usage_lane",
    "usage_lanes_suppressed",
    "without_login_email",
]

# ``reset_at`` / ``fetched_at`` are written by the fork's one wall-clock
# normalizer, ``agent_runtime.vocabulary.clock.iso_timestamp`` (naive read as UTC,
# ``Z``-suffixed); the human render reads them back with ``clock.parse_iso``.
# The launcher parses both with ``DateTime.tryParse``, which accepts ``Z``
# (owner ruling 2026-09-25).


def _serialize_usage_window(window) -> Optional[dict]:
    """Serialize one usage window into a lane-window dict, or return None to DROP
    the window.

    A non-finite ``used_percent`` (NaN / inf leaking out of an upstream fetcher)
    would serialize through ``emit_json`` — which is ``json.dumps`` with the
    default ``allow_nan=True`` — as the bare tokens ``NaN`` / ``Infinity``. That
    is invalid JSON, and the Launcher's strict parser drops the ENTIRE envelope
    into its failure state. So a non-finite percent drops just this window (never
    nulled, never clamped) rather than corrupting the whole payload. A genuinely
    unknown percent (``None``) is still a valid window and is kept.
    """
    used = window.used_percent
    if used is not None:
        try:
            used = float(used)
        except (TypeError, ValueError):
            # Non-numeric percent (shouldn't happen for a typed snapshot): treat
            # as unknown rather than crash the whole envelope.
            used = None
        else:
            if not math.isfinite(used):
                return None
    return {
        "label": window.label,
        # Raw float, not clamped — the console decides how to present overage.
        "used_percent": used,
        "reset_at": iso_timestamp(window.reset_at),
        "detail": window.detail,
        # ``account``: exhausting it exhausts the login; ``model``: it caps one model
        # family only (Anthropic's Opus / Sonnet week), so the launcher's headline
        # (``pickHeadlineWindow``) never reads it as the account being out.
        # RT-USAGE-WINDOW-SCOPE-SERIALIZE.
        "scope": window.scope,
    }


def unavailable_usage_lane(provider_id: str, reason: str, *, active: bool) -> dict:
    return {
        "provider": provider_id,
        "display_name": _usage_provider_label(provider_id),
        "active": active,
        "available": False,
        "account": account_view(provider_id, None),
        "title": None,
        "plan": None,
        "source": None,
        "fetched_at": None,
        "windows": [],
        "details": [],
        "unavailable_reason": reason,
    }


def _serialize_usage_lane(provider_id: str, snapshot, *, active: bool, reason: str) -> dict:
    """Serialize an AccountUsageSnapshot into a lane dict; a None snapshot (the fetcher declined without
    raising) is the unavailable lane carrying ``reason``, which ``fetch.usage_answer`` chooses. The
    snapshot's ``raw`` body never crosses."""
    if snapshot is None:
        return unavailable_usage_lane(provider_id, reason, active=active)
    return {
        "provider": provider_id,
        "display_name": _usage_provider_label(provider_id),
        "active": active,
        "available": bool(snapshot.available),
        "account": account_view(provider_id, snapshot),
        "title": getattr(snapshot, "title", None),
        "plan": snapshot.plan,
        "source": snapshot.source,
        "fetched_at": iso_timestamp(snapshot.fetched_at),
        # A window whose percent is non-finite serializes to None and is dropped
        # here — an empty windows list on an otherwise-available lane is honest.
        "windows": [
            w
            for w in (_serialize_usage_window(win) for win in snapshot.windows)
            if w is not None
        ],
        "details": [str(d) for d in snapshot.details],
        "unavailable_reason": snapshot.unavailable_reason,
    }


#: The degrade stages that can have EATEN LANES — the discriminator
#: [usage_lanes_suppressed] reads, and the ONE place that judgement is written.
#:
#: The stages are the command line's two fallbacks (``build``, ``serialize``): the one answer
#: (``fetch.usage_envelope``) isolates every lane itself. Every stage name is a fixed literal chosen at
#: the raising seam, never derived from an exception, so it leaks nothing.
_USAGE_LANE_SUPPRESSING_STAGES: tuple[str, ...] = (
    "build",
    "serialize",
)


def stamp_usage_degraded(payload: dict, stage: str, exc: BaseException) -> dict:
    """Record ``degraded[stage] = <ExceptionClass>`` on a usage envelope.

    The same ``{unit: ExceptionClass}`` shape as ``block_errors`` on the
    provider-visibility payload (see [_record_visibility_block]) — one idiom for
    "this builder tried and failed", on both halves of the provider surface.

    Why it exists: empty ``lanes`` would otherwise mean "no signed-in providers"
    OR "the command line's build or write gave way"; the renderer's positive claim
    ("no signed-in providers detected") consults this field before making it.
    First cause wins (``setdefault``). Class name only, never ``str(exc)``.
    """
    payload.setdefault("degraded", {}).setdefault(stage, type(exc).__name__)
    return payload


def usage_lanes_suppressed(payload: dict) -> Optional[str]:
    """The exception class of a degrade that SUPPRESSED lanes, or None.

    Only the stages in [_USAGE_LANE_SUPPRESSING_STAGES] can have eaten lanes.
    """
    degraded = payload.get("degraded")
    if not isinstance(degraded, dict):
        return None
    for stage in _USAGE_LANE_SUPPRESSING_STAGES:
        found = degraded.get(stage)
        if found:
            return str(found)
    return None


def without_login_email(answer: dict) -> dict:
    """*answer* (one lane, or an envelope of lanes) with every ``account.email`` null: the login email is
    the machine owner's alone, so a paired device's or any other remote caller's read never carries it, nor an
    organisation a provider named after it."""

    def lane(view: dict) -> dict:
        account = view.get("account")
        if not isinstance(account, dict):
            return view
        named_after = "@" in str(account.get("organisation") or "")
        return view | {"account": account | {"email": None} | ({"organisation": None} if named_after else {})}

    if isinstance(answer.get("lanes"), list):
        return answer | {"lanes": [lane(view) if isinstance(view, dict) else view for view in answer["lanes"]]}
    return lane(answer)


def empty_usage_envelope(degraded: Optional[tuple[str, BaseException]] = None) -> dict:
    """Minimal, always-serializable ``hermes.account_usage/v1`` envelope with no
    lanes — the guaranteed fallback whenever a richer build or serialization step
    fails.

    ``degraded`` is the ``(stage, exception)`` that forced the fallback. It is
    optional only because a caller may genuinely have no cause to name; every
    caller that DOES have one passes it, because this envelope's empty ``lanes``
    is otherwise the same two-meaninged absence EG-6.1 removed everywhere else —
    and here it is emitted at the exact moment something is known to be broken.
    """
    payload: dict = {
        "schema": USAGE_SCHEMA,
        "generated_at": datetime.now(UTC).isoformat(),
        "active_provider": None,
        "lanes": [],
    }
    if degraded is not None:
        stage, exc = degraded
        stamp_usage_degraded(payload, stage, exc)
    return payload
