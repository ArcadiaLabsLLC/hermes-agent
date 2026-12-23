"""The context-window budget a row reports.

Separate because it is arithmetic over a row and the model's window, with its
own vocabulary of budget and compaction bases.
"""

from __future__ import annotations

from typing import Any

from hermes_cli.profiles import get_profile_dir

from agent_runtime.vocabulary import safe_assignment_token

__layer__ = "policy"
__all__ = [
    "BUDGET_BASIS_ESTIMATE_MESSAGES_ONLY",
    "BUDGET_BASIS_ESTIMATE_WITH_TOOLS",
    "BUDGET_BASIS_METERED_FIRST_CALL",
    "WINDOW_BASIS_LIVE_COMPRESSOR",
    "WINDOW_BASIS_STATIC_MAP",
    "capture_answer",
    "_budget_amounts",
    "_persona_instance_id",
    "_profile_snapshot_skill_names",
]


def _persona_instance_id(instance: Any) -> str | None:
    return safe_assignment_token(
        getattr(instance, "id", None) or getattr(instance, "persona_instance_id", None)
    )


BUDGET_BASIS_METERED_FIRST_CALL = "metered_first_call"


BUDGET_BASIS_ESTIMATE_WITH_TOOLS = "estimate_messages_plus_tools"


BUDGET_BASIS_ESTIMATE_MESSAGES_ONLY = "estimate_messages_only"


#: Where ``context_budget.window_tokens`` came from. ``live_compressor`` is the
#: window the turn's compressor held when the prompt went out (the
#: ``context_compaction`` row), so a custom-provider or local model whose config
#: names ``model.context_length`` gets its own window; ``static_map`` is the
#: name match over upstream's ``DEFAULT_CONTEXT_LENGTHS``, used only when the
#: turn recorded none.
WINDOW_BASIS_LIVE_COMPRESSOR = "live_compressor"


WINDOW_BASIS_STATIC_MAP = "static_map"


def _metered_assembled_tokens(turn_usage: dict[str, Any] | None) -> int | None:
    """The assembled-context size as the provider metered it, or None.

    Row 1 of the usage ledger is the only honest answer: that call carried the
    system prompt + user message + tool schemas and nothing else. Later calls
    also carry tool results (loop growth), which is turn burn, not context size.
    A single-call turn's total is by definition its first call.
    """
    if not isinstance(turn_usage, dict):
        return None
    first = turn_usage.get("first_call_prompt_tokens")
    if type(first) is int and first > 0:
        return first
    api_calls = turn_usage.get("api_calls")
    prompt_tokens = turn_usage.get("prompt_tokens")
    if type(api_calls) is int and api_calls == 1 and type(prompt_tokens) is int and prompt_tokens > 0:
        return prompt_tokens
    return None


def _profile_snapshot_skill_names(profile: str) -> list[str]:
    """Skill names compiled into the profile's prompt (the skills snapshot).

    Used when a persona declares no per-agent skill subset (e.g. a bare profile
    identity) — the profile still compiles its skills snapshot into the prompt,
    so reporting zero would contradict the loaded `.skills_prompt_snapshot.json`.
    """
    try:
        profile_dir = get_profile_dir(profile)
    except Exception:
        return []
    if profile_dir is None:
        return []
    path = profile_dir / ".skills_prompt_snapshot.json"
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    entries = data.get("skills") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    names: list[str] = []
    for entry in entries:
        if isinstance(entry, dict):
            name = str(entry.get("skill_name") or entry.get("frontmatter_name") or "").strip()
            if name:
                names.append(name)
    return names


def _count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _amount(value: Any, basis: str, *, measured: bool = False) -> dict:
    count = _count(value)
    state = "measured" if measured else "estimated"
    return {"state": state if count is not None else "unavailable", "value": count, "basis": basis}


def _size_estimate(size: Any, unit: str = "chars") -> dict:
    size = _count(size)
    if size is None or 0 < size < 4:
        return _amount(None, f"{unit}_below_resolution" if size else f"{unit}_unavailable")
    return _amount(size // 4, f"{unit}_div_4")


def _budget_amounts(row: dict) -> tuple[dict, dict]:
    budget = row.get("context_budget")
    budget = budget if isinstance(budget, dict) else {}
    basis = budget.get("used_basis")
    # No budget bar when capacity is unknown. The first-call receipt still stands.
    metered = _metered_assembled_tokens(row.get("turn_usage"))
    if metered is not None:
        total = _amount(metered, BUDGET_BASIS_METERED_FIRST_CALL, measured=True)
    elif basis in (BUDGET_BASIS_ESTIMATE_MESSAGES_ONLY, BUDGET_BASIS_ESTIMATE_WITH_TOOLS,
                   BUDGET_BASIS_METERED_FIRST_CALL):
        total = _amount(budget.get("used_tokens"), basis, measured=basis == BUDGET_BASIS_METERED_FIRST_CALL)
    else:
        total = _amount(None, "usage_unavailable")
    source = budget.get("window_basis")
    if source in (WINDOW_BASIS_STATIC_MAP, WINDOW_BASIS_LIVE_COMPRESSOR):
        window = _amount(budget.get("window_tokens"), source, measured=source == WINDOW_BASIS_LIVE_COMPRESSOR)
    else:
        window = _amount(None, "capacity_unavailable")
    return total, window


def _item(key: str, tier: str, relation: str, amount: dict, parent: str | None = None) -> dict:
    return {"id": key, "parent_id": parent, "tier": tier, "relation": relation, "amount": amount}


def _capture_items(record: dict, key: str):
    rows = record.get(key)
    if isinstance(rows, list):
        for index, row in enumerate(rows):
            if isinstance(row, dict):
                yield index, row


def _message_tier(message: dict) -> str:
    if message.get("role") == "system":
        return "system"
    if message.get("source") == "mission_chat_user_message":
        return "current_input"
    if message.get("source") == "conversation_history":
        return "history"
    return "unclassified"


def _input_partition(final: dict, tools: dict) -> list[dict]:
    # The captured message array and serialized schema are disjoint. A transcript
    # preview is not the history sent after compression. Never infer it by subtraction.
    leaves = [_item(f"messages/{index}", _message_tier(message), "partition",
                    _size_estimate(message.get("bytes"), "bytes"))
              for index, message in _capture_items(final, "messages")]
    tiers = {item["tier"] for item in leaves}
    for tier in ("system", "history", "current_input"):
        if tier not in tiers:
            leaves.append(_item(tier, tier, "partition", _amount(None, "not_captured")))
    leaves.append(_item("tool_schema", "tools", "partition", _size_estimate(tools.get("json_bytes"), "bytes")))
    return leaves


def _system_detail(final: dict, system_id: str | None):
    for index, section in _capture_items(final, "system_prompt_sections"):
        key = f"system_prompt_sections/{index}"
        yield _item(key, "system", "contains", _size_estimate(section.get("chars")), system_id)
        for seq, block in _capture_items(section, "blocks"):
            yield _item(f"{key}/blocks/{seq}", "system", "reference", _size_estimate(block.get("chars")), key)


def _file_amount(file: dict) -> dict:
    # token_estimate describes the file on disk, not its prompt contribution.
    if "prompt_chars" in file:
        return _size_estimate(file["prompt_chars"])
    estimate = _count(file.get("prompt_token_estimate"))
    return _amount(estimate or None, "prompt_token_estimate")


def _capture_references(row: dict, tools: dict, parents: dict):
    files = list(_capture_items(row, "context_files"))
    for index, file in files:
        yield _item(f"context_files/{index}", "system", "reference", _file_amount(file),
                    parents.get("system") if file.get("prompt_included") is True else None)
    for index, layer in _capture_items(row, "prompt_layers"):
        location = str(layer.get("injection_location") or "")
        tier = "system" if location.startswith("system_") else {
            "conversation_history": "history", "user_turn": "current_input",
        }.get(location, "unclassified")
        amount = _size_estimate(layer.get("chars"))
        parent = parents.get(tier) if layer.get("included") is True else None
        source = layer.get("source_context_file")
        matches = [(i, file) for i, file in files if source and file.get("name") == source]
        if len(matches) == 1:
            seq, file = matches[0]
            parent, amount = f"context_files/{seq}", _file_amount(file)
        elif "chars" not in layer:
            amount = _amount(_count(layer.get("token_estimate")) or None, "layer_token_estimate")
        yield _item(f"prompt_layers/{index}", tier, "reference", amount, parent)
    for index, _ in _capture_items(row, "chat_history_context"):
        yield _item(f"chat_history_context/{index}", "history", "reference", _amount(None, "preview_only"))
    sizes = tools.get("per_tool_chars")
    if isinstance(sizes, dict):
        for name, size in sizes.items():
            yield _item(f"tool_schema/per_tool_chars/{name}", "tools", "reference", _size_estimate(size), "tool_schema")


def capture_answer(row: dict | None, revision: int, **target: str) -> dict:
    """Keep publication order private and derived detail off the persisted and frame rows."""
    if row is None:
        return {"found": False, **target, "read_revision": revision}
    answer = dict(row, read_revision=revision, breakdown=_capture_breakdown(row))
    answer.pop("capture_order", None)
    return answer


def _capture_breakdown(row: dict) -> dict:
    """One authorized capture. Only partition leaves account for distinct input.

    Item IDs address the source inside this capture. References may overlap.
    Coverage describes the partition, never agreement of an estimate with a meter.
    """
    total, window = _budget_amounts(row)
    final = row.get("final_model_input")
    final = final if isinstance(final, dict) else {}
    tools = final.get("tool_schema")
    tools = tools if isinstance(tools, dict) else {}
    leaves = _input_partition(final, tools)
    parents = {}
    for leaf in leaves:
        tier = leaf["tier"]
        if leaf["id"].startswith("messages/"):
            parents[tier] = None if tier in parents else leaf["id"]
    items = [*leaves, *_system_detail(final, parents.get("system")), *_capture_references(row, tools, parents)]
    complete = (total["value"] is not None and total["basis"] != BUDGET_BASIS_ESTIMATE_MESSAGES_ONLY
                and all(item["tier"] != "unclassified" and item["amount"]["value"] is not None for item in leaves))
    available = total["value"] is not None or any(item["amount"]["value"] is not None for item in items)
    return {"unit": "tokens", "coverage": "complete" if complete else "partial" if available else "unavailable",
            "total": total, "window": window, "items": items}
