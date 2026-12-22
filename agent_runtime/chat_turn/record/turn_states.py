"""The turn-state words, how a record's state is read, and a send's whole address (:func:`operator_origin`).

A record stores a state word only when its turn ENDED (one of ``TERMINAL_TURN_STATES``, written once by
the turn's own settle). A record with no ended word is read, never written, as ``executing`` while a turn
holds its chat's root lease and ``interrupted`` once none does (``turn_state``): no transition table, no
repair sweep (owner 2026-12-20: no state machine over what a turn or the store records). A stored word
outside the vocabulary (an older install's ``pending``/``native_committed``) decodes as none. Imports
nothing in its package.
"""

from __future__ import annotations

from enum import Enum, StrEnum
from typing import Any

from agent_runtime.vocabulary import HEX_DIGITS, safe_assignment_text, safe_assignment_token

__layer__ = "models"


# The one word a running turn reads as (derived, never stored).
TURN_STATE_EXECUTING = "executing"
# The ended words, stored by the turn's settle. ``projected``: the reply was recorded.
TURN_STATE_PROJECTED = "projected"
# The run's wall budget ran out: the harness knows why it stopped. Never blocks the next send.
TURN_STATE_BUDGET_EXHAUSTED = "budget_exhausted"
# The PROVIDER said the request did not run (quota wall, rejected credential, unreachable model).
TURN_STATE_PROVIDER_REFUSED = "provider_refused"
# Ended without a recorded reply: an operator Stop (stored, with ``stopped: True``), or read so for a
# record no turn holds (a crash or a killed serve). How far it got is in its facts, not in the word.
TURN_STATE_INTERRUPTED = "interrupted"

INFLIGHT_TURN_STATES = frozenset({TURN_STATE_EXECUTING})
TERMINAL_TURN_STATES = frozenset(
    {
        TURN_STATE_PROJECTED,
        TURN_STATE_BUDGET_EXHAUSTED,
        TURN_STATE_PROVIDER_REFUSED,
        TURN_STATE_INTERRUPTED,
    }
)


class TurnResolution(StrEnum):
    """The one operator action on an existing record: dismiss its notice, keeping its state and facts."""

    DISMISS = "dismiss"

    @property
    def states(self) -> frozenset[str]:
        return frozenset({TURN_STATE_INTERRUPTED})

    @property
    def result_state(self) -> str:
        return TURN_STATE_INTERRUPTED


# ── the facts: how far a turn got, read off its own record ──────────────────
#
# Written by the executor as it goes (``provider_submitted`` at the provider
# boundary, each tool element when the tool starts, ``stopped`` by its own stop
# settle). Absent ``provider_submitted`` means the model was never called.
TURN_FACT_PROVIDER_SUBMITTED = "provider_submitted"
TURN_FACT_STOPPED = "stopped"
TURN_FACT_LAST_TOOL = "last_tool"
_LAST_TOOL_FIELDS = ("name", "tool_call_id", "status", "exit_code", "summary")


def turn_may_have_run(record: Any) -> bool:
    """The ONE derivation of "this id's model call may already have happened".

    Read off the record's own fact, never its state. Every lane's resend admission asks this
    (``message_admission.refuse_rerun``).
    """

    return isinstance(record, dict) and record.get(TURN_FACT_PROVIDER_SUBMITTED) is True


def turn_facts(record: Any) -> dict[str, Any]:
    """The facts every surface quotes for a turn: model call, stop, last tool started."""

    facts: dict[str, Any] = {
        TURN_FACT_PROVIDER_SUBMITTED: turn_may_have_run(record),
        TURN_FACT_STOPPED: isinstance(record, dict) and record.get(TURN_FACT_STOPPED) is True,
    }
    elements = record.get("elements") if isinstance(record, dict) else None
    tools = [element for element in elements or () if isinstance(element, dict) and element.get("kind") == "tool"]
    if tools:
        facts[TURN_FACT_LAST_TOOL] = {key: tools[-1].get(key) for key in _LAST_TOOL_FIELDS}
    return facts


class MissionChatTurnPersistOutcome(str, Enum):
    """Typed result of a turn-record persist. No write is ever lost silently:
    every skipped or rejected persist names its reason."""

    PERSISTED = "persisted"
    SKIPPED_NO_KEYS = "skipped_no_keys"
    SKIPPED_EMPTY_LEGACY = "skipped_empty_legacy"
    REJECTED_INVALID_STATE = "rejected_invalid_state"
    REJECTED_STALE_TRANSITION = "rejected_stale_transition"
    SKIPPED_LOCK_TIMEOUT = "skipped_lock_timeout"


def _record_state(record: Any) -> str | None:
    """The ended word a record stores, or ``None`` (its turn has not settled, or the word is not one of ours)."""

    if not isinstance(record, dict):
        return None
    state = safe_assignment_token(record.get("state"))
    return state if state in TERMINAL_TURN_STATES else None


def turn_state(record: Any, *, root_busy: bool) -> str:
    """The state a record reads as: its ended word, else ``executing`` while a turn holds the chat's root
    lease (``root_busy``), else ``interrupted``."""

    return _record_state(record) or (TURN_STATE_EXECUTING if root_busy else TURN_STATE_INTERRUPTED)


def operator_origin(installation, account, session_id, turn_id, request_id):
    """The stream token is lossy. Only the complete execution address identifies a send."""
    if (not all(isinstance(part, str) and part and part == part.strip()
                for part in (installation, account, session_id, turn_id, request_id))
            or len(account) != 64 or not set(account) <= HEX_DIGITS
            or request_id != safe_assignment_text(request_id, limit=200)
            or turn_id != safe_assignment_token(request_id)):
        return None
    return {"install_id": installation, "client_scope": account, "channel": "operator",
            "session_id": session_id, "turn_id": turn_id, "turn_request_id": request_id}
