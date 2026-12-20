"""``default_dispatcher`` — the serve's ``BatchDispatcher`` wired over the boards, brains, workspaces and agents."""

from __future__ import annotations

from typing import Any

from agent_runtime.work.boards.work_store.brain_skeleton import this_machine
from agent_runtime.work.boards.work_store.executor import Executor
from agent_runtime.work.boards.batch.dispatcher import BatchDispatcher
from agent_runtime.work.boards.batch.gate import slot_gate
from agent_runtime.work.boards.batch.lander import Lander
from agent_runtime.work.boards.batch.planner import Budget, Member

__layer__ = "lanes"
__all__ = ["default_dispatcher"]


def _workspace_roster(workspace_id: str) -> list[Member]:
    from agent_runtime.agents import PersonaInstanceStore

    # The workspace's own instances only: an instance of another workspace is never borrowed, and one
    # standing in no workspace is no member of any (the runtime-global hidden copies the operator's
    # free-floating chats ran on are gone: RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT).
    # MUTATION: admit ``workspace_id is None`` again and test_a_batch_roster_borrows_no_unplaced_instance reddens.
    found = sorted((i for i in PersonaInstanceStore().list_all() if i.workspace_id == workspace_id), key=lambda i: i.id)
    return [Member(i.id, i.persona_id, i.role) for i in found]


def _slot_roles(workspace_id: str) -> dict[str, str]:
    from agent_runtime.workspaces import visible_slots

    roles: dict[str, str] = {}
    for seen in visible_slots(workspace_id).values():  # the boards key by bare slot name; the first owner wins
        roles.setdefault(seen.name, str((seen.record.get("context") or {}).get("role") or ""))
    return roles


def _slot_gates(workspace_id: str) -> dict[str, tuple[str, ...] | None]:
    """Each board's landing gate (``gate.slot_gate``): declared, by toolchain kind, the default brain's no-op, or None."""

    from agent_runtime.work.boards.work_store.board import workspace_boards
    from agent_runtime.workspaces import resolve_slot

    def declared(board) -> dict | None:
        resolved = resolve_slot(workspace_id, board.slot)
        return resolved.declaration if resolved else None

    return {board.slot: slot_gate(declared(board), is_default=board.is_default) for board in workspace_boards(workspace_id)}


def _budget(workspace_id: str) -> Budget:
    from agent_runtime.work.boards.work_store.engine import default_cap

    return Budget(max_lanes=default_cap(workspace_id))


def _workspace_ids() -> list[str]:
    from agent_runtime.work.boards.work_store.board import workspace_ids

    return workspace_ids()


def default_dispatcher(*, persona: Any = None, executor: Executor | None = None,
                       lander: Lander | None = None) -> BatchDispatcher:
    """The serve's dispatcher: the boards, the default brain's manifests, lanes in worktrees (B5).

    ``persona`` is the serve's ``PersonaTurnExecutor`` (its settles carry every lane's turn); the lane
    executor wraps it and the dispatcher hears the lane executor's settles, commits included.
    """

    from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor
    from agent_runtime.work.boards.batch.board_source import BoardSource
    from agent_runtime.work.boards.batch.lander import GitLander
    from agent_runtime.work.boards.batch.lane_executor import BatchLaneExecutor
    from agent_runtime.work.boards.batch.manifest import BrainManifestStore

    manifests = BrainManifestStore()
    executor = executor or BatchLaneExecutor(inner=persona or PersonaTurnExecutor(), manifests=manifests,
                                             workspaces=_workspace_ids)
    built = BatchDispatcher(source_for=BoardSource, manifests=manifests, executor=executor, machine=this_machine,
                            roster=_workspace_roster, slot_roles=_slot_roles, slot_gates=_slot_gates,
                            budget_for=_budget, lander=lander or GitLander(), workspaces=_workspace_ids)
    executor.on_settle(built.settled)
    return built
