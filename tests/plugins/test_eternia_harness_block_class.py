"""RT-SAFETY-BLOCK-CLASS-FIELD — a blocked terminal result says ``block_class``.

Manual ``docs/agent-runtime-harness/05-chat-turn-lane.md`` § Blocked terminal results. The plugin's real
``register`` runs against a recording context, so the hook under test is the one
the plugin registers. Killing mutations (recorded in the landing commit):
``block_class`` answering ``final`` always -> the fixable case reds; drop the
``transform_tool_result`` registration -> the registered-hook walk reds.
"""

import importlib.util
import json
import sys
from pathlib import Path

from agent_runtime.tool_guards.terminal_block_class import SAFETY_BLOCK_GUIDANCE
from approval.detection.self_repo_guard import _block_message
from agent_runtime.tool_guards.self_repo_guard_vars import UNRESOLVED_ROOT, unresolved_operation
from tools.terminal_tool_guards import _blocked_json

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "eternia-harness" / "__init__.py"
ROOT = Path("X:/live/hermes-agent")


def _plugin():
    spec = importlib.util.spec_from_file_location("_eternia_harness_block_class_under_test", PLUGIN)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _transformers():
    hooks = []

    class RecordingCtx:
        def register_hook(self, name, callback):
            hooks.append((name, callback))

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    _plugin().register(RecordingCtx())
    return [callback for name, callback in hooks if name == "transform_tool_result"]


def _classified(result: str) -> list:
    """Every registered transformer's answer; the first string wins, as in model_tools."""
    answers = [callback(tool_name="terminal", args={"command": "git checkout x"}, result=result)
               for callback in _transformers()]
    return [answer for answer in answers if isinstance(answer, str)]


def test_an_unresolved_variable_block_is_fixable():
    unresolved = unresolved_operation("git checkout", UNRESOLVED_ROOT / "lr")
    (answer,) = _classified(_blocked_json(_block_message(unresolved, ROOT), "blocked"))
    assert json.loads(answer)["block_class"] == "fixable"


def test_a_live_checkout_block_is_final():
    """Positive control: the same envelope, the guard's other message."""
    (answer,) = _classified(_blocked_json(_block_message("git checkout", ROOT), "blocked"))
    payload = json.loads(answer)
    assert payload["block_class"] == "final" and payload["status"] == "blocked" and payload["exit_code"] == 1


def test_other_results_are_left_alone():
    assert _classified(json.dumps({"output": "ok", "exit_code": 0, "error": None})) == []
    assert _classified(_blocked_json("Blocked: gateway lifecycle", "error")) == []


def test_a_native_windows_foreground_timeout_warns_before_a_retry():
    from terminal_backends.terminal_scope import reset_terminal_scope, set_terminal_scope

    original = {"output": "partial", "exit_code": 124, "error": None}
    timed_out = {**original, "timed_out": True}
    for backend in ("local", "ssh"):
        scope = set_terminal_scope({"TERMINAL_ENV": backend})
        try:
            assert _classified(json.dumps(original)) == []
            answers = _classified(json.dumps(timed_out))
        finally:
            reset_terminal_scope(scope)
        if sys.platform == "win32" and backend == "local":
            answer, = answers
            reply = json.loads(answer)
            assert "may still be running" in reply.pop("timeout_note")
            assert reply == timed_out
        else:
            assert answers == []


def test_the_guidance_line_renders_only_with_the_terminal_on_the_t6b_wire():
    from agent_runtime.turn_context import render_tool_guidance

    assert SAFETY_BLOCK_GUIDANCE in render_tool_guidance({"tool_names": "read_file,terminal,tool_describe"})
    assert SAFETY_BLOCK_GUIDANCE not in render_tool_guidance({"tool_names": "read_file,tool_describe"})
    # Off the T6b wire the section stays empty: upstream's exact prompt bytes hold.
    assert SAFETY_BLOCK_GUIDANCE not in render_tool_guidance({"tool_names": "read_file,terminal"})


# RT-FU-A-READ-ONLY-CHECK-IN-A-HELPERS-TERMINAL-WAITS-ON-AN-APPROVAL: an approval nobody answered
# blocks only its step. Killing mutation (recorded in the landing commit): drop the
# ``UNANSWERED_PREFIXES`` arm of ``classify_terminal_block`` -> both timeout cases read ``final`` and
# keep "Stop the current workflow".
def _timeouts():
    from approval.gate import _COMMAND_GATE

    cli = _COMMAND_GATE.cli_timeout.format(breaker="")
    gateway = _COMMAND_GATE.gateway_refused.format(
        reason="timed out without user response", reason_addendum="",
        timeout_addendum=" Silence is not consent.", breaker="")
    return cli, gateway


def test_an_unanswered_approval_blocks_only_its_step():
    for text in _timeouts():
        assert "Stop the current workflow" in text  # positive control: upstream's text says it
        (answer,) = _classified(_blocked_json(text, "blocked"))
        payload = json.loads(answer)
        assert payload["block_class"] == "unanswered"
        assert "Stop the current workflow" not in payload["error"]
        assert "carry on with the steps that do not need it" in payload["error"]
        assert "Do NOT retry this command" in payload["error"]
        # RT-FU-A-HELPER-GIVES-UP-ITS-ROW-AFTER-ONE-UNANSWERED-STEP: only a CHANGE is barred another
        # route; a read is not, and the task and its claim are kept. Killing mutation (recorded in the
        # landing commit): drop the ``NO_OTHER_ROUTE_SENTENCE`` replace -> the first two asserts red.
        assert "do NOT attempt the same outcome via a different command" not in payload["error"]
        assert "make no change it would have made by a different command" in payload["error"]
        assert "keep the task and any claim on it" in payload["error"]


def test_a_denied_command_still_stops_the_workflow():
    """Positive control: the same gate, an explicit deny -- not an unanswered approval."""
    from approval.gate import _COMMAND_GATE

    (answer,) = _classified(_blocked_json(_COMMAND_GATE.cli_denied.format(description="x", breaker=""), "blocked"))
    payload = json.loads(answer)
    assert payload["block_class"] == "final" and "Stop the current workflow" in payload["error"]


def test_the_guidance_lets_an_unanswered_step_keep_the_task_and_read_another_way():
    """RT-FU-A-HELPER-GIVES-UP-ITS-ROW-AFTER-ONE-UNANSWERED-STEP. Killing mutation: restore "reach its
    result another way" in ``SAFETY_BLOCK_GUIDANCE`` -> reds."""

    unanswered = SAFETY_BLOCK_GUIDANCE.split("on `unanswered`", 1)[1].split("on `final`", 1)[0]
    assert "reach its result another way" not in unanswered
    assert "does not end your task" in unanswered and "keep the task and any claim" in unanswered
    assert "make its change another way" in unanswered
