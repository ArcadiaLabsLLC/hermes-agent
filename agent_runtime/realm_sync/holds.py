"""Compare the actual parked, local, team and baseline values before settling one live conflict."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import record_conflict_path, record_conflicts_root, record_baseline_path
from agent_runtime.realm_families import profile_artifact_sync as profiles
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import NotFound
from . import record_merge as records
from .artifacts import _workspaces_for_realm
from .held_documents import DOCUMENT_FAMILIES, choosable_document, document_label, settle_document
from agent_runtime.realm_git import compare, digest, seal
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_git import _realm_subtree, sync_repo_path

__layer__ = "lanes"


def offer(reason=None, retryable=False):
    return {"allowed": reason is None, "reason": reason, "retryable": retryable}


@dataclass
class Candidate:
    row: dict
    files: tuple[Path, ...]
    team: object
    effect: str
    #: The team's copy cannot be taken, so only this person's own can stand.
    only_mine: bool = False

    def review(self, scope):
        row = self.row
        reason = None
        if row["workspace_id"] and row["workspace_id"] != scope.scope["workspace_id"]:
            reason = "target_mismatch"
        if self.team is None:
            reason = "hold_unavailable"
        token = None
        if not reason:
            token = seal("hold", scope.key, row, [(str(p), digest(p)) for p in self.files], self.team)
        return dict(row, hold_revision=token, offers={"local": offer(reason), "remote": offer(reason or ("hold_unavailable" if self.only_mine else None))})


def _entries(path):
    if digest(path) is None:
        return {}
    raw = json.loads(path.read_bytes())
    if raw["schema_version"] != 1 or not isinstance(raw["entries"], dict):
        raise ValueError
    return raw["entries"]


def _matches(value, fields, side):
    return all((key in value) is pair[side + "_present"] and records._same(value.get(key), pair[side])
               for key, pair in fields.items())


def _parked_record(realm, subtree, path):
    raw = json.loads(path.read_bytes())
    kind, key, fields = raw["family"], raw["id"], raw["fields"]
    if (kind not in {"realm", "workspace"} or roots.safe_path_token(key) != key or not fields
            or not raw.get("generation") or path != record_conflict_path(realm.id, kind, key)):
        raise ValueError
    workspace = key if kind == "workspace" else None
    if workspace:
        owner = WorkspaceStore().get(key)
        if owner.realm_id != realm.id or owner.archived or key in (realm.deleted_workspace_ids or ()):
            raise ValueError
    elif key != realm.id:
        raise ValueError
    destination = records._destination(kind, key)
    baseline = record_baseline_path(realm.id)
    record_key = records._record_key(kind, key)
    if not isinstance(_entries(baseline).get(record_key), dict):
        raise ValueError
    local = json.loads(destination.read_bytes())
    published = subtree / "store" / (kind + "s") / (key + ".json")
    remote = json.loads(published.read_bytes())
    if local.get("id") != key or remote.get("id") != key:
        raise ValueError
    valid = _matches(local, fields, "mine") and _matches(remote, fields, "theirs")
    row = dict(family="record", key=records.RECORD_KEY_PREFIX + record_key, record_kind=kind,
               workspace_id=workspace, fields=sorted(fields), profile=None, destination=None, artifact_kind=None)
    return Candidate(row, (destination, baseline, path), digest(published) if valid else None, kind + "_record")


def _profile_rows(realm, subtree):
    path = profiles._baseline_path(realm.id)
    baseline = _entries(path)
    remote, refused, source, _ = profiles.read_remote_profile_files(subtree)
    if refused:
        raise ValueError("Profile files could not be admitted")
    if not source:
        return
    shipped = profiles.shipped_profile_tokens()
    for key in sorted(set(remote) | set(baseline)):
        step = profiles._settle_file(realm.id, key, remote, baseline, shipped)
        if not step or step.outcome is not profiles._Outcome.HOLD:
            continue
        profile, dest = profiles.split_entity_key(key)
        home = profiles._profile_home(realm.id, profile)
        target = home / dest
        if not target.resolve().is_relative_to(home.resolve()) or target.is_symlink():
            raise ValueError
        entry = remote.get(key)
        row = dict(family="profile_file", key=key, workspace_id=None, record_kind=None, fields=[],
                   profile=profile, destination=dest, artifact_kind=entry.kind if entry else None)
        yield Candidate(row, (target, path), entry.content_hash if entry else None, "profile_file")


def _document_candidates(realm):
    """One row per held map, prefab, level and recipe. A level and a recipe belong to a workspace, chosen for in it."""

    from agent_runtime.realm_kit import DocumentStore, held_tokens

    subtree = _realm_subtree(sync_repo_path(realm), realm.id)
    workspaces = {roots.safe_path_token(ws.id): ws for ws in _workspaces_for_realm(realm)}
    for kind, family_of in DOCUMENT_FAMILIES.items():
        family = family_of()
        for token in sorted(held_tokens(family, realm.id)):
            parked = family.conflict_path(realm.id, token)
            owner = workspaces.get(token.partition("/")[0]) if kind in {"level", "lens_recipe"} else None
            label = owner.name if kind == "level" and owner else document_label(DocumentStore(family).read(token), token)
            row = dict(family=kind, key=token, label=label, workspace_id=owner.id if owner else None)
            published = digest(subtree / family.published_relative_path(token))
            gone = choosable_document(family, subtree, token) is None
            files = (family.document_path(token), family.baseline_path(realm.id), parked)
            yield Candidate(row, files, published or "gone", kind, only_mine=gone)


def _candidates(realm):
    subtree = _realm_subtree(sync_repo_path(realm), realm.id)
    root = record_conflicts_root(realm.id)
    if root.exists():
        for path in sorted(root.iterdir()):
            if path.suffix == ".json":
                yield _parked_record(realm, subtree, path)
    yield from _profile_rows(realm, subtree)


def document_holds(scope):
    """:func:`live_holds` for whole documents, beside it and not in it: an older Eternia refuses a whole status answer
    over one kind in ``holds`` it does not know."""

    return live_holds(scope, _document_candidates)


def live_holds(scope, candidates=_candidates):
    try:
        rows = [item.review(scope) for item in candidates(scope.realm)]
        complete = all(row["offers"]["local"]["reason"] != "hold_unavailable" for row in rows)
        return dict(complete=complete, items=rows, reason=None if complete else "hold_unavailable")
    except (NotFound, ValueError, OSError, TypeError, KeyError, AttributeError, RealmSyncError):
        return dict(complete=False, items=[], reason="hold_unavailable")


def resolve_hold(realm_id: str, *, key: str, take: str, dry_run: bool = False) -> tuple[str, dict]:
    """Resolve ONE hold, dispatched on the key: ``record::<workspace|realm>:<id>`` is a workspace or realm
    record, ``<profile>:<path>`` a profile file. Returns the hold's kind and its row; raises the resolve error
    of the arm it took (``code`` names the refusal). A realm skill is never held: git merges its folder."""

    if str(key or "").startswith(records.RECORD_KEY_PREFIX):
        return "record_hold", records.resolve_record_hold(realm_id, key, take=take, dry_run=dry_run)
    from agent_runtime.store import RealmStore

    realm = RealmStore().get(realm_id)
    subtree = _realm_subtree(sync_repo_path(realm), realm.id)
    return "profile_artifact_hold", profiles.resolve_profile_artifact(realm_id, subtree, key, take=take, dry_run=dry_run)


def resolve(scope, params):
    from .journal import transaction
    from agent_runtime.realm_sync.realm_scope import invalid, text

    family, key, take = (text(params, k) for k in ("family", "key", "take"))
    if family not in {"record", "profile_file", *DOCUMENT_FAMILIES} or take not in {"local", "remote"} or key.startswith("skill::"):
        invalid("family/key/take")
    candidates = _document_candidates if family in DOCUMENT_FAMILIES else _candidates
    token = params.get("expected_hold_revision")
    try:
        item = next((c for c in candidates(scope.realm) if (c.row["family"], c.row["key"]) == (family, key)), None)
        reviewed = item.review(scope) if item else None
    except (NotFound, ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        raise RealmSyncError("row_changed", "The held item can no longer be verified.") from exc
    if reviewed and reviewed["offers"][take]["reason"] == "target_mismatch":
        raise RealmSyncError("target_mismatch", "Open this hold in its workspace.")
    compare(token, reviewed and reviewed["hold_revision"], "row_changed")
    if not reviewed["offers"][take]["allowed"]:
        raise RealmSyncError("hold_unavailable", "The realm has no version of this to use.")
    dry = params["dry_run"]
    result = scope.result(item.effect) | item.row | dict(take=take, dry_run=dry, changed=take == "remote")
    if not dry:
        # Re-classify both sides immediately before recording any intent.
        observed = next((c for c in candidates(scope.realm) if c.row == item.row), None)
        compare(token, observed and observed.review(scope)["hold_revision"], "row_changed")
        # Putting a whole document's old bytes back would undo an edit saved during the choice; its write refuses one itself.
        # MUTATION: hand over every file and test_what_can_go_wrong_with_a_choice loses that edit.
        with transaction(scope.realm.id, "repair", item.files[1:] if family in DOCUMENT_FAMILIES else item.files):
            if family in DOCUMENT_FAMILIES:
                subtree = _realm_subtree(sync_repo_path(scope.realm), scope.realm.id)
                result["kept_at"] = settle_document(scope.realm.id, family, subtree, key, take=take)
            else:
                resolve_hold(scope.realm.id, key=key, take=take)
    return result
