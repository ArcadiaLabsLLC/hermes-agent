"""The profiles part of the agents feature: a profile made an agent, its picture, and whether a copy is busy.

- ``instance_busy.py``: whether a persona instance is in flight, the typed reason that blocks a rebind or a retire.
- ``profile_avatar.py``: profile artwork assets: bounded reads and one compare-and-replace writer.
- ``profile_persona_discovery.py``: the named Hermes profiles no agent runs on, each as the agent it would be.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
