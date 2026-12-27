"""A map, prefab, room level or monitor recipe that this person and the team both changed waits for the person's choice.

Until then a publish sends it as the team has it (desks: ``publish_keep``; workspace fields: ``record_merge``). The choice
keeps the copy that was not chosen (:func:`settle_document`).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC
from pathlib import Path
from typing import Any

from hermes_time import now
from utils import atomic_write_bytes

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import DocumentFamily, DocumentShaMismatch, DocumentStore, RealmSyncArtifact, RealmSyncError
from agent_runtime.realm_kit import document_hash, held_tokens, read_document_baseline, stored_sha256, validate_document
from agent_runtime.realm_kit import write_document_baseline

__layer__ = "stores"
__all__ = ["DOCUMENT_FAMILIES", "choosable_document", "document_label", "keep_held_documents",
           "keep_held_profile_files", "settle_document", "waiting_profile_paths"]


def _map() -> DocumentFamily:
    from agent_runtime.realm_families import MAP_FAMILY

    return MAP_FAMILY


def _level() -> DocumentFamily:
    from agent_runtime.realm_families import LEVEL_FAMILY

    return LEVEL_FAMILY


def _prefab() -> DocumentFamily:
    from agent_runtime.office import SHARED_PREFAB_FAMILY

    return SHARED_PREFAB_FAMILY


def _recipe() -> DocumentFamily:
    from agent_runtime.lens import LENS_RECIPE_FAMILY

    return LENS_RECIPE_FAMILY


#: The kinds a choice names (``family`` of a ``document_holds`` row), each with its descriptor.
DOCUMENT_FAMILIES: dict[str, Callable[[], DocumentFamily]] = {
    "map": _map, "level": _level, "prefab": _prefab, "lens_recipe": _recipe,
}


def team_document(family: DocumentFamily, subtree: Path, token: str) -> bytes | None:
    """The team's copy of ``token`` in the realm's clone."""

    path = subtree / family.published_relative_path(token)
    return path.read_bytes() if path.is_file() else None


def keep_held_documents(realm_id: str, subtree: Path, resolved: Any) -> list[RealmSyncArtifact]:
    """What a publish writes for ``resolved``: each held document as the team has it, and so each unreadable one whose
    absence the others would read as taken away (``follows_realm``). Its hash leaves ``resolved``, so it
    is neither reported as published nor recorded as what the team has."""

    held: dict[str, bytes | None] = {}
    sources: dict[str, tuple[DocumentFamily, str]] = {}
    for kind, family_of in DOCUMENT_FAMILIES.items():
        family = family_of()
        unread = getattr(resolved, f"{kind}_refused") or () if family.follows_realm else ()
        for token in held_tokens(family, realm_id) | {row[family.token_field] for row in unread}:
            rel = family.published_relative_path(token)
            held[rel], sources[rel] = team_document(family, subtree, token), (family, token)
            (getattr(resolved, f"{kind}_hashes") or {}).pop(token, None)
    # MUTATION: answer ``resolved.artifacts`` and test_a_held_document_waits_for_the_choice finds Bob's copies published.
    kept = [artifact for artifact in resolved.artifacts if artifact.relative_path.replace("\\", "/") not in held]
    for rel, team in sorted(held.items()):
        if team is not None:
            family, token = sources[rel]
            path = family.document_path(token)
            kept.append(RealmSyncArtifact(kind=family.sync_kind, source=path, relative_path=rel, destination=path, content=team))
    return kept


def waiting_profile_paths(realm_id: str, subtree: Path) -> set[str]:
    """The realm's profile files that wait for the person's yes, or are for a profile that is not the realm's here."""

    from agent_runtime.realm_families import apply_profile_artifact_pull
    from agent_runtime.realm_kit import published_relative_path, split_entity_key

    waiting = apply_profile_artifact_pull(realm_id, subtree, dry_run=True).waiting
    paths = {published_relative_path(*split_entity_key(key)) for key in waiting}
    return {rel for rel in paths if (subtree / rel).is_file()}


def keep_held_profile_files(realm_id: str, subtree: Path, resolved: Any) -> tuple[Any, list[RealmSyncArtifact]]:
    """``resolved`` without the profile files that wait for the person's yes and were not changed here, and those files as the
    team has them."""

    from agent_runtime.realm_kit import _kind_for_sync_path

    team = {rel: RealmSyncArtifact(kind=_kind_for_sync_path(rel), source=(path := subtree / rel), relative_path=rel,
                                   destination=path, content=path.read_bytes())
            for rel in waiting_profile_paths(realm_id, subtree)}
    mine = [artifact for artifact in resolved.artifacts if artifact.relative_path.replace("\\", "/") not in team]
    # MUTATION: answer ``resolved`` and no files and test_a_members_publish_keeps_the_files_it_does_not_use reddens.
    return replace(resolved, artifacts=mine), list(team.values())


def choosable_document(family: DocumentFamily, subtree: Path, token: str) -> bytes | None:
    """The team's copy, if this person can take it: none is there, or it cannot be read, and only their own can stand."""

    raw = team_document(family, subtree, token)
    try:
        return raw if raw is None or validate_document(family, raw) else None
    except family.error:
        return None


def document_label(raw: bytes | None, token: str) -> str:
    """The name a person gave the document, else its id."""

    try:
        found = json.loads(raw or b"{}")
        return next((text for key in ("name", "label") if isinstance(text := found.get(key), str) and text.strip()),
                    token.rpartition("/")[2])
    except (ValueError, AttributeError):
        return token.rpartition("/")[2]


def settle_document(realm_id: str, kind: str, subtree: Path, token: str, *, take: str) -> str | None:
    """``take`` (``local`` or ``remote``) stands. The team's copy is from now on what this person's was compared with, so
    their own goes out with the next publish and no pull asks again. Answers where the other copy is, under the store.

    A document saved while the choice was made is refused (``row_changed``) and stays as saved."""

    family = DOCUMENT_FAMILIES[kind]()
    store = DocumentStore(family)
    mine, team = store.read(token), choosable_document(family, subtree, token)
    if take == "remote" and team is None:
        raise RealmSyncError("hold_unavailable", "The realm has no version of this to use.")
    other = mine if take == "remote" else team_document(family, subtree, token) or _parked(family, realm_id, token)
    # MUTATION: drop this write and test_a_held_document_waits_for_the_choice finds one copy gone.
    kept = _put_away(family, realm_id, token, other)
    if take == "remote":
        try:
            # MUTATION: write without the hash and test_what_can_go_wrong_with_a_choice loses the edit saved in between.
            store.write(token, team, expect_sha256=stored_sha256(mine) if mine is not None else None, expect_provided=True)
        except DocumentShaMismatch as exc:
            if kept is not None:
                (roots.store_root() / kept).unlink(missing_ok=True)
            raise RealmSyncError("row_changed", "This was changed while the choice was made.") from exc
    baseline = read_document_baseline(family, realm_id)
    if team is None:
        baseline.pop(family.baseline_key(token), None)
    else:
        baseline[family.baseline_key(token)] = document_hash(family, team)
    write_document_baseline(family, realm_id, baseline)
    family.conflict_path(realm_id, token).unlink(missing_ok=True)
    return kept


def _parked(family: DocumentFamily, realm_id: str, token: str) -> bytes | None:
    """The team's copy as the pull that found both changed set it aside."""

    try:
        return json.loads(family.conflict_path(realm_id, token).read_bytes())["remote_document"].encode()
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return None


def _put_away(family: DocumentFamily, realm_id: str, token: str, raw: bytes | None) -> str | None:
    if raw is None:
        return None
    stamp = now().astimezone(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
    path = family.conflict_dir(realm_id).with_name(f"{family.noun}_not_chosen") / token / f"{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, raw)
    return path.relative_to(roots.store_root()).as_posix()
