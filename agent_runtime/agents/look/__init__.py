"""The look part of the agents feature: which character and portrait an agent wears.

- ``agent_portrait.py``: exact-agent portrait assets over the existing profile artwork owner.
- ``character_assignment.py``: which character an agent instance shows: its own choice, else its agent's.
- ``character_assignment_service.py``: the runtime-owned character commands over the existing agent stores.

What a choice is and when a record takes one is ``agents.character_choice``'s, below the stores that ask it.
Outside code imports ``agent_runtime.agents``, never this folder. The character sheets and pets themselves are the
feature ``characters``.
"""

__layer__ = "models"
