"""Row RT-PKG-ONE-REDACTION-PATH-MASKS-EVERY-TOOL-VIEW-AND-CHAT-TEXT: a secret line is hidden, and an absolute
path is not listed, on every path a tool event takes to Eternia -- the producer, the progress event boundary and
the trace read all run one rule (``vocabulary.operator_view``)."""

from __future__ import annotations

import json
from functools import partial

import pytest

from agent_runtime.chat_turn.engine.profile_runner.operator_redaction import (
    _safe_operator_tool_input,
    safe_operator_result,
    safe_operator_output,
)
from agent_runtime.serve_process.gateway_gate import _files_of
from agent_runtime.serve_process.gateway_view import device_event, device_result
from agent_runtime.vocabulary import operator_relative_paths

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
        safe_operator_result({"answer": _TEXT}) or "",
        *operator_relative_paths([_ABSOLUTE, f"src/{_BARE_KEY}.py", "src/app.py"]),
    ))


#: One finished call: ``(tool, its arguments, its result)``.
_CALLS = (("terminal", {"command": _TEXT}, {"output": _TEXT, "exit_code": 0}),
          ("agent_chat_send", {"message": _TEXT}, {"answer": _TEXT}),
          ("write_file", {"path": "src/app.py", "content": _TEXT},
           {"ok": True, "files_modified": [_ABSOLUTE, f"src/{_BARE_KEY}.py", "src/app.py"]}),
          ("patch", {"path": "src/app.py"}, {"error": f"Failed to write {_ABSOLUTE}"}))
_files = partial(_files_of, "chat")


def _device_live() -> list[dict]:
    return [device_event({"type": kind, "payload": {"name": name, "args": args, "result": json.dumps(result),
                                                    "context": _TEXT, "error": result.get("error", _TEXT)}}, _files)["payload"]
            for name, args, result in _CALLS for kind in ("tool.start", "tool.complete")]


def _device_reload() -> list[dict]:
    rows = [row for at, (name, args, result) in enumerate(_CALLS) for row in (
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": str(at), "function": {"name": name, "arguments": json.dumps(args)}}]},
        {"role": "tool", "tool_call_id": str(at), "tool_name": name, "content": json.dumps(result)})]
    return device_result("session.resume", {"messages": rows}, _files)["messages"]


def test_no_secret_reaches_eternia_on_any_operator_path():
    shown = _producer()

    assert [secret for secret in _SECRETS if secret in shown] == []
    assert _ABSOLUTE not in shown and "src/app.py" in shown


@pytest.mark.parametrize("told", [_device_live, _device_reload], ids=["live", "reload"])
def test_no_secret_reaches_a_paired_device(told):
    """MUTATION: drop ``_changes_files`` from ``_output`` or from ``_tool``'s error -> a written file's path is shown, red."""
    payloads = told()
    shown = json.dumps(payloads, ensure_ascii=False)

    assert [secret for secret in _SECRETS if secret in shown] == []
    assert _ABSOLUTE not in shown
    assert shown.count("the key is") >= 4  # each call's arguments and output are there, without their secrets
    assert [payload["changed_paths"] for payload in payloads if "changed_paths" in payload] == [["src/app.py"]]


def _boundary() -> str:
    from agent_runtime.agents import safe_progress_payload
    from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _tool_finished_payload

    payload = _tool_finished_payload(
        "run.tool.finished", "terminal", duration=1.0, is_error=False,
        result={"output": _TEXT, "exit_code": 0}, invocation={"command": _TEXT.split("\n")[0]},
    )
    raw = {"tool_input": _TEXT, "tool_result": _TEXT, "dispatch_order": _TEXT, "target_label": _TEXT,
           "changed_paths": [_ABSOLUTE, "src/app.py"], "changed_files": [_ABSOLUTE, "app.py"]}
    return repr(safe_progress_payload("run.tool.finished", {**payload, **raw}))


def _trace_read() -> str:
    from agent_runtime.chats.sessions.persona_chat_history.trace_rows import _trace_entry
    from agent_runtime.vocabulary import Event
    from hermes_time import now

    payload = {"tool_name": "terminal", "command_full": _TEXT, "output": _TEXT, "tool_input": _TEXT,
               "tool_result": _TEXT, "dispatch_order": _TEXT, "target_label": _TEXT, "detail": _TEXT,
               "changed_paths": [_ABSOLUTE, "src/app.py"], "changed_files": [_ABSOLUTE, "app.py"]}
    event = Event(ts=now(), type="run.tool.finished", task_id=None, session_id="s", run_id="r",
                  persona_id="dev", payload=payload)
    return repr(_trace_entry(event))


@pytest.mark.parametrize("path", [_boundary, _trace_read], ids=["boundary", "trace_read"])
def test_no_secret_in_a_progress_event_or_its_trace_row(path):
    shown = path()

    assert [secret for secret in _SECRETS if secret in shown] == []
    assert _ABSOLUTE not in shown
