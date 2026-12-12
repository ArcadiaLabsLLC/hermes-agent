"""Which instance ids are retired: the bulk retired-id set, the per-id tombstone
predicate (absence of a live row plus a ``*_retire`` archive row), and the row a
retired instance had, read back from its tombstone.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Iterator

from agent_runtime.vocabulary import PersonaInstance, safe_assignment_token
from agent_runtime.agents.identity.persona_assignments.identity import canonical_chat_instance_id
from agent_runtime.agents.identity.persona_assignments.retire_archive import (
    _retire_archive_batches,
    _retired_persona_instance_archive_path,
)

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "instance_resolves",
    "retired_instance_archive_path",
    "retired_instance_ids",
    "retired_instance_row",
    "retired_persona_instance_ids",
]


def retired_persona_instance_ids() -> frozenset[str]:
    """Every instance id carrying a retirement tombstone, in ONE archive listing.

    The ARCHIVE half of the retirement predicate, for readers that must answer
    "was this id deliberately retired?" for MANY ids at once — a snapshot
    projection walking its sessions, say. The per-id probe
    (:func:`retired_instance_archive_path`) stays the predicate of record for a
    single target because it also composes the LIVE half (a live row always
    wins); a caller of this listing must supply that half itself, which the
    projection callers do by construction — they only ask after an id has
    already failed to resolve against the live roster they hold.

    Read once and memoized by the caller for the length of its build, never
    re-walked per row: the archive is ~one directory per retire, forever.

    NEVER RAISES. The listing is filesystem I/O over a store root that is
    routinely a flaky UNC share on this runtime; a reader that cannot see the
    archive cannot PROVE a retirement, so it reports the empty set (every id
    stays unresolved/anomalous — the loud, pre-fix posture) and logs.
    """
    try:
        return frozenset(_iter_archived_instance_ids())
    except OSError:
        logging.getLogger(__name__).warning(
            "persona-instance retirement archive listing failed; "
            "treating every instance as NOT retired",
            exc_info=True,
        )
        return frozenset()


def _iter_archived_instance_ids() -> Iterator[str]:
    """Each tombstone row's instance id: every ``*.json`` FILE directly inside a
    ``*_retire`` batch (receipts live in a subdirectory, so they never count)."""
    for archive_dir in _retire_archive_batches():
        for row in archive_dir.iterdir():
            if not (row.is_file() and row.suffix == ".json"):
                continue
            instance_id = safe_assignment_token(row.stem)
            if instance_id:
                yield instance_id


def retired_instance_ids(store: PersonaInstanceStore) -> frozenset[str]:
    """Every retired instance id, in one archive listing — the bulk reader's
    door to :func:`retired_persona_instance_ids` (see it for the contract and
    for why the LIVE half of the predicate is the caller's to supply)."""
    return retired_persona_instance_ids()


def retired_instance_archive_path(
    store: PersonaInstanceStore,
    persona_instance_id: str | None,
    *,
    persona_id: str | None = None,
) -> Path | None:
    """The retirement tombstone for *persona_instance_id*, or ``None``.

    THE read-only retirement predicate. Retirement is not a flag on a row —
    it is the ABSENCE of a live row PLUS the presence of a ``*_retire``
    archive — so every caller that needs the answer has to compose those two
    facts. Composing them inline at each site is how a second, subtly
    different retirement rule gets born (one that reads a reconcile/prune
    archive as a tombstone, say, and makes a legitimate future mint
    impossible), so the composition lives here and :meth:`open_chat` — the
    write chokepoint that refuses a retired placement — asks this same
    method instead of re-deriving it.

    It exists because ``open_chat`` answers the question only by RAISING,
    and by then a caller like ``mint_chat_root`` has
    already created a titled session row. A refusal decidable without
    writing anything must be decidable WITHOUT writing anything.

    Never creates, mutates, or resurrects a row. Pass ``persona_id`` to
    resolve a caller-supplied (or omitted) instance id through the same
    :func:`canonical_chat_instance_id` derivation ``open_chat`` uses;
    without it the id is taken as already canonical.

    NEVER RAISES for a storage failure. Both callers ask this before their
    first durable write, and the mint's caller handles exactly one typed
    error (:class:`RetiredPersonaInstanceError`) — so an ``OSError`` from a
    flaky/UNC store root escaping here would reach the operator as the
    untyped traceback this predicate exists to retire. A probe that cannot
    read the archive cannot PROVE retirement, so it reports ``None`` (the
    pre-flight's posture, now shared by construction) and logs; the write
    chokepoint ``open_chat`` still refuses a retired target, so failing open
    costs the litter, never the guarantee.
    """
    instance_id = (
        canonical_chat_instance_id(persona_id, persona_instance_id)
        if persona_id
        else safe_assignment_token(persona_instance_id)
    )
    if not instance_id or instance_resolves(store, instance_id):
        # A live row always wins: the archive is history, and an id carried by a
        # live placement is live — never a tombstone.
        return None
    try:
        return _retired_persona_instance_archive_path(instance_id)
    except OSError:
        # The tombstone probe is filesystem I/O (``exists`` / ``iterdir`` /
        # ``is_file``) over the archive root. Loud in the log, quiet in the
        # answer: a caller must not be handed a refusal the store never
        # actually proved, nor a traceback from a lane that has a typed
        # refusal contract.
        logging.getLogger(__name__).warning(
            "retirement tombstone probe failed for %s; "
            "treating the target as NOT retired",
            instance_id,
            exc_info=True,
        )
        return None


def instance_resolves(store: PersonaInstanceStore, instance_id: str) -> bool:
    """Whether the store can still reach a row for ``instance_id``. Broader than literal id
    membership on purpose: ``get`` also resolves the actor-token / legacy-alias drift the
    reconciler records (the flow-graph reap's keep side reads it too)."""
    try:
        store.get(instance_id)
    except Exception:
        return False
    return True


def retired_instance_row(
    store: PersonaInstanceStore,
    persona_instance_id: str | None,
) -> PersonaInstance | None:
    """The row a retired instance had when it retired, read from its tombstone, or ``None``.

    Review w1118a.56 D13 (row ``RT-FU-A-DELETED-INSTANCES-OLD-CHAT-OPENS-ON-ANOTHER-INSTANCE``):
    a chat whose instance was retired still belongs to that instance's AGENT, and
    the instance store (live row, else its archive) stays the one authority for
    which agent that is — never the transcript's own ``persona_id``. ``None`` for
    a live id (ask :meth:`PersonaInstanceStore.get`), an id that never retired,
    or an archive that cannot be read. Never creates, mutates or resurrects a row.
    """
    from agent_runtime.agents.identity.persona_assignments.store import decode_stored_instance

    archive = retired_instance_archive_path(store, persona_instance_id)
    if archive is None:
        return None
    try:
        return decode_stored_instance(json.loads(archive.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError):
        logging.getLogger(__name__).warning(
            "retired instance archive %s could not be read", archive, exc_info=True
        )
        return None
