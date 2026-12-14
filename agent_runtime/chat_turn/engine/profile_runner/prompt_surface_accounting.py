"""What this turn's request is made of, measured: wire tool schemas, the skills index, the prompt surface.

Holds the tool-schema accounting (``_agent_tool_names``, ``_agent_wire_tool_chars``, ``_agent_tools_json_bytes``,
``_agent_wire_aliases``, and ``_surface_fields`` / ``_surface_count`` over the tool form's surface receipt), the
rendered skills index's size (``_rendered_skills_prompt_chars``) and ``_prompt_surface``, the request's composition
by part in chars, with the field order of its first-turn log line (``_PROMPT_SURFACE_LOG_KEYS``). Names and counts
only; an unmeasurable value is omitted, never fabricated.
"""

from __future__ import annotations

import json
import re
from typing import Any

__layer__ = "stores"

__all__ = [
    "_PROMPT_SURFACE_LOG_KEYS",
    "_agent_tool_names",
    "_agent_tools_json_bytes",
    "_agent_wire_aliases",
    "_agent_wire_tool_chars",
    "_prompt_surface",
    "_rendered_skills_prompt_chars",
    "_surface_fields",
]


def _rendered_skills_prompt_chars(agent) -> int | None:
    """Char count of the compact skills index this turn actually rendered.

    Recomputes ``build_skills_system_prompt`` with the AGENT's own resolved tool
    set — byte-for-byte the same call ``agent/system_prompt.py`` made while
    assembling this turn's system prompt, so it is a guaranteed in-process LRU
    cache HIT: zero re-scan, zero disk I/O, zero snapshot write (this runs inside
    the persona profile-home override, so the cache key matches the turn's). The
    result is the EXACT rendered text, not a size heuristic.

    Returns ``None`` (the launcher then omits the in-prompt chip and keeps the
    loaded-file estimate) when the lane ships no skills tools, the render is
    empty, or anything is unmeasurable — never a fabricated number."""

    try:
        from agent_runtime.skills import skills_index_block

        if getattr(agent, "_persona_skill_selection", None) is not None:
            prompt = getattr(agent, "_cached_system_prompt", None)
            return len(block) if isinstance(prompt, str) and (block := skills_index_block(prompt)) else None
        valid = getattr(agent, "valid_tool_names", None)
        if not valid:
            return None
        # Mirror the gate in agent/system_prompt.py: the skills index only
        # renders when the lane ships one of the skills tools.
        if not any(name in valid for name in ("skills_list", "skill_view", "skill_manage")):
            return None
        import run_agent
        from agent import prompt_builder

        avail_toolsets = {
            toolset
            for toolset in (run_agent.get_toolset_for_tool(name) for name in valid)
            if toolset
        }
        try:
            from agent.coding_context import coding_compact_skill_categories
            from agent.runtime_cwd import resolve_context_cwd

            compact = (
                coding_compact_skill_categories(
                    platform=getattr(agent, "platform", None), cwd=resolve_context_cwd()
                )
                or None
            )
        except Exception:
            compact = None
        # h-prompt S3: the same persona-scoped demotion the seam unions in.
        from agent_runtime.chat_tools import COMPACT_ATTR

        scoped = getattr(agent, COMPACT_ATTR, None)
        if isinstance(scoped, frozenset) and scoped:
            compact = frozenset(compact or ()) | scoped
        rendered = prompt_builder.build_skills_system_prompt(
            available_tools=valid,
            available_toolsets=avail_toolsets,
            compact_categories=compact,
        )
        if not isinstance(rendered, str):
            return None
        return len(rendered)
    except Exception:
        return None


#: The ``prompt_surface`` log line's fields, in order — one spelling for the line and its test.
_PROMPT_SURFACE_LOG_KEYS = (
    "tools", "tool_chars", "promoted_mcp_chars", "listing_chars",
    "system_chars", "skills_entries", "hud_chars", "deferred", "unavailable",
)

_HUD_RE = re.compile(r"<runtime_context>.*?</runtime_context>", re.DOTALL)


def _prompt_surface(
    *, agent: Any, per_tool_chars: dict[str, int], system_prompt: str, user_message: str
) -> dict[str, Any]:
    """What this turn's request is made of, by part, in chars (lane h-prompt-tools S0)."""

    from tools.tool_search_catalog import TOOL_SEARCH_NAME
    from agent_runtime.chat_tools import PROMOTED_MCP_TOOLS

    receipt = getattr(agent, "_hermes_turn_wire_tool_receipt", None)
    listing_chars = receipt["listing_chars"] if isinstance(receipt, dict) else 0
    for tool in ([] if receipt is not None else list(getattr(agent, "tools", None) or [])):
        function = tool.get("function") if isinstance(tool, dict) else None
        if isinstance(function, dict) and function.get("name") == TOOL_SEARCH_NAME:
            # The description's first paragraph is the bridge's own text; the rest is the
            # embedded deferred-tool listing and its framing sentence.
            _, _, listing = str(function.get("description") or "").partition("\n\n")
            listing_chars = len(listing)
    from agent.skills_index_delta import index_entries

    index = index_entries(system_prompt)
    hud = _HUD_RE.search(user_message or "")
    return {
        "schema_version": 1,
        "tools": len(per_tool_chars),
        "tool_chars": sum(per_tool_chars.values()),
        "promoted_mcp_chars": sum(
            chars for name, chars in per_tool_chars.items() if name in PROMOTED_MCP_TOOLS
        ),
        "listing_chars": listing_chars,
        "system_chars": len(system_prompt),
        "skills_entries": len(index),
        "hud_chars": len(hud.group(0)) if hud else 0,
        "user_chars": len(user_message or ""),
        "chars_per_token": 4,
        # The surface's counts (0 when no surface was derived — ``tool_schema.surface`` absent).
        "deferred": _surface_count(agent, "deferred"),
        "unavailable": _surface_count(agent, "unavailable"),
    }


def _agent_wire_tool_chars(agent) -> dict[str, int]:
    """``{name: chars}`` of the agent's tools as the wire carries them, largest first."""
    receipt = getattr(agent, "_hermes_turn_wire_tool_receipt", None)
    if isinstance(receipt, dict):
        return receipt["per_tool_chars"]

    try:
        from agent_runtime.chat_tools import wire_tool_chars

        measured = wire_tool_chars(list(getattr(agent, "tools", None) or []))
    except Exception:
        return {}
    return dict(sorted(measured.items(), key=lambda item: (-item[1], item[0])))


def _agent_tools_json_bytes(agent) -> int | None:
    """UTF-8 byte size of the serialized tool schemas, or None if unmeasurable."""
    receipt = getattr(agent, "_hermes_turn_wire_tool_receipt", None)
    if isinstance(receipt, dict):
        return receipt["json_bytes"]

    try:
        tools = list(getattr(agent, "tools", None) or [])
        if not tools:
            return 0
        return len(json.dumps(tools, ensure_ascii=False, default=str).encode("utf-8"))
    except Exception:
        return None


def _surface_receipt(agent) -> dict[str, Any] | None:
    from agent_runtime.chat_tools import AGENT_SURFACE_ATTR

    receipt = getattr(agent, AGENT_SURFACE_ATTR, None)
    return receipt if isinstance(receipt, dict) else None


def _surface_fields(agent) -> dict[str, Any]:
    from agent_runtime.chat_tools import not_computed

    receipt = _surface_receipt(agent)
    if receipt is None:
        # Never silent: an actor no tool-form settle reached says so.
        return {"surface": not_computed("no_tool_form_settle")}
    return {"surface": receipt, "resolution_id": receipt.get("resolution_id")}


def _surface_count(agent, state: str) -> int:
    receipt = _surface_receipt(agent)
    counts = receipt.get("counts") if receipt is not None else None
    return int((counts or {}).get(state) or 0)


def _agent_wire_aliases(agent) -> dict[str, str]:
    receipt = getattr(agent, "_hermes_turn_wire_tool_receipt", None)
    aliases = receipt.get("bridge_aliases") if isinstance(receipt, dict) else None
    return dict(aliases) if isinstance(aliases, dict) else {}


def _agent_tool_names(agent) -> list[str]:
    receipt = getattr(agent, "_hermes_turn_wire_tool_receipt", None)
    if isinstance(receipt, dict):
        return list(receipt["names"])
    names: list[str] = []
    for tool in list(getattr(agent, "tools", []) or []):
        if not isinstance(tool, dict):
            continue
        function = tool.get("function")
        if not isinstance(function, dict):
            continue
        name = str(function.get("name") or "").strip()
        if name and name not in names:
            names.append(name)
    return sorted(names)

