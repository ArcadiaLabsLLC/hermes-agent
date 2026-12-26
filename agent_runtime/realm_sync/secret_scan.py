"""The secret scan both sync verbs run: no artifact that is secret-shaped by path or holds a secret assignment
leaves (publish) or lands (pull), nor one that could not be read, so not checked. The file test is
``realm_kit.file_contains_secret_assignment``; a file a publish adds or changes is also asked for its key's line
(``realm_kit.file_key_line``). A pull is not, nor is a file the member did not change: nobody's realm stops over those,
and :func:`files_with_keys` names them instead.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import has_secret_assignment, key_line
from agent_runtime.realm_git import LookedFiles, file_mark
from agent_runtime.realm_kit import _is_hard_excluded_path, file_contains_secret_assignment, file_key_line, is_secretish_path
from agent_runtime.realm_kit import RealmSyncArtifact, RealmSyncError, is_realm_bookkeeping_path

__layer__ = "stores"
__all__ = ["_artifact_contains_secret_assignment", "_assert_no_secret_artifacts", "files_with_keys", "new_to_the_team"]

#: How many files a refusal or a notice names.
SHOWN = 20


def new_to_the_team(artifacts: list[RealmSyncArtifact], subtree: Path) -> set[str]:
    """The paths among ``artifacts`` whose bytes the realm's clone does not hold as they are."""

    def held(artifact: RealmSyncArtifact) -> bool:
        try:
            return (subtree / artifact.relative_path).read_bytes() == artifact.read_bytes()
        except OSError:
            return False

    return {artifact.relative_path for artifact in artifacts if not held(artifact)}


def _assert_no_secret_artifacts(artifacts: list[RealmSyncArtifact], *, leaving: Collection[str] = (),
                                looked: LookedFiles | None = None) -> None:
    """``leaving``: the paths among them that go to people who do not have them yet. ``looked``: the files a person said
    hold no password or key; a path that is refused for its name stays refused. The refusal's ``contents`` marks each
    file such a word may be given for, as it is now."""

    blocked: list[str] = []
    lines: dict[str, int] = {}
    contents: dict[str, str] = {}
    unread: list[str] = []
    for artifact in artifacts:
        rel = artifact.relative_path.replace("\\", "/")
        leaves = artifact.relative_path in leaving
        try:
            if is_secretish_path(rel) or _is_hard_excluded_path(rel):
                blocked.append(rel)
                continue
            # MUTATION: leave ``leaves`` out and test_no_key_leaves_with_a_publish reddens.
            line = _key_line(artifact) if leaves else None
            if line is None and not _artifact_contains_secret_assignment(artifact):
                continue
            data = artifact.read_bytes()
            if looked is not None and looked.lets(data, leaving=leaves):
                continue
            blocked.append(rel)
            contents[rel] = file_mark(data)
            if line is not None:
                lines[rel] = line
        except OSError:
            # MUTATION: pass here and test_a_file_that_cannot_be_read_stops_the_sync_by_name publishes it unchecked.
            unread.append(rel)
    if blocked:
        shown = blocked[:SHOWN]
        raise RealmSyncError(
            "sync_secret_excluded",
            f"Nothing was synced: these files look like they hold a password or a key, or are state of this computer: "
            f"{_named([f'{rel} (line {lines[rel]})' if rel in lines else rel for rel in blocked])}.",
            safe_details={"paths": shown, "lines": {rel: lines[rel] for rel in shown if rel in lines},
                          "contents": {rel: contents[rel] for rel in shown if rel in contents}})
    if unread:
        raise RealmSyncError(
            "sync_file_unreadable",
            f"Nothing was synced: these files could not be read, so they were not checked for passwords and keys: "
            f"{_named(unread)}.",
            retryable=True, safe_details={"paths": unread[:SHOWN]})


def files_with_keys(subtree: Path, looked: LookedFiles) -> list[dict[str, Any]]:
    """``[{path, line, content}]``: the files of the realm, as its clone in ``subtree`` holds them for the whole team, that
    look like they hold a password or a key and that nobody said hold none. Never what is in them."""

    found: list[dict[str, Any]] = []
    for file in sorted(path for path in subtree.rglob("*") if path.is_file() and not path.is_symlink()):
        rel = file.relative_to(subtree).as_posix()
        if is_realm_bookkeeping_path(rel):
            continue
        try:
            line = file_key_line(file)
            if line is None or looked.lets(data := file.read_bytes(), leaving=False):
                continue
        except OSError:
            continue  # what cannot be read here is no word on what the team holds
        found.append({"path": rel, "line": line, "content": file_mark(data)})
        if len(found) == SHOWN:
            break
    return found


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
