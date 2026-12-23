"""Repo labels and the repo workdir alias: safe display labels for affected repos, and the workdir an alias or path resolves to."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from agent_runtime.install_roots import load_machine_roots
from agent_runtime.vocabulary import run_git

__layer__ = "stores"


def safe_affected_repo_labels(repos: list[str] | tuple[str, ...] | None) -> list[str]:
    labels: list[str] = []
    for repo in repos or []:
        text = str(repo or "").strip()
        if not text:
            continue
        alias = _normalize_repo_alias(text)
        if alias:
            display_label = _repo_alias_display_label(alias)
            if display_label is not None:
                labels.append(display_label)
                continue
        resolved = resolve_affected_repo_workdir(text)
        if resolved is not None:
            labels.append(_safe_repo_label(resolved.name))
            continue
        if alias:
            labels.append(f"{_safe_repo_label(alias)} (unresolved)")
            continue
        name = Path(text).name if (":" in text or "/" in text or "\\" in text) else text
        labels.append(f"{_safe_repo_label(name)} (unresolved; path withheld)")
    return labels


def _git_args(command: list[str]) -> list[str]:
    """A ``["git", …]`` argv as :func:`run_git` takes it — without the ``git``."""
    if not command or command[0] != "git":
        raise ValueError(f"not a git argv: {command[:1]}")
    return list(command[1:])


def _git_output(workdir: Path, command: list[str], *, single: bool = False) -> Any:
    try:
        result = run_git(
            _git_args(command),
            cwd=workdir,
            timeout=10,
        )
    except Exception:
        return "" if single else []
    if result.returncode not in {0, 1}:
        return "" if single else []
    text = (result.stdout or "").rstrip()
    if single:
        return text.strip().splitlines()[0].strip() if text.strip() else ""
    return [line.rstrip() for line in text.splitlines() if line.strip()]


def resolve_affected_repo_workdir(repo: str) -> Path | None:
    path = Path(repo).expanduser()
    if path.is_absolute() and path.is_dir():
        return _git_root_for(path) or path

    alias = _normalize_repo_alias(repo)
    root_name = _REPO_ALIAS_MACHINE_ROOTS.get(alias)
    if root_name is not None:
        resolved = load_machine_roots().get(root_name)
        if resolved is not None and resolved.is_dir():
            return _git_root_for(resolved) or resolved
    if alias in _HARNESS_REPO_ALIASES:
        root = Path(__file__).resolve().parents[2]
        if root.is_dir():
            return root
    return None


def _git_root_for(path: Path) -> Path | None:
    current = path.resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _safe_repo_label(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "").strip()).strip("-._")
    return cleaned[:64] or "repo"


def _normalize_repo_alias(value: str) -> str:
    stripped = value.strip().lower()
    if re.search(r"[^a-z0-9 _-]", stripped):
        return ""
    return re.sub(r"[ _-]+", "-", stripped).strip("-")


_HARNESS_REPO_ALIASES = frozenset({"agent-runtime-harness", "hermes-agent"})
_REPO_ALIAS_MACHINE_ROOTS = {
    "eterniabackend": "eternia_backend",
    "eternia-backend": "eternia_backend",
    "backend": "eternia_backend",
    "eternialauncher": "eternia_launcher",
    "eternia-launcher": "eternia_launcher",
    "frontend": "eternia_launcher",
    "launcher": "eternia_launcher",
}

_REPO_ALIAS_DISPLAY_LABELS = {
    "eterniabackend": "EterniaBackend",
    "eternia-backend": "EterniaBackend",
    "backend": "EterniaBackend",
    "eternialauncher": "EterniaLauncher",
    "eternia-launcher": "EterniaLauncher",
    "frontend": "EterniaLauncher",
    "launcher": "EterniaLauncher",
    "agent-runtime-harness": "hermes-agent",
    "hermes-agent": "hermes-agent",
}


def _repo_alias_display_label(alias: str) -> str | None:
    return _REPO_ALIAS_DISPLAY_LABELS.get(alias)
