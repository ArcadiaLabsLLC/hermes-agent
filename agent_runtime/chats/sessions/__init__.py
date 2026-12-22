"""The sessions part of the chats feature: which session a chat is, its history, continuity and the conversations on the service.

- ``persona_chat_history/``: the roster of a persona's chats, one chat's transcript, the trace tail.
- ``persona_chat_continuity/``: native persona-chat continuity primitives.
- ``conversations/``: independent native conversations on the authenticated Hermes service.
Which store is the chat store:

- ``chat_session_scope.py``: decides which chat ``SessionDB`` is the operator-visible one for a process, an
  instance or a request (the head ladder), and publishes the chosen head.
- ``chat_scope_model.py``: the chat scope's types: where a chat head came from, an instance's recorded head, a
  mismatch and the resolved scope.
- ``chat_head_records.py``: reads the two recorded chat heads below the explicit ones: the shared-root pointer
  file and the config declaration.
- ``chat_heads.py``: resolves each conversation's and each profile's chat head, binds a head on first use and
  lists the heads to read.
- ``chat_session_db.py``: opens the chat store for a declared read or write, prepares its writer and says
  whether one exists.
- ``chat_session_policy.py``: says whether a guard may refuse on a chat store's silence.
- ``chat_session_writer.py``: gives each request its own lease on the canonical chat writer, with no
  process-wide owner.
- ``instance_sessions.py``: finds which sessions in one chat store belong to one persona instance.
- ``session_lineage_stamp.py``: answers a cheap stamp of whether a chat's native history changed, without
  reading the history.

One chat's session and settings:

- ``persona_chat_session.py``: reads a persona chat's session row: its owner, model override, the effective
  model and reasoning for the next turn.
- ``persona_chat_identity.py``: hashes a resident persona chat's identity fields (permissions, runtime) into
  revisions that tell when its actor must be rebuilt, and names the ``source`` tag of a persona-chat row.
- ``persona_chat_durability.py``: makes sure a chat root's SessionDB row and ownership exist before its pointer
  is bound, and heals a minted stub prompt.
- ``persona_chat_mints.py``: keeps the chat-root mint receipt: reserves a mint under its cross-process lock,
  validates its key and marks it bound.
- ``persona_chat_root_mint.py``: mints a chat root once, idempotently, through recorded phases, and records its
  dispatch lineage.
- ``chat_model_override.py``: validates a requested chat model and builds its session override.
- ``chat_standing_rule.py``: stores a chat's standing rule (owner-written guidance), reads it and binds it onto
  each turn's model requests.
- ``session_model_catalog.py``: lists the provider-owned model choices, and their usage, for native
  conversation clients.

Opening, moving and listing chats:

- ``persona_open_chat.py``: the ``runtime.persona.instance.open_chat`` method: reads its params and runs the
  open-chat sequence (``open_chat.py``).
- ``open_chat.py``: the open-chat sequence every door runs (``OpenChatAsk`` in, ``VerbAnswer`` out), picking or
  minting its session and answering its first page.
- ``chat_bind.py``: binds an instance to a durable chat (``bind_chat``), opens a titled operator chat, adds a placed
  instance with its chat and persists the chat root they bind.
- ``staff.py``: staffs a workspace with N instances of an agent, reusing idle seated instances before placing new
  ones.
- ``queue_skill.py``: checks the skills asked for and queues them to load on the chat's next turn only.
- ``session_controls.py``: decides a conversation's approval and speed policy (pending approvals, expiry, speed
  options) and routes approvals to off-desktop notifiers.
- ``session_control_store.py``: stores a conversation's settings apart from the native session metadata.
- ``current_chat.py``: makes the chat a person opens or writes in its agent's current one, moving it onto that copy of
  the agent first when another one, or the agent's bare name, has it.
- ``persona_chat_move.py``: moves a saved chat to another instance of its agent, the one rebind owner.
- ``home_next_chat.py``: keeps Home's one ready next chat warm so a first message starts at once, and promotes
  it on send.
- ``auxiliary_chat.py``: runs trusted auxiliary conversations through the native admission without touching
  the default chat pointer.
- ``chat_list_moves.py``: announces a listed chat's move (created, archived, renamed, deleted) once on the event
  log, from whichever process made it.
- ``chat_activity.py``: tells in-process listeners when a chat's turn starts or ends or a question is asked or
  answered, and which chats are running.
- ``mission_goals.py``: reads the root goals from the same chat heads as saved chats and checks a requested
  goal is visible.

Who may read a chat:

- ``conversation_owner.py``: records and checks a chat's opaque client owner in native session metadata, and
  the current chat principal.
- ``operator_session_access.py``: resolves which operator chat a console call addresses and opens the checked read
  and owner-checked write handles on it, refusing with ``OperatorConversationRefused``.
- ``suggestion_context.py``: clips an operator chat's recent curated messages into the bounded context a
  next-message draft reads.
- ``session_store_reads.py``: reads a chat's native session store: its holder, the resume tip, a persona chat's native tip and the message ids
  a rewind archived.
- ``conversation_access.py``: checks a console caller may read a peer chat through the native transcript
  reader.
- ``episode_marks.py``: reads a chat row for the owner check, flagging an owner-less chat an old Lens Episode
  opened, so the check holds it operator-only.
- ``compaction_marks.py``: says in each row a compression rewrote what a person is shown of it.
- ``authority_chat_owner.py``: stamps a chat made on the session authority with its agent and account, and answers which
  of a profile's chats an account may read.
- ``acting_account.py``: holds a connection of this computer's Eternia to the chats of the account it says it acts for.
- ``continuation_owner.py``: reads whose a branch, reset or compressed chat is from the chat it continues, and flags a
  chat nobody stamped.
- ``old_chat_parts.py``: adopts an old chat the old engine compressed whole, under its first part's id.
- ``legacy_adoption.py``: moves an agent's older chat from the chat head's store into its own profile's.
- ``waited_messages.py``: the messages the old engine's queue still held when the install's chats moved to the session
  owner, answered to their person until shown.
- ``switch_backup.py``: the backup of the namespace's chats made once before the first of those moves.
- ``chat_record.py``: finds a saved chat by its id in whichever store holds it, and says which agent and account it
  belongs to: the one reader of every kept chat verb.
- ``owner_chat_moves.py``: tells a chat renamed, archived or deleted on the session owner, as the serve's verbs do.
- ``settled_input_text.py``: masks the secrets in a message the session owner keeps, once its turn is over.
- ``owner_events.py``: tells the event log, from inside the session owner, when a chat's turn starts and ends and when
  its question or approval opens and settles.
- ``agent_recall.py``: says which saved chats an agent's own tools may read in the turn it runs.
- ``agent_chat_list.py``: lists an agent's chats for the agent tools and a paired install's roster.
- ``chat_owners.py``: picks which of a set of chats an account may read, by each chat's recorded owner.
- ``instance_history.py``: answers account-scoped pages of an instance's past conversations from native
  history.

Native persistence:

- ``native_persistence.py``: projects each persona-chat message onto the model's wire shape at the upstream
  database flush.
- ``compression_metadata.py``: keeps a chat's persona ownership on the new session when native compression
  rotates it.
- ``session_extensions.py``: deletes a chat's whole native compression lineage and purges retired scratch
  sessions.
- ``transcript_order.py``: orders a transcript's rows, the one ordering rule every reader uses.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
