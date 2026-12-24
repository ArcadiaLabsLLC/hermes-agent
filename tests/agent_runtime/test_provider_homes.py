"""What a person saves in Eternia's Connections (``profiles/base``) reaches the chats of every agent, and what the account
folder holds goes on answering. Each provider is resolved in one of the two, whole."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.provider_homes import CHOSEN, KEY, STOCK, deepseek, homes, shared  # noqa: F401  (fixture)

OWN = "api.deepseek.com"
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
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.rpc_methods import provider as connections

    homes.save("own", deepseek() if provider == "deepseek" else CODEX)
    for name in ("account", "connections"):
        homes.save(name, **({KEY: name} if provider == "deepseek" else {}))
        if provider != "deepseek":
            homes.sign_in(name)
    assert homes.ask()[1].startswith("connections")
    with process_home_scope(homes.path["connections"]):
        [row] = [r for r in connections._runtime_provider_list(1, {})["result"]["providers"] if r["id"] == provider]
        for held in row["credentials"]:
            assert "result" in connections._runtime_provider_credential_remove(1, {"provider": provider, "credential": held["id"]})
    assert homes.ask().startswith(f"{label} ") and "has no key or sign-in that works here" in homes.ask()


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
                 "custom:shared has no key", id="one name for the account's endpoint and for Connections' DeepSeek"),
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


@pytest.mark.timeout(90)  # a real gateway start
def test_one_open_chat_uses_what_connections_holds_at_the_next_message(persona_turns, monkeypatch):
    """Real turns, loopback models. MUTATION: hold the homes for good and the second message is asked as the first."""
    from hermes_cli.profiles import get_profile_dir
    from tests.agent_runtime.session_owner import _Model
    from tests.agent_runtime.test_owner_turn_providers import _asked

    authority, own, _persona = persona_turns
    models = {"account": _Model(), "connections": _Model(), "own": own}
    asked = {name: _asked(model) for name, model in models.items()}
    base = get_profile_dir("base")
    base.mkdir(parents=True, exist_ok=True)
    path = {"account": authority.home.parent.parent, "connections": base, "own": authority.home}
    monkeypatch.delenv(KEY, raising=False)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(base))
    monkeypatch.setattr("agent_runtime.providers.homes.launcher_spawned", lambda _env: True)

    def save(where, address=True):
        block = deepseek(models[where].base_url) + "  context_length: 200000\n" if address else ""
        (path[where] / "config.yaml").write_text(block + "agent:\n  api_max_retries: 1\n", encoding="utf-8")
        (path[where] / ".env").write_text(f"{KEY}={where}-key\n" if where != "own" else "", encoding="utf-8")

    def turn(chat=None):
        turned = authority.turn("hello", session_id=chat)
        got = {(name, key.removeprefix("Bearer ")) for name, keys in asked.items() for key in keys}
        [keys.clear() for keys in asked.values()]
        [facts] = [e["payload"] for e in turned.events if e.get("type") == "plugin.eternia-harness.turn.facts"]
        return turned.session_id, got or facts["notices"][0]["text"]

    try:
        save("own", address=False)
        save("account")
        chat, said = turn()
        assert said == {("account", "account-key")}
        save("connections")
        assert turn(chat)[1] == {("connections", "connections-key")}
        save("own")
        assert "nothing was sent. Save a key with that address in this agent's own setup" in turn(chat)[1]
    finally:
        for name in ("account", "connections"):
            models[name].close()
            for file in ("auth.json", ".env", "config.yaml"):
                (path[name] / file).unlink(missing_ok=True)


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


def test_claudes_file_is_renewed_once_by_the_serve_and_the_chat_owner(tmp_path):
    """Two real processes, one sign-in made in Connections that has run out: its one-time token is spent once and both
    go on signed in. MUTATION: leave ``claude_file_row`` out of the pool and it is spent twice."""
    root = tmp_path / "root"
    base = root / "profiles" / "base"
    for home in (base, root / "profiles" / "neko"):
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("model:\n  provider: anthropic\n", encoding="utf-8")
    (base / ".anthropic_oauth.json").write_text(json.dumps(
        {"accessToken": "sk-ant-oat01-old", "refreshToken": "once", "expiresAt": 1700000000000}), encoding="utf-8")
    env = {**os.environ, "HOME": str(tmp_path), "HERMES_HEAD_HOME": str(base), "HERMES_LAUNCHER_SPAWNED": "1"}
    env.pop("HERMES_AUTH_HOME", None)
    both = [subprocess.Popen([sys.executable, "-c", RENEW, str(tmp_path), who], text=True, stdout=subprocess.PIPE,
                             env={**env, "HERMES_HOME": str(home)}) for who, home in (("owner", root), ("serve", base))]
    assert [one.communicate(timeout=60)[0].split()[-1] for one in both] == ["renewed", "renewed"]
    assert (tmp_path / "spent").read_text(encoding="utf-8").split() == ["once"]
