"""Why a call to a tool did not run, decided at the call: the one answer the agent, the live chat and the stored chat get.

A call meets one of three walls: a direct call to a name the agent was not sent is turned back by upstream's name check,
one through the search tools by its scope check, and any other by the harness plugin's ``pre_tool_call`` hook. All three
say what :func:`why_refused` finds.
"""

from __future__ import annotations

import functools
import json
import logging
from typing import Any

from agent_runtime.vocabulary import (
    LEVEL_LOOK, PERMISSION_MODE_READ_ONLY, REFUSED_CANNOT_RUN, REFUSED_HELD_BACK, REFUSED_LEVEL, REFUSED_OTHER,
    REFUSED_SWITCHED_OFF, RefusedCall, current_persona_turn_agent, effective_permission_mode, read_refused_call,
    when_whole)

__layer__ = "stores"
__all__ = ["blocked_call_message", "guard_refusal", "say_why_a_call_is_refused", "show_refused_call", "why_refused"]

logger = logging.getLogger(__name__)


def why_refused(name: str) -> RefusedCall:
    """Why the running agent may not call *name* now. A switch before the level: it holds at every one."""
    from hermes_constants import get_hermes_home

    from agent_runtime.chat_tools.tool_names import reading_tools
    from agent_runtime.chat_tools.tool_needs import cannot_run, tool_needs
    from agent_runtime.chat_tools.tool_surface import registered_toolset, requested_tool_names
    from agent_runtime.install_roots import read_switched_off, withheld_by_the_install

    home, group = get_hermes_home(), registered_toolset(name)
    not_here = RefusedCall(REFUSED_OTHER, f"{name} is not available in this chat.", group=group)
    agent = current_persona_turn_agent()
    # First, so somebody let into a messaging chat learns nothing of what its owner chose.
    if agent is not None and name not in requested_tool_names(getattr(agent, "enabled_toolsets", None)):
        return not_here
    for code, off, says in (
        (REFUSED_SWITCHED_OFF, [str(row["toolset"]) for row in read_switched_off(home)],
         "{name} did not run: a person switched {off} off for this agent."),
        (REFUSED_HELD_BACK, withheld_by_the_install(home),
         "{name} did not run: this edition keeps {off} off until a person allows it for this agent."),
    ):
        if (held := next((toolset for toolset in off if name in requested_tool_names([toolset])), None)) is not None:
            return RefusedCall(code, says.format(name=name, off=held), group=held)
    if cannot_run(name):
        return RefusedCall(REFUSED_CANNOT_RUN, f"{name} cannot run now. {tool_needs(name)['text']}", group=group)
    # MUTATION: leave this out and test_a_write_under_look_only_says_the_level_stopped_it has no level.
    if _mode_now() == PERMISSION_MODE_READ_ONLY and name not in reading_tools() and not _off_at_every_level(name):
        return RefusedCall(REFUSED_LEVEL, f"{name} did not run: this chat is on Look only, which reads and changes "
                           "nothing. Only the person can choose another level.", LEVEL_LOOK, group)
    return not_here


def blocked_call_message(tool_name: Any, *, session_id: Any = None) -> str | None:
    """The refusal for a call to a tool this run blocked, or None when the call may proceed."""
    from agent_runtime.chat_tools.tool_blocks import blocked_tools_for

    name = str(tool_name or "")
    return why_refused(name).told() if name and name in blocked_tools_for(session_id) else None


def _mode_now() -> str:
    from agent_runtime.tool_guards import current_terminal_envelope_scope, ended_grant

    ended, scope = ended_grant(), current_terminal_envelope_scope()
    return effective_permission_mode(ended.mode_after if ended else scope.permission_mode if scope else None)


def _off_at_every_level(name: str) -> bool:
    from agent_runtime.chat_tools.permission_default import cost_cut_applies
    from agent_runtime.chat_tools.personas import PERSONA_BLOCKED_TOOLS, REGISTRY_HYGIENE_BLOCKED_TOOLS

    return name in REGISTRY_HYGIENE_BLOCKED_TOOLS or (
        name in PERSONA_BLOCKED_TOOLS and cost_cut_applies(PERMISSION_MODE_READ_ONLY))


def guard_refusal(name: Any, answer: dict | None) -> dict | None:
    """A guard's block with its sentence marked, so that the stored call says it was refused too."""
    from agent_runtime.chat_tools.tool_surface import registered_toolset

    if not isinstance(answer, dict) or answer.get("action") != "block":
        return answer
    message = str(answer.get("message") or "")
    if read_refused_call(json.dumps({"error": message})) is None:
        message = RefusedCall(REFUSED_OTHER, message, group=registered_toolset(str(name or ""))).told()
    return {**answer, "message": message}


def show_refused_call(name: Any, args: Any, *, result: Any, call_id: str, session_id: str,
                      error_message: str = "") -> dict[str, Any] | None:
    """Put a call that did not run on its chat's stream as one that failed, of which upstream sends nothing, and answer
    its refusal as fields. None outside an agent's own turn: a helper's calls are not its chat's."""
    from agent.display import redact_tool_args_for_display
    from tools.tool_search_catalog import TOOL_CALL_NAME

    agent = current_persona_turn_agent()
    if agent is None or not call_id or session_id != agent.session_id:
        return None
    args = args if isinstance(args, dict) else {}
    if name == TOOL_CALL_NAME and isinstance(args.get("name"), str):
        inner = args.get("arguments")
        name, args = args["name"], inner if isinstance(inner, dict) else {}
    refused = read_refused_call(result) or RefusedCall(REFUSED_OTHER, error_message or f"{name} did not run.")
    shown = redact_tool_args_for_display(name, args) or args
    if agent.tool_start_callback is not None:
        agent.tool_start_callback(call_id, name, shown)
    if agent.tool_complete_callback is not None:
        # A terminal call counts as failed by an exit code, which this one has not, or by this field.
        more = {"user_summary": refused.text} if name == "terminal" else {}
        agent.tool_complete_callback(call_id, name, shown, refused.result(**more))
    return refused.fields()


def say_why_a_call_is_refused() -> None:
    """Hung on upstream's name check and scope check, for an agent's own turns."""
    from agent_runtime.upstream_doors import wrap_call_refusals

    def named(unknown):
        @functools.wraps(unknown)
        def says(name, valid_tool_names):
            refused = _refusal_of(name)
            return _result(refused) if refused else unknown(name, valid_tool_names)

        return says

    def scoped(blocked):
        return functools.wraps(blocked)(lambda name: refused.told() if (refused := _refusal_of(name)) else blocked(name))

    def checked(validate):
        @functools.wraps(validate)
        def check(agent, assistant_message, *args, effective_task_id=None, **kwargs):
            verdict = validate(agent, assistant_message, *args, effective_task_id=effective_task_id, **kwargs)
            # MUTATION: leave it out and test_a_write_under_look_only_says_the_level_stopped_it hears no event.
            if agent is current_persona_turn_agent() and (verdict.action == "continue" or verdict.mixed_invalid_batch):
                for call in assistant_message.tool_calls:
                    name = call.function.name
                    if name not in agent.valid_tool_names and (refused := _refusal_of(name)):
                        _tell_of(agent, call, refused, effective_task_id)
            return verdict

        return check

    wrap_call_refusals(when_whole, names=named, scope=scoped, check=checked)


def _result(refused: RefusedCall) -> str:
    return json.dumps({"error": refused.told()}, ensure_ascii=False)


def _tell_of(agent: Any, call: Any, refused: RefusedCall, task_id: Any) -> None:
    """As every other refused call is told of: by ``post_tool_call``, which the name check does not send."""
    from agent.inline_tool_executors import tool_hook_ids
    from hermes_cli.lifecycle import invoke_hook
    from session_rules.turns import coalesce_tool_call_id

    try:
        args = json.loads(call.function.arguments or "{}")
    except (TypeError, ValueError):
        args = {}
    try:
        invoke_hook("post_tool_call", tool_name=call.function.name, args=args, result=_result(refused),
                    **tool_hook_ids(agent, task_id, coalesce_tool_call_id(call)), duration_ms=0, status="blocked",
                    error_type="not_offered", error_message=refused.text, middleware_trace=[])
    except Exception:  # health: allow BLE001 -- the call is refused whether or not its chat hears of it
        logger.warning("a refused call could not be shown", exc_info=True)


def _refusal_of(name: Any) -> RefusedCall | None:
    """For a real tool in an agent's own turn; a made-up name keeps upstream's hint."""
    from tools.registry import registry

    if current_persona_turn_agent() is None or not isinstance(name, str) or registry.get_entry(name) is None:
        return None
    try:
        return why_refused(name)
    except Exception:  # health: allow BLE001 -- upstream's own words then; the call does not run either way
        logger.warning("why a call was refused could not be told", exc_info=True)
        return None
