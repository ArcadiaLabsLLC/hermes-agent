"""Provider SDKs are DECLARED, so a missing one is named before token spend.

Before 2026-08-09 the Anthropic SDK was not declared anywhere: preflight said
the runtime was healthy and the first Anthropic call installed the SDK from
inside the live turn. These pins hold the declaration and the shape of the
diagnostic the launcher renders.
"""

from __future__ import annotations

import pytest

import agent_runtime.providers.runtime_environment as runtime_environment
from agent_runtime.providers.runtime_environment import (
    install_command_for,
    missing_runtime_packages_for,
    required_packages_for,
    runtime_environment_status,
)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"provider": "anthropic"}, ["anthropic"]),
        ({"api_mode": "anthropic_messages"}, ["anthropic"]),
        ({"provider": "bedrock"}, ["boto3"]),
        ({"provider": "vertex"}, ["google-auth"]),
        ({"provider": "openai-codex", "api_mode": "codex_responses"}, ["openai"]),
    ],
)
def test_provider_sdks_are_declared(kwargs, expected):
    assert required_packages_for(**kwargs) == expected


def test_declared_names_are_distributions_not_import_paths():
    # `google.auth` is the import path; `google-auth` is what you pip install,
    # and it is also what the launcher turns into a reinstall target.
    assert required_packages_for(provider="vertex") == ["google-auth"]


def test_missing_anthropic_is_reported_before_token_spend(monkeypatch):
    monkeypatch.setattr(
        runtime_environment.engine_door, "there", lambda module: module != "anthropic"
    )

    status = runtime_environment_status(["anthropic"])

    assert status.package_available == {"anthropic": False}
    assert len(status.issues) == 1
    issue = status.issues[0]
    assert issue["kind"] == "runtime_dependency_missing"
    assert issue["package"] == "anthropic"
    # The summary is what the launcher copies to the clipboard — it has to
    # carry the command (upstream's locked-extra install) and the interpreter.
    assert install_command_for("anthropic") in issue["summary"]
    assert status.executable in issue["summary"]


def test_missing_anthropic_reaches_readiness(monkeypatch):
    monkeypatch.setattr(
        runtime_environment.engine_door, "there", lambda module: module != "anthropic"
    )

    assert missing_runtime_packages_for(provider="anthropic") == ["anthropic"]


def test_install_command_carries_the_provisioned_pin():
    # An operator following the diagnostic must land on the version the
    # provisioner would have installed, not on whatever PyPI serves today:
    # upstream's pm installs an extra from its lock, and that extra must be the
    # one pyproject declares for the distribution.
    import tomllib
    from pathlib import Path

    from pm.extras import install_hint

    assert install_command_for("anthropic") == install_hint("anthropic")
    pyproject = tomllib.loads((Path(__file__).resolve().parents[3] / "pyproject.toml").read_text(encoding="utf-8"))
    assert any(spec.startswith("anthropic==") for spec in pyproject["project"]["optional-dependencies"]["anthropic"])
