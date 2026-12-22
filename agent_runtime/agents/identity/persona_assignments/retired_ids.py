"""Which instance ids are retired: the bulk retired-id set, the per-id tombstone
predicate (absence of a live row plus a ``*_retire`` archive row), the row a
retired instance had, read back from its tombstone, and whose the chat of an
instance that is gone is.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Iterator

from agent_runtime.agents.locations import agent_path
from agent_runtime.vocabulary import (
    PERSONA_INSTANCE_ID_PREFIX, InstanceKind, PersonaInstance, safe_assignment_token)
from agent_runtime.vocabulary import canonical_chat_instance_id
from agent_runtime.agents.identity.persona_assignments.retire_archive import (
    _retire_archive_batches,
    _retired_persona_instance_archive_path,
)

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "hidden_copy_agent",
    "holder_agent",
    "instance_resolves",
    "retired_instance_archive_path",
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
    from agent_runtime.agents.identity.persona_assignments.scan import decode_stored_instance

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


def hidden_copy_agent(holder_id: str | None) -> str | None:
    """The agent whose old hidden copy ``personainst_<persona>`` *holder_id* names; ``None`` for any other id, also of
    an agent there is no more. A chat held by that bare id is that agent's by construction (RT-FU-A-CHAT-OPENED-ON-AN-
    AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW). Asked only where no row is under the id: a profile's own channel keeps
    its row."""

    agent = (holder_id or "").removeprefix(PERSONA_INSTANCE_ID_PREFIX)
    if agent == holder_id or InstanceKind.of(holder_id or "", agent) is not InstanceKind.RESERVED_CHANNEL:
        return None
    # MUTATION: answer None and test_a_saved_chat_on_an_agents_bare_name_replaces_the_idle_instances_chat reddens.
    return agent if agent_path(agent).is_file() else None


def holder_agent(store: PersonaInstanceStore, holder_id: str | None) -> str | None:
    """The agent whose chat *holder_id* holds, THE one rule: its live row's, else its retirement archive's (D13), else
    the one its bare id names (:func:`hidden_copy_agent`). ``None`` when nobody can say. Raises ``OSError`` or
    ``ValueError`` for a row that does not read. Never the transcript's own ``persona_id``: the instance store stays
    the one authority for an instance's agent."""

    from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id

    if not holder_id:
        return None
    if (live := instance_for_id(holder_id, store.list_all())) is not None:
        return live[1].persona_id
    try:
        store.get(holder_id)  # the list leaves out a row that does not read
    except FileNotFoundError:
        pass
    if (retired := retired_instance_row(store, holder_id)) is not None:
        return retired.persona_id
    return hidden_copy_agent(holder_id)
