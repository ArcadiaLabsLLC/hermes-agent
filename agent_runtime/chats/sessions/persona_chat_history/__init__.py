"""The persona-chat history package: a persona's chats as rows, one chat opened, a thread read as text.

Owner doc: ``docs/agent-runtime-harness/05-chat-turn-lane.md``. This file re-exports
the names production importers take (``snapshot``, ``status``,
``operator_channels``, ``peer_directory``, the harness CLI,
``tools/agent_chat_tool``); import anything else from the module that owns it,
and patch a name in the module that LOOKS IT UP.

Entry point (lanes): ``messages`` (``existing_chat``).

Modules, by layer (lowest first; a module imports only its own layer or lower).

Models:

- ``vocabulary``: the chat projection's words: the notice kinds, read statuses, limits and the canonical persona, turn and message ids.

Policy:

- ``text``: curates one message's text for display: strips scaffolding, summarizes decisions, masks secrets and
  makes the preview.
- ``operator_envelopes``: strips the composed runtime and skill envelopes from operator text for display, keeping
  its media markers.

Stores:

- ``thread_reader``: reads what was said in a chat as text, a page or the messages that hold some words, for the
  agents that read a thread and a chat row's last line.
- ``history_rows``: reads the roster's SessionDB rows: the chat session list, one session's row and the fields it
  shows.

Lanes:

- ``summary``: which chats are live: a turn running, or a question waiting.
- ``messages``: opens one saved chat for a caller, after checking the caller owns it.
- ``media_messages``: reads the saved chats' messages that declare media, newest first, from every chat head.
- ``chat_list``: one chat's lean list row.

Stores written: none (reads SessionDB and the turn journal).
Never imported from here: ``hermes_cli.harness_parts.entry``, and no module here imports a
layer above its own (W0-G6).
"""

from __future__ import annotations

#: Single-homed in ``agent_runtime.chats.sessions.persona_chat_continuity`` — this module used
#: to carry its own ``= "agent_runtime_persona_chat"`` literal, which was drift
#: waiting for a one-sided edit to a wire token. The import is also the
#: re-export: the package's own projections and four test import sites
#: (``test_agent_chat_tool.py``, ``test_persona_chat_continuity.py`` ×3) read the
#: name off ``persona_chat_history``, and they keep resolving. Neither module
#: imports the other transitively at module scope, so there is no cycle to
#: dodge here.
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.chats.sessions.persona_chat_history.messages import existing_chat
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    canonical_chat_persona_id,
    _SECRET_RE,
    logical_persona_chat_client_message_id,
)

__layer__ = "lanes"
__all__ = [
    "PERSONA_CHAT_SESSION_SOURCE",
    "_SECRET_RE",
    "canonical_chat_persona_id",
    "logical_persona_chat_client_message_id",
    "existing_chat",
]
