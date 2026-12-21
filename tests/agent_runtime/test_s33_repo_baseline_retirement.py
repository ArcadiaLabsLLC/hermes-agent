"""S33 — retire the caller-free repo-baseline capture lane.

S32 (``a54e802cd``) proved that ``persona_runtime``'s three
``RepoExecutionContext``-typed helpers have had zero callers since S5.  The
2026-07-30 follow-up ruling clears their contested test pins and retires the
whole baseline lane: once ``_attach_repo_baseline`` is gone,
``repo_context.capture_repo_baseline`` has no production caller either.

The worktree-creator lane went with the worktree reaper.
"""

from __future__ import annotations

REMOVED_PERSONA_RUNTIME_SYMBOLS = (
    "_attach_repo_baseline",
    "_repo_context_for_render",
    "_repo_context_progress_payload",
)

REMOVED_PERSONA_RUNTIME_IMPORTS = (
    "RepoExecutionContext",
    "RunStore",
    "capture_repo_baseline",
)
