"""The work library contracts: EXECUTOR and SCHEDULER (plan §2, stage B1).

Killing mutation: ``Reason`` drops ``already_taken`` → ``test_reasons_cover_writer_refusals`` red.
"""

from __future__ import annotations

import ast
import inspect
from datetime import datetime
from pathlib import Path

import pytest

from agent_runtime.work import executor, scheduler
from agent_runtime.work import PersonaTurnExecutor
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work import Trigger, TriggerKind

from tests.agent_runtime.work_store.contract_fakes import FakeExecutor

WORK_STORE = Path(executor.__file__).parent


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
    assert {r.value for r in executor.REFUSALS | scheduler.REFUSALS} >= {
        "executor_busy", "persona_unavailable", "cap_reached", "drain_begun", "door_unbound", "schedule_invalid"}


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


def _public(protocol: type) -> dict[str, inspect.Signature]:
    return {name: inspect.signature(fn) for name, fn in vars(protocol).items()
            if callable(fn) and not name.startswith("_")}


@pytest.mark.parametrize(("protocol", "impl"), [
    (executor.Executor, FakeExecutor),
    (executor.Executor, PersonaTurnExecutor),
])
def test_fakes_and_production_match_the_contracts(protocol, impl):
    """Each implementation carries every contract method with the contract's parameter names and kinds."""

    expected = _public(protocol)
    assert expected, "positive control: the protocol has methods"
    for name, sig in expected.items():
        got = inspect.signature(getattr(impl, name))
        assert [(p.name, p.kind) for p in got.parameters.values()] == \
            [(p.name, p.kind) for p in sig.parameters.values()], name
