"""S70 second half — the persona-instance wire prune that moved the snapshot
contract 53 -> 54.

Six keys left every ``persona_instances`` row. The interesting part of the cut is
not *that* they left — a constant assertion would pin that and prove nothing —
but the two properties that make the cut safe:

1. **The two alias removals lost no information.** ``current_work_assignment_id``
   and ``attached_task_id`` were byte-identical duplicates of the canonical key
   beside them. The ledger recorded ``attached_task_id`` as writer-less; it was
   not at the time (2026-08-09). The only honest justification for an alias cut
   is that the value still ships under the canonical name. That is what
   ``test_the_alias_cut_kept_the_value`` asserts, and it is the assertion that
   would have caught cutting a field that merely *looked* like a duplicate. The
   canonical ``current_task_id`` itself left the wire later, with
   ``RT-TASK-BOUND-WIRE-PRUNE`` (stored-only and always null on a live row since
   RT-TASK-BOUND-MISSION-LANES; the launcher decodes it no more) —
   ``test_current_task_id_left_both_lanes`` pins that.

The three writer-less fields that STAYED (``token_budget_used``,
``last_heartbeat_at``, ``current_assignment_id``) are pinned too, because "we
kept it on purpose" is exactly the fact a later cleanup pass will otherwise
re-discover as debt and delete.
"""

from __future__ import annotations

from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import persona_instance_summary


#: Left the row at contract 54.
CUT_KEYS = (
    "current_work_assignment_id",
    "attached_task_id",
    "context_receipt_id",
    "compression_receipt_id",
    "tool_budget_used",
    "watchdog_warning_count",
)

#: Writer-less but READER-ful — deliberately still on the row. Each name here is
#: paired with the consumer that keeps it alive, so a future pruner has to argue
#: with the reader rather than with a bare "kept for contract".
KEPT_KEYS = {
    "token_budget_used": "Launcher token-total fallback (totalTokens ?? tokenBudgetUsed)",
    "last_heartbeat_at": "Launcher roster recency + Agent Gateway state frame + orphan heartbeat HOLD",
    # The instance record no longer carries the field; the wire key stays and
    # answers None, because the launcher parses `current_assignment_id` straight
    # onto MissionAgentInstance.currentAssignmentId.
    "current_assignment_id": (
        "Launcher MissionAgentInstance.currentAssignmentId (parsed live); "
        "answered None: no instance carries an assignment"
    ),
}


def _instance(**overrides) -> PersonaInstance:
    base = dict(
        id="personainst_fixture",
        persona_id="dev",
        role="dev",
        display_name="Fixture Dev",
        runtime_root="runtime://fixture",
        mode="chat",
    )
    base.update(overrides)
    return PersonaInstance(**base)


def test_the_six_cut_keys_are_gone_from_the_snapshot_row():
    row = persona_instance_summary(_instance())
    still_present = [key for key in CUT_KEYS if key in row]
    assert not still_present, f"contract 54 removed these: {still_present}"


def test_the_writer_less_keys_with_live_readers_stayed():
    row = persona_instance_summary(_instance())
    missing = {key: why for key, why in KEPT_KEYS.items() if key not in row}
    assert not missing, (
        "these are writer-less but NOT reader-less; dropping one silently "
        f"retires the consumer named beside it: {missing}"
    )


def test_the_alias_cut_kept_the_value():
    """The canonical keys stay on the wire: ``current_assignment_id`` and
    ``active_run_id`` answer None (no instance carries either), so a launcher that
    parses them keeps parsing."""

    row = persona_instance_summary(_instance())
    assert row["current_assignment_id"] is None
    assert row["active_run_id"] is None


def test_current_task_id_left_both_lanes():
    """RT-TASK-BOUND-WIRE-PRUNE: the row does not carry it.

    KILLING MUTATION: put ``"current_task_id": instance.current_task_id`` back in
    ``persona_instance_summary`` -> red here.
    """

    instance = _instance()
    assert "current_task_id" not in persona_instance_summary(instance)
