"""Warm plugin home resolution stays cheap while profile selection stays live.

Since v0.23.6 this is upstream's own behaviour: ``_plugin_home_key`` reads the
cached ``hermes_home_key`` (6d7dd05798, 490db5fd6b), and the fork's
``agent_runtime/plugin_manager_home.py`` seam was dropped
(FH-FOOT-PLUGIN-HOME-KEY-IS-UPSTREAMS). These cases hold the warm lookup and the
live profile switch on upstream's code.
"""
from pathlib import Path

import pytest

import hermes_constants
from hermes_cli import plugins


@pytest.fixture(autouse=True)
def isolated_managers(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(hermes_constants, "_HOME_KEY_CACHE", {})
    monkeypatch.setattr(plugins, "_plugin_manager", None)
    monkeypatch.setattr(plugins, "_plugin_managers_by_home", {})
    monkeypatch.setattr(plugins, "_published_gateway_message_injector", None)
    monkeypatch.setattr(plugins, "_published_tui_message_injector", None)


def test_warm_manager_key_resolves_an_existing_home_once(tmp_path, monkeypatch):
    expected = tmp_path.resolve()
    calls = []
    original = Path.resolve

    def counted(path, *args, **kwargs):
        calls.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", counted)
    for _ in range(25):
        assert plugins._plugin_home_key() == hermes_constants.hermes_home_key(expected)
    assert calls == [tmp_path], "warm manager lookup repeated filesystem resolution"


def test_real_managers_follow_context_home_and_reuse_each_identity(tmp_path):
    home_a, home_b = tmp_path / "a", tmp_path / "b"
    home_a.mkdir()
    home_b.mkdir()
    token = hermes_constants.set_hermes_home_override(str(home_a))
    try:
        manager_a = plugins.get_plugin_manager()
    finally:
        hermes_constants.reset_hermes_home_override(token)
    token = hermes_constants.set_hermes_home_override(str(home_b))
    try:
        manager_b = plugins.get_plugin_manager()
    finally:
        hermes_constants.reset_hermes_home_override(token)
    token = hermes_constants.set_hermes_home_override(str(home_a))
    try:
        assert plugins.get_plugin_manager() is manager_a
    finally:
        hermes_constants.reset_hermes_home_override(token)
    assert manager_a is not manager_b
    assert manager_a.scope_key == hermes_constants.hermes_home_key(home_a)
    assert manager_b.scope_key == hermes_constants.hermes_home_key(home_b)


def test_equivalent_existing_paths_share_manager(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    manager = plugins.get_plugin_manager()
    monkeypatch.setenv("HERMES_HOME", str(home / ".." / "home"))
    assert plugins.get_plugin_manager() is manager


def test_environment_home_changes_do_not_freeze_manager(tmp_path, monkeypatch):
    home = tmp_path / "other"
    home.mkdir()
    first = plugins.get_plugin_manager()
    monkeypatch.setenv("HERMES_HOME", str(home))
    assert plugins.get_plugin_manager() is not first
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    assert plugins.get_plugin_manager() is first
