from __future__ import annotations

import sys
from typing import Any

from hermes_constants import get_hermes_home
from .runtime_environment import required_packages_for, runtime_environment_status

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.install_roots import active_profile_name
from agent_runtime.providers.dependency_error import ProviderDependencyError

__layer__ = "stores"


def _packages_this_build_needs_for(personas) -> list[str]:
    """The provider client packages these personas need, less the SDKs this build's SDK-free clients replace."""
    packages: list[str] = []
    for persona in personas:
        for package in required_packages_for(
            provider=getattr(persona, "provider", None),
            api_mode=getattr(persona, "api_mode", None),
            model=getattr(persona, "model", None),
        ):
            if package not in packages:
                packages.append(package)
    # The SDKs an SDK-free build replaces are not required (RT-PHONE-TURN-REFUSED-FOR-A-PROVIDER-SDK-...);
    # the one answer lives beside that client.
    from agent_runtime.providers.sdk_free.client import packages_this_build_needs

    return packages_this_build_needs(packages)


def missing_packages_for_persona(persona) -> list[str]:
    """The packages a persona's turn needs on this build that are missing or broken here: the package of each
    issue the health block would name for it, without resolving the roots that block also reports."""
    issues = runtime_environment_status(_packages_this_build_needs_for([persona])).issues
    return list(dict.fromkeys(issue["package"] for issue in issues))


def provider_health_for_personas(personas: list[AgentPersona]) -> dict[str, Any]:
    """Return compact redaction-safe runtime/provider dependency health.

    This proves the exact interpreter running Harness can import the provider
    client dependencies before a live persona tick spends tokens. It intentionally
    reports paths to local interpreter/runtime roots, but never env dumps,
    credentials, provider config bodies, or tokens.
    """
    packages = _packages_this_build_needs_for(personas)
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
    from agent_runtime.agents import ensure_persisted_personas

    return provider_health_for_personas(ensure_persisted_personas(load_agent_runtime_config()))


def provider_health_for_persona(persona: AgentPersona) -> dict[str, Any]:
    return provider_health_for_personas([persona])


def assert_provider_health_for_persona(persona: AgentPersona) -> None:
    health = provider_health_for_persona(persona)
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
        persona=persona, issues=health["issues"],
    )
