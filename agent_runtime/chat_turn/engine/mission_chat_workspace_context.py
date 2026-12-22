"""The turn's workspace facts: the assigned slots, the categories and the folder it works in.

Holds ``_turn_workspace`` (ONE resolve of all of them) and :func:`workspace_content` (the ONE composition of the
workspace text the system message carries).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers

__layer__ = "lanes"

__all__ = ["_turn_workspace", "workspace_content"]


def _turn_workspace(
    resolvers: MissionChatTurnResolvers, persona: Any, instance: Any, run_workdir: str | None = None,
    *, chat_session_id: str | None = None,
) -> tuple[Any, Any, Any]:
    """``(slot context, workdir, category context)``: the turn's workspace facts, each once.

    The category context is loaded whether or not the instance holds an assignment. Under an assignment the slot
    sections are deduplicated against the cwd chain the prompt builder injects for the workdir (D1.12 S2). A run's own
    ``run_workdir`` (a batch lane's worktree, dispatcher plan §2.2 B5) goes on top of the ladder's answer.
    """

    from agent_runtime.chat_turn.engine.mission_chat_workdir import chat_folder_path_for, with_run_override
    from agent_runtime.workspaces import slot_context_for_prompt

    slot_context = resolvers.slot_context(instance)
    workdir = with_run_override(resolvers.mission_chat_workdir(
        persona, primary_slot_path=None if slot_context is None else slot_context.primary_path,
        # Rung 3 (chat-folder plan §2.3): this chat's own folder, created only if the ladder reaches it.
        chat_folder_path=chat_folder_path_for(getattr(instance, "id", None), chat_session_id),
    ), run_workdir)
    if slot_context is not None:
        slot_context = slot_context_for_prompt(slot_context, persona=persona, workdir=workdir)
    return slot_context, workdir, resolvers.category_context(instance)


def workspace_content(slot_context: Any, category_context: Any) -> str | None:
    """The workspace text the system message carries: the slots', then the categories'."""

    return "\n\n".join(context.content for context in (slot_context, category_context)
                       if context is not None and context.content) or None
