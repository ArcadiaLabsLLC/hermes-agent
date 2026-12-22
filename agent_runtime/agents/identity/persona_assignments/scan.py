"""The decode of one stored instance row, and whole-roster reads that must say what they could not read: the scan results
(``PersonaInstanceScan``), the typed refusal an arm
spends when rows are unreadable, the process-wide unreadable-row ledger, and the
session-presence probe the chat-binding repair reads.
"""

from __future__ import annotations


import json
from pathlib import Path
from typing import Any, NamedTuple

from agent_runtime.agents.locations import persona_instance_path
from agent_runtime.vocabulary import PersonaInstance, from_jsonable
from agent_runtime.agents.identity.persona_assignments.vocabulary import PERSONA_ROWS_UNREADABLE

__layer__ = "stores"

__all__ = [
    "PersonaInstanceScan",
    "decode_stored_instance",
    "read_instance_row",
    "PersonaScanRefusal",
]


def decode_stored_instance(raw: dict[str, Any]) -> PersonaInstance:
    """THE decode of one stored row; ``get`` and ``scan_all`` both go through it."""
    return from_jsonable(PersonaInstance, raw)


def read_instance_row(path: Path) -> PersonaInstance:
    """Decode a live or archived file. A misfiled row cannot vouch for either identity."""
    row = decode_stored_instance(json.loads(path.read_text(encoding="utf-8")))
    if not row.id or not row.persona_id or path.name != persona_instance_path(row.id).name:
        raise ValueError("Incomplete or mismatched instance identity")
    return row


class PersonaInstanceScan(NamedTuple):
    """What a persona-instance scan FOUND, beside what it could not read.

    The second field is the whole point, and it is the same law
    :class:`~.office_store.ActorScan` states one subsystem over: the two facts
    have to travel TOGETHER, because any seam that carries only the rows
    re-opens the hole at that seam.

    ``PersonaInstanceStore.list_all`` has always skipped a file it could not
    decode and returned the rest, so every reader downstream received a SHORTER
    world that described itself as complete. For a projection that is a wrong
    number. For the arms that DECIDE on it, it is a delete: the steering repair
    computes ``live_ids`` from this list and strips every child edge pointing at
    a row that is merely unreadable, and the retire path's backlink release
    claims to have released EVERY child while never having seen one of them.
    """

    instances: list[PersonaInstance]
    #: How many ``*.json`` rows in the instances directory existed and did not
    #: decode. NEVER folded into ``instances`` and never silently zero.
    unreadable: int


class PersonaScanRefusal(NamedTuple):
    """One persona-lane arm refusing rather than deciding on a short list.

    Returned (never raised) by the REPORT-shaped arms — the repair sweeps, whose
    contract is already "here is what I did and what I held". The raising arms
    carry the same fact as a typed error instead; both spell the reason with
    :data:`PERSONA_ROWS_UNREADABLE`, minted below, so the operator reads one
    word for one condition however it reached them.
    """

    scope: str
    unreadable: int
    reason: str = PERSONA_ROWS_UNREADABLE

    @classmethod
    def for_scan(cls, scope: str, unreadable: int) -> PersonaScanRefusal | None:
        """THE mint. ``None`` means the world was fully readable — so an arm can
        neither report a refusal it did not earn nor default-construct one that
        swallows the count."""

        if not unreadable:
            return None
        return cls(scope=scope, unreadable=int(unreadable))

    def as_dict(self) -> dict[str, Any]:
        return {"scope": self.scope, "reason": self.reason, "unreadable": self.unreadable}
