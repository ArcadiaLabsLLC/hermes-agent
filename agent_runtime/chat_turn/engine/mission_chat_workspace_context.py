"""The turn's workspace facts: the slots or ``--agents-file`` alias, the categories, the receipt and the workdir.

Holds ``_turn_workspace`` (ONE resolve of all of them, shared with the prewarm), :func:`workspace_content`
(the ONE composition of the workspace text the system message carries) and the helpers it reads:
``_workspace_context`` (the slots' or the alias's context and receipt), ``_with_categories`` (the receipt plus
the category receipts) and ``_workspace_agents_path`` (the loaded ``AGENTS.md``'s own path, the G6 pointer, also
read by ``MissionChatTurnContext.workspace_agents_path``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers

__layer__ = "lanes"

__all__ = ["_turn_workspace", "_workspace_agents_path", "workspace_content"]


def _turn_workspace(
    resolvers: MissionChatTurnResolvers, persona: Any, instance: Any, agents_file: Any, run_workdir: str | None = None,
    *, chat_session_id: str | None = None,
) -> tuple[Any, Any, dict[str, Any] | None, Any, Any]:
    """``(slot context, workspace agents, its receipt, workdir, category context)``: the turn's workspace facts, each once.

    The category context is loaded whether or not the instance holds an assignment; its receipts
    ride the workspace receipt under ``categories`` so the signature folds what the prompt carries.

    The workdir is resolved HERE (D1.12 S1) because this is where its three inputs are first
    in hand — the persona, the loaded ``AGENTS.md`` pointer, the primary slot's path. Under an
    assignment the slot sections are then deduplicated against the cwd chain the prompt
    builder injects for that workdir (D1.12 S2), BEFORE the receipt is composed so the receipt
    (and the signature it folds into) names what the prompt carries. A run's own ``run_workdir`` (a
    batch lane's worktree, dispatcher plan §2.2 B5) goes on top of the ladder's answer.
    """

    from agent_runtime.chat_turn.engine.mission_chat_workdir import chat_folder_path_for, with_run_override
    from agent_runtime.workspaces import slot_context_for_prompt

    # Rung 4 (chat-folder plan §2.3): this chat's own folder, created only if the ladder reaches it.
    folder = chat_folder_path_for(getattr(instance, "id", None), chat_session_id)
    slot_context = resolvers.slot_context(instance)
    category_context = resolvers.category_context(instance)
    if slot_context is None:
        workspace_agents, receipt = _workspace_context(resolvers, agents_file, None)
        workdir = resolvers.mission_chat_workdir(
            persona, workspace_agents_path=_workspace_agents_path(None, workspace_agents), primary_slot_path=None,
            chat_folder_path=folder,
        )
        return (None, workspace_agents, _with_categories(receipt, category_context),
                with_run_override(workdir, run_workdir), category_context)
    workdir = with_run_override(resolvers.mission_chat_workdir(
        persona, workspace_agents_path=None, primary_slot_path=slot_context.primary_path, chat_folder_path=folder,
    ), run_workdir)
    slot_context = slot_context_for_prompt(slot_context, persona=persona, workdir=workdir)
    workspace_agents, receipt = _workspace_context(resolvers, agents_file, slot_context)
    return slot_context, workspace_agents, _with_categories(receipt, category_context), workdir, category_context


def _with_categories(receipt: dict[str, Any] | None, category_context: Any) -> dict[str, Any] | None:
    """The workspace receipt plus the category context's receipts (``categories``), when there are any."""

    if category_context is None or not category_context.receipts:
        return receipt
    base = dict(receipt) if receipt else {"kind": "workspace_context", "source": "categories"}
    return {**base, "categories": [dict(item) for item in category_context.receipts]}


def workspace_content(slot_context: Any, workspace_agents: Any, category_context: Any) -> str | None:
    """The workspace text the system message carries: the slots' (or the alias's), then the categories'.

    The ONE composition, shared by the turn (:attr:`MissionChatTurnContext.workspace_agents_content`)
    and the prewarm's first-turn message, so the warmed prompt stays byte-equal to the turn's.
    """

    if slot_context is not None:
        base = slot_context.content or None
    else:
        base = getattr(workspace_agents, "content", None)
    extra = category_context.content if category_context is not None else ""
    return "\n\n".join(part for part in (base, extra) if part) or None


def _workspace_agents_path(slot_context: Any, workspace_agents: Any) -> str | None:
    """The loaded ``AGENTS.md``'s own path (the G6 pointer); None under an assignment or when it never loaded."""

    if slot_context is not None:
        return None  # the alias is superseded; the primary slot grounds the turn
    receipt = getattr(workspace_agents, "receipt", None)
    if not isinstance(receipt, dict) or not receipt.get("included"):
        return None
    return str(receipt.get("path") or "") or None


def _workspace_context(
    resolvers: MissionChatTurnResolvers, agents_file: Any, slot_context: Any
) -> tuple[Any, dict[str, Any] | None]:
    """The workspace context and its receipt: the assigned slots', or the ``--agents-file`` alias.

    Under an assignment the alias is IGNORED (call 4e) and its receipt says so,
    ``superseded_by_assignment``, so the one operator still on the old chip sees why
    the file stopped loading. The preview is operator-facing content, never a runtime
    input, so it never reaches the receipt the signature folds.
    """

    if slot_context is not None:
        from agent_runtime.workspaces import SUPERSEDED_BY_ASSIGNMENT

        receipt: dict[str, Any] = {
            "kind": "workspace_context",
            "source": "assigned_slots",
            "slots": [dict(item) for item in slot_context.receipts],
            "primary_slot": slot_context.primary_slot,
            "primary_source": slot_context.primary_source,
        }
        if slot_context.dedup_receipt is not None:
            receipt["dedup"] = slot_context.dedup_receipt
        if str(agents_file or "").strip():
            receipt["agents_file"] = {"path": str(agents_file), "included": False, "status": SUPERSEDED_BY_ASSIGNMENT}
        return None, receipt
    workspace_agents = resolvers.load_workspace_agents(agents_file)
    if workspace_agents is None:
        return None, None
    receipt = getattr(workspace_agents, "receipt", None)
    workspace_agents_receipt = dict(receipt) if isinstance(receipt, dict) else {}
    workspace_agents_receipt.pop("preview", None)
    return workspace_agents, workspace_agents_receipt
