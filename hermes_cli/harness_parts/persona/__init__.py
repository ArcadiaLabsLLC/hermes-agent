"""The persona and mission-chat command family of the harness CLI, one verb family per module.

Lane H3 (``docs/agent-runtime-harness/archive/god-file-layout-sheets/persona_commands.md``)
split the 8,201-line ``harness_parts/persona_commands.py`` into this package. This
file is the MAP and binds nothing: import the module that owns a name, and patch a
name in the module that LOOKS IT UP (W0-G4's rule, one module per lookup).

Entry points: the parser (``harness_parts.parser.persona``) wires each ``_cmd_*`` handler
from its module; ``agent_runtime`` callers (dispatch delivery, discussions, the
peer directory, open-chat, the agent-chat tool, actor prewarm) import the one
module they need.

Modules, by layer (lowest first; a module imports only its own layer or lower):

Stores (outside this package): ``agent_runtime.chats.sessions.persona_chat_session`` (session rows, chat model
override, native history tip).

Lanes:

- ``inspect_commands``: the read-only persona verbs: list, show, tool-diff, permission preview and set, and an
  instance's detail and assignments.
- ``lifecycle_commands``: ``persona instance create`` through the agents door, and the retire outcome the
  retire verbs share.
- ``instance_commands``: the persona-instance verbs: retire, repair-steering, steer, return-summary and
  update-profile.
- ``model_and_skills_commands``: ``set-model`` for a persona or instance and ``set-skills`` for a persona's
  default skills.
- ``context_memory_commands``: ``persona set-context``: turns an agent's core-context file and profile memory on
  or off.
- ``chat_commands``: ``persona instance open-chat`` and ``persona chat delete``: read the words, call the chats
  door, print.
- ``chat_coordinator``: the coordinator's scope and refusals for console verbs, and the ``mission-chat steer``
  and ``queue-skill`` verbs.
- ``chat_tickets_commands``: the mission-chat repair verbs: clarify tickets, dispatch redeliver, turn resolve and
  audit.
- ``chat_serve_route``: ``mission-chat message`` from a shell hands the turn to the live serve, or runs it here
  inside a serve request.
- ``seat_commands``: ``persona seat-unseated``: seats the agent instances a workspace's office level does not show.
- ``shipped_commands``: ``persona sort-shipped``: sorts the records an install already holds under a shipped
  agent's id.
- ``slots_commands``: ``persona slots show`` and ``set``: the argv mirror of the persona-instance repo-slot RPCs.

The turn itself — its front door, admission, send queue, target, request refusals, reply stamps,
history writes and run-and-commit half — moved into the chat-turn feature
(``agent_runtime/chat_turn/engine/turn_pipeline/``) and is read through its door
(``agent_runtime.chat_turn``), as are the chat frame writer, its event publishers and the chat text
redactor.

Stores written: the persona-instance and assignment stores, the persona chat
session DB, the ``mission_chat_turns`` ledger, the event log. Never imported
from here: ``hermes_cli.harness_parts.entry`` (W0-G6).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
