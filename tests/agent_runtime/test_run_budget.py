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
import time

import pytest

from agent_runtime.chat_turn import turn_budget
from agent_runtime.chat_turn import AgentRunRequest, ProfileAgentRunner, RunBudgetExceeded, WallBudgetCheckpoint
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


def _sleeping_agent(seconds: float):
    class _Sleeper(_Agent):
        def run_conversation(self, user_message, system_message=None, task_id=None):
            time.sleep(seconds)
            return self._reply()

    return _Sleeper


def _request(**kwargs) -> AgentRunRequest:
    kwargs.setdefault("root_chat_session_id", "chat-run-budget")
    return AgentRunRequest(profile=None, user_message="hi", **kwargs)


def _run(agent_factory, **kwargs):
    return ProfileAgentRunner(agent_factory=agent_factory).run(_request(**kwargs))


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


def test_wall_untripped_completes_and_shows_remaining_wall():
    result = _run(_Agent, max_wall_seconds=120.0)

    block = result.profile_timing["run_budget"]
    assert block["bounded_by"] is None
    row = _rows(block)["wall"]
    assert row["limit"] == 120
    assert row["unit"] == UNIT_SECONDS
    assert row["enforcement"] == "lands_turn"
    assert row["tripped"] is False
    assert 0 <= row["consumed"] < 30


def test_a_run_without_a_wall_budget_declares_no_wall_bound():
    """The runner builds a stand-in checkpoint; it is not a bound anyone has."""

    result = _run(_Agent)

    assert "wall" not in _rows(result.profile_timing["run_budget"])


def test_wall_checkpoint_engaging_lands_the_turn_exactly_as_before(monkeypatch):
    # Reserve is normally >= 30s away, so the checkpoint is unreachable in a
    # sub-second test. Replace the reserve FUNCTION (never its math) so the
    # graceful window opens 0.2s in, well clear of the 4.0s hard wall.
    monkeypatch.setattr(turn_budget, "checkpoint_reserve_seconds", lambda total: 3.8)

    result = _run(_sleeping_agent(0.6), max_wall_seconds=4.0)

    # Unchanged: the turn LANDS — no exception — and carries the typed
    # checkpoint provenance the caller settles `budget_exhausted` from.
    assert result.final_response == "ok"
    checkpoint = result.raw["wall_budget_checkpoint"]
    assert checkpoint["engaged"] is True
    assert checkpoint["trigger"] == turn_budget.CHECKPOINT_TRIGGER_TIMER
    # New: the same fact, in the one accounting block.
    block = result.profile_timing["run_budget"]
    assert block["bounded_by"] == "wall"
    assert block["trip_reason"] == "wall_checkpoint_engaged"
    assert block["enforcement"] == "lands_turn"
    assert _rows(block)["wall"]["tripped"] is True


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


def test_wall_hard_kill_raises_with_its_unchanged_typed_projection():
    with pytest.raises(RunBudgetExceeded) as excinfo:
        _run(_sleeping_agent(0.8), max_wall_seconds=0.15)

    assert str(excinfo.value) == "live run budget exceeded: wall_seconds=0.15"
    # Unchanged: the wall projection the caller settles `budget_exhausted` from.
    assert excinfo.value.wall_budget["engaged"] is False
    # New: and the accounting says the hard wall did it, not the checkpoint.
    block = excinfo.value.run_budget
    assert block["bounded_by"] == "wall"
    assert block["trip_reason"] == "wall_clock_exceeded"
    assert block["enforcement"] == "trips_run"
    assert _rows(block)["wall"]["detail"] == "wall_seconds=0.15"


# ---------------------------------------------------------------------------
# Transition table — mechanism 4: the post-run result budgets (TRIP the run)
# ---------------------------------------------------------------------------


def test_result_budgets_untripped_account_their_headroom():
    result = _run(_Agent, max_api_calls=5, max_total_tokens=100)

    rows = _rows(result.profile_timing["run_budget"])
    assert (rows["api_calls"]["limit"], rows["api_calls"]["consumed"]) == (5, 1)
    assert rows["api_calls"]["tripped"] is False
    assert (rows["total_tokens"]["limit"], rows["total_tokens"]["consumed"]) == (100, 3)
    assert rows["total_tokens"]["unit"] == UNIT_TOKENS


def test_api_call_budget_tripped_raises_the_same_exception_it_always_did():
    class _Chatty(_Agent):
        def run_conversation(self, user_message, system_message=None, task_id=None):
            return self._reply(api_calls=9)

    with pytest.raises(RunBudgetExceeded) as excinfo:
        _run(_Chatty, max_api_calls=2, max_total_tokens=100)

    assert str(excinfo.value) == "live run budget exceeded: api_calls=9/2"
    assert excinfo.value.session_id == "session_run_budget"
    block = excinfo.value.run_budget
    assert block["bounded_by"] == "api_calls"
    assert block["trip_reason"] == "api_calls_exceeded"
    assert block["enforcement"] == "trips_run"
    rows = _rows(block)
    assert (rows["api_calls"]["limit"], rows["api_calls"]["consumed"]) == (2, 9)
    # The token budget is evaluated AFTER the api-call one and never reached,
    # so it is not in the block — the order the runner enforces in is preserved.
    assert "total_tokens" not in rows


def test_total_token_budget_tripped_raises_the_same_exception_it_always_did():
    class _Heavy(_Agent):
        def run_conversation(self, user_message, system_message=None, task_id=None):
            return self._reply(total_tokens=500)

    with pytest.raises(RunBudgetExceeded) as excinfo:
        _run(_Heavy, max_total_tokens=100)

    assert str(excinfo.value) == "live run budget exceeded: total_tokens=500/100"
    block = excinfo.value.run_budget
    assert block["bounded_by"] == "total_tokens"
    assert block["trip_reason"] == "total_tokens_exceeded"
    row = _rows(block)["total_tokens"]
    assert (row["limit"], row["consumed"], row["remaining"]) == (100, 500, 0)


# ---------------------------------------------------------------------------
# The block coexists with what profile_timing already carried
# ---------------------------------------------------------------------------


def test_the_existing_timing_keys_are_untouched():
    result = _run(_Agent)

    timing = result.profile_timing
    for key in (
        "runtime_resolve_ms",
        "agent_construct_ms",
        "conversation_call_ms",
        "result_normalize_ms",
        "budget_checks_ms",
    ):
        assert isinstance(timing[key], int)
    assert isinstance(timing["run_budget"], dict)
    assert result.raw["profile_timing"] == timing


# S34 retired the writerless ``AgentRun.llm`` field. The four tests that lived
# below this line exercised only its removed run-record accumulation. The live
# ``AgentRunResult.profile_timing`` accounting contract remains covered above.
