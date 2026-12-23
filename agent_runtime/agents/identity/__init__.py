"""The identity part of the agents feature: the agent templates, the agent instances and their aliases, which agent is working, and who asked for a change.

- ``persona_assignments/``: the persona-assignment package: instance rows, identity, roster, profile writes, retire, repair, replicate, chat binding and steering.
- ``persona_instance_prune_rules.py``: which instances the office places live (the seeder's placement reader).
- ``persona_instance_changes.py``: who hears that an agent's working state may have moved: a listener list the stores call down into.
- ``persona_lifecycle.py``: the retired and disabled role vocabulary and which personas are independent agents, copies or runtime personas.
- ``profile_owners.py``: which agents a profile's home belongs to, and who still names a chat of it.
- ``instance_selection.py``: verifies the installation before an explicitly selected instance opens.
- ``request_actor.py``: who asked for an agent-lifecycle write: the one actor every retire, removal and placement records.
- ``actor_words.py``: how a record names the actor of a write, and the sentence a removal's record carries.
- ``account_name.py``: the signed-in Eternia account's name, for the ``{user}`` placeholder in an agent's prompt text.
- ``seat_follow.py``: a seat's office placement and chats name the agent its instance record names.
- ``roster_reach.py``: the roster offers only agents a message can reach.
- ``edit_contracts.py``: the edit vocabulary: the allowlist of reviewable edit kinds, their shapes and the fingerprint
  that binds a review to one intent.
- ``edit_preimage.py``: the check, inside a store's write lock, that a record still is what a reviewed edit was checked
  against.
- ``edits/``: the reviewed agent edits: the admission check, the one apply boundary, signed
  reviews and receipts, and the settings, instructions and copy writes.
- ``actions.py``: which actions (open, edit, copy, delete and so on) each agent offers a caller, and the fresh check
  that authorizes one at the write.
- ``impact.py``: which realms and shared profiles reference an agent, the evidence an agent action's offer and
  refusal read.
- ``targets.py``: resolves typed agent targets on one install to exactly one reachable record, refusing a sibling or
  a borrowed chat.
- ``install_fallback.py``: an agent whose profile names no fallback models has the ones saved at its install.
- ``agent_records.py``: reads the agent records, laying a shipped agent's definition over each, and says whose own
  profile a home is.
- ``agent_store.py``: an agent record's one writer, and the sweep that saves every shipped agent an older build wrote.
- ``shipped_update.py``: an update resets a local edit made under an older build, on the record's profile and seats, as
  the record is next saved.
- ``mission_chat_persona.py``: which persona a mission-chat target names, for the peer roster and the chat target alike.
- ``roster.py``: reads the persona roster: the persisted persona store merged over the config records, and each
  persona's skill sources.
- ``docs/``: the design notes for the persona-instance orphan prune and for retired-id reuse.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
