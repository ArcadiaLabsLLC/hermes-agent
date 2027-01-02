"""JSON check and guarded apply for the origin of a Developer Edition checkout."""

from __future__ import annotations

from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
import os
import subprocess
import sys
from types import SimpleNamespace

from agent_runtime.serve import stop_session_owner
from agent_runtime.upstream_doors import (
    update_backup_outcome,
    update_base_git_cmd,
    update_begin_receipt_and_plan,
    update_checkout_move,
    update_complete_source,
    update_desktop_present,
    update_git_operation_in_progress,
    update_git_run,
    update_interrupted_pull_marker,
    update_is_object_id,
    update_map_ssl_cert_file,
    update_pause_gateways,
    update_pre_move_backup,
    update_project_root,
    update_refuse_before_commit_point,
    update_resolve_options,
    update_resume_paused_gateways,
    update_snapshot_stage,
    update_source_completion_request,
)
from agent_runtime.vocabulary import emit_json
from hermes_cli import update_cmd_commit as commit
from hermes_cli import update_receipt
from hermes_cli.fork_install import compile_ahead
from hermes_cli.fork_update import assess_history, has_fork_ancestry, preserve_update_tips
from hermes_cli.gitlock import fetch_with_partial_clone_recovery
from hermes_cli.update_cmd_check import tracking_refspec
from hermes_cli.update_contract import evaluate_update_admission
from hermes_cli.update_lock import UpdateLock
from hermes_constants import get_default_hermes_root
from hermes_cli.update_owning_install import owning_install_root, retarget_to_owning_install
from hermes_cli.venv_sync import completion_pending_path

__layer__ = "lanes"
__all__ = ["apply", "check"]

_FAST_FORWARD = "fast-forward"
_PRESERVE_AND_RESET = "preserve-and-reset"
_ALLOWED = {"fast_forward": (_FAST_FORWARD,), "diverged": (_PRESERVE_AND_RESET,)}


class _Refusal(Exception):
    def __init__(self, code: str, message: str, **facts):
        super().__init__(message)
        self.code, self.facts = code, facts


@dataclass(frozen=True)
class _Checkout:
    root: Path
    git: list[str]

    def run(self, *args: str, network: bool = False) -> str:
        result = update_git_run(self.git, list(args), self.root, network=network)
        if result.returncode:
            if result.stderr:
                print(result.stderr.rstrip(), file=sys.stderr)
            raise _Refusal("git_failed", f"Git could not complete {args[0]}. See the update log.")
        return result.stdout.rstrip()

    def check_clean(self) -> None:
        if update_git_operation_in_progress(self.root) or update_interrupted_pull_marker(self.root).exists():
            raise _Refusal("git_in_progress", "Finish or recover the pending Git operation before updating.")
        if self.run("status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"):
            raise _Refusal("dirty_checkout", "Save or remove uncommitted checkout changes before updating.")

    def fetch(self, branch: str) -> None:
        update_map_ssl_cert_file(self.git)
        result = fetch_with_partial_clone_recovery(
            lambda git, args: update_git_run(git, args, self.root, network=True),
            self.git, ["fetch", "--no-tags", "origin", tracking_refspec("origin", branch)], self.root,
        )
        if result.returncode:
            if result.stderr:
                print(result.stderr.rstrip(), file=sys.stderr)
            raise _Refusal("fetch_failed", "Could not fetch the selected branch from origin. See the update log.")


def _source_branch(checkout: _Checkout) -> str:
    branch = checkout.run("branch", "--show-current")
    if not branch:
        raise _Refusal("detached_head", "Switch to the tracked source branch before updating.")
    return branch


def _admit(root: Path) -> _Checkout:
    if refusal := evaluate_update_admission(root):
        raise _Refusal(refusal.code, refusal.message)
    if not (root / ".git").exists():
        raise _Refusal("not_source_checkout", "This installation does not have a Git source checkout.")
    checkout = _Checkout(root, update_base_git_cmd())
    if Path(checkout.run("rev-parse", "--show-toplevel")).resolve() != root:
        raise _Refusal("wrong_checkout", "This command is outside the selected Hermes checkout.")
    return checkout


def _inspect_origin_update(checkout: _Checkout, response: dict, *, expected=None):
    branch = _source_branch(checkout)
    response.update(branch=branch, head=checkout.run("rev-parse", "HEAD"))
    if expected and (branch != expected.expected_branch or response["head"] != expected.expected_head):
        raise _Refusal("head_moved", "The checked-out branch or revision changed. Check again.")
    checkout.check_clean()
    checkout.fetch(branch)
    tracking = f"refs/remotes/origin/{branch}"
    history = assess_history(checkout.git, checkout.root, tracking)
    response.update(
        head=history.head, target=history.target_head, ahead=history.local_only,
        behind=history.remote_only, relationship=history.relationship,
    )
    if not update_is_object_id(history.head) or not update_is_object_id(history.target_head):
        raise _Refusal("revision_unavailable", "The current or origin revision could not be verified.")
    if _source_branch(checkout) != branch or (expected and history.head != expected.expected_head):
        raise _Refusal("head_moved", "The checked-out branch or revision changed. Check again.")
    if expected and history.target_head != expected.expected_target:
        raise _Refusal("target_moved", "Origin changed since the update was checked. Check again.")
    checkout.check_clean()
    if history.relationship in {"unknown", "incomplete_history", "unrelated"}:
        raise _Refusal("history_unverified", "Could not verify a shared history with the origin revision.")
    if (has_fork_ancestry(checkout.git, checkout.root, history.head)
            and not has_fork_ancestry(checkout.git, checkout.root, history.target_head)):
        raise _Refusal("origin_not_fork", "Origin's selected revision does not contain the Hermes fork history.")
    response["allowed_modes"] = list(_ALLOWED.get(history.relationship, ()))
    return history


def _verify_before_move(checkout: _Checkout, branch: str, head: str, target: str) -> None:
    if _source_branch(checkout) != branch or checkout.run("rev-parse", "HEAD") != head:
        raise _Refusal("head_moved", "The checked-out branch or revision changed. Check again.")
    if checkout.run("rev-parse", f"refs/remotes/origin/{branch}") != target:
        raise _Refusal("target_moved", "The origin tracking ref changed during preparation. Check again.")
    checkout.check_clean()
    added = checkout.run("diff", "--no-renames", "--diff-filter=A", "--name-only", "-z", head, target)
    if any((checkout.root / path).exists() or (checkout.root / path).is_symlink()
           for path in added.split("\0") if path):
        raise _Refusal("untracked_collision", "The update would overwrite an untracked or ignored path.")


def _move(checkout: _Checkout, response: dict, history, mode: str, paused) -> None:
    root, git = checkout.root, checkout.git
    head, target, branch = history.head, history.target_head, response["branch"]
    _verify_before_move(checkout, branch, head, target)
    if mode == _PRESERVE_AND_RESET:
        response["recovery_ref"], *_ = preserve_update_tips(git, root, history)
    if reason := commit.arm_commit_point(git, root, target, pre=head, target=target, stash=None):
        raise _Refusal("commit_point_refused", reason)
    try:
        with update_checkout_move(paused, target):
            if mode == _PRESERVE_AND_RESET:
                checkout.run("reset", "--keep", target)
            else:
                checkout.run("merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", target)
        if checkout.run("rev-parse", "HEAD") != target or _source_branch(checkout) != branch:
            raise _Refusal("move_unverified", "The checkout did not reach the approved revision.")
    except KeyboardInterrupt:
        raise  # Git may still be writing. The launch recovery owns the marker.
    except (OSError, _Refusal, subprocess.SubprocessError):
        if commit.settle_failed_tree_move(root):
            commit.disarm_commit_obligations()
        else:
            commit.owe_restore_of(root, head)
        raise
    response["applied_revision"] = target
    update_interrupted_pull_marker(root).unlink(missing_ok=True)


def _end_chats(end_replies: bool) -> None:
    """Stop the session owners before anything changes, or refuse: upstream's own pause would wait up to half an hour
    for a running reply, longer than whoever asked for this update does. A gateway a person or a service runs is left
    to that pause, which starts it again afterwards; it is idle here unless ``end_replies`` was asked for."""
    # MUTATION: force here whatever was asked and test_an_update_leaves_a_running_reply_alone_unless_told reddens.
    stopped = stop_session_owner(get_default_hermes_root(), force=end_replies, every_account=True)
    if stopped.state == "replying":
        raise _Refusal(
            "replies_running",
            f"Agents are still working (your chats: {stopped.chats}, other accounts on this computer: "
            f"{stopped.other_accounts}). Update when they are done, or update anyway: their replies may then be cut off or fail.",
            replies={"this_account": stopped.chats, "other_accounts": stopped.other_accounts})
    if stopped.reason == "owner_silent":
        raise _Refusal("owner_silent", "The part of Hermes that runs your chats is not answering. A reply may still be "
                                       "running. Try again, or update anyway: it may then be cut off or fail.")
    if stopped.reason == "owner_did_not_leave":
        raise _Refusal("owner_did_not_leave", "The part of Hermes that runs your chats did not stop. Nothing was changed.")


def _apply_checked(checkout: _Checkout, response: dict, args, history) -> None:
    if args.mode not in response["allowed_modes"]:
        raise _Refusal("mode_refused", "The requested action does not apply to this checkout's current history.")
    _end_chats(args.end_replies)
    root, git = checkout.root, checkout.git
    opts = update_resolve_options(SimpleNamespace(yes=True, force=args.end_replies), False)
    commit.record_run_start(git, root)
    update_refuse_before_commit_point(git, history.target_head, None)
    plan = update_begin_receipt_and_plan(args)
    backup_args = SimpleNamespace(yes=True)
    snapshot = update_pre_move_backup(backup_args)
    update_backup_outcome(backup_args, snapshot)
    update_snapshot_stage(backup_args, snapshot)
    desktop_dir = root / "apps" / "desktop"
    desktop = update_desktop_present(desktop_dir)
    paused = update_pause_gateways(opts)
    request = None
    try:
        request = update_source_completion_request(opts, plan, snapshot, paused, desktop, False)
        request.update(branch=response["branch"], expected_sha=history.target_head, apply_mode=args.mode)
        response["update_id"] = request["receipt"]["update_id"]
        _move(checkout, response, history, args.mode, paused)
        update_complete_source(request)
        if (not update_receipt.committed_success() or completion_pending_path(root).exists()
                or checkout.run("rev-parse", "HEAD") != history.target_head):
            raise _Refusal("completion_unverified", "Code moved, but Hermes could not verify completion. See its update receipt.")
        # MUTATION: leave it and test_apply_moves_only_to_origin_and_keeps_local_commits_when_approved reddens.
        compile_ahead(root)
    finally:
        update_resume_paused_gateways(paused, request)


@contextmanager
def _progress_to_stderr():
    """Keep the JSON channel clear even when a native POSIX child inherits stdout."""
    sys.stdout.flush()
    if os.name != "posix":
        with redirect_stdout(sys.stderr):
            yield
        return
    saved = os.dup(1)
    try:
        os.dup2(2, 1)
        with redirect_stdout(sys.stderr):
            yield
    finally:
        os.dup2(saved, 1)
        os.close(saved)


def _run_source_update_command(args, *, applying: bool) -> int:
    code_root = update_project_root().resolve()
    owner = owning_install_root(code_root)
    root = owner or code_root
    response = {
        "schema": 1, "checkout": str(root), "remote": "origin", "branch": None, "head": None,
        "target": None, "ahead": None, "behind": None, "relationship": "unknown",
        "allowed_modes": [], "applied_revision": None, "recovery_ref": None, "update_id": None,
    }
    refusal = None
    try:
        if applying:
            if (not update_is_object_id(args.expected_head) or not update_is_object_id(args.expected_target)
                    or not Path(args.expected_checkout).is_absolute()):
                raise _Refusal("invalid_expectation", "Apply requires the checkout path and full revisions returned by check.")
            if Path(args.expected_checkout).resolve() != root:
                raise _Refusal("wrong_checkout", "The selected executable now runs a different Hermes checkout.")
    except (_Refusal, OSError) as exc:
        refusal = {"code": getattr(exc, "code", "invalid_expectation"), "message": str(exc)}
    if refusal is None and owner is not None:
        # The owning checkout emits the only JSON. The handoff's messages
        # are Python prints; the child's inherited stdout stays connected.
        try:
            with redirect_stdout(sys.stderr):
                retarget_to_owning_install(code_root)
        except OSError as exc:
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        refusal = {"code": "owning_checkout_unavailable", "message": "Could not launch the updater in the owning checkout."}
    with _progress_to_stderr(), update_receipt.update_receipt_scope():
        try:
            if refusal is not None:
                raise _Refusal(refusal["code"], refusal["message"])
            checkout = _admit(root)
            lock = UpdateLock(install_root=root)
            if not lock.acquire():
                raise _Refusal("lock_held", "Another update is running, or the install's update lock is unavailable.")
            try:
                history = _inspect_origin_update(checkout, response, expected=args if applying else None)
                if applying:
                    _apply_checked(checkout, response, args, history)
            finally:
                lock.release()
        except _Refusal as exc:
            refusal = {"code": exc.code, "message": str(exc), **exc.facts}
        except SystemExit as exc:
            refusal = {"code": "update_failed", "message": f"Hermes could not complete the update (exit {exc.code}). See the update log."}
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
            refusal = {"code": "update_failed", "message": "Hermes could not complete the update. See the update log."}
        if refusal and applying:
            update_receipt.finalize_pending_update_receipt(1, refusal["code"])
    status = "refused" if refusal else "applied" if applying else "checked"
    if refusal and response["applied_revision"] is not None:
        status = "completion_pending"
    if refusal:
        response["allowed_modes"] = []
    print(emit_json(dict(response, ok=refusal is None, status=status, refusal=refusal)))
    return int(refusal is not None)


def check(args) -> int:
    return _run_source_update_command(args, applying=False)


def apply(args) -> int:
    return _run_source_update_command(args, applying=True)
