"""The profiles part of the agents feature: a profile made an agent, its picture, and whether a copy is busy.

- ``instance_busy.py``: whether a persona instance is in flight, the typed reason that blocks a rebind or a retire.
- ``profile_avatar.py``: profile artwork assets: bounded reads and one compare-and-replace writer.
- ``profile_persona_discovery.py``: idempotent, local-only promotion of named Hermes profiles to personas.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
