"""The sessions part of the chats feature: which session a chat is, its continuity and the conversations on the service.

- ``persona_chat_continuity/``: native persona-chat continuity primitives.
- ``conversations/``: independent native conversations on the authenticated Hermes service.
Which store is the chat store:

- ``chat_session_scope.py``: decides which chat ``SessionDB`` is the operator-visible one for a process, an
  instance or a request (the head ladder), and publishes the chosen head.
- ``chat_scope_model.py``: the chat scope's types: where a chat head came from, an instance's recorded head, a
  mismatch and the resolved scope.
- ``chat_head_records.py``: reads the two recorded chat heads below the explicit ones: the shared-root pointer
  file and the config declaration.
- ``chat_session_db.py``: opens the chat store for a declared read or write, prepares its writer and says
  whether one exists.
- ``chat_session_policy.py``: says whether a guard may refuse on a chat store's silence.
- ``chat_session_writer.py``: gives each request its own lease on the canonical chat writer, with no
  process-wide owner.
- ``instance_sessions.py``: finds which sessions in one chat store belong to one persona instance.
- ``session_lineage_stamp.py``: answers a cheap stamp of whether a chat's native history changed, without
  reading the history.

One chat's session:

- ``stored_chat_row.py``: reads a saved chat's own row: who holds it and the model config stored in it.
- ``persona_chat_identity.py``: names the ``source`` tag of a persona-chat row.

What happens to a chat:

- ``chat_moves.py``: the ledger of saved chats moved to another instance: records, reads and restores a chat move.
- ``chat_activity.py``: tells in-process listeners when a chat's turn starts or ends or a question is asked or
  answered, and which chats are running.

Who may read a chat:

- ``conversation_owner.py``: records and checks a chat's opaque client owner in native session metadata, and
  the current chat principal.
- ``session_store_reads.py``: reads a chat's native session store: its holder, the resume tip, a persona chat's native tip and the message ids
  a rewind archived.
- ``episode_marks.py``: reads a chat row for the owner check, flagging an owner-less chat an old Lens Episode
  opened, so the check holds it operator-only.
- ``continuation_owner.py``: reads whose a branch, reset or compressed chat is from the chat it continues, and flags a
  chat nobody stamped.
- ``chat_record.py``: finds a saved chat by its id in whichever store holds it, and says which agent and account it
  belongs to: the one reader of every kept chat verb.
- ``settled_input_text.py``: masks the secrets in a message the session owner keeps, once its turn is over.
- ``owner_events.py``: tells the event log, from inside the session owner, when a chat's turn starts and ends and when
  its question or approval opens and settles.
- ``chat_owners.py``: picks which of a set of chats an account may read, by each chat's recorded owner.

Native persistence:

- ``native_persistence.py``: projects each persona-chat message onto the model's wire shape at the upstream
  database flush.
- ``compression_metadata.py``: keeps a chat's persona ownership on the new session when native compression
  rotates it.
- ``session_extensions.py``: purges retired scratch sessions.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
