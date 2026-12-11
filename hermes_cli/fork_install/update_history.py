"""Fork history assessment. Tree equivalence never authorizes rewriting a branch."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import subprocess
import uuid

#: Exit 2 is the desktop updaters' non-retryable safety refusal (upstream
#: ``scripts/desktop-update``: posix.sh skips the retry, retry-policy.ps1 retries
#: exit 2 only when ``.update-incomplete`` exists). A fold review is deterministic.
HISTORY_REVIEW_EXIT = 2

#: The first commit of the fork's reconstructed history (2026-09-15, "fork: build
#: test platform"; its parent is upstream's). A checkout whose HEAD does not descend
#: from it carries no fork history for the guard to protect: upstream's own updater
#: tests build throwaway repositories and exercise upstream's rescue-ref path there.
FORK_ROOT_COMMIT = "5a411b1657eb8373d4f719a117f6d0aacd2b9fd7"

@dataclass(frozen=True)
class HistoryAssessment:
    target: str
    head: str | None
    target_head: str | None
    relationship: str
    same_tree: bool = False
    local_only: int | None = None
    remote_only: int | None = None
    shallow: bool = False

    def to_dict(self):
        return asdict(self)


def _git(git_cmd, cwd, *args, input=None):
    # Git's update-ref transaction protocol requires literal LF. Windows text
    # subprocess input translates those to CRLF and invalidates the commands.
    result = subprocess.run(
        [*git_cmd, *args], cwd=cwd,
        input=input.encode("utf-8") if input is not None else None,
        capture_output=True, timeout=30,
        check=False,
    )
    return subprocess.CompletedProcess(result.args, result.returncode,
                                       result.stdout.decode("utf-8", "replace"),
                                       result.stderr.decode("utf-8", "replace"))


def assess_history(git_cmd, cwd: Path, target: str) -> HistoryAssessment:
    """Use local refs only: safe for update --plan, which must not fetch."""
    def rev(ref):
        result = _git(git_cmd, cwd, "rev-parse", "--verify", ref + "^{commit}")
        return result.stdout.strip() if result.returncode == 0 else None

    head, tip = rev("HEAD"), rev(target)
    shallow = _git(git_cmd, cwd, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"
    if not head or not tip:
        return HistoryAssessment(target, head, tip, "unknown", shallow=shallow)
    same_tree = _git(git_cmd, cwd, "diff", "--quiet", head, tip, "--").returncode == 0
    if head == tip:
        relation = "equal"
    elif _git(git_cmd, cwd, "merge-base", "--is-ancestor", head, tip).returncode == 0:
        relation = "fast_forward"
    elif _git(git_cmd, cwd, "merge-base", "--is-ancestor", tip, head).returncode == 0:
        relation = "local_ahead"
    elif shallow:
        relation = "incomplete_history"
    else:
        base = _git(git_cmd, cwd, "merge-base", head, tip)
        relation = "diverged" if base.returncode == 0 else "unrelated" if base.returncode == 1 else "unknown"
    counts = _git(git_cmd, cwd, "rev-list", "--left-right", "--count", f"{head}...{tip}")
    values = counts.stdout.split()
    left, right = (map(int, values) if counts.returncode == 0 and len(values) == 2 else (None, None))
    return HistoryAssessment(target, head, tip, relation, same_tree, left, right, shallow)


def has_fork_ancestry(git_cmd, cwd: Path, ref: str = "HEAD") -> bool:
    """True when the revision descends from :data:`FORK_ROOT_COMMIT`.

    ``merge-base --is-ancestor`` answers 0 (yes) / 1 (no); anything else means the
    object is unknown here, which is "no fork history" for a full clone and "cannot
    tell, keep guarding" for a shallow one.
    """
    result = _git(git_cmd, cwd, "merge-base", "--is-ancestor", FORK_ROOT_COMMIT, ref)
    if result.returncode in (0, 1):
        return result.returncode == 0
    return _git(git_cmd, cwd, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"


def preserve_update_tips(git_cmd, cwd: Path, history: HistoryAssessment) -> tuple[str, ...]:
    """Keep the reviewed local and origin revisions in one Git transaction."""
    refs = []
    prefix = "refs/hermes-update-backups/review-" + uuid.uuid4().hex
    commands = ["start"]
    for suffix, sha in (("local", history.head), ("remote", history.target_head)):
        if sha:
            ref = f"{prefix}/{suffix}"
            refs.append(ref)
            commands.append(f"create {ref} {sha}")
    if refs:
        commands.extend(["prepare", "commit"])
        result = _git(git_cmd, cwd, "update-ref", "--stdin", input="\n".join(commands) + "\n")
        if result.returncode:
            raise OSError("Recovery refs could not be written; the checkout was not changed.")
    return tuple(refs)


def guard_fork_history(git_cmd, cwd: Path, target: str) -> HistoryAssessment:
    """Refuse non-FF fork updates, preserving both known tips atomically first.

    Deliberately no expiry: these refs may be the only surviving attribution or
    local work after a remote fold. Never push, reset, rebase, stash or checkout.
    A checkout without fork history (:func:`has_fork_ancestry`) is not guarded.
    """
    history = assess_history(git_cmd, cwd, target)
    if history.relationship in {"equal", "fast_forward", "local_ahead"}:
        return history
    if not has_fork_ancestry(git_cmd, cwd):
        return history
    print("HERMES_UPDATE_HISTORY_REVIEW_REQUIRED")
    try:
        refs = preserve_update_tips(git_cmd, cwd, history)
    except OSError as exc:
        print(f"Update stopped: {exc}")
        raise SystemExit(HISTORY_REVIEW_EXIT) from exc
    print(f"Update stopped: fork history is {history.relationship} against {target}.")
    if history.same_tree:
        print("The tracked trees match, but ancestry differs (possibly folded commits).")
        print("Tree equivalence does not make this a fast-forward or authorize a reset.")
    print("Recovery refs: " + (", ".join(refs) if refs else "no commit tips could be resolved"))
    print("Review contributors, merge ancestry and patch equivalence on a dedicated codex/ branch.")
    print("Keep consolidation as a review series; deliver a history-preserving descendant of published main.")
    print("No checkout files or published branches were changed. --yes does not override this guard.")
    raise SystemExit(HISTORY_REVIEW_EXIT)
