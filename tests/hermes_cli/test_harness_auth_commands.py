"""The plugin command reaches native credential operations without a second writer."""

import argparse
import io
import json

from hermes_cli.harness_parts.entry import setup_harness_parser


def harness_parser():
    root = argparse.ArgumentParser()
    command = root.add_subparsers(dest="command").add_parser("harness")
    setup_harness_parser(command)
    return root


def test_harness_key_command_writes_to_the_selected_home_only(tmp_path, monkeypatch, capsys):
    home = tmp_path / "selected"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr("sys.stdin", io.StringIO("synthetic-provider-key\n"))
    args = harness_parser().parse_args(["harness", "auth", "set-key", "openrouter", "--stdin"])
    assert args.func(args) == 0
    out = capsys.readouterr()
    receipt = json.loads(out.out)
    assert receipt["ok"] is True
    assert receipt["home"] == str(home)
    assert "synthetic-provider-key" not in out.out + out.err
    assert "OPENROUTER_API_KEY" in (home / ".env").read_text()


def test_the_terminal_sign_in_verb_parses_its_json_flow(monkeypatch):
    """``hermes harness auth login <provider> --json --flow <flow>``: the terminal door to the driver
    table the serve's in-process sign-in runs."""
    calls = []

    def sign_in(provider, *, emit, profile=None, flow=None):
        calls.append((provider, flow, True))
        return 7

    monkeypatch.setattr("agent_runtime.providers.auth_noninteractive.sign_in", sign_in)
    args = harness_parser().parse_args(["harness", "auth", "login", "codex", "--json", "--flow", "browser"])
    assert args.func(args) == 7
    assert calls == [("codex", "browser", True)]
