"""``agent_add_instance`` — a lead agent staffs a workspace with instances of an agent, in one call.

Row ``RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE`` (review w1118a.53 D8; owner 2026-11-19: "yes agreed it
needs a first class row"). Seen 2026-11-19: Neko Mission Lead Beta, staffing a wave, scripted
``hermes harness persona instance create --add-instance`` in its terminal, picked placement ids by hand,
named the seats itself and left no record of who asked. This tool takes the agent and the workspace
only; ``agent_runtime.agent_lifecycle.staff`` reuses an idle instance first, places the rest through
``runtime.agent.place`` (the runtime names each "<agent> · 2"), records the asking instance as each new
one's ``spawned_by``, and holds the asker to its coordinator spawn budget.

A door and nothing else: it resolves WHO is asking from the turn's own session and hands the call down.
"""

from __future__ import annotations

import json

__layer__ = "lanes"
__all__ = ["AGENT_ADD_INSTANCE_SCHEMA", "agent_add_instance"]

AGENT_ADD_INSTANCE_SCHEMA = {
    "name": "agent_add_instance",
    "description": (
        "Add instances of an agent to a workspace, e.g. to staff a wave. Idle instances already there are "
        "reused first; the runtime places and names the rest. Ask for every instance you need in ONE call. "
        "New instances count against your spawn budget (your agent's autonomy and the install's "
        "coordinator_permissions.max_spawns); past it the answer says what to ask the person for."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "agent": {
                "type": "string",
                "description": "The agent: its id (e.g. 'dev'), its name, or one of its personainst_* handles.",
            },
            "workspace": {
                "type": "string",
                "description": "The workspace id or name. Omit for your own workspace.",
            },
            "count": {
                "type": "integer",
                "description": "How many instances you need in all (1-6, default 1).",
            },
        },
        "required": ["agent"],
    },
}


def agent_add_instance(agent=None, workspace=None, count=None, *, requested_by_session=None, seated=None) -> str:
    """Staff ``workspace`` with ``count`` instances of ``agent``; the answer is the runtime's, as JSON. ``seated``: which
    instances are not idle, when another caller than the tool knows of more (``staff.idle_instances``)."""

    from agent_runtime.agent_lifecycle import StaffRefused, staff_agent_instances
    from agent_runtime.agents import request_actor
    from agent_runtime.chat_history import recall_reader

    session = str(requested_by_session or "").strip() or None
    # The asking agent instance, read off the turn's own chat session — never a param the model fills.
    # MUTATION: pass requested_by=None and test_the_tool_places_a_numbered_instance_that_names_the_asking_instance reddens.
    asker = request_actor(session=session)
    wanted = 1 if count is None else count
    asking = recall_reader(session)
    if asking.unread:
        # MUTATION: go on and test_no_agent_is_added_from_a_chat_that_does_not_read adds one whose chat is nobody's.
        return json.dumps({"ok": False, "reason": "asking_chat_unread", "error":
                           "Your own chat could not be read just now, so no agent was added. Try again in a moment; if "
                           "it keeps happening, tell the person you work for."})
    try:
        answer = staff_agent_instances(
            agent, workspace=workspace, count=wanted, requested_by=asker, asking_session=session,
            # MUTATION: leave it out and test_an_added_agents_chat_is_its_askers_accounts is in nobody's Chat history.
            chat_account=(asking.thread_owner or {}).get("client_scope"), seated=seated,
        )
    except StaffRefused as exc:
        return json.dumps({"ok": False, "error": str(exc), "reason": exc.reason,
                           **{k: v for k, v in exc.data.items() if v is not None}})
    return json.dumps({"ok": "stopped" not in answer, **answer})
