"""The tombstone (archived-actor) fence for a local write.

A function over an ``OfficeStore`` (composition — the class binds it as a
method, so ``store.<name>(...)`` reads as a store method).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from agent_runtime.vocabulary import ActorArchived

if TYPE_CHECKING:
    from agent_runtime.office_store.store import OfficeStore

__layer__ = "stores"

__all__ = ["_guard_archived_actor"]


def _guard_archived_actor(
    store: OfficeStore,
    workspace_id: str,
    *,
    actor_key: str,
    persona_instance_id: str | None,
    archived_path: Path,
    resurrect: bool,
) -> None:
    """THE tombstone fence for ``upsert_actor`` (D1).

    Called only when there is NO live row, because a live row cannot be a
    resurrection whatever the ledger says about it.

    TWO pieces of evidence, either of which is enough. The archive COPY is
    the primary one; the ledger entry is kept beside it because the two can
    legitimately disagree — a realm-sync pull rewrites the surface without
    the archive file, and an archive file can be moved away by hand — and a
    fence that demanded both would be defeated by whichever half went
    missing first. That asymmetry is the whole live incident: the re-add
    cleared both, so by the time the retire replay looked, neither was left
    to prove the delete had ever happened.

    A method rather than an inline block: a fence with a NAME can be pinned
    by the source tests, reported on by the doctor, and neutralised on its
    own by a test isolating it. An inline block silently makes every such
    test measure two guards at once.
    """

    if resurrect:
        return
    archived_keys: list[str] = []
    try:
        archived_keys = list(store.get_surface(workspace_id).archived_actor_keys)
    except Exception:  # no surface is no ledger to consult
        archived_keys = []
    if not archived_path.exists() and actor_key not in archived_keys:
        return
    raise ActorArchived(
        f"actor_archived:{actor_key} was deleted on this server; drop the "
        "local row and place a new agent instead of re-adding this key "
        "(`harness office actor-restore`, or --resurrect, re-adds it "
        "deliberately)",
        safe_details={
            "actor_key": actor_key,
            "workspace_id": workspace_id,
            "persona_instance_id": persona_instance_id,
        },
    )
