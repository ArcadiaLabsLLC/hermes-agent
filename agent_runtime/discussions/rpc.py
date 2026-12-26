"""What a ``runtime.discussion.*`` call does, behind the door: the serve's methods check, call this and shape.

``execute`` routes one operation to the service; ``subscription`` says what one ``subscribe`` call watches; the
serve owns the change feed and registers the watch itself (``agent_runtime/rpc_methods/discussion.py``)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .contract import contract_descriptor, validate_params
from .definition_rpc import definition_access, execute_definition
from .run_rpc import execute_run
from .run_values import digest, DiscussionError
from .service import DiscussionService

__layer__ = "lanes"


_CONTEXT_READS = {
    "capabilities": lambda s, p: {**contract_descriptor(), "accepting": s.accepting,
        "install_id": s.context.install_id, "execution_identity_guard": True},

}


def _principal_request(operation, raw, principal):
    from agent_runtime.chats import ConversationOwnerError
    if principal is None or principal.peer_install_id is not None:
        raise DiscussionError("scope_denied")
    try:
        principal.require_live()
    except ConversationOwnerError as exc:
        raise DiscussionError("scope_denied") from exc
    params = validate_params(operation, raw)
    if params.pop("client_scope", principal.client_scope) != principal.client_scope:
        raise DiscussionError("scope_denied")
    if principal.client_scope is not None:
        params["client_scope"] = principal.client_scope
    # MUTATION: drop ``not principal.operator`` and test_discussion_instance_models' device naming no account lists
    # every account's rooms.
    elif not principal.operator or operation not in {"capabilities", "run.list", "run.get", "run.active", "run.stop"}:
        raise DiscussionError("scope_denied")
    return params


def execute(service: DiscussionService, operation: str, raw: Any, *, actor_id: str,
            principal=None, recheck=None) -> dict[str, Any]:
    from agent_runtime.workspace_access import AccessReader
    params = _principal_request(operation, raw, principal)
    reader = AccessReader(principal.client_scope, principal.operator, principal.own)

    def granted():
        return recheck is None or recheck()

    if not granted():
        raise DiscussionError("scope_denied")
    if operation.startswith(("table.", "preset.")):
        family, action = operation.split(".", 1)
        return execute_definition(service, family, action, params, granted, own=reader.own)
    if operation in _CONTEXT_READS:
        return _CONTEXT_READS[operation](service, params)
    if operation in {"roster", "workspaces"}:
        return _catalog(service, operation, params, granted, reader.own)
    # run.list reads its own selector; a start asks the one rule with run intent at admission
    # (``DiscussionService.begin`` / ``begin_room`` through ``definition_access``), so it is not asked twice here.
    if operation not in {"run.list", "run.start", "run.start_room"}:
        from .definition_rpc import workspace_access
        write = operation not in {"run.active", "run.get", "run.member_models"}
        workspace_access(service.context, params["workspace_id"], reader, write=write)
    return execute_run(service, operation.split(".", 1)[1], params, actor_id,
                       account_access=True, granted=granted, reader=reader)


def _catalog(service, operation, params, granted, own):
    from agent_runtime.chats import client_scope, ConversationOwnerError

    try:
        owner = client_scope(params.get("client_scope"))
    except ConversationOwnerError as exc:
        raise DiscussionError("scope_denied") from exc
    if not owner or not granted():
        raise DiscussionError("scope_denied")
    from .native_context import not_listed, owner_reader
    install, reader = service.context.install_id, owner_reader(owner, own)
    visible, complete, unchecked = service.context.listed_workspaces(reader)
    if operation == "workspaces":
        return {"workspaces": [{"id": w.id, "name": w.name} for w in visible.values()], "install_id": install,
                "complete": complete}
    workspace = params["workspace_id"]
    if refusal := not_listed(workspace, visible, unchecked, "workspace_not_found"):
        raise refusal
    purpose = params["purpose"]
    claimed = service.runs.claimed_instances() if purpose == "table" else set()
    return {"agents": service.context.roster(workspace, purpose=purpose, claimed=claimed, visible=visible),
            "install_id": install, "complete": complete}


def console_actor_id(caller: Any) -> str:
    """The acting console's id: a device's stable credential identity, which survives reconnect. Never a
    self-declared actor or user id from the request's parameters. It opens with who it is, which a member's
    turn acts as: this machine's owner, a person's paired device or computer, or anyone else."""
    from agent_runtime.vocabulary import (
        CALLER_COMPUTER, CALLER_DEVICE, CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, DEVICE_KIND_CHANNEL)

    # MUTATION: call every caller an owner and test_discussion_authority_members' device takes the owner's reach.
    who = ("owner-" if caller.kind in (CALLER_STDIO_OWNER, CALLER_LOCAL_CONSOLE) else
           "device-" if caller.kind == CALLER_COMPUTER
           or (caller.kind == CALLER_DEVICE and caller.device_kind != DEVICE_KIND_CHANNEL) else "outside-")
    return who + digest({"kind": caller.kind, "device": caller.device_id})[:24]


@dataclass(frozen=True)
class DiscussionWatch:
    """One ``subscribe`` call: the workspace it watches (``None``: every one its account reads), which changes are its
    account's (``wants``, asking nobody), who asks at each push (``reader``, ``ConversationOwnerError`` once the caller
    may not), the answer about the change's workspace (``hears``), and the runs live now."""

    workspace_id: str | None
    wants: Callable[[Mapping[str, Any]], bool]
    reader: Callable[[], Any]
    hears: Callable[[Any, dict[str, Any]], tuple[Any, None]]
    baseline: Callable[[], dict[str, Any]]


def subscription(service: DiscussionService, raw: Any, *, principal=None, granted) -> DiscussionWatch:
    """Registration precedes this scoped snapshot. Reauthorize on every delivery."""
    params = _principal_request("subscribe", raw, principal)
    workspace, owner = params.get("workspace_id"), params.get("client_scope")
    if workspace is None:
        return _account_subscription(service, owner, principal, granted)

    def authorize():
        return definition_access(service.context, workspace, owner, granted, own=principal.own)

    initial = authorize()
    covered = service.definitions.sequence(initial)

    def wants(facts: Mapping[str, Any]) -> bool:
        return facts.get("client_scope") == owner and facts.get("definition_seq", covered + 1) > covered

    def baseline():
        nonlocal covered
        access = authorize()
        runs = service.changes(workspace, client_scope=owner)
        covered = service.definitions.sequence(access)
        return {"runs": runs, "definition_seq": covered}

    return DiscussionWatch(workspace, wants, _push_reader(owner, principal, granted), _push_right(service), baseline)


def _push_reader(owner: Any, principal: Any, granted) -> Callable[[], Any]:
    def reader():
        from agent_runtime.chats import ConversationOwnerError

        from .native_context import owner_reader

        if not granted():
            raise ConversationOwnerError("conversation_owner_changed")
        return owner_reader(owner, principal.own)

    return reader


def _push_right(service: DiscussionService):
    # Each change's workspace is asked about, also under the watch of every one the account reads.
    # MUTATION: answer ALLOWED and test_one_watch_hears_every_workspace's left realm is still heard.
    return lambda check, change: (service.context.push_access(check, change["workspace_id"]), None)


def _account_subscription(service: DiscussionService, owner: Any, principal: Any, granted) -> DiscussionWatch:
    """The account's runs in every workspace it reads, each asked at its own delivery and in the baseline: one whose
    membership cannot be checked is left out, never the whole watch."""

    from agent_runtime.chats import client_scope, ConversationOwnerError

    try:
        if not client_scope(owner) or not granted():
            raise DiscussionError("scope_denied")
    except ConversationOwnerError as exc:
        raise DiscussionError("scope_denied") from exc

    def reads(workspace: str) -> bool:
        try:
            definition_access(service.context, workspace, owner, granted, own=principal.own).require(workspace)
            return True
        except DiscussionError:
            return False

    def wants(facts: Mapping[str, Any]) -> bool:
        return facts.get("client_scope") == owner

    return DiscussionWatch(None, wants, _push_reader(owner, principal, granted), _push_right(service), lambda: {
        "runs": [run for run in service.changes(None, client_scope=owner) if reads(run["workspace_id"])]})
