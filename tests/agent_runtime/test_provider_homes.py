"""What a person saves in Eternia's Connections (``profiles/base``) reaches the chats of every agent, and what the account
folder holds goes on answering. Each provider is resolved in one of the two, whole."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from tests.agent_runtime.provider_homes import CHOSEN, KEY, STOCK, deepseek, homes, shared  # noqa: F401  (fixture)

OWN = "api.deepseek.com"
ALIBABA = "model:\n  provider: alibaba\n  default: m\n"
OFF = "providers:\n  {}:\n    enabled: false\n"
CODEX = "model:\n  provider: openai-codex\n  default: gpt-5-codex\n"


def test_a_key_is_found_wherever_it_was_saved(homes):
    """MUTATION: count the row upstream notes for the account's key as Connections' own and the third is refused."""
    homes.save("own", deepseek(), **{KEY: "own-key"})
    # An agent's own key is the last asked: used while neither home has one.
    assert homes.ask() == (OWN, "own-key")
    homes.save("account", **{KEY: "accounts"})
    assert homes.ask() == homes.ask() == (OWN, "accounts")
    homes.save("connections", **{KEY: "connections"})
    assert homes.ask() == (OWN, "connections")
    homes.save("own", deepseek())
    homes.save("connections", "providers:\n  deepseek:\n    enabled: false\n")
    # Switched off is Connections' answer: the account's key does not come back.
    assert homes.ask() == ("DeepSeek is switched off, so nothing was sent. Switch it on in Connections, or choose another "
                           "model, then send the message again.")


@pytest.mark.parametrize("provider, label", [("deepseek", "DeepSeek"), ("openai-codex", "ChatGPT")])
def test_what_is_removed_in_connections_does_not_come_back_from_the_account_folder(homes, provider, label):
    """MUTATION: hand upstream the account's auth.json whole (``account_sign_ins``) and its sign-in is sent; leave the
    removals out of ``_home`` and its key is."""
    from agent.credential_pool import load_pool
    from agent.secret_scope import build_profile_secret_scope, reset_secret_scope, set_secret_scope
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.rpc_methods import provider as connections

    homes.save("own", deepseek() if provider == "deepseek" else CODEX)
    for name in ("account", "connections"):
        homes.save(name, **({KEY: name} if provider == "deepseek" else {}))
        if provider != "deepseek":
            homes.sign_in(name)
    assert homes.ask()[1].startswith("connections")
    with process_home_scope(homes.path["connections"]):
        scope = set_secret_scope(build_profile_secret_scope(homes.path["connections"]))
        rows = load_pool(provider).entries()
        reset_secret_scope(scope)
        assert rows
        for held in rows:
            assert "result" in connections._runtime_provider_credential_remove(1, {"provider": provider, "credential": held.id})
    assert homes.ask().startswith(f"{label} ") and "has no key or sign-in that works here" in homes.ask()


def _left_in(home, shape):
    """A sign-in or key named after the folder *home*, as its provider keeps it."""
    provider, kind = shape.split()
    token = f"sk-ant-oat01-{home.name}" if provider == "anthropic" else home.name
    if kind == "file":
        (home / ".anthropic_oauth.json").write_text(json.dumps(
            {"accessToken": token, "refreshToken": home.name, "expiresAt": 4_102_444_800_000}), encoding="utf-8")
        return
    grant = {"auth_type": "oauth", "refresh_token": home.name, "expires_at_ms": 4_102_444_800_000} if kind == "sign-in" else {"auth_type": "api_key"}
    row = {"id": home.name, "label": home.name, "priority": 0, "source": "manual", "access_token": token, **grant}
    (home / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {provider: [row]}}), encoding="utf-8")


@pytest.mark.parametrize("found_in, shape", [("both", "openai-codex sign-in"), ("both", "xai-oauth sign-in"), ("both", "anthropic sign-in"),
                                             ("both", "deepseek key"), ("account", "anthropic file"), ("account", "deepseek key")])
def test_a_sign_out_in_connections_ends_the_accounts_copy_too(homes, monkeypatch, shape, found_in):
    """The copy itself stays, and a new sign-in in Connections is used."""
    from types import SimpleNamespace

    from agent.auxiliary_client import _get_cached_client
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.rpc_methods import provider as connections
    from hermes_cli.auth import PROVIDER_REGISTRY

    provider = shape.split()[0]
    account, base = homes.path["account"], homes.path["connections"]
    homes.save("own", f"model:\n  provider: {provider}\n  default: m\n")
    _left_in(account, shape)
    if found_in == "both":
        _left_in(base, shape)
    assert homes.ask()[1].endswith(base.name if found_in == "both" else account.name)
    before = {path.name: path.read_bytes() for path in account.iterdir() if path.is_file()}
    if helped := (found_in, shape) == ("account", "deepseek key"):
        homes.save("own")
        # A helper that chose no provider looks through all of them and loads OpenAI's library, which takes seconds.
        monkeypatch.setattr("hermes_cli.auth_plugin_providers.canonical_registry_rows", lambda: [(provider, PROVIDER_REGISTRY[provider])])
        monkeypatch.setattr("agent.auxiliary_client._create_openai_client", lambda **asked: SimpleNamespace(**asked))
        assert homes.in_a_turn(lambda: _get_cached_client("auto")[0])
    with process_home_scope(base):
        if shape == "deepseek key" and found_in == "both":
            assert connections._runtime_provider_credential_remove(1, {"provider": provider, "credential": base.name})["result"]["removed"]
        else:
            assert connections._runtime_provider_signout(1, {"provider": provider})["result"]["signed_in"] is False
    # MUTATION: leave ``ended_in`` out of ``_row_identities`` and a helper goes on with the client it had.
    assert not helped or homes.in_a_turn(lambda: _get_cached_client("auto")[0]) is None
    homes.save("own", f"model:\n  provider: {provider}\n  default: m\n")
    assert "has no key or sign-in that works here" in homes.ask()
    assert before.items() <= {path.name: path.read_bytes() for path in account.iterdir() if path.is_file()}.items()
    _left_in(base, shape.replace("file", "sign-in"))
    assert homes.ask()[1].endswith(base.name)


def test_a_removed_key_stops_no_other_provider_that_shares_its_name(homes):
    homes.save("account", DASHSCOPE_API_KEY="accounts")
    (homes.path["connections"] / "auth.json").write_text(json.dumps(
        {"version": 1, "providers": {}, "suppressed_sources": {"alibaba": ["env:DASHSCOPE_API_KEY"]}}), encoding="utf-8")
    homes.save("own", ALIBABA)
    assert "has no key or sign-in that works here" in homes.ask()
    homes.save("own", ALIBABA.replace("alibaba", "alibaba-coding-plan"))
    assert homes.ask() == ("coding-intl.dashscope.aliyuncs.com", "accounts")


def test_a_sign_in_of_either_home_is_used(homes):
    homes.save("own", CODEX)
    homes.sign_in("account")
    assert homes.ask()[1] == "account-sign-in"
    homes.sign_in("connections")
    assert homes.ask()[1] == "connections-sign-in"


# (account's config and keys, Connections', whom an agent without a model of its own asks)
@pytest.mark.parametrize("account, connections, asked", [
    pytest.param((deepseek("@account"), {KEY: "accounts"}), ("", {KEY: "connections"}), ("account", "accounts"),
                 id="the account's default at an address, a key in both"),
    pytest.param(("", {KEY: "accounts"}), (deepseek("@connections"), {}), "DeepSeek has no key",
                 id="Connections' default at an address, the key in the account"),
    pytest.param((deepseek("@account"), {KEY: "accounts"}), (deepseek("@connections"), {KEY: "connections"}),
                 ("connections", "connections"), id="a default in both"),
    pytest.param(("", {KEY: "accounts"}), (deepseek(STOCK), {}), (OWN, "accounts"),
                 id="Connections' default as Eternia writes it, at the provider's own address"),
    pytest.param((CHOSEN + shared("@account"), {"SHARED_KEY": "accounts"}), ("", {"SHARED_KEY": "connections"}),
                 ("account", "accounts"), id="the account's endpoint, its key's name in both"),
    pytest.param((shared("@account"), {"SHARED_KEY": "accounts"}), (CHOSEN + shared("@connections"), {}),
                 "custom:shared has no key", id="Connections' endpoint without its key"),
    pytest.param((CHOSEN + shared("@account", f"    key_env: {KEY}\n"), {KEY: "accounts"}), ("", {KEY: "connections"}),
                 ("account", "accounts"), id="one name for the account's endpoint and for Connections' DeepSeek"),
    pytest.param((CHOSEN + shared("@account", f"    key_env: {KEY}\n"), {KEY: "accounts"}), (OFF.format("deepseek"), {}),
                 ("account", "accounts"), id="that endpoint, DeepSeek switched off"),
    pytest.param((CHOSEN + shared("@account") + "  other:\n    base_url: 'https://other.test/v1'\n    key_env: SHARED_KEY\n",
                  {"SHARED_KEY": "accounts"}), (shared("https://other.test/v1").replace("shared", "other"), {"SHARED_KEY": "connections"}),
                 ("account", "accounts"), id="two endpoints on one name, Connections has the other"),
    pytest.param((deepseek("@account"), {KEY: "accounts"}), (shared("@connections", f"    key_env: {KEY}\n"), {KEY: "connections"}),
                 ("account", "accounts"), id="the account's DeepSeek, an endpoint in Connections on its name"),
    pytest.param((ALIBABA, {"DASHSCOPE_API_KEY": "accounts"}), ("", {"ALIBABA_CODING_PLAN_API_KEY": "connections"}),
                 ("dashscope-intl.aliyuncs.com/compatible-mode", "accounts"), id="two providers on one name, each in its home"),
    pytest.param((ALIBABA, {"DASHSCOPE_API_KEY": "accounts"}), (OFF.format("alibaba-coding-plan"), {}),
                 ("dashscope-intl.aliyuncs.com/compatible-mode", "accounts"), id="two providers on one name, the other switched off"),
    pytest.param((ALIBABA + "  base_url: '@account'\n", {"DASHSCOPE_API_KEY": "accounts"}), ("", {"DASHSCOPE_API_KEY": "connections"}),
                 ("account", "accounts"), id="one name for two providers, one at an address"),
    pytest.param(("model:\n  provider: gone\n  default: m\nfallback_providers:\n  - provider: deepseek\n    model: spare\n"
                  "    base_url: '@account'\n", {KEY: "accounts"}), ("", {KEY: "connections"}), ("account", "accounts"),
                 id="the account's fallback at an address"),
])
def test_a_key_goes_to_no_address_it_was_not_saved_for(homes, account, connections, asked):
    """MUTATION: skip the pins in ``home_of``, or answer the first of two homes in ``secret_homes``: red."""
    homes.save("account", account[0], **account[1])
    homes.save("connections", connections[0], **connections[1])
    said = homes.ask()
    assert said == asked if isinstance(asked, tuple) else asked in said


def test_azure_is_asked_at_the_saved_address_with_the_key_beside_it(homes):
    """Azure has no address of its own. MUTATION: leave either name to upstream (``runtime_provider_backends``) and no home
    answers; leave the agent's own address out of ``key_addresses._OWN_ENV`` and it is sent Connections' key."""
    azure, key, url = "model:\n  provider: azure-foundry\n  default: gpt-4o\n", "AZURE_FOUNDRY_API_KEY", "AZURE_FOUNDRY_BASE_URL"
    whole = {name: {key: name, url: f"https://{name}.test/v1"} for name in homes.path}
    for account, connections, own, asked in [
            (whole["account"], {}, {}, "account"), ({}, whole["connections"], {}, "connections"), (whole["account"], whole["connections"], {}, "connections"),
            ({}, whole["connections"], whole["own"], "own"), ({}, whole["connections"], {key: "own"}, "connections"),
            ({}, whole["connections"], {url: whole["own"][url]}, "to an address that was not saved together with your key"),
            ({key: "account"}, {url: whole["connections"][url]}, {}, "has no key")]:
        for name, held in (("account", account), ("connections", connections), ("own", own)):
            homes.save(name, azure if name == "own" else "", **held)
        assert homes.ask() == (asked, asked) if asked in homes.path else asked in homes.ask(), (account, connections, own)


def test_a_refused_key_stays_shown_as_refused(homes):
    """One agent's turn has the shared key refused: Connections says so, also when it is looked at long after. The next turn
    asks with the key again, and what becomes of that is shown."""
    from agent.credential_pool import load_pool
    from agent.secret_scope import build_profile_secret_scope, reset_secret_scope, set_secret_scope
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.providers import visibility

    homes.save("own", deepseek())
    homes.save("connections", **{KEY: "shared-key"})
    kept = homes.path["connections"] / "auth.json"

    def shown():
        with process_home_scope(homes.path["connections"]):
            scope = set_secret_scope(build_profile_secret_scope(homes.path["connections"]))
            rows = {row["id"]: row for row in visibility.build_provider_visibility()["providers"]}
            reset_secret_scope(scope)
        return rows["deepseek"]["credentials"][0]["health"]["state"]

    homes.in_a_turn(lambda: (pool := load_pool("deepseek")).select() and pool.mark_exhausted_and_rotate(status_code=401))
    assert shown() == "auth_failed"
    store = json.loads(kept.read_text(encoding="utf-8"))
    store["credential_pool"]["deepseek"][0]["last_status_at"] -= 7200
    kept.write_text(json.dumps(store), encoding="utf-8")
    assert shown() == shown() == "auth_failed"
    homes.in_a_turn(lambda: load_pool("deepseek").select())
    assert shown() == "healthy"


def test_an_empty_list_an_older_hermes_wrote_is_no_answer(homes):
    """A real Connections home of October 2026 has it (``tests/fixtures/profile_roots``): nobody emptied anything."""
    homes.save("account", "fallback_providers:\n  - provider: deepseek\n    model: m\n    base_url: '@account'\n", **{KEY: "accounts"})
    homes.save("connections", "fallback_providers: []\n")
    homes.save("own", "model:\n  provider: gone\n  default: m\n")
    assert homes.ask() == ("account", "accounts")


@pytest.mark.parametrize("held, token", [({"accessToken": "file", "expiresAt": 9_000}, "file"),
                                         ({"accessToken": "file", "expiresAt": 4_999}, "row"), ({"expiresAt": 9_000}, "row")])
def test_claudes_file_is_taken_when_it_is_the_newer_one(tmp_path, held, token):
    """What a renewal reads once it has the lock. A half-written file is no pair."""
    from types import SimpleNamespace

    from agent_runtime.providers import claude_file_row

    (tmp_path / "held").write_text(json.dumps({"refreshToken": "file", **held}), encoding="utf-8")
    row = SimpleNamespace(source="hermes_pkce", access_token="row", refresh_token="row", expires_at_ms=5_000, last_status="dead")
    pool = SimpleNamespace(_adopt=lambda entry, **new: SimpleNamespace(**{**vars(entry), **new}))
    assert claude_file_row(pool, row, tmp_path / "held").access_token == token


@pytest.mark.parametrize("row_ends, token", [(5_000_000_000_000, "row"), (4_500_000_000_000, "file"), (4_000_000_000_000, "file")])
@pytest.mark.parametrize("home", ["account", "connections"])
def test_claudes_file_left_behind_is_not_taken(homes, home, row_ends, token):
    """A pair is good for one renewal; which of the two is spent, its date says."""
    from agent.credential_pool import load_pool

    (homes.path[home] / ".anthropic_oauth.json").write_text(json.dumps(
        {"accessToken": "file", "refreshToken": "f", "expiresAt": 4_500_000_000_000}), encoding="utf-8")
    (homes.path[home] / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {"anthropic": [
        {"id": "r", "label": "r", "auth_type": "oauth", "priority": 0, "source": "hermes_pkce", "access_token": "row",
         "refresh_token": "r", "expires_at_ms": row_ends}]}}), encoding="utf-8")
    homes.save("own", "model:\n  provider: anthropic\n  default: m\n")
    assert homes.in_a_turn(lambda: load_pool("anthropic").select()).access_token == token


RENEW = """
import json, sys, time
from pathlib import Path
from agent import anthropic_credentials as claude
from agent.credential_pool import load_pool
from agent_runtime.install_roots import set_hermes_auth_home_override
from hermes_constants import set_hermes_home_override
box, owner = Path(sys.argv[1]), sys.argv[2] == "owner"
def renew(refresh, **_):
    time.sleep(0.4)
    with (box / "spent").open("a") as spent: spent.write(refresh + "\\n")
    assert (box / "spent").read_text().split().count(refresh) == 1, "invalid_grant"
    return {"access_token": "renewed", "refresh_token": refresh + "-next", "expires_at_ms": 4102444800000}
claude.refresh_anthropic_oauth_pure = renew
if owner:
    set_hermes_home_override(box / "root/profiles/neko"); set_hermes_auth_home_override(box / "root")
(box / sys.argv[2]).touch()
while not all((box / name).exists() for name in ("owner", "serve")): time.sleep(0.01)
entry = load_pool("anthropic").select()
print(entry and entry.runtime_api_key)
"""


@pytest.mark.parametrize("where", ["profiles/base", "."])
def test_claudes_file_is_renewed_once_by_the_serve_and_the_chat_owner(tmp_path, where):
    """Two real processes, one sign-in that has run out, in Connections or in the account folder: its one-time token is spent
    once and both go on signed in. MUTATION: leave ``claude_file_row`` out of the pool and it is spent twice; leave out
    ``_is_in_the_account_alone`` and the serve has none."""
    root = tmp_path / "root"
    base = root / "profiles" / "base"
    for home in (base, root / "profiles" / "neko"):
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("model:\n  provider: anthropic\n", encoding="utf-8")
    (root / where / ".anthropic_oauth.json").write_text(json.dumps(
        {"accessToken": "sk-ant-oat01-old", "refreshToken": "once", "expiresAt": 1700000000000}), encoding="utf-8")
    env = {**os.environ, "HOME": str(tmp_path), "HERMES_HEAD_HOME": str(base), "HERMES_LAUNCHER_SPAWNED": "1"}
    env.pop("HERMES_AUTH_HOME", None)
    both = [subprocess.Popen([sys.executable, "-c", RENEW, str(tmp_path), who], text=True, stdout=subprocess.PIPE,
                             env={**env, "HERMES_HOME": str(home)}) for who, home in (("owner", root), ("serve", base))]
    assert [one.communicate(timeout=60)[0].split()[-1] for one in both] == ["renewed", "renewed"]
    assert (tmp_path / "spent").read_text(encoding="utf-8").split() == ["once"]
