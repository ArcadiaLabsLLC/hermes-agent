"""G9 B16 through both read doors, the real publication store and scoped list watchers."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from agent_runtime import prompt_observability as prompts
from agent_runtime.prompt_observability import context_store
from agent_runtime.serve import release_all, serve_rpc
from tests.agent_runtime.test_chat_list_moves_push import _Watcher
from tests.agent_runtime.test_instance_conversation_owner import OWNER, OTHER, chat_head  # noqa: F401
from tests.agent_runtime.test_operator_session_inspection import target
from tests.agent_runtime.test_serve_rpc_open_chat import placed_agent, qa_persona  # noqa: F401

LANE = {"persona_instance_id": "inst", "session_id": "chat"}


def _read(method="chat", **params):
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id="b16", method=f"runtime.prompt_context.{method}",
                                         params=params or LANE))


def _save(key, **fields):
    prompts.persist_prompt_observability_context(dict(LANE, context_id=key, **fields))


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
    prompts.attach_prompt_observability_turn_results(
        row, final_model_input=final, model_selection={"effective_model": "test-model"},
        turn_usage=dict(first_call_prompt_tokens=87, api_calls=3, prompt_tokens=500))
    return row


def test_one_capture_counts_each_span_once_and_keeps_unknowns():
    row = _known_capture()
    prompts.persist_prompt_observability_context(row)
    latest = _read()["result"]
    exact = _exact("known")
    assert latest["capture_revision"] == exact["capture_revision"] > 0
    assert exact["read_revision"] > latest["read_revision"]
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
    disk = json.loads((prompts.prompt_observability_dir() / "known.json").read_text(encoding="utf-8"))
    assert "capture_revision" not in row and "capture_order" not in exact
    assert not {"read_revision", "breakdown"}.intersection(disk)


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


def test_a_meter_survives_unknown_capacity_and_stale_estimates():
    _save("unknown", turn_usage={"first_call_prompt_tokens": 98, "api_calls": 3, "prompt_tokens": 615})
    _save("unknown", context_budget={"used_tokens": 5, "used_basis": "estimate_messages_only"})
    detail = _exact("unknown")["breakdown"]
    assert detail["total"] == dict(value=98, state="measured", basis="metered_first_call")
    assert detail["window"]["state"] == "unavailable"


def test_late_meter_and_archive_restart_never_reorder_the_pointer():
    _save("old")
    _save("new")
    _save("old", context_budget=_meter(6))
    assert (prompts.prompt_observability_dir() / "old.json").exists()
    assert _read()["result"]["context_id"] == "new"
    _save("old")
    late = _exact("old")
    assert late["breakdown"]["total"]["value"] == 6
    _save("new", context_budget=_meter(11))
    latest = _read()["result"]
    assert latest["capture_revision"] > late["capture_revision"]
    prompts.prompt_observability_index_path().unlink()
    _save("old", context_budget=_meter(9))
    assert _read()["result"]["context_id"] == "new"
    _save("third")
    _save("old", context_budget=_meter(7))
    archived = _exact("old")
    assert not (prompts.prompt_observability_dir() / "old.json").exists()
    assert _read()["result"]["context_id"] == "third"
    prompts.prompt_observability_index_path().unlink()
    _save("fourth")
    assert _read()["result"]["capture_revision"] > archived["capture_revision"] > latest["capture_revision"]
    assert _exact("old")["breakdown"]["total"]["value"] == 7


def test_a_publication_cannot_pass_a_held_index_lock():
    from agent_runtime.vocabulary import HarnessLockReentered, hold_file_lock

    with hold_file_lock(prompts.prompt_observability_index_path().with_suffix(".lock"), timeout_seconds=1):
        with pytest.raises(HarnessLockReentered):
            _save("held")
    assert _exact("held")["found"] is False


def test_recover_between_row_and_index_replaces(monkeypatch):
    _save("one")
    with monkeypatch.context() as patch:
        def interrupt(*args, **kwargs):
            raise OSError("before pointer publication")

        patch.setattr(context_store, "_index_and_retain_after_persist", interrupt)
        with pytest.raises(OSError):
            _save("two")
    saved = _exact("two")
    _save("one", context_budget=_meter(3))
    assert _read()["result"]["context_id"] == "two"
    assert _exact("one")["capture_revision"] > saved["capture_revision"]
    with pytest.raises(ValueError):
        _save("one", session_id="different")


def test_only_latest_publication_notifies_and_only_its_reader(placed_agent):
    params = target(placed_agent["persona_instance_id"])
    lane = {key: params[key] for key in LANE}
    owner, other = _Watcher("capture-owner", OWNER), _Watcher("capture-other", OTHER)
    try:
        for key, tokens in (("x", 10), ("y", 12), ("x", 15), ("y", 17)):
            _save(key, **lane, context_budget=_meter(tokens))
        assert owner.moves() == [(lane["session_id"], "context_changed")] * 3
        assert not other.moves()
        assert _read("chat", **lane, client_scope=OTHER)["error"]["data"]["reason"] == "conversation_owner_changed"
        denied = _read("show", context_id="y", client_scope=OTHER)["result"]
        assert set(denied) == {"found", "context_id", "read_revision"} and not denied["found"]
    finally:
        release_all("capture-owner")
        release_all("capture-other")
        from agent_runtime.serve.socket import list_changes

        follower = list_changes._follower
        if follower:
            follower.join(timeout=3)
            assert not follower.is_alive()


def test_both_limits_include_the_derived_items():
    _save("cap", prompt_layers=[{}] * 6500)
    for reply in (_read(), _read("show", context_id="cap")):
        assert reply["error"]["code"] == 4130


_WORKER = """
import sys
from pathlib import Path
from agent_runtime import install_roots
from agent_runtime.prompt_observability import persist_prompt_observability_context
install_roots.store_root = lambda: Path(sys.argv[1])
for seq in range(6):
    persist_prompt_observability_context(dict(context_id=sys.argv[2]+str(seq),
        persona_instance_id="inst", session_id="chat"))
"""


@pytest.mark.timeout(90)
def test_independent_processes_share_one_publication_clock():
    root = prompts.prompt_observability_dir().parent

    def run(prefix):
        subprocess.run([sys.executable, "-c", _WORKER, str(root), prefix], check=True, timeout=60)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(run, "abc"))
    revisions = [_exact(f"{prefix}{seq}")["capture_revision"] for prefix in "abc" for seq in range(6)]
    assert len(set(revisions)) == len(revisions)
    assert _read()["result"]["capture_revision"] == max(revisions)
    assert len(list(prompts.prompt_observability_dir().glob("*.json"))) == 2
