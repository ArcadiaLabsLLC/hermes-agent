"""The create part of the agents feature: making, copying and retiring agents, and the agents that ship with Eternia.

- ``agent_create/``: how an agent's creation is asked for and refused.
- ``bundled_agents/``: agents that ship with Eternia: read from the build, referenced by each install.
- ``agent_create_reservations.py``: one receipt per retry key, so one press never makes two agents.
- ``agent_profile_create.py``: an agent's own profile home is made by upstream's one profile creator.
- ``agent_duplicate.py``: duplicate an agent under a new name, in one step, memory included.
- ``agent_delete_plan.py``: whether an agent copy may be deleted and what goes with it, asked by the offer and by the delete.
- ``persona_seed_defaults.py``: the ``config.yaml`` keys hermes seeds into every persona's bound profile.
- ``seed_souls/``: the generic SOUL files the shipped agents are seeded from.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
