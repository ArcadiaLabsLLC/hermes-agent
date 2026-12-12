"""System-prompt section receipts: where each tier and block sits in the captured prompt.

Holds ``_system_prompt_section_receipts`` (exact offsets of the stable / context / volatile tiers in the redacted
capture), ``_prompt_block_receipts`` (each heading or opening-tag block's size inside a tier) and
``_system_prompt_reuse`` (the slot headings a stored prompt carried when the turn reused it).
"""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.chat_turn.engine.profile_runner.prompt_redaction import _redact_prompt_text

__layer__ = "models"

__all__ = ["_prompt_block_receipts", "_system_prompt_reuse", "_system_prompt_section_receipts"]


#: A slot section's heading line, as ``persona_slots.SlotContextSection.heading`` renders it.
_SLOT_HEADING_RE = re.compile(r"^## (\S+) — (\S+)$", re.MULTILINE)


def _system_prompt_reuse(agent: Any, system_prompt: str) -> dict[str, Any]:
    """``{"system_prompt_reuse": …}`` when the turn sent a stored prompt, else nothing.

    ``_system_prompt_restored_from_session`` is upstream's own flag (``agent/conversation_loop.py``);
    the headings are read off the FULL prompt, not the bounded preview above.
    """

    if not getattr(agent, "_system_prompt_restored_from_session", False):
        return {}
    headings = sorted({f"{slot} — {file}" for slot, file in _SLOT_HEADING_RE.findall(system_prompt)})
    return {"system_prompt_reuse": {"restored": True, "slot_sections": headings[:64]}}


def _system_prompt_section_receipts(
    *,
    agent: Any,
    system_message: str | None,
    system_prompt: str,
    captured_content: str,
) -> list[dict[str, Any]]:
    """Return exact offsets for Hermes' stable/context/volatile prompt tiers.

    The profile runner may restore a cached system prompt from SessionDB.  We
    therefore re-render the three canonical parts only to prove byte equality;
    if they do not join to the exact prompt sent this turn, no section metadata
    is emitted.  Offsets target the already-redacted captured message so the
    Launcher can slice it without duplicating the full prompt on the wire.
    """

    try:
        from agent.system_prompt import build_system_prompt_parts

        parts = build_system_prompt_parts(agent, system_message=system_message)
    except Exception:
        return []
    ordered = [
        ("stable", "Stable Hermes foundation", str(parts.get("stable") or "")),
        ("context", "Mission Control context", str(parts.get("context") or "")),
        ("volatile", "Volatile profile context", str(parts.get("volatile") or "")),
    ]
    nonempty = [(kind, name, value) for kind, name, value in ordered if value]
    if "\n\n".join(value for _, _, value in nonempty) != system_prompt:
        return []

    safe_parts = [
        (kind, name, _redact_prompt_text(value)) for kind, name, value in nonempty
    ]
    safe_joined = "\n\n".join(value for _, _, value in safe_parts)
    if not safe_joined.startswith(captured_content):
        return []

    receipts: list[dict[str, Any]] = []
    cursor = 0
    capture_length = len(captured_content)
    for kind, name, value in safe_parts:
        start = cursor
        end = start + len(value)
        if start < capture_length:
            captured_end = min(end, capture_length)
            receipts.append(
                {
                    "kind": kind,
                    "name": name,
                    "start_char": start,
                    "end_char": captured_end,
                    "chars": len(value),
                    "truncated": captured_end < end,
                    "blocks": _prompt_block_receipts(value),
                }
            )
        cursor = end + 2
    return receipts


_BLOCK_HEAD_RE = re.compile(r"^(#{1,2} \S.*|<([A-Za-z_][\w-]*)[^>/]*>)\s*$")


def _prompt_block_receipts(text: str) -> list[dict[str, Any]]:
    """``[{heading, chars}]`` for each ``#`` / ``##`` heading or opening ``<tag>`` line's block.

    A block runs from its heading line to the next one; text before the first heading is
    ``(preamble)``. Lines inside an open ``<tag>`` block never start a new one, so the
    skills index (``<available_skills>`` holding its own lines) is ONE block."""

    blocks: list[dict[str, Any]] = []
    heading, chars, open_tag = "(preamble)", 0, None
    for line in str(text or "").splitlines(keepends=True):
        match = None if open_tag else _BLOCK_HEAD_RE.match(line.rstrip("\r\n"))
        if match:
            if chars:
                blocks.append({"heading": heading, "chars": chars})
            heading, chars = match.group(1)[:80], 0
            tag = match.group(2)
            open_tag = tag if tag and f"</{tag}>" not in line else None
        elif open_tag and f"</{open_tag}>" in line:
            open_tag = None
        chars += len(line)
    if chars:
        blocks.append({"heading": heading, "chars": chars})
    return blocks
