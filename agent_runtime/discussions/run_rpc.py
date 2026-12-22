"""Run projections and admissions over the existing discussion service."""
from __future__ import annotations

from .contract import command_body
from .run_values import DiscussionError
from .member_models import member_models
from .room_owner import require_room_owner

__layer__ = "lanes"


def _active(service, params, account_access, _reader):
    return {"rooms": service.active(params["workspace_id"], client_scope=params.get("client_scope"),
                                     include_owned=account_access)}


def _list(service, params, account_access, reader):
    from agent_runtime.chats import client_scope, ConversationOwnerError

    try:
        owner = client_scope(params.get("client_scope"))
    except ConversationOwnerError as exc:
        raise DiscussionError("scope_denied") from exc
    if not account_access:
        raise DiscussionError("scope_denied")
    selector = params.get("workspace_id")
    visible = service.context.authorized_workspaces(reader, workspace_id=selector)
    return service.runs.list(owner=owner, install_id=service.context.install_id,
        workspaces={key: w.name for key, w in visible.items()}, workspace_id=selector,
        limit=params.get("limit", 50), after=params.get("after"))


def _start(service, params, actor_id, granted, own):
    return {"run": service.begin(params["workspace_id"], params["table_id"],
        expect_revision=params["expect_revision"], key=params["idempotency_key"],
        topic=params["topic"], actor_id=actor_id, client_scope=params.get("client_scope"), granted=granted, own=own)}


def _start_room(service, params, actor_id, granted, own):
    return {"run": service.begin_room(params["workspace_id"], params["spec"],
        key=params["idempotency_key"], topic=params["topic"], actor_id=actor_id,
        client_scope=params.get("client_scope"), granted=granted, own=own)}


_CATALOG_READS = {"active": _active, "list": _list}
_STARTS = {"start_room": _start_room, "start": _start}


def _require_invitable(service, params, reader):
    """The invitation runs later as the room's owner (``native_context.run_reader``). An asker who states the
    namespace's account unproven (a typed pairing code) is not that owner, so it invites only what it may see itself."""
    from agent_runtime.devices import is_namespace_account
    from .definitions import ParticipantRef
    from .native_context import owner_reader

    # MUTATION: drop this and test_paired_account_reads' typed code brings a shared agent into its room.
    if (not reader.own and is_namespace_account(reader.scope)
            and service.runs.get(params["run_id"], params["workspace_id"])["table_id"] is None):
        service.context.room_resolver(owner_reader(reader.scope, False))(
            ParticipantRef.parse(params["participant"]), params["workspace_id"])


_CHECKS = {"invite": _require_invitable}


def execute_run(service, action, params, actor_id, *, account_access, granted, reader):
    if start := _STARTS.get(action):
        return start(service, params, actor_id, granted, reader.own)
    if action == "get":
        return service.view(params["workspace_id"], params["run_id"],
                            since_seq=params.get("since_seq", 0), limit=params.get("limit", 100),
                            command_key=params.get("idempotency_key"), client_scope=params.get("client_scope"),
                            account_access=account_access)
    if "run_id" in params:
        require_room_owner(service.runs.get(params["run_id"], params["workspace_id"]), params.get("client_scope"),
                           account_access=account_access)
    if check := _CHECKS.get(action):
        check(service, params, reader)
    if action in {"member_models", "member_model"}:
        return member_models(service, params, actor_id, select=action == "member_model", granted=granted,
                             reader=reader)
    if catalog := _CATALOG_READS.get(action):
        return catalog(service, params, account_access, reader)
    return service.command(params["workspace_id"], params["run_id"], action,
        key=params["idempotency_key"], expect_revision=params["expect_revision"],
        body=command_body(action, params), actor_id=actor_id,
        client_scope=params.get("client_scope"), account_access=account_access)
