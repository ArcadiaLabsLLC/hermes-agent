"""An install's two homes and one agent, for the tests of what its turns are asked with."""

from __future__ import annotations

import json

import pytest

from agent.secret_scope import build_profile_secret_scope, reset_secret_scope, set_multiplex_active, set_secret_scope
from agent_runtime.agent_readiness.profile_context import PersonaProfileBinding, persona_profile_context

KEY = "DEEPSEEK_API_KEY"
STOCK = "https://api.deepseek.com/v1"


class Homes:
    """``ask()`` is what the agent's next turn would send, as ``(address, key)``, or the sentence it ends with instead."""

    def __init__(self, tmp_path):
        self.root = tmp_path / "root"
        self.path = {"account": self.root, "connections": self.root / "profiles/base", "own": self.root / "profiles/neko"}
        self.root.mkdir()
        for name, home in self.path.items():
            home.mkdir(parents=True, exist_ok=True)
            self.save(name)

    def save(self, where, config="", **env):
        for name in self.path:
            config = config.replace(f"@{name}", f"https://{name}.test/v1")
        (self.path[where] / "config.yaml").write_text(config, encoding="utf-8")
        (self.path[where] / ".env").write_text("".join(f"{name}={key}\n" for name, key in env.items()), encoding="utf-8")

    def sign_in(self, where, provider="openai-codex"):
        (self.path[where] / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {provider: [
            {"id": where, "label": where, "auth_type": "oauth", "priority": 0, "source": "manual:device_code",
             "access_token": f"{where}-sign-in", "refresh_token": where}]}}), encoding="utf-8")

    def in_a_turn(self, read):
        with persona_profile_context(PersonaProfileBinding("neko", "neko", profile_home=self.path["own"]), runtime_root=self.root / "rt"):
            scope = set_secret_scope(build_profile_secret_scope(self.path["own"]), profile_home=str(self.path["own"]))
            try:
                return read()
            finally:
                reset_secret_scope(scope)

    def ask(self):
        from agent_runtime.providers.credential_source import unsent_reason
        from hermes_cli.runtime_provider import load_config, resolve_runtime_with_fallback

        def read():
            config = load_config()
            try:
                runtime, _fallback = resolve_runtime_with_fallback(config)
            except Exception as exc:
                return unsent_reason(exc, config["model"]["provider"])[1]
            return runtime["base_url"].removesuffix("/v1").removeprefix("https://").removesuffix(".test"), runtime["api_key"]

        return self.in_a_turn(read)


@pytest.fixture
def homes(tmp_path, monkeypatch):
    homes = Homes(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_HOME", str(homes.root))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(homes.path["connections"]))
    monkeypatch.delenv("HERMES_AUTH_HOME", raising=False)
    # MUTATION: leave this out, a Hermes nobody's Eternia started, and nothing saved in Connections is found.
    monkeypatch.setattr("agent_runtime.providers.homes.launcher_spawned", lambda _env: True)
    set_multiplex_active(True)  # as the process that runs every agent's chats
    yield homes
    set_multiplex_active(False)


def deepseek(address=None, model="m"):
    return f"model:\n  provider: deepseek\n  default: {model}\n" + (f"  base_url: '{address}'\n" if address else "")


def shared(address, key="    key_env: SHARED_KEY\n"):
    return f"providers:\n  shared:\n    base_url: '{address}'\n{key}"


CHOSEN = "model:\n  provider: custom:shared\n  default: m\n"
