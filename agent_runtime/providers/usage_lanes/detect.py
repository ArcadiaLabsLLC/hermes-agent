"""The usage-lane vocabulary: which providers have a lane, which the operator is signed in to, and the words
an unavailable lane answers with.
"""

from __future__ import annotations

from typing import Optional

from .table import USAGE_LANES

__layer__ = "policy"
__all__ = [
    "DEFAULT_USAGE_TIMEOUT",
    "USAGE_NO_SOURCE",
    "USAGE_READ_FAILED",
    "USAGE_SCHEMA",
    "_USAGE_LANE_PROVIDERS",
    "resolve_active_usage_provider",
    "signed_in_lanes",
    "usage_failure",
    "usage_lane_scope",
    "_usage_provider_label",
]

# Typed per-provider account-limit snapshot Eternia reads instead of scraping the human /usage text.
USAGE_SCHEMA = "hermes.account_usage/v1"
DEFAULT_USAGE_TIMEOUT = 20.0
# Candidate lanes, in stable emission order: the keys of ``table.USAGE_LANES``, the one place a
# provider gets a lane. A lane is answered only for a provider the operator is signed in to.
_USAGE_LANE_PROVIDERS: tuple[str, ...] = tuple(USAGE_LANES)

#: ``unavailable_reason`` of a provider hermes has no usage report for, or is not signed in to.
USAGE_NO_SOURCE = "no_usage_source"
#: ``unavailable_reason`` of a signed-in provider WITH a usage lane whose read answered nothing or raised
#: (RT-USAGE-READ-FAILURE-SAYS-NO-USAGE-SOURCE); a raise also carries ``failure``, its class or HTTP status.
#: Both words reach Eternia through the generated mirror ``tests/fixtures/provider_usage_unavailable_reasons.json``.
USAGE_READ_FAILED = "usage_read_failed"


def _usage_provider_label(provider_id: str) -> str:
    """Human display name for a provider id, degrading to the id itself."""
    try:
        from hermes_cli.models import provider_label

        return provider_label(provider_id)
    except Exception:
        return provider_id


def resolve_active_usage_provider() -> Optional[str]:
    """Normalized effective provider id, mirroring the CLI runtime resolution
    seam (`hermes_cli/status.py::_effective_provider_label`) but emitting the id
    rather than a label. Fail-open → None; ``auto`` (unresolved) also maps to
    None so callers get a concrete id or nothing.
    """
    try:
        from hermes_cli.auth import AuthError, resolve_provider
        from hermes_cli.runtime_provider import resolve_requested_provider

        requested = resolve_requested_provider()
        try:
            effective = resolve_provider(requested)
        except AuthError:
            effective = requested or None
        normalized = str(effective or "").strip().lower() or None
        if normalized in {"", "auto"}:
            return None
        return normalized
    except Exception:
        return None


def usage_failure(exc: BaseException) -> str:
    """The fact a raised usage read carries in ``failure``: its CLASS NAME, or for an HTTP status error the
    bare status (``HTTP 401 — re-auth may be required``). Never ``str(exc)``, which could carry a token or URL;
    a status leaks nothing and is the one fact that separates a rejected credential from a broken network."""
    name = type(exc).__name__
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None) if response is not None else None
    if not isinstance(status, int) or name != "HTTPStatusError":
        return name
    suffix = " — re-auth may be required" if status in (401, 403) else ""
    return f"HTTP {status}{suffix}"


def usage_lane_scope(only_provider: Optional[str]) -> tuple[str, ...]:
    """The lanes this read may speak about, in stable emission order — ``_USAGE_LANE_PROVIDERS`` narrowed
    by ``--provider``. FILTER ONLY: it never adds an id."""
    providers = _USAGE_LANE_PROVIDERS
    if only_provider:
        norm = str(only_provider).strip().lower()
        providers = tuple(p for p in providers if p == norm)
    return providers


def signed_in_lanes(only_provider: Optional[str]) -> list[str]:
    """The lanes in scope whose provider the operator is signed in to, read through the providers
    feature's one fenced sign-in fact (``account._signed_in``: a borrowed CLI login never counts)."""
    from agent_runtime.providers.account import _signed_in

    # MUTATION: drop the _signed_in filter and test_usage_with_no_provider_answers_only_signed_in_lanes reds.
    return [provider for provider in usage_lane_scope(only_provider) if _signed_in(provider)]
