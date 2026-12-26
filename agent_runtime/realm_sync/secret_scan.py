"""The secret scan both sync verbs run: no artifact that is secret-shaped by path or holds a secret assignment
leaves (publish) or lands (pull), nor one that could not be read, so not checked. The file test is
``realm_kit.file_contains_secret_assignment``; a file a publish adds or changes is also asked for its key's line
(``realm_kit.file_key_line``). A pull is not, nor is a file the member did not change: nobody's realm stops over those.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from agent_runtime.vocabulary import has_secret_assignment, key_line
from agent_runtime.realm_kit import _is_hard_excluded_path, file_contains_secret_assignment, file_key_line, is_secretish_path
from agent_runtime.realm_kit import RealmSyncArtifact, RealmSyncError

__layer__ = "stores"
__all__ = ["_artifact_contains_secret_assignment", "_assert_no_secret_artifacts", "new_to_the_team"]


def new_to_the_team(artifacts: list[RealmSyncArtifact], subtree: Path) -> set[str]:
    """The paths among ``artifacts`` whose bytes the realm's clone does not hold as they are."""

    def held(artifact: RealmSyncArtifact) -> bool:
        try:
            return (subtree / artifact.relative_path).read_bytes() == artifact.read_bytes()
        except OSError:
            return False

    return {artifact.relative_path for artifact in artifacts if not held(artifact)}


def _assert_no_secret_artifacts(artifacts: list[RealmSyncArtifact], *, leaving: Collection[str] = ()) -> None:
    """``leaving``: the paths among them that go to people who do not have them yet."""

    blocked: list[str] = []
    lines: dict[str, int] = {}
    unread: list[str] = []
    for artifact in artifacts:
        rel = artifact.relative_path.replace("\\", "/")
        try:
            if is_secretish_path(rel) or _is_hard_excluded_path(rel) or _artifact_contains_secret_assignment(artifact):
                blocked.append(rel)
            if artifact.relative_path in leaving and (line := _key_line(artifact)) is not None:
                # MUTATION: skip this and test_no_key_leaves_with_a_publish reddens.
                blocked = [*(path for path in blocked if path != rel), rel]
                lines[rel] = line
        except OSError:
            # MUTATION: pass here and test_a_file_that_cannot_be_read_stops_the_sync_by_name publishes it unchecked.
            unread.append(rel)
    if blocked:
        raise RealmSyncError(
            "sync_secret_excluded",
            f"Nothing was synced: these files look like they hold a password or a key, or are state of this computer: "
            f"{_named([f'{rel} (line {lines[rel]})' if rel in lines else rel for rel in blocked])}.",
            safe_details={"paths": blocked[:20], "lines": {rel: lines[rel] for rel in blocked[:20] if rel in lines}})
    if unread:
        raise RealmSyncError(
            "sync_file_unreadable",
            f"Nothing was synced: these files could not be read, so they were not checked for passwords and keys: "
            f"{_named(unread)}.",
            retryable=True, safe_details={"paths": unread[:20]})


def _named(paths: list[str]) -> str:
    return ", ".join(paths[:10]) + (f" and {len(paths) - 10} more" if len(paths) > 10 else "")


def _key_line(artifact: RealmSyncArtifact) -> int | None:
    if artifact.content is not None:
        return key_line(artifact.content.decode("utf-8", errors="ignore"))
    return file_key_line(artifact.source)


def _artifact_contains_secret_assignment(artifact: RealmSyncArtifact) -> bool:
    """Scan what actually publishes.

    A synthesized artifact must be scanned by its CONTENT — scanning its
    provenance ``source`` would test a file whose secrets the projection already
    filtered out, and (worse) could refuse a publish over a secret that never
    leaves the machine. The secret-exclusion path itself is unchanged.
    """

    if artifact.content is not None:
        return has_secret_assignment(artifact.content.decode("utf-8", errors="ignore"))
    return file_contains_secret_assignment(artifact.source)
