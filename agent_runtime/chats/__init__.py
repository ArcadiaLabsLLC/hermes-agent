"""Keeps every agent's chats: which session a chat is, where it is stored and whose it is. Reading a chat back is
``chat-history``; what the operator sees of a chat, changes in it and undoes are ``chat-views``, ``chat-verbs`` and
``chat-undo``; the chats shared into a workspace are ``shared-chats``,
a chat from before the switch is ``old-chats``' and a workspace's file checkpoints are ``workspace-checkpoints``'.

The door of the fork feature ``chats``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders and
modules:

- ``sessions/``: which session a chat is: the chat continuity primitives (``persona_chat_continuity/``), the
  native conversations (``conversations/``) and the flat modules for the chat scope and writer, chat heads,
  ownership and opening.
- ``locations``: names where the chats feature keeps its files under the store root: chat mint receipts, each
  workspace's shared chat store, its export cursors and fold offsets, and the chat lease folder.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "chat_agent": "agent_runtime.chats.sessions.chat_record",
    "chat_store_home": "agent_runtime.chats.sessions.chat_record",
    "add_chat_activity_listener": "agent_runtime.chats.sessions.chat_activity",
    "bind_chat_head_instances": "agent_runtime.chats.sessions.chat_session_scope",
    "BOUND_ACTION_DROPPED": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "BOUND_ACTION_TRUNCATED": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "bound_composed_user_content": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "BOUND_PART_RUNTIME_CONTEXT": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "BOUND_PART_SKILL_PRELOAD": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "CANONICAL_SESSION_PERSISTENCE_ATTR": "agent_runtime.chats.sessions.chat_session_policy",
    "CHAT_HEAD_MISSING": "agent_runtime.chats.sessions.chat_scope_model",
    "CHAT_HEAD_POINTER_FILENAME": "agent_runtime.chats.sessions.chat_head_records",
    "chat_principal_scope": "agent_runtime.chats.sessions.conversation_owner",
    "chat_root_session_key_scope": "agent_runtime.chats.sessions.persona_chat_continuity.lease",
    "chat_session_db": "agent_runtime.chats.sessions.chat_session_db",
    "chat_session_db_path": "agent_runtime.chats.sessions.chat_session_db",
    "chat_session_db_read_scope": "agent_runtime.chats.sessions.chat_session_db",
    "chat_session_scope": "agent_runtime.chats.sessions.chat_session_scope",
    "chat_session_store_exists": "agent_runtime.chats.sessions.chat_session_db",
    "chat_session_writer_owner": "agent_runtime.chats.sessions.chat_session_writer",
    "FROM_OWNER": "agent_runtime.chats.sessions.owner_events",
    "owner_prompt_opened": "agent_runtime.chats.sessions.owner_events",
    "owner_prompt_settled": "agent_runtime.chats.sessions.owner_events",
    "mask_settled_inputs": "agent_runtime.chats.sessions.settled_input_text",
    "owner_turn_ended": "agent_runtime.chats.sessions.owner_events",
    "owner_turn_refused": "agent_runtime.chats.sessions.owner_events",
    "owner_turn_started": "agent_runtime.chats.sessions.owner_events",
    "ChatActivity": "agent_runtime.chats.sessions.chat_activity",
    "ChatHeadSource": "agent_runtime.chats.sessions.chat_scope_model",
    "ChatPrincipal": "agent_runtime.chats.sessions.conversation_owner",
    "ChatSessionScope": "agent_runtime.chats.sessions.chat_scope_model",
    "ChatSessionWriterLease": "agent_runtime.chats.sessions.chat_session_writer",
    "checked_client_scope": "agent_runtime.chats.sessions.conversation_owner",
    "child_model_config": "agent_runtime.chats.sessions.compression_metadata",
    "client_scope": "agent_runtime.chats.sessions.conversation_owner",
    "CONTENT_BOUND_PARTS": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "ContentBoundNote": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "ConversationError": "agent_runtime.chats.sessions.conversations.model",
    "ConversationOwnerError": "agent_runtime.chats.sessions.conversation_owner",
    "ConversationRefusal": "agent_runtime.chats.sessions.conversations.model",
    "current_chat_principal": "agent_runtime.chats.sessions.conversation_owner",
    "current_chat_session_writer_owner": "agent_runtime.chats.sessions.chat_session_writer",
    "declared_chat_head_home": "agent_runtime.chats.sessions.chat_head_records",
    "DECLARED_HEAD_HOME_KEY": "agent_runtime.chats.sessions.chat_head_records",
    "DERIVED_COLUMNS": "agent_runtime.chats.sessions.session_lineage_stamp",
    "FILE_MEDIA_TYPES": "agent_runtime.chats.sessions.conversations.prompt",
    "files_capability": "agent_runtime.chats.sessions.conversations.prompt",
    "instance_session_clause": "agent_runtime.chats.sessions.instance_sessions",
    "InstanceChatHeadStatus": "agent_runtime.chats.sessions.chat_scope_model",
    "is_canonical_session_persistence": "agent_runtime.chats.sessions.chat_session_policy",
    "MAX_FILE_BYTES": "agent_runtime.chats.sessions.conversations.prompt",
    "MAX_FILE_COUNT": "agent_runtime.chats.sessions.conversations.prompt",
    "MAX_FILES_TOTAL_BYTES": "agent_runtime.chats.sessions.conversations.prompt",
    "native_lineage_summary": "agent_runtime.chats.sessions.persona_chat_continuity.wire",
    "NATIVE_METADATA_REDACTORS": "agent_runtime.chats.sessions.persona_chat_continuity.content",
    "native_persistence": "agent_runtime.chats.sessions.native_persistence",
    "native_wire_row": "agent_runtime.chats.sessions.persona_chat_continuity.wire",
    "chat_in": "agent_runtime.chats.sessions.chat_record",
    "open_chat": "agent_runtime.chats.sessions.chat_record",
    "open_chat_stores": "agent_runtime.chats.sessions.chat_record",
    "ChatNotFound": "agent_runtime.chats.sessions.chat_record",
    "open_chat_session_db": "agent_runtime.chats.sessions.chat_session_db",
    "owner_admits": "agent_runtime.chats.sessions.conversation_owner",
    "chat_is_held": "agent_runtime.chats.sessions.continuation_owner",
    "owner_row": "agent_runtime.chats.sessions.episode_marks",
    "PAYLOAD_COLUMNS": "agent_runtime.chats.sessions.session_lineage_stamp",
    "persona_chat_continuity": "agent_runtime.chats.sessions.persona_chat_continuity",
    "persona_chat_identity": "agent_runtime.chats.sessions.persona_chat_identity",
    "PERSONA_CHAT_LEASES_DIRNAME": "agent_runtime.chats.locations",
    "persona_chat_native_tip": "agent_runtime.chats.sessions.session_store_reads",
    "chat_at_rest": "agent_runtime.chats.sessions.persona_chat_continuity.lease",
    "persona_chat_root_lease": "agent_runtime.chats.sessions.persona_chat_continuity.lease",
    "persona_chat_session_owner": "agent_runtime.chats.sessions.stored_chat_row",
    "PERSONA_CHAT_SESSION_SOURCE": "agent_runtime.chats.sessions.persona_chat_identity",
    "PersonaChatBusyError": "agent_runtime.chats.sessions.persona_chat_continuity.lease",
    "project_native_message": "agent_runtime.chats.sessions.native_persistence",
    "project_native_sidecar": "agent_runtime.chats.sessions.native_persistence",
    "publish_chat_head_home": "agent_runtime.chats.sessions.chat_session_scope",
    "readable_chat_ids": "agent_runtime.chats.sessions.chat_owners",
    "record_wire_boundary_drift": "agent_runtime.chats.sessions.persona_chat_continuity.wire",
    "recorded_chat_head_home": "agent_runtime.chats.sessions.chat_head_records",
    "root_of_home": "agent_runtime.chats.sessions.chat_head_records",
    "recorded_instance_chat_head": "agent_runtime.chats.sessions.chat_session_scope",
    "account_reads_chat": "agent_runtime.chats.sessions.chat_record",
    "agent_chat_sql": "agent_runtime.chats.sessions.chat_record",
    "chat_holder": "agent_runtime.chats.sessions.chat_record",
    "redacted_chat_text": "agent_runtime.chats.sessions.persona_chat_continuity.bounds",
    "request_client_scope": "agent_runtime.chats.sessions.conversation_owner",
    "require_peer_owner": "agent_runtime.chats.sessions.conversation_owner",
    "require_session_owner": "agent_runtime.chats.sessions.conversation_owner",
    "reserve_chat_read_revision": "agent_runtime.chats.sessions.chat_activity",
    "resolve_chat_session_scope": "agent_runtime.chats.sessions.chat_session_scope",
    "resolve_instance_chat_scope": "agent_runtime.chats.sessions.chat_session_scope",
    "resolve_process_chat_scope": "agent_runtime.chats.sessions.chat_session_scope",
    "resume_tip": "agent_runtime.chats.sessions.session_store_reads",
    "RETIRED_SCRATCH_SOURCE": "agent_runtime.chats.sessions.session_extensions",
    "session_client_scope": "agent_runtime.chats.sessions.conversation_owner",
    "SessionDbAccess": "agent_runtime.chats.sessions.chat_session_db",
    "tell_chat_activity": "agent_runtime.chats.sessions.chat_activity",
    "told_when_it_ends": "agent_runtime.chats.sessions.owner_events",
    "TRIGGER_NAMES": "agent_runtime.chats.sessions.session_lineage_stamp",
    "recorded_chat_holder": "agent_runtime.chats.sessions.chat_record",
    "recorded_client_scope": "agent_runtime.chats.sessions.conversation_owner",
    "row_metadata": "agent_runtime.chats.sessions.chat_record",
    "SETTLED_MARK": "agent_runtime.chats.sessions.chat_record",
    "UNSTAMPED": "agent_runtime.chats.sessions.conversation_owner",
    "WIRE_BOUNDARY": "agent_runtime.chats.sessions.persona_chat_continuity.wire",
    "WireBoundaryRow": "agent_runtime.chats.sessions.persona_chat_continuity.wire",
    "with_chat_session_writer_owner": "agent_runtime.chats.sessions.chat_session_writer",
    "workspace_chat_export_path": "agent_runtime.chats.locations",
    "workspace_chat_exports_dir": "agent_runtime.chats.locations",
    "workspace_chat_fold_path": "agent_runtime.chats.locations",
    "workspace_chat_store_home": "agent_runtime.chats.locations",
    "workspace_chat_store_path": "agent_runtime.chats.locations",
    "store_holder": "agent_runtime.chats.sessions.session_store_reads",
    "open_chat_writer": "agent_runtime.chats.sessions.chat_record",
    "stored_model_config": "agent_runtime.chats.sessions.stored_chat_row",
    "ChatRecord": "agent_runtime.chats.sessions.chat_record",
    "mark_lens_episodes": "agent_runtime.chats.sessions.episode_marks",
    "nobodys_id": "agent_runtime.chats.sessions.continuation_owner",
    "require_episode_owner": "agent_runtime.chats.sessions.conversation_owner",
    "acquired_writer": "agent_runtime.chats.sessions.chat_session_writer",
    "chat_session_held_by": "agent_runtime.chats.sessions.chat_moves",
    "chat_session_is_held_elsewhere": "agent_runtime.chats.sessions.chat_moves",
    "instance_session_ids": "agent_runtime.chats.sessions.instance_sessions",
    "InstanceChatHead": "agent_runtime.chats.sessions.chat_scope_model",
    "record_chat_move": "agent_runtime.chats.sessions.chat_moves",
    "restore_chat_move": "agent_runtime.chats.sessions.chat_moves",
    "same_path": "agent_runtime.chats.sessions.chat_scope_model",
    "stored_session_row": "agent_runtime.chats.sessions.stored_chat_row",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
