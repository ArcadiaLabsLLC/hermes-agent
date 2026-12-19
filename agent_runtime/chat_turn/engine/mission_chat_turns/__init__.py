"""The chat-turn journal — one file per chat session (the package map, rule 16).

Owner doc: ``docs/agent-runtime-harness/05-chat-turn-lane.md`` (the turn journal).

Entry points (what calls in), and the modules an agent opens to follow each:

* ``persist_mission_chat_turn`` / ``transition_mission_chat_turn`` /
  ``resolve_mission_chat_turn`` (``turn_pipeline/chat_turn_commit/*``,
  ``chat_admission``, ``chat_tickets_commands``) -> ``journal`` -> ``storage``
  (lock, read, write, cap), ``records`` (the record's shape) and
  ``journal_metadata`` (its metadata whitelist); ``states`` for
  ``next_turn_state`` and the transition table.
* ``mission_chat_turn_record(s)`` / ``mission_chat_turn_elements``
  (``persona_chat_history``, ``dispatch_delivery``, ``chat_turn_presence``) ->
  ``reads`` -> ``storage``, ``records``.
* ``inflight_chat_session_roots`` then ``mark_stale_inflight_turns_interrupted``
  (the serve-boot orphan sweep, ``persona_chat_continuity``) and
  ``inflight_turn_rows`` (``running_work``) -> ``reads`` / ``journal`` ->
  ``storage``.

Modules, lowest layer first (no module imports one above it — W0-G6):

Models:

- ``states``: The turn-lifecycle vocabulary: the turn states, lifecycle buckets, decision sets, the transition
  table with its import-time guard, and ``next_turn_state``, the one transition authority.

Policy:

- ``plan_fields``: The tool element's bounded scalars: the todo checklist, the plan count, the exit code and the
  file labels.
- ``journal_metadata``: The journal metadata whitelist: what a turn record's top-level fields may say (timing,
  workdir, provider refusal, ran-by, steers, turn outcome).
- ``records``: The durable record shape: the read projection, the turn counts and the segment and tool elements.

Stores:

- ``storage``: The turn store on disk: one file per chat session, its lock, read, write and archive, the
  per-session turn cap and the session-file cleanup.
- ``journal``: The journal's writes (persist, transition, resolve, stop, mark stale), all through one locked
  read-modify-write chokepoint.
- ``reads``: The journal's reads: a turn's elements, one record, a session's records and the in-flight turn scans.

Stores written: ``<store_root>/mission_chat_turns/<safe_session_key>.json`` +
``.lock``, ``mission_chat_turns_archive/``, and the legacy monolith's rename
(``storage`` only, every write through ``journal._mutate_session``).
Must never import: ``hermes_cli``; nothing in this package imports this map.
"""

from __future__ import annotations

from agent_runtime.chat_turn.engine.mission_chat_turns import states, plan_fields, journal_metadata, records, storage, journal, reads
from agent_runtime.chat_turn.engine.mission_chat_turns.states import ALL_TURN_STATES, INFLIGHT_TURN_STATES, JOURNAL_TURN_STATES, LEGACY_TURN_STATES, REPLY_RECOVERABLE_TURN_STATES, SETTLING_TURN_STATES, TERMINAL_TURN_STATES, TURN_STATE_BUDGET_EXHAUSTED, TURN_STATE_COMPLETED, TURN_STATE_EXECUTING, TURN_STATE_FAILED, TURN_STATE_INTERRUPTED, TURN_STATE_NATIVE_COMMITTED, TURN_STATE_PENDING, TURN_STATE_PROJECTED, TURN_STATE_PROVIDER_REFUSED, TURN_STATE_RUNNING, MissionChatTurnPersistOutcome, next_turn_state, turn_facts, turn_may_have_run
from agent_runtime.chat_turn.engine.mission_chat_turns.plan_fields import safe_todo_state, safe_plan_progress
from agent_runtime.chat_turn.engine.mission_chat_turns.journal_metadata import TURN_PROFILE_TIMING_KEY, safe_provider_refusal, safe_turn_profile_timing
from agent_runtime.chat_turn.engine.mission_chat_turns.storage import _store_dir
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import resolve_mission_chat_turn, mark_stale_inflight_turns_interrupted, persist_mission_chat_turn, stop_mission_chat_turn, transition_mission_chat_turn
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import all_mission_chat_turn_records, inflight_chat_session_roots, inflight_turn_rows, last_turn_started_by_instance, mission_chat_turn_elements, mission_chat_turn_record, mission_chat_turn_records

__layer__ = "stores"

__all__ = [
    "ALL_TURN_STATES",
    "INFLIGHT_TURN_STATES",
    "JOURNAL_TURN_STATES",
    "LEGACY_TURN_STATES",
    "REPLY_RECOVERABLE_TURN_STATES",
    "SETTLING_TURN_STATES",
    "TERMINAL_TURN_STATES",
    "TURN_PROFILE_TIMING_KEY",
    "TURN_STATE_BUDGET_EXHAUSTED",
    "TURN_STATE_COMPLETED",
    "TURN_STATE_EXECUTING",
    "TURN_STATE_FAILED",
    "TURN_STATE_INTERRUPTED",
    "TURN_STATE_NATIVE_COMMITTED",
    "TURN_STATE_PENDING",
    "TURN_STATE_PROJECTED",
    "TURN_STATE_PROVIDER_REFUSED",
    "TURN_STATE_RUNNING",
    "MissionChatTurnPersistOutcome",
    "all_mission_chat_turn_records",
    "inflight_chat_session_roots",
    "inflight_turn_rows",
    "last_turn_started_by_instance",
    "mark_stale_inflight_turns_interrupted",
    "mission_chat_turn_elements",
    "mission_chat_turn_record",
    "mission_chat_turn_records",
    "next_turn_state",
    "persist_mission_chat_turn",
    "resolve_mission_chat_turn",
    "safe_plan_progress",
    "safe_provider_refusal",
    "safe_turn_profile_timing",
    "stop_mission_chat_turn",
    "transition_mission_chat_turn",
    "turn_facts",
    "turn_may_have_run",
]
