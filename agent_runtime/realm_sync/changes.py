"""What this machine's next publish would send, one row per file, and one file's diff: ``runtime.realm.sync.changes``.

The list is the publish's and the status's own answers put side by side, never a third compare: the bytes are those the
publish writes (``publish._desired_bytes`` over the artifacts with the held and unchanged documents as the team has
them), and a file is told only when something says a member changed it: the drift walk (``drift.store_drift_items``), the
workspace rows, a document's own hash, git for a skill, or ``publish.publish_set_changes`` for every other family.

The old side is the team's copy: the clone as it was at the last commit the team has too, so what an unfinished publish
committed or wrote here still reads as waiting. Nothing goes to the network, and nothing is written.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from agent_runtime.install_roots import roots, store_root
from agent_runtime.realm_git import LookedFiles, _realm_subtree, readable_diff, sync_git, sync_repo_path, working_bytes
from agent_runtime.realm_kit import (
    SYNC_PATH_FAMILIES,
    RealmSyncArtifact,
    RealmSyncError,
    SyncFamily,
    document_hash,
    is_realm_bookkeeping_path,
)
from agent_runtime.realm_sync.adoption import store_adopted
from agent_runtime.realm_sync.artifacts import _resolve_artifacts_with_projection, _workspaces_for_realm
from agent_runtime.realm_sync.drift import store_drift_items
from agent_runtime.realm_sync.held_documents import DOCUMENT_FAMILIES, document_label, keep_held_documents
from agent_runtime.realm_sync.names import names_told
from agent_runtime.realm_sync.publish import _desired_bytes, _published_artifact_changes, publish_set_changes
from agent_runtime.realm_sync.publish_keep import _drift_key, keep_team_copies
from agent_runtime.realm_sync.record_merge import keep_team_fields
from agent_runtime.realm_sync.secret_scan import _assert_no_secret_artifacts
from agent_runtime.realm_sync.status import COUNTED_BY_OWN_ROWS
from agent_runtime.realm_sync.workspace_changes import workspace_publish_changes
from agent_runtime.vocabulary import Realm, canonicalize_text_bytes

__layer__ = "lanes"
__all__ = ["WaitingFile", "WaitingFiles", "changed_file", "changed_rows", "waiting_files"]

#: The most characters of one file's diff an answer carries.
_MOST_TEXT = 200_000

#: The one file that holds every agent of its kind: the family its artifact has, and the one its drift rows have.
_ROW_FAMILY: Final[Mapping[str, SyncFamily]] = {
    SyncFamily.PERSONA_CONFIG: SyncFamily.PERSONA_DEFINITION,
    SyncFamily.PERSONA_INSTANCE_CONFIG: SyncFamily.PERSONA_INSTANCE,
    SyncFamily.FLOW_GRAPH_CONFIG: SyncFamily.FLOW_GRAPH,
    SyncFamily.OFFICE: SyncFamily.OFFICE_SURFACE,
}
_ONE_FILE_FAMILIES = frozenset({SyncFamily.PERSONA_DEFINITION, SyncFamily.PERSONA_INSTANCE, SyncFamily.FLOW_GRAPH})
_NAMED_RECORDS = frozenset({SyncFamily.REALM, SyncFamily.WORKSPACE, SyncFamily.MAP, SyncFamily.PREFAB, SyncFamily.LENS_RECIPE})
#: The families whose path names the workspace right after the family's folder.
_OF_A_WORKSPACE = frozenset({SyncFamily.OFFICE_SURFACE, SyncFamily.LEVEL, SyncFamily.WORKSPACE_SLOTS})

_CHANGE_WORDS = {"added": "added", "deleted": "removed"}
_BODY_WORDS = {"not_text": "not_utf8"}


@dataclass(frozen=True, slots=True)
class WaitingFile:
    path: str
    family: SyncFamily
    old: bytes | None
    new: bytes | None
    item_keys: tuple[str, ...] = ()
    #: What :func:`names_told` is asked for when the file itself does not say its name.
    named_by: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WaitingFiles:
    files: dict[str, WaitingFile] = field(default_factory=dict)
    #: The artifacts this was read from, for the caller's revision stamp; None when nothing was read.
    artifacts: list[RealmSyncArtifact] | None = None


def waiting_files(realm: Realm) -> WaitingFiles:
    """The files the next publish would send. None where this machine has no clone of the realm, and none until the store
    has adopted what the clone holds: a publish is refused then, and the compare would name the team's changes as ours."""

    repo = sync_repo_path(realm)
    if not (repo / ".git").exists() or not store_adopted(repo, realm.id):
        return WaitingFiles()
    workspaces, subtree = _workspaces_for_realm(realm), _realm_subtree(repo, realm.id)
    drift = store_drift_items(realm.id, workspaces)  # first: it gives a skill an interrupted sync took away its folder back
    resolved = _resolve_artifacts_with_projection(realm.id)
    # As the publish writes them (``publish._checked_publish``).
    written = keep_held_documents(realm.id, subtree, resolved)
    written = keep_team_copies(realm.id, workspaces, subtree, written, visibility=resolved.visibility)
    written = keep_team_fields(realm.id, written)
    desired = _desired_bytes(written)
    told = {*publish_set_changes(realm, repo, written, counted_elsewhere=COUNTED_BY_OWN_ROWS), *(
        f"store/workspaces/{roots.safe_path_token(row['workspace_id'])}.json" for row in workspace_publish_changes(realm, repo))}
    persona_of = {artifact.relative_path.replace("\\", "/"): artifact.persona_id for artifact in written if artifact.persona_id}
    # A profile's file that is gone here has the agent its other files have.
    persona_of |= {_profile_of(rel): persona_id for rel, persona_id in persona_of.items()}
    with tempfile.TemporaryDirectory(prefix="hermes-realm-changes-") as scratch:
        team = _TeamCopy(repo, subtree, Path(scratch))
        files: dict[str, WaitingFile] = {}
        for rel in sorted({*_published_artifact_changes(subtree, desired), *team.moved}):
            is_skill = rel.startswith("skills/")
            old, new = team.read(rel), _canonical(working_bytes(subtree, rel)) if is_skill else desired.get(rel)
            if old == new and (not is_skill or old is None):
                continue
            family = _family_of(rel)
            items = tuple(item.spec for item in drift if _is_in(item, rel, family, old, new))
            # MUTATION: list every file whose bytes differ and test_a_member_who_changed_nothing_has_nothing_waiting reddens.
            if not (items or is_skill or rel in told or rel in team.moved or _document_differs(family, old, new)):
                continue
            files[rel] = WaitingFile(rel, family, old, new, items, _named_by(rel, family, items, persona_of.get(rel) or persona_of.get(_profile_of(rel))))
    return WaitingFiles(files, resolved.artifacts)


def changed_rows(realm: Realm, waiting: WaitingFiles) -> list[dict[str, Any]]:
    """One row per file, by path. A file that holds several drifted agents names each in ``item_keys``, with its name at the
    same place in ``item_names``. A row carries its ``diff`` while the answer has room (:data:`_MOST_TEXT` in all), so a
    screen opens a file with no second call; past that the file is asked for by its path."""

    keys = [list(file.named_by) + [_item_of(key) for key in file.item_keys] for file in waiting.files.values()]
    names, room, rows = names_told(keys), _MOST_TEXT, []
    for file in waiting.files.values():
        diff = readable_diff(file.path, file.old, file.new)
        added, deleted = _line_counts(diff.text) if diff.body == "text" else (None, None)
        row = {"path": file.path, "family": str(file.family), "item_key": next(iter(file.item_keys), None),
               "item_keys": list(file.item_keys), "item_names": [names.get(_item_of(key)) for key in file.item_keys],
               "name": _name(file, names), "change": _CHANGE_WORDS.get(diff.change, "changed"),
               "added": added, "deleted": deleted, "kept_here": _kept_here(file)}
        if len(diff.text) <= room:
            told = _told(realm, file, diff)
            room -= len(told["text"])
            row["diff"] = told
        rows.append(row)
    return rows


def changed_file(realm: Realm, file: WaitingFile) -> dict[str, Any]:
    """One file's unified diff from the team's copy to what the publish would write."""

    diff = readable_diff(file.path, file.old, file.new)
    return {"path": file.path, "change": _CHANGE_WORDS.get(diff.change, "changed")} | _told(realm, file, diff)


def _told(realm: Realm, file: WaitingFile, diff: Any) -> dict[str, Any]:
    # MUTATION: skip this and test_only_a_listed_file_is_shown_and_never_one_with_a_key reddens.
    if _held_back(realm, file):
        return {"body": "withheld", "text": "", "truncated": False}
    text = diff.text
    if len(text) > _MOST_TEXT:
        text = text[:text.rfind("\n", 0, _MOST_TEXT) + 1]
    return {"body": _BODY_WORDS.get(diff.body, diff.body), "text": text, "truncated": len(text) < len(diff.text)}


def _item_of(key: str) -> str:
    return key.split(":", 2)[2]


class _TeamCopy:
    """The realm's files as the team has them: the clone's own, but where this machine committed or wrote over one
    (``moved``), the last commit both have."""

    def __init__(self, repo: Path, subtree: Path, scratch: Path) -> None:
        git, self._subtree = sync_git(repo), subtree
        prefix = subtree.relative_to(repo).as_posix() + "/"
        upstream, head = git.upstream(), git.resolve("HEAD")
        base = (git.merge_base("HEAD", upstream) if upstream and head else None) or head
        paths = {change.path for change in git.changed([prefix.rstrip("/")], untracked_all=True)}
        # MUTATION: leave this out and test_what_a_failed_push_left_behind_still_waits reddens.
        paths.update(git.changed_between(base, head, prefix) if base and base != head else ())
        self.moved = {rel for path in paths if path.startswith(prefix)
                      and not is_realm_bookkeeping_path(rel := path.removeprefix(prefix))}
        self._base = scratch / "tree" / prefix
        for place in sorted({_place(rel) for rel in self.moved}) if base else ():
            git.read_tree_at(base, prefix + place, scratch)

    def read(self, rel: str) -> bytes | None:
        return _canonical(working_bytes(self._base if rel in self.moved else self._subtree, rel))


def _place(rel: str) -> str:
    """What is read of a commit for one path: its skill's folder, else the folder every record is in."""

    return "/".join(rel.split("/")[:2]) if rel.startswith("skills/") else rel.split("/")[0]


def _profile_of(rel: str) -> str:
    return "/".join(rel.split("/")[:3]) + "/"


def _canonical(data: bytes | None) -> bytes | None:
    return None if data is None else canonicalize_text_bytes(data)


def _family_of(rel: str) -> SyncFamily:
    family = next((row.family for row in SYNC_PATH_FAMILIES if row.match(rel)), SyncFamily.ARTIFACT)
    return _ROW_FAMILY.get(family, family)


def _is_in(item: Any, rel: str, family: SyncFamily, old: bytes | None, new: bytes | None) -> bool:
    """Whether the drifted ``item`` is in the file at ``rel``."""

    if item.family != family:
        return False
    if family == SyncFamily.SKILL:
        return rel.startswith(f"skills/{item.item_key}/")
    if family in _ONE_FILE_FAMILIES:
        return True
    if family in DOCUMENT_FAMILIES:
        return rel == DOCUMENT_FAMILIES[family]().published_relative_path(item.item_key)
    kind = SyncFamily.OFFICE if family == SyncFamily.OFFICE_SURFACE else family
    held = RealmSyncArtifact(kind=kind, source=Path(rel), relative_path=rel, destination=Path(rel), content=new or old)
    return _drift_key(held) == (item.family, item.container, item.item_key)


def _document_differs(family: SyncFamily, old: bytes | None, new: bytes | None) -> bool:
    """A map, prefab, level or recipe is changed when its own hash is (``realm_kit.document_status_row``)."""

    if family not in DOCUMENT_FAMILIES:
        return False
    if old is None or new is None:
        return True
    kind = DOCUMENT_FAMILIES[family]()
    try:
        return document_hash(kind, old) != document_hash(kind, new)
    except kind.error:
        return True


def _named_by(rel: str, family: SyncFamily, items: Iterable[str], persona_id: str | None) -> tuple[str, ...]:
    if family in _OF_A_WORKSPACE:
        return (rel.split("/")[2].removesuffix(".json"),)
    if family == SyncFamily.SKILL:
        return ()
    return tuple(_item_of(item) for item in items) or ((persona_id,) if persona_id else ())


def _name(file: WaitingFile, names: Mapping[str, str]) -> str | None:
    if file.family in _NAMED_RECORDS:
        return document_label(file.new or file.old, "") or None
    if file.family == SyncFamily.ARTIFACT:
        return _title(file.new or file.old)
    if file.family == SyncFamily.SKILL:
        return file.item_keys[0].rpartition(":")[2].rpartition("/")[2] if file.item_keys else None
    return ", ".join(dict.fromkeys(names[key] for key in file.named_by if key in names)) or None


def _title(data: bytes | None) -> str | None:
    """The title inside a file no family claims: a board or a card an older build shared, which the publish takes away."""

    try:
        title = json.loads(data or b"{}").get("title")
    except (ValueError, AttributeError):
        return None
    return title if isinstance(title, str) and title.strip() else None


def _kept_here(file: WaitingFile) -> bool:
    """Whether a file leaves the team's copy only because it is no longer shared: a map no shared room uses, or a board an
    older build shared. This computer's own copy stays where it is."""

    # MUTATION: answer True for any removed file and a map deleted here reads as kept.
    return (file.new is None and file.family in (SyncFamily.MAP, SyncFamily.ARTIFACT)
            and (store_root() / file.path.removeprefix("store/")).is_file())


def _line_counts(text: str) -> tuple[int, int]:
    lines = [line for line in text.split("\n")[2:] if line]  # past the two lines that name the files
    return sum(line[0] == "+" for line in lines), sum(line[0] == "-" for line in lines)


def _held_back(realm: Realm, file: WaitingFile) -> bool:
    """Whether the publish's own scan stops over either side of the file: what it holds is then shown to nobody."""

    looked = LookedFiles(realm.id, subtree=_realm_subtree(sync_repo_path(realm), realm.id))
    try:
        _assert_no_secret_artifacts([
            RealmSyncArtifact(kind=file.family, source=Path(file.path), relative_path=file.path, destination=Path(file.path),
                              content=side)
            for side in (file.old, file.new) if side is not None], leaving={file.path}, looked=looked)
    except RealmSyncError:
        return True
    return False
