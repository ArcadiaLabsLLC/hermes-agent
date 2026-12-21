"""The work library contract: SCHEDULER (plan §2, stage B1).

Killing mutation: ``Reason`` drops ``already_taken`` → ``test_reasons_cover_writer_refusals`` red.
"""

from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path

import pytest

from agent_runtime.work import scheduler
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work import Trigger, TriggerKind

WORK_STORE = Path(scheduler.__file__).parent


def _reason_names(path: Path) -> set[str]:
    """Every ``Reason.<NAME>`` the module's AST reads."""

    return {node.attr for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "Reason"}


def test_reasons_cover_writer_refusals():
    """Every refusal the writer, engine and executor raise, and every plan §2 wire word, is one ``Reason``."""

    used = set().union(*(_reason_names(path) for path in sorted(WORK_STORE.glob("*.py"))))
    assert {"ALREADY_TAKEN", "ROW_GONE", "PUSH_CONTENDED"} <= used  # positive control: the walk sees the writer
    assert used - set(Reason.__members__) == set()
    plan_words = {
        "row_gone", "already_taken", "not_claimant", "id_exists", "push_contended", "slot_unbound", "grammar_invalid",
        "executor_busy", "persona_unavailable", "cap_reached", "drain_begun", "door_unbound", "worktree_failed",
        "schedule_invalid",
    }
    assert plan_words - {r.value for r in Reason} == set()
    assert {r.value for r in scheduler.REFUSALS} >= {"cap_reached", "drain_begun", "schedule_invalid"}


def test_old_work_reasons_kept():
    assert [r.value for r in list(Reason)[:6]] == [
        "invalid_request", "work_owner_changed", "work_unavailable", "idempotency_conflict", "scope_denied",
        "work_outcome_unknown"]


@pytest.mark.parametrize("build", [
    lambda: Trigger.every(0),
    lambda: Trigger.at_utc(datetime(2026, 10, 18, 12)),  # naive
    lambda: Trigger.when_idle(""),
    lambda: Trigger(TriggerKind.WHEN_IDLE, root="r", settle_ticks=0),
])
def test_malformed_trigger_is_schedule_invalid(build):
    with pytest.raises(WorkRefused) as refused:
        build()
    assert refused.value.reason is Reason.SCHEDULE_INVALID

