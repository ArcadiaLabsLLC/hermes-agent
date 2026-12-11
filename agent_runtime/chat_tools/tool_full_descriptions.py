"""The full descriptions ``tool_describe`` serves for the fork tools whose wire text is a brief.

The wire collapses every tool to one line (``agent_runtime.chat_tools.downstream_schema``) while the registry
keeps its live text, so a tool with no row here returns None and ``tool_describe`` serves the registry schema.
A row here wins over the registry: each is a skills tool whose full text the fork words apart from its
registration (``skill_view`` has both a row and a hand-written wire line). Every other fork tool's full text is its own
schema's description (owner 2026-12-11). Parameters are
never duplicated here: ``tool_describe`` reads the live ``parameters`` off the registry schema.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Optional

__layer__ = "models"

FULL_TOOL_DESCRIPTIONS: Mapping[str, str] = MappingProxyType({
    'skill_view': (
        "Skills allow for loading information about specific tasks and workflows, as well as scripts and templates. Load a skill's full content or access its linked files (references, templates, scripts). First call returns SKILL.md content plus a 'linked_files' dict showing available references/templates/scripts. To access those, call again with file_path parameter."
    ),
    'skill_search': (
        'Search installed skills and the Hermes Skills Hub by query without loading full SKILL.md bodies. Returns compact identifiers/descriptions only; use skill_view for installed matches or hermes skills install for external matches.'
    ),
    'skills_list': (
        'List available skills (name + description). Use skill_search(query) to find matching skills or skill_view(name) to load full content.'
    ),
})


def full_tool_description(name: str) -> Optional[str]:
    """The full description of ``name``, or None when the registry's own text is the full one."""
    return FULL_TOOL_DESCRIPTIONS.get(name)


__all__ = ["FULL_TOOL_DESCRIPTIONS", "full_tool_description"]
