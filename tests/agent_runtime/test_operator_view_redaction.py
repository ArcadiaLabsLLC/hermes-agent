"""Row RT-PKG-ONE-REDACTION-PATH-MASKS-EVERY-TOOL-VIEW-AND-CHAT-TEXT: a secret line is hidden, and an absolute
path is not listed, on every path a tool event takes to Eternia -- the producer, the progress event boundary and
the trace read all run one rule (``vocabulary.operator_view``)."""

from __future__ import annotations

import pytest
from hermes_time import now

from agent_runtime.agents import safe_progress_payload
from agent_runtime.chat_turn.engine.profile_runner.operator_redaction import (
    _safe_operator_tool_input,
    _safe_operator_tool_result,
    safe_operator_output,
)
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _tool_finished_payload
from agent_runtime.chats.sessions.persona_chat_history.trace_rows import _trace_entry
from agent_runtime.vocabulary import Event, operator_relative_paths

# Built, never spelled.
_BEARER = "sk-live-" + "abcdefghijklmnop1234"
_PASSWORD = "hunter2" * 2
_BARE_KEY = "sk-ant-api03-" + "Zq7" * 12
_ABSOLUTE = "/home/operator/project/src/app.py"
#: A passphrase's later words: only hiding the whole assignment line removes them (a value scrub stops at the
#: first space).
_PASSPHRASE_TAIL = "horse battery staple"
_SECRETS = (_BEARER, "abcdefghijklmnop1234", _PASSWORD, _BARE_KEY, _BARE_KEY[-12:], _PASSPHRASE_TAIL)
_TEXT = "\n".join((
    f'curl -H "Authorization: Bearer {_BEARER}" https://api.example.test',
    f"password: {_PASSWORD}, more",
    f"the key is {_BARE_KEY} here",
    f"secret: correct {_PASSPHRASE_TAIL}",
))


def _producer() -> str:
    return "\n".join((
        safe_operator_output("terminal", {"output": _TEXT}) or "",
        _safe_operator_tool_input({"script": _TEXT}) or "",
        _safe_operator_tool_result({"answer": _TEXT}) or "",
        *operator_relative_paths([_ABSOLUTE, f"src/{_BARE_KEY}.py", "src/app.py"]),
    ))


def _boundary() -> str:
    payload = _tool_finished_payload(
        "run.tool.finished", "terminal", duration=1.0, is_error=False,
        result={"output": _TEXT, "exit_code": 0}, invocation={"command": _TEXT.split("\n")[0]},
    )
    raw = {"tool_input": _TEXT, "tool_result": _TEXT, "dispatch_order": _TEXT, "target_label": _TEXT,
           "changed_paths": [_ABSOLUTE, "src/app.py"], "changed_files": [_ABSOLUTE, "app.py"]}
    return repr(safe_progress_payload("run.tool.finished", {**payload, **raw}))


def _trace_read() -> str:
    payload = {"tool_name": "terminal", "command_full": _TEXT, "output": _TEXT, "tool_input": _TEXT,
               "tool_result": _TEXT, "dispatch_order": _TEXT, "target_label": _TEXT, "detail": _TEXT,
               "changed_paths": [_ABSOLUTE, "src/app.py"], "changed_files": [_ABSOLUTE, "app.py"]}
    event = Event(ts=now(), type="run.tool.finished", task_id=None, session_id="s", run_id="r",
                  persona_id="dev", payload=payload)
    return repr(_trace_entry(event))


@pytest.mark.parametrize("path", [_producer, _boundary, _trace_read], ids=["producer", "boundary", "trace_read"])
def test_no_secret_reaches_eternia_on_any_operator_path(path):
    shown = path()

    assert [secret for secret in _SECRETS if secret in shown] == []
    assert _ABSOLUTE not in shown
