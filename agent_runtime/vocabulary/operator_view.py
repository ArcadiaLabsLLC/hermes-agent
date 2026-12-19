"""What the operator's tool view may show: the ONE text rule for a tool event's command, output, input and
result blocks, dispatch order and changed paths, its shapes, and the caps each side bounds them by.

Row RT-PKG-ONE-REDACTION-PATH-MASKS-EVERY-TOOL-VIEW-AND-CHAT-TEXT. The producer
(``profile_runner.operator_redaction``), the progress event boundary (``agents.progress_payload``), the saved
turn (``mission_chat_turns.records``) and the trace read (``persona_chat_history.trace_rows``) each had their
own rule: the producer and the boundary scrubbed secret VALUES and kept the line, the read side hid a whole
line on a secret assignment and kept absolute paths. They now all run :func:`operator_text`, the stricter of
both: every line value-scrubbed (upstream's shapes, bearer and header credentials, signed URLs, prose
assignments), then a line still carrying a secret assignment goes whole and bare key shapes are hidden
(``redaction.mask_secret_lines``). Absolute paths are never listed. Scrubbing is idempotent, so a later side
re-running the rule over an earlier side's text changes nothing but the bound.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from agent_runtime.vocabulary.redaction import (
    REDACTED_SECRET_LINE,
    has_secret_value,
    mask_secret_lines,
    scrub_secret_values,
)

__layer__ = "models"

__all__ = [
    "OPERATOR_COMMAND_FULL_MAX",
    "OPERATOR_COMMAND_MAX",
    "OPERATOR_DISPATCH_ORDER_BOUNDARY_MAX",
    "OPERATOR_DISPATCH_ORDER_MAX",
    "OPERATOR_DISPATCH_ORDER_READ_MAX",
    "OPERATOR_DISPATCH_TARGET_MAX",
    "OPERATOR_OUTPUT_MAX_CHARS",
    "OPERATOR_OUTPUT_MAX_LINES",
    "OPERATOR_OUTPUT_READ_MAX",
    "OPERATOR_OUTPUT_TAIL_MAX",
    "OPERATOR_PATCH_ARTIFACT_MAX",
    "OPERATOR_PATHS_MAX",
    "OPERATOR_TARGET_MAX",
    "OPERATOR_TOOL_INPUT_BOUNDARY_MAX",
    "OPERATOR_TOOL_INPUT_MAX",
    "OPERATOR_TOOL_INPUT_READ_MAX",
    "OPERATOR_TOOL_RESULT_BOUNDARY_MAX",
    "OPERATOR_TOOL_RESULT_MAX",
    "OPERATOR_TOOL_RESULT_READ_MAX",
    "operator_block_head",
    "operator_file_labels",
    "operator_line",
    "operator_observed_text",
    "operator_output_tail",
    "operator_relative_paths",
    "operator_text",
]

# ── Caps ──────────────────────────────────────────────────────────────────────
# The producer's (profile_runner) bounds.
OPERATOR_COMMAND_MAX = 1000
OPERATOR_TOOL_INPUT_MAX = 1000
OPERATOR_TOOL_RESULT_MAX = 1600
OPERATOR_OUTPUT_MAX_LINES = 200
OPERATOR_OUTPUT_MAX_CHARS = 8000
OPERATOR_TARGET_MAX = 300
OPERATOR_DISPATCH_TARGET_MAX = 120
OPERATOR_DISPATCH_ORDER_MAX = 1500
OPERATOR_PATHS_MAX = 12

#: A marker-bounded field (block head, output tail) grows by its one-line truncation marker; each later side
#: bounds it this much higher, so it never re-cuts the marker it was handed.
_MARKER_MARGIN = 100

# The progress event boundary's bounds (the event payload cap is 4096 bytes).
OPERATOR_COMMAND_FULL_MAX = 500
OPERATOR_OUTPUT_TAIL_MAX = 1200
#: The patch diff artifact's path: the same bound as ``command_full``, the other path-bearing field.
OPERATOR_PATCH_ARTIFACT_MAX = 500
OPERATOR_TOOL_INPUT_BOUNDARY_MAX = OPERATOR_TOOL_INPUT_MAX + _MARKER_MARGIN
OPERATOR_TOOL_RESULT_BOUNDARY_MAX = OPERATOR_TOOL_RESULT_MAX + _MARKER_MARGIN
OPERATOR_DISPATCH_ORDER_BOUNDARY_MAX = OPERATOR_DISPATCH_ORDER_MAX + _MARKER_MARGIN

# The read side's bounds (the saved turn and the trace rows): one margin above the boundary.
OPERATOR_TOOL_INPUT_READ_MAX = OPERATOR_TOOL_INPUT_BOUNDARY_MAX + _MARKER_MARGIN
OPERATOR_TOOL_RESULT_READ_MAX = OPERATOR_TOOL_RESULT_BOUNDARY_MAX + _MARKER_MARGIN
OPERATOR_OUTPUT_READ_MAX = OPERATOR_OUTPUT_TAIL_MAX + _MARKER_MARGIN
OPERATOR_DISPATCH_ORDER_READ_MAX = OPERATOR_DISPATCH_ORDER_BOUNDARY_MAX + _MARKER_MARGIN

_HEAD_TRUNCATED = "\n…(rest truncated)…"
_TAIL_TRUNCATED = "…(earlier output truncated)…\n"

#: An absolute path's root: such a path names the operator's machine and is never listed.
_ABSOLUTE_PATH_RE = re.compile(r"^([A-Za-z]:/|//|/|~)")
_FILE_LABEL_RE = re.compile(r"[A-Za-z0-9_.-]{1,96}")
_RELATIVE_PATH_RE = re.compile(r"(^|\s)([A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+")


def _lines(text: Any) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def operator_text(text: Any) -> str:
    """``text`` as the operator view may show it, line structure kept: every line value-scrubbed
    (``redaction.scrub_secret_values``), then every line still carrying a secret assignment replaced whole and
    every bare key shape hidden (``redaction.mask_secret_lines``). Line endings normalized first; the caller
    strips and bounds after, so a cut never halves a secret the rule would have seen whole. Idempotent."""

    scrubbed = "\n".join(scrub_secret_values(line) for line in _lines(text).split("\n"))
    # MUTATION: return ``scrubbed`` without mask_secret_lines and
    # test_no_secret_reaches_eternia_on_any_operator_path reddens.
    return mask_secret_lines(scrubbed)


def operator_line(text: Any, *, limit: int) -> str | None:
    """One whitespace-collapsed line through :func:`operator_text`, cut to ``limit`` with ``…``; ``None``
    for no text, and for a line the rule hid whole (a lone marker tells the operator nothing)."""

    line = operator_text(" ".join(str(text or "").split())).strip()
    if not line or line == REDACTED_SECRET_LINE:
        return None
    return f"{line[: limit - 1]}…" if len(line) > limit else line


def operator_block_head(text: Any, *, limit: int) -> str | None:
    """A key-per-line block through :func:`operator_text`, HEAD-bounded (its leading keys are what the
    operator reads) with an explicit cut marker; ``None`` for a block with nothing printable in it."""

    block = operator_text(_lines(text).strip()).strip()
    if not block:
        return None
    return f"{block[:limit]}{_HEAD_TRUNCATED}" if len(block) > limit else block


def operator_output_tail(text: Any, *, limit: int, max_lines: int | None = None) -> str | None:
    """Command output through :func:`operator_text`, TAIL-bounded (the newest output is what the operator acts
    on) to ``max_lines`` lines and ``limit`` characters, with an explicit cut marker; ``None`` for no output."""

    lines = operator_text(_lines(text).strip()).split("\n")
    truncated = max_lines is not None and len(lines) > max_lines
    if truncated:
        lines = lines[-max_lines:]
    output = "\n".join(lines).strip()
    if not output:
        return None
    if len(output) > limit:
        output, truncated = output[-limit:], True
    return f"{_TAIL_TRUNCATED}{output}" if truncated else output


def operator_observed_text(text: Any, *, limit: int) -> str:
    """Observe mode's copy of a value the boundary refused: :func:`operator_text`, and a line that carried any
    secret value replaced whole; cut to ``limit`` with ``…``."""

    lines = [
        REDACTED_SECRET_LINE if has_secret_value(line) else operator_text(line)
        for line in _lines(text).split("\n")
    ]
    observed = "\n".join(lines).strip()
    return f"{observed[: max(0, limit - 1)]}…" if len(observed) > limit else observed


def _carries_secret(text: str) -> bool:
    return operator_text(text) != text


def operator_relative_paths(values: Iterable[Any], *, max_items: int = OPERATOR_PATHS_MAX) -> list[str]:
    """Changed paths the operator may see: RELATIVE paths only (an absolute one names the machine), an item
    carrying any secret dropped whole, each cut to its last 200 characters, deduplicated, at most
    ``max_items``."""

    paths: list[str] = []
    for item in values if isinstance(values, (list, tuple)) else ():
        text = " ".join(str(item or "").strip().split()).replace("\\", "/")
        if not text or _carries_secret(text) or _ABSOLUTE_PATH_RE.match(text):
            continue
        if len(text) > 200:
            text = f"…{text[-199:]}"
        if text not in paths:
            paths.append(text)
        if len(paths) >= max_items:
            break
    return paths


def operator_file_labels(values: Any, *, max_items: int = OPERATOR_PATHS_MAX) -> list[str]:
    """Bare file NAMES the operator may see: a value that is a path (absolute or relative) or carries any
    secret is dropped whole, as is a name outside ``[A-Za-z0-9_.-]{1,96}``; at most ``max_items``."""

    if not isinstance(values, list):
        return []
    labels: list[str] = []
    for item in values:
        text = " ".join(str(item or "").strip().split())
        if not text or _carries_secret(text):
            continue
        if ":/" in text or "\\" in text or _ABSOLUTE_PATH_RE.match(text) or _RELATIVE_PATH_RE.search(text):
            continue
        label = text.rsplit("/", 1)[-1]
        if not _FILE_LABEL_RE.fullmatch(label):
            continue
        labels.append(label)
        if len(labels) >= max_items:
            break
    return labels
