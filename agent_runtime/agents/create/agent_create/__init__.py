"""How an agent's creation is asked for and refused; the feature ``agent-lifecycle`` makes the agent.

Modules, lowest layer first:

- ``outcome``: the refusal codes, phase names, reasons, exceptions and the outcome a create answers with.
- ``roster``: the persona roster a create may draw from and the not-found refusal.
- ``display_name``: names a new seat when the client sends none, numbered across its agent's placed instances.
- ``placement_id``: mints a seat's placement id when the client sends none and fences a client-sent one.
- ``request``: ``AgentCreateRequest`` and the one validation walk.
- ``phases``: the placement payload, the slot policy and the reply read back from the actor.
- ``seat``: the one write that stands an agent's instance on its workspace's office level.
- ``finish``: the desk and the answer.
"""

__layer__ = "lanes"
