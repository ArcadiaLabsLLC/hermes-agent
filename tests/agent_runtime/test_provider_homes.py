"""What a person saves in Eternia's Connections (``profiles/base``) reaches the chats of every agent, and what the
account folder holds goes on answering. Each provider is resolved in one of the two, whole. Real turns and picks on the
owner; loopback models note who was asked and with which key."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hermes_cli.profiles import get_profile_dir
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.session_owner import _Model
from tests.agent_runtime.test_owner_turn_providers import _asked, _pick

pytestmark = pytest.mark.timeout(90)  # a real gateway start
QUIET = "agent:\n  api_max_retries: 1\n"
KEY = "DEEPSEEK_API_KEY"


def _codex(home, token="sign-in"):
    (home / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {"openai-codex": [
        {"id": token, "label": token, "auth_type": "oauth", "priority": 0, "source": "manual:device_code",
         "access_token": token, "refresh_token": token}]}}), encoding="utf-8")


class _Homes:
    """``turn()`` says which server was asked with which key, or the notice; ``save`` writes a home's files."""

    def __init__(self, authority, own, base):
        self.authority, self.chat = authority, None
        self.path = {"own": authority.home, "account": Path(os.environ["HERMES_HOME"]), "connections": base}
        self.model = {"own": own, "account": _Model(), "connections": _Model()}
        self.asked = {name: _asked(model) for name, model in self.model.items()}

    def save(self, where, config="", **keys):
        for name, model in self.model.items():
            config = config.replace(f"@{name}", model.base_url)
        (self.path[where] / "config.yaml").write_text(config + QUIET, encoding="utf-8")
        (self.path[where] / ".env").write_text("".join(f"{name}={key}\n" for name, key in keys.items()), encoding="utf-8")

    def turn(self):
        turn = self.authority.turn("hello", session_id=self.chat)
        self.chat = turn.session_id
        asked = {(name, key.removeprefix("Bearer ")) for name, keys in self.asked.items() for key in keys}
        for keys in self.asked.values():
            keys.clear()
        [facts] = [e["payload"] for e in turn.events if e.get("type") == "plugin.eternia-harness.turn.facts"]
        return asked or facts["notices"][0]["text"]


@pytest.fixture
def homes(persona_turns, monkeypatch):
    authority, own, _persona = persona_turns
    base = get_profile_dir("base")
    base.mkdir(parents=True, exist_ok=True)
    for name in (KEY, "SHARED_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(base))
    # MUTATION: leave this out, a Hermes nobody's Eternia started, and nothing saved in Connections is found.
    monkeypatch.setattr("agent_runtime.providers.homes.launcher_spawned", lambda _env: True)
    homes = _Homes(authority, own, base)
    for name in homes.path:
        homes.save(name)
    yield homes
    for name in ("account", "connections"):
        homes.model[name].close()
        for file in ("auth.json", ".env", "config.yaml"):
            (homes.path[name] / file).unlink(missing_ok=True)


def _deepseek(address, model="m"):
    return f"model:\n  provider: deepseek\n  base_url: '{address}'\n  default: {model}\n  context_length: 200000\n"


def _shared(address, key="    key_env: SHARED_KEY\n"):
    return f"providers:\n  shared:\n    base_url: '{address}'\n{key}"


CHOSEN = "model:\n  provider: custom:shared\n  default: m\n  context_length: 200000\n"


def test_a_key_is_found_wherever_it_was_saved_and_a_change_counts_at_the_next_message(homes):
    """One chat. MUTATION: count the row upstream notes for the account's key as Connections' own and the second message
    is refused; hold the homes for good and the key saved in between is not used."""
    homes.save("own", _deepseek("@own"), **{KEY: "own-key"})
    # An agent's own key is the last asked: used while neither home has one.
    assert homes.turn() == {("own", "own-key")}
    homes.save("account", **{KEY: "accounts"})
    assert homes.turn() == homes.turn() == {("own", "accounts")}
    homes.save("connections", **{KEY: "connections"})
    assert homes.turn() == {("own", "connections")}
    homes.save("own", _deepseek("@own"))
    homes.save("connections", "providers:\n  deepseek:\n    enabled: false\n")
    # Switched off is Connections' answer: the account's key does not come back.
    assert homes.turn() == ("DeepSeek is switched off, so nothing was sent. Switch it on in Connections, or choose another "
                            "model, then send the message again.")


def _chosen(homes, provider):
    if provider == "deepseek":
        homes.save("own", _deepseek("@own"))
    else:
        homes.save("own", "model:\n  provider: openai-codex\n  default: gpt-5-codex\n  base_url: '@own'\n")


@pytest.mark.parametrize("provider, label", [("deepseek", "DeepSeek"), ("openai-codex", "ChatGPT")])
def test_what_is_removed_in_connections_does_not_come_back_from_the_account_folder(homes, provider, label):
    """MUTATION: hand upstream the account's auth.json whole (``account_sign_ins``) and its sign-in is sent; leave the
    removals out of ``_home`` and its key is."""
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.rpc_methods import provider as connections

    _chosen(homes, provider)
    for name in ("account", "connections"):
        homes.save(name, **({KEY: name} if provider == "deepseek" else {}))
        if provider != "deepseek":
            _codex(homes.path[name], f"{name}-sign-in")
    with process_home_scope(homes.path["connections"]):
        [row] = [r for r in connections._runtime_provider_list(1, {})["result"]["providers"] if r["id"] == provider]
        for held in row["credentials"]:
            assert "result" in connections._runtime_provider_credential_remove(1, {"provider": provider, "credential": held["id"]})
    said = homes.turn()
    assert label in said and "has no key or sign-in that works here" in said
    assert "sign_in_required" in str(_pick(homes.authority, homes.chat, provider, refused=True))


def test_a_browser_sign_in_reaches_an_agent_with_a_profile_of_its_own(homes):
    _chosen(homes, "openai-codex")
    _codex(homes.path["connections"])
    assert "sign_in_required" not in str(_pick(homes.authority, homes.authority.turn("hello").session_id, "openai-codex", refused=True))
    assert homes.model["own"].requests  # the made-up sign-in was sent


# (account's config and keys, Connections', whom an agent without a model of its own asks)
@pytest.mark.parametrize("account, connections, asked", [
    pytest.param((_deepseek("@account"), {KEY: "accounts"}), ("", {KEY: "connections"}), {("account", "accounts")},
                 id="the account's default at an address, a key in both"),
    pytest.param(("", {KEY: "accounts"}), (_deepseek("@connections"), {}), "DeepSeek has no key",
                 id="Connections' default at an address, the key in the account"),
    pytest.param((_deepseek("@account"), {KEY: "accounts"}), (_deepseek("@connections"), {KEY: "connections"}),
                 {("connections", "connections")}, id="a default in both"),
    pytest.param((CHOSEN + _shared("@account"), {"SHARED_KEY": "accounts"}), ("", {"SHARED_KEY": "connections"}),
                 {("account", "accounts")}, id="the account's endpoint, its key's name in both"),
    pytest.param((_shared("@account"), {"SHARED_KEY": "accounts"}), (CHOSEN + _shared("@connections"), {}),
                 "shared has no key", id="Connections' endpoint without its key"),
    pytest.param((CHOSEN + _shared("@account", f"    key_env: {KEY}\n"), {KEY: "accounts"}), ("", {KEY: "connections"}),
                 "shared has no key", id="one name for the account's endpoint and for Connections' DeepSeek"),
])
def test_a_key_goes_to_no_address_it_was_not_saved_for(homes, account, connections, asked):
    """MUTATION: skip the pins in ``home_of``, or answer the first of two homes in ``secret_homes``: red."""
    homes.save("account", account[0], **account[1])
    homes.save("connections", connections[0], **connections[1])
    said = homes.turn()
    assert said == asked if isinstance(asked, set) else asked in said


def test_a_default_at_the_providers_own_address_takes_the_key_of_either_home(homes, monkeypatch):
    """What Eternia writes when a default is chosen, for a person whose key is still in the account folder."""
    monkeypatch.setattr("agent.custom_entry_pool.builtin_pool_address", lambda _name: homes.model["connections"].base_url)
    homes.save("connections", _deepseek("@connections"))
    homes.save("account", **{KEY: "accounts"})
    assert homes.turn() == {("connections", "accounts")}


def test_a_fallback_with_an_address_is_asked_with_its_own_homes_key(homes):
    fallback = "fallback_providers:\n  - provider: deepseek\n    model: spare\n    base_url: '@account'\n"
    homes.save("own", CHOSEN.replace("custom:shared", "custom") + "  base_url: 'http://127.0.0.1:9/v1'\n  api_key: k\n")
    homes.save("account", fallback, **{KEY: "accounts"})
    homes.save("connections", **{KEY: "connections"})
    assert homes.turn() == {("account", "accounts")}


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
