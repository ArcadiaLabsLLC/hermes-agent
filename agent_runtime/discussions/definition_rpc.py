"""Account-bound table and preset reads, edits and commit notifications."""
from __future__ import annotations

from .definition_store import DefinitionAccess, project_record
from .native_context import owner_reader
from .run_values import DiscussionError

__layer__ = "lanes"


def workspace_access(context, workspace, reader, *, write):
    """The workspace a discussion operation sits in, by THE rule with read intent (owner ruling 2026-12-18,
    revision 24): a discussion's tables, presets, runs and member models are its owner's records, not the
    workspace's own content, so an account starts one in a workspace no account owns. *write* refuses an archived
    workspace. A write to the workspace's own content asks the rule with write intent (``agent_writable``)."""
    # MUTATION: ask ``write=write`` here and test_discussion_instance_models' account never starts a room locally.
    visible = context.authorized_workspaces(reader, workspace_id=workspace)
    if workspace not in visible:
        raise DiscussionError("workspace_not_found")
    reviewed = visible[workspace]
    if write and reviewed.archived:
        raise DiscussionError("workspace_archived", field="workspace_id")
    return reviewed


def definition_access(context, workspace, owner, granted, *, write=False):
    from agent_runtime.chats import client_scope, ConversationOwnerError

    try:
        if not client_scope(owner) or not granted():
            raise DiscussionError("scope_denied")
    except ConversationOwnerError as exc:
        raise DiscussionError("scope_denied") from exc
    reviewed = workspace_access(context, workspace, owner_reader(owner), write=write)

    def current():
        return granted() and context.workspace_current(reviewed, write=write)

    return DefinitionAccess(context.install_id, owner, workspace, write, current)


def execute_definition(service, family, action, params, granted):
    from agent_runtime.store import realm_write_lock

    store, workspace = service.definitions, params["workspace_id"]
    access = definition_access(service.context, workspace, params.get("client_scope"), granted,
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
