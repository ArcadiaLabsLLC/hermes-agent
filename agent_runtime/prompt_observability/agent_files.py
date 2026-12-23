"""The files an agent's turns load, found when somebody asks: its profile's, its assigned slots' and its workspace's.

Nothing stores what a turn loaded, so a prompt's file list and the list a file is opened and saved by
(``runtime.media.*``) are both built here, by the loaders the turn itself uses.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import safe_assignment_token
from .context_files import _profile_context_files
from .workspace_agents import load_workspace_agents_context

__layer__ = "lanes"
__all__ = ["WorkspaceFiles", "live_context_frames", "workspace_files"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WorkspaceFiles:
    """``loaded``: what went into the prompt, a row each. ``receipt``: every assigned slot's files, loaded or why not."""

    loaded: list[dict[str, Any]] = field(default_factory=list)
    receipt: dict[str, Any] | None = None


def workspace_files(instance: Any) -> WorkspaceFiles:
    """What *instance*'s next turn takes from its slots and its workspace; a folder that does not read shows nothing."""
    from agent_runtime.workspaces import load_category_context, load_slot_context

    try:
        slots = load_slot_context(instance, load_workspace_agents_context)
        categories = load_category_context(instance, load_workspace_agents_context)
    except Exception:  # Details and the file list must open for the agent's other files
        logger.warning("the workspace files of agent %s do not read", getattr(instance, "id", None), exc_info=True)
        return WorkspaceFiles()
    loaded = []
    for context in filter(None, (slots, categories)):
        chars = {(section.slot, section.file): len(section.heading) + 2 + len(section.content.strip())
                 for section in context.sections}
        for row in context.receipts:
            if row.get("included"):
                file = str(row.get("file") or "guidance")
                size = chars.get((row.get("slot") or row["label"].removesuffix(f"/{file}"), file), 0)
                loaded.append({**row, "name": Path(row.get("path") or file).name, "prompt_chars": size,
                               "prompt_token_estimate": size // 4, "prompt_included": size > 0,
                               "prompt_status": "injected" if size else "not_injected"})
    if not (slots or categories):
        return WorkspaceFiles()
    receipt = {"kind": "workspace_context", "source": "assigned_slots" if slots else "categories"}
    if slots:
        receipt |= {"slots": list(slots.receipts), "primary_slot": slots.primary_slot, "primary_source": slots.primary_source}
    if categories:
        receipt["categories"] = list(categories.receipts)
    return WorkspaceFiles(loaded, receipt)


def live_context_frames(reader: Any, *, readable: Any) -> list[dict[str, Any]]:
    """Each agent's files as its next turn loads them, for the agents *reader* has a chat of its own with (the operator
    naming no account: every agent), of which ``readable`` says it may read them now."""
    from agent_runtime.agent_views import offered_persona_instances
    from agent_runtime.agents import AgentStore
    from agent_runtime.chat_history import chats_with

    roster, own = offered_persona_instances(), {}
    if not reader.unbounded:
        # ``agent_written_files`` asks for the chat again, file by file.
        # MUTATION: drop ``readable`` and test_artifact_authority's account put out of the workspace opens SOUL.md.
        own = chats_with(reader)
        roster = [item for item in roster if item.id in own and readable(item)]
    personas = {persona.id: persona for persona in AgentStore().list_all()} if roster else {}
    frames, homes = [], {}
    for item in roster:
        persona = personas.get(item.persona_id)
        if persona is None:
            continue
        profile = safe_assignment_token(persona.hermes_profile) or persona.id
        if profile not in homes:
            homes[profile] = _profile_context_files(profile)
        frames.append({"session_id": own.get(item.id), "persona_instance_id": item.id, "profile": profile,
                       "context_files": [*homes[profile], *workspace_files(item).loaded]})
    return frames
