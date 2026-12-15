"""Is this serve running the code that is installed? One answer a client words its stale-build notice from.

The running side is this process's build stamp (:func:`.process_stamp.build_stamp`, resolved once at
boot: the code this interpreter loaded). The installed side is the same checkout read NOW: its HEAD and
the code tree of that HEAD, under this process's own code-tree rule, so both digests come from one rule
and a client never applies a second copy of it (row
``RT-PKG-ETERNIA-TELLS-WHEN-THE-RUNNING-AGENT-SERVICE-IS-OLDER-THAN-THE-INSTALLED-ONE``; Eternia worked
this out itself in ``EterniaLauncher/lib/core/services/hermes/runtime/data/serve/mission_serve_build_behind.dart``).

The states, checked in this order:

- ``unknown``: a side could not be measured (no git checkout behind the stamp, a baked or wheel build,
  git missing or failing); ``reason`` names which side and why.
- ``current``: the same commit.
- ``same_code``: the commits differ but both code trees are equal (a docs, test or CI landing): a
  restart would load the same code.
- ``behind``: the running commit is an ancestor of the installed one.
- ``ahead``: the installed commit is an ancestor of the running one.
- ``differs``: neither is an ancestor, or git could not say.

``stale`` is True for the last three: a restart would load different code. ``code_changes`` counts the
runtime files (the code-tree rule's files) that differ between the two commits; ``commits_since``
counts the installed commits the running one lacks, answered only when ``behind``. Neither is
answered when the serve is not stale, and either is None when git could not count. Never raises.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import run_git

from .build_identity import code_tree_for, is_runtime_path
from .checkout_probe import GIT_TIMEOUT_SECONDS, git_answer
from .process_stamp import SOURCE_GIT, BuildStamp, build_stamp

__layer__ = "stores"

__all__ = [
    "BUILD_STATES",
    "STALE_STATES",
    "BuildSide",
    "BuildStatus",
    "running_build_status",
]

STATE_UNKNOWN = "unknown"
STATE_CURRENT = "current"
STATE_SAME_CODE = "same_code"
STATE_BEHIND = "behind"
STATE_AHEAD = "ahead"
STATE_DIFFERS = "differs"

#: Every state, in the order they are checked.
BUILD_STATES = (STATE_UNKNOWN, STATE_CURRENT, STATE_SAME_CODE, STATE_BEHIND, STATE_AHEAD, STATE_DIFFERS)
#: The states where a restart would load different code.
STALE_STATES = frozenset({STATE_BEHIND, STATE_AHEAD, STATE_DIFFERS})

#: How the two sides were compared: by code tree when both digests resolved, else by commit.
COMPARED_BY_CODE_TREE = "code_tree"
COMPARED_BY_COMMIT = "commit"

#: A count or ancestry question may walk history; it gets the code tree's bound, not the boot's two seconds.
_HISTORY_TIMEOUT_SECONDS = 8.0


@dataclass(frozen=True, slots=True)
class BuildSide:
    """One side of the comparison. ``commit`` and ``code_tree`` are None when not measured."""

    commit: str | None
    code_tree: str | None
    #: The running side's boot time (UTC ISO-8601); None on the installed side.
    since: str | None = None

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "commit": self.commit,
            "commit_short": self.commit[:7] if self.commit else None,
            "code_tree": self.code_tree,
        }
        if self.since is not None:
            out["since"] = self.since
        return out


@dataclass(frozen=True, slots=True)
class BuildStatus:
    """The running build against the installed build, and the counts a notice words."""

    state: str
    reason: str
    compared_by: str | None
    running: BuildSide
    installed: BuildSide
    commits_since: int | None = None
    code_changes: int | None = None
    checked_at: str = field(default_factory=lambda: _iso(datetime.now(tz=UTC)))

    @property
    def stale(self) -> bool:
        return self.state in STALE_STATES

    def payload(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "stale": self.stale,
            "reason": self.reason,
            "compared_by": self.compared_by,
            "running": self.running.payload(),
            "installed": self.installed.payload(),
            "commits_since": self.commits_since,
            "code_changes": self.code_changes,
            "checked_at": self.checked_at,
        }


def running_build_status(running: BuildStamp | None = None) -> BuildStatus:
    """This serve's build against the checkout it was loaded from, read now. Never raises.

    *running* defaults to this process's stamp; a test passes one stamped from a checkout it then moves.
    """

    stamp = running if running is not None else build_stamp()
    run_side = BuildSide(commit=stamp.commit, code_tree=stamp.code_tree, since=stamp.payload().get("boot_at"))
    if stamp.commit is None:
        return _unknown(f"running_not_measured:{stamp.reason or stamp.source}", run_side)
    if stamp.source != SOURCE_GIT or not stamp.repo_root:
        # A baked sha or a wheel install: there is no checkout to call "installed".
        return _unknown(f"running_not_git:{stamp.source}", run_side)
    root = Path(stamp.repo_root)
    head, head_reason = git_answer(root, ["rev-parse", "HEAD"])
    if head is None:
        return _unknown(f"installed_not_measured:{head_reason}", run_side)
    if head == stamp.commit:
        installed = BuildSide(commit=head, code_tree=stamp.code_tree)
        return BuildStatus(STATE_CURRENT, "", _compared_by(stamp.code_tree, stamp.code_tree), run_side, installed)
    tree = code_tree_for(root, head).code_tree
    installed = BuildSide(commit=head, code_tree=tree)
    compared_by = _compared_by(stamp.code_tree, tree)
    if compared_by == COMPARED_BY_CODE_TREE and stamp.code_tree == tree:
        return BuildStatus(STATE_SAME_CODE, "", compared_by, run_side, installed)
    state = _relation(root, stamp.commit, head)
    return BuildStatus(
        state,
        "",
        compared_by,
        run_side,
        installed,
        commits_since=_commits_since(root, stamp.commit, head) if state == STATE_BEHIND else None,
        code_changes=_code_changes(root, stamp.commit, head),
    )


def _unknown(reason: str, running: BuildSide) -> BuildStatus:
    return BuildStatus(STATE_UNKNOWN, reason, None, running, BuildSide(commit=None, code_tree=None))


def _compared_by(running_tree: str | None, installed_tree: str | None) -> str:
    return COMPARED_BY_CODE_TREE if running_tree and installed_tree else COMPARED_BY_COMMIT


def _relation(root: Path, running: str, installed: str) -> str:
    if _is_ancestor(root, running, installed):
        return STATE_BEHIND
    if _is_ancestor(root, installed, running):
        return STATE_AHEAD
    return STATE_DIFFERS


def _is_ancestor(root: Path, older: str, newer: str) -> bool:
    """True only when git says so (exit 0); exit 1 (not an ancestor) and every failure read False."""

    try:
        completed = run_git(
            ["merge-base", "--is-ancestor", older, newer],
            cwd=str(root),
            timeout=_HISTORY_TIMEOUT_SECONDS,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"},
        )
    except Exception:  # git missing, a timeout or an error: not proven an ancestor
        return False
    return completed.returncode == 0


def _commits_since(root: Path, running: str, installed: str) -> int | None:
    out, _ = git_answer(root, ["rev-list", "--count", f"{running}..{installed}"], timeout=_HISTORY_TIMEOUT_SECONDS)
    return int(out) if out is not None and out.isdigit() else None


def _code_changes(root: Path, running: str, installed: str) -> int | None:
    out, _ = git_answer(
        root,
        ["diff", "--name-only", "-z", "--no-renames", running, installed],
        allow_empty=True,
        timeout=max(GIT_TIMEOUT_SECONDS, _HISTORY_TIMEOUT_SECONDS),
        strip=False,
    )
    if out is None:
        return None
    return sum(1 for path in out.split("\0") if path and is_runtime_path(path))


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
