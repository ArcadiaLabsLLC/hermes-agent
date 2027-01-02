"""``schedule_manage`` — the one fork tool over the serve's scheduler (dispatcher plan §4, B4).

A persona arms a ``PersonaPrompt`` (a prompt that arrives later as one queued turn of a named persona
instance) or a ``RunTask`` (a board task run again and again by the agent it names — owner 2026-11-12:
"agents should also be able to schedule it for you", ``RT-SCHEDULE-RUN-TASK-REPEATS``), lists, pauses,
resumes or disarms. ``armed_by`` names the agent copy whose turn armed it, and only that copy's turns change it;
every agent lists them all, and the person changes each (``runtime.schedule.*``);
batches and frozen Work assignments are armed by the operator only (``runtime.schedule.arm``). An arm goes
through ``schedule_ops.execute``, so the record it stores is the one the RPC stores. The tool lives in the opt-in ``schedule`` toolset, never ``harness_core``:
manual by default means a persona schedules only when the operator opted its profile in. It replaces
upstream's ``cronjob`` for the fork: no script, no delivery adapter, no session per run (RT-D1/D6 moot).
"""

from __future__ import annotations

import json
from typing import Any

from agent_runtime.work_schedules.schedule_verbs import SCHEDULE_VERBS

__layer__ = "lanes"
__all__ = ["SCHEDULE_MANAGE_SCHEMA", "SCHEDULE_TOOLSET", "handle_schedule_manage"]

SCHEDULE_TOOLSET = "schedule"

SCHEDULE_MANAGE_SCHEMA: dict[str, Any] = {
    "name": "schedule_manage",
    "description": (
        "Schedule a prompt to arrive later as a turn of a persona instance's chat (queued behind any turn "
        "already running there), or schedule a board task to be run by an agent (run_task: the task is read "
        "afresh at each run and stays open between runs of a repeating schedule), list armed schedules, or "
        "pause, resume or disarm one you armed yourself; the person changes the others. Triggers: at (UTC ISO time), every "
        "(minutes), cron (5-field expression + tz), when_idle (fires once the chat root has been idle for "
        "a minute). A schedule here delivers a message to an agent's chat; a cron job (cronjob_manage, "
        "where you hold it) runs a standalone job with its own session and delivery target."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(SCHEDULE_VERBS)},
            "key": {"type": "string", "description": "Schedule key (letters, digits, _ . : -); arm joins an existing key."},
            "persona_instance_id": {"type": "string", "description": "arm: the instance whose chat receives the prompt."},
            "prompt": {"type": "string", "description": "arm: the message the turn starts with."},
            "run_task": {
                "type": "object",
                "description": "arm, instead of prompt: {workspace_id, slot, task_id, persona_instance_id, "
                               "goal_mode: none|until_done, note?} — omit note to bind the unique task at arm.",
            },
            "replace": {"type": "boolean", "description": "arm: overwrite your schedule already under the key. A paused one stays "
                                                           "paused unless enabled is true."},
            "enabled": {"type": "boolean", "description": "arm: false arms it paused, true turns a paused one on."},
            "ends": {"type": "object",
                     "description": "arm: {after_fires: <runs, >= 1>, until: <ISO time with offset>} — when it stops."},
            "skip_while_running": {"type": "boolean",
                                   "description": "arm run_task: skip a run while the last one is still going (default true)."},
            "trigger": {
                "type": "object",
                "description": "arm: {kind: at|every|cron|when_idle, at, minutes, expr, tz, root}.",
            },
        },
        "required": ["action"],
    },
}


def _arm_action(args: dict[str, Any]) -> dict[str, Any]:
    """The action an arm names: ``run_task`` when the call carries one, else the prompt."""

    instance = args.get("persona_instance_id") or ""
    task = args.get("run_task")
    if isinstance(task, dict):
        return {**task, "type": "run_task", "persona_instance_id": task.get("persona_instance_id") or instance}
    return {"type": "persona_prompt", "persona_instance_id": instance, "prompt": args.get("prompt") or ""}


def _root_is_readable(args: dict[str, Any], session_id: Any) -> bool:
    """Whether the chat a schedule waits for is one the asking agent may read, as ``runtime.schedule`` asks of a client."""
    from agent_runtime.chat_history import recall_reader

    trigger = args.get("trigger")
    root = trigger.get("root") if isinstance(trigger, dict) else None
    return not root or str(root) in recall_reader(session_id).readable([str(root)])


def _calling_agent() -> str | None:
    """The agent copy whose live turn is calling, never from an argument; None outside an agent's turn."""
    from agent_runtime.work import calling_instance

    instance = calling_instance()
    return None if instance is None else str(instance.id)


def handle_schedule_manage(args: dict[str, Any], **kwargs: Any) -> str:
    from agent_runtime.chat_turn import turn_requester
    from agent_runtime.devices import device_note, peer_store_root, turn_is_on_own_account
    from agent_runtime.work import Reason, WorkRefused, accounts_own_refusal
    from agent_runtime.work_schedules.schedule_ops import execute

    op = str(args.get("action") or "")
    params = {"key": args.get("key"), "trigger": args.get("trigger")}
    if op == "arm":
        params["action"] = _arm_action(args)
        params["replace"] = args.get("replace") is True
        params["ends"] = args.get("ends")
        params["skip_while_running"] = args.get("skip_while_running")
        params["enabled"] = args.get("enabled")
    asker = turn_requester()
    try:
        # MUTATION: skip this and test_what_is_the_accounts_own's agent lists them for another account's phone.
        if not turn_is_on_own_account(asker):
            raise accounts_own_refusal()
        # MUTATION: skip this and test_an_agent_uses_the_schedules_for_its_own_account_alone arms one on a chat that is not there.
        if op == "arm" and not _root_is_readable(args, kwargs.get("session_id")):
            raise WorkRefused(Reason.SCHEDULE_INVALID, "trigger.root names no saved chat that you can read")
        agent = _calling_agent()
        if agent is None and op != "list":
            raise WorkRefused(Reason.DENIED, "only an agent's own turn sets or changes a schedule")
        who = f"tool:schedule_manage:{agent or '-'}"
        device = device_note(peer_store_root(), asker.device_id) if asker is not None and asker.device_id else None
        return json.dumps(execute(op, params, armed_by=who, own_only=True, device=device), default=str)
    except WorkRefused as refusal:
        return json.dumps({"error": refusal.reason.value, "detail": refusal.detail})
