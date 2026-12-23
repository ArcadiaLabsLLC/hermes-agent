"""What the operator's tool view may show: the ONE text rule for a tool event's command, output, input and
result blocks, dispatch order and changed paths, its shapes, and the caps each side bounds them by.

Row RT-PKG-ONE-REDACTION-PATH-MASKS-EVERY-TOOL-VIEW-AND-CHAT-TEXT. The readers
(``profile_runner.operator_redaction``, ``serve_process.gateway_view``) all run :func:`operator_text`: every line value-scrubbed (upstream's shapes, bearer and header credentials, signed URLs, prose
assignments), then a line still carrying a secret assignment goes whole and bare key shapes are hidden
(``redaction.mask_secret_lines``). Absolute paths are never listed. Scrubbing is idempotent, so a later side
re-running the rule over an earlier side's text changes nothing but the bound.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from agent_runtime.vocabulary.redaction import (
    REDACTED_SECRET_LINE,
    mask_secret_lines,
    scrub_secret_values,
)

__layer__ = "models"

__all__ = [
    "OPERATOR_COMMAND_MAX",
    "OPERATOR_DISPATCH_TARGET_MAX",
    "OPERATOR_OUTPUT_MAX_CHARS",
    "OPERATOR_OUTPUT_MAX_LINES",
    "OPERATOR_PATCH_ARTIFACT_MAX",
    "OPERATOR_PATHS_MAX",
    "OPERATOR_TARGET_MAX",
    "OPERATOR_TOOL_INPUT_MAX",
    "OPERATOR_TOOL_RESULT_MAX",
    "operator_block_head",
    "operator_line",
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
OPERATOR_PATHS_MAX = 12

#: The patch diff artifact's path: the same bound as ``command_full``, the other path-bearing field.
OPERATOR_PATCH_ARTIFACT_MAX = 500
_HEAD_TRUNCATED = "\n…(rest truncated)…"
_TAIL_TRUNCATED = "…(earlier output truncated)…\n"

#: An absolute path's root: such a path names the operator's machine and is never listed.
_ABSOLUTE_PATH_RE = re.compile(r"^([A-Za-z]:/|//|/|~)")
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

