"""The characters part of the agents feature: an agent's drawn character, its portrait and its pet sprites.

- ``charsheet/``: the multi-directional character sheet: its spec, the draft stages, the generation pipeline and the lossless encoding shared with the pet sprites.
- ``verbs/``: the character verbs (start, list, status, thumb, sprite, the pipeline steps, the autopilot, the
  payload contract) and the operation table the ``runtime.characters.*`` methods run.
- ``pets.py``: the pet verbs: gallery, install, sprite and thumb for installed pets, and their operation result.
- ``agent_portrait.py``: exact-agent portrait assets over the existing profile artwork owner.
- ``character_assignment.py``: character assignment values on existing persona and instance records.
- ``character_assignment_service.py``: the runtime-owned character commands over the existing agent stores.
- ``pet_thumbnail.py``: a pet's idle-frame portrait, bytes inline, for a remote reader.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
