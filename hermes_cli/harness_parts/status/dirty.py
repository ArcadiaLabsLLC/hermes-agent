"""``harness status``'s dirtiness: each repo's ``git status`` through the vocabulary's git door."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agent_runtime.build_identity import checkout_bound_enabled
from agent_runtime.vocabulary import run_git
from agent_runtime.turn_context import resolve_affected_repo_workdir, safe_affected_repo_labels

__layer__ = "lanes"


DEFAULT_DIRTY_REPOS = ("EterniaBackend", "EterniaLauncher", "hermes-agent")
_MAX_STATUS_LINES = 10
_MAX_STATUS_LINE_CHARS = 180


def build_dirty_state(*, repos=None) -> dict[str, Any]:
    """Return a redaction-safe dirty-state indicator for Mission Control.

    Repo dirtiness means a known target worktree has pre-existing git changes;
    it is reported but never cleaned by the Harness. No run or incident has a
    writer, so the ``runtime`` block keeps its wire fields and answers 0 / [] /
    not dirty.
    """

    runtime = _runtime_dirty_state()
    repo_items = repo_dirty_states(repos or DEFAULT_DIRTY_REPOS)
    repo_dirty = any(item.get("dirty") or item.get("error") for item in repo_items)
    return {
        "dirty": repo_dirty,
        "summary": _summary(repos=repo_items),
        "runtime": runtime,
        "repos": repo_items,
    }


def repo_dirty_states(repos) -> list[dict[str, Any]]:
    if not checkout_bound_enabled():
        # Checkout-bound features are off (config ``updates.checkout_bound``): no repo is probed,
        # and each is reported unmeasured rather than clean.
        return [
            {
                "label": (safe_affected_repo_labels([str(raw)])[0] if str(raw).strip() else "repo")[:80],
                "resolved": False,
                "dirty": None,
                "dirty_count": 0,
                "status_excerpt": [],
                "error": "checkout_bound_off",
                "message": "Checkout-bound features are off in this Hermes; repository state is not measured.",
            }
            for raw in repos or []
        ]
    seen: set[str] = set()
    states: list[dict[str, Any]] = []
    for raw_repo in repos or []:
        label = (safe_affected_repo_labels([str(raw_repo)])[0] if str(raw_repo).strip() else "repo")[:80]
        resolved = resolve_affected_repo_workdir(str(raw_repo))
        key = str(resolved.resolve()).lower() if resolved is not None else f"unresolved:{label.lower()}"
        if key in seen:
            continue
        seen.add(key)
        if resolved is None:
            states.append(
                {
                    "label": label,
                    "resolved": False,
                    "dirty": True,
                    "dirty_count": 0,
                    "status_excerpt": [],
                    "error": "repo_unresolved",
                    "message": "Repository scope could not be resolved; Harness cannot prove it is clean.",
                }
            )
            continue
        states.append(_git_dirty_state(label=label, root=resolved))
    return states


# S54 removed ``no_product_edit_dirty_check``. ``build_dirty_state`` is the live
# projection; this per-task variant lost its caller with the mission lane.

def _runtime_dirty_state() -> dict[str, Any]:
    return {
        "dirty": False,
        "active_runs": 0,
        "stale_runs": 0,
        "open_incidents": 0,
        "active_run_ids": [],
        "stale_run_ids": [],
    }


def _git_dirty_state(*, label: str, root: Path) -> dict[str, Any]:
    try:
        completed = run_git(
            ["--no-optional-locks", "-C", str(root), "status", "--short", "--untracked-files=all"],
            timeout=10,
        )
    except Exception:
        return {
            "label": label,
            "resolved": True,
            "dirty": True,
            "dirty_count": 0,
            "status_excerpt": [],
            "error": "git_status_failed",
            "message": "git status could not complete; Harness cannot prove this repository is clean.",
        }
    if completed.returncode != 0:
        return {
            "label": label,
            "resolved": True,
            "dirty": True,
            "dirty_count": 0,
            "status_excerpt": [],
            "error": "git_status_nonzero",
            "message": "git status returned non-zero; Harness cannot prove this repository is clean.",
        }
    lines = [_safe_status_line(line) for line in completed.stdout.splitlines() if line.strip()]
    return {
        "label": label,
        "resolved": True,
        "dirty": bool(lines),
        "dirty_count": len(lines),
        "status_excerpt": lines[:_MAX_STATUS_LINES],
        "error": None,
        "message": "clean" if not lines else f"{len(lines)} dirty path(s)",
    }


def _summary(*, repos: list[dict[str, Any]]) -> str:
    repo_dirty = [repo for repo in repos if repo.get("dirty") or repo.get("error")]
    parts: list[str] = []
    if repo_dirty:
        labels = ", ".join(repo["label"] for repo in repo_dirty[:4])
        extra = "" if len(repo_dirty) <= 4 else f" +{len(repo_dirty) - 4}"
        parts.append(f"repo_dirty={labels}{extra}")
    return "; ".join(parts) if parts else "clean"


def _safe_status_line(line: str) -> str:
    text = re.sub(r"[\x00-\x1f]+", " ", str(line or "")).strip().replace("\\", "/")
    if re.search(r"[A-Za-z]:/", text):
        text = re.sub(r"[A-Za-z]:/[^ ]+", "<path-withheld>", text)
    return text[:_MAX_STATUS_LINE_CHARS]
