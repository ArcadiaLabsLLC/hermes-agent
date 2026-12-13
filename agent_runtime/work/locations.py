"""Where work keeps its machine-local files under the store root: each workspace's work tree (default brain,
worktrees, runs), armed schedules, and the git course checkouts with their authoring worktrees.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "course_checkout_dir",
    "course_dir",
    "course_worktrees_dir",
    "COURSES_DIRNAME",
    "default_brain_dir",
    "schedules_dir",
    "work_dir",
    "WORK_DIRNAME",
    "work_runs_dir",
    "work_workspace_dir",
    "work_worktree_dir",
    "work_worktrees_dir",
]


WORK_DIRNAME = "work"


def work_dir() -> Path:
    """Work's machine-local state (plan ``work-on-markdown-2026-10-18.md`` §4): never synced."""

    return install_roots.store_root() / WORK_DIRNAME


def work_workspace_dir(workspace_id: str) -> Path:
    return work_dir() / install_roots.safe_path_token(workspace_id)


def default_brain_dir(workspace_id: str) -> Path:
    """The auto-created default brain of a workspace that binds no repo with a brain (§4)."""

    return work_workspace_dir(workspace_id) / "brain"


def work_worktrees_dir(workspace_id: str) -> Path:
    return work_workspace_dir(workspace_id) / "worktrees"


def work_worktree_dir(workspace_id: str, slot: str, checkout_token: str) -> Path:
    """Hermes's own worktree of a slot's checkout (§5), keyed by the CHECKOUT it is cut from.

    ``<slot>-<checkout_token>`` (``work_store.writer.checkout_token``): two boards over one checkout
    share it, two checkouts never collide (plan work-slot-roots-per-workspace-2026-10-21 §2).
    """

    return work_worktrees_dir(workspace_id) / f"{install_roots.safe_path_token(slot)}-{install_roots.safe_path_token(checkout_token)}"


def work_runs_dir(workspace_id: str) -> Path:
    return work_workspace_dir(workspace_id) / "runs"


def schedules_dir() -> Path:
    """Armed schedules (dispatcher plan §2.3, B4): one JSON file per key, ``next_fire`` written on every advance."""

    return install_roots.store_root() / "schedules"


#: Git course checkouts (realm-course-subject-authoring plan §2): one clone per course per machine, never a
#: slot and never a realm. Named here so the core cache's exclusion list imports it — a course's tree and
#: its ``.git`` are no projection input, and a commit there must not cold the read model.
COURSES_DIRNAME = "courses"


def course_dir(course_public_id: str) -> Path:
    return install_roots.store_root() / COURSES_DIRNAME / install_roots.safe_path_token(course_public_id)


def course_checkout_dir(course_public_id: str) -> Path:
    """``<store_root>/courses/<token>/repo`` — the course's clone at its default branch."""

    return course_dir(course_public_id) / "repo"


def course_worktrees_dir(course_public_id: str) -> Path:
    """Beside the clone: one worktree per authoring branch (``course_authoring.commit``)."""

    return course_dir(course_public_id) / "worktrees"
