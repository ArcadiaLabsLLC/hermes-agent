"""Security: an agent's command that changes where a model is asked, or with which key, asks the person first."""

from __future__ import annotations

import time

import pytest

from approval.detection.patterns import detect_dangerous_command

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
])
def test_it_asks(command):
    asks, _key, description = detect_dangerous_command(command)
    assert asks and "address, key or provider" in description


@pytest.mark.parametrize("command", [
    "hermes config set display.theme dark",
    "hermes config set model.default some-model",
    "hermes config set toolsets.enabled files",
    "hermes config set tts.provider edge",
    "hermes config get model.base_url",
    "hermes config set display.note base_url",
    f"grep -r 'hermes config set model.base_url {ADDRESS}' docs",
])
def test_it_does_not_ask(command):
    assert not detect_dangerous_command(command)[0]


def test_a_long_run_of_flags_stays_fast():
    began = time.perf_counter()
    detect_dangerous_command("hermes " + "--flag=x " * 400 + "config set " + "--force " * 400 + "a." * 400 + "z v")
    assert time.perf_counter() - began < 1
