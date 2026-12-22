"""G9 B16: what a turn of before the session owner stored about its prompt, broken down by both read doors."""

from agent_runtime.serve import serve_rpc
from tests.agent_runtime.chat_seed import old_prompt_row

LANE = {"persona_instance_id": "inst", "session_id": "chat"}


def _read(method="chat", **params):
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id="b16", method=f"runtime.prompt_context.{method}",
                                         params=params or LANE))


def _save(key, **fields):
    old_prompt_row(dict(LANE, context_id=key, **fields))


def _exact(key):
    return _read("show", context_id=key)["result"]


def _meter(tokens):
    return dict(used_tokens=tokens, used_basis="metered_first_call")


def _known_capture():
    row = dict(LANE, context_id="known", context_files=[
        dict(name="SOUL.md", token_estimate=999, prompt_chars=16, prompt_included=True),
        dict(name="memory", token_estimate=999),
        dict(name="config", prompt_chars=0, prompt_included=False),
        dict(name="tiny", prompt_chars=3),
    ], prompt_layers=[
        dict(injection_location="system_context", source_context_file="SOUL.md", included=True),
        dict(injection_location="user_turn", included=True),
        dict(injection_location="system_stable", chars=12, included=True),
    ], chat_history_context=[dict(text="preview only")])
    final = dict(messages=[
        dict(role="system", bytes=80, content="é" * 40, source="hermes_system_prompt"),
        dict(role="user", bytes=12, content="abc", source="mission_chat_user_message"),
    ], system_prompt_sections=[dict(start_char=0, end_char=24, chars=24, blocks=[dict(chars=8)])],
        tool_schema=dict(json_bytes=40, per_tool_chars={"lookup": 32}),
        context_compaction=dict(context_length=8192, effective_threshold_tokens=7000))
    return dict(row, capture_revision=1, capture_order=1, final_model_input=final,
                turn_usage=dict(first_call_prompt_tokens=87, api_calls=3, prompt_tokens=500),
                context_budget=dict(used_tokens=87, used_basis="metered_first_call", window_tokens=8192,
                                    window_basis="live_compressor"))


def test_one_capture_counts_each_span_once_and_keeps_unknowns():
    old_prompt_row(_known_capture())
    latest = _read()["result"]
    exact = _exact("known")
    detail = exact["breakdown"]
    assert detail == latest["breakdown"]
    assert detail["unit"] == "tokens" and detail["coverage"] == "partial"
    assert detail["total"] == dict(value=87, basis="metered_first_call", state="measured")
    assert detail["window"] == dict(value=8192, basis="live_compressor", state="measured")
    items = {item["id"]: item for item in detail["items"]}
    assert len(items) == len(detail["items"])
    assert all(item["parent_id"] is None or item["parent_id"] in items for item in items.values())
    leaves = {key: (item["tier"], item["amount"]["value"]) for key, item in items.items()
              if item["relation"] == "partition"}
    assert leaves == {"messages/0": ("system", 20), "messages/1": ("current_input", 3),
                      "tool_schema": ("tools", 10), "history": ("history", None)}
    assert items["system_prompt_sections/0"]["relation"] == "contains"
    assert items["system_prompt_sections/0/blocks/0"]["amount"]["value"] == 2
    assert items["prompt_layers/0"]["parent_id"] == "context_files/0"
    assert items["prompt_layers/1"]["tier"] == "current_input"
    assert items["prompt_layers/2"]["amount"]["value"] == 3
    assert items["context_files/0"]["amount"]["value"] == 4
    assert items["tool_schema/per_tool_chars/lookup"]["amount"]["value"] == 8
    for key in ("context_files/0", "tool_schema/per_tool_chars/lookup", "prompt_layers/0"):
        assert items[key]["relation"] == "reference" and items[key]["amount"]["state"] == "estimated"
    for key in ("history", "context_files/1", "context_files/3", "chat_history_context/0"):
        assert items[key]["amount"]["value"] is None and items[key]["amount"]["state"] == "unavailable"
    assert items["context_files/2"]["amount"]["value"] == 0
    assert "capture_order" not in exact


def test_partial_and_absent_measures_are_not_zero_or_a_meter():
    _save("empty", context_budget=_meter(False))
    detail = _exact("empty")["breakdown"]
    assert detail["coverage"] == "unavailable"
    assert detail["window"]["value"] is None and detail["total"]["value"] is None
    _save("estimate", context_budget=dict(used_tokens=18, used_basis="estimate_messages_only",
                                           window_tokens=100, window_basis="static_map"))
    detail = _exact("estimate")["breakdown"]
    assert detail["total"]["state"] == detail["window"]["state"] == "estimated"
    assert detail["coverage"] == "partial"


def test_both_limits_include_the_derived_items():
    _save("cap", prompt_layers=[{}] * 6500)
    for reply in (_read(), _read("show", context_id="cap")):
        assert reply["error"]["code"] == 4130
