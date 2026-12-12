"""Stable downstream tool guidance, independent of upstream prompt layout.

The eternia-harness plugin renders these: the tool-conditional lines and the Windows
tooling hint as system-prompt sections, and the execution-guidance Safety sentence as an
``llm_request`` rewrite of the wire system text (:func:`rewrite_request_safety_sentence`).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from agent_runtime.vocabulary import register_process_state

__layer__ = "models"

logger = logging.getLogger(__name__)

TOOL_DESCRIBE_GUIDANCE = (
    "Tool descriptions are brief. Before the first use of an unfamiliar tool, "
    "call tool_describe(<name>) to load its full documentation and parameter "
    "reference."
)

SHELL_TOOL_PREFERENCE_GUIDANCE = (
    "Prefer the native tools over shell equivalents: read_file (not "
    "cat/head/tail), search_files (not grep/rg/find/ls), patch (not sed/awk), "
    "write_file (not echo/heredoc). Reserve terminal for builds, installs, git, "
    "processes, and scripts."
)

CLARIFY_CHOICES_GUIDANCE = (
    "When using clarify with options, put each option only in the `choices` "
    "array — never enumerate them inside the question text (choices render as "
    "pickable rows)."
)

SKILL_MANAGE_CONFIRM_GUIDANCE = "Confirm with the user before creating or deleting a skill."

#: Which hand-off to pick, rendered only when both hand-off tools are present
#: (RT-DELEGATE-VS-CHAT-VS-WORK, plan p10-agent §4).
DELEGATION_HANDOFF_GUIDANCE = (
    "Pick the hand-off by its lifetime: `delegate_task` for a bounded side job whose "
    "result you need back in this turn; `agent_chat_send` to ask a persistent teammate "
    "who keeps their own context and answers later."
)

#: The Work verbs whose presence opens the Work clause. Inert today: the kanban toolset
#: is blocked on every persona lane (``personas.REGISTRY_HYGIENE_BLOCKED_TOOLSETS``), so
#: the clause renders the day a lane admits one, by admission alone.
WORK_SUBMIT_TOOLS = frozenset({"kanban_create"})

#: Joined onto ``DELEGATION_HANDOFF_GUIDANCE`` (in place of its final period) when a
#: ``WORK_SUBMIT_TOOLS`` verb is also present.
DELEGATION_HANDOFF_WORK_CLAUSE = (
    "; submit Work for a durable task another agent owns, that must survive a restart "
    "or a hand-off."
)

WINDOWS_NATIVE_TOOLING_HINT = (
    "Windows-native tooling: your terminal is bash, but when a task genuinely "
    "needs PowerShell or cmd (a cmdlet, a `.ps1` script, a Windows-only CLI), "
    "invoke it as a program from bash — `powershell.exe -NoProfile -Command "
    "'<script>'` (or `pwsh` for PowerShell 7), or `cmd.exe /c '<command>'`. "
    "These are on PATH; quote the inner command so bash passes it through "
    "verbatim. Prefer plain POSIX for everything else."
)


#: Upstream's Safety bullet in ``OPENAI_MODEL_EXECUTION_GUIDANCE`` — the rewrite's sentinel.
UPSTREAM_SAFETY_SENTENCE = (
    "- Safety: if the next step has side effects (file writes, commands, API calls), "
    "confirm scope before executing.\n"
)

#: The fork's Safety bullet: confirmation gates on destructiveness, not on side effects
#: (a persona ended its turn on a permission request for a clear order, 2026-08-03).
SAFETY_SENTENCE = (
    "- Safety: confirm scope before executing ONLY when the next step is destructive "
    "or hard to reverse (deleting or overwriting data, rewriting history, "
    "force-pushing, spending money). Routine tool use in service of a clear "
    "instruction — reads, edits, commands, and API calls the request plainly implies "
    "— proceeds without asking.\n"
)

# The guidance block the sentence lives in; present without the sentinel = upstream reworded it.
_SAFETY_BLOCK_ANCHOR = "<verification>\nBefore finalizing your response:\n"
_SYSTEM_ROLES = frozenset({"system", "developer"})


class _MissWarning:
    """The once-per-process throttle on the reworded-upstream warning: one line per process,
    since every turn of the process would otherwise log the same drift."""

    def __init__(self) -> None:
        self.warned = False

    def reset(self) -> None:
        self.warned = False

    def first(self) -> bool:
        """True the first time it is asked in this process, False after."""

        if self.warned:
            return False
        self.warned = True
        return True


_MISS_WARNING = _MissWarning()
register_process_state(__name__, _MISS_WARNING.reset, holds=("_MISS_WARNING",))


def rewrite_safety_sentence(text: Any) -> Optional[str]:
    """``text`` with upstream's Safety bullet replaced by the fork's, or None if unchanged.

    A text that carries the verification block but neither sentence means upstream
    reworded its bullet: ONE warning per process, and the text is left alone (fail-open,
    never a second guidance paragraph beside upstream's).
    """
    if not isinstance(text, str):
        return None
    if UPSTREAM_SAFETY_SENTENCE in text:
        return text.replace(UPSTREAM_SAFETY_SENTENCE, SAFETY_SENTENCE)
    if _SAFETY_BLOCK_ANCHOR in text and SAFETY_SENTENCE not in text and _MISS_WARNING.first():
        logger.warning(
            "eternia-harness: upstream's execution-guidance Safety sentence was not found; "
            "the fork's wording was NOT applied (update agent_runtime.chat_turn.engine.prompt_guidance.UPSTREAM_SAFETY_SENTENCE)")
    return None


def _rewrite_blocks(blocks: Any) -> Optional[list]:
    """A content-block list with each text block rewritten, or None if unchanged."""
    if not isinstance(blocks, list):
        return None
    out, changed = list(blocks), False
    for index, block in enumerate(blocks):
        if isinstance(block, dict):
            new = rewrite_safety_sentence(block.get("text"))
            if new is not None:
                out[index], changed = {**block, "text": new}, True
    return out if changed else None


def _rewrite_content(content: Any) -> Any:
    """Rewritten string or block list, or None if unchanged."""
    return rewrite_safety_sentence(content) if isinstance(content, str) else _rewrite_blocks(content)


def rewrite_request_safety_sentence(request: Any) -> Optional[dict[str, Any]]:
    """The provider kwargs with the Safety bullet rewritten in the system text, or None.

    Covers the three api modes' system slots: chat ``messages`` / Responses ``input`` (system and
    developer roles),
    Anthropic ``system`` (string or text blocks) and Responses ``instructions``. The
    original request is never mutated — upstream hands every callback the same object.
    """
    if not isinstance(request, dict):
        return None
    updates: dict[str, Any] = {}
    for key in ("system", "instructions"):
        new = _rewrite_content(request.get(key))
        if new is not None:
            updates[key] = new
    for key in ("messages", "input"):  # chat messages; a Responses ``input`` item list
        messages = request.get(key)
        if not isinstance(messages, list):
            continue
        out, changed = list(messages), False
        for index, message in enumerate(messages):
            if isinstance(message, dict) and message.get("role") in _SYSTEM_ROLES:
                new = _rewrite_content(message.get("content"))
                if new is not None:
                    out[index], changed = {**message, "content": new}, True
        if changed:
            updates[key] = out
    return {**request, **updates} if updates else None
