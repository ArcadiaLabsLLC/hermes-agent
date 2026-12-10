"""Profile-scoped source classification for the stdio MCP environment."""
from unittest.mock import patch


def test_last_good_refs_follow_the_served_profile_and_repaired_config(tmp_path, monkeypatch):
    from agent_runtime.mcp_environment import last_good_credential_sources
    from hermes_cli.config import load_config_readonly

    profiles = tmp_path / "profiles"
    blue, green = profiles / "blue", profiles / "green"
    for home in (blue, green):
        home.mkdir(parents=True)
    names = {"DEMO_TOKEN", "DEMO_TOKEN_BLUE", "DEMO_TOKEN_GREEN", "EDITED_TOKEN", "THIRD_PARTY"}
    fixture_env = {"DEMO_TOKEN": "fixture", "EDITED_TOKEN": "fixture"}

    def set_reference(home, name):
        path = home / "config.yaml"
        path.write_text("model:\n  api_key: ${" + name + "}\n", encoding="utf-8")
        assert load_config_readonly()["model"]["api_key"] == "fixture"
        return path

    with patch.dict("os.environ", fixture_env, clear=True):
        monkeypatch.setenv("HERMES_HOME", str(blue))
        config = set_reference(blue, "DEMO_TOKEN")
        config.write_text("model: [\n", encoding="utf-8")
        assert last_good_credential_sources(names) == {"DEMO_TOKEN", "DEMO_TOKEN_BLUE"}

        monkeypatch.setenv("HERMES_HOME", str(green))
        set_reference(green, "EDITED_TOKEN")
        assert last_good_credential_sources(names) == {"EDITED_TOKEN"}

        monkeypatch.setenv("HERMES_HOME", str(blue))
        assert last_good_credential_sources(names) == {"DEMO_TOKEN", "DEMO_TOKEN_BLUE"}
        set_reference(blue, "EDITED_TOKEN")
        config.write_text("model: [\n", encoding="utf-8")
        assert last_good_credential_sources(names) == {"EDITED_TOKEN"}


def test_successful_save_remembers_the_reference_written_to_disk(tmp_path, monkeypatch):
    from agent_runtime.mcp_environment import last_good_credential_sources
    from hermes_cli.config import load_config_readonly, save_config

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("SAVED_TOKEN", "fixture")
    path = tmp_path / "config.yaml"
    path.write_text("model:\n  api_key: ${SAVED_TOKEN}\n", encoding="utf-8")
    config = dict(load_config_readonly())
    save_config(config)
    path.write_text("model: [\n", encoding="utf-8")
    assert last_good_credential_sources({"SAVED_TOKEN", "THIRD_PARTY"}) == {"SAVED_TOKEN"}


def test_broken_profile_requests_only_the_allowed_source_from_the_resolver(tmp_path, monkeypatch):
    from hermes_cli.config import load_config_readonly
    from tools.mcp.config import _build_safe_env

    config = tmp_path / "config.yaml"
    config.write_text("model:\n  api_key: ${SAMPLE_KEY}\n", encoding="utf-8")

    def resolve(name):
        assert name == "DISPLAY_LABEL"
        return "fixture-label"

    with patch.dict("os.environ", {"HERMES_HOME": str(tmp_path), "SAMPLE_KEY": "fixture"}, clear=True):
        assert load_config_readonly()["model"]["api_key"] == "fixture"
        config.write_text("model: [\n", encoding="utf-8")
        monkeypatch.setattr("agent.secret_scope.get_secret", resolve)
        monkeypatch.setattr("hermes_cli.env_loader.secret_source_names", lambda: {"SAMPLE_KEY", "DISPLAY_LABEL"})
        assert _build_safe_env(None) == {"HERMES_HOME": str(tmp_path), "DISPLAY_LABEL": "fixture-label"}
