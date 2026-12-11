"""The always-present ``tool_describe`` tool, the in-session describe index and the top hits' parameters."""

from __future__ import annotations

import json
from typing import Any

from tools.tool_search_catalog import TOOL_DESCRIBE_NAME

__layer__ = "models"

_SEARCH_HIT_SCHEMA_TOP_N = 3
_SEARCH_HIT_SCHEMA_MAX_CHARS = 6000


def attach_hit_parameters(record: dict[str, Any], index: int, params) -> None:
    """Inline a top hit's ``parameters`` so the model can call it without a describe round."""
    if index >= _SEARCH_HIT_SCHEMA_TOP_N:
        return
    params = params or {}
    try:
        if len(json.dumps(params, ensure_ascii=False)) <= _SEARCH_HIT_SCHEMA_MAX_CHARS:
            record["parameters"] = params
    except (TypeError, ValueError):
        pass


#: The ``tool_call`` shape restated where the agent first holds several names: a
#: ``tool_describe`` result. The bridge's own ``tool_call`` schema says it too, but an
#: agent handed three names by describe still sent all three in one call (owner
#: screenshot 2026-10-01, ``events.81417412.jsonl`` line 17549) and lost a round trip.
LOCAL_CALL_RULE = "A tool already in your tool list is called by name, not through tool_call."


def direct_describe_defs(current_tool_defs):
    """name -> function schema for every tool in the session's defs, deferrable or not.

    v0.22.2's ``dispatch_tool_describe`` indexes the deferrable subset only, so an in-session
    direct tool answered "directly-listed, not deferred" and lost its full manual; the fork's
    ``tool_describe`` serves it (tests/agent_runtime/test_launcher_app_function_discovery.py).
    """
    out = {}
    for td in current_tool_defs or ():
        fn = td.get("function") if isinstance(td, dict) else None
        name = fn.get("name") if isinstance(fn, dict) else None
        if name:
            out[name] = fn
    return out


def tool_describe_schema() -> dict[str, Any]:
    """Return the fixed, always-available ``tool_describe`` schema.

    Injected into every resolved lane by ``model_tools`` independent of
    tool-search deferral so the model can always pull a brief-trimmed tool's
    full documentation. Bridge dispatch in ``model_tools.handle_function_call``
    routes it (``is_bridge_tool`` already recognizes the name), and
    ``dispatch_tool_describe`` serves the full registry-held docs + live
    parameter schema.
    """
    return {
        "type": "function",
        "function": {
            "name": TOOL_DESCRIBE_NAME,
            "description": (
                "Load a tool's full documentation and parameter reference by "
                "name. Tool descriptions in this list are brief; call "
                "tool_describe before the first use of an unfamiliar tool. "
                + LOCAL_CALL_RULE
            ),
            # Upstream's describe argument (the bridge's ``names``; a single string is one name), so
            # ``dispatch_tool_describe`` answers it through upstream's own list door (RESOLVER 7c,
            # recorded-parallels sheet; the fork's single ``name`` spelling is gone).
            "parameters": {
                "type": "object",
                "properties": {
                    "names": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Exact tool names to describe. A single string is accepted and treated as one name.",
                    },
                },
                "required": ["names"],
            },
        },
    }


def ensure_tool_describe_present(tool_defs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure ``tool_describe`` is in the model-facing tool list.

    No-op when it is already present (e.g. tool-search deferral already injected
    the full bridge trio, which includes ``tool_describe``). Otherwise appends
    the fixed standalone schema. Returns a new list; never mutates the input.
    """
    for td in tool_defs:
        if (td.get("function") or {}).get("name") == TOOL_DESCRIBE_NAME:
            return tool_defs
    return list(tool_defs) + [tool_describe_schema()]
