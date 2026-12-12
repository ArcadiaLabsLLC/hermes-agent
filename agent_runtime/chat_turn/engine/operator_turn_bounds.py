"""The operator turn's declared bounds before its agent exists: the wall-clock checkpoint (and the wall row
on the run's ledger) and the MCP admission with its call budget and release.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import time

import agent_runtime.chat_turn.engine.turn_budget as turn_budget
from agent_runtime.chat_turn.engine.run_budget import UNIT_CALLS, UNIT_SECONDS, RunBudgetEnforcement, RunBudgetKind, RunBudgetLedger
from agent_runtime.vocabulary import positive_float, positive_int
from agent_runtime.chat_turn.engine.profile_runner.budget import WallBudgetCheckpoint, _ToolBudgetGuard
from agent_runtime.chat_turn.engine.profile_runner.errors import _NO_WALL_BUDGET_SECONDS

if TYPE_CHECKING:
    from agent_runtime.chat_turn.engine.operator_turn_policy import OperatorTurn

__layer__ = "lanes"

__all__ = ["arm_wall_checkpoint", "admit_mcp"]


def arm_wall_checkpoint(turn: OperatorTurn, ledger: RunBudgetLedger) -> None:
    request = turn.request
    turn.budget_guard = _ToolBudgetGuard(ledger=ledger)
    # Wall-clock checkpoint. Built even when the run carries no wall
    # budget (deadline in the far future ⇒ it never engages) so the
    # tool-start gate below has one unconditional shape. The clock
    # starts HERE — agent construction and the resident-registry probe
    # are on the turn's wall, so the countdown the agent sees must
    # include them.
    turn.wall_checkpoint = WallBudgetCheckpoint(
        turn_budget.TurnWallBudget(
            total_seconds=positive_float(request.max_wall_seconds) or _NO_WALL_BUDGET_SECONDS,
            deadline_epoch=time.time()
            + (positive_float(request.max_wall_seconds) or _NO_WALL_BUDGET_SECONDS),
            checkpoint_after_seconds=request.qa_checkpoint_after_seconds,
        ),
        progress_callback=request.progress_callback,
        ledger=ledger,
    )
    turn.budget_guard.wall_checkpoint = turn.wall_checkpoint
    # Declared only for a run that HAS a wall budget — the stand-in
    # above exists to give the tool-start gate one unconditional shape,
    # and accounting a 115-year "limit" would be a bound nobody has.
    if positive_float(request.max_wall_seconds) is not None:
        ledger.declare(
            RunBudgetKind.WALL,
            enforcement=RunBudgetEnforcement.LANDS_TURN,
            unit=UNIT_SECONDS,
            limit=turn.wall_checkpoint.budget.total_seconds,
            consumed_provider=turn.wall_checkpoint.consumed_seconds,
        )


def admit_mcp(turn: OperatorTurn, ledger: RunBudgetLedger) -> None:
    # MCP admission. Inside persona_profile_context (so HERMES_HOME
    # already points at the persona's own profile) and before agent
    # construction (so the admitted tools exist in the registry by the
    # time the factory resolves tool definitions). Bounded and
    # non-raising: a capability probe must never be able to fail a turn,
    # so every degradation comes back as a typed row and the turn
    # continues on the fallback lane.
    request = turn.request
    # A turn admits twice when its session is built (the build, then the turn on the engine): the
    # second finds the scope the first registered, and the turn's record keeps that it paid for one.
    registered_before = turn.timing.get("mcp_admission_reused") == 0
    turn.admission_outcome = turn.runner._admit_mcp_servers(request, turn.timing, ledger=ledger)
    if registered_before:
        turn.timing["mcp_admission_reused"] = 0
    turn.admitted_servers = turn.admission_outcome.admitted if turn.admission_outcome else ()
    if not turn.admitted_servers:
        return
    # Declared only for a run that actually got MCP tools: a run with
    # nothing admitted has no MCP calls to bound. The MCP meter is
    # its own authority for the count, so the ledger READS it rather
    # than keeping a second tally that could disagree with the one
    # the refusal itself used.
    call_budget = getattr(turn.admission_outcome, "call_budget", None)
    ledger.declare(
        RunBudgetKind.MCP_CALLS,
        enforcement=RunBudgetEnforcement.REFUSES_CALL,
        unit=UNIT_CALLS,
        limit=(
            getattr(call_budget, "limit", None)
            if call_budget is not None
            else positive_int(
                getattr(request.mcp_admission, "max_tool_calls_per_run", None)
            )
        ),
        consumed=0 if call_budget is None else None,
        consumed_provider=(
            None
            if call_budget is None
            else lambda: (call_budget.snapshot() or {}).get("spent")
        ),
    )
    if call_budget is not None:
        # Names this run to the metered handlers its tool threads call (S5): a
        # concurrent run of the same MCP scope charges its own binding, not this one.
        from agent_runtime.mcp import run_call_budget_scope

        turn.mcp_scope.enter_context(run_call_budget_scope(call_budget))
    turn.mcp_scope.callback(
        turn.runner._release_mcp_admission,
        request,
        turn.admitted_servers,
        turn.timing,
        budget=call_budget,
    )

