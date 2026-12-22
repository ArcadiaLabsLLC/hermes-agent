"""A blocked terminal result says which class it is (RT-SAFETY-BLOCK-CLASS-FIELD).

Plan ``docs/agent-runtime-harness/planned/safety-block-recovery-2026-10-25.md`` §2.2-2.3. The
self-repo guard's refusal is an ordinary tool result (``{"exit_code": 1, "error": …, "status":
"blocked"}``); its envelope did not say whether the model can fix it, so neither the model nor the
Launcher could branch on it. The eternia-harness plugin's ``transform_tool_result`` hook adds
``block_class: "fixable" | "final"`` (``agent_runtime.tool_guards.self_repo_guard_vars.block_class``) and the
tool-guidance section carries :data:`SAFETY_BLOCK_GUIDANCE`, which tells the model what each class
asks of it. No retry loop in the runtime: the model respells a fixable block once, itself.

RT-FU-A-READ-ONLY-CHECK-IN-A-HELPERS-TERMINAL-WAITS-ON-AN-APPROVAL: an approval nobody answered
is its own class, ``unanswered``. It used to read ``final``, whose guidance ends the turn, and
upstream's timeout text told the agent to "Stop the current workflow", so an agent request's
target whose one check timed out stopped its whole job. The command still never runs and is never
retried or reworded; only the rest of the job goes on.

RT-FU-A-HELPER-GIVES-UP-ITS-ROW-AFTER-ONE-UNANSWERED-STEP: that was not enough. Seen 2026-11-21
05:23Z: an agent request's target whose one read (failures out of its own test log) went unanswered was still told
"do NOT attempt the same outcome via a different command" here, and "reach its result another way"
was forbidden by the guidance; its job needed that read, its brief said "name it and stop", so it
released its queue row and stopped. An unanswered step now forbids only a CHANGE by another route:
what it would only have read may be read another way that runs unasked, and the task and its claim
are kept.
"""

from __future__ import annotations

import json
import re
from typing import Any

__layer__ = "policy"
__all__ = ["BLOCK_UNANSWERED", "SAFETY_BLOCK_GUIDANCE", "classify_terminal_block"]

#: The terminal guard status this classifies; every other guard result is left alone.
BLOCKED_STATUS = "blocked"

#: RT-FU-A-READ-ONLY-CHECK-IN-A-HELPERS-TERMINAL-WAITS-ON-AN-APPROVAL: an approval request that
#: timed out unanswered (``approval.gate``'s timeout texts, command and action gates alike).
BLOCK_UNANSWERED = "unanswered"
UNANSWERED_PREFIXES = (
    "BLOCKED: Command timed out without user response.",
    "BLOCKED: Action timed out without user response.",
)
#: Upstream's sentences that forbid every other route and end the whole job, and what an
#: unanswered approval says instead (``approval.gate._STOP_COMMAND``).
NO_OTHER_ROUTE_SENTENCE = (
    "Do NOT retry this command, do NOT rephrase it, and do NOT attempt the same outcome via a "
    "different command."
)
CHANGE_NO_OTHER_ROUTE_SENTENCE = (
    "Do NOT retry this command or rephrase it, and make no change it would have made by a different "
    "command."
)
STOP_WORKFLOW_SENTENCE = (
    "Stop the current workflow and wait for the user to respond before taking any further "
    "destructive or irreversible action."
)
CARRY_ON_SENTENCE = (
    "Only this step is blocked, not your task: keep the task and any claim on it, read what it would "
    "only have read another way that runs without an approval, carry on with the steps that do not "
    "need it, and name this command in your reply so the user can approve it later."
)

#: What upstream's refusal of a turn no person sent ends in, and what it advises there: another way to the same end.
_NOBODY_THERE = re.compile(r"approvals\.(?:cron|unattended)_mode: approve")
_ANOTHER_WAY = re.compile(r"Find an alternative approach that avoids this \w+\.|Use normal tools instead, or set")
TELL_THE_PERSON = ("It did not run. Do not reach the same end another way: go on with the rest, and say in your reply "
                   "what was blocked and which setting allows it.")

SAFETY_BLOCK_GUIDANCE = (
    "A terminal result with `status: blocked` carries `block_class`: on `fixable`, respell the command "
    "once in this same turn as its error says (spell the directory out, or assign the variable in an "
    "earlier statement); on `unanswered`, nobody answered its approval: that command did not run, do not "
    "retry or reword it or make its change another way, but it does not end your task -- keep the task "
    "and any claim, read what it would only have read another way that runs unasked, carry on with the "
    "rest of the work and name it in your reply; on `final`, do not retry or reword it -- say in your reply what was blocked and "
    "why, and offer to continue in a new turn."
)


def _refused_with_nobody_there(result: str) -> str | None:
    """A call refused because no person sent the turn tells its agent to say so, not to look for another way round.
    None for any other result."""

    if "BLOCKED: " not in result or not _NOBODY_THERE.search(result):
        return None
    told = _ANOTHER_WAY.sub(lambda found: TELL_THE_PERSON + (" To allow it, set" if found[0].endswith("set") else ""),
                            result, count=1)
    return None if told == result else told


def classify_terminal_block(tool_name: Any = None, result: Any = None, **_kwargs: Any) -> str | None:
    """``transform_tool_result`` hook: the blocked terminal result with ``block_class`` added, and a call refused with
    nobody there in our words; else None."""

    if tool_name in ("terminal", "execute_code") and isinstance(result, str):
        if (told := _refused_with_nobody_there(result)) is not None:
            return _classified(told) or told
    return _classified(result) if tool_name == "terminal" else None


def _classified(result: Any) -> str | None:
    if not isinstance(result, str) or BLOCKED_STATUS not in result:
        return None
    try:
        payload = json.loads(result)
    except ValueError:
        return None
    if not isinstance(payload, dict) or payload.get("status") != BLOCKED_STATUS or "block_class" in payload:
        return None
    error = payload.get("error")
    if isinstance(error, str) and error.startswith(UNANSWERED_PREFIXES):
        payload["block_class"] = BLOCK_UNANSWERED
        payload["error"] = error.replace(NO_OTHER_ROUTE_SENTENCE, CHANGE_NO_OTHER_ROUTE_SENTENCE).replace(
            STOP_WORKFLOW_SENTENCE, CARRY_ON_SENTENCE)
        return json.dumps(payload, ensure_ascii=False)
    from agent_runtime.tool_guards.self_repo_guard_vars import block_class

    payload["block_class"] = block_class(error)
    return json.dumps(payload, ensure_ascii=False)
