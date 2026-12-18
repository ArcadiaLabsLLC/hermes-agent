"""The sessions part of the chats feature: which session a chat is, its history, continuity and the conversations on the service.

- ``persona_chat_history/``: the roster of a persona's chats, one chat's transcript, the trace tail.
- ``persona_chat_continuity/``: native persona-chat continuity primitives.
- ``conversations/``: independent native conversations on the authenticated Hermes service.
- ``chat_session_scope.py``, ``chat_scope_model.py``, ``chat_head_records.py``, ``chat_session_db.py``, ``chat_session_policy.py``, ``chat_session_writer.py``, ``chat_heads.py``, ``instance_sessions.py``, ``session_lineage_stamp.py``: which chat ``SessionDB`` is the operator-visible one (the ladder, its types, the recorded heads, opening the store, the read policy), who may write it, each conversation's and profile's chat head, which sessions belong to one instance, and the cheap history-changed stamp.
- ``chat_list_moves.py``: a listed chat's move (created, archived, renamed, titled) written once on the event log.
- ``chat_model_override.py``: validate and shape the requested chat model override.
- ``chat_standing_rule.py``: a chat's standing rule: its compare-and-set writer, its read, and its bind onto each turn's agent.
- ``persona_chat_session.py``, ``persona_chat_identity.py``, ``persona_chat_durability.py``, ``persona_chat_mints.py``, ``persona_chat_move.py``, ``persona_open_chat.py``, ``home_next_chat.py``, ``auxiliary_chat.py``: a persona chat's session row, identity, durable root, mints, rebind to another instance, the open on the method lane, Home's ready next chat and trusted auxiliary conversations.
- ``conversation_owner.py``, ``conversation_access.py``, ``instance_history.py``: opaque client ownership, scoped console access and account-scoped history pages.
- ``native_persistence.py``, ``compression_metadata.py``, ``session_extensions.py``, ``transcript_order.py``, ``session_model_catalog.py``: the persona-chat wire projection at the database flush, ownership across compression rotations, native lineage deletion, the one transcript order and the provider-owned model choices.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
