"""RT-RUNNING-WORK-ROWS-SAY-WHO-ASKED-WHERE-AND-WHICH-STEPS (review w1118a.55 D12).

Running now's open card shows who asked an agent for the work, its workspace and folder, its steps. Pinned through
``build_running_work``, the projection the card reads: ``asked_by`` (the sending agent), ``workspace_id`` /
``workspace_name``, ``cwd`` and ``plan.items``, each step with its state and ``seconds: None`` (no time is kept per step).
"""

from __future__ import annotations

import time
from contextlib import closing

from agent_runtime.chat_turn import live_turns
from agent_runtime.running_work import KIND_CHAT_TURN, KIND_DISPATCH, RowContext, build_running_work
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.persona_instance_mint import mint_instance
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)

DEV, CHAT, OWN = "personainst_dev", "persona_chat_dev", "persona_chat_own"


def test_a_request_and_its_turn_say_who_asked_where_and_which_steps(recorded_owner, monkeypatch):  # noqa: F811
    """MUTATION: drop ``row["cwd"]`` or the plan's ``items`` in ``show_live``, ``**self.asked(…)`` in ``owner_row``, or
    ``asked_by`` in ``DispatchLane.row`` -> red."""
    monkeypatch.setattr(RowContext, "_read_workspace", lambda self, handle: (f"ws-{handle}", "Launcher"))
    lead = mint_instance("lead").id
    with closing(chat_store()) as db:
        sender = stored_chat(db, f"persona_chat_{lead}_aaaaaaaaaaaa", "lead")
        for chat in (CHAT, OWN):
            stored_chat(db, chat, "dev", persona_instance_id=DEV)
    turn = recorded_owner.start_request("d1", sender_root=sender, session_id=CHAT, target_persona="dev",
                                        target_instance_id=DEV)
    recorded_owner.start(OWN, submission_id="mine")
    steps = [{"id": "1", "content": "Read the failing test", "status": "completed"},
             {"id": "2", "content": "Fix the parser", "status": "in_progress"}]
    view = live_turns.LiveTurn(turn, CHAT, DEV, time.time(), 1, 1.0, plan=tuple(steps), workdir="/work/launcher")
    monkeypatch.setattr(recorded_owner, "running_turns", lambda home, turn_ids: {turn: (view, frozenset())})

    rows = build_running_work()["rows"]

    [asked] = [row for row in rows if row["kind"] == KIND_DISPATCH]
    works, own = ([row for row in rows if row["kind"] == KIND_CHAT_TURN and row["owner"]["session_id"] == chat]
                  for chat in (CHAT, OWN))
    asker = {"kind": "agent", "persona_id": "lead", "persona_instance_id": lead, "name": "lead"}
    assert [row["asked_by"] for row in (asked, *works, *own)] == [asker, asker, None]
    assert {(row["workspace_id"], row["workspace_name"]) for row in (asked, *works, *own)} == {(f"ws-{DEV}", "Launcher")}
    assert [row["cwd"] for row in (asked, *works, *own)] == [None, "/work/launcher", None]
    assert works[0]["plan"]["items"] == [{**step, "seconds": None} for step in steps]
