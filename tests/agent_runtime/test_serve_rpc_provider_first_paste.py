"""A first saved API key records which credential turns spend (RT-FU-THE-PROVIDER-LIST-GIVES-EVERY-LANE-ITS-READINESS-ACTIVE-ISSUE-AND-ACCESS).

Plan D2's first paste: with no choice recorded, saving a key beside a stored Account keeps the
Account; with none, the key is chosen. Recorded where the key is saved, so Eternia guesses nothing.
Read through ``runtime.provider.key.set``; every secret is fake text.
"""

from __future__ import annotations

import json

from agent_runtime.serve.rpc.serve_rpc import provider as family
from tests.agent_runtime.test_serve_rpc_provider_source import KEY, _config, home  # noqa: F401

PASTED = "sk-ant-api03-fake-pasted-key-2222"


def _save(monkeypatch) -> dict:
    monkeypatch.setattr("agent_runtime.serve.rpc.serve_rpc.provider._on_phone", lambda: False)
    frame = family._runtime_provider_key_set(1, {"provider": "anthropic", "key": PASTED})
    assert PASTED not in json.dumps(frame) and KEY not in json.dumps(frame)
    assert "error" not in frame, frame
    return frame["result"]


def _chosen(root):
    return ((_config(root).get("providers") or {}).get("anthropic") or {}).get("credential_source")


def test_a_first_key_beside_a_stored_account_keeps_the_account(home, monkeypatch):
    """Killing mutation: answer ``api_key`` always in ``first_paste_source`` -> red."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = _save(monkeypatch)
    assert _chosen(home) == "account"
    assert result["credential_source"]["chosen"] == "account"


def test_a_first_key_with_no_account_chooses_the_key(home, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr("agent.anthropic_credentials.read_hermes_oauth_credentials", lambda: None)
    assert _save(monkeypatch)["credential_source"]["chosen"] == "api_key"
    assert _chosen(home) == "api_key"


def test_a_recorded_choice_is_never_overwritten(home, monkeypatch):
    family._runtime_provider_source_set(1, {"provider": "anthropic", "source": "api_key"})
    _save(monkeypatch)
    assert _chosen(home) == "api_key"
