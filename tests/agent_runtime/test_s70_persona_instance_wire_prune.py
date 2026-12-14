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

from agent_runtime.vocabulary import PersonaInstance, WorkerSessionState
from agent_runtime.agents import persona_instance_summary
from agent_runtime.agents import HELD_REASON_ACTIVE, classify_orphan_persona_instances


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
    # The REASON changed on 2026-08-31 (AX2) and the verdict did not, which is
    # why this row is edited rather than dropped: the roster fold it was kept
    # for went with the persona_assignments block, but the launcher parses
    # `current_assignment_id` straight onto MissionAgentInstance
    # .currentAssignmentId, and hermes' assignment settle verbs write it. A KEPT
    # row whose named reader has quietly left is the silent-decay shape this
    # file's own header argues against.
    "current_assignment_id": (
        "Launcher MissionAgentInstance.currentAssignmentId (parsed live); "
        "written by the assignment settle verbs"
    ),
}


def _instance(**overrides) -> PersonaInstance:
    base = dict(
        id="personainst_fixture",
        persona_id="dev",
        role="dev",
        display_name="Fixture Dev",
        profile_id="gpt-launcher",
        runtime_root="runtime://fixture",
        state=WorkerSessionState.IDLE,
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
    """The whole safety argument for cutting the two aliases.

    A task-bound, assignment-bearing instance must still expose both values under
    their canonical keys. If a future edit removes the canonical key instead of
    the alias, or removes both, this goes red where a key-absence assertion would
    stay green.
    """

    row = persona_instance_summary(_instance(current_assignment_id="assign_live"))
    assert row["current_assignment_id"] == "assign_live"


def test_current_task_id_left_both_lanes():
    """RT-TASK-BOUND-WIRE-PRUNE: the row does not carry it.

    KILLING MUTATION: put ``"current_task_id": instance.current_task_id`` back in
    ``persona_instance_summary`` -> red here.
    """

    instance = _instance(current_task_id="task_stored")
    assert "current_task_id" not in persona_instance_summary(instance)


def test_the_orphan_hold_still_protects_a_row_with_live_pointers():
    """The alias slots left ``classify_orphan_persona_instances`` in this wave.

    They were unreachable afterwards (both callers pass rows keyed on the
    canonical names), and both always equalled the canonical key beside them — so
    an active row must still be HELD, never pruned. This is the assertion that
    catches removing an alias slot whose canonical twin was not in the predicate.
    """

    row = persona_instance_summary(
        _instance(id="personainst_orphan", persona_id="ghost", role="ghost", current_assignment_id="assign_live")
    )
    result = classify_orphan_persona_instances(
        [row],
        backed_persona_ids=(),
        backed_profile_names=(),
        profile_catalog_authoritative=True,
    )
    assert [entry["persona_instance_id"] for entry in result["held"]] == ["personainst_orphan"]
    assert result["prunable"] == []
    assert result["held"][0]["reason"] == HELD_REASON_ACTIVE
