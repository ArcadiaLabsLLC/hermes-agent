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


def _apply(capsys, check, mode="fast-forward", extra=()):
    return _command(
        capsys, "apply", "--expected-checkout", check["checkout"],
        "--expected-branch", check["branch"], "--expected-head", check["head"],
        "--expected-target", check["target"], "--mode", mode, *extra,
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
    monkeypatch.setattr(commands, "compile_ahead", lambda root: completed.append((root, _git(root, "rev-parse", "HEAD"))))

    def complete(request):
        completed.append(_git(local, "rev-parse", "HEAD"))
        assert request["expected_sha"] == target
        update_receipt.finalize_update_receipt("success")

    monkeypatch.setattr(update_cmd, "_complete_source_update", complete)
    applied = _apply(capsys, checked, wanted_mode)
    assert applied["status"] == "applied"
    assert applied["applied_revision"] == _git(local, "rev-parse", "HEAD") == target
    assert completed == [target, (local, target)]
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


@pytest.fixture
def chats(monkeypatch):
    """What the stop of the session owners answers, and how it was asked."""
    said = {"answer": OwnerStop("gone"), "asked": [], "options": []}
    monkeypatch.setattr(commands, "stop_session_owner", lambda root, **how: said["asked"].append(how) or said["answer"])
    monkeypatch.setattr(update_cmd, "_pause_gateways_for_update", lambda opts: said["options"].append(opts.force))
    return said


def test_an_update_leaves_a_running_reply_alone_unless_told(source, capsys, chats):
    local, origin = source
    _commit(origin, "published-only")
    checked = _command(capsys, "check")
    chats["answer"] = OwnerStop("replying", 1, 2)
    refused = _apply(capsys, checked)
    assert refused["status"] == "refused" and refused["refusal"]["code"] == "replies_running"
    assert refused["refusal"]["replies"] == {"this_account": 1, "other_accounts": 2}
    assert "your chats: 1, other accounts on this computer: 2" in refused["refusal"]["message"]
    # An Eternia from before the flag reads the four fields it approved, then shows the message.
    assert {key: refused[key] for key in ("checkout", "branch", "head", "target")} == {
        key: checked[key] for key in ("checkout", "branch", "head", "target")}
    assert _git(local, "rev-parse", "HEAD") == checked["head"] and chats["options"] == []

    chats["answer"] = OwnerStop("gone", 1, 2)
    assert _apply(capsys, checked, extra=["--end-replies"])["status"] == "applied"
    assert [how["force"] for how in chats["asked"]] == [False, True] and chats["options"] == [True]


@pytest.mark.parametrize("reason", ["owner_silent", "owner_did_not_leave"])
def test_an_update_does_not_start_over_an_owner_that_stays(source, capsys, chats, reason):
    """Killing mutation: go on, and upstream's pause waits half an hour for that owner."""
    _commit(source[1], "published-only")
    chats["answer"] = OwnerStop("still_here", reason=reason)
    assert _apply(capsys, _command(capsys, "check"))["refusal"]["code"] == reason
    assert chats["options"] == []


def test_a_gateway_a_person_runs_is_left_to_upstreams_pause(source, capsys, chats):
    """Killing mutation: refuse on owner_not_ours, and nobody with a gateway service can update."""
    _commit(source[1], "published-only")
    chats["answer"] = OwnerStop("still_here", reason="owner_not_ours")
    assert _apply(capsys, _command(capsys, "check"))["status"] == "applied" and chats["options"] == [False]
