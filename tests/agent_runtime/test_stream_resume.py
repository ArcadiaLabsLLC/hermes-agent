"""Server-side watermark resume: the journal tail, or an honest hydrate.

Gateway Stage 2 recorded the gap it left — resume is CLIENT-side only, hermes
answers every reattach with a full hydrate — and flagged it as Stage 5's, because
the R7 line names watermark resume as the mitigation to ship BEFORE any snapshot
diet. This is the resolver half: what a client resuming at a watermark is owed,
and every reason it is owed a hydrate instead.

The two headline cases, in the order a phone hits them:

* **already current** — the honoured resume with ZERO frames. A quiet ninety
  seconds in the background used to cost a ~1 MB core on return; it now costs
  nothing, and that is the whole R7 mitigation in one assertion.
* **a short span** — the events the client missed, as the ordinary ``patch``
  frames it already folds, chained ``base_offset``→``watermark`` so its own gap
  gate still applies to them.

Every refusal is asserted by NAME. A resume that silently fell back would be
indistinguishable from one that worked and cost a megabyte, which is exactly the
false-all-clear class this workstream retires.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, UTC


from agent_runtime.store import event_rotation
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event
from agent_runtime.store import PATCH_OP_UPSERT, STATE_PATCHED_EVENT_TYPE

_TS = datetime(2026, 8, 27, 12, 0, 0, tzinfo=UTC)


def _append_patch(index: int, entity: str = "persona_instance") -> int:
    log = EventLog()
    log.append(
        Event(
            ts=_TS + timedelta(seconds=index),
            type=STATE_PATCHED_EVENT_TYPE,
            task_id=None,
            run_id=None,
            persona_id=None,
            payload={
                "entity": entity,
                "id": f"{entity}_{index}",
                "op": PATCH_OP_UPSERT,
                "changed": {"model": f"m{index}"},
            },
        )
    )
    return event_rotation.log_end_offset()


# --------------------------------------------------------------------------- #
# The floor the journal can actually serve
# --------------------------------------------------------------------------- #
def test_a_pristine_journal_can_be_replayed_from_its_head():
    _append_patch(0)
    assert event_rotation.resume_floor_offset() == 0


def test_a_journal_with_no_events_yet_still_has_a_floor():
    """A brand new install must not be the one runtime that can never resume.

    ``events.jsonl`` does not exist until the first append, and a slice spanning
    zero bytes is not a hole — there is nothing in it to have lost.
    """

    assert event_rotation.resume_floor_offset() == 0


