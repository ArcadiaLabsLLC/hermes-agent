"""The harness's two system-prompt sections: a line for each tool a session has, and the Windows hint.

The lines themselves are ``prompt_guidance``'s; here is when each one is said. The ``eternia-harness`` plugin registers
both renderers.
"""

from __future__ import annotations

import sys
from typing import Any

from agent_runtime.turn_context import prompt_guidance as lines

__layer__ = "lanes"
__all__ = ["render_tool_guidance", "render_windows_tooling"]

# (every tool that must be there, the line), in the order they are said.
_TOOL_GUIDANCE: tuple[tuple[frozenset[str], str], ...] = (
    (frozenset({"tool_describe"}), lines.TOOL_DESCRIBE_GUIDANCE),
    (frozenset({"terminal"}), lines.SHELL_TOOL_PREFERENCE_GUIDANCE),
    (frozenset({"clarify"}), lines.CLARIFY_CHOICES_GUIDANCE),
    (frozenset({"skill_manage"}), lines.SKILL_MANAGE_CONFIRM_GUIDANCE),
    (frozenset({"delegate_task", "agent_chat_send"}), lines.DELEGATION_HANDOFF_GUIDANCE),
)


def _tools(session_info: Any) -> set[str]:
    """``session_info["tool_names"]`` is the comma-joined sorted tool set core renders the prompt with."""

    return set(str((session_info or {}).get("tool_names") or "").split(","))


def _fixed_lines(tools: set[str]) -> list[str]:
    said = [line for needed, line in _TOOL_GUIDANCE if needed <= tools]
    if lines.DELEGATION_HANDOFF_GUIDANCE in said and lines.WORK_SUBMIT_TOOLS <= tools:
        said[-1] = said[-1].removesuffix(".") + lines.DELEGATION_HANDOFF_WORK_CLAUSE  # the hand-off line is the last
    return said


def render_tool_guidance(session_info: Any) -> str:
    """One line per tool present in the session, and nothing for none, which core skips.

    The fixed lines are the policy moved off the brief wire descriptions (``chat_tools.downstream_schema``), so they, and
    what each ``block_class`` asks of the model, are said only to a session that runs that wire, one that carries
    ``tool_describe``: any other keeps upstream's exact prompt bytes. The ``guidance`` lines of the Launcher's app
    functions are said in any session that holds the tool: the rule, its brief and any skill derive from one text
    the host owns.
    """
    from agent_runtime.app_functions import app_function_guidance_lines
    from agent_runtime.tool_guards import SAFETY_BLOCK_GUIDANCE

    tools = _tools(session_info)
    said = _fixed_lines(tools) if "tool_describe" in tools else []
    said.extend(app_function_guidance_lines(tools))
    if {"terminal", "tool_describe"} <= tools:
        said.append(SAFETY_BLOCK_GUIDANCE)
    return "\n".join(said)


def render_windows_tooling(session_info: Any = None) -> str:
    """The hint about ``powershell.exe`` / ``cmd.exe`` for a session with the ``terminal`` tool on native Windows (not
    WSL) with a local terminal: it is about calling programs from that terminal, so no other session has it."""

    if "terminal" not in _tools(session_info) or sys.platform != "win32":
        return ""
    from hermes_constants import is_wsl
    from terminal_backends.terminal_scope import terminal_env

    if is_wsl() or (terminal_env("TERMINAL_ENV", "local") or "local").strip().lower() != "local":
        return ""
    return lines.WINDOWS_NATIVE_TOOLING_HINT
