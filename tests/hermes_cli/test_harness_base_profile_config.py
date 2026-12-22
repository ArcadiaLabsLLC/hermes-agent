"""What the base profile actually reads after harness init."""

import argparse
import json

import pytest

from agent_runtime.vocabulary import yaml_io
from hermes_cli.harness_parts.parser import build_parser


def _init(capsys):
    parser = argparse.ArgumentParser()
    build_parser(parser.add_subparsers())
    args = parser.parse_args(["harness", "init", "--json"])
    status = args.func(args)
    return status, json.loads(capsys.readouterr().out)


def test_init_seeds_the_served_root_and_repeated_init_preserves_edits(tmp_path, monkeypatch, capsys):
    served = tmp_path / "namespaces" / "account"
    config = served / "profiles" / "base" / "config.yaml"
    profile = config.parent
    donor = tmp_path / "install" / "profiles" / "base" / "config.yaml"
    donor.parent.mkdir(parents=True)
    donor.write_text("# Other root's config\n", encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(profile))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(profile))
    monkeypatch.setenv("HERMES_DEPENDENCY_ROOT", str(donor.parents[2]))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(served / "agent-runtime"))

    assert _init(capsys)[0] == 0
    document = yaml_io.load(config.read_text(encoding="utf-8"))
    assert document["agent_runtime"] == {
        "redaction_mode": "observe",
        "default_api_mode": "codex_responses",
    }
    assert donor.read_text(encoding="utf-8") == "# Other root's config\n"
    original = b"# Keep this comment\nagent_runtime: {redaction_mode: strict}\n"
    config.write_bytes(original)
    assert _init(capsys)[0] == 0
    # The one key the edited file never answered is added below it (owner 2026-12-22, Q3: an agent's question waits
    # for the person); not a byte of what was there changes.
    filled = original + b"agent:\n  clarify_timeout: 0\n"
    assert config.read_bytes() == filled
    # A file that answers it, by the seed or by the person, is not written at all.
    for answered in (filled, original + b"agent: {clarify_timeout: 45}\n"):
        config.write_bytes(answered)
        mtime = config.stat().st_mtime_ns
        assert _init(capsys)[0] == 0
        assert config.read_bytes() == answered
        assert config.stat().st_mtime_ns == mtime


@pytest.mark.parametrize("prior", ["# Preserve me\ncustom: 42\n", "broken: [\n"])
def test_init_preserves_sibling_settings_or_refuses_unreadable_config(prior, tmp_path, monkeypatch, capsys):
    home = tmp_path / ".hermes"
    config = home / "profiles" / "base" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text(prior, encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    status, reply = _init(capsys)
    text = config.read_text(encoding="utf-8")
    if prior.startswith("broken"):
        assert status != 0 and reply["error"]["code"] == "base_profile_config_unavailable"
        assert text == prior
    else:
        assert status == 0 and text.startswith(prior)
        assert yaml_io.load(text)["agent_runtime"]["redaction_mode"] == "observe"
