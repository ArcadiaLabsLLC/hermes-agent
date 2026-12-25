"""``runtime.provider.env_token.remove`` deletes a stale env token's lines and pool entries
(RT-SIGNOUT-ENV-TOKEN-REMOVE). Fake values only; no provider is reached."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

import hermes_constants
from hermes_cli import credential_lifecycle
from agent_runtime.providers import account as provider_account
from agent_runtime.rpc_methods import provider as family
from agent_runtime.serve_methods import ERR_CONFLICT, ERR_INVALID_PARAMS

SECRET = "SENTINEL-ENV-TOKEN-0000000000"


purged: list[tuple[str, str]] = []


@pytest.fixture
def namespace(tmp_path, monkeypatch):
    root = tmp_path / "root"
    for profile in ("base", "neko"):
        (root / "profiles" / profile).mkdir(parents=True)
    (root / ".env").write_text(f"ANTHROPIC_TOKEN={SECRET}\nKEEP=1\n", encoding="utf-8")
    (root / "profiles" / "neko" / ".env").write_text(f"export ANTHROPIC_TOKEN={SECRET}\nOTHER=2\n", encoding="utf-8")
    (root / "profiles" / "base" / ".env").write_text("KEEP=3\n", encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(root / "profiles" / "base"))
    monkeypatch.setattr(hermes_constants, "get_default_hermes_root", lambda home=None: root)
    purged.clear()
    monkeypatch.setattr(credential_lifecycle, "purge_env_credential_references",
                        lambda var: purged.append((str(hermes_constants.get_hermes_home()), var)) or {
                            "pool_pruned": [], "providers": []})
    from hermes_cli import auth

    monkeypatch.setattr(auth, "get_auth_status", lambda provider: {"logged_in": False})
    return root


def test_remove_deletes_every_line_and_the_entry_each_seeded(namespace, monkeypatch):
    """Killing mutation: ``_remove_env_token_in_home`` without the home override -> the base .env is
    edited and the token lines stay, red; skip the pool and source purge -> nothing purged, red."""
    monkeypatch.setattr(provider_account, "_env_tokens_left", lambda provider: [
        {"variable": "ANTHROPIC_TOKEN", "files": [".env", "profiles/neko/.env"]}])
    result = provider_account.provider_env_token_remove("anthropic", "ANTHROPIC_TOKEN")
    assert SECRET not in json.dumps(result)
    assert result["removed_from"] == [".env", "profiles/neko/.env"]
    assert (namespace / ".env").read_text(encoding="utf-8") == "KEEP=1\n"
    assert (namespace / "profiles" / "neko" / ".env").read_text(encoding="utf-8") == "OTHER=2\n"
    assert (namespace / "profiles" / "base" / ".env").read_text(encoding="utf-8") == "KEEP=3\n"
    assert sorted(purged) == sorted([(str(namespace), "ANTHROPIC_TOKEN"),
                                     (str(namespace / "profiles" / "neko"), "ANTHROPIC_TOKEN")])
    assert os.environ.get("ANTHROPIC_TOKEN") is None


def test_a_sign_out_names_the_files_that_still_hold_the_token(namespace, monkeypatch):
    """Killing mutation: ``_env_tokens_left`` answering ``[]`` -> red; a value read out -> SECRET leaks, red."""
    from hermes_cli import auth_commands

    (namespace / "profiles" / "base" / ".env").write_text("ANTHROPIC_TOKEN_OLD=1\n", encoding="utf-8")
    monkeypatch.setattr(auth_commands, "auth_logout_command", lambda args: None)
    monkeypatch.setattr("agent.credential_pool.load_pool", lambda provider: SimpleNamespace(
        entries=lambda: [SimpleNamespace(source="env:ANTHROPIC_TOKEN", access_token=SECRET)]))
    result = provider_account.provider_signout("anthropic")
    assert SECRET not in json.dumps(result)
    assert result["env_tokens"] == [{"variable": "ANTHROPIC_TOKEN", "files": [".env", "profiles/neko/.env"]}]


def test_only_a_variable_signout_reported_can_be_removed(namespace, monkeypatch):
    """Killing mutation: drop the ``variable not in left`` refusal -> KEEP is erased, red."""
    monkeypatch.setattr(provider_account, "_env_tokens_left", lambda provider: [
        {"variable": "ANTHROPIC_TOKEN", "files": [".env"]}])
    frame = family._runtime_provider_env_token_remove(1, {"provider": "anthropic", "variable": "KEEP"})
    assert (frame["error"]["code"], frame["error"]["data"]["reason"]) == (ERR_CONFLICT, "env_token_unknown")
    assert "KEEP=1" in (namespace / ".env").read_text(encoding="utf-8")


def test_the_verb_requires_a_variable_and_answers_over_the_wire(namespace, monkeypatch):
    """Killing mutation: drop the ``variable_required`` check -> a refusal from the account layer, red."""
    frame = family._runtime_provider_env_token_remove(1, {"provider": "anthropic"})
    assert (frame["error"]["code"], frame["error"]["data"]["reason"]) == (ERR_INVALID_PARAMS, "variable_required")
    monkeypatch.setattr(provider_account, "_env_tokens_left", lambda provider: [
        {"variable": "ANTHROPIC_TOKEN", "files": [".env"]}])
    frame = family._runtime_provider_env_token_remove(1, {"provider": "anthropic", "variable": "ANTHROPIC_TOKEN"})
    assert SECRET not in json.dumps(frame)
    assert frame["result"]["removed_from"] == [".env"]


def test_a_locked_env_refuses_instead_of_reading_as_done(namespace, monkeypatch):
    """Killing mutation: drop ``require_env_writable`` -> the verb answers removed while the line stays, red."""
    from hermes_cli import config

    monkeypatch.setattr(config, "env_write_refusal", lambda key, action: "locked")
    monkeypatch.setattr(provider_account, "_env_tokens_left", lambda provider: [
        {"variable": "ANTHROPIC_TOKEN", "files": [".env"]}])
    frame = family._runtime_provider_env_token_remove(1, {"provider": "anthropic", "variable": "ANTHROPIC_TOKEN"})
    assert frame["error"]["data"]["reason"] == "env_token_remove_failed"
    assert SECRET in (namespace / ".env").read_text(encoding="utf-8")
