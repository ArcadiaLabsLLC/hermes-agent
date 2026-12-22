"""Join exact Work attempts to the existing running-work projection once per requested scope.

A Work attempt is read where the chat holds it (``persona_turn.live_runs``: the send queue's Work entries and the goal
bindings), never from a record of the engine's own."""
from __future__ import annotations

from collections import defaultdict

from agent_runtime.work.boards.row_policy import offer, ref_wire
from agent_runtime.work.boards.work_store.persona_turn import live_runs
from agent_runtime.work.boards.work_store.reasons import Reason

__layer__ = "lanes"


def current_runs(scope, *, sees=None):
    """``({row: its runs}, whether every attempt found its turn)``. ``sees``: a paired account's rule."""

    from agent_runtime.chat_turn import all_mission_chat_turn_records
    from agent_runtime.running_work import owner_turns, running_work_in_scope

    attempts, by_goal = defaultdict(set), set()
    for run in live_runs():
        if run.workspace_id == scope.workspace_id:
            attempts[run.run_id].update(run.rows)
            if run.by_goal:
                by_goal.add((run.root_session_id, run.run_id))
    if not attempts:
        return {}, True
    try:
        turns = all_mission_chat_turn_records()
        snapshot = running_work_in_scope(scope=("workspace_id", scope.workspace_id), kind="chat_turn", sees=sees)
        on_owner, _answered = owner_turns()
    except (OSError, ValueError, RuntimeError):
        return {}, False
    live = {row["work_id"]: row for row in snapshot["rows"]
            if row.get("workspace_id") == scope.workspace_id and not row.get("finished_at")}
    matches = defaultdict(set)
    for turn in turns:
        key = f"{turn.get('root_chat_session_id')}/{turn.get('client_message_id')}"
        identity = turn.get("turn_id") or turn.get("client_message_id")
        if key in attempts and identity and f"chat_turn:{identity}" in live:
            matches[key].add(f"chat_turn:{identity}")
    # On the session owner a run's own turn was sent under the run's id, one its goal sent under the owner's.
    # MUTATION: skip this and test_a_running_work_row's board says its run cannot be verified and offers no Cancel.
    for turn in on_owner:
        if (work_id := f"chat_turn:{turn.turn_id}") in live:
            for key in {f"{turn.session_id}/{turn.submission_id}", *(run_id for chat, run_id in by_goal
                                                               if turn.automated and chat == turn.session_id)}:
                if key in attempts:
                    matches[key].add(work_id)
    result = defaultdict(list)
    complete = True
    for key, refs in attempts.items():
        if len(matches[key]) != 1:
            complete = False
            continue
        work_id, = matches[key]
        for ref in refs:
            result[ref].append({"ref": ref_wire(scope, ref), "work_id": work_id,
                                "cancel": offer(None if live[work_id].get("cancellable") is True else Reason.ACTION_NOT_OFFERED),
                                "restart": offer(Reason.RESTART_UNSUPPORTED)})
    return result, complete
