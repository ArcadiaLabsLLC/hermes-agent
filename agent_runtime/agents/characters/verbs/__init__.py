"""The character verbs: character-sheet drafts and the installed library, one verb per call.

This file is the MAP and binds nothing: outside code imports ``agent_runtime.agents``; the modules
here import one another, never the door.

Entry points: the harness CLI parser and the ``runtime.characters.*`` methods (through
``operation``) reach each ``_cmd_characters_*`` handler through the agents door;
``payload_contract`` runs the read verbs against a throwaway library.

Modules, by layer (lowest first; a module imports only its own layer or lower):

* policy — ``payloads`` (the payload, refusal and ``next``-hint shapes every verb
  emits).
* lanes — ``steps`` (the four pipeline steps and their one-call verbs),
  ``commands`` (start, list, status, thumb, sprite, base, reopen, add-state,
  home backfill/migrate, payload-contract), ``auto`` (the one-shot autopilot that
  drives the steps), ``operation`` (one verb run in process for the RPC methods),
  ``payload_contract`` (the key set every read payload carries).

Stores written: the charsheet draft library (through ``agent_runtime.agents.characters.charsheet.draft``).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
