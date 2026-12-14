"""The persona prompt's chosen packages and one line for discovering the rest."""

import re
from collections import Counter
from pathlib import Path
from typing import Any

from agent_runtime.skills.pointers import current_skill_pointers, resolve_skill_pointer, skill_pointers

__layer__ = "stores"

CORE_SKILL_POINTERS = skill_pointers(("local/harness-runtime-model",))

_DISCOVERY_HINT = (
    'To find another installed skill, call skill_search(query="…", source="installed"), '
    'then pass its returned identifier to skill_view(name="…").'
)
_SKILLS_BLOCK = re.compile(r"^<available_skills>\n.*?^</available_skills>$", re.MULTILINE | re.DOTALL)


def skills_index_block(prompt: str) -> str:
    """The rendered index, including its discovery hint. Empty without an index."""
    block = ""
    for match in _SKILLS_BLOCK.finditer(prompt):
        block = match.group()
    return block


def bind_persona_skill_selection(agent: Any) -> None:
    """Resolve the turn's scope once and snapshot the package inputs on its actor."""
    pointers = current_skill_pointers()
    counts = Counter(pointer.skill for pointer in pointers)
    registries = {}
    selection = []
    for pointer in pointers:
        if counts[pointer.skill] != 1:
            continue
        candidate = resolve_skill_pointer(pointer, _root_registries=registries).candidate
        if candidate is not None:
            selection.append((pointer.skill, candidate.root, candidate.skill_md))
    agent._persona_skill_selection = tuple(sorted(selection))


def persona_skill_selection_names(agent: Any) -> tuple[str, ...] | None:
    """The names used by worker lending's category compaction."""
    selection = getattr(agent, "_persona_skill_selection", None)
    return None if selection is None else tuple(row[0] for row in selection)


def persona_skills_prompt(agent: Any, *, skills_dir_override: Path | None = None) -> str | None:
    """Render the scoped index. None delegates to the ordinary Hermes prompt."""
    selection = getattr(agent, "_persona_skill_selection", None)
    if selection is None:
        return None
    tools = set(getattr(agent, "valid_tool_names", None) or ())
    if "skill_view" not in tools:
        return ""
    from agent.prompt_builder import build_skills_system_prompt
    from tools.schemas import get_toolset_for_tool

    return build_skills_system_prompt(
        available_tools=tools,
        available_toolsets={name for tool in tools if (name := get_toolset_for_tool(tool))},
        skills_dir_override=skills_dir_override,
        selection=selection,
        discovery_hint=_DISCOVERY_HINT if "skill_search" in tools else "",
    )
