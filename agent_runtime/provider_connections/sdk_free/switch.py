"""Whether this build uses the provider SDKs, and which provider packages it then needs. Loads no client."""

from __future__ import annotations

from collections.abc import Iterable

__layer__ = "stores"
__all__ = ["SDK_FREE_REPLACED", "packages_this_build_needs", "provider_sdks_enabled"]


def provider_sdks_enabled() -> bool:
    """``agent.provider_sdks`` — off in a profile that ships no provider SDK."""
    from agent_runtime.install_roots import config_switch

    return config_switch("agent", "provider_sdks", default=True)


#: The provider SDKs these clients replace when a profile ships none (``agent.provider_sdks: false``,
#: the phone): they speak those wires themselves, and the phone's ``openai`` stand-in carries no
#: ``__spec__`` on purpose, so a ``find_spec`` probe reads it missing. The rest (boto3, google-auth)
#: have no SDK-free arm and stay required.
SDK_FREE_REPLACED = frozenset({"openai", "anthropic"})


def packages_this_build_needs(packages: Iterable[str]) -> list[str]:
    """``packages`` (a provider's required or missing distributions) less the SDKs this build's
    SDK-free clients replace — the ONE answer to "which provider libraries does this build need",
    asked by the turn preflight (``agent_runtime.providers.health``), whose answer agent readiness
    reads too. The dependency report (``agent_runtime.providers.dependencies``)
    answers a different question — what can be INSTALLED — and an SDK-free build installs nothing, so
    it stops at ``provider_sdks_enabled`` before listing anything
    (RT-PHONE-AGENT-READINESS-ASKS-FOR-PROVIDER-LIBRARIES-THE-PHONE-DOES-NOT-USE)."""
    replaced = frozenset() if provider_sdks_enabled() else SDK_FREE_REPLACED
    return [package for package in packages if package not in replaced]
