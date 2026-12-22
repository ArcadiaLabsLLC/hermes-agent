
import agent.prompt_builder as _owner_agent_prompt_builder
from pathlib import Path

import pytest


import json

from agent_runtime.chat_turn import patch_diffs_dir
from agent_runtime.agents import safe_progress_payload
from agent_runtime.vocabulary import REDACTED_SECRET_LINE
from agent_runtime.chat_turn.engine.profile_runner.dispatch_payloads import _agent_chat_target_label
from agent_runtime.chat_turn.engine.profile_runner.progress import _progress_adapter
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _tool_finished_payload, _tool_started_payload, _todo_items_from, _todo_state_payload
from agent_runtime.chat_turn.record.plan_fields import _TODO_STATE_MAX_CONTENT, _TODO_STATE_MAX_ITEMS


def test_system_prompt_section_receipts_address_exact_three_tiers(monkeypatch):
    from types import SimpleNamespace

    from agent_runtime.chat_turn.engine.profile_runner.system_prompt_sections import _system_prompt_section_receipts
    import agent.system_prompt as system_prompt_module

    parts = {
        "stable": "stable foundation",
        "context": "mission context\nwith two lines",
        "volatile": "volatile profile",
    }
    monkeypatch.setattr(
        system_prompt_module,
        "build_system_prompt_parts",
        lambda agent, system_message=None: parts,
    )
    joined = "\n\n".join(parts.values())

    sections = _system_prompt_section_receipts(
        agent=SimpleNamespace(),
        system_message="mission context",
        system_prompt=joined,
        captured_content=joined,
    )

    assert [section["kind"] for section in sections] == [
        "stable",
        "context",
        "volatile",
    ]
    assert [
        joined[section["start_char"] : section["end_char"]]
        for section in sections
    ] == list(parts.values())
    assert all(section["truncated"] is False for section in sections)


def test_system_prompt_section_receipts_fail_closed_on_cached_prompt_drift(
    monkeypatch,
):
    from types import SimpleNamespace

    from agent_runtime.chat_turn.engine.profile_runner.system_prompt_sections import _system_prompt_section_receipts
    import agent.system_prompt as system_prompt_module

    monkeypatch.setattr(
        system_prompt_module,
        "build_system_prompt_parts",
        lambda agent, system_message=None: {
            "stable": "new stable",
            "context": "new context",
            "volatile": "new volatile",
        },
    )

    assert (
        _system_prompt_section_receipts(
            agent=SimpleNamespace(),
            system_message="new context",
            system_prompt="cached prompt from an older turn",
            captured_content="cached prompt from an older turn",
        )
        == []
    )


def _terminal_default_timeout() -> int:
    import tools.terminal_tool as terminal

    return int(terminal._get_env_config()["timeout"])


def test_progress_adapter_enriches_tool_progress_started_event():
    events = []
    cb = _progress_adapter(events.append, "run.progress")

    cb("tool.started", "terminal", "run tests", {"command": "pytest"})

    assert events == [
        {
            "type": "run.progress",
            "phase": "tool",
            "step": "tool_started",
            "tool_name": "terminal",
            "status": "started",
            "summary": "Started tool terminal: pytest",
            "command_label": "pytest",
            "command_full": "pytest",
            # RW3: the foreground deadline, off the terminal tool's own config.
            "timeout_seconds": _terminal_default_timeout(),
        }
    ]


def test_progress_adapter_enriches_tool_lifecycle_started_event():
    events = []
    cb = _progress_adapter(events.append, "run.tool.started")

    cb("call_1", "terminal", {"command": "pytest"})

    assert events == [
        {
            "type": "run.tool.started",
            "phase": "tool",
            "step": "tool_started",
            "tool_name": "terminal",
            "status": "started",
            "summary": "Started tool terminal: pytest",
            "command_label": "pytest",
            "command_full": "pytest",
            # RW3: the foreground deadline, off the terminal tool's own config.
            "timeout_seconds": _terminal_default_timeout(),
            # RW5: the runner's call id (args[0]) rides the run.tool.* lane.
            "tool_call_id": "call_1",
        }
    ]


def test_progress_adapter_never_publishes_tool_completed_on_its_own():
    """``tool.completed`` is half of the ONE finished event ``run.tool.finished``
    publishes (``ToolFinishJoin``); a second ``tool_finished`` on ``run.progress``
    is the twin that said "failed" beside a "passed" on 2026-10-01.

    *Positive control:* ``tool.started`` on the same adapter still publishes, so
    the empty list is this event's absence, not a dead adapter.
    """

    events = []
    cb = _progress_adapter(events.append, "run.progress")

    cb("tool.completed", "terminal", None, None, duration=1.25, is_error=False, result={"exit_code": 0})
    assert events == []

    cb("tool.started", "terminal", "pytest", {"command": "pytest"})
    assert [event["step"] for event in events] == ["tool_started"]


def test_progress_adapter_enriches_tool_lifecycle_finished_event():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb("call_1", "terminal", {"command": "pytest"}, {"exit_code": 0})

    assert events == [
        {
            "type": "run.tool.finished",
            "phase": "tool",
            "step": "tool_finished",
            "tool_name": "terminal",
            "status": "passed",
            "exit_code": 0,
            "outcome": "passed",
            "summary": "Finished tool terminal: passed",
            "command_label": "pytest",
            "command_full": "pytest",
            "tool_call_id": "call_1",
        }
    ]


def test_progress_adapter_surfaces_operator_command_and_scrubbed_output():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb(
        "call_1",
        "terminal",
        {"command": "rg --files /home/x/foo"},
        {"exit_code": 1, "output": "line1\napi_key=SECRET\n/home/x/foo/bar.dart"},
    )

    payload = events[0]
    # Operator command keeps the path (unlike the path-stripped command_label).
    assert payload["command_full"] == "rg --files /home/x/foo"
    # The Telegram-safe label shortens the absolute path instead of dropping.
    assert payload["command_label"] == "rg --files …/foo"
    # Output is surfaced for terminal-class tools, with the secret LINE redacted
    # whole and the path line kept.
    assert payload["output"] == f"line1\n{REDACTED_SECRET_LINE}\n/home/x/foo/bar.dart"
    assert payload["exit_code"] == 1


def test_progress_adapter_does_not_surface_output_for_non_terminal_tools():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb("call_1", "read_file", {"path": "mission.md"}, {"output": "file body here"})

    assert "output" not in events[0]


def test_progress_adapter_records_target_for_read_and_search_tools():
    events = []
    cb = _progress_adapter(events.append, "run.tool.started")

    cb("call_1", "read_file", {"path": "lib/features/library/petdex_menu.dart"})
    cb("call_2", "search_files", {"pattern": "PetdexTile", "path": "lib/features/library"})

    read_payload, search_payload = events
    assert read_payload["target_label"] == "lib/features/library/petdex_menu.dart"
    assert read_payload["summary"] == "Started tool read_file: lib/features/library/petdex_menu.dart"
    assert search_payload["target_label"] == "PetdexTile in lib/features/library"
    assert search_payload["summary"] == "Started tool search_files: PetdexTile in lib/features/library"


def test_progress_adapter_agent_chat_send_carries_structured_dispatch_fields():
    events = []
    cb = _progress_adapter(events.append, "run.tool.started")

    order = (
        "From Neko Mission Lead: run a bounded backend health check.\n"
        "Keep it lightweight; no repo commits.\n"
        "Report the one-line result back."
    )
    invocation = {"target": "backend_dev", "message": order}
    cb("call_1", "agent_chat_send", invocation)

    payload = events[0]
    # G2 structured fields: the target chip + the FULL order, newlines preserved
    # (NOT whitespace-collapsed like the prose target_label).
    assert payload["dispatch_target"] == "backend_dev"
    assert payload["dispatch_order"] == order
    assert "\n" in payload["dispatch_order"]
    # Backward-compat: the prose target_label + summary are byte-identical to
    # what the (unchanged) label helper produces — the new keys are additive.
    expected_label = _agent_chat_target_label("agent_chat_send", invocation)
    assert payload["target_label"] == expected_label
    assert payload["summary"] == f"Started tool agent_chat_send: {expected_label}"
    # The prose label is still a single, 90-char-excerpted line.
    assert "\n" not in payload["target_label"]
    assert len(payload["target_label"]) <= len("→ backend_dev: ") + 90


def test_agent_chat_dispatch_order_scrubs_secret_values_and_target_is_capped():
    events = []
    cb = _progress_adapter(events.append, "run.tool.started")

    order = "Line one is fine.\napi_key=SUPERSECRET is scrubbed\nLine three is fine."
    cb("call_1", "agent_chat_send", {"target": "q" * 200, "message": order})

    payload = events[0]
    # A line carrying a secret assignment goes whole; every other line survives in order.
    assert payload["dispatch_order"] == f"Line one is fine.\n{REDACTED_SECRET_LINE}\nLine three is fine."
    assert "SUPERSECRET" not in payload["dispatch_order"]
    # Target persona capped at 120.
    assert len(payload["dispatch_target"]) == 120


def test_agent_chat_dispatch_order_caps_at_1500_with_a_cut_marker():
    events = []
    cb = _progress_adapter(events.append, "run.tool.started")

    cb("call_1", "agent_chat_send", {"target": "dev", "message": "x" * 4000})

    assert events[0]["dispatch_order"] == "x" * 1500 + "\n…(rest truncated)…"


def test_non_dispatch_tool_has_no_dispatch_fields():
    events = []
    cb = _progress_adapter(events.append, "run.tool.started")

    cb("call_1", "read_file", {"path": "lib/features/library/petdex_menu.dart"})

    assert "dispatch_target" not in events[0]
    assert "dispatch_order" not in events[0]


def test_progress_adapter_recovers_patch_files_from_diff_headers():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: lib/features/library/petdex_menu.dart\n"
        "@@\n-old\n+new\n"
        "*** Add File: test/features/library/petdex_menu_test.dart\n"
        "+content\n"
        "*** End Patch\n"
    )
    # Result carries NO file list — the live failure shape ("changed-file list
    # unavailable"); the diff headers are the only record of the edit.
    cb("call_1", "patch", {"patch": patch_text}, {"success": True})

    payload = events[0]
    assert payload["changed_paths"] == [
        "lib/features/library/petdex_menu.dart",
        "test/features/library/petdex_menu_test.dart",
    ]
    assert payload["changed_files"] == ["petdex_menu.dart", "petdex_menu_test.dart"]
    assert payload["summary"].startswith("Patched 2 files:")


def test_progress_adapter_recovers_patch_files_from_unified_diff():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    diff_text = (
        "diff --git a/lib/a.dart b/lib/a.dart\n"
        "--- a/lib/a.dart\n"
        "+++ b/lib/a.dart\n"
        "@@ -1 +1 @@\n-x\n+y\n"
    )
    cb("call_1", "apply_patch", {"diff": diff_text}, {"success": True})

    assert events[0]["changed_paths"] == ["lib/a.dart"]
    assert events[0]["changed_files"] == ["a.dart"]


def test_progress_adapter_marks_string_error_lifecycle_result_failed():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb("call_1", "terminal", {"command": "pytest"}, "ERROR: command failed")

    assert events == [
        {
            "type": "run.tool.finished",
            "phase": "tool",
            "step": "tool_finished",
            "tool_name": "terminal",
            "status": "failed",
            "summary": "Finished tool terminal: failed",
            "command_label": "pytest",
            "command_full": "pytest",
            "outcome": "failed",
            # A string lifecycle result is the error itself — real signal for
            # the console's Result dropdown (scrubbed + bounded like all IO).
            "tool_result": "ERROR: command failed",
            "tool_call_id": "call_1",
        }
    ]


def test_progress_adapter_summarizes_patch_tool_result_without_raw_diff():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb(
        "call_1",
        "patch",
        {"path": "private/absolute/path.dart"},
        {
            "success": True,
            "files_modified": [
                "lib/features/mission_control/mission_control_page.dart",
                "test/features/mission_control/mission_control_page_test.dart",
            ],
            "diff": "SECRET raw diff should never be persisted",
        },
    )

    payload = dict(events[0])
    # The diff produced an artifact, so the payload names WHERE it was written
    # and how big the change was. The path is a tmp_path under the isolated
    # store root, so it is checked separately from the pinned shape below.
    artifact = payload.pop("patch_artifact")
    assert Path(artifact).exists()
    assert Path(artifact).parent == patch_diffs_dir()
    assert events == [payload | {"patch_artifact": artifact}]
    assert payload == {
        "type": "run.tool.finished",
        "phase": "dev_work",
        "step": "patch",
        "tool_name": "patch",
        "status": "passed",
        "outcome": "passed",
        "tool_call_id": "call_1",
        "summary": "Patched 2 files: mission_control_page.dart, mission_control_page_test.dart",
        "detail": "Changed files: mission_control_page.dart, mission_control_page_test.dart",
        "patch_summary": "Patched 2 files",
        "changed_files": ["mission_control_page.dart", "mission_control_page_test.dart"],
        # Operator lane keeps the repo-RELATIVE paths (absolute paths and
        # secret-looking names never make it in — see the write_file test).
        "changed_paths": [
            "lib/features/mission_control/mission_control_page.dart",
            "test/features/mission_control/mission_control_page_test.dart",
        ],
        "files_touched": 2,
        "patch_mode": "replace",
        # The diff BODY is not here and never will be — only its size.
        "patch_adds": 0,
        "patch_dels": 0,
    }
    # THE withholding claim: the secret diff text reached the artifact file on
    # this machine and nothing else. It is not in the payload under any key.
    encoded = repr(payload)
    assert "SECRET raw diff" not in encoded
    assert "private/absolute/path.dart" not in encoded
    assert Path(artifact).read_text(encoding="utf-8") == (
        "SECRET raw diff should never be persisted"
    )


def test_patch_payload_carries_the_artifact_when_the_result_is_a_json_string():
    """The shape the real agent loop delivers (``agent/tool_executor.py`` hands
    the callback the tool's ``json.dumps`` string, not the parsed dict)."""

    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")
    diff = "--- a/x.py\n+++ b/x.py\n@@ -1 +1,2 @@\n-old\n+new\n+extra\n"

    cb(
        "call_1",
        "patch",
        {"mode": "replace", "path": "lib/x.py"},
        json.dumps({"success": True, "diff": diff, "files_modified": ["lib/x.py"]}),
    )

    payload = events[0]
    assert payload["patch_adds"] == 2
    assert payload["patch_dels"] == 1
    assert payload["patch_mode"] == "replace"
    assert Path(payload["patch_artifact"]).read_text(encoding="utf-8") == diff


def test_failed_patch_carries_no_artifact_fields():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb(
        "call_1",
        "patch",
        {"mode": "patch", "patch": "*** Begin Patch"},
        {"success": False, "error": "Failed to parse patch", "diff": "unused"},
    )

    payload = events[0]
    assert payload["status"] == "failed"
    # The mode is a fact about the CALL, so it survives a failure; the artifact
    # is a fact about a change that never happened, so it does not exist.
    assert payload["patch_mode"] == "patch"
    assert "patch_artifact" not in payload
    assert "patch_adds" not in payload
    assert "patch_dels" not in payload


def test_patch_mode_defaults_per_tool_and_rejects_an_unknown_token():
    started = []
    cb = _progress_adapter(started.append, "run.tool.finished")

    # apply_patch is V4A-only upstream, so its default is the V4A grammar.
    cb("c1", "apply_patch", {"diff": "*** Begin Patch"}, {"success": True})
    # An unrecognized mode falls back to the tool default rather than putting
    # caller-supplied prose on the wire.
    cb("c2", "patch", {"mode": "../../etc/passwd"}, {"success": True})
    cb("c3", "patch", {"mode": "patch"}, {"success": True})

    assert [event["patch_mode"] for event in started] == ["patch", "replace", "patch"]


def test_a_twelve_file_patch_payload_stays_under_the_event_cap():
    """The 4KB event payload cap, with the artifact path and counts riding a
    payload that already carries twelve changed paths. Dev-work events carry no
    tool_input/tool_result, which is where the headroom comes from."""

    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")
    files = [f"lib/features/mission_control/agent_chat/module_number_{i}.dart" for i in range(12)]
    diff = "".join(
        f"--- a/{name}\n+++ b/{name}\n@@ -1 +1 @@\n-a\n+b\n" for name in files
    )

    cb(
        "call_1",
        "patch",
        {"mode": "patch"},
        {"success": True, "files_modified": files, "diff": diff},
    )

    safe = safe_progress_payload("run.tool.finished", events[0])
    assert "patch_artifact" in safe
    assert len(json.dumps(safe).encode("utf-8")) < 4096


def test_progress_adapter_summarizes_write_file_as_dev_work_without_absolute_path():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb(
        "call_2",
        "write_file",
        {"path": "C:/Users/beast/project/lib/private_token.dart"},
        {"success": True, "path": "C:/Users/beast/project/lib/customize_order.dart"},
    )

    assert events == [
        {
            "type": "run.tool.finished",
            "phase": "dev_work",
            "step": "write_file",
            "tool_name": "write_file",
            "status": "passed",
            "outcome": "passed",
            "summary": "Wrote code files: 2 files",  # a secret WORD in a name is not a secret
            "detail": "Changed files: customize_order.dart, private_token.dart",
            "file_summary": "Wrote code files",
            "changed_files": ["customize_order.dart", "private_token.dart"],
            "files_touched": 2,
            "tool_call_id": "call_2",
        }
    ]
    encoded = repr(events)
    assert "C:/Users" not in encoded


def test_progress_adapter_sanitizes_sensitive_tool_names_and_summaries():
    events = []
    cb = _progress_adapter(events.append, "run.progress")

    cb("tool.started", "C:/Users/example/secret_token.txt", "Authorization bearer token", {"path": "C:/Users/example/secret_token.txt"})

    assert events == [
        {
            "type": "run.progress",
            "phase": "tool",
            "step": "tool_started",
            "status": "started",
            "summary": "Started tool",
            # The tool NAME and summary are still withheld. The input record
            # and the target lane scrub secret VALUES only (2026-10-02, L2.21):
            # a file NAMED for a secret is a path, not a secret, and the
            # operator sees it (absolute, so trimmed to its trailing segments).
            "target_label": "…/Users/example/secret_token.txt",
            "tool_input": 'path: "C:/Users/example/secret_token.txt"',
        }
    ]


def test_progress_adapter_emits_single_repeated_tool_warning():
    events = []
    cb = _progress_adapter(events.append, "run.progress")

    for _ in range(7):
        cb("tool.started", "terminal", "same", {})

    warnings = [event for event in events if event.get("phase") == "runaway_warning"]
    assert len(warnings) == 1
    assert warnings[0]["severity"] == "warning"
    assert warnings[0]["step"] == "repeated_tool_event"
    assert warnings[0]["tool_name"] == "terminal"


def test_progress_adapter_flags_repeated_skill_view_as_skill_loading_fanout():
    events = []
    cb = _progress_adapter(events.append, "run.progress")

    for _ in range(4):
        cb("tool.started", "skill_view", "same", {})

    warnings = [event for event in events if event.get("phase") == "runaway_warning"]
    assert len(warnings) == 1
    assert warnings[0]["step"] == "skill_loading_fanout"
    assert warnings[0]["tool_name"] == "skill_view"
    assert "stop loading additional skills" in warnings[0]["summary"].lower()


def test_progress_adapter_summarizes_reasoning_progress_without_raw_private_text():
    events = []
    cb = _progress_adapter(events.append, "run.progress")

    cb(
        "reasoning.available",
        "Comparing proof gaps before QA handoff.",
        "C:/Users/beast/private_token.txt must not leak",
    )

    assert events == [
        {
            "type": "run.progress",
            "phase": "thinking_process",
            "step": "reasoning_summary",
            "status": "running",
            "summary": "Agent thinking process updated",
            "reasoning_summary": "Comparing proof gaps before QA handoff.",
        }
    ]


def test_progress_adapter_reads_reasoning_text_from_structured_callback_shape():
    """The conversation loop emits ("reasoning.available", "_thinking", text,
    None) — args[1] is the channel placeholder, args[2] is the reasoning. The
    adapter must record the text (paths included), never the placeholder, and
    must scrub secret VALUES in place instead of dropping the summary."""

    events = []
    cb = _progress_adapter(events.append, "run.progress")

    cb(
        "reasoning.available",
        "_thinking",
        "Reviewing docs/scratch/goal_turn_probe.md before the echo proof.\nexport api_key=sk-live-12345",
        None,
    )

    assert len(events) == 1
    summary = events[0]["reasoning_summary"]
    assert "_thinking" not in summary
    assert "docs/scratch/goal_turn_probe.md" in summary
    assert "sk-live-12345" not in repr(events)
    assert "export api_key=[REDACTED]" in summary


def test_tool_lifecycle_finished_marks_timeout_exit_code_as_failed():
    events = []
    cb = _progress_adapter(events.append, "run.tool.finished")

    cb("call_1", "terminal", {"command": "pytest"}, {"exit_code": 124, "timed_out": True})

    assert events == [
        {
            "type": "run.tool.finished",
            "phase": "tool",
            "step": "tool_finished",
            "tool_name": "terminal",
            "status": "failed",
            "exit_code": 124,
            # RW3: Hermes' own deadline is its own outcome, not a bare failure.
            "outcome": "timed_out",
            "timed_out": True,
            "summary": "Finished tool terminal: failed",
            "command_label": "pytest",
            "command_full": "pytest",
            # No output tail came back; the envelope remainder (minus the
            # exit_code echo) is the honest result record for the dropdown.
            "tool_result": "timed_out: true",
            "tool_call_id": "call_1",
        }
    ]


def test_normalize_result_carries_canonical_cache_and_reasoning():
    # finalize_turn emits the full canonical usage in the run result dict; the
    # normalizer must carry the cache/reasoning buckets through so downstream
    # accounting (persona-chat bound session, Launcher cache indicator) reads a
    # complete record rather than a lossy input/output-only subset.
    from agent_runtime.chat_turn import AgentRunResult
    from agent_runtime.chat_turn.engine.profile_runner.runner import _normalize_result

    class _Agent:
        session_id = "scratch_1"
        provider = "openai-codex"
        model = "gpt-5.6-luna"
        base_url = "https://example.invalid/v1"

    result = _normalize_result(
        {
            "final_response": "hi",
            "messages": [],
            "api_calls": 2,
            "input_tokens": 25225,
            "output_tokens": 36,
            "total_tokens": 25261,
            "cache_read_tokens": 1432576,
            "cache_write_tokens": 300,
            "reasoning_tokens": 128,
        },
        agent=_Agent(),
    )

    assert isinstance(result, AgentRunResult)
    assert result.input_tokens == 25225  # uncached, full-price remainder
    assert result.cache_read_tokens == 1432576
    assert result.cache_write_tokens == 300
    assert result.reasoning_tokens == 128


# ── T7: todo checklist state on the finished event ───────────────────────────


def _todo_result(items):
    """The JSON-string result shape `todo_tool` returns."""
    return json.dumps({"todos": items, "summary": {"total": len(items)}})


@pytest.mark.parametrize("tool_name", ["todo", "todo_list"])
def test_todo_state_payload_from_json_string_result(tool_name):
    items = [
        {"id": "1", "content": "Verify the data lane", "status": "completed"},
        {"id": "2", "content": "Ship the checklist panel", "status": "in_progress"},
        {"id": "3", "content": "Land it", "status": "pending"},
    ]
    payload = _todo_state_payload(tool_name, _todo_result(items), invocation={"todos": items})
    assert payload == items


def test_todo_state_payload_from_dict_result():
    items = [{"id": "a", "content": "one", "status": "pending"}]
    payload = _todo_state_payload("todo", {"todos": items}, invocation=None)
    assert payload == items


def test_todo_state_payload_falls_back_to_invocation_when_result_unparseable():
    items = [{"id": "x", "content": "draft", "status": "pending"}]
    payload = _todo_state_payload("todo", "not-json{", invocation={"todos": items})
    assert payload == items


def test_todo_state_payload_returns_none_for_non_todo_tool():
    assert _todo_state_payload("terminal", _todo_result([{"id": "1", "content": "c", "status": "pending"}]), None) is None


def test_todo_state_payload_returns_none_when_unrecoverable():
    # Absence (None) is reserved for a non-todo tool or an unrecoverable payload:
    # neither the result nor the invocation yields a list. A cleared list is a
    # DIFFERENT case (see test_todo_state_payload_emits_explicit_empty_on_clear).
    assert _todo_state_payload("todo", "just a string", invocation=None) is None
    assert _todo_state_payload("todo", {"summary": {}}, invocation=None) is None
    assert _todo_state_payload("todo", "not-json{", invocation="also bad") is None


def test_todo_state_payload_emits_explicit_empty_on_clear():
    # T9d: a todo WRITE whose resulting list is empty emits an explicit `[]` — the
    # cleared-checklist signal the launcher resolver uses to hide the panel —
    # distinct from absence (None). Both the JSON-string and bare-list shapes of
    # a cleared result recover an empty list.
    assert _todo_state_payload("todo", _todo_result([]), invocation=None) == []
    assert _todo_state_payload("todo", {"todos": []}, invocation=None) == []
    assert _todo_state_payload("todo", "[]", invocation=None) == []
    # A cleared result is NOT masked by a stale invocation fallback: the result's
    # empty list wins (the fallback only triggers on an unparseable result).
    assert _todo_state_payload(
        "todo", _todo_result([]), invocation={"todos": [{"id": "1", "content": "stale", "status": "pending"}]}
    ) == []
    # But a non-todo tool with an empty result is still absent, never `[]`.
    assert _todo_state_payload("terminal", _todo_result([]), invocation=None) is None


def test_todo_state_payload_normalizes_status_and_caps_content():
    long_content = "x" * (_TODO_STATE_MAX_CONTENT + 50)
    items = [
        {"id": "1", "content": long_content, "status": "bogus"},
        {"id": "", "content": "", "status": "completed"},
    ]
    payload = _todo_state_payload("todo", _todo_result(items), None)
    assert payload is not None
    assert payload[0]["status"] == "pending"  # unknown → pending
    assert len(payload[0]["content"]) == _TODO_STATE_MAX_CONTENT
    assert payload[0]["content"].endswith("…")
    assert payload[1]["id"] == "?"  # empty id → placeholder
    assert payload[1]["content"] == "(no description)"


def test_todo_state_payload_caps_item_count():
    items = [{"id": str(i), "content": f"item {i}", "status": "pending"} for i in range(_TODO_STATE_MAX_ITEMS + 20)]
    payload = _todo_state_payload("todo", _todo_result(items), None)
    assert len(payload) == _TODO_STATE_MAX_ITEMS


def test_todo_state_payload_collapses_whitespace_matching_persist_lane():
    # T9c: multi-line / multi-space todo content must be byte-identical on the
    # live `tool.finished` lane (the producer output) and the reloaded turn-store
    # lane (which re-bounds via `mission_chat_turns.safe_todo_state`). The
    # producer now collapses whitespace to the persisted `safe_assignment_text`
    # shape, so the persist re-run is a no-op and the two lanes match.
    from agent_runtime.chat_turn import safe_todo_state

    items = [
        {"id": "1", "content": "line one\nline two\n\n  trailing", "status": "in_progress"},
        {"id": "2", "content": "\ttabbed   and   spaced   ", "status": "pending"},
    ]
    live = _todo_state_payload("todo", _todo_result(items), None)
    assert live is not None
    # Whitespace collapsed (no raw newlines/tabs/double-spaces survive).
    assert live[0]["content"] == "line one line two trailing"
    assert live[1]["content"] == "tabbed and spaced"
    # The reloaded/persisted lane is byte-identical to the live lane.
    reloaded = safe_todo_state(live)
    assert reloaded == live


def test_todo_state_payload_ellipsis_survives_persist_rerun():
    # The over-cap `…` marker must also be lane-stable: the persist re-bound
    # runs safe_assignment_text over the producer's already-collapsed,
    # ellipsis-terminated content and leaves it byte-identical.
    from agent_runtime.chat_turn import safe_todo_state

    items = [{"id": "1", "content": "word " * 100, "status": "pending"}]
    live = _todo_state_payload("todo", _todo_result(items), None)
    assert live[0]["content"].endswith("…")
    assert len(live[0]["content"]) == _TODO_STATE_MAX_CONTENT
    assert safe_todo_state(live) == live


def test_todo_items_from_accepts_bare_list():
    items = [{"id": "1", "content": "c", "status": "pending"}]
    assert _todo_items_from(items) == items
    assert _todo_items_from(None) is None
    assert _todo_items_from(42) is None


def test_tool_finished_payload_carries_todo_state():
    items = [{"id": "1", "content": "do it", "status": "in_progress"}]
    payload = _tool_finished_payload(
        "run.tool.finished",
        "todo",
        duration=None,
        is_error=False,
        result=_todo_result(items),
        invocation={"todos": items},
    )
    assert payload["todo_state"] == items


def test_tool_finished_payload_omits_todo_state_for_other_tools():
    payload = _tool_finished_payload(
        "run.tool.finished",
        "skill_view",
        duration=None,
        is_error=False,
        result={"ok": True},
        invocation={"skill": "x"},
    )
    assert "todo_state" not in payload


# Generic tool input/result record (2026-07-23): every tool call gets a bounded
# key-per-line rendering of its raw invocation/result when no dedicated field
# (command_full / output / dispatch_order) captured it — the fix for the
# console's "No input or result detail was emitted for this tool call" rows.


def test_tool_started_payload_records_generic_input():
    payload = _tool_started_payload(
        "run.tool.started",
        "agent_chat_open",
        invocation={"persona_id": "dev", "instance_id": "abc"},
    )
    assert payload["tool_input"] == 'persona_id: "dev"\ninstance_id: "abc"'
    assert "command_full" not in payload


def test_tool_finished_payload_records_generic_input_and_result():
    payload = _tool_finished_payload(
        "run.tool.finished",
        "agent_chat_threads",
        duration=None,
        is_error=False,
        result={"ok": True, "threads": [{"id": "t1"}], "exit_code": 0},
        invocation={"limit": 5},
    )
    assert payload["tool_input"] == "limit: 5"
    # exit_code is echoed by its dedicated payload field, not the record.
    assert payload["tool_result"] == 'ok: true\nthreads: [{"id": "t1"}]'
    assert payload["exit_code"] == 0
    assert "output" not in payload


def test_tool_io_defers_to_dedicated_terminal_fields():
    payload = _tool_finished_payload(
        "run.tool.finished",
        "terminal",
        duration=None,
        is_error=False,
        result={"output": "42 tests passed", "exit_code": 0},
        invocation={"command": "pytest -q"},
    )
    # command_full IS the input record; output IS the result record.
    assert payload["command_full"] == "pytest -q"
    assert payload["output"] == "42 tests passed"
    assert "tool_input" not in payload
    assert "tool_result" not in payload


def test_tool_input_redacts_secret_pairs_line_by_line():
    # A line carrying a secret assignment goes whole; the other lines stay (operator_view).
    payload = _tool_started_payload(
        "run.tool.started",
        "web_fetch",
        invocation={"url": "https://example.com", "api_key": "sk-12345"},
    )
    lines = payload["tool_input"].split("\n")
    assert lines[0] == 'url: "https://example.com"'
    assert lines[1] == REDACTED_SECRET_LINE
    assert "sk-12345" not in payload["tool_input"]


def test_agent_chat_send_finished_keeps_result_but_not_duplicate_input():
    payload = _tool_finished_payload(
        "run.tool.finished",
        "agent_chat_send",
        duration=None,
        is_error=False,
        result={"ok": True, "delivered": True},
        invocation={"target": "dev", "message": "run the check"},
    )
    # The order already rides dispatch_order on the started event.
    assert "tool_input" not in payload
    assert payload["tool_result"] == "ok: true\ndelivered: true"


def test_a_finished_send_names_no_thread_or_reply_of_its_teammate():
    """RT-FU-THE-TRACE-FIELDS-FOR-A-REPLY-INSIDE-THE-SEND-RESULT-ARE-DELETED: every agent request
    sends at once and the reply arrives as its own message, so a send's finished payload names no
    thread and no reply -- not from the handle a send returns, and not from a result that still
    carries a thread and a reply, in either of its two shapes.

    KILLING MUTATION (lane w1127m-hmid, seen red): ``dispatch_payloads.py`` and ``tool_payloads.py``
    back as they were (the thread and reply producers called) -- the old-shape result yields
    ``dispatch_target_session_id`` and ``dispatch_reply``."""

    handle = {"ok": True, "dispatched": True, "dispatch_id": "dispatch_1", "session_id": None}
    old_shape = {
        "ok": True,
        "target_persona": "backend_dev",
        "reply": "health check green",
        "session_id": "persona_chat_personainst_backend_dev_bbbbbbbbbbbb",
        "chat_session_id": "persona_chat_personainst_backend_dev_bbbbbbbbbbbb",
        "persona_instance_id": "personainst_backend_dev_3ebfce41",
    }
    for result in (handle, old_shape, json.dumps(old_shape)):
        payload = _tool_finished_payload(
            "run.tool.finished",
            "agent_chat_send",
            duration=None,
            is_error=False,
            result=result,
            invocation={"target": "backend_dev", "message": "run the check"},
        )
        assert not {"dispatch_target_session_id", "dispatch_reply", "dispatch_reply_from"} & set(payload), result
        assert payload["target_label"] == "→ backend_dev: run the check"


def test_dev_work_finished_payload_never_records_raw_tool_io():
    # Dev-work policy: changed_paths/changed_files ARE the record; the raw
    # invocation (diff body, machine-absolute paths) never rides the payload.
    payload = _tool_finished_payload(
        "run.tool.finished",
        "patch",
        duration=None,
        is_error=False,
        result={"ok": True, "diff": "raw diff body"},
        invocation={"patch": "*** Update File: lib/a.dart\n+x"},
    )
    assert payload["phase"] == "dev_work"
    assert "tool_input" not in payload
    assert "tool_result" not in payload


def test_tool_input_withheld_when_every_line_is_secret():
    payload = _tool_started_payload(
        "run.tool.started",
        "web_fetch",
        invocation={"api_key": "sk-12345"},
    )
    # Every start carries an input record (w3-turn, 2026-10-01), even when its
    # one line is hidden whole.
    assert payload["tool_input"] == REDACTED_SECRET_LINE
    assert "sk-12345" not in json.dumps(payload)


def test_tool_io_newline_in_key_cannot_split_a_secret_marker():
    # Review finding (2026-07-23): a hostile/foreign dict KEY carrying a raw
    # newline used to split the marker word across two rendered lines
    # ("pass" / "word: <secret>"), defeating every per-line scrub layer.
    # Keys are now newline-STRIPPED (removed, not spaced) so the marker
    # reconstitutes on one line, and the field rule reads the key with its
    # control characters removed, so the VALUE redacts.
    payload = _tool_finished_payload(
        "run.tool.finished",
        "mcp__srv__do_thing",
        duration=None,
        is_error=False,
        result={"pass\nword": "hunter2-Xy9", "ok": True},
        invocation={"limit": 1},
    )
    assert "hunter2-Xy9" not in payload.get("tool_result", "")
    assert payload["tool_result"] == f"ok: true\n{REDACTED_SECRET_LINE}"


class _Unrenderable:
    """A value ``json.dumps(default=str)`` AND ``str()`` both raise on.

    The fixture used to be a 4000-deep nested list, which raised RecursionError
    on Python <= 3.13 and serializes fine on 3.14 (whose C recursion guard no
    longer trips at that depth) — so on 3.14 the record attached and the test
    went red over unchanged code. Raising from ``__str__`` is the failure the
    guarantee is about, on every interpreter.
    """

    def __str__(self) -> str:
        raise RecursionError("pathological result")

    __repr__ = __str__


def test_tool_io_pathological_result_never_kills_the_tool_event():
    # Review finding (2026-07-23): a result json.dumps AND str() both choke on
    # must lose only the IO record, never the whole run.tool.finished event.
    #
    # *Killing mutation:* drop the inner try/except of
    # ``operator_redaction._render_operator_kv_block``'s last-resort repr ->
    # RecursionError escapes ``_tool_finished_payload``.
    payload = _tool_finished_payload(
        "run.tool.finished",
        "parser",
        duration=None,
        is_error=False,
        result=[_Unrenderable()],
        invocation={"path": "x"},
    )
    assert payload["tool_name"] == "parser"
    assert payload["status"] == "passed"
    assert "tool_result" not in payload

    # Positive control: the same call with a renderable result DOES attach the
    # record, so the absence above is the guard working, not a lane that never
    # attaches one.
    control = _tool_finished_payload(
        "run.tool.finished",
        "parser",
        duration=None,
        is_error=False,
        result=["renderable"],
        invocation={"path": "x"},
    )
    assert "renderable" in control["tool_result"]


def test_tool_result_bounded_head_with_marker():
    payload = _tool_finished_payload(
        "run.tool.finished",
        "read_file",
        duration=None,
        is_error=False,
        result={"content": "z" * 5000},
        invocation={"path": "lib/a.dart"},
    )
    assert payload["tool_result"].endswith("…(rest truncated)…")
    assert len(payload["tool_result"]) <= 1600 + len("\n…(rest truncated)…")


# T8 (2026-07-18): the rendered skills-index chars captured on final_model_input.


def test_rendered_skills_prompt_chars_guards_and_measures(monkeypatch):
    from types import SimpleNamespace
    from agent_runtime.chat_turn.engine.profile_runner.prompt_surface_accounting import _rendered_skills_prompt_chars
    import run_agent

    # No tool set at all -> None (never fabricated).
    assert _rendered_skills_prompt_chars(SimpleNamespace(valid_tool_names=None)) is None
    # A lane with no skills tools -> None (the index does not render).
    assert (
        _rendered_skills_prompt_chars(
            SimpleNamespace(valid_tool_names={"web_search", "terminal"}, platform="cli")
        )
        is None
    )

    # A lane that ships skill_view renders -> the length of the rendered index,
    # measured against the agent's OWN resolved tool set (mirrors
    # agent/system_prompt.py; a guaranteed in-process cache hit at runtime).
    rendered_text = "## Skills (mandatory)\n" + "x" * 9000
    monkeypatch.setattr(run_agent, "get_toolset_for_tool", lambda name: "skills")
    monkeypatch.setattr(
        _owner_agent_prompt_builder, "build_skills_system_prompt", lambda **kwargs: rendered_text
    )
    agent = SimpleNamespace(
        valid_tool_names={"skill_view", "skills_list", "web_search"}, platform="cli"
    )
    assert _rendered_skills_prompt_chars(agent) == len(rendered_text)


def test_rendered_skills_prompt_chars_swallows_render_failure(monkeypatch):
    from types import SimpleNamespace
    from agent_runtime.chat_turn.engine.profile_runner.prompt_surface_accounting import _rendered_skills_prompt_chars
    import run_agent

    monkeypatch.setattr(run_agent, "get_toolset_for_tool", lambda name: "skills")

    def _boom(**kwargs):
        raise RuntimeError("render exploded")

    monkeypatch.setattr(_owner_agent_prompt_builder, "build_skills_system_prompt", _boom)
    agent = SimpleNamespace(valid_tool_names={"skill_view"}, platform="cli")
    assert _rendered_skills_prompt_chars(agent) is None


# ── T10c: cache_scope_id threading (request → factory → agent) ───────────────

def test_default_agent_factory_applies_cache_scope_without_ctor_kwarg(monkeypatch):
    """The operator chat's one builder (``operator_agent_build.build_agent``) pops cache_scope_id and
    sets it on the constructed agent — it is NEVER forwarded to the (upstream) AIAgent constructor, and
    it never touches the session_id the agent loads its transcript from."""
    from agent_runtime.chat_turn import build_agent

    seen_kwargs = {}

    class _RecordingAgent:
        def __init__(self, **kwargs):
            seen_kwargs.update(kwargs)
            self.session_id = kwargs.get("session_id")

    monkeypatch.setattr("run_agent.AIAgent", _RecordingAgent, raising=False)

    agent = build_agent(session_id=None, cache_scope_id="chat-persona-xyz")

    # Applied as an attribute the codex seam reads…
    assert agent.cache_scope_id == "chat-persona-xyz"
    # …but NOT passed into the upstream constructor, and session_id untouched.
    assert "cache_scope_id" not in seen_kwargs
    assert seen_kwargs.get("session_id") is None

    # Unset scope leaves no attribute (getattr default None at the seam).
    seen_kwargs.clear()
    agent2 = build_agent(session_id="worker-1", cache_scope_id=None)
    assert getattr(agent2, "cache_scope_id", None) is None
    assert "cache_scope_id" not in seen_kwargs


# --------------------------------------------------------------------------- #
# Status honesty: the ok:false harness envelope must project as failed.
# --------------------------------------------------------------------------- #
def test_tool_finished_status_fails_on_ok_false_envelope_dict():
    from agent_runtime.chat_turn.engine.profile_runner.operator_redaction import _is_error_result

    assert _is_error_result({"ok": False, "target_persona": "@personainst_dev"})
    assert not _is_error_result({"ok": True, "reply": "done"})


def test_tool_finished_status_fails_on_serialized_ok_false_envelope():
    # Regression (2026-07-23): agent_chat_send failures return a serialized
    # {"ok": false, ...} envelope. _is_error_result missed it, so the turn
    # store recorded status="passed" and the operator console rendered green
    # OK chips for dispatches that never reached their target.
    from agent_runtime.chat_turn.engine.profile_runner.operator_redaction import _is_error_result

    failed_send = json.dumps(
        {"ok": False, "target_persona": "@personainst_dev", "reply": ""}
    )
    assert _is_error_result(failed_send)

    payload = _tool_finished_payload(
        "tool.finished", "agent_chat_send", duration=1.2,
        is_error=_is_error_result(failed_send), result=failed_send,
    )
    assert payload["status"] == "failed"


def test_tool_result_merely_containing_ok_false_text_is_not_a_failure():
    # A read_file of a JSON fixture may CONTAIN '"ok": false' — only a
    # top-level envelope counts, parse-confirmed.
    from agent_runtime.chat_turn.engine.profile_runner.operator_redaction import _is_error_result

    assert not _is_error_result('The fixture body was: {"data": {"ok": false}} etc.')
    assert not _is_error_result(json.dumps({"content": '{"ok": false}', "path": "x.json"}))
