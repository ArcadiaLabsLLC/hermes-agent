"""What the serve hands a schedule fire (``engine.fire_row``) and the scheduler from the boards above their store: the board sync,
the workspaces whose boards a tick runs, a scheduled task's board pin and the workspace's batch automation.

``work_store``'s engine and scheduler import none of these (they ship on a phone, whose profile switches the
boards and the batch dispatcher off), so each hook is handed in, and only where its module runs here.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["engine_hooks", "scheduler_hooks"]


def engine_hooks() -> dict[str, Any]:
    """``engine.fire_row``'s ``sync`` and ``workspaces``; none where the installed profile switches Work off (a
    board sync asks the git program, which a phone does not have; the tick failed every 15 s on the emulator,
    RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-BUNDLE-SHIPS)."""

    from agent_runtime.install_roots import runs_here

    # MUTATION: drop this check and test_phone_bundle_turn_closure's work-engine tick case reddens
    # (a git spawn and "work engine could not read workspace").
    if not runs_here("agent_runtime.work.boards.service"):
        return {}
    from agent_runtime.work.boards.sync import synced
    from agent_runtime.work.boards.work_store.board import workspace_ids

    return {"sync": synced, "workspaces": workspace_ids}


def scheduler_hooks() -> dict[str, Any]:
    """``ServeTickScheduler``'s ``bind_task`` (the board sync) and ``automation`` (the batch manifest), each where
    its module runs here."""

    from agent_runtime.install_roots import runs_here

    hooks: dict[str, Any] = {}
    if runs_here("agent_runtime.work.boards.sync"):
        from agent_runtime.work.boards.sync import bind_task

        hooks["bind_task"] = bind_task
    if runs_here("agent_runtime.work.boards.batch.manifest"):
        from agent_runtime.work.boards.batch.manifest import workspace_automation

        hooks["automation"] = workspace_automation
    return hooks
