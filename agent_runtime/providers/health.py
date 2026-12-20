from __future__ import annotations

import sys
from typing import Any

from hermes_constants import get_hermes_home
from .runtime_environment import required_packages_for, runtime_environment_status

from agent_runtime.install_roots import roots
from agent_runtime.install_roots import active_profile_name
from agent_runtime.providers.dependency_error import ProviderDependencyError
from agent_runtime.providers.model_route import ModelChoice

__layer__ = "stores"


def _packages_this_build_needs_for(choices: list[ModelChoice]) -> list[str]:
    """The provider client packages these model choices need, less the SDKs this build's SDK-free clients replace."""
    packages: list[str] = []
    for choice in choices:
        for package in required_packages_for(provider=choice.provider, api_mode=choice.api_mode, model=choice.model):
            if package not in packages:
                packages.append(package)
    # The SDKs an SDK-free build replaces are not required (RT-PHONE-TURN-REFUSED-FOR-A-PROVIDER-SDK-...);
    # the one answer lives beside that client.
    from agent_runtime.providers.sdk_free.client import packages_this_build_needs

    return packages_this_build_needs(packages)


def missing_packages_for_model(choice: ModelChoice) -> list[str]:
    """The packages a turn on an agent's model choice needs on this build that are missing or broken here: the
    package of each issue the health block would name for it, without resolving the roots that block also reports."""
    issues = runtime_environment_status(_packages_this_build_needs_for([choice])).issues
    return list(dict.fromkeys(issue["package"] for issue in issues))


def provider_health_for_models(choices: list[ModelChoice]) -> dict[str, Any]:
    """Return compact redaction-safe runtime/provider dependency health.

    This proves the exact interpreter running Harness can import the provider
    client dependencies before a live persona tick spends tokens. It intentionally
    reports paths to local interpreter/runtime roots, but never env dumps,
    credentials, provider config bodies, or tokens.
    """
    packages = _packages_this_build_needs_for(choices)
    env = runtime_environment_status(packages)
    issues = list(env.issues)
    return {
        "ok": not issues,
        "interpreter": env.executable,
        "runtime_root": str(roots.store_root()),
        "hermes_home": str(get_hermes_home()),
        "hermes_profile": active_profile_name(),
        "required_packages": packages,
        "package_available": env.package_available,
        "issues": issues,
    }


def runtime_health() -> dict[str, Any]:
    """The ``harness health`` block — ONE implementation, two doors.

    ``harness health --json`` prints it and ``runtime.health`` (the method lane)
    returns it, so the launcher's start-up and Connections probes can read the
    same block over the running serve instead of paying a cold ``harness
    status`` (a ~3 MB projection) for the one key they read. It is the roster
    this runtime would tick, with every persisted persona, checked against the
    interpreter running it — the ``runtime_health`` key ``harness status`` also
    carries, computed the same way.
    """
    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas, persona_profile_model

    return provider_health_for_models(
        [persona_profile_model(persona) for persona in ensure_persisted_personas(load_agent_runtime_config())])


def provider_health_for_model(choice: ModelChoice) -> dict[str, Any]:
    return provider_health_for_models([choice])


def assert_provider_health_for_model(choice: ModelChoice) -> None:
    """Refuse before any token when the model choice a turn runs on needs a package this interpreter lacks."""
    health = provider_health_for_model(choice)
    if health["ok"]:
        return
    issue_bits = []
    for issue in health["issues"]:
        package = issue.get("package") or "runtime dependency"
        kind = issue.get("kind") or "runtime_dependency_missing"
        issue_bits.append(f"{kind}:{package}")
    detail = ", ".join(issue_bits) or "runtime dependency issue"
    raise ProviderDependencyError(
        f"Harness provider dependency preflight failed before token spend: {detail}; interpreter={sys.executable}",
        choice=choice, issues=health["issues"],
    )
