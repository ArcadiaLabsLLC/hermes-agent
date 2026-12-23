"""The operator-facing scrubbers: commands, outputs, key/value blocks, tool
input/result, targets and paths — what an operator's tool-IO view may show.
"""

from __future__ import annotations

import json
from typing import Any
import re

from agent_runtime.vocabulary import (
    OPERATOR_COMMAND_MAX,
    OPERATOR_OUTPUT_MAX_CHARS,
    OPERATOR_OUTPUT_MAX_LINES,
    OPERATOR_TARGET_MAX,
    OPERATOR_TOOL_RESULT_MAX,
    generated_tree_path,
    operator_block_head,
    operator_line,
    operator_output_tail,
    scrub_secret_value_tree,
    scrub_secret_values,
)

__layer__ = "policy"

__all__ = [
    "_ABSOLUTE_PATHISH_RE",
    "_OPERATOR_TARGET_PATH_KEYS",
    "_OPERATOR_TARGET_QUERY_KEYS",
    "_OPERATOR_TERMINAL_TOOLS",
    "_PATCH_HEADER_RE",
    "_TOOL_RESULT_ECHO_KEYS",
    "_patch_paths_from_invocation",
    "_render_kv_line_token",
    "_render_operator_kv_block",
    "_safe_operator_command",
    "safe_operator_output",
    "_safe_operator_target",
    "safe_operator_result",
]


# Operator-console field extractors. These feed the trusted Mission Control
# operator chat (the v2 stream + persisted turn elements) and are deliberately
# LESS strict than what another surface may show: the operator wants to see the real command and its output,
# including relative paths. Every text goes through the one operator-view rule
# (``vocabulary.operator_view``: values scrubbed, a line still carrying a secret
# assignment hidden whole, bare key shapes hidden) under its caps. Do NOT route
# these into untrusted surfaces.

_OPERATOR_TERMINAL_TOOLS = {
    "terminal",
    "shell",
    "bash",
    "sh",
    "command",
    "run_command",
    "run",
    "code_execution",
    "code_execution_tool",
    "execute",
    "exec",
}


def _safe_operator_command(invocation: Any) -> str | None:
    if not isinstance(invocation, dict):
        return None
    command = invocation.get("command") or invocation.get("cmd")
    if not isinstance(command, str):
        return None
    return operator_line(command, limit=OPERATOR_COMMAND_MAX)


def safe_operator_output(tool_name: str | None, result: Any) -> str | None:
    if not isinstance(result, dict):
        return None
    if (tool_name or "").lower() not in _OPERATOR_TERMINAL_TOOLS:
        return None
    raw = result.get("output")
    if not isinstance(raw, str):
        raw = result.get("stdout")
    if not isinstance(raw, str):
        return None
    return operator_output_tail(raw, limit=OPERATOR_OUTPUT_MAX_CHARS, max_lines=OPERATOR_OUTPUT_MAX_LINES)


# Generic tool-call input/result record (the "what was it called with / what
# came back" lane). Terminal-class calls keep their dedicated fields
# (command_full / output) and dev-work calls keep changed_paths; every tool
# call additionally gets a bounded, secret-scrubbed rendering of its raw
# invocation and result when no dedicated field captured them — so the
# operator console never has to show a bare "no detail was emitted" row.
# Dict payloads render one `key: <json>` line per top-level key.
#
# This lane scrubs secret VALUES, never words (2026-10-02): an auth refusal
# whose prose said "no access token" used to blank the whole one-line result,
# verdict and next step included. A JSON result is decoded and walked
# (``redaction.scrub_secret_value_tree``), its verdict keys lead the record so
# the head bound can never cut them, and every rendered line then goes through
# the one operator-view rule (``vocabulary.operator_block_head``) for a secret in
# a key or in prose.

# Result-envelope keys that dedicated payload fields already carry.
_TOOL_RESULT_ECHO_KEYS = ("exit_code",)


#: The keys an operator acts on, rendered first so the head bound never cuts
#: them: the verdict, the failure's class and message, and the next step.
_TOOL_RESULT_LEAD_KEYS = (
    "ok", "success", "failure_class", "error_kind", "error", "message_safe",
    "message", "suggested_next_action", "next_action", "next_expected",
)


def _render_kv_line_token(value: Any) -> str:
    """One-line rendering of a dict KEY (or the last-resort repr). Newlines and
    NULs are REMOVED (not replaced with spaces) so one key stays one line and a
    hostile key like ``"pass\\nword"`` reads as ``password`` on it."""

    return re.sub(r"[\r\n\x00]+", "", str(value))


def _render_operator_kv_block(value: Any) -> str | None:
    try:
        if isinstance(value, dict):
            text = "\n".join(
                f"{_render_kv_line_token(key)}: {json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)}"
                for key, item in value.items()
            )
        elif isinstance(value, str):
            text = value
        else:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:
        # Last-resort repr, itself guarded: str() can re-raise on pathological
        # values (RecursionError on deep nesting). Losing the record is
        # acceptable; losing the whole tool event is not.
        try:
            text = _render_kv_line_token(value)
        except Exception:
            return None
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return text or None


def _lead_with_verdict(record: dict[str, Any]) -> dict[str, Any]:
    """``record`` with :data:`_TOOL_RESULT_LEAD_KEYS` first, in that order."""

    lead = {key: record[key] for key in _TOOL_RESULT_LEAD_KEYS if key in record}
    return {**lead, **{key: item for key, item in record.items() if key not in lead}}


def _unwrapped_error_envelope(value: Any) -> Any:
    """``{"error": {...}}`` -> the inner record: an MCP tool's structured failure
    arrives as its JSON envelope inside an ``error`` string, and the operator
    reads that envelope's fields, not one opaque line."""

    if isinstance(value, dict) and len(value) == 1 and isinstance(value.get("error"), dict):
        return value["error"]
    return value


def safe_operator_result(result: Any) -> str | None:
    if result is None:
        return None
    value = _unwrapped_error_envelope(scrub_secret_value_tree(result))
    if isinstance(value, dict):
        slim = {key: item for key, item in value.items() if key not in _TOOL_RESULT_ECHO_KEYS}
        if not slim:
            return None
        rendered = _render_operator_kv_block(_lead_with_verdict(slim))
    else:
        rendered = _render_operator_kv_block(value)
    if rendered is None:
        return None
    return operator_block_head(rendered, limit=OPERATOR_TOOL_RESULT_MAX)


_OPERATOR_TARGET_PATH_KEYS = ("path", "file_path", "target_path", "file", "filename", "directory", "dir")


_OPERATOR_TARGET_QUERY_KEYS = ("pattern", "query", "glob", "regex", "search", "name")


# Diff/patch header forms the runner sees in the wild: the OpenAI apply_patch
# envelope (*** Update|Add|Delete File: path), unified diff (+++ b/path), and
# git headers (diff --git a/p b/p).
_PATCH_HEADER_RE = re.compile(
    r"^\*\*\* (?:Update|Add|Delete) File: (.+?)\s*$"
    r"|^\+\+\+ b/(.+?)\s*$"
    r"|^diff --git a/\S+ b/(\S+)\s*$",
    re.MULTILINE,
)


# An absolute path's root: the operator target trims these to their trailing
# segments (a secret WORD in a file name is not a secret).
_ABSOLUTE_PATHISH_RE = re.compile(r"^([A-Za-z]:/|//|/|~)")


def _safe_operator_target(invocation: Any) -> str | None:
    """Operator-console label for what a read/search/list tool acted on.

    Operator-grade but path-disciplined: repo-relative paths surface verbatim;
    absolute paths are trimmed to their trailing segments; a secret VALUE in
    one is scrubbed (a secret WORD in a file name is not a secret). Do NOT route into untrusted surfaces.
    """

    if not isinstance(invocation, dict):
        return None

    def _clean(value: Any) -> str | None:
        text = scrub_secret_values(" ".join(str(value).strip().split()).replace("\\", "/"))
        if not text:
            return None
        if generated_tree_path(text):
            # A generated-tree path (``/ref/examples/web-counter/``) is a label,
            # not a machine path: kept as written, bar a trailing slash.
            return text.rstrip("/") or None
        if _ABSOLUTE_PATHISH_RE.match(text):
            segments = [segment for segment in text.split("/") if segment]
            if len(segments) < 2:
                return None
            text = "…/" + "/".join(segments[-3:])
        return text

    path = next(
        (
            cleaned
            for key in _OPERATOR_TARGET_PATH_KEYS
            if isinstance(invocation.get(key), str) and invocation.get(key).strip()
            if (cleaned := _clean(invocation.get(key))) is not None
        ),
        None,
    )
    query = next(
        (
            cleaned
            for key in _OPERATOR_TARGET_QUERY_KEYS
            if isinstance(invocation.get(key), str) and invocation.get(key).strip()
            if (cleaned := _clean(invocation.get(key))) is not None
        ),
        None,
    )
    if query and path:
        label = f"{query} in {path}"
    else:
        label = query or path
    if not label:
        return None
    return f"{label[: OPERATOR_TARGET_MAX - 1]}…" if len(label) > OPERATOR_TARGET_MAX else label


def _patch_paths_from_invocation(invocation: Any) -> list[str]:
    """Changed-file paths recovered from the patch text itself.

    The patch tool's RESULT frequently returns no file list ("changed-file
    list unavailable"), but the file paths are right there in the diff headers
    of the INVOCATION. Parsing them makes edit calls legible to the operator.
    """

    if not isinstance(invocation, dict):
        return []
    text = next(
        (
            invocation.get(key)
            for key in ("patch", "diff", "patch_text", "input", "content")
            if isinstance(invocation.get(key), str) and invocation.get(key).strip()
        ),
        None,
    )
    if not text:
        return []
    paths: list[str] = []
    for match in _PATCH_HEADER_RE.finditer(text):
        raw = next((group for group in match.groups() if group), None)
        if not raw:
            continue
        cleaned = scrub_secret_values(raw.strip().replace("\\", "/"))
        if not cleaned or cleaned == "/dev/null":
            continue
        if cleaned not in paths:
            paths.append(cleaned)
        if len(paths) >= 20:
            break
    return paths

