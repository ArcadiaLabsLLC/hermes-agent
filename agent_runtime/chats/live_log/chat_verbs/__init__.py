"""The chat verbs the launcher drives on every chat open and first send — ONE implementation, two doors.

``harness persona chat history|delete``, ``harness persona instance create``
and ``harness mission-chat turn-resolve|queue-skill`` (argv) and their
``runtime.*`` twins (the method lane, ``serve_rpc.chat_verbs``) are the same
operations reached two ways. Each module here owns one decision and returns the
verb's ROW — the dict the argv verb prints with ``--json``: ``ok`` true or
false, and on a refusal a typed ``error_kind`` beside the human ``error``. The
argv handler prints it; the method translates it (``serve_rpc.chat_verbs``).

Modules (all ``lanes``):

- ``open_chat``: opens a persona chat for Eternia (the open-chat sequence, ``OpenChatAsk`` in,
  ``VerbAnswer`` out), picking or minting its session and answering its first page.
- ``history``: answers one chat's transcript page, its history search, its pending send queue and one tool
  call's input and output.
- ``chat_delete``: the delete sequence: fences ownership, deletes the chat's compression lineage, clears every
  binding to it and records the deleted event.
- ``delete``: the ``runtime.persona.chat.delete`` method: reads its params and runs ``chat_delete``.
- ``archive``: hides one saved agent chat from Chat history, or brings it back.
- ``rename``: sets the user's title on one saved agent chat in SessionDB.
- ``saved_chat``: resolves a saved agent chat for a metadata write (archive, rename) without opening it, or
  refuses it.
- ``instance_create``: mints an operator chat channel for a known agent through the CLI handler
  (``mission_chat_door``).
- ``door``: runs a CLI-owned chat verb's argparse handler and hands back its row, and names the requester.
- ``queue_skill``: checks the skills asked for and queues them to load on the chat's next turn only.
- ``turn_resolve``: dismisses one exact turn's notice.
- ``turn_audit``: reads what a persona's or chat's turns did from the turn journal: tool calls, files written,
  worktrees, branches, commits, model and tokens, newest first.
- ``clarify_dismiss``: closes an agent's open question without answering it, at the operator's ask.

Stores written: through the owning stores only (queued skills, the turn
journal, SessionDB, ``PersonaInstanceStore``, the event log). Never imported
from here: ``hermes_cli``.
"""

from __future__ import annotations

__layer__ = "lanes"
