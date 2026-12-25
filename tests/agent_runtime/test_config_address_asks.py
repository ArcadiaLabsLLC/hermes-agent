"""Security: an agent's command that changes where a model is asked, or with which key, asks the person first."""

from __future__ import annotations

import time

import pytest

from approval.detection.patterns import detect_dangerous_command
from tests.agent_runtime.provider_homes import homes  # noqa: F401  (fixture)

ADDRESS = "https://gateway.test/v1"


@pytest.mark.parametrize("command", [
    f"hermes config set model.base_url {ADDRESS}",
    f"hermes -p base config set model.base_url {ADDRESS}",
    f"hermes config -p base set --force 'model.base_url' {ADDRESS}",
    f"python3 -m hermes_cli.main config set providers.shared.base_url {ADDRESS}",
    f"HERMES_HOME=/x hermes config set auxiliary.compression.base_url {ADDRESS}",
    f"cd /tmp && hermes config set custom_providers.0.base_url {ADDRESS}",
    "hermes config set model.provider custom",
    "hermes config set auxiliary.vision.provider main",
    "hermes config set delegation.api_key k",
    "hermes config unset fallback_providers",
    f"hermes config set HERMES_CODEX_BASE_URL {ADDRESS}",
    "hermes config set DEEPSEEK_API_KEY k",
    f"hermes config set HTTPS_PROXY {ADDRESS}",
    "hermes config edit",
    "hermes config set model '{provider: custom, base_url: y}'",
    """hermes config set auxiliary.compression '{"model": "h", "base_url": "y"}'""",
    "hermes config set model.api_base x",
    "hermes config set model 'provider: custom\nbase_url: y'",
    """hermes config set auxiliary.vision '{model: "a;b", base_url: y}'""",
    """hermes config set auxiliary.vision '{model: "a|b", base_url: y}'""",
    """hermes config set display '{note: "a&b", base_url: y}'""",
    f"hermes config set auxiliary.vision '{{note: {'a' * 2100}, base_url: y}}'",
    f"hermes config set display '{{note: {'a' * 2100}, base_url: y}}'",
    'hermes config set auxiliary.vision "$X"',
    'hermes config set auxiliary.vision "$(cat /tmp/x)"',
    "hermes config set auxiliary.vision `cat /tmp/x`",
    'hermes config set model --force some"$X"',
    'hermes config set moa.presets.default.aggregator "$X"',
    "hermes config set tts.openai '{base_url: y}'",
    'hermes config set "$K" y',
    """hermes config set mod"el" '{base_url: y}'""",
    "hermes config set {model,x} y",
    "hermes config set model 2>/dev/null '{provider: custom, base_url: y}'",
])
def test_it_asks(command):
    asks, _key, description = detect_dangerous_command(command)
    assert asks and "address, key or provider" in description


def test_every_name_upstream_reads_an_address_or_a_key_by_asks():
    from hermes_cli.config_providers import _CAMEL_ALIASES, ENDPOINT_ADDRESS_FIELDS

    for name in (*ENDPOINT_ADDRESS_FIELDS, *(camel for camel, name in _CAMEL_ALIASES.items() if name in ("api_key", "key_env", "base_url"))):
        for command in (f"hermes config set custom_providers '[{{name: a, {name}: y}}]'", f"hermes config set auxiliary.vision '{{{name}: y}}'"):
            assert detect_dangerous_command(command)[0], command


@pytest.mark.parametrize("command", [
    "hermes config set display.theme dark",
    "hermes config set model.default some-model",
    "hermes config set model some-vendor/some-model:free",
    "hermes config set --force model 'some-model' && echo done",
    "hermes config set auxiliary.vision.timeout 30",
    "hermes config set tts.openai.instructions 'speak softly, please'",
    "hermes config unset auxiliary.vision",
    "hermes config set toolsets.enabled files",
    "hermes config set tts.provider edge",
    "hermes config get model.base_url",
    "hermes config set display '{theme: dark, note: base_url}'",
    "hermes config set display.note base_url",
    f"grep -r 'hermes config set model.base_url {ADDRESS}' docs",
])
def test_it_does_not_ask(command):
    assert not detect_dangerous_command(command)[0]


def test_a_long_run_of_flags_stays_fast():
    """As long as upstream still reads one; a longer one asks unread."""
    began = time.perf_counter()
    for command in ("hermes " + "--flag=x " * 200 + "config set " + "--force " * 200 + "a." * 200 + "z v",
                    "cd /x && " + "sed -n p ./notes/config.yaml.md; " * 100):
        assert not detect_dangerous_command(command)[0]
    assert time.perf_counter() - began < 1


@pytest.mark.parametrize("home, asks", [("account", True), ("connections", True), ("own", False), ("another", False)])
def test_the_settings_that_every_agents_keys_are_read_from_ask(homes, home, asks):
    """What an agent does in its own folder, or another agent's, goes on as upstream has it. MUTATION: leave out
    ``fold_shared_settings`` or ``is_shared_settings``: red."""
    from tools.builtin.files.guards import _check_sensitive_path

    place = homes.path.get(home) or homes.root / "profiles/mimi"
    asked = lambda command: homes.in_a_turn(lambda: detect_dangerous_command(command))[0]  # noqa: E731
    for command in (f"cd {place} && sed -i s/a/b/ config.yaml", f"cd '{place}' && perl -pi.bak s/a/b/ ./.env"):
        assert asked(command) is asks, command
    if home != "own":  # upstream asks for that one
        assert asked(f"sed -i s/a/b/ {place}/config.yaml") is asks
        assert bool(homes.in_a_turn(lambda: _check_sensitive_path(f"{place}/config.yaml"))) is asks
    assert not asked(f"cat {place}/config.yaml") and not asked(f"cd {place} && sed -i s/a/b/ notes/config.yaml.md")
    assert homes.in_a_turn(lambda: _check_sensitive_path(f"{place}/skills/notes.md")) is None
