"""The usage-lane table: one strategy per provider, and the lane vocabulary it defines.

Program rule 12: a provider id reaches its behaviour through ``USAGE_LANES``, never
through an ``if provider_id == ...`` ladder. The one usage answer (``fetch.usage_answer``)
reads this ONE table; a provider off it has no usage source. The emission order is the
table's key order (``detect._USAGE_LANE_PROVIDERS``).

Every strategy imports its upstream reader lazily, at call time: a test that stubs
``agent.account_usage`` (or the credential readers) reaches the strategy, and a
lane nobody asks for costs no import.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final

from agent_runtime.upstream_doors import (
    anthropic_account_usage,
    codex_account_usage,
    openrouter_account_usage,
)

__layer__ = "policy"
__all__ = [
    "USAGE_LANES",
    "UsageLane",
]


@dataclass(frozen=True)
class UsageLane:
    """One provider's usage lane: fetch its snapshot (a snapshot, or None when the provider declines, or a
    raise; the one answer in ``fetch`` names each). Whether the operator is signed in is not the lane's
    to say: ``detect.signed_in_lanes`` reads the providers feature's fenced sign-in fact."""

    fetch: Callable[[], Any]


def _fetch_nous_usage():
    from agent_runtime.providers.account_metadata import nous_usage_snapshot

    return nous_usage_snapshot()


def _fetch_codex_usage():
    return codex_account_usage()


def _fetch_anthropic_usage():
    return anthropic_account_usage()


def _fetch_openrouter_usage():
    return openrouter_account_usage(None, None)


#: Every usage lane, in stable emission order. Adding a provider is one row here.
USAGE_LANES: Final[Mapping[str, UsageLane]] = MappingProxyType(
    {
        "openai-codex": UsageLane(fetch=_fetch_codex_usage),
        "anthropic": UsageLane(fetch=_fetch_anthropic_usage),
        "openrouter": UsageLane(fetch=_fetch_openrouter_usage),
        "nous": UsageLane(fetch=_fetch_nous_usage),
    }
)
