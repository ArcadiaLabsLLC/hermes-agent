"""``schedule_manage`` — the one fork tool over the serve's scheduler (dispatcher plan §4, B4).

A persona arms a ``PersonaPrompt`` (a prompt that arrives later as one queued turn of a named persona
instance) or a ``RunTask`` (a board task run again and again by the agent it names — owner 2026-11-12:
"agents should also be able to schedule it for you", ``RT-SCHEDULE-RUN-TASK-REPEATS``), lists, pauses,
resumes or disarms. ``armed_by`` names the agent copy whose turn armed it, and only that copy's turns change it;
an agent lists those that run in a chat it may read, and the person changes each (``runtime.schedule.*``);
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
#: ``where``: what an agent answers when the chat it names already has a schedule.
_HERE, _NEW = "here", "new_instance"
_ITS_CHAT_IS_GONE = "the chat of this schedule is not here any more; the agent that armed it can only disarm it"

SCHEDULE_MANAGE_SCHEMA: dict[str, Any] = {
    "name": "schedule_manage",
    "description": (
        "Schedule a prompt to arrive later as a turn of one saved chat of an agent (queued behind any turn "
        "already running there), or schedule a board task to be run by an agent (run_task: the task is read "
        "afresh at each run and stays open between runs of a repeating schedule), list armed schedules, or "
        "pause, resume, move to another chat or disarm one you armed yourself; the person changes the others. "
        "Triggers: at (UTC ISO time), every "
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
            "chat_id": {"type": "string", "description": "arm: the saved chat every run goes to; move: the chat it "
                                                         "goes to now. Left out of an arm: this chat for a schedule of your own, the agent's current one for another's."},
            "where": {"type": "string", "enum": [_HERE, _NEW],
                      "description": "arm, when the chat already has a schedule: into that chat all the same, or into the "
                                     "chat of another copy of the agent."},
            "title": {"type": "string", "description": "arm: what the person sees it called."},
            "prompt": {"type": "string", "description": "arm: the message the turn starts with."},
            "run_task": {
                "type": "object",
                "description": "arm, instead of prompt: {workspace_id, slot, task_id, persona_instance_id, "
                               "goal_mode: none|until_done, note?} — omit note to bind the unique task at arm.",
            },
            "replace": {"type": "boolean", "description": "arm: overwrite your schedule already under the key. A paused one stays "
                                                           "paused unless enabled is true."},
            "enabled": {"type": "boolean", "description": "arm, move: false arms it paused, true turns a paused one on."},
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


def _unread_chat(args: dict[str, Any], session_id: Any) -> str | None:
    """Which argument names a chat the asking agent may not read, as ``runtime.schedule`` asks of a client."""
    from agent_runtime.chat_history import recall_reader

    trigger = args.get("trigger")
    named = {"trigger.root": trigger.get("root") if isinstance(trigger, dict) else None, "chat_id": args.get("chat_id")}
    for name, chat in named.items():
        if chat and str(chat) not in recall_reader(session_id).readable([str(chat)]):
            return name
    return None


def _chat_of(instance_id: str, agent: str, session_id: Any) -> str | None:
    """The chat a schedule for ``instance_id`` runs in when none is named: the one ``agent`` is asked in, or another
    agent's current one."""
    from agent_runtime.agents import PersonaInstanceStore

    if instance_id == agent and session_id:
        return str(session_id)
    try:
        return PersonaInstanceStore().get(instance_id).default_chat_session_id
    except (OSError, ValueError):
        return None


def _settle_chat(params: dict[str, Any], args: dict[str, Any], agent: str, who: str, session_id: Any) -> dict[str, Any] | None:
    """Puts the chat an arm's schedule runs in into ``params``. The question to the agent instead, with nothing armed,
    when a schedule is in that chat already and the agent said nothing of it."""
    from agent_runtime.work_schedules import schedule_store
    from agent_runtime.work_schedules.job_chat import chat_to_run_in

    key = str(params["key"] or "").strip()
    known = schedule_store.load_one(key) if key else None
    # One that is there keeps its chat unless told, and another's is refused where it is changed.
    if not key or (known is not None and (known.armed_by != who or not args.get("chat_id"))):
        return None
    # Refused before anything is asked, or placed, for it.
    schedule_store.action_from_wire(params["action"])
    schedule_store.trigger_from_wire(params["trigger"] if isinstance(params["trigger"], dict) else {"kind": "none"})
    params["chat_id"] = args.get("chat_id")
    instance = str(params["action"]["persona_instance_id"])
    if args.get("where") == _NEW:
        params["chat_id"] = _new_chat(instance, session_id)
        return None
    chat = chat_to_run_in(params["chat_id"] or _chat_of(instance, agent, session_id))
    params["chat_id"] = chat.chat_id
    there = [record for record in schedule_store.load_all() if record.chat_id == chat.chat_id and record.key != key]
    # MUTATION: drop the question and test_the_tool_asks_before_a_second_job_goes_into_a_chat reddens.
    if not there or args.get("where") == _HERE:
        return None
    return {"needs_choice": [_HERE, _NEW], "chat_id": chat.chat_id,
            "schedules": [{"key": record.key, "title": record.title} for record in there],
            "warning": "Nothing was armed: that chat already has a schedule, and the two would run one after the other in "
                       f"one conversation. Arm it again with where: {_HERE}, or where: {_NEW} to give it a copy of the "
                       "agent with a chat of its own. Ask the person if you do not know which they want."}


def _leaves_its_story(params: dict[str, Any], args: dict[str, Any], agent: str | None) -> bool:
    """Whether a schedule armed in a story would run outside it: for another agent or in a new chat. One that runs in the
    story itself stays there, as each of its turns reads the story's own facts."""

    action = params["action"]
    return action["type"] != "persona_prompt" or action["persona_instance_id"] != agent or args.get("where") == _NEW


def _told_schedules(records: Any, session_id: Any) -> dict[str, bool]:
    """The keys of those *records* the asking chat may know of: True where each runs in a chat it may read. False where no
    store here knows the chat, a deleted story's too: nobody can tell whose it was, so its key alone is told and the agent
    copy that armed it may stop it. One of before that names no chat stays apart from a chat that reads itself alone."""
    from agent_runtime.chat_history import recall_reader

    reader, records = recall_reader(session_id), list(records)
    told = reader.may_be_told([record.chat_id for record in records if record.chat_id])
    # MUTATION: answer every key and test_a_storys_schedules_and_the_other_chats_are_strangers reddens.
    return {record.key: told.get(record.chat_id, True) for record in records
            if (record.chat_id in told if record.chat_id else not reader.alone)}


def _new_chat(instance_id: str, session_id: Any) -> str:
    """The chat of another copy of the agent, in its workspace: an idle one without schedules, else one placed now, as
    the ``agent_add_instance`` tool does and within its limits."""
    from agent_runtime.agent_lifecycle import running_group_chat_seats
    from agent_runtime.agent_requests import agent_add_instance
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.work import Reason, WorkRefused
    from agent_runtime.work_schedules import schedule_store

    store = PersonaInstanceStore()
    try:
        workspace = store.get(instance_id).workspace_id
    except (OSError, ValueError) as gone:
        raise WorkRefused(Reason.PERSONA_UNAVAILABLE, instance_id) from gone
    taken = {record.chat_id for record in schedule_store.load_all()}
    busy = {copy.id for copy in store.list_all() if not copy.default_chat_session_id or copy.default_chat_session_id in taken}
    answer = json.loads(agent_add_instance(instance_id, workspace, 1, requested_by_session=session_id,
                                           seated=lambda install: (running_group_chat_seats(install) or frozenset()) | busy))
    if not answer.get("instances"):
        raise WorkRefused(Reason.DENIED, str(answer.get("error") or (answer.get("stopped") or {}).get("message") or ""))
    return str(answer["instances"][0]["default_chat_session_id"])


def _calling_agent() -> str | None:
    """The agent copy whose live turn is calling, never from an argument; None outside an agent's turn."""
    from agent_runtime.work import calling_instance

    instance = calling_instance()
    return None if instance is None else str(instance.id)


def handle_schedule_manage(args: dict[str, Any], **kwargs: Any) -> str:
    from agent_runtime.chat_turn import turn_requester
    from agent_runtime.turn_run import STORY_STAYS_HERE, turn_in_a_story
    from agent_runtime.devices import device_note, peer_store_root, turn_is_on_own_account
    from agent_runtime.work import Reason, WorkRefused, accounts_own_refusal
    from agent_runtime.work_schedules import schedule_store
    from agent_runtime.work_schedules.schedule_ops import execute

    op = str(args.get("action") or "")
    params = {"key": args.get("key"), "trigger": args.get("trigger"), "enabled": args.get("enabled")}
    if op == "arm":
        params["action"] = _arm_action(args)
        params["replace"] = args.get("replace") is True
        params["ends"] = args.get("ends")
        params["skip_while_running"] = args.get("skip_while_running")
        params["title"] = args.get("title")
    asker = turn_requester()
    try:
        # MUTATION: skip this and test_what_is_the_accounts_own's agent lists them for another account's phone.
        if not turn_is_on_own_account(asker):
            raise accounts_own_refusal()
        # MUTATION: skip this and test_an_agent_uses_the_schedules_for_its_own_account_alone arms one on a chat that is not there.
        if op in ("arm", "move") and (unread := _unread_chat(args, kwargs.get("session_id"))) is not None:
            raise WorkRefused(Reason.SCHEDULE_INVALID, f"{unread} names no saved chat that you can read")
        agent = _calling_agent()
        if agent is None and op != "list":
            raise WorkRefused(Reason.DENIED, "only an agent's own turn sets or changes a schedule")
        who = f"tool:schedule_manage:{agent or '-'}"
        if op == "move":
            params["chat_id"] = args.get("chat_id")
        session_id, key = kwargs.get("session_id"), str(params["key"] or "").strip()
        story = op != "list" and turn_in_a_story(session_id)
        if op == "arm" and story and _leaves_its_story(params, args, agent):
            raise WorkRefused(Reason.DENIED, STORY_STAYS_HERE)
        known = schedule_store.load_one(key) if key and op != "list" else None
        told = _told_schedules([known], session_id) if known is not None else {}
        if known is not None and key not in told:
            raise WorkRefused(Reason.DENIED, STORY_STAYS_HERE if story else
                              "this key is taken by a schedule of a chat you cannot read; the person can change it")
        if known is not None and not told[key] and op != "disarm":
            raise WorkRefused(Reason.DENIED, _ITS_CHAT_IS_GONE)
        if op == "arm" and (question := _settle_chat(params, args, agent, who, kwargs.get("session_id"))) is not None:
            return json.dumps(question)
        device = device_note(peer_store_root(), asker.device_id) if asker is not None and asker.device_id else None
        done = execute(op, params, armed_by=who, own_only=True, device=device)
        if op == "list":
            told = _told_schedules(schedule_store.load_all(), session_id)
            done = {**done, "schedules": [
                schedule if told[schedule["key"]] else {"key": schedule["key"], "note": _ITS_CHAT_IS_GONE}
                for schedule in done["schedules"] if schedule["key"] in told]}
        return json.dumps(done, default=str)
    except WorkRefused as refusal:
        return json.dumps({"error": refusal.reason.value, "detail": refusal.detail})
