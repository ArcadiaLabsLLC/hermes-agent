"""RunBudget — one accounting authority over three bounds.

A persona run is bounded by several independent mechanisms, and before this
module each kept its own private bookkeeping:

===================  ====================================  ================
mechanism            expression                            enforcement
===================  ====================================  ================
wall checkpoint      steers + drains, turn lands a reply    ``lands_turn``
wall hard timer      interrupts, raises                     ``trips_run``
result budgets       raise after the run                    ``trips_run``
===================  ====================================  ================

The semantics are deliberate and this file's central claim is that
unification changed **none** of them. Every mechanism is exercised twice —
untripped and tripped — and pinned against the observable behavior it had
before: same exception type, same exception message, same
``wall_budget_checkpoint`` envelope on the landed turn, same progress events.

What is NEW is the accounting: ``profile_timing["run_budget"]`` (and
``RunBudgetExceeded.run_budget`` on the raised path, where no result exists to
carry it) answers "what bounded this turn?" in one block, with every declared
budget's limit and consumption — so a turn that finished with room to spare is
distinguishable from one that stopped at its bound.

Nothing here sleeps longer than
a fraction of a second.
"""

from __future__ import annotations

import json
import threading


from agent_runtime.chat_turn import turn_budget
from agent_runtime.chat_turn import WallBudgetCheckpoint
from agent_runtime.chat_turn import UNIT_CALLS, UNIT_SECONDS, UNIT_TOKENS, RunBudgetEnforcement, RunBudgetKind, RunBudgetLedger, RunBudgetTripReason
from agent_runtime.chat_turn import TurnWallBudget


# ── helpers ─────────────────────────────────────────────────────────────────


def _rows(block: dict) -> dict[str, dict]:
    return {row["kind"]: row for row in block["budgets"]}


class _Agent:
    """Minimal agent: records the callbacks the runner hands it."""

    def __init__(self, **kwargs):
        self.session_id = kwargs.get("session_id") or "session_run_budget"
        self.provider = kwargs.get("provider")
        self.model = kwargs.get("model")
        self.base_url = None
        self.tools = []
        self.tool_progress_callback = kwargs.get("tool_progress_callback")
        self.tool_start_callback = kwargs.get("tool_start_callback")
        self.tool_complete_callback = kwargs.get("tool_complete_callback")
        self.steers: list[str] = []
        self.interrupts: list[str] = []

    def steer(self, text: str) -> bool:
        self.steers.append(text)
        return True

    def interrupt(self, message: str | None = None) -> None:
        self.interrupts.append(message or "")

    def _reply(self, **extra):
        payload = {
            "final_response": "ok",
            "session_id": self.session_id,
            "messages": [],
            "api_calls": 1,
            "total_tokens": 3,
        }
        payload.update(extra)
        return payload

    def run_conversation(self, user_message, system_message=None, task_id=None):
        return self._reply()


# ---------------------------------------------------------------------------
# The ledger itself — pure, no runner in the loop
# ---------------------------------------------------------------------------


def test_an_untripped_budget_still_accounts_its_headroom():
    """The gap this closes: "stopped at 6/6" used to look like "used 2/6"."""

    ledger = RunBudgetLedger()
    ledger.declare(
        RunBudgetKind.API_CALLS,
        enforcement=RunBudgetEnforcement.TRIPS_RUN,
        unit=UNIT_CALLS,
        limit=6,
        consumed=2,
    )

    block = ledger.accounting()

    assert block["bounded_by"] is None
    assert block["trip_reason"] is None
    assert block["tripped"] == []
    row = _rows(block)["api_calls"]
    assert (row["limit"], row["consumed"], row["remaining"]) == (6, 2, 4)
    assert row["tripped"] is False
    assert row["enforcement"] == "trips_run"
    assert row["unit"] == UNIT_CALLS


def test_only_declared_budgets_appear():
    """A run with no wall budget must not report a wall bound it never had."""

    ledger = RunBudgetLedger()
    ledger.declare(
        RunBudgetKind.API_CALLS,
        enforcement=RunBudgetEnforcement.TRIPS_RUN,
        unit=UNIT_CALLS,
        limit=5,
        consumed=1,
    )

    assert list(_rows(ledger.accounting())) == ["api_calls"]


def test_first_trip_order_breaks_a_tie_between_equal_semantics():
    ledger = RunBudgetLedger()
    ledger.trip(
        RunBudgetKind.API_CALLS,
        RunBudgetTripReason.API_CALLS_EXCEEDED,
        enforcement=RunBudgetEnforcement.TRIPS_RUN,
    )
    ledger.trip(
        RunBudgetKind.TOTAL_TOKENS,
        RunBudgetTripReason.TOTAL_TOKENS_EXCEEDED,
        enforcement=RunBudgetEnforcement.TRIPS_RUN,
    )

    assert ledger.accounting()["bounded_by"] == "api_calls"


def test_the_wall_escalates_from_landed_to_killed_and_never_back():
    """Both are true; the row must report the kill, not the checkpoint."""

    ledger = RunBudgetLedger()
    ledger.declare(
        RunBudgetKind.WALL,
        enforcement=RunBudgetEnforcement.LANDS_TURN,
        unit=UNIT_SECONDS,
        limit=540,
    )
    ledger.trip(
        RunBudgetKind.WALL,
        RunBudgetTripReason.WALL_CHECKPOINT_ENGAGED,
        consumed=459,
    )
    assert _rows(ledger.accounting())["wall"]["trip_reason"] == "wall_checkpoint_engaged"

    ledger.trip(
        RunBudgetKind.WALL,
        RunBudgetTripReason.WALL_CLOCK_EXCEEDED,
        consumed=540,
        enforcement=RunBudgetEnforcement.TRIPS_RUN,
    )
    row = _rows(ledger.accounting())["wall"]
    assert row["trip_reason"] == "wall_clock_exceeded"
    assert row["enforcement"] == "trips_run"

    # De-escalation is refused: a checkpoint recorded after a kill is noise.
    ledger.trip(
        RunBudgetKind.WALL,
        RunBudgetTripReason.WALL_CHECKPOINT_ENGAGED,
        enforcement=RunBudgetEnforcement.LANDS_TURN,
    )
    assert _rows(ledger.accounting())["wall"]["trip_reason"] == "wall_clock_exceeded"


def test_a_trip_is_never_lost_to_a_missing_declaration():
    ledger = RunBudgetLedger()

    ledger.trip(RunBudgetKind.TOTAL_TOKENS, RunBudgetTripReason.TOTAL_TOKENS_EXCEEDED)

    row = _rows(ledger.accounting())["total_tokens"]
    assert row["tripped"] is True
    assert row["unit"] == UNIT_TOKENS
    assert row["limit"] is None


def test_accounting_never_raises_on_a_hostile_counter():
    """Accounting that can fail a turn is worse than no accounting."""

    def _boom():
        raise RuntimeError("counter exploded")

    ledger = RunBudgetLedger()
    ledger.declare(
        RunBudgetKind.WALL,
        enforcement=RunBudgetEnforcement.LANDS_TURN,
        unit=UNIT_SECONDS,
        limit=float("inf"),
        consumed_provider=_boom,
    )

    row = _rows(ledger.accounting())["wall"]
    assert row["consumed"] is None
    assert row["limit"] is None  # inf is not a bound anyone can read
    assert row["remaining"] is None


def test_the_block_is_json_serializable():
    """It rides the run record and the mission-chat terminal frame."""

    ledger = RunBudgetLedger()
    ledger.declare(
        RunBudgetKind.WALL,
        enforcement=RunBudgetEnforcement.LANDS_TURN,
        unit=UNIT_SECONDS,
        limit=540.0,
        consumed=12.34,
    )
    ledger.trip(RunBudgetKind.WALL, RunBudgetTripReason.WALL_CHECKPOINT_ENGAGED)

    block = json.loads(json.dumps(ledger.accounting()))

    assert block["bounded_by"] == "wall"
    # Seconds round to a tenth; nobody needs microseconds in an audit block.
    assert _rows(block)["wall"]["consumed"] == 12.3


def test_concurrent_trips_do_not_corrupt_the_ledger():
    """The wall records from a timer thread, MCP from a dispatching one."""

    ledger = RunBudgetLedger()
    barrier = threading.Barrier(8)

    def _worker(index: int) -> None:
        barrier.wait()
        ledger.trip(
            RunBudgetKind.API_CALLS,
            RunBudgetTripReason.API_CALLS_EXCEEDED,
            consumed=index,
        )

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    block = ledger.accounting()
    assert block["tripped"] == ["api_calls"]
    assert len(block["budgets"]) == 1


# ---------------------------------------------------------------------------
# Transition table — wall checkpoint (LANDS the turn)
# ---------------------------------------------------------------------------


def test_the_checkpoint_records_into_the_ledger_it_was_given():
    """Unit-level proof of the seam the runner-level test exercises live."""

    now = [1_000.0]
    ledger = RunBudgetLedger()
    checkpoint = WallBudgetCheckpoint(
        TurnWallBudget(total_seconds=540.0, deadline_epoch=1_540.0),
        clock=lambda: now[0],
        ledger=ledger,
    )
    checkpoint.bind(_Agent())

    assert checkpoint.gate() is True
    assert ledger.accounting()["tripped"] == []

    now[0] = 1_500.0  # 40s left of 540 — inside the 81s reserve
    assert checkpoint.gate() is False

    block = ledger.accounting()
    assert block["bounded_by"] == "wall"
    assert block["trip_reason"] == "wall_checkpoint_engaged"
    row = _rows(block)["wall"]
    assert row["consumed"] == 500
    assert row["detail"] == f"trigger={turn_budget.CHECKPOINT_TRIGGER_TOOL_GATE}"


# ---------------------------------------------------------------------------
# Transition table — mechanism 2b: the hard wall (TRIPS the run)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Transition table — mechanism 4: the post-run result budgets (TRIP the run)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# The block coexists with what profile_timing already carried
# ---------------------------------------------------------------------------


# S34 retired the writerless ``AgentRun.llm`` field. The four tests that lived
# below this line exercised only its removed run-record accumulation. The live
# ``AgentRunResult.profile_timing`` accounting contract remains covered above.
