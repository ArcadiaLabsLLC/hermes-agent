"""The ``post_tool_call`` hook that folds a turn's terminal calls and file writes into its bound record.

The IO half of :mod:`agent_runtime.chat_turn.record.turn_outcome` (which stays a pure fold): where a
terminal call ran (the result, the call, upstream's recorded session cwd) and, for a quiet commit,
``git rev-parse HEAD`` through ``run_git``. The eternia-harness plugin's door names this hook.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Mapping
from typing import Any

from agent_runtime.chat_turn.record.turn_outcome import (
    _FOLD,
    FILE_TOOL_OPS,
    SHA_RE,
    TERMINAL_TOOL,
    TURN_OUTCOME_TEXT_LIMIT,
    _exit_code,
)
from agent_runtime.vocabulary import run_git

__layer__ = "lanes"
__all__ = ["on_post_tool_call"]

# ``git -C <dir>`` on the commit line: the repository the commit landed in.
_GIT_DIR_RE = re.compile(r"""\bgit\s+-C\s+("[^"]+"|'[^']+'|\S+)""")

#: Bound on the post-commit ``rev-parse`` (RT-TURN-OUTCOME-QUIET-COMMIT-SHA).
HEAD_PROBE_TIMEOUT_S = 5.0


def _terminal_payload(result: Any) -> dict[str, Any]:
    # Guarded exactly as agent/turn_summary.py::_extract_line_deltas reads a result.
    payload: Any = result
    if isinstance(payload, str):
        text = payload.strip()
        if not text.startswith("{"):
            return {}
        try:
            payload = json.loads(text, strict=False)
        except Exception:
            return {}
    return payload if isinstance(payload, dict) else {}


def _repo_dir(command: str, cwd: str | None) -> str | None:
    """The directory the commit ran against: ``git -C <dir>`` (relative to ``cwd``), else ``cwd``."""

    match = _GIT_DIR_RE.search(command or "")
    named = match.group(1).strip("\"'") if match else ""
    if named and os.path.isabs(named):
        return named
    if not cwd:
        return None
    return os.path.join(cwd, named) if named else cwd


def _head_after_commit(command: str, cwd: str | None) -> str | None:
    """``git -C <repo> rev-parse HEAD`` after a commit that exited 0; None when it cannot say. Never raises."""

    repo = _repo_dir(command, cwd)
    if not repo or not os.path.isdir(repo):
        return None
    try:
        done = run_git(["rev-parse", "HEAD"], repo=repo, timeout=HEAD_PROBE_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    sha = (done.stdout or "").strip()
    return sha if done.returncode == 0 and SHA_RE.fullmatch(sha) else None


def _terminal_cwd(payload: Mapping[str, Any], args: Mapping[str, Any], task_id: Any) -> str | None:
    """Where the terminal call ran: the result's changed ``cwd``, the call's ``workdir``, the
    session's recorded cwd (keyed as ``terminal_tool`` keys it), else ``TERMINAL_CWD``."""

    for value in (payload.get("cwd"), args.get("workdir")):
        if isinstance(value, str) and value.strip():
            return value.strip()
    try:
        from approval.gate import get_current_session_key
        from tools.terminal_tool import get_session_cwd

        recorded = get_session_cwd(get_current_session_key(default="") or str(task_id or ""))
    except Exception:
        recorded = None
    if recorded:
        return recorded
    configured = os.environ.get("TERMINAL_CWD", "").strip()
    return configured if configured and os.path.isabs(configured) else None


def on_post_tool_call(tool_name: Any = None, args: Any = None, result: Any = None,
                      status: Any = None, task_id: Any = None, **_context: Any) -> None:
    """``post_tool_call`` hook: a terminal call or a file write becomes a row of the bound fold."""

    fold = _FOLD.get()
    if fold is None:
        return
    # Read here, not at import: ``running_work``'s package imports ``mission_chat_turns``
    # (``running_work/ended.py``), whose ``records`` imports this module, so a module-level
    # import makes ``import agent_runtime.chat_turn.record.turn_outcome`` alone a circular ImportError.
    from agent_runtime.running_work.rows import bounded_operator_text

    args = args if isinstance(args, dict) else {}
    if tool_name == TERMINAL_TOOL:
        command = bounded_operator_text(args.get("command"), limit=TURN_OUTCOME_TEXT_LIMIT)
        if command:
            payload = _terminal_payload(result)
            output = payload.get("output")
            cwd = _terminal_cwd(payload, args, task_id)
            fold.fold_terminal(command, _exit_code(payload.get("exit_code")),
                               output if isinstance(output, str) else "",
                               read_head=lambda: _head_after_commit(command, cwd))
        return
    op = FILE_TOOL_OPS.get(str(tool_name or ""))
    if op is not None and status == "ok":
        path = bounded_operator_text(args.get("path"), limit=TURN_OUTCOME_TEXT_LIMIT)
        if path:
            fold.fold_file(path, op)
