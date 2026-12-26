"""Connections through the registered methods, real pools and the next list, without a network."""

from __future__ import annotations

import json
import time

import pytest

from agent_runtime.serve_methods import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, handle_request
from hermes_constants import get_hermes_home
from tests.agent_runtime.engine_packs import COMMIT, engines  # noqa: F401 - fixtures
from tests.agent_runtime.test_serve_rpc_provider_source import GRANT, KEY
from agent_runtime.serve_methods.serve_rpc import method_tier
from tests.agent_runtime.test_provider_dependencies import sdks  # noqa: F401 - fixtures
from tests.agent_runtime.test_provider_packs import bundled  # noqa: F401 - fixtures
from tests.agent_runtime.test_serve_rpc_provider_source import home  # noqa: F401 - fixtures

SECRET = "sk-fake-provider-connection-987654"


def _call(verb, **params):
    reply = handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.provider." + verb, "params": params})
    assert all(secret not in json.dumps(reply) for secret in (SECRET, KEY, GRANT))
    return reply


def _list():
    result = _call("list")["result"]
    return {row["id"]: row for row in result["lanes"]}, {row["id"]: row for row in result["providers"]}


@pytest.fixture
def spent(monkeypatch, tmp_path):
    from agent.credential_pool import STATUS_EXHAUSTED

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("HERMES_AUTH_HOME", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    cooled_at = time.time()
    rows = [{"id": ident, "source": "manual", "label": "same", "priority": n,
             "auth_type": "api_key", "access_token": SECRET + ident, "last_status": STATUS_EXHAUSTED,
             "last_error_code": 429, "last_status_at": cooled_at, "last_error_reset_at": cooled_at + 3600}
            for n, ident in enumerate(("first", "second"))]
    path = get_hermes_home() / "auth.json"
    path.write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {"openrouter": rows}}),
                    encoding="utf-8")
    return path


def test_catalogue_offers_and_console_methods(sdks):
    """Kill a read-tier write, lost method or default kind."""
    for verb in ("reset", "credential.remove"):
        assert method_tier("runtime.provider." + verb) == "console"
    sdks({("azure-foundry", "entra_id"): ["azure-identity"]})
    result = _call("list")["result"]
    lanes = {row["id"]: row for row in result["lanes"]}
    assert set(lanes) == {row["id"] for row in result["catalog"]} - {"claude-code", "commandcode-anthropic", "azure-foundry"}
    for lane in lanes.values():
        assert {"status", "kind", "sign_in_methods", "accepts_key", "add_on", "spends"} <= lane.keys()
    assert lanes["openai-codex"]["sign_in_methods"] == ["browser", "device_code"]
    assert lanes["anthropic"]["sign_in_methods"] == ["paste_code"]
    assert lanes["anthropic"]["kind"] == "account" and lanes["anthropic"]["accepts_key"]
    assert lanes["bedrock"]["kind"] == "external"


def test_azure_is_not_offered_and_a_saved_key_can_only_be_removed(sdks):
    """MUTATION: list it from the catalog, or let its lane take a key, and this reddens."""
    sdks({("azure-foundry", "entra_id"): ["azure-identity"]})
    assert "azure-foundry" not in {row["id"] for row in _call("list")["result"]["lanes"]}
    (get_hermes_home() / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {
        "azure-foundry": [{"id": "saved", "source": "manual", "label": "mine", "priority": 0, "auth_type": "api_key",
                           "access_token": SECRET}]}}), encoding="utf-8")
    result = _call("list")["result"]
    lane = next(row for row in result["lanes"] if row["id"] == "azure-foundry")
    assert (lane["kind"], lane["accepts_key"], lane["add_on"], lane["sign_in_methods"]) == ("api_key", False, None, [])
    pool = next(row for row in result["providers"] if row["id"] == "azure-foundry")
    assert [row["removable"] for row in pool["credentials"]] == [True]
    assert _call("credential.remove", provider="azure-foundry", credential="saved")["result"]["removed"]
    assert "azure-foundry" not in {row["id"] for row in _call("list")["result"]["lanes"]}


def test_only_the_matching_pack_reports_download_bytes(bundled, sdks):
    """Kill ignoring the sealed commit or dropping the archive size."""
    sdks({"bedrock": ["boto3"]})
    bundled.catalog["packs"]["provider-bedrock"] = {"size_bytes": 42125}
    for commit, size, phase in [(COMMIT, 42125, "needed"), ("other", None, "unavailable")]:
        bundled.catalog["hermes_commit"] = commit
        bundled.ship()
        offer = _list()[0]["bedrock"]["add_on"]
        assert (offer["kind"], offer["size_bytes"], offer["phase"]) == ("pack", size, phase)
        assert offer["installable"] is (size is not None)
    sdks({})
    assert _list()[0]["bedrock"]["add_on"] is None


def test_spending_follows_the_effective_source_and_key_removal(home):
    """Kill using the saved choice after removal, listing an absent key or leaving its env seed."""
    (home / ".env").write_text(f"ANTHROPIC_API_KEY={KEY}\n", encoding="utf-8")
    assert _call("source.set", provider="anthropic", source="api_key")["result"]["effective"] == "api_key"
    lanes, pools = _list()
    spend = lanes["anthropic"]["spends"]
    assert spend["chosen_id"] == "api_key" and spend["can_add"] is None
    assert [row["id"] for row in spend["options"]] == ["account", "api_key"]
    key = next(c for c in pools["anthropic"]["credentials"] if c["kind"] == "api_key")
    assert _call("credential.remove", provider="anthropic", credential=key["id"])["result"]["removed"]
    lanes, pools = _list()
    assert KEY not in (home / ".env").read_text(encoding="utf-8")
    assert [c["kind"] for c in pools["anthropic"]["credentials"]] == ["account"]
    assert lanes["anthropic"]["spends"] == {
        "options": [{"id": "account", "label": "Claude account"}], "chosen_id": "account", "can_add": "api_key"}


def test_removing_a_key_names_the_settings_files_that_still_hold_one(tmp_path, monkeypatch):
    """The key shown in Connections goes; one the account folder or an agent's own profile holds stays, named, also under
    the provider's other name. MUTATION: ask for the removed name alone and ``profiles/neko`` is missing."""
    base, neko, mimi = (tmp_path / "profiles" / name for name in ("base", "neko", "mimi"))
    monkeypatch.setenv("HERMES_HOME", str(base))
    for name in ("HERMES_AUTH_HOME", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    held = {tmp_path: "GEMINI_API_KEY", base: "GEMINI_API_KEY", neko: "GOOGLE_API_KEY", mimi: "KEEP"}
    for folder, name in held.items():
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".env").write_text(f"{name}={KEY}\n", encoding="utf-8")
    (row,) = _list()[1]["gemini-api"]["credentials"]
    said = _call("credential.remove", provider="gemini-api", credential=row["id"])["result"]
    assert (said["removed"], said["still_in"]) == (True, [".env", "profiles/neko/.env"])
    assert [folder for folder in held if KEY in (folder / ".env").read_text(encoding="utf-8")] == [tmp_path, neko, mimi]


def test_check_again_clears_only_the_named_status_then_the_whole_provider(spent):
    """Kill clearing siblings or acknowledging a reset without persisting it."""
    assert _list()[0]["openrouter"]["status"] == "rate_limited"
    assert _call("reset", provider="openrouter", credential="second")["result"]["reset_count"] == 1
    credentials = _list()[1]["openrouter"]["credentials"]
    assert [(c["id"], c["health"]["state"]) for c in credentials] == [("first", "rate_limited"), ("second", "healthy")]
    assert _call("reset", provider="openrouter")["result"]["reset_count"] == 1
    lanes, pools = _list()
    assert lanes["openrouter"]["status"] == "connected"
    assert all(c["health"]["state"] == "healthy" for c in pools["openrouter"]["credentials"])


def test_a_hidden_character_has_a_specific_repair_status(spent):
    """Kill collapsing the saved key refusal into a generic sign-in prompt."""
    from agent.credential_pool import STATUS_DEAD

    state = json.loads(spent.read_text(encoding="utf-8"))
    for row in state["credential_pool"]["openrouter"]:
        row.update(last_status=STATUS_DEAD, last_error_reason="api_key_control_character")
    spent.write_text(json.dumps(state), encoding="utf-8")
    lane = _list()[0]["openrouter"]
    assert (lane["readiness"], lane["status"]) == ("auth_failed", "key_hidden_character")


def test_removal_keeps_the_other_key_and_a_stale_request_cannot_delete_it(spent):
    """Kill removal by position or returning success for a stale id."""
    first, second = _list()[1]["openrouter"]["credentials"]
    params = {"provider": "openrouter", "credential": second["id"]}
    assert _call("credential.remove", **params)["result"] == {"contract": 1, **params, "removed": True}
    assert [c["id"] for c in _list()[1]["openrouter"]["credentials"]] == [first["id"]]
    error = _call("credential.remove", **params)["error"]
    assert (error["code"], error["data"]["reason"]) == (ERR_NOT_FOUND, "credential_unknown")
    assert _call("credential.remove", provider="openrouter", credential=first["id"])["result"]["removed"]
    lanes, pools = _list()
    assert "openrouter" not in pools and lanes["openrouter"]["status"] == "not_connected"


def test_refusals_never_widen_to_the_serve_or_whole_pool(spent, monkeypatch, tmp_path):
    """Kill accepting scope, dropping malformed ids, or allowing a label or index."""
    original = spent.read_bytes()
    for verb in ("reset", "credential.remove"):
        for params, code, reason in [
            ({"persona_id": "elsewhere"}, ERR_INVALID_PARAMS, "scope_unsupported"),
            ({"profile": None}, ERR_INVALID_PARAMS, "scope_unsupported"),
            ({"provider": " "}, ERR_INVALID_PARAMS, "provider_required"),
            ({"provider": "nonexistent"}, ERR_INVALID_PARAMS, "provider_unknown"),
            ({"credential": 1}, ERR_INVALID_PARAMS, "credential_required"),
            ({"credential": ""}, ERR_INVALID_PARAMS, "credential_required"),
            ({"credential": "1"}, ERR_NOT_FOUND, "credential_unknown"),
            ({"credential": "same"}, ERR_NOT_FOUND, "credential_unknown"),
            ({"credential": SECRET}, ERR_NOT_FOUND, "credential_unknown"),
        ]:
            error = _call(verb, **{"provider": "openrouter", "credential": "first", **params})["error"]
            assert (error["code"], error["data"]["reason"]) == (code, reason)
    assert _call("credential.remove", provider="openrouter")["error"]["data"]["reason"] == "credential_required"
    monkeypatch.setenv("HERMES_AUTH_HOME", str(tmp_path / "another"))
    (tmp_path / "another").mkdir()
    (tmp_path / "another" / "auth.json").write_bytes(original)
    error = _call("reset", provider="openrouter")["error"]
    assert (error["code"], error["data"]["reason"]) == (ERR_CONFLICT, "credential_scope_mismatch")
    assert spent.read_bytes() == original
    assert (tmp_path / "another" / "auth.json").read_bytes() == original


def test_shared_and_locked_keys_are_read_only_in_both_directions(home, monkeypatch):
    """Kill missing the sibling source or ignoring an administrator lock."""
    from hermes_cli import auth

    key = next(c for c in _list()[1]["anthropic"]["credentials"] if c["kind"] == "api_key")
    assert key["removable"]
    params = {"provider": "anthropic", "credential": key["id"]}
    with monkeypatch.context() as locked:
        locked.setattr("hermes_cli.config.env_write_refusal", lambda *args: "locked")
        assert _call("credential.remove", **params)["error"]["data"]["reason"] == "credential_locked"
    # Same env seed under a second pool. Removing it would silently sign that provider out.
    auth.write_credential_pool("openrouter", [{"id": "sibling", "source": "env:ANTHROPIC_API_KEY",
                                                  "auth_type": "api_key", "label": "other", "priority": 0}])
    credentials = _list()[1]["anthropic"]["credentials"]
    assert not next(c for c in credentials if c["id"] == key["id"])["removable"]
    assert _call("credential.remove", **params)["error"]["data"]["reason"] == "credential_shared"
    assert auth.read_credential_pool("openrouter")[0]["id"] == "sibling"


def test_hidden_credential_cannot_be_targeted_or_reset(spent, monkeypatch):
    """Kill skipping the visibility fence on writes, even for a known id."""
    monkeypatch.setattr("agent_runtime.providers.credential_source.visible_entries",
                        lambda provider, entries: [entry for entry in entries if entry.id != "first"])
    (visible,) = _list()[1]["openrouter"]["credentials"]
    assert visible["index"] == 1 and visible["id"] == "second"
    refused = _call("credential.remove", provider="openrouter", credential="first")
    assert refused["error"]["data"]["reason"] == "credential_unknown"
    assert _call("reset", provider="openrouter")["result"]["reset_count"] == 1
    assert _call("credential.remove", provider="openrouter", credential=visible["id"])["result"]["removed"]
    (hidden,) = json.loads(spent.read_text(encoding="utf-8"))["credential_pool"]["openrouter"]
    assert hidden["id"] == "first" and hidden["last_error_code"] == 429
