"""Account-bound table and preset reads, edits and commit notifications."""
from __future__ import annotations

from .definition_store import DefinitionAccess, project_record
from .native_context import owner_reader
from .run_values import DiscussionError

__layer__ = "lanes"


def workspace_access(context, workspace, reader, *, write):
    """The workspace a discussion operation sits in, by THE rule: *write* (placing a table, preset or member
    default, starting or commanding a run) asks it with run intent, else read intent. A discussion's records are its
    owner's, not the workspace's own content, so an account starts one in a workspace no account owns (revision
    24); in a server realm it needs the member's ``publish`` (revision 25, owner: "in a shared realm read only means
    read only"), and an archived workspace refuses it. A write to the workspace's own content asks the rule with
    write intent (``agent_writable``)."""
    from agent_runtime.workspace_access import Intent

    # MUTATION: ask ``Intent.WRITE`` here and test_discussion_instance_models' account never starts a room locally.
    # MUTATION: ask ``Intent.READ`` here and test_discussion_realm_runs' pull-only member starts a room.
    visible = context.authorized_workspaces(reader, intent=Intent.RUN if write else Intent.READ,
                                            workspace_id=workspace)
    if workspace not in visible:
        raise DiscussionError("workspace_not_found")
    reviewed = visible[workspace]
    if write and reviewed.archived:
        raise DiscussionError("workspace_archived", field="workspace_id")
    return reviewed


def definition_access(context, workspace, owner, granted, *, own=False, write=False):
    from agent_runtime.chats import client_scope, ConversationOwnerError

    try:
        if not client_scope(owner) or not granted():
            raise DiscussionError("scope_denied")
    except ConversationOwnerError as exc:
        raise DiscussionError("scope_denied") from exc
    reviewed = workspace_access(context, workspace, owner_reader(owner, own), write=write)

    def current():
        return granted() and context.workspace_current(reviewed, write=write)

    return DefinitionAccess(context.install_id, owner, workspace, write, current)


def execute_definition(service, family, action, params, granted, *, own=False):
    from agent_runtime.store import realm_write_lock

    store, workspace = service.definitions, params["workspace_id"]
    access = definition_access(service.context, workspace, params.get("client_scope"), granted, own=own,
                               write=action not in {"get", "list"})
    if action == "list":
        page = store.list(access, family, workspace, limit=params.get("limit", 50), after=params.get("after"))
        return {"records": [project_record(r) for r in page.records], "next_cursor": page.next_cursor,
                "definition_seq": page.definition_seq}
    if action == "get":
        return {"record": project_record(store.get(access, family, workspace, params[family + "_id"]))}
    with service._lock, service.context.scope(), realm_write_lock():
        if not service.accepting:
            raise DiscussionError("runtime_stopping")
        result, notice = store.edit(access, family, action, params)
    if notice is not None:
        service.announce_definitions()
    return result
