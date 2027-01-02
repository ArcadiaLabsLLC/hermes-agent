"""Turn-attributed changes and an exact, read-only combined undo preview."""
from __future__ import annotations

import json
from agent_runtime.upstream_doors import conversation_messages
from agent_runtime.chats import owner_row
from persistence.conversation.messages import ConversationRequest

from agent_runtime.chat_undo.operator_checkpoints import _checkpoint_session
from agent_runtime.chat_undo.operator_history import stored_turn_id, _plan, _digest, require_history_idle
from agent_runtime.chat_history import OperatorConversationRefused, operator_session_read
from agent_runtime.workspace_checkpoints import checkpoint_for_tree, read_turn_checkpoint
from agent_runtime.chats import require_session_owner
from agent_runtime.upstream_doors import session_record_row

__layer__ = "lanes"

_MISSING_BASELINE = "checkpoint_baseline_missing"


def _branched_from(db, session_id):
    """The chats this one was branched from, newest first: their retained journals hold the changes it began with."""
    seen, sources = {session_id}, []
    current = session_id
    # Explicit branch provenance only, never compression ancestry.
    while True:
        row = session_record_row(db, current) or {}
        config = row.get("model_config") or {}
        config = json.loads(config) if isinstance(config, str) else config
        source = config.get("history_source_session")
        if not source or source in seen or len(seen) > 100:
            break
        seen.add(source)
        sources.append(source)
        current = source
    return sources


def _sources(session, params):
    sources = [params["session_id"], *_branched_from(session.db, params["session_id"])]
    for source in sources:
        require_session_owner(owner_row(session.db, source), params.get("client_scope"))
    return sources


def _turn_record(sources, turn):
    if turn:
        for source in sources:
            record = read_turn_checkpoint(source, turn)
            if record is not None:
                return record
    return None


def _folder_of(record, workdir):
    """Where the turn's files are: the chat's folder now, else the one folder the turn worked in. A branch works in a
    folder of its own, and the replies it began with changed files in the folder of the chat it came from."""
    kept = (record or {}).get("workspaces", {})
    # MUTATION: answer ``workdir`` and test_branch_here_includes_selected_reply_and_links_origin finds none.
    return workdir if workdir in kept or len(kept) != 1 else next(iter(kept))


def operator_turn_changes(params):
    """The files a turn changed, off its own record, however the turn ended; none for a turn that kept no record."""
    turn = params.get("client_message_id")
    if not isinstance(turn, str) or not turn:
        raise OperatorConversationRefused("invalid_history_target")
    with operator_session_read(params) as (_, session):
        # MUTATION: ask ``displayed_reply_boundary`` first and test_a_stopped_reply_shows_its_files is refused.
        stored = stored_turn_id(session.db, turn)
        sources = _sources(session, params)
    try:
        with _checkpoint_session(params) as (identity, manager, workdir, _):
            record = _turn_record(sources, stored)
            folder = _folder_of(record, workdir)
            workspace = (record or {}).get("workspaces", {}).get(folder)
            tree = workspace["before_tree"] if workspace else None
            # Files are put back in the chat's own folder alone.
            checkpoint = checkpoint_for_tree(manager, workdir, tree) if tree and folder == workdir else None
            return {**identity, "client_message_id": turn, "workspace_path": folder,
                    "files": list(workspace["files"].values()) if workspace else [],
                    "checkpoint": checkpoint, "tracked": tree is not None,
                    **({"unavailable_reason": _MISSING_BASELINE} if workspace and tree is None else {}),
                    "other_workspaces": bool(record and set(record["workspaces"]) - {folder})}
    except OperatorConversationRefused as exc:
        if exc.reason not in {"workspace_unavailable", "checkpoint_backend_unsupported"}:
            raise
        from agent_runtime.chat_history import inspection_identity
        return {**inspection_identity(params, params.get("client_scope")), "client_message_id": turn,
                "workspace_path": "", "files": [], "checkpoint": None, "tracked": False,
                "other_workspaces": False, "unavailable_reason": exc.reason}



def _collect_attribution(sources, turns, workdir):
    baseline, attributed, reason = None, {}, None
    for turn in turns:
        record = _turn_record(sources, turn)
        if record and set(record["workspaces"]) - {workdir}:
            reason = "multiple_workspaces"
        workspace = (record or {}).get("workspaces", {}).get(workdir)
        if workspace:
            if workspace["before_tree"] is None:
                return None, {}, _MISSING_BASELINE
            baseline = baseline or workspace["before_tree"]
            attributed.update(workspace["files"])
    return baseline, attributed, reason


def _preview_attributed_restore(manager, workdir, sources, turns):
    baseline, attributed, reason = _collect_attribution(sources, turns, workdir)
    plan = {"workspace_path": workdir, "files": [], "restore": None, "files_reason": reason}
    if reason:
        return plan
    if not baseline:
        plan["files_reason"] = "no_tracked_changes" if not attributed else None
        return plan
    checkpoint = checkpoint_for_tree(manager, workdir, baseline)
    if checkpoint is None:
        return {**plan, "files_reason": "checkpoint_expired"}
    restore = manager.preview_restore(workdir, checkpoint)
    if not restore.get("success"):
        return {**plan, "files_reason": restore["reason"]}
    # Unattributed changes remain untouched, including another chat's writes.
    files = [row for row in restore["files"] if row["path"] in attributed]
    for row in files:
        if row["current_sha256"] != attributed[row["path"]]["sha256"]:
            row.update(eligible=False, reason="changed_after_turn")
    # Do not disclose the whole-workspace diff when only attributed paths apply.
    restore = {**restore, "workspace_path": workdir, "files": files, "diff": "", "diff_truncated": False}
    return {**plan, "restore": restore, "files": files}


def preview_operator_undo(params):
    from agent.context_compressor import user_originated_turn_view
    from agent_runtime.chat_history import logical_persona_chat_client_message_id

    with operator_session_read(params) as (_, session):
        require_history_idle(params)
        history = _plan({**params, "action": "rewind"}, session, None)  # only a branch asks whose chat it is
        rows = conversation_messages(session.db, history["tip"], ConversationRequest(include_row_ids=True))
        turns = [logical_persona_chat_client_message_id(row.get("message_id")) for row in rows
                 if row["_row_id"] >= history["row_id"] and user_originated_turn_view(row) is not None]
        sources = _sources(session, params)
    file_plan = {"workspace_path": None, "files": [], "restore": None, "files_reason": None}
    try:
        with _checkpoint_session(params) as (_, manager, workdir, _):
            file_plan["workspace_path"] = workdir
            file_plan = _preview_attributed_restore(manager, workdir, sources, turns)
    except OperatorConversationRefused as exc:
        file_plan["files_reason"] = exc.reason
    body = {"history": history, **file_plan}
    return {**history, **body, "client_message_id": params["client_message_id"], "preview_token": _digest(body)}
