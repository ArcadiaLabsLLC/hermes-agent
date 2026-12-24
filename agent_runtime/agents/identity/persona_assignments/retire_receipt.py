"""The retire receipt: where a retire's outcome is persisted beside its tombstone,
the best-effort write that puts it there, and the never-raising read that a replay
answers from (H-H5).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.agents.identity.persona_assignments.retired_ids import retired_instance_archive_path
from agent_runtime.agents.identity.actor_words import REALM_SYNC_ACTOR
from agent_runtime.agents.identity.persona_assignments.retire_archive import REPLICA_RETIRE_BATCH_SUFFIX

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "RETIRE_RECEIPTS_DIRNAME",
    "_write_retire_receipt",
    "read_retire_receipt",
    "removal_actor",
    "retire_receipt_path",
]


#: The retire receipt subdirectory inside a ``*_retire`` batch. A SUBDIRECTORY
#: and never a sibling file, because every ``*.json`` FILE directly inside a
#: batch is read as a tombstone by ``retired_ids.retired_persona_instance_ids`` —
#: it takes ``row.stem`` as the instance id — so a receipt written beside the row
#: would mint a phantom retired id and the retirement predicate would start
#: refusing legitimate mints for an agent that never existed. ``iterdir`` skips
#: directories and the per-id probe asks for an exact child, so this name is
#: invisible to both by construction rather than by their remembering to skip it.
RETIRE_RECEIPTS_DIRNAME = "receipts"


def retire_receipt_path(archive_dir: Path, persona_instance_id: str) -> Path:
    """Where THIS retire's receipt lives — the one layout authority, both ways.

    Spent by the writer (:func:`_write_retire_receipt`) and by the reader
    (:func:`read_retire_receipt`), so the batch layout is stated once. See
    :data:`RETIRE_RECEIPTS_DIRNAME` for why it is a subdirectory.
    """

    return archive_dir / RETIRE_RECEIPTS_DIRNAME / f"{persona_instance_id}.json"


def _write_retire_receipt(
    store: PersonaInstanceStore, archive_dir: Path, result: dict[str, Any]
) -> dict[str, Any]:
    """Persist THIS retire's outcome beside its tombstone (H-H5).

    The office half is the part of a retire that only ever existed on the
    ack. ``archived_actor_keys`` survived a lost ack because the archive can
    be re-read; ``office_archive_failures`` did not, so a replay answered the
    positive-claim shape — the empty list — for a first attempt that had
    actually failed to take a desk off the canvas, and the operator whose ack
    went missing was told the opposite of what happened. The create has had a
    receipt for this reason since S4; this is the retire's.

    BEST-EFFORT AND SAID, never best-effort and silent. The retirement is
    already durable when this runs — refusing it because a receipt would not
    write would fail a retire that has succeeded — but a failed write is
    reported on the ack (``retire_receipt_path: None`` plus
    ``retire_receipt_error``), because "a best-effort lane discarded its
    outcome" is the exact class this repo has already paid for three times
    and the fourth instance is not going to be one written by the fix for the
    third.

    ``retire_receipt_path`` is present on every fresh ack, ``None`` when
    nothing was written — one shape, so a client never reads an absent key as
    "yes, it was recorded".
    """

    path = retire_receipt_path(archive_dir, result["persona_instance_id"])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_json_write(path, {"retired_at": _wall_clock(), **result}, indent=2, sort_keys=True)
    except Exception as exc:  # the retirement is already durable
        logging.getLogger(__name__).warning(
            "retire receipt write failed for %s",
            result["persona_instance_id"],
            exc_info=True,
        )
        return {
            "retire_receipt_path": None,
            "retire_receipt_error": f"{type(exc).__name__}: {exc}",
        }
    return {"retire_receipt_path": str(path)}


def _wall_clock() -> str:
    """The wall clock a retire ran at. Not derivable from the batch directory name
    by a reader that should not have to parse a path to learn a time."""
    return now().isoformat(timespec="microseconds").replace("+00:00", "Z")


def read_retire_receipt(
    store: PersonaInstanceStore, persona_instance_id: str | None
) -> dict[str, Any] | None:
    """The recorded outcome of the retire that archived this id, or ``None``.

    ``None`` for every answer that is not a receipt: no tombstone, a retire
    from before receipts existed, an unreadable file. NEVER RAISES — every
    caller is on a lane whose whole point is to answer a client that already
    lost its ack, and a traceback there would cost the answer as well as the
    receipt.

    The absence is INFORMATION, not a gap to paper over: it says the first
    attempt's per-actor failures are unrecoverable, which is exactly what was
    true of every retire before H-H5 and is what the replay reports instead
    of inventing an empty list.
    """

    tombstone = retired_instance_archive_path(store, persona_instance_id)
    if tombstone is None:
        return None
    instance_id = safe_assignment_token(persona_instance_id)
    if not instance_id:
        return None
    try:
        raw = json.loads(
            retire_receipt_path(tombstone.parent, instance_id).read_text(
                encoding="utf-8"
            )
        )
    except Exception:  # absent, unreadable, or not JSON
        return None
    return raw if isinstance(raw, dict) else None


def removal_actor(store: PersonaInstanceStore, persona_instance_id: str | None) -> str | None:
    """Who removed this agent, as the removal recorded it (``actor_words``); ``None`` where nothing was recorded."""

    tombstone = retired_instance_archive_path(store, persona_instance_id)
    if tombstone is not None and tombstone.parent.name.endswith(REPLICA_RETIRE_BATCH_SUFFIX):
        return REALM_SYNC_ACTOR
    actor = (read_retire_receipt(store, persona_instance_id) or {}).get("requested_by")
    return actor if isinstance(actor, str) and actor else None
