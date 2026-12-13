"""The secret scan both sync verbs run: no artifact that is secret-shaped by path or holds a secret assignment
leaves (publish) or lands (pull). ``file_contains_secret_assignment`` is the same file test realm publishing runs.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.vocabulary import SECRET_ASSIGNMENT_RE
from agent_runtime.realms.sync.realm_sync.families import _is_hard_excluded_path, is_secretish_path
from agent_runtime.realms.sync.realm_sync.models import RealmSyncArtifact, RealmSyncError

__layer__ = "stores"
__all__ = ["_artifact_contains_secret_assignment", "_assert_no_secret_artifacts", "file_contains_secret_assignment"]


def _assert_no_secret_artifacts(artifacts: list[RealmSyncArtifact]) -> None:
    blocked: list[str] = []
    for artifact in artifacts:
        rel = artifact.relative_path.replace("\\", "/")
        if is_secretish_path(rel) or _is_hard_excluded_path(rel) or _artifact_contains_secret_assignment(artifact):
            blocked.append(rel)
    if blocked:
        raise RealmSyncError("sync_secret_excluded", "Realm sync refused to include excluded secret/state artifacts.", safe_details={"paths": blocked[:20]})


def _artifact_contains_secret_assignment(artifact: RealmSyncArtifact) -> bool:
    """Scan what actually publishes.

    A synthesized artifact must be scanned by its CONTENT — scanning its
    provenance ``source`` would test a file whose secrets the projection already
    filtered out, and (worse) could refuse a publish over a secret that never
    leaves the machine. The secret-exclusion path itself is unchanged.
    """

    if artifact.content is not None:
        return bool(SECRET_ASSIGNMENT_RE.search(artifact.content.decode("utf-8", errors="ignore")))
    return file_contains_secret_assignment(artifact.source)


def file_contains_secret_assignment(path: Path) -> bool:
    try:
        if path.stat().st_size > 1_000_000:
            return False
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return bool(SECRET_ASSIGNMENT_RE.search(text))
