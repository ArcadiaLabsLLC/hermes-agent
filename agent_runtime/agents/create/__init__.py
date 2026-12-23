"""The create part of the agents feature: making, copying and retiring agents, and the agents that ship with Eternia.

- ``agent_create/``: how an agent's creation is asked for and refused.
- ``bundled_agents/``: agents that ship with Eternia: read from the build, referenced by each install.
- ``persona_seed_defaults.py``: the ``config.yaml`` keys hermes seeds into every persona's bound profile.
- ``seed_souls/``: the generic SOUL files the shipped agents are seeded from.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
