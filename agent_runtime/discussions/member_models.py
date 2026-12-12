"""Room model controls delegate to each exact session's existing owner."""
from __future__ import annotations

from .run_values import DiscussionError
from .room_owner import room_client_scope

__layer__ = "lanes"


def member_models(service, params, *, select=False):
    run = service.runs.get(params["run_id"], params["workspace_id"])
    if not service.accepting or run["phase"] not in {"open", "paused"}:
        raise DiscussionError("runtime_stopping")
    member = next((m for m in service.runs.members(run["run_id"])
                   if m["member_id"] == params["member_id"] and m["status"] == "active"), None)
    if member is None:
        raise DiscussionError("member_not_found")
    return {"member_id": member["member_id"],
            "facts": _instance_models(service, run, member, params, select=select)}


def _instance_models(service, run, member, params, *, select):
    from agent_runtime.chats import OperatorConversationRefused
    from agent_runtime.chats import operator_model_facts, select_operator_model
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.workspaces import effective_workspace_id

    # A non-spatial room does not move its members. The operator model API names
    # the member's actual placement, while room authorization has already checked
    # the room's own workspace and account. Neither read nor choice opens a chat.
    with service.context.scope():
        live = service.context.resolve_member(run, member)
        if any(live[k] != member[k] for k in ("persona_id", "profile")):
            raise DiscussionError("profile_binding_changed")
        instance = PersonaInstanceStore().get(member["instance_id"])
        target = dict(install_id=member["install_id"], persona_id=member["persona_id"],
            persona_instance_id=member["instance_id"], session_id=member["session_id"],
            workspace_id=effective_workspace_id(instance, active_workspace_id=None),
            client_scope=room_client_scope(run))
        try:
            if not select:
                return _with_context_fill(operator_model_facts(target)["facts"], member)
            # Share the room's admission lock and queued/uncertain-task guard;
            # the model owner additionally fences the native session lease.
            with service._lock:
                if not service.accepting:
                    raise DiscussionError("runtime_stopping")
                current = service.runs.get(run["run_id"], run["workspace_id"])
                if current["phase"] not in {"open", "paused"}:
                    raise DiscussionError("runtime_stopping")
                if not any(m["member_id"] == member["member_id"] and m["status"] == "active"
                           for m in service.runs.members(run["run_id"])):
                    raise DiscussionError("member_not_found")
                if service.runs.pending(run["run_id"]) or service.state.unresolved(run["run_id"], member["member_id"]):
                    raise DiscussionError("conversation_busy")
                return _with_context_fill(select_operator_model({**target, "model_id": params["model_id"],
                    "scope": "agent_default" if params.get("save_default", False) else "conversation"})["facts"],
                    member)
        except OperatorConversationRefused as exc:
            raise DiscussionError(exc.reason) from exc


def _with_context_fill(facts, member):
    """How full the member's context is: the figure Details shows for that chat.

    One owner: the session's newest prompt-context row's ``context_budget`` (the
    row ``runtime.prompt_context.chat`` answers), never a second estimate. A
    member's turn runs the mission-chat commit, which persists that row. Absent
    until the session has one; only the two counts leave, never prompt text."""
    from agent_runtime.prompt_observability import load_chat_latest_context_row

    row = load_chat_latest_context_row(member["instance_id"], member["session_id"])
    budget = row.get("context_budget") if row else None
    if not isinstance(budget, dict):
        return facts
    used, window = budget.get("used_tokens"), budget.get("window_tokens")
    if not all(type(v) is int for v in (used, window)) or used < 0 or window <= 0:
        return facts
    return {**facts, "usage": {**(facts.get("usage") or {}), "context_used": used, "context_max": window}}
