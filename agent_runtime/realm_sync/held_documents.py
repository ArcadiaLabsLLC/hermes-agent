"""A map, prefab, room level or monitor recipe that this person and the team both changed waits for the person's choice.

Until then a publish sends it as the team has it (desks: ``publish_keep``; workspace fields: ``record_merge``). The choice
keeps the copy that was not chosen (:func:`settle_document`).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC
from pathlib import Path
from typing import Any

from hermes_time import now
from utils import atomic_write_bytes

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import DocumentFamily, DocumentStore, RealmSyncArtifact, document_hash, held_tokens
from agent_runtime.realm_kit import read_document_baseline, write_document_baseline

__layer__ = "stores"
__all__ = ["DOCUMENT_FAMILIES", "document_label", "keep_held_documents", "settle_document", "team_document"]


def _map() -> DocumentFamily:
    from agent_runtime.realm_families import MAP_FAMILY

    return MAP_FAMILY


def _level() -> DocumentFamily:
    from agent_runtime.realm_families import LEVEL_FAMILY

    return LEVEL_FAMILY


def _prefab() -> DocumentFamily:
    from agent_runtime.office import PREFAB_FAMILY

    return PREFAB_FAMILY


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
    """What a publish writes for ``resolved``: each held document as the team has it. Its hash leaves ``resolved``, so it
    is neither reported as published nor recorded as what the team has."""

    held: dict[str, bytes | None] = {}
    sources: dict[str, tuple[DocumentFamily, str]] = {}
    for kind, family_of in DOCUMENT_FAMILIES.items():
        family = family_of()
        for token in held_tokens(family, realm_id):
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
    their own goes out with the next publish and no pull asks again. Answers where the other copy is, under the store."""

    family = DOCUMENT_FAMILIES[kind]()
    store = DocumentStore(family)
    mine, team = store.read(token), team_document(family, subtree, token)
    if team is None:
        raise ValueError("The team's copy is gone.")
    # MUTATION: drop this write and test_a_held_document_waits_for_the_choice finds one copy gone.
    kept = _put_away(family, realm_id, token, team if take == "local" else mine)
    if take == "remote":
        store.write(token, team)
    baseline = read_document_baseline(family, realm_id)
    baseline[family.baseline_key(token)] = document_hash(family, team)
    write_document_baseline(family, realm_id, baseline)
    family.conflict_path(realm_id, token).unlink(missing_ok=True)
    return kept


def _put_away(family: DocumentFamily, realm_id: str, token: str, raw: bytes | None) -> str | None:
    if raw is None:
        return None
    stamp = now().astimezone(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
    path = family.conflict_dir(realm_id).with_name(f"{family.noun}_not_chosen") / token / f"{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, raw)
    return path.relative_to(roots.store_root()).as_posix()
