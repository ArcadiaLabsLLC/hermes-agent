"""Keeps every agent's chats: which session a chat is, its history and search, undo, redo and checkpoints, moving a chat, and the chats shared into a workspace.

The door of the fork feature ``chats``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``history/``: undo, redo and checkpoints: previews and applies history changes, undo and redo, and restores file
  checkpoints.
- ``workspace_shared/``: shares a chat into its workspace and recalls across the workspace's shared chats.
- ``live_log/``: a live, greppable mirror of each chat (``chat_live_log/``), and the verbs Eternia runs on a chat open
  (``chat_verbs/``).

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_agent_write_evidence": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "_backfilled_delivery_fields": "agent_runtime.chats.live_log.chat_live_log.lines",
    "_git_changes": "agent_runtime.chats.live_log.chat_verbs.turn_audit",
    "_price_usage": "agent_runtime.chats.live_log.chat_verbs.turn_audit",
    "_rejected_skills": "agent_runtime.chats.live_log.chat_verbs.queue_skill",
    "apply_operator_history": "agent_runtime.chats.history.operator_history",
    "apply_operator_redo": "agent_runtime.chats.history.operator_undo",
    "apply_operator_undo": "agent_runtime.chats.history.operator_undo",
    "audit_namespace": "agent_runtime.chats.live_log.chat_verbs.turn_audit",
    "cancel_unapplied_history": "agent_runtime.chats.history.operator_history_recovery",
    "capture_chat_live_log_root": "agent_runtime.chats.live_log.chat_live_log.files",
    "chat_live_log": "agent_runtime.chats.live_log.chat_live_log",
    "chat_live_log_path": "agent_runtime.chats.live_log.chat_live_log.files",
    "chat_live_log_stats": "agent_runtime.chats.live_log.chat_live_log.backfill",
    "ChatHome": "agent_runtime.chats.workspace_shared.workspace_chat_export",
    "checkpoint_constructor_kwargs": "agent_runtime.chats.history.checkpoint_config",
    "checkpoint_reviewed_restore": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "clarify_dismiss": "agent_runtime.chats.live_log.chat_verbs.clarify_dismiss",
    "create_persona_instance": "agent_runtime.chats.live_log.chat_verbs.instance_create",
    "delete_persona_chat": "agent_runtime.chats.live_log.chat_verbs.delete",
    "dismiss_clarify_question": "agent_runtime.chats.live_log.chat_verbs.clarify_dismiss",
    "display_history_through": "agent_runtime.chats.history.history_controls",
    "drop_chats": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "ensure_chat_live_log": "agent_runtime.chats.live_log.chat_live_log.writes",
    "export_after_turn": "agent_runtime.chats.workspace_shared.workspace_chat_export",
    "fence_history_operation": "agent_runtime.chats.history.history_recovery",
    "fold": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "fold_from_remote": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "fold_realm_workspaces": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "fold_realmless_workspaces": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "get_resume_message_watermark": "agent_runtime.chats.history.history_controls",
    "history_controls": "agent_runtime.chats.history.history_controls",
    "HistoryControlError": "agent_runtime.chats.history.history_controls",
    "LEGACY_SHARED_SOURCE": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "LEGACY_UNIQUE_UID_INDEX": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "list_operator_checkpoints": "agent_runtime.chats.history.operator_checkpoints",
    "LIVE_LOG_TEXT_LIMIT": "agent_runtime.chats.live_log.chat_live_log.lines",
    "mirrored_persona_chat_append": "agent_runtime.chats.live_log.chat_live_log.writes",
    "operator_checkpoint_status": "agent_runtime.chats.history.operator_checkpoints",
    "operator_history_origin": "agent_runtime.chats.history.operator_history",
    "operator_history_pending": "agent_runtime.chats.history.operator_history_recovery",
    "operator_history_status": "agent_runtime.chats.history.operator_history",
    "operator_redo": "agent_runtime.chats.history.operator_redo",
    "operator_redo_available": "agent_runtime.chats.history.operator_redo",
    "operator_turn_changes": "agent_runtime.chats.history.operator_turn_changes:operator_turn_changes",
    "operator_undo": "agent_runtime.chats.history.operator_undo",
    "operator_undo_status": "agent_runtime.chats.history.operator_undo",
    "pending_history_operation": "agent_runtime.chats.history.history_recovery",
    "persona_chat_history_page": "agent_runtime.chats.live_log.chat_verbs.history",
    "persona_chat_history_search": "agent_runtime.chats.live_log.chat_verbs.history",
    "persona_chat_tool_io": "agent_runtime.chats.live_log.chat_verbs.history",
    "preview_operator_checkpoint": "agent_runtime.chats.history.operator_checkpoints",
    "preview_operator_history": "agent_runtime.chats.history.operator_history",
    "preview_operator_redo": "agent_runtime.chats.history.operator_redo",
    "preview_operator_undo": "agent_runtime.chats.history.operator_turn_changes",
    "queue_skill": "agent_runtime.chats.live_log.chat_verbs.queue_skill",
    "queue_skills_next_turn": "agent_runtime.chats.live_log.chat_verbs.queue_skill",
    "read_turn_checkpoint": "agent_runtime.chats.history.turn_checkpoints",
    "REALMLESS_FOLD_TICK_S": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "realmless_shared_homes": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "recall_session_search": "agent_runtime.chats.workspace_shared.workspace_chat_recall",
    "record_chat_message": "agent_runtime.chats.live_log.chat_live_log.writes",
    "record_chat_tool": "agent_runtime.chats.live_log.chat_live_log.writes",
    "recover_operator_checkpoint": "agent_runtime.chats.history.operator_checkpoints",
    "recover_operator_undo": "agent_runtime.chats.history.operator_undo",
    "release_expired_restore_checkpoints": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "set_persona_chat_archived": "agent_runtime.chats.live_log.chat_verbs.archive",
    "rename_persona_chat": "agent_runtime.chats.live_log.chat_verbs.rename",
    "require_loadable_turn_skills": "agent_runtime.chats.live_log.chat_verbs.queue_skill",
    "reset_chat_live_log_state": "agent_runtime.chats.live_log.chat_live_log.files",
    "resolve_chat_turn": "agent_runtime.chats.live_log.chat_verbs.turn_resolve",
    "restore_operator_checkpoint": "agent_runtime.chats.history.operator_checkpoints",
    "restore_revision": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "resume_tip": "agent_runtime.chats.history.history_controls",
    "ReviewedRestoreMixin": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "route_registered_handler": "agent_runtime.chats.workspace_shared.workspace_chat_recall",
    "share": "agent_runtime.chats.workspace_shared.workspace_chat_export",
    "shared_sessions_of": "agent_runtime.chats.workspace_shared.workspace_chat_export",
    "SHARED_SOURCE": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "shared_store_reader": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "turn_audit": "agent_runtime.chats.live_log.chat_verbs.turn_audit:turn_audit",
    "turn_resolve": "agent_runtime.chats.live_log.chat_verbs.turn_resolve",
    "turn_skill_names": "agent_runtime.chats.live_log.chat_verbs.queue_skill",
    "TurnCheckpointRecorder": "agent_runtime.chats.history.turn_checkpoints",
    "UNIQUE_UID_INDEX": "agent_runtime.chats.workspace_shared.workspace_chat_fold",
    "update_meta": "agent_runtime.chats.history.history_controls",
    "workspace_chat_export": "agent_runtime.chats.workspace_shared.workspace_chat_export",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
