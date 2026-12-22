"""The persona-chat history package: the roster of a persona's chats, one chat's transcript, the trace tail.

Owner doc: ``docs/agent-runtime-harness/05-chat-turn-lane.md``. This file re-exports
the names production importers take (``snapshot``, ``status``,
``operator_channels``, ``peer_directory``, the harness CLI,
``tools/agent_chat_tool``); import anything else from the module that owns it,
and patch a name in the module that LOOKS IT UP.

Entry points (lanes): ``summary`` (``persona_chat_history_summary``),
``messages`` (``persona_chat_session_messages``).

Modules, by layer (lowest first; a module imports only its own layer or lower).

Models:

- ``vocabulary``: the chat projection's words: message kinds and roles, terminal and silent turn markers, read
  statuses, limits and the canonical persona, turn and message ids.

Policy:

- ``text``: curates one message's text for display: strips scaffolding, summarizes decisions, masks secrets and
  makes the preview.
- ``trace_rows``: turns one trace event into a redaction-safe operator row.
- ``operator_envelopes``: strips the composed runtime and skill envelopes from operator text for display, keeping
  its media markers.

Stores:

- ``markers``: adds the synthetic rows for a turn that ended without a reply (terminal and silent markers) and
  orders them in the transcript.
- ``curation``: curates a session's stored rows into the operator transcript, with its revision and cursor.
- ``curation_memo``: keeps one chat's curated transcript under a digest of everything curation reads, so an
  unchanged chat is not curated again.
- ``role_curators``: the per-role steps of curating one stored row, one curator per transcript role.
- ``curation_state``: what curating one chat accumulates across its rows, and the steps every row shares.
- ``thread_reader``: reads what was said in a chat as text, a page or the messages that hold some words, for the
  agents that read a thread and a chat row's last line.
- ``history_rows``: reads the roster's SessionDB rows: the chat session list, one session's row and the fields it
  shows.
- ``history_evidence``: picks a chat's turn-journal records that match its visible messages, following branch
  provenance and leaving archived ones out.
- ``deliveries``: reads a chat's dispatch deliveries off its stored rows' delivery markers.
- ``trace_journal``: pages a chat's trace by turn, filling settled turns the event tail no longer covers from the
  turn journal.
- ``trace``: answers the bounded tail of a persona's tool trace events from the event log.

Lanes:

- ``summary``: lists a persona's chat sessions newest first, with their bound instance and which are live.
- ``messages``: answers one chat's curated transcript with an honest read status, after checking the caller owns
  it.
- ``search``: finds a chat's messages matching a query without loading its whole history.
- ``media_messages``: reads the saved chats' messages that declare media, newest first, from every chat head.
- ``content``: reads a window of one displayed message's text or a native tool record's content.
- ``chat_list``: lists the recent chats as Eternia reads them, live ones pinned, titles only.

Stores written: none (reads SessionDB, the turn journal and the event log).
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
from agent_runtime.chats.sessions.persona_chat_history.messages import persona_chat_session_messages
from agent_runtime.chats.sessions.persona_chat_history.summary import persona_chat_frame_history, persona_chat_history_summary
from agent_runtime.chats.sessions.persona_chat_history.trace import persona_chat_trace_summary, read_persona_chat_trace
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    canonical_chat_persona_id,
    MAX_PERSONA_CHAT_MESSAGE_TAIL,
    PERSONA_HARNESS_DELIVERY_KIND,
    PERSONA_LENS_EPISODE_KIND,
    PERSONA_PRE_TRACE_ACK_KIND,
    PERSONA_RELAYED_MESSAGE_KIND,
    PERSONA_TURN_BUDGET_EXHAUSTED_KIND,
    PERSONA_TURN_INTERRUPTED_KIND,
    _SECRET_RE,
    canonical_persona_chat_turn_id,
    logical_persona_chat_client_message_id,
)

__layer__ = "lanes"
__all__ = [
    "DEFAULT_PERSONA_CHAT_MESSAGE_TAIL",
    "MAX_PERSONA_CHAT_MESSAGE_TAIL",
    "PERSONA_CHAT_SESSION_SOURCE",
    "PERSONA_HARNESS_DELIVERY_KIND",
    "PERSONA_LENS_EPISODE_KIND",
    "PERSONA_PRE_TRACE_ACK_KIND",
    "PERSONA_RELAYED_MESSAGE_KIND",
    "PERSONA_TURN_BUDGET_EXHAUSTED_KIND",
    "PERSONA_TURN_INTERRUPTED_KIND",
    "_SECRET_RE",
    "canonical_chat_persona_id",
    "canonical_persona_chat_turn_id",
    "logical_persona_chat_client_message_id",
    "persona_chat_frame_history",
    "persona_chat_history_summary",
    "persona_chat_session_messages",
    "persona_chat_trace_summary",
    "read_persona_chat_trace",
]
