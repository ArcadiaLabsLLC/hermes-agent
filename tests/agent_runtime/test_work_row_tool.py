"""``work_row``: an agent marks its OWN claimed row from its turn, through the board store's write path.

Owner ruling 2026-12-20 (``RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS``). The tool is
driven through its handler (the consumer); the calling agent comes from the live turn's binding, stood in for here
(``row_tool._calling_instance`` / ``_turn_key``) — the security check this file pins is who may mark which row.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.work import handle_work_row
from agent_runtime.work.boards import row_tool
from tests.agent_runtime.persona_instance_mint import mint_instance
from tests.agent_runtime.test_work_service import call, start, work  # noqa: F401  (the ``work`` fixture)


@pytest.fixture
def as_agent(monkeypatch):
    def bind(instance_id: str, turn: str = "chat-1:turn-1") -> None:
        from agent_runtime.agents import PersonaInstanceStore

        monkeypatch.setattr(row_tool, "_calling_instance", lambda: PersonaInstanceStore().get(instance_id))
        monkeypatch.setattr(row_tool, "_turn_key", lambda: turn)
    return bind


def _tool(work, **args):
    return json.loads(handle_work_row({"workspace_id": work.ws, "slot": "brain", **args}))


def test_an_agent_marks_its_own_claimed_row_done_and_set_status(work, as_agent):
    """Killing mutation: ``mark_own_row`` writes ``done`` as ``release`` → the row is still listed, red."""

    alice = mint_instance("alice")
    first, second = (start(work, f"q{n}", title=f"Row {n}")["task"]["id"] for n in range(2))
    for request, task_id in (("c1", first), ("c2", second)):
        call(work, "claim", request_id=request, who=f"persona:{alice.id}", slot="brain", task_id=task_id)
    as_agent(alice.id)
    asked = _tool(work, op="set_status", task_id=second, status="DECISION", reason="round or square?",
                  recommend="round")
    assert " · DECISION " in asked["task"]["raw"] and "round or square? · Recommend: round" in asked["task"]["raw"]
    assert asked["task"]["taken"] is not None, "set_status keeps the claim"
    done = _tool(work, op="done", task_id=first, result="Shipped it.")
    assert "result: Shipped it." in done["ending"]["body"]
    assert [row["id"] for board in call(work, "list")["boards"] for queue in board["queues"]
            for row in queue["rows"]] == [second]


def test_a_row_the_agent_does_not_hold_is_refused(work, as_agent):
    """Another agent's row and nobody's row are refused ``not_claimant`` and left as they are. Killing mutation:
    drop the ``own`` gate → the unclaimed row is closed, red."""

    alice, bob = mint_instance("alice"), mint_instance("bob")
    held, loose = (start(work, f"q{n}", title=f"Row {n}")["task"]["id"] for n in range(2))
    call(work, "claim", request_id="c1", who=f"persona:{alice.id}", slot="brain", task_id=held)
    as_agent(bob.id)
    answers = [_tool(work, op="done", task_id=held, result="not mine"), _tool(work, op="release", task_id=held),
               _tool(work, op="done", task_id=loose, result="nobody's")]
    assert [answer.get("error") for answer in answers] == ["not_claimant"] * 3, answers
    rows = {row["id"]: row for board in call(work, "list")["boards"] for queue in board["queues"]
            for row in queue["rows"]}
    assert rows[held]["taken"]["persona_instance_id"] == alice.id and rows[loose]["taken"] is None


def test_the_same_call_in_the_same_turn_writes_once(work, as_agent):
    """The request id is the turn's (``work_row:<chat>:<turn>:<op>:<task>``). Killing mutation: a fresh request id per
    call → the second release is a second write, red (``replayed`` False)."""

    alice = mint_instance("alice")
    task_id = start(work)["task"]["id"]
    call(work, "claim", request_id="c1", who=f"persona:{alice.id}", slot="brain", task_id=task_id)
    as_agent(alice.id)
    first = _tool(work, op="release", task_id=task_id, status="DEFERRED", reason="waiting on a review")
    again = _tool(work, op="release", task_id=task_id, status="DEFERRED", reason="waiting on a review")
    assert first["receipt"]["replayed"] is False and again["receipt"]["replayed"] is True
    assert again["receipt"]["commit"] == first["receipt"]["commit"] and again["task"]["status"] == "DEFERRED"


def test_done_on_a_repeating_schedules_run_releases_the_row_for_the_next_fire(work, as_agent, monkeypatch):
    """A run started by an every/cron fire is marked repeating on its origin. Killing mutation: ``mark_own_row``
    ignores ``_repeating_run`` → ``done`` archives the row, red."""

    from agent_runtime.work.boards.work_store import persona_turn as turns

    alice = mint_instance("alice")
    task_id = start(work)["task"]["id"]
    call(work, "claim", request_id="c1", who=f"persona:{alice.id}", slot="brain", task_id=task_id)
    monkeypatch.setattr(turns, "live_runs", lambda: [turns.LiveRun(
        work.ws, "nightly:1", (turns.RowRef("brain", "n.md", task_id),), "root", "work-nightly:1", repeats=True)])
    as_agent(alice.id)
    released = _tool(work, op="done", task_id=task_id, result="swept")
    assert released["task"]["taken"] is None and released["task"]["status"] == "READY"
