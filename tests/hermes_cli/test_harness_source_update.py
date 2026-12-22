"""The update client sees the same revisions and recovery refs that Git holds."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess

import pytest

from agent_runtime.serve.lifecycle.owner_change import OwnerStop
from hermes_cli import main, update_cmd, update_cmd_pause_gate, update_receipt
from hermes_cli import update_cmd_commit as commit
from hermes_cli.fork_update import update_history
from hermes_cli.harness_parts.parser import build_parser
from hermes_cli.harness_parts.update import commands


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=Fixture", "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def source(tmp_path, monkeypatch):
    origin = tmp_path / "published"
    origin.mkdir()
    _git(origin, "init", "-b", "main")
    _commit(origin, "base.txt")
    local = tmp_path / "local"
    upstream = tmp_path / "upstream"
    _git(tmp_path, "clone", str(origin), str(local))
    _git(tmp_path, "clone", str(origin), str(upstream))
    _commit(upstream, "upstream-only")
    _git(local, "remote", "add", "upstream", str(upstream))
    _git(local, "fetch", "upstream")
    monkeypatch.setattr(main, "PROJECT_ROOT", local)
    # Keep service provisioning outside this Git fixture. The command still
    # must call the completion boundary after the pinned move.
    monkeypatch.setattr(commit, "arm_commit_point", lambda *a, **kw: None)
    monkeypatch.setattr(update_cmd, "_begin_update_receipt_and_plan", lambda args: None)
    monkeypatch.setattr(main, "_run_pre_update_backup", lambda args: None)
    monkeypatch.setattr(main, "_installed_desktop_apps", list)
    monkeypatch.setattr(update_cmd, "_pause_gateways_for_update", lambda opts: None)
    monkeypatch.setattr(update_cmd, "_complete_source_update", lambda request: update_receipt.finalize_update_receipt("success"))

    return local, origin


def _command(capsys, *argv):
    parser = argparse.ArgumentParser()
    build_parser(parser.add_subparsers())
    args = parser.parse_args(["harness", "update", *argv, "--json"])
    exit_code = args.func(args)
    reply = json.loads(capsys.readouterr().out)
    assert bool(exit_code) is not reply["ok"]
    return reply


def _apply(capsys, check, mode="fast-forward"):
    return _command(
        capsys, "apply", "--expected-checkout", check["checkout"],
        "--expected-branch", check["branch"], "--expected-head", check["head"],
        "--expected-target", check["target"], "--mode", mode,
    )


@pytest.mark.parametrize("diverged", [False, True])
def test_apply_moves_only_to_origin_and_keeps_local_commits_when_approved(source, capsys, monkeypatch, diverged):
    local, origin = source
    old = _commit(local, "local-only") if diverged else _git(local, "rev-parse", "HEAD")
    target = _commit(origin, "published-only")
    checked = _command(capsys, "check")
    assert checked["head"] == old
    assert checked["target"] == target
    assert (checked["ahead"], checked["behind"]) == (int(diverged), 1)
    wanted_mode = "preserve-and-reset" if diverged else "fast-forward"
    assert checked["allowed_modes"] == [wanted_mode]
    if diverged:
        assert _apply(capsys, checked)["refusal"]["code"] == "mode_refused"
        assert _git(local, "rev-parse", "HEAD") == old

    completed = []

    def complete(request):
        completed.append(_git(local, "rev-parse", "HEAD"))
        assert request["expected_sha"] == target
        update_receipt.finalize_update_receipt("success")

    monkeypatch.setattr(update_cmd, "_complete_source_update", complete)
    applied = _apply(capsys, checked, wanted_mode)
    assert applied["status"] == "applied"
    assert applied["applied_revision"] == _git(local, "rev-parse", "HEAD") == target
    assert completed == [target]
    if diverged:
        assert _git(local, "rev-parse", applied["recovery_ref"]) == old


@pytest.mark.parametrize("change,code", [
    ("target", "target_moved"), ("head", "head_moved"), ("dirty", "dirty_checkout"),
])
def test_apply_refuses_to_move_a_checkout_when_the_check_is_stale(source, capsys, change, code):
    local, origin = source
    _commit(origin, "published-only")
    checked = _command(capsys, "check")
    if change == "target":
        _commit(origin, "published-after-check")
    elif change == "head":
        _commit(local, "local-after-check")
    else:
        (local / "unsaved.txt").write_text("keep this", encoding="utf-8")
    before = _git(local, "rev-parse", "HEAD")
    reply = _apply(capsys, checked)
    assert reply["refusal"]["code"] == code
    assert _git(local, "rev-parse", "HEAD") == before
    assert _git(local, "for-each-ref", "refs/hermes-update-backups/") == ""


def test_checkout_change_with_unverified_completion_is_not_reported_as_success(source, capsys, monkeypatch):
    local, origin = source
    target = _commit(origin, "published-only")
    checked = _command(capsys, "check")
    monkeypatch.setattr(update_cmd, "_complete_source_update", lambda request: None)

    reply = _apply(capsys, checked)
    assert reply["status"] == "completion_pending"
    assert reply["applied_revision"] == _git(local, "rev-parse", "HEAD") == target
    assert reply["refusal"]["code"] == "completion_unverified"


def test_origin_that_no_longer_contains_the_fork_is_refused(source, capsys, monkeypatch):
    local, origin = source
    old = _commit(local, "first-fork-change")
    monkeypatch.setattr(update_history, "FORK_ROOT_COMMIT", old)
    _commit(origin, "upstream-only")
    checked = _command(capsys, "check")
    assert not checked["ok"]
    assert checked["refusal"]["code"] == "origin_not_fork"
    assert checked["allowed_modes"] == []
    assert _git(local, "rev-parse", "HEAD") == old


@pytest.mark.parametrize("pin,code", [("checkout", "wrong_checkout"), ("branch", "head_moved")])
def test_apply_checks_the_reviewed_checkout_and_branch(source, capsys, pin, code):
    local, origin = source
    _commit(origin, "published-only")
    checked = _command(capsys, "check")
    before = checked["head"]
    checked[pin] = str(origin) if pin == "checkout" else "other"
    assert _apply(capsys, checked)["refusal"]["code"] == code
    assert _git(local, "rev-parse", "HEAD") == before


@pytest.mark.parametrize("refused", ["admission", "lock"])
def test_refused_update_never_fetches_or_moves(source, capsys, monkeypatch, refused):
    local, origin = source
    _commit(origin, "published-only")
    checked = _command(capsys, "check")
    _commit(origin, "newer")
    if refused == "admission":
        monkeypatch.setattr(commands, "evaluate_update_admission",
                            lambda root: argparse.Namespace(code="sealed", message="sealed checkout"))
        code = "sealed"
    else:
        monkeypatch.setattr(commands.UpdateLock, "acquire", lambda lock: False)
        code = "lock_held"

    assert _apply(capsys, checked)["refusal"]["code"] == code
    assert _git(local, "rev-parse", "HEAD") == checked["head"]
    assert _git(local, "rev-parse", "origin/main") == checked["target"]


@pytest.mark.parametrize("completion_fails", [False, True])
def test_pause_guard_surrounds_git_and_resume_runs_before_unlock(source, capsys, monkeypatch, completion_fails):
    local, origin = source
    _commit(origin, "published-only")
    checked = _command(capsys, "check")
    token = {"resume_needed": True}
    events = []
    release = commands.UpdateLock.release

    def unlock(lock):
        events.append("unlock")
        release(lock)

    @contextmanager
    def move(paused, target):
        assert paused is token and target == checked["target"]
        assert _git(local, "rev-parse", "HEAD") == checked["head"]
        events.append("enter")
        yield
        assert _git(local, "rev-parse", "HEAD") == target
        events.append("exit")

    def complete(request):
        events.append("complete")
        if completion_fails:
            raise RuntimeError("completion interrupted")
        update_receipt.finalize_update_receipt("success")

    def resume(paused, request):
        assert paused is token and request["expected_sha"] == checked["target"]
        events.append("resume")

    monkeypatch.setattr(update_cmd, "_complete_source_update", complete)
    monkeypatch.setattr(commands.UpdateLock, "release", unlock)
    monkeypatch.setattr(update_cmd, "_pause_gateways_for_update", lambda opts: token)
    monkeypatch.setattr(update_cmd_pause_gate, "_checkout_move", move)
    monkeypatch.setattr(update_cmd, "_resume_paused_gateways_at_exit", resume)
    reply = _apply(capsys, checked)
    assert reply["status"] == ("completion_pending" if completion_fails else "applied")
    assert events == ["enter", "exit", "complete", "resume", "unlock"]


def test_an_update_ends_the_session_owner_first(source, capsys, monkeypatch):
    """A long reply on the session owner would hold upstream's pause past the caller's own limit."""
    local, origin = source
    _commit(origin, "published-only")
    checked, seen = _command(capsys, "check"), []
    monkeypatch.setattr(commands, "stop_session_owner", lambda root, **how: seen.append(
        (_git(local, "rev-parse", "HEAD"), how)) or OwnerStop("gone", 1))
    monkeypatch.setattr(update_cmd, "_pause_gateways_for_update", lambda opts: seen.append("pause"))
    assert _apply(capsys, checked)["status"] == "applied"
    assert seen == [(checked["head"], {"force": True, "every_account": True}), "pause"]
