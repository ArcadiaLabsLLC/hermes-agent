"""The persona-chat projection's vocabulary: message kinds, terminal and silent turn markers, read statuses, limits.

Separate because every other module in the package — and ``operator_channels``,
``snapshot`` outside it — reads these names, and a
vocabulary imports nothing that reads it. Layer ``policy``, not ``models``: the
two client-message-id functions here call the assignment token policy.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Mapping

from agent_runtime.chat_turn import TERMINAL_TURN_STATES
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.vocabulary import TEXT_SECRET_ASSIGNMENT_RE
from agent_runtime.chat_turn import SILENT_REASONS, VisibilityReason

__layer__ = "policy"
__all__ = [
    "CHAT_READ_FAILED",
    "CHAT_READ_UNAVAILABLE",
    "CHAT_REDACTION_UNKNOWN",
    "CHAT_SCOPE_UNRESOLVED",
    "DEFAULT_PERSONA_CHAT_MESSAGE_TAIL",
    "FAILED_TURN_SURFACE_FIELDS",
    "MAX_PERSONA_CHAT_MESSAGE_TAIL",
    "PERSONA_CHAT_MESSAGE_TEXT_LIMIT",
    "PERSONA_FAILED_TURN_KIND",
    "PERSONA_HARNESS_DELIVERY_KIND",
    "PERSONA_LENS_EPISODE_KIND",
    "PERSONA_PRE_TRACE_ACK_FINISH_REASON",
    "PERSONA_PRE_TRACE_ACK_KIND",
    "PERSONA_RELAYED_MESSAGE_KIND",
    "PERSONA_RUNTIME_NOTICE_KIND",
    "PERSONA_TURN_BUDGET_EXHAUSTED_KIND",
    "PERSONA_TURN_INTERRUPTED_KIND",
    "PERSONA_TURN_SILENT_KIND",
    "RUNTIME_NOTICE_CODES",
    "RUNTIME_NOTICE_ITERATION_LIMIT",
    "RUNTIME_NOTICE_TOOL_AVAILABILITY",
    "RUNTIME_NOTICE_WALL_CHECKPOINT",
    "SILENT_TURN_MARKER_TEXTS",
    "STOPPED_TURN_MARKER_TEXT",
    "TERMINAL_TURN_MARKERS",
    "WIRE_ROLES",
    "_CHAT_MODEL_OVERRIDE_CONFIG_KEY",
    "_SECRET_RE",
    "_TRACE_EVENT_TYPES",
    "_TRACE_FETCH_CEILING",
    "_TRACE_FETCH_HEADROOM",
    "ChatReadStatus",
    "MessageRole",
    "TerminalTurnMarker",
    "canonical_chat_persona_id",
    "canonical_persona_chat_turn_id",
    "logical_persona_chat_client_message_id",
    "notices_of_this_turn",
    "steer_runtime_notice",
]


def canonical_chat_persona_id(value: Any) -> str | None:
    """The persona id a chat-history row carries, in its one spelling.

    A bounded token matching the catalog's ``profile_<name>`` IDs.
    ``safe_assignment_token`` is the fold (punctuation becomes ``_``). Raw instance IDs use the catalog form.
    Pure, so every projection that keys on a history row's persona reads
    it from here rather than from the SessionDB reader that first needed it.
    """
    raw = safe_assignment_text(value, limit=160)
    if not raw:
        return None
    token = safe_assignment_token(raw)
    return token or None


# Structural marker for the canned "I'll … then report back with …" pre-trace
# acknowledgment the persona-chat turn writes ahead of the real LLM reply. The
# ack text is tool-specific (several variants) and changes over time, so we stamp
# a machine flag at persist time (``finish_reason``) and re-emit it as a typed
# message ``kind`` through every projection. Consumers (operator conversation,
# the Launcher) key on the kind instead of matching the prose.
PERSONA_PRE_TRACE_ACK_FINISH_REASON = "pre_trace_ack"


PERSONA_PRE_TRACE_ACK_KIND = "pre_trace_ack"


# Typed kind for an incoming role="user" row that a relay tagged with the
# sending agent's identity (finish_reason=relay_from:<persona>:<instance>). The
# conversation projection keys on this to attribute the message to the sending
# AGENT instead of the operator. See agent_runtime/running_work/dispatch/relay_policy.py.
PERSONA_RELAYED_MESSAGE_KIND = "relayed_message"


# Typed kind for the role="user" row a dispatch DELIVERY turn is forged under
# (finish_reason=harness_delivery:<dispatch_id>:<0|1>). Same column, same
# precedent, different origin: nobody sent this message — the harness brought
# back the answer to work the agent dispatched. Without the kind it renders as
# something the operator typed, which is the one thing it is not.
PERSONA_HARNESS_DELIVERY_KIND = "harness_delivery"


# Typed kind for the role="user" row an Eternia Lens Episode's forged turn opens
# its chat with (finish_reason=lens_episode:<episode_id>). The watcher sent it,
# not the operator and not an agent (plan p10-agent-2026-10-19 §5.2 decision 3).
PERSONA_LENS_EPISODE_KIND = "lens_episode"


# Typed kind for a harness notice steered into a running turn (``display_kind:
# runtime_notice``: the wall-budget checkpoint, an MCP availability update, the
# tool-iteration limit). The runtime wrote it, nobody typed it; the transcript
# carries its operator title (``display_title``) and its note without the model
# envelope (RT-RUNTIME-NOTICE-ROW-SHIPS-RAW-NOTE).
#
# Wire fields of a projected ``runtime_notice`` row (role ``system``, actor
# ``harness``): ``display_title`` (the operator title), ``display_text`` (the note),
# ``notification_category``, ``turn_id`` / ``turn_seq``, and ``notice_code`` — WHICH
# notice it is, one of ``RUNTIME_NOTICE_CODES``, so a client places it without
# matching its title (RT-RUNTIME-NOTICE-CODE-ON-ROW). ``notice_code`` is additive: a
# client reads a row without it as an unclassified notice. A stored row written
# before the code existed gets it from its stored title on read.
PERSONA_RUNTIME_NOTICE_KIND = "runtime_notice"

#: The core's boundary row for a failed turn (``agent.turn_failure_copy.FAILED_TURN_DISPLAY_KIND``; this store
#: imports no loop module, and ``test_cut_off_reply_one_notice`` holds the two equal). A history row of this
#: kind carries ``error_surface``: the fields of :data:`FAILED_TURN_SURFACE_FIELDS` the core wrote, already
#: redacted (RT-FAILED-TURN-ROW-DROPS-ITS-ERROR-SURFACE). Both reach Eternia through the generated mirror
#: ``tests/fixtures/failed_turn_row_v1.json``. ``provider_code`` is the provider's own refusal code
#: (``agent_runtime.providers.failure.provider_code_fields``), so a saved row keeps it on a history read
#: (RT-FU-A-SAVED-FAILED-TURNS-HISTORY-READ-DROPS-THE-STORED-PROVIDER-CODE).
PERSONA_FAILED_TURN_KIND = "failed_turn"
FAILED_TURN_SURFACE_FIELDS = ("code", "provider", "model", "resets_at", "provider_code")

#: The turn's wall-budget checkpoint engaged (``profile_runner/budget.py``).
RUNTIME_NOTICE_WALL_CHECKPOINT = "wall_checkpoint"
#: An MCP server's tools went unavailable mid-turn (``profile_runner/mcp_lane.py``).
RUNTIME_NOTICE_TOOL_AVAILABILITY = "tool_availability"
#: The tool-calling loop hit its iteration limit (typed on read, ``curation.py``).
RUNTIME_NOTICE_ITERATION_LIMIT = "iteration_limit"
#: The turn's armed token ceiling nudged or landed it (``agent_runtime/chat_turn/record/turn_token_budget.py``).
RUNTIME_NOTICE_TOKEN_BUDGET = "token_budget"
RUNTIME_NOTICE_CODES = frozenset({
    RUNTIME_NOTICE_WALL_CHECKPOINT, RUNTIME_NOTICE_TOOL_AVAILABILITY, RUNTIME_NOTICE_ITERATION_LIMIT,
    RUNTIME_NOTICE_TOKEN_BUDGET,
})


def runtime_notice(text: str, *, title: str, code: str):
    """A harness notice to steer into a running turn: a diagnostic ``runtime_notice``
    TimelineNotification carrying its ``notice_code`` (read by ``agent_runtime.upstream_doors.steering``)."""

    from agent.completion_notices.rendering import TimelineNotification

    notice = TimelineNotification(text, title, PERSONA_RUNTIME_NOTICE_KIND, "diagnostic")
    notice.notice_code = code
    return notice


@contextmanager
def notices_of_this_turn(agent: Any):
    """The harness notices steered into ``agent`` meanwhile end with this turn: one no tool result took to the model is
    taken back by its ticket. Without one upstream hands it on as the chat's next message, a paid turn that raises the
    notice again and whose answer the person gets for their own. What a person steered carries no such ticket."""

    tickets: list[str] = []
    agent._turn_notice_tickets = tickets
    try:
        yield
    finally:
        agent._turn_notice_tickets = None
        for ticket in tickets:
            agent.withdraw_steer(ticket)


def steer_runtime_notice(agent: Any, text: str, *, title: str, code: str) -> bool:
    """Steer a harness notice into the turn ``agent`` runs and keep it (the latest per code) for that turn's
    facts line (``agent_runtime.chat_turn.record_turn_facts`` takes them). False when the agent takes no steer
    or the steer failed: a notice never fails a turn."""

    steer, tickets = getattr(agent, "steer", None), getattr(agent, "_turn_notice_tickets", ())
    if not callable(steer) or tickets is None:  # None: its turn is over
        return False
    ticket = {}
    if isinstance(tickets, list):
        ticket["ticket"] = f"notice:{code}:{len(tickets)}"
        tickets.append(ticket["ticket"])
    try:
        steer(runtime_notice(text, title=title, code=code), **ticket)
        kept = getattr(agent, "_turn_runtime_notices", None) or {}
        setattr(agent, "_turn_runtime_notices", {**kept, code: {"code": code, "title": title, "text": text}})
    except Exception:
        return False
    return True


# ── terminal-turn marker vocabulary (ONE table, keyed on the turn state) ─────
#
# A turn that settles TERMINALLY without a recorded reply synthesizes a typed
# system marker row. The marker is what tells every downstream projection the
# turn is over — most concretely, it is the input
# ``operator_channels._settle_terminal_tool_calls`` reads to stop a
# ``tool_started``-without-``tool_finished`` row rendering a live spinner
# forever.
#
# The table exists because the filter used to be ``state != "interrupted"``: one
# hardcoded legacy state. When the wall-budget work (2026-07-26) added the
# ``budget_exhausted`` terminal state, that single-state filter silently
# excluded it — no marker, no settlement, and the launcher cockpit spun a tool
# row for a turn that had been over for minutes. Adding a terminal state must
# extend a TABLE, not require finding every string comparison.
#
# ``kind`` values are the wire vocabulary the Launcher already consumes
# (``mission_agent_chat_adapter.dart``: ``turn_interrupted`` →
# retry affordance, ``budget_exhausted`` → graceful-checkpoint marker). Do not
# mint a new kind for a state the Launcher already renders.
PERSONA_TURN_INTERRUPTED_KIND = "turn_interrupted"


PERSONA_TURN_BUDGET_EXHAUSTED_KIND = "budget_exhausted"

#: What an ``interrupted`` marker says when the turn's record carries ``stopped`` (the turn
#: was stopped on purpose, ``mission_chat_turns.stop_mission_chat_turn``), in place of the
#: crashed-turn sentence. Same kind and retry affordance; the row also carries ``stopped``.
STOPPED_TURN_MARKER_TEXT = "This reply was stopped before it finished."


@dataclass(frozen=True, slots=True)
class TerminalTurnMarker:
    """How one terminal turn state presents when it recorded no reply."""

    kind: str
    id_slug: str
    text: str


TERMINAL_TURN_MARKERS: dict[str, TerminalTurnMarker] = {
    "interrupted": TerminalTurnMarker(
        kind=PERSONA_TURN_INTERRUPTED_KIND,
        id_slug="turn-interrupted",
        text=(
            "Agent turn interrupted before a reply was recorded."
        ),
    ),
    "provider_refused": TerminalTurnMarker(
        kind="provider_refused",
        id_slug="turn-provider-refused",
        text="The model provider refused this request before it ran. Review the provider account, then send a new message.",
    ),
    "budget_exhausted": TerminalTurnMarker(
        kind=PERSONA_TURN_BUDGET_EXHAUSTED_KIND,
        id_slug="turn-budget-exhausted",
        text=(
            "Agent turn reached its wall budget and settled at a graceful checkpoint "
            "before a reply was recorded. Any work it committed stands; send a new "
            "message to continue from there."
        ),
    ),
}


# Guard, not decoration: a marker may only be declared for a state the turn
# store itself calls terminal. A typo, or a state that is still in flight, would
# otherwise mark a LIVE turn as over — the opposite failure of the one this
# table fixes, and a worse one. Raised (not asserted) so ``python -O`` cannot
# strip the contract. The turn store's own vocabulary guards
# (``mission_chat_turns._guard_turn_state_vocabulary``) already prove
# ``TERMINAL_TURN_STATES`` partitions the known universe with the in-flight and
# settling buckets, so this check is the last link of one chain, not a second
# opinion about which states are terminal.
_UNKNOWN_MARKER_STATES = sorted(set(TERMINAL_TURN_MARKERS) - TERMINAL_TURN_STATES)
if _UNKNOWN_MARKER_STATES:  # pragma: no cover - import-time contract guard
    raise RuntimeError(
        "TERMINAL_TURN_MARKERS declares non-terminal turn state(s): "
        f"{_UNKNOWN_MARKER_STATES}"
    )


# ── the turn that ended without saying anything ─────────────────────────────
#
# A turn can settle in a state nothing above calls terminal — it ran, it
# finished, the store calls it completed — and still produce no printable text.
# Its assistant row IS persisted (empty ``content``, a ``finish_reason`` that
# explains why), and ``_curate_chat_message_text`` then drops it, because an
# empty assistant row is overwhelmingly an intermediate tool-call round: across
# the operator's live profiles, 22,179 of them are scaffolding and 5 are this.
# The result was a turn that renders as nothing at all — no reply, no marker,
# no gap — and reopening the conversation showed the same nothing. A forged
# dispatch DELIVERY turn that ends this way was never rendered at all, so the
# operator's completion notice appeared to have been answered.
#
# The verdict comes from ``turn_visibility.classify_persisted_turn_row``, which
# is the one authority that separates scaffolding from silence; this table only
# decides what the marker SAYS. Wording lives here rather than being re-derived
# downstream for the same reason ``TERMINAL_TURN_MARKERS`` above owns its own
# prose: a projected row is text the projection is responsible for.
PERSONA_TURN_SILENT_KIND = "turn_silent"


_SILENT_TURN_RETRY_HINT = (
    "Nothing was lost in transit — the turn ran and produced no content, so "
    "sending again runs a fresh turn."
)


SILENT_TURN_MARKER_TEXTS: dict[VisibilityReason, str] = {
    VisibilityReason.TRUNCATED: (
        "Agent turn ended without a reply — the model was cut off before it "
        f"produced any content. {_SILENT_TURN_RETRY_HINT}"
    ),
    VisibilityReason.FILTERED: (
        "Agent turn ended without a reply — the provider blocked the content. "
        "Nothing was lost in transit; only a rephrased message can change the "
        "outcome, since sending the same one again reruns the same turn."
    ),
    VisibilityReason.FAILED: (
        "Agent turn ended without a reply — the turn ended in an error. "
        f"{_SILENT_TURN_RETRY_HINT}"
    ),
    VisibilityReason.EMPTY: (
        "Agent turn ended without a reply — the model produced no content and "
        f"nothing recorded why. {_SILENT_TURN_RETRY_HINT}"
    ),
    VisibilityReason.STOPPED: (
        "Agent turn ended without a reply — it was stopped before the agent wrote anything."
    ),
}


# Same guard shape, and same argument, as _UNKNOWN_MARKER_STATES above: a silent
# reason with no text would project a marker row with an empty body, which the
# transcript reader drops — silently restoring the exact defect this table
# exists to fix. Proven against the authority's own vocabulary, never a second
# hand-written list.
_UNTEXTED_SILENT_REASONS = sorted(
    reason.value for reason in SILENT_REASONS - set(SILENT_TURN_MARKER_TEXTS)
)
if _UNTEXTED_SILENT_REASONS:  # pragma: no cover - import-time contract guard
    raise RuntimeError(
        "SILENT_TURN_MARKER_TEXTS is missing silent visibility reason(s): "
        f"{_UNTEXTED_SILENT_REASONS}"
    )



# ── "we did not read the transcript" is its own answer ──────────────────────
#
# A failed SessionDB read used to return ``[], "safe"`` — byte-identical to a
# genuinely empty conversation, right down to a ``redaction_status`` asserting
# the content had been verified when none of it was ever loaded. An operator
# reads that as "my messages are gone"; an agent hunting a missing turn is told
# authoritatively there are none.
#
# The vocabulary is the one ``persona_assignments.py`` already uses for exactly
# this condition (``None, "session_db_unavailable"``), and the shape follows the
# orphan sweep in ``cron/executions.py``: a typed unknown, never a plausible
# default.
class ChatReadStatus(StrEnum):
    """Why a chat read answered with no transcript — the closed ``error_kind``
    vocabulary of a read that did not happen (program rule 14). The values are
    the launcher contract and never change spelling."""

    UNAVAILABLE = "session_db_unavailable"  # no SessionDB to read from
    FAILED = "session_db_read_failed"  # the read itself raised
    SCOPE_UNRESOLVED = "chat_scope_unresolved"  # ambient rung on a chat read
    INVALID_CURSOR = "invalid_history_cursor"  # a ``before`` cursor that does not resolve


CHAT_READ_UNAVAILABLE = ChatReadStatus.UNAVAILABLE  # no SessionDB to read from
CHAT_READ_FAILED = ChatReadStatus.FAILED  # the read itself raised


# ── typed chat-scope refusals (2026-08-12 ambient chat-history incident) ─────
#
# Reaching the AMBIENT rung on a CHAT READ means "no authority told this
# process where the operator's transcripts live". Answering anyway reads
# whichever ``state.db`` ambient resolution happens to produce and returns a
# well-formed EMPTY page — ``ok: true, count: 0`` — indistinguishable from a
# genuinely empty conversation. That silent-empty class cost a full operator
# day on 2026-08-12; the read now refuses with a typed reason instead, and the
# refusal carries the resolved ``chat_scope`` block so the caller learns WHY.
CHAT_SCOPE_UNRESOLVED = ChatReadStatus.SCOPE_UNRESOLVED  # ambient rung on a chat read


# The ``redaction_status`` an unread body reports. Not a redaction verdict —
# the absence of one. "safe" here is a claim about content nobody loaded.
CHAT_REDACTION_UNKNOWN = "unknown"


# ── the transcript's roles ───────────────────────────────────────────────────
#
# SessionDB rows carry the WIRE role (``user`` / ``assistant`` / ``system``, and
# the fork's own ``operator`` / ``agent`` spellings); the transcript speaks in
# three roles. ``WIRE_ROLES`` is the one lookup between them, and a wire role it
# does not name (``tool``, ``function``, empty) has no transcript role at all.


class MessageRole(StrEnum):
    """A transcript row's role; each member IS its string (``"operator"`` …)."""

    OPERATOR = "operator"
    AGENT = "agent"
    SYSTEM = "system"

    @classmethod
    def from_wire(cls, value: Any) -> MessageRole | None:
        return WIRE_ROLES.get(safe_assignment_token(value))


WIRE_ROLES: Mapping[str, MessageRole] = MappingProxyType({
    "user": MessageRole.OPERATOR,
    "operator": MessageRole.OPERATOR,
    "assistant": MessageRole.AGENT,
    "agent": MessageRole.AGENT,
    "system": MessageRole.SYSTEM,
})

DEFAULT_PERSONA_CHAT_MESSAGE_TAIL = 40

#: How many recent chats the bounded chat read (``persona_chat_frame_history``) carries beyond
#: the pinned ones, for ``runtime.persona.chat.list`` / ``.get`` and the operator channel reads
#: (owner ruling 2026-11-22: "it should just get the recent 10 chat names"). One agent's whole,
#: paged chat list is ``runtime.operator.conversation.list``; an older chat's transcript is read
#: when it is opened.
RECENT_CHATS_LIMIT = 10
#: Roots past the ten that the read's one recent page still reads, so the best-ranked omitted
#: roots it reports are the ones a full walk of the store would rank there.
RECENT_CHATS_POOL_MARGIN = 10


MAX_PERSONA_CHAT_MESSAGE_TAIL = 40


PERSONA_CHAT_MESSAGE_TEXT_LIMIT = 20000


_CHAT_MODEL_OVERRIDE_CONFIG_KEY = "mission_control_chat_model_override"


_TRACE_EVENT_TYPES = {
    "run.tool.started",
    "run.tool.finished",
    "run.progress",
    "task.transition",
    "persona_assignment.created",
    "persona_assignment.closed",
}


# Per-task trace fetch sizing: headroom over tail*agents to survive dilution by
# non-trace event rows, and a hard ceiling on the reverse log scan.
_TRACE_FETCH_HEADROOM = 6


_TRACE_FETCH_CEILING = 2000


# Single-homed in ``agent_runtime.vocabulary.redaction`` — see the header there for the
# JSON blind spot every local spelling shared. Detection here (a matching line
# is dropped/blocked whole), so the shared pattern's group(2) is inert.
# ``snapshot`` imports this name; it stays a module attribute on purpose.
_SECRET_RE = TEXT_SECRET_ASSIGNMENT_RE


_ASSISTANT_CLIENT_MESSAGE_ID_RE = re.compile(r"^(.+):assistant:\d+$")


def logical_persona_chat_client_message_id(value: Any) -> str | None:
    """Return the durable operator-turn identity for a persisted chat row."""

    client_message_id = safe_assignment_text(value, limit=240)
    if not client_message_id:
        return None
    match = _ASSISTANT_CLIENT_MESSAGE_ID_RE.fullmatch(client_message_id)
    return match.group(1) if match else client_message_id


def canonical_persona_chat_turn_id(value: Any) -> str | None:
    """Return the tokenized turn id shared by operator and assistant rows."""

    logical_id = logical_persona_chat_client_message_id(value)
    return safe_assignment_token(logical_id) or None
