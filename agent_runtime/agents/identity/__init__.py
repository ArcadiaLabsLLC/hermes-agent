"""The identity part of the agents feature: the agent templates, the agent instances and their aliases, which agent is working, and who asked for a change.

- ``persona_templates/``: the persona (agent template) rows and their listing.
- ``persona_assignments/``: the persona-assignment package: instance rows, identity, roster, profile writes, retire, repair, replicate, chat binding and steering.
- ``harness_query/``: the one read-only core answering roster, instance, sessions and live QA questions for the
  in-turn ``harness_query`` tool and the ``hermes harness query`` verb.
- ``personas.py``: the tools no agent may use, and the toolsets a profile declares.
- ``persona_instance_prune_rules.py``: which instances the office places live (the seeder's placement reader).
- ``persona_instance_changes.py``: who hears that an agent's working state may have moved: a listener list the stores call down into.
- ``instance_working.py``: whether each agent is working, as Hermes judges it, read for one agent by its id.
- ``persona_lifecycle.py``: the retired and disabled role vocabulary and which personas are independent agents, copies or runtime personas.
- ``persona_runtime.py``: the persona runtime that runs one chat turn for an agent and settles it.
- ``mission_chat_turn_inputs.py``: the typed turn inputs, resolved lane and prompt one chat turn moves through.
- ``progress.py``: the chat progress sink that turns a running turn's events into bounded, scrubbed progress rows.
- ``progress_payload.py``: the progress payload sanitizer: one table of field rules that admits, scrubs or refuses each payload field.
- ``instance_catalog.py``: the client-neutral projection of the persona-instance directory.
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
- ``target_replies.py``: answers an exact target request, one proven list row for each target.
- ``install_fallback.py``: an agent whose profile names no fallback models has the ones saved at its install.
- ``agent_store.py``: reads an agent record, laying a shipped agent's definition over it, and is its one writer.
- ``roster.py``: reads the persona roster: the persisted persona store merged over the config records, and each
  persona's skill sources.
- ``docs/``: the design notes for the persona-instance orphan prune and for retired-id reuse.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
