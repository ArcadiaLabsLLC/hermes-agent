"""``persona_chat_trace_summary``: the bounded tail of a persona's tool trace events.

Separate because it reads its own store (the event log), not SessionDB.
"""

from __future__ import annotations

from typing import Any, Iterable

from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.vocabulary import ProjectionAccountant
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import canonical_chat_persona_id
from agent_runtime.chats.sessions.persona_chat_history.trace_journal import page_chat_trace_by_turn
from agent_runtime.chats.sessions.persona_chat_history.trace_rows import _bounded_message_tail, _trace_entry, _trace_fetch_limit
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import DEFAULT_PERSONA_CHAT_MESSAGE_TAIL, _TRACE_EVENT_TYPES

__layer__ = "stores"
__all__ = [
    "persona_chat_trace_summary",
    "read_persona_chat_trace",
]


def persona_chat_trace_summary(
    *,
    persona_instances: Iterable[PersonaInstance],
    event_log: Any | None = None,
    message_tail: int = DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    accountant: ProjectionAccountant | None = None,
) -> list[dict[str, Any]]:
    """Return redaction-safe tool/progress trace rows for persona chats.

    This is an additive snapshot projection of already-persisted EventLog rows.
    The curated persona chat history intentionally keeps dropping tool/system
    noise; trace rows live in this separate channel and are merged client-side.

    One lane feeds a persona instance's trace: the **chat-turn trace** — tool
    calls an operator chat turn makes via ``ChatProgressSink``, keyed on
    ``session_id``, surfaced for any instance with a bound session. The
    historical task-run lane (``log.for_task`` per ``task_bound`` instance)
    retired with RT-TASK-BOUND-MISSION-LANES; ``task_id`` stays on the row,
    always ``None``, until the wire prune (``RT-TASK-BOUND-WIRE-PRUNE``).
    """

    # No event log, no trace lane to project — an honest empty page. This read
    # `event_log or _default_event_log()`, naming a helper that has never
    # existed in this module: any caller that omitted the argument got a
    # NameError instead of the empty list two lines below. It never fired only
    # because both production callers (snapshot.build_snapshot,
    # status.build_status) resolve their own CachedEventLog first. Found by the
    # F821 gate.
    log = event_log
    if log is None:
        return []
    tail = _bounded_message_tail(message_tail)

    instances = list(persona_instances)
    # Preserve instance order for stable row output while accumulating each
    # instance's events from both lanes before rendering.
    accumulators: dict[str, _TraceAccumulator] = {}
    order: list[str] = []

    def _accumulator(instance: Any, persona_id: str) -> _TraceAccumulator:
        # Keyed on the instance's own id; one with none is keyed by its profile's own channel, else its
        # agent's template id ``persona:<id>``: never the hidden copy ``personainst_<persona>`` nothing
        # mints any more.
        instance_id = safe_assignment_text(
            getattr(instance, "id", None) or _channel_of(persona_id),
            limit=160,
        )
        acc = accumulators.get(instance_id)
        if acc is None:
            acc = _TraceAccumulator(
                instance_id=instance_id,
                persona_id=persona_id,
                session_id=safe_assignment_text(getattr(instance, "default_chat_session_id", None), limit=200),
            )
            accumulators[instance_id] = acc
            order.append(instance_id)
        return acc

    # --- The conversational chat-turn trace, keyed on the bound session. ---
    for instance in instances:
        session_id = safe_assignment_text(getattr(instance, "default_chat_session_id", None), limit=200)
        persona_id = canonical_chat_persona_id(getattr(instance, "persona_id", None))
        if not session_id or not persona_id:
            continue
        if not _supports_for_session(log):
            break
        fetch_limit = _trace_fetch_limit(tail, 1)
        chat_events: list[Any] = []
        for event in _fetch_trace_events(log.for_session, session_id, limit=fetch_limit):
            if getattr(event, "type", None) not in _TRACE_EVENT_TYPES:
                continue
            event_persona = canonical_chat_persona_id(getattr(event, "persona_id", None))
            if event_persona and event_persona != persona_id:
                if accountant is not None:
                    accountant.consider(1)
                    accountant.drop("persona_mismatch", entity_id=session_id, detail=event_persona)
                continue
            chat_events.append(event)
        _accumulator(instance, persona_id).extend(chat_events)

    rows: list[dict[str, Any]] = []
    for instance_id in order:
        acc = accumulators[instance_id]
        entries = acc.entries(tail=tail, accountant=accountant)
        if acc.session_id:
            # Paged by TURN: a settled turn the tail missed or cut comes from the
            # turn journal whole (``trace_journal``), so an earlier turn in the
            # history window keeps its tool calls across a restart or reopen.
            entries = page_chat_trace_by_turn(
                entries,
                session_id=acc.session_id,
                persona_id=acc.persona_id,
                cut_turn_ids=acc.cut_turn_ids,
                tail=tail,
                accountant=accountant,
                entity_id=acc.instance_id,
            )
        if not entries:
            continue
        row: dict[str, Any] = {
            "persona_instance_id": acc.instance_id,
            "persona_id": acc.persona_id,
            "entries": entries,
        }
        if acc.session_id:
            row["session_id"] = acc.session_id
        rows.append(row)
    return rows


def read_persona_chat_trace(persona_instance_id: str, *, event_log: Any | None = None) -> dict[str, Any] | None:
    """One agent's chat trace read on its own (``runtime.persona.chat.trace``): the frame's
    ``persona_chat_trace`` row for that instance, or ``None`` when the roster the frame offers has no such
    instance. An offered instance with no trace yet answers its ids and ``entries: []`` (the frame omits it).

    The same builder and the same roster and tail the frame's ``persona_chat`` phase uses, so the two
    answers cannot differ."""

    from agent_runtime.store import CachedEventLog
    from agent_runtime.agents import offered_persona_instances

    instance = next((row for row in offered_persona_instances() if row.id == persona_instance_id), None)
    if instance is None:
        return None
    rows = persona_chat_trace_summary(
        persona_instances=[instance],
        event_log=event_log if event_log is not None else CachedEventLog(),
        message_tail=DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    )
    if rows:
        return rows[0]
    session_id = safe_assignment_text(getattr(instance, "default_chat_session_id", None), limit=200)
    return {
        "persona_instance_id": instance.id,
        "persona_id": canonical_chat_persona_id(instance.persona_id),
        "session_id": session_id or None,
        "entries": [],
    }


def _supports_for_session(log: Any) -> bool:
    return callable(getattr(log, "for_session", None))


def _fetch_trace_events(fetch: Any, key: str, *, limit: int) -> list[Any]:
    """Fetch trace-lane events with a type-aware limit when the log supports it.

    ``types=_TRACE_EVENT_TYPES`` makes ``limit`` count matched trace rows, so a
    task whose recent event tail is flooded with non-trace rows (e.g. a
    budget-incident loop) cannot starve the window. Test fakes (and any legacy
    log) without the ``types`` keyword fall back to the untyped fetch — same
    tolerance pattern as ``list_chat_sessions``.
    """

    try:
        return list(fetch(key, limit=limit, types=_TRACE_EVENT_TYPES))
    except TypeError:
        return list(fetch(key, limit=limit))


class _TraceAccumulator:
    """Collects a persona instance's trace events across lanes, then renders
    them chronologically into a bounded list of redaction-safe entry dicts."""

    __slots__ = ("_events", "cut_turn_ids", "instance_id", "persona_id", "session_id")

    def __init__(self, *, instance_id: str, persona_id: str, session_id: str | None):
        self.instance_id = instance_id
        self.persona_id = persona_id
        self.session_id = session_id or None
        #: Turns the tail retention dropped at least one entry of — filled by
        #: :meth:`entries`, read by the turn pager.
        self.cut_turn_ids: set[str] = set()
        self._events: list[Any] = []

    def extend(self, events: Iterable[Any]) -> None:
        self._events.extend(events)

    def entries(self, *, tail: int, accountant: ProjectionAccountant | None = None) -> list[dict[str, Any]]:
        ordered = sorted(self._events, key=_trace_event_sort_key)
        rendered: list[dict[str, Any]] = []
        unrenderable = 0
        for event in ordered:
            entry = _trace_entry(event)
            if entry is None:
                unrenderable += 1
                continue
            rendered.append(entry)
        rendered, folded = _fold_reasoning_usage(rendered)
        kept = _retain_trace_tail(rendered, tail=tail)
        if len(kept) < len(rendered):
            kept_ids = {id(entry) for entry in kept}
            self.cut_turn_ids = {
                str(entry.get("turn_id"))
                for entry in rendered
                if id(entry) not in kept_ids and entry.get("turn_id")
            }
        if accountant is not None:
            accountant.consider(len(self._events))
            accountant.include(len(kept))
            if unrenderable:
                accountant.drop("unrenderable_entry", count=unrenderable, entity_id=self.instance_id)
            if folded:
                # Not lost: the counts now ride the turn's Thinking rows.
                accountant.drop(
                    "reasoning_usage_folded", count=folded, entity_id=self.instance_id, by_design=True
                )
            truncated = len(rendered) - len(kept)
            if truncated > 0:
                # Deliberate bound: the trace lane keeps a tail window.
                accountant.drop(
                    "tail_truncated",
                    count=truncated,
                    entity_id=self.instance_id,
                    by_design=True,
                )
                accountant.mark_truncated()
        return kept


def _fold_reasoning_usage(rendered: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Copy each turn's ``reasoning_tokens`` / ``reasoning_ms`` onto its Thinking rows.

    The counts arrive as ONE turn-end event (``ChatProgressSink.record_reasoning_usage``),
    after the Thinking rows it describes were stored; this is where they meet,
    by ``turn_id``. The carrier entry is dropped (it is no row of its own).
    Returns the entries and how many carriers were folded.
    """

    usage: dict[str, dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for entry in rendered:
        if "reasoning_tokens" in entry and not entry.get("reasoning_summary"):
            turn_id = entry.get("turn_id")
            if turn_id:
                usage[str(turn_id)] = {
                    key: entry[key] for key in ("reasoning_tokens", "reasoning_ms") if key in entry
                }
            continue
        out.append(entry)
    if usage:
        for entry in out:
            counts = usage.get(str(entry.get("turn_id") or ""))
            if counts and entry.get("reasoning_summary"):
                entry.update(counts)
    return out, len(rendered) - len(out)


def _retain_trace_tail(rendered: list[dict[str, Any]], *, tail: int) -> list[dict[str, Any]]:
    if len(rendered) <= tail:
        return rendered
    latest_start = max(0, len(rendered) - tail)
    keep = {index for index in range(latest_start, len(rendered))}
    keep.update(
        index
        for index, entry in enumerate(rendered)
        if _priority_trace_entry(entry)
    )
    while len(keep) > tail:
        removable = [index for index in sorted(keep) if not _priority_trace_entry(rendered[index])]
        if not removable:
            break
        keep.remove(removable[0])
    if len(keep) > tail:
        keep = set(sorted(keep)[-tail:])
    return [entry for index, entry in enumerate(rendered) if index in keep]


def _priority_trace_entry(entry: dict[str, Any]) -> bool:
    return safe_assignment_token(entry.get("event")) in {
        "assignment_created",
        "assignment_closed",
    }


def _trace_event_sort_key(event: Any) -> tuple[int, float, str]:
    """Chronological sort key tolerant of missing/odd timestamps. Events with a
    real ``ts`` sort by time; anything unparseable sinks to the front in a
    stable, comparison-safe way (no naive/aware datetime mixing)."""

    ts = getattr(event, "ts", None)
    try:
        return (1, ts.timestamp(), "")
    except Exception:
        return (0, 0.0, str(ts or ""))


def _channel_of(persona_id: str) -> str:
    """The key of an instance with no id: a profile's own channel keeps its id, any other agent its
    template id ``persona:<id>`` (RT-FU-THE-LAST-READERS-THAT-GUESS-AN-AGENTS-HIDDEN-COPY-NAME-ASK-FOR-ITS-
    PLACED-INSTANCE)."""

    from agent_runtime.agents import persona_instance_id_for

    return persona_instance_id_for(persona_id) if persona_id.startswith("profile_") else f"persona:{persona_id}"
