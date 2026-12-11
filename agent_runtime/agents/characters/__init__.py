"""The characters part of the agents feature: an agent's drawn character, its portrait and its pet sprites.

- ``charsheet/``: the multi-directional character sheet: its spec, the draft stages, the generation pipeline and the lossless encoding shared with the pet sprites.
- ``agent_portrait.py``: exact-agent portrait assets over the existing profile artwork owner.
- ``character_assignment.py``: character assignment values on existing persona and instance records.
- ``character_assignment_service.py``: the runtime-owned character commands over the existing agent stores.
- ``charsheet_payload_contract.py``: the character payload contract, every key ``harness characters`` can emit.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
