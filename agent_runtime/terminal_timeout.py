"""Tell the agent when a local Windows terminal timeout leaves the outcome uncertain."""

from __future__ import annotations

import json
import sys

from terminal_backends.terminal_scope import terminal_env

__layer__ = "policy"


def windows_timeout_result(tool_name=None, result=None, **_kwargs):
    """Annotate the terminal's own foreground deadline on the native Windows backend."""
    if sys.platform != "win32" or tool_name != "terminal" or not isinstance(result, str):
        return None
    if '"timed_out"' not in result or terminal_env("TERMINAL_ENV", "local") != "local":
        return None
    try:
        reply = json.loads(result)
    except ValueError:
        return None
    if not isinstance(reply, dict) or reply.get("timed_out") is not True:
        return None
    reply["timeout_note"] = (
        "A child process may still be running on Windows. Check whether the operation "
        "finished before retrying a command that changes state."
    )
    return json.dumps(reply, ensure_ascii=False)
