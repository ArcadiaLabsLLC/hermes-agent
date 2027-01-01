"""``skill_search`` as an agent's tool: what it is told of it, and the call. Apart from ``search``, which loads the
skills hub: every process registers the tool, few search."""

from __future__ import annotations

from typing import Any

__layer__ = "stores"
__all__ = ["SKILL_SEARCH_SCHEMA", "handle_skill_search", "skill_search_works"]

SKILL_SEARCH_SCHEMA: dict[str, Any] = {
    "name": "skill_search",
    "description": "Search installed skills + the Hermes Skills Hub by query without loading SKILL.md bodies (compact ids/descriptions). Disambiguator: skill_view loads an installed match; `hermes skills install` fetches an external one.",
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Search query, e.g. 'flutter qa', 'github review', or 'kubernetes'.",
            },
            "source": {
                "type": "string",
                "enum": [
                    "all",
                    "installed",
                    "official",
                    "hermes-index",
                    "skills-sh",
                    "well-known",
                    "github",
                    "clawhub",
                    "claude-marketplace",
                    "lobehub",
                    "browse-sh",
                ],
                "description": "Optional source filter. Default 'all'. Use 'installed' to avoid remote hub search.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum results to return; capped at 50.",
            },
            "include_installed": {
                "type": "boolean",
                "description": "When true, include installed local/profile skills before hub results. Default true.",
            },
        },
        "required": ["query"],
    },
}


def handle_skill_search(args: dict[str, Any], **kw: Any) -> str:
    from agent_runtime.skills.search import skill_search

    return skill_search(
        query=args.get("query", ""),
        source=args.get("source", "all"),
        limit=args.get("limit", 10),
        include_installed=args.get("include_installed", True),
    )


def skill_search_works() -> bool:
    from tools.skills_tool import check_skills_requirements

    return check_skills_requirements()
