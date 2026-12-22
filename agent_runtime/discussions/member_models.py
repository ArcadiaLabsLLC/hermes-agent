"""Exact member controls. The execution adapter owns the model's read, its validation and the one write."""
from __future__ import annotations

from .native_context import owner_reader
from .run_values import DiscussionError, digest
from .room_owner import room_client_scope
from .run_records import expect_run_revision

__layer__ = "lanes"


class _Replayed(Exception):
    """A concurrent request already won the G9 command key."""


def _member_model_binding(service, run, member, own):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import effective_workspace_id

    live = service.context.resolve_member(run, member)
    if any(live[k] != member[k] for k in ("persona_id", "profile", "instance_id", "install_id")):
        raise DiscussionError("profile_binding_changed")
    instance = PersonaInstanceStore().get(member["instance_id"])
    placement = effective_workspace_id(instance, active_workspace_id=None)
    owner = room_client_scope(run)
    if placement and placement not in service.context.authorized_workspaces(owner_reader(owner, own), workspace_id=placement):
        raise DiscussionError("scope_denied")
    return dict(install_id=member["install_id"], persona_id=member["persona_id"],
                persona_instance_id=member["instance_id"], session_id=member["session_id"],
                workspace_id=placement, client_scope=owner)


def member_models(service, params, actor, *, select=False, granted, reader):
    from agent_runtime.chats import OperatorConversationRefused

    rid, mid = params["run_id"], params["member_id"]
    run = service.runs.get(rid, params["workspace_id"])
    signature = digest({"operation": "member_model", "actor": actor, "params": params})
    if select:
        prior = service.runs.model_receipt(rid, params["idempotency_key"], signature)
        if prior:
            return {"member_id": mid, "command_result": prior}
        expect_run_revision(run, params["expect_revision"])
    if not service.accepting:
        raise DiscussionError("runtime_stopping")
    if run["phase"] not in {"open", "paused"}:
        raise DiscussionError("run_not_editable")
    member = next((m for m in service.runs.members(rid)
                   if m["member_id"] == mid and m["status"] == "active"), None)
    if member is None:
        raise DiscussionError("member_not_found")
    with service.context.scope():
        target = _member_model_binding(service, run, member, reader.own)
        try:
            if select:
                receipt = _select(service, params, signature, run, member, target, granted, reader)
                return {"member_id": mid, "command_result": receipt}
            result = service.executions.for_run(run).member_model(member, target)
            current = service.runs.get(rid, params["workspace_id"])
            expect_run_revision(current, run["revision"])
            if not granted() or _member_model_binding(service, current, member, reader.own) != target:
                raise DiscussionError("scope_denied")
            return {"member_id": mid, "run_revision": run["revision"], "read_revision": result["read_revision"],
                    "facts": _with_context_fill(service, result["facts"], member)}
        except OperatorConversationRefused as exc:
            raise DiscussionError(exc.reason) from exc


def _select(service, params, signature, run, member, target, granted, reader):
    rid, key = run["run_id"], params["idempotency_key"]
    claimed = False
    choice = {k: params[k] for k in ("model_id", "reasoning_effort") if k in params}
    scope = "agent_default" if params.get("save_default") else "conversation"

    def claim():
        nonlocal claimed
        from .definition_rpc import workspace_access
        workspace_access(service.context, run["workspace_id"], owner_reader(run["owner_scope"], reader.own), write=True)
        # The agent's default lives in its own record, its workspace's content: write intent, the caller's reader.
        # MUTATION: drop this arm and test_discussion_instance_models' account saves a local agent's default.
        if scope == "agent_default" and not service.context.agent_writable(reader, target["workspace_id"]):
            raise DiscussionError("scope_denied")
        if _member_model_binding(service, run, member, reader.own) != target:
            raise DiscussionError("profile_binding_changed")
        with service._lock:
            if not service.accepting:
                raise DiscussionError("runtime_stopping")
            if not granted():
                raise DiscussionError("scope_denied")
            if service.state.unresolved(rid, member["member_id"]):
                raise DiscussionError("conversation_busy")
            if service.runs.claim_model(params, member, signature, target["workspace_id"]):
                raise _Replayed
            claimed = True

    try:
        service.executions.for_run(run).select_member_model(member, dict(target, scope=scope, **choice), key, claim)
        return service.runs.finish_model(rid, key, signature)
    except DiscussionError as exc:
        if claimed and exc.reason != "operation_outcome_unknown":  # refused, not unknown: the room goes on
            service.runs.finish_model(rid, key, signature, refused=exc.reason)
        raise
    except _Replayed:
        return service.runs.model_receipt(rid, key, signature)
    except Exception as exc:
        if claimed:
            raise DiscussionError("operation_outcome_unknown") from exc
        raise
    finally:
        if claimed:
            service.announce((rid,))


def _with_context_fill(service, facts, member):
    """How full the member's context is, from the reader the serve hands the service at bind
    (``chat_context_fill``: the figure Details shows for that chat). A member's turn runs the
    mission-chat commit, which persists the row it reads. Absent until the session has one."""
    fill = service.context_fill(member["instance_id"], member["session_id"]) if service.context_fill else None
    return {**facts, "usage": {**(facts.get("usage") or {}), **fill}} if fill else facts
