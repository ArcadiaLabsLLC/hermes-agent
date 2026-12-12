"""The identity part of the agents feature: the agent templates, the agent instances and their aliases, which agent is working, and who asked for a change.

- ``persona_templates/``: the persona (agent template) rows and their listing.
- ``persona_assignments/``: the persona-assignment package: instance rows, identity, roster, profile writes, retire, repair, replicate, chat binding and steering.
- ``harness_query/``: the one read-only core for roster, instance, sessions and live QA reads, and its serve route.
- ``personas.py``: the agent persona model and its role coercion.
- ``persona_instance_identity.py``: persona-instance identity aliases and the store reconciler, one named step per phase.
- ``persona_instance_prune_rules.py``: which instance rows are orphans or ghosts of an archived placement, and which are held.
- ``persona_instance_graph_prune.py``: the reconciler's phase 5, archiving flow graphs whose owner instance is gone.
- ``persona_instance_adoption.py``: agents that lived nowhere become ordinary agents in the Default workspace.
- ``persona_instance_changes.py``: who hears that an agent's working state may have moved: a listener list the stores call down into.
- ``instance_working.py``: whether each agent is working, as Hermes judges it, read for one agent by its id.
- ``persona_lifecycle.py``: the retired and disabled role vocabulary and which personas are independent agents, copies or runtime personas.
- ``persona_runtime.py``: the persona runtime that runs one chat turn for an agent and settles it.
- ``mission_chat_turn_inputs.py``: the typed turn inputs, resolved lane and prompt one chat turn moves through.
- ``progress.py``: the chat progress sink that turns a running turn's events into bounded, scrubbed progress rows.
- ``instance_catalog.py``: the client-neutral projection of the persona-instance directory.
- ``instance_selection.py``: verifies the installation before an explicitly selected instance opens.
- ``request_actor.py``: who asked for an agent-lifecycle write: the one actor every retire, removal and placement records.
- ``account_name.py``: the signed-in Eternia account's name, for the ``{user}`` placeholder in an agent's prompt text.
- ``seat_follow.py``: a seat's office placement and chats name the agent its instance record names.
- ``roster_reach.py``: the roster offers only agents a message can reach.
- ``docs/``: the design notes for the persona-instance orphan prune and for retired-id reuse.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
