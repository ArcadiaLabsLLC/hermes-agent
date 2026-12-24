"""The retired-instance archive layout: the ``*_retire`` batch directories, the
per-id tombstone path inside them, and the move that puts a live row into a batch.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from hermes_time import now

from agent_runtime.agents.locations import persona_instance_path, persona_instances_archive_dir
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents.identity.persona_assignments.steering import _release_parent_references

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "REPLICA_RETIRE_BATCH_SUFFIX",
    "RETIRED",
    "_archive_instance_row",
    "_retire_archive_batches",
    "_retired_persona_instance_archive_path",
    "new_retire_batch_dir",
]

#: The suffix that marks a batch directory as retirement tombstones.
_RETIRE_BATCH_SUFFIX = "_retire"
#: And one of agents the realm's sync removed: such a retire has no receipt, its batch says who did it.
REPLICA_RETIRE_BATCH_SUFFIX = "_replica_retire"
#: What ``persona_instance.listing_changed`` says of a removal.
RETIRED = "retired"


def new_retire_batch_dir() -> Path:
    """The batch directory THIS retire archives into: ``<archive>/<utc ts>_retire``."""
    return persona_instances_archive_dir() / f"{now().strftime('%Y%m%dT%H%M%SZ')}{_RETIRE_BATCH_SUFFIX}"


def _retire_archive_batches() -> list[Path]:
    """Newest-first ``*_retire`` batch directories under the instance archive.

    THE selection rule for retirement tombstones, in one place: only ``*_retire``
    batches are tombstones. Reconcile/prune archives answer different lifecycle
    questions and must not make a future legitimate mint impossible. Both the
    per-id probe (:func:`_retired_persona_instance_archive_path`) and the
    whole-archive listing (``retired_ids.retired_persona_instance_ids``) read the
    archive through this, so a second, subtly different notion of "retired" cannot
    be born by one of them widening its glob.
    """
    archive_root = persona_instances_archive_dir()
    if not archive_root.exists():
        return []
    return sorted(
        (
            candidate
            for candidate in archive_root.iterdir()
            if candidate.is_dir() and candidate.name.endswith(_RETIRE_BATCH_SUFFIX)
        ),
        key=lambda candidate: candidate.name,
        reverse=True,
    )


def _retired_persona_instance_archive_path(
    persona_instance_id: str,
) -> Path | None:
    """Newest explicit-retire archive row for ``persona_instance_id``.

    Exact child paths avoid treating the instance id as a glob.
    """
    for archive_dir in _retire_archive_batches():
        candidate = archive_dir / f"{persona_instance_id}.json"
        if candidate.is_file():
            return candidate
    return None


def _archive_instance_row(store: PersonaInstanceStore, instance: PersonaInstance, archive_dir: Path) -> Path | None:
    """Move the instance's row file into ``archive_dir`` (archive-never-delete).
    Returns the archived path, or ``None`` when the live row is already gone. The caller tells the lists
    (``store.listing_changed`` with :data:`RETIRED`) once the removal's record is written: who hears it reads that."""
    source = persona_instance_path(instance.id)
    if not source.exists():
        return None
    _release_parent_references(store, instance.id)
    archive_dir.mkdir(parents=True, exist_ok=True)
    target = archive_dir / source.name
    shutil.move(str(source), str(target))
    return target
