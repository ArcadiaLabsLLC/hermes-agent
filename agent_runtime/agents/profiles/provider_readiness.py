"""Whether a persona's provider and runtime packages are ready here: the provider verdict, memoised 60 s per profile scope and resolver."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hermes_cli.auth import AuthError
from agent_runtime.providers import probe_runtime_provider
from agent_runtime.vocabulary import register_process_state

from agent_runtime.agents.profiles.readiness_words import (
    READINESS_AUTH_ATTENTION,
    READINESS_CONFIG_ERROR,
    READINESS_RUNTIME_DEPENDENCY_MISSING,
    ReadinessIssue,
)

__layer__ = "stores"

__all__ = ["cached_provider_readiness", "provider_issue", "runtime_dependency_issue"]

#: The provider stack loads lazily (PEP 562 below): a store-only import of this module — the
#: persona package at plugin load, under a cold ``harness gateway peers list`` — must not pay for it.
def __getattr__(name: str):
    if name != "resolve_runtime_provider":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from hermes_cli.runtime_provider import resolve_runtime_provider

    globals()[name] = resolve_runtime_provider
    return resolve_runtime_provider


def _is_upstream_resolver(resolver) -> bool:
    """True for upstream's own ``hermes_cli.runtime_provider.resolve_runtime_provider``, False for a test's
    stand-in, read from the function itself rather than a copy captured on first use."""
    return (getattr(resolver, "__module__", None) == "hermes_cli.runtime_provider"
            and getattr(resolver, "__qualname__", None) == "resolve_runtime_provider")


def _runtime_provider_resolver():
    """This module's ``resolve_runtime_provider`` — a test's patch when one is set — loaded on first use."""
    return globals().get("resolve_runtime_provider") or __getattr__("resolve_runtime_provider")


# Provider readiness TTL memo.
#
# ``resolve_runtime_provider`` selects a credential and, when a token is near
# expiry, performs a LIVE OAuth refresh (``refresh_codex_oauth_pure``, ~2.8s and
# the dominant 8s↔20s snapshot variance driver, measured 2026-07-23). A snapshot
# is a read-only observability build and must NOT do a network round-trip per
# agent per build. Cleanly separating "inspect cached token state" from "refresh"
# lives deep in the auth credential pool and would risk changing auth semantics
# (explicitly out of scope), so this caches the READINESS ANSWER with a short TTL
# instead: the same resolve (and, on the TTL boundary, the same possible refresh)
# runs at most once per 60s per (provider, model), and a genuinely expired
# credential surfaces the SAME ``auth_attention`` answer it does today — just
# without a per-build refresh. The memo also keys on the resolver's identity, so
# a monkeypatched/hot-swapped ``resolve_runtime_provider`` invalidates the entry
# immediately (same pattern as ``_installed_skill_catalog``).
#
# The key MUST carry the active profile/auth scope, not just (provider, model):
# ``provider_issue`` runs inside ``persona_profile_context``, which diverts the
# Hermes home and the shared-auth home context-locally so
# ``resolve_runtime_provider`` reads PER-PROFILE config and secrets. Keyed on
# (provider, model) alone, the first profile's verdict leaks to every other
# profile requesting the same pair within the TTL — one build could show agent B
# "ready" on agent A's credentials (or falsely flag A with B's auth_attention).
# Both components resolve through the ContextVar-first accessors INSIDE this
# call, so the key reflects the CALLER's active binding rather than whatever
# scope happens to own the process env right now (env writes are process-wide;
# the ContextVars are per-task — see agent_runtime/agents/profiles/profile_context.py).
_PROVIDER_ISSUE_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class _ProviderIssueEntry:
    """One memoised provider verdict: when it was read, by which resolver, and the answer."""

    at: float
    fn: Any
    issue: ReadinessIssue | None


class _ProviderIssueMemo:
    """The process's provider verdicts by (profile home, auth home, provider, model)."""

    def __init__(self) -> None:
        self.entries: dict[tuple[str, str, str, str], _ProviderIssueEntry] = {}

    def reset(self) -> None:
        self.entries.clear()


_PROVIDER_ISSUES = _ProviderIssueMemo()
register_process_state(__name__, _PROVIDER_ISSUES.reset, holds=("_PROVIDER_ISSUES",))


def _provider_issue_cache_clear() -> None:
    """Test hook — drop the provider readiness TTL memo."""
    _PROVIDER_ISSUES.reset()


def _is_local_llama(provider) -> bool:
    from agent_runtime.providers import is_local_llama_provider

    return is_local_llama_provider(provider)


def _reads_local_llama(provider) -> bool:
    """Whether this provider is the local engine and this build carries it (the phone leaves it out)."""
    from agent_runtime.install_roots import runs_here

    return runs_here("agent_runtime.providers.local_llama") and _is_local_llama(provider)


def _local_llama_issue(model) -> ReadinessIssue | None:
    """A local model reads ready when the catalog lists it selectable.

    Saved local identity is not an API-key credential. Live readiness is checked at the model lease
    boundary; do not hide the configurable agent merely because its local server is off or this
    probe is out of process."""
    from agent_runtime.providers import local_llama_catalog_visibility as catalog_visibility

    if any(row["model_id"] == model and row["selectable"] for row in catalog_visibility()["models"]):
        return None
    return ReadinessIssue(READINESS_CONFIG_ERROR, "Configure the selected local llama model on this installation")


def provider_issue(persona) -> ReadinessIssue | None:
    """The persona's provider verdict over the model its profile holds: the local engine's catalog, nothing to
    check, or the memoised probe."""
    from agent_runtime.agents.profiles.profile_model import persona_profile_model

    choice = persona_profile_model(persona)
    provider, model = choice.provider, choice.model
    if _reads_local_llama(provider):
        return _local_llama_issue(model)
    if not provider and not model:
        return None
    return _memoised_provider_issue(provider, model)


def _provider_issue_key(provider, model) -> tuple[str, str, str, str]:
    """The memo key: the active profile home and auth home, then the provider and model."""
    from hermes_constants import get_hermes_home
    from agent_runtime.install_roots import get_hermes_auth_home

    # BOTH components are ContextVar-aware resolvers, never raw env reads. Under
    # ``persona_profile_context`` there IS no env mirror to read — the binding is
    # context-local — and under the env-exporting mode the two channels agree,
    # so the resolvers are correct in both and the raw reads were correct in
    # only one. The rule the auth component was always written to: the key must
    # mirror the auth store selection's ACTUAL input, and
    # ``hermes_cli/auth.py::_auth_file_path`` consumes ``get_hermes_auth_home()``.
    return (str(get_hermes_home()), get_hermes_auth_home(), str(provider or ""), str(model or ""))


def _memoised_provider_issue(provider, model) -> ReadinessIssue | None:
    import time

    key = _provider_issue_key(provider, model)
    fn = _runtime_provider_resolver()
    now = time.monotonic()
    entry = _PROVIDER_ISSUES.entries.get(key)
    if entry is not None and entry.fn is fn and now - entry.at < _PROVIDER_ISSUE_TTL_SECONDS:
        return entry.issue
    issue = _compute_provider_issue(fn, provider, model)
    _PROVIDER_ISSUES.entries[key] = _ProviderIssueEntry(at=now, fn=fn, issue=issue)
    return issue


def cached_provider_readiness(persona) -> dict[str, str | None]:
    """The provider verdict the last readiness walk left in the memo, read and never probed.

    ``{"provider": "ready" | "not_ready" | "unknown", "reason": ...}``: ``unknown`` when no current memo
    entry exists (no walk ran inside the TTL, or a persona with nothing to check); ``reason`` is
    ``auth_failed`` for a refused sign-in, the memo's own issue code otherwise. The first send's accept
    reads this instead of walking a cold profile (RT-PKG-THE-FIRST-SEND-REUSES-OR-PLACES-ONE-INSTANCE-ONCE, D3).
    """
    import time

    from agent_runtime.agents.profiles.profile_model import persona_profile_model

    choice = persona_profile_model(persona)
    provider, model = choice.provider, choice.model
    entry = _PROVIDER_ISSUES.entries.get(_provider_issue_key(provider, model)) if provider or model else None
    if entry is None or time.monotonic() - entry.at >= _PROVIDER_ISSUE_TTL_SECONDS:
        return {"provider": "unknown", "reason": None}
    if entry.issue is None:
        return {"provider": "ready", "reason": None}
    reason = "auth_failed" if entry.issue.code == READINESS_AUTH_ATTENTION else entry.issue.code
    return {"provider": "not_ready", "reason": reason}


def _compute_provider_issue(resolver, provider, model) -> ReadinessIssue | None:
    if _is_upstream_resolver(resolver):
        if provider == "openai-codex":
            return _codex_provider_issue()
        # Readiness is a READ: the resolved runtime dict is discarded below —
        # only whether it RAISED is used. The plain resolver would nevertheless
        # advance a round-robin credential pool and rewrite the whole credential
        # store to persist the cursor, so an unattended build moves
        # ``auth.json`` with no credential change. That file is read by this
        # very pass and is NOT in the snapshot's declared input closure, so the
        # moved bytes buy a false cache HIT rather than a rebuild (MCF-16) —
        # the same class as the codex branch above, which already refuses to
        # refresh during a snapshot. Route through the named non-persisting
        # entry point; a monkeypatched resolver stands in for the whole
        # function and is called as supplied.
        resolver = probe_runtime_provider
    try:
        resolver(requested=provider, target_model=model)
    except AuthError as exc:
        return ReadinessIssue(READINESS_AUTH_ATTENTION, _safe_provider_summary(str(exc)))
    except Exception as exc:
        return ReadinessIssue(READINESS_CONFIG_ERROR, f"Provider readiness check failed: {type(exc).__name__}")
    return None


def _codex_provider_issue() -> ReadinessIssue | None:
    """Codex readiness, answered by the RUN PATH's credential sources — read-only.

    Was ``_pooled_provider_issue``, and the rename is the fix: it asked
    ``load_pool("openai-codex").peek()`` and nothing else, so it reported
    attention off the pool alone while the turn it was describing was being
    served by ``resolve_codex_runtime_credentials()`` from the singleton token
    set in the auth store. One authority answered the card and a different one
    answered the request. A pool entry inside an exhaustion cooldown — up to an
    hour by default, longer for a persisted 429 reset — put an amber
    "Provider credential attention required" line on an agent whose every turn
    succeeded.

    The order and both sources now live beside the run path they mirror, in
    ``agent_runtime.providers.probes.codex_credentials_resolvable_read_only``; the
    reason they cannot be answered by simply calling the resolver is written
    there and at ``codex_auth_store_credentials_present``. What has NOT changed
    is why this branch exists at all (MCF-16): readiness refreshes no token,
    advances no rotation cursor and writes no byte of the credential store,
    which the plain resolver would do on a file the snapshot's fingerprint does
    not declare.
    """

    try:
        from agent_runtime.providers import codex_credentials_resolvable_read_only

        resolvable = codex_credentials_resolvable_read_only()
    except Exception as exc:
        return ReadinessIssue(READINESS_CONFIG_ERROR, f"Provider readiness check failed: {type(exc).__name__}")
    if not resolvable:
        return ReadinessIssue(READINESS_AUTH_ATTENTION, "Provider credential attention required")
    return None


def runtime_dependency_issue(persona) -> ReadinessIssue | None:
    """The persona's runtime-package verdict over its profile's model: the turn preflight's own answer
    (``providers.health``)."""
    from agent_runtime.providers import missing_packages_for_model
    from agent_runtime.agents.profiles.profile_model import persona_profile_model

    missing = missing_packages_for_model(persona_profile_model(persona))
    if not missing:
        return None
    return ReadinessIssue(READINESS_RUNTIME_DEPENDENCY_MISSING, f"Missing runtime packages: {', '.join(missing)}")


def _safe_provider_summary(message: str) -> str:
    text = str(message or "provider credential attention required")
    for unsafe in ("api_key", "API key", "access_token", "refresh_token", "Authorization"):
        text = text.replace(unsafe, "credential")
    return text
