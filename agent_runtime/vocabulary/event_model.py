"""One event's record and the one cap on its payload, with the ruler that measures it."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from agent_runtime.vocabulary.serde import to_jsonable

__layer__ = "models"


# S57 (2026-08-01) removed ``RepoBundle`` (31 fields) with
# ``agent_runtime/repo_bundles.py``, the only module that ever constructed or
# decoded one. S52 had deleted every writer, S56 the four status projections that
# were the read side's only customer, and the checkpoint EntityClass row went
# with them; what was left was a typed row shape for a store no production code
# imported and no writer could fill. A model that only its own deleted store
# named is not a domain type, it is residue.


@dataclass(slots=True)
class Event:
    ts: datetime
    type: str
    task_id: str | None
    run_id: str | None
    persona_id: str | None
    payload: dict[str, Any] = field(default_factory=dict)
    # Session lineage for events that belong to a conversational (non-task)
    # persona chat turn. Task-run events leave this ``None`` and remain keyed on
    # ``task_id``; chat-turn tool/progress events set this so the snapshot trace
    # projection can surface them per chat session. Optional + trailing keeps the
    # JSONL envelope backward compatible: older event rows decode with ``None``.
    session_id: str | None = None
    # Canonical chat-turn identity: the turn key derived from the operator's
    # ``client_message_id``. This is THE reconciliation key clients use to match
    # a projected trace/conversation row to their locally streamed copy of the
    # same turn — it is minted once at the send boundary and never re-derived.
    # Task-run events leave this ``None`` (their identity is ``run_id``).
    turn_id: str | None = None


#: The one cap on an :class:`Event` payload, and :func:`payload_bytes` its one
#: ruler. Beside ``Event`` (lane L1) so a ``models`` module can size a payload
#: without reaching the EventLog store that enforces it.
EVENT_PAYLOAD_LIMIT_BYTES = 4096


def payload_bytes(value: Any) -> int:
    """The serialized byte size of ``value`` under the ONE encoding the payload
    cap is measured with (:meth:`EventLog.append`) — the cap and its ruler in one
    file, so a producer that sizes a payload ahead of the append (the patch
    lane's shrink ladder) can never measure it differently from the gate."""

    return len(json.dumps(to_jsonable(value), ensure_ascii=False).encode("utf-8"))
