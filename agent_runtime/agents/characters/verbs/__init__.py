"""The character verbs: character-sheet drafts and the installed library, one verb per call.

This file is the MAP and binds nothing: outside code imports ``agent_runtime.agents``; the modules
here import one another, never the door.

Entry points: the harness CLI parser and the ``runtime.characters.*`` methods (through
``operation``) reach each ``_cmd_characters_*`` handler through the agents door;
``payload_contract`` runs the read verbs against a throwaway library (no CLI verb: ``scripts/dump_payload_contract.py``).

Modules, by layer (lowest first; a module imports only its own layer or lower):

Policy:

- ``payloads``: the shapes every ``characters`` verb emits: errors, refusals, ``next`` hints and printed rows.

Lanes:

- ``steps``: the four pipeline steps (turnaround, approve directions, rows, compose) and their one-call verbs,
  including the direction and row re-rolls.
- ``commands``: the verbs outside the pipeline steps: start, list, status, thumb, cells, base, reopen, recolour,
  add-state and sprite.
- ``auto``: the one-shot autopilot that runs the pipeline steps in order and says what it skipped and what is next.
- ``operation``: runs one ``characters`` verb in process as a typed call for the ``runtime.characters.*`` methods.
- ``payload_contract``: walks every read verb against a throwaway library and reports the key set each payload
  carries.

Stores written: the charsheet draft library (through ``agent_runtime.agents.characters.charsheet.draft``).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
