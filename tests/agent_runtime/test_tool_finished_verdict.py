"""How a terminal command ended is in the result the model and the operator read: its time ran out, a person stopped it,
or it ended by itself with the same exit code."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from tools.terminal_tool_result import finalize_foreground_result


@pytest.mark.parametrize("code, mark, word", [(124, "hermes_timed_out", "timed_out"), (130, "hermes_interrupted", "stopped")])
def test_a_command_hermes_ended_is_not_one_that_ended_itself(code, mark, word):
    """RT-STOPPED-TOOL-CALL-IS-RECORDED-FAILED: exit 130 alone is a command's own business."""
    def envelope(**ended):
        return json.loads(finalize_foreground_result(
            command="sleep 999", result={"output": "", "returncode": code, **ended}, env=SimpleNamespace(cwd=None),
            env_type="local", effective_task_id="t", task_id="t", session_id="s", session_key="k", workdir=None,
            command_cwd=None, approval_note=None))

    assert envelope(**{mark: True})[word] is True
    assert word not in envelope()
