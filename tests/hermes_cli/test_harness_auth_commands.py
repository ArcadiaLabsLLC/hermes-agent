"""The plugin command reaches native credential operations without a second writer."""

import argparse
import io
import json

import pytest

from hermes_cli.harness import build_cli_parser


def harness_parser():
    root = argparse.ArgumentParser()
    command = root.add_subparsers(dest="command").add_parser("harness")
    build_cli_parser(command)
    return root


def test_harness_key_command_writes_to_the_selected_home_only(tmp_path, monkeypatch, capsys):
    home = tmp_path / "selected"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr("sys.stdin", io.StringIO("synthetic-provider-key\n"))
    args = harness_parser().parse_args(["harness", "auth", "set-key", "openrouter", "--stdin"])
    with pytest.raises(SystemExit) as exit:
        args.func(args)
    assert exit.value.code == 0
    out = capsys.readouterr()
    receipt = json.loads(out.out)
    assert receipt["ok"] is True
    assert receipt["home"] == str(home)
    assert "synthetic-provider-key" not in out.out + out.err
    assert "OPENROUTER_API_KEY" in (home / ".env").read_text()


def test_the_terminal_sign_in_verb_parses_its_json_flow(monkeypatch):
    """``hermes harness auth login <provider> --json --flow <flow>``: the terminal door to the driver
    table the serve's in-process sign-in runs."""
    from hermes_cli.harness_parts.parser import auth

    calls = []
    monkeypatch.setattr(auth, "auth_login_command", lambda args: calls.append((args.provider, args.flow, args.json)) or 7)
    args = harness_parser().parse_args(["harness", "auth", "login", "codex", "--json", "--flow", "browser"])
    with pytest.raises(SystemExit) as exit:
        args.func(args)
    assert exit.value.code == 7
    assert calls == [("codex", "browser", True)]


def _run(capsys, *argv) -> tuple[int, dict, str]:
    args = harness_parser().parse_args(["harness", "auth", *argv])
    with pytest.raises(SystemExit) as exit:
        args.func(args)
    out = capsys.readouterr()
    return exit.value.code, json.loads(out.out.strip().splitlines()[-1]), out.out + out.err


def _signed_in(tmp_path, monkeypatch, capsys) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr("sys.stdin", io.StringIO("synthetic-provider-key\n"))
    assert _run(capsys, "set-key", "openrouter", "--stdin")[0] == 0


def _readiness() -> str:
    from agent_runtime.providers import build_provider_visibility

    return next(p for p in build_provider_visibility()["providers"] if p["id"] == "openrouter")["readiness"]


def test_a_qa_copy_marks_its_credential_spent_then_refused_then_clears_it(tmp_path, monkeypatch, capsys):
    """``harness auth mark``: the provider list's readiness reads each mark, and the clear puts it back.
    KILLING MUTATION (seen red): ``mark_qa_credential`` writing status 429 for both marks -> refused reads
    quota_exhausted."""
    _signed_in(tmp_path, monkeypatch, capsys)
    monkeypatch.setenv("HERMES_NAMESPACE", "stagec-marks")
    before = _readiness()

    seen = [_run(capsys, "mark", "openrouter", mark) for mark in ("spent", "refused", "clear")]

    assert before not in {"quota_exhausted", "auth_failed"}
    assert [(code, answer["readiness"]) for code, answer, _ in seen] == [
        (0, "quota_exhausted"), (0, "auth_failed"), (0, before)]
    assert _readiness() == before
    assert all("synthetic-provider-key" not in printed for _, _, printed in seen)


def test_outside_a_qa_namespace_the_mark_is_refused(tmp_path, monkeypatch, capsys):
    """KILLING MUTATION (seen red): dropping the ``qa_namespace`` check in ``mark_qa_credential``."""
    _signed_in(tmp_path, monkeypatch, capsys)
    monkeypatch.delenv("HERMES_NAMESPACE", raising=False)
    before = _readiness()

    code, answer, _ = _run(capsys, "mark", "openrouter", "spent")

    assert (code, answer) == (1, {"ok": False, "code": "qa_namespace_required"})
    assert _readiness() == before


def test_a_mark_moves_an_anthropic_key_pasted_into_a_profile_whose_root_holds_no_rows(tmp_path, monkeypatch, capsys):
    """A QA copy's own store is a profile under a root that lends no rows (``<namespace>/profiles/base``):
    Anthropic's pool there persisted only by write-through to that empty root, so every load re-seeded
    the pasted key fresh and a mark never held. KILLING MUTATION (seen red): drop the ``read_credential_pool``
    guard in ``agent.credential_pool.persist_pool_entries`` -> spent answers mark_did_not_take."""
    root = tmp_path / "namespace"
    home = root / "profiles" / "base"
    home.mkdir(parents=True)
    (root / "config.yaml").write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr("sys.stdin", io.StringIO("sk-ant-api03-qa-fixture-0123abcd-" + "q" * 72 + "AA\n"))
    assert _run(capsys, "set-key", "anthropic", "--stdin")[0] == 0
    monkeypatch.setenv("HERMES_NAMESPACE", "stagec-marks")

    seen = [_run(capsys, "mark", "anthropic", mark)[:2] for mark in ("spent", "refused", "clear")]

    assert [(code, answer.get("code"), answer.get("readiness")) for code, answer in seen] == [
        (0, None, "quota_exhausted"), (0, None, "auth_failed"), (0, None, "signed_in_unverified")]
    assert not (root / "auth.json").exists()
