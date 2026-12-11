"""Read the checkout this code runs from: its root, HEAD, dirty state, code tree and baked sha.

The git half of the build stamp (:mod:`.process_stamp` holds the stamp model and its
per-process memo). Every probe is bounded and never raises: a failure is a typed
reason token, never a raw error string (that would put machine-local paths on a boot
frame), and ``None`` means NOT MEASURED, never a guessed value.
"""

from __future__ import annotations

import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from .build_identity import CODE_TREE_TIMEOUT_SECONDS, CodeTree, code_tree_for, code_tree_from_index
from agent_runtime.git_cmd import run_git

__layer__ = "stores"

#: Hard bound on a git probe. A stamp is boot-path work; a git that hangs on a
#: network-mounted or locked repo must cost the boot two seconds, not the boot itself.
GIT_TIMEOUT_SECONDS = 2.0

_BUILD_SHA_FILENAME = ".hermes_build_sha"


@dataclass(frozen=True, slots=True)
class CheckoutReading:
    """One read of a checkout. ``commit`` None means HEAD did not resolve (``commit_reason`` says why);
    ``status`` None means the dirty probe did not answer (``status_reason``); ``tree`` is unset then too
    only when HEAD did not resolve."""

    commit: str | None
    commit_reason: str
    status: str | None = None
    status_reason: str = ""
    tree: CodeTree | None = None


def repo_root_for(start: Path | None = None) -> Path | None:
    """Walk up from *start* (default: this module) to the checkout root.

    ``.git`` is matched with ``exists()``, not ``is_dir()``: in a linked worktree ``.git`` is a FILE
    pointing at the common dir, and an ``is_dir()`` probe would report "no repo" for exactly the
    checkouts most likely to be running unlanded code.
    """

    try:
        current = Path(start if start is not None else __file__).resolve()
    except OSError:  # pragma: no cover - defensive
        return None
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def checkout_bound_enabled() -> bool:
    """Config ``updates.checkout_bound`` (default on): may this Hermes consult a git checkout about
    ITSELF or the repos it works in (git build stamp, repo dirty state)? A distribution that ships
    as a wheel (the bundled desktop profile) turns it off and is identified by its baked stamp.
    An unreadable config keeps today's behaviour (on); never raises."""
    try:
        from hermes_cli.config_switches import config_switch
    except Exception:  # pragma: no cover - a stamp must never raise
        return True
    return config_switch("updates", "checkout_bound")


def fallback_repo_root() -> Path | None:
    """``<project root>`` derived structurally, for the no-``.git`` image case."""

    try:
        return Path(__file__).resolve().parents[2]
    except Exception:  # pragma: no cover - defensive
        return None


def baked_sha(root: Path | None) -> str | None:
    """``<repo>/.hermes_build_sha``, the Docker build's recorded commit (``.dockerignore`` drops ``.git``)."""

    if root is None:
        return None
    try:
        path = root / _BUILD_SHA_FILENAME
        if not path.is_file():
            return None
        # read_bytes + decode, never read_text: the repo's standing EOL rule.
        sha = path.read_bytes().decode("utf-8", errors="replace").strip()
    except OSError:
        return None
    return sha or None


def read_checkout(root: Path) -> CheckoutReading:
    """HEAD, then the dirty status and the code tree in ONE object-reading pass.

    ``status`` and ``ls-tree`` both read HEAD's tree, and on a clone with thousands of packs each
    object-reading git pays ~2 s just to open them (RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER).
    So the code tree is read from the INDEX beside the status probe and used only when the status
    proves the index IS HEAD; otherwise HEAD is read. The status probe takes the code tree's bound:
    it is the boot's one HEAD read. ``--no-optional-locks`` keeps it off the index lock (a human's git
    may be in the same checkout) and ``-uno`` leaves untracked files out: tracked edits are what
    "running edited code" means.
    """

    commit, commit_reason = git_answer(root, ["rev-parse", "HEAD"])
    if commit is None:
        return CheckoutReading(commit=None, commit_reason=commit_reason)
    index_box: list[CodeTree | None] = []
    index_thread = threading.Thread(
        target=lambda: index_box.append(code_tree_from_index(root)), name="build-stamp-code-tree", daemon=True
    )
    index_thread.start()
    status, status_reason = git_answer(
        root,
        ["--no-optional-locks", "status", "--porcelain", "-uno"],
        allow_empty=True,
        timeout=CODE_TREE_TIMEOUT_SECONDS,
        strip=False,
    )
    index_thread.join()
    from_index = index_box[0] if index_box else None
    tree = from_index if from_index is not None and status is not None and index_is_head(status) else code_tree_for(root)
    return CheckoutReading(commit, commit_reason, status, status_reason, tree)


def index_is_head(porcelain: str) -> bool:
    """True when a ``status --porcelain -uno`` proves the index lists exactly HEAD's entries.

    Column X is the index against HEAD: any letter there (staged, renamed, unmerged) means
    they differ. An intent-to-add entry (`` A``) is in the index but not in HEAD.
    """

    for line in porcelain.splitlines():
        if line and (line[0] != " " or line[1:2] == "A"):
            return False
    return True


def git_answer(
    root: Path,
    args: list[str],
    *,
    allow_empty: bool = False,
    timeout: float = GIT_TIMEOUT_SECONDS,
    strip: bool = True,
) -> tuple[str | None, str]:
    """Run one git command in *root*: ``(stdout, "")``, or ``(None, reason token)`` on every failure.

    ``allow_empty`` tells "git answered nothing" (a clean ``status``) from "git did not answer";
    ``strip=False`` keeps the output's columns (a porcelain line starts with a space when only the
    worktree differs).
    """

    try:
        completed = run_git(
            args,
            cwd=str(root),
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            # stdin pinned to the null device: a child inheriting serve's stdin pipe blocks forever
            # against the Launcher's open pipe (``_claim_protocol_pipes`` in harness_parts/serve/commands.py).
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"},
        )
    except FileNotFoundError:
        return None, "git_missing"
    except subprocess.TimeoutExpired:
        return None, "git_timeout"
    except Exception:
        return None, "git_error"
    if completed.returncode != 0:
        return None, "git_failed"
    out = completed.stdout or ""
    if not out.strip() and not allow_empty:
        return None, "git_empty"
    return (out.strip() if strip else out), ""
