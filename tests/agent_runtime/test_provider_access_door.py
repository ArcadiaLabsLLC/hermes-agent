"""Upstream's credential readers reach the bound owner through the providers door, never plugins.

``provider_secret``, ``provider_credential_file`` and ``provider_configuration`` answer as if no
owner existed while nothing is bound, and from the owner's home once ``HERMES_AUTH_HOME`` (or its
context override) binds one. A first credential read never runs plugin discovery (v0216 plan §1:
650-900 ms at v0.21.6's 53 plugins on the hottest path of every process).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime import providers as access
from agent_runtime.install_roots import reset_hermes_auth_home_override, set_hermes_auth_home_override

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def no_discovery(monkeypatch):
    from hermes_cli import plugins

    def _refuse(*_args, **_kwargs):
        raise AssertionError("a provider read ran plugin discovery")

    monkeypatch.setattr(plugins, "discover_plugins", _refuse)
    monkeypatch.delenv("HERMES_AUTH_HOME", raising=False)


def test_an_unbound_read_takes_the_native_path_without_discovery(no_discovery, tmp_path):
    """Killing mutation: ``provider_secret`` answering ``""`` unbound -> a native key read is skipped, red."""
    profile = {"model": {"default": "local"}}
    assert access.provider_credential_file("auth.json", tmp_path) == tmp_path / "auth.json"
    assert access.provider_secret("API_KEY") is None
    assert access.provider_configuration(profile) == profile


def test_an_env_bound_read_reads_the_owners_store(no_discovery, tmp_path, monkeypatch):
    """Killing mutation: ``provider_credential_file`` ignoring the bound home -> the profile's file, red."""
    owner = tmp_path / "owner"
    owner.mkdir()
    (owner / ".env").write_text("OWNER_ONLY_KEY=owner-value\n", encoding="utf-8")
    monkeypatch.setenv("HERMES_AUTH_HOME", str(owner))
    assert access.provider_credential_file("auth.json", tmp_path / "profile") == owner.resolve() / "auth.json"
    assert access.provider_secret("OWNER_ONLY_KEY") == "owner-value"
    assert access.provider_secret("NOT_SET_ANYWHERE") == ""


def test_a_contextvar_bound_read_reads_the_owners_store(no_discovery, tmp_path):
    owner = tmp_path / "owner"
    owner.mkdir()
    token = set_hermes_auth_home_override(owner)
    try:
        assert access.provider_credential_file("auth.json", tmp_path / "p") == owner.resolve() / "auth.json"
    finally:
        reset_hermes_auth_home_override(token)
    assert access.provider_credential_file("auth.json", tmp_path / "p") == tmp_path / "p" / "auth.json"


@pytest.mark.timeout(120)
def test_a_fresh_process_first_credential_read_loads_no_plugins(tmp_path):
    """Positive runtime proof: a real interpreter's first ``_auth_file_path()`` never discovers."""
    home = tmp_path / ".hermes"
    home.mkdir()
    code = (
        "import hermes_cli.auth as auth, hermes_cli.plugins as plugins\n"
        "auth._auth_file_path()\n"
        "print('DISCOVERED' if plugins.get_plugin_manager()._discovered else 'CLEAN')\n"
    )
    env = {**os.environ, "HERMES_HOME": str(home), "PYTHONPATH": str(REPO_ROOT)}
    env.pop("HERMES_AUTH_HOME", None)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         timeout=100, cwd=REPO_ROOT, env=env, check=False)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip().splitlines()[-1] == "CLEAN"
