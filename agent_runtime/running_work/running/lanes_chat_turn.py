"""The in-flight mission-chat turn lane (live: with its foreground
``tool_call`` children)."""

from __future__ import annotations

from collections.abc import Callable

from agent_runtime.providers import ACTIVE_MODEL_ROUTE, MODEL_ROUTE
from typing import Any
from agent_runtime.vocabulary import parse_iso_utc
from agent_runtime.vocabulary import ProjectionAccountant
from agent_runtime.running_work.running.vocabulary import OUTCOME_FAILED, OUTCOME_LOST, OUTCOME_STOPPED
from agent_runtime.running_work.running.chat_turn_facts import (
    _chat_titles,
    _dispatch_parent,
    _plan_progress,
    _promotable,
    _takes_steer,
    _turn_quiet,
)
from agent_runtime.running_work.running.ended import (
    ENDED_TURN_STATES,
    MAX_ENDED_ROWS_PER_LANE,
    OUTCOME_BY_DELEGATION_STATE,
    OUTCOME_BY_TURN_STATE,
    ended_since,
    mark_ended,
)
from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.running_work.running.row_context import ASKED_BY_DELIVERY, RowContext, plan_items
from agent_runtime.vocabulary import bounded_operator_text
from agent_runtime.running_work.running.rows import (
    LanePass,
    _iso,
    _preview,
    _progress,
    _source,
    stall_verdict,
    elapsed_seconds,
    work_id_of,
    work_row,
)
from agent_runtime.running_work.running.vocabulary import (
    KIND_CHAT_TURN,
    KIND_DISPATCH,
    KIND_TOOL_CALL,
    LANE_DURABLE,
    LANE_LIVE,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    STATUS_RUNNING,
    STATUS_UNKNOWN,
)

__layer__ = "lanes"
__all__ = ["ChatTurnLane"]


def _running_states() -> frozenset[str]:
    from agent_runtime.chat_turn import INFLIGHT_TURN_STATES

    return frozenset(INFLIGHT_TURN_STATES)


def _stoppable_here(turn_id: str) -> bool:
    from agent_runtime.chat_turn import stoppable_here

    return stoppable_here(turn_id)


class ChatTurnLane(LanePass):
    """In-flight turn-journal records — the durable "an agent is thinking" fact —
    enriched LIVE where this process is the one executing the turn.

    The journal is written from whichever process executes the turn and read
    from anywhere, so the durable row needs no enrichment to be honest. A record
    stuck in an in-flight state after its executor died is a corpse the
    serve-boot sweep and the next-send repair flip to ``interrupted``; until one
    of them runs it is reported ``unknown`` rather than ``running`` when its
    start stamp is missing, because with no anchor there is nothing to age.

    RW1/RW2. The durable row used to be the whole answer: ``label`` was the
    instance id, ``progress`` was ``unavailable`` on every turn, and a turn
    blocked for minutes on a silent foreground ``flutter build`` read exactly
    like a hung one. Now ``label`` is the agent's display name (the instance id
    stays ``owner.persona_instance_id``), ``title`` is the conversation's, and
    when :mod:`agent_runtime.chat_turn.engine.live_turns` holds the turn — i.e. this projection
    is running inside the executing serve — the row carries ``current_tool``,
    real ``progress`` (api calls, the tool in flight, seconds since progress)
    and a ``running`` / ``stalling`` / ``stalled`` verdict from it, and each
    foreground command the turn is blocked on becomes a ``tool_call`` child row.

    Phases: :meth:`collect` → :meth:`turn_row` per record (→ :meth:`enrich_live`)
    → :meth:`attach_titles` → :meth:`LanePass.finish`.
    """

    kind = KIND_CHAT_TURN

    def __init__(self, *, now: float, accountant: ProjectionAccountant | None) -> None:
        super().__init__(now=now, accountant=accountant)
        self.rows: list[dict[str, Any]] = []
        # instance handle -> display name, resolved at most once per pass (the
        # same memo and the same fail-safe reader as DispatchLane.named).
        self.names: dict[str, str] = {}
        self.lane = LANE_DURABLE
        self.running_states: frozenset[str] = frozenset()
        self.context = RowContext()

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        try:
            from agent_runtime.chat_turn import running_work_turn_rows
            running_states = _running_states()
            records, settled = running_work_turn_rows(
                settled_states=ENDED_TURN_STATES, settled_since=ended_since(self.now),
                settled_limit=MAX_ENDED_ROWS_PER_LANE,
            )
        except Exception as exc:
            return [], _source(
                SOURCE_UNAVAILABLE,
                lane=LANE_DURABLE,
                reason="journal_unreadable",
                detail=type(exc).__name__,
            )
        self.running_states = running_states
        for record in records:
            if isinstance(record, dict):
                self.turn_row(record)
        for record in settled:
            if isinstance(record, dict):
                self.turn_row(record, ended=True)
        self.attach_titles()
        answered = self.owner_rows()
        # MUTATION: say ok here and an owner that is running but silent reads as nothing running.
        return self.finish(self.rows), (_source(SOURCE_OK, lane=self.lane) if answered else _source(
            SOURCE_UNAVAILABLE, lane=self.lane, reason="session_owner_silent"))

    def owner_rows(self) -> bool:
        """The turns the session owner runs, in no journal of ours; whether it answered. A chat the journal says is
        running has its row already."""

        from agent_runtime.running_work.running.owner_calls import live_on_the_owner
        from agent_runtime.running_work.running.owner_running import ended_owner_turns, owner_turns, told_apart

        turns, answered = owner_turns()
        told = {row["owner"]["session_id"] for row in self.rows if not row.get("finished_at")}
        turns = [turn for turn in turns if not turn.session_id or turn.session_id not in told]
        over = ended_owner_turns(since=ended_since(self.now), limit=MAX_ENDED_ROWS_PER_LANE)
        turns, ended = told_apart(turns, [turn for turn, *_ in over])
        live = live_on_the_owner(turns)
        for turn in turns:
            self.owner_row(turn, *live.get(turn.admission_id, ()))
        # MUTATION: skip these and test_a_running_work_row's stopped run is gone from the list instead of stopped.
        for turn, (_, outcome, finished) in zip(ended, over):
            self.consider()
            self.rows.append(mark_ended(work_row(
                kind=KIND_CHAT_TURN, stable_id=turn.turn_id,
                label=self.named(turn.instance_id) or turn.instance_id or turn.chat.profile, status=STATUS_UNKNOWN,
                source_lane=LANE_DURABLE, persona_id=turn.persona_id, persona_instance_id=turn.instance_id,
                session_id=turn.session_id, started_at=_iso(turn.started), progress=_progress(available=False),
                extra={"title": bounded_operator_text(turn.title, limit=160), "current_tool": None, "steerable": False,
                       "asked_by": None, "cwd": None, **self.context.workspace(turn.instance_id)}),
                outcome=OUTCOME_BY_DELEGATION_STATE.get(outcome, OUTCOME_FAILED), finished=finished, started=turn.started))
        return answered

    def owner_row(self, turn: Any, live: Any = None, promotable: frozenset[str] = frozenset()) -> None:
        self.consider()
        self.lane, chat = LANE_LIVE, turn.chat
        self.rows.append(work_row(
            kind=KIND_CHAT_TURN,
            stable_id=turn.turn_id,
            label=self.named(turn.instance_id) or turn.instance_id or chat.profile,
            # A turn that waits for a person is not stalled, however long it is quiet.
            status=STATUS_RUNNING if chat.waiting else stall_verdict(chat.idle, in_tool=bool(chat.tool)),
            source_lane=LANE_LIVE,
            persona_id=turn.persona_id,
            persona_instance_id=turn.instance_id,
            session_id=turn.session_id,
            started_at=_iso(turn.started),
            elapsed_seconds=elapsed_seconds(turn.started, now=self.now),
            progress=_progress(in_tool=chat.tool, seconds_since_progress=chat.idle, available=True),
            cancellable=bool(turn.admission_id),
            # The owner takes a steer (``session.steer``) for as long as the turn runs.
            extra={"title": bounded_operator_text(turn.title, limit=160),
                   "current_tool": {"call_id": None, "name": chat.tool, "preview": "", "elapsed_seconds": None,
                                    "timeout_seconds": None, "promotable": False} if chat.tool else None,
                   **({MODEL_ROUTE: turn.route} if turn.route else {}),
                   "steerable": bool(turn.admission_id), "waiting": chat.waiting,
                   "asked_by": None, "cwd": None, **self.context.workspace(turn.instance_id)}))
        if live is not None:
            row = self.rows[-1]
            self.show_live(row, turn.turn_id, live, promotable.__contains__)
            if chat.waiting:
                row["status"] = STATUS_RUNNING
        self.rows[-1].update({"asked_by": None, **self.asked(turn.submission_id)})  # it carries no marker of who asked

    def asked(self, submission_id: str) -> dict[str, Any]:
        """Who asked for a turn the session owner runs, and the request it answers, when another agent did."""

        from agent_runtime.running_work.dispatch.agent_chat_dispatch.local import in_flight_requests, request_of

        kind, _, dispatch_id = submission_id.partition(":")
        if kind == "delivery":
            return {"asked_by": {"kind": ASKED_BY_DELIVERY}}
        request = next((asked for entry in (in_flight_requests() if kind == "dispatch" else ())
                        if (asked := request_of(entry))["dispatch_id"] == dispatch_id), None)
        return {} if request is None else {"asked_by": self.context.agent(*_owner_of(request["sender_root"], memo=self.owners)),
                                           "parent_work_id": work_id_of(KIND_DISPATCH, dispatch_id)}

    def named(self, instance_id: str) -> str:
        if not instance_id:
            return ""
        if instance_id not in self.names:
            from agent_runtime.agents import persona_instance_display_name

            self.names[instance_id] = persona_instance_display_name(instance_id)
        return self.names[instance_id]

    def turn_row(self, record: dict[str, Any], *, ended: bool = False) -> None:
        """One journal record's row; ``ended``: a settled record, kept for the retention window."""

        self.consider()
        turn_id = bounded_operator_text(record.get("turn_id") or record.get("client_message_id"), limit=200)
        if not turn_id:
            self.drop("unidentified_turn", detail="record carries no turn id")
            return
        started_at = bounded_operator_text(record.get("started_at"), limit=80)
        started = parse_iso_utc(started_at)
        state = str(record.get("state") or "")
        instance_id = bounded_operator_text(record.get("persona_instance_id"), limit=200)
        session_id = bounded_operator_text(
            record.get("session_id")
            or record.get("root_chat_session_id")
            or record.get("active_session_id"),
            limit=240,
        )
        # C1h-bis: the persona comes from the shared authority (``_owner_of`` →
        # ``chat_session_owner_persona``), never derived here, per honesty rule
        # 5. The record's OWN ``persona_instance_id`` stays the row's instance —
        # the journal recorded which instance ran this turn, a stronger fact
        # than a re-derivation from the root's current binding — and when the
        # two disagree the persona is left BLANK rather than pairing this turn's
        # instance with another instance's persona.
        owner_persona, owner_instance = _owner_of(session_id, memo=self.owners)
        if instance_id and owner_instance and owner_instance != instance_id:
            owner_persona = ""
        instance = instance_id or owner_instance
        route = record.get(MODEL_ROUTE if ended else ACTIVE_MODEL_ROUTE)
        row = work_row(
            kind=KIND_CHAT_TURN,
            stable_id=turn_id,
            label=self.named(instance) or instance or turn_id,
            # The journal state IS the status: the journal's own in-flight set
            # means a turn is running.
            status=STATUS_RUNNING if state in self.running_states else STATUS_UNKNOWN,
            source_lane=LANE_DURABLE,
            persona_id=owner_persona,
            persona_instance_id=instance,
            session_id=session_id,
            started_at=started_at,
            elapsed_seconds=elapsed_seconds(
                started.timestamp() if started is not None else None, now=self.now
            ),
            progress=_progress(available=False),
            # The conversation's Stop, through ``cancel_work`` (RT-STOP-REACHES-EVERY-RUNNING-REPLY-
            # THROUGH-ONE-SEAM): offered for any reply this process can reach now — never advertised for one
            # it cannot.
            cancellable=not ended and _stoppable_here(turn_id),
            # Whether a steer sent now lands in THIS turn — the steer door's own read, so the client
            # never infers it from the turn's kind or its id (a Work turn takes one, a forged one not).
            extra={"title": "", "current_tool": None,
                   **({MODEL_ROUTE: route} if route else {}),
                   "steerable": not ended and _takes_steer(session_id, record.get("client_message_id")),
                   # D12: who asked and the folder are known only where the turn runs
                   # (``enrich_live``); the workspace is the instance's, read here.
                   "asked_by": None, "cwd": None, **self.context.workspace(instance),
                   **_dispatch_parent(record)},
        )
        self.rows.append(row)
        if ended:
            settled = parse_iso_utc(bounded_operator_text(record.get("updated_at"), limit=80))
            mark_ended(row, outcome=OUTCOME_BY_TURN_STATE.get(state, OUTCOME_LOST),
                       finished=settled.timestamp() if settled is not None else None,
                       started=started.timestamp() if started is not None else None)
        elif state in self.running_states:
            self.enrich_live(row, turn_id)

    def enrich_live(self, row: dict[str, Any], turn_id: str) -> None:
        """The executing process's view of the turn; nothing when it runs elsewhere."""

        try:
            from agent_runtime.chat_turn import live_turn_view

            live = live_turn_view(turn_id)
        except Exception:
            live = None
        if live is not None:
            self.show_live(row, turn_id, live, lambda call_id: _promotable(turn_id, call_id))

    def show_live(self, row: dict[str, Any], turn_id: str, live: Any, promotable: Callable[[str], bool]) -> None:
        """What the process that runs the turn says of it, on its row, and a row for each command it waits on."""

        self.lane = LANE_LIVE
        row["source_lane"] = LANE_LIVE
        current = live.tools[-1] if live.tools else None
        quiet, in_tool = _turn_quiet(live, current)
        row["status"] = stall_verdict(quiet, in_tool=bool(in_tool))
        row["progress"] = _progress(
            api_calls=live.api_calls, in_tool=in_tool, seconds_since_progress=quiet, available=True
        )
        if current is not None:
            row["current_tool"] = {
                "call_id": current.call_id,
                "name": current.tool_name,
                "preview": bounded_operator_text(current.preview, limit=240),
                "elapsed_seconds": int(current.elapsed_seconds),
                "timeout_seconds": current.timeout_seconds,
                # The running card's "Send to background" (``runtime.work.background.promote``).
                "promotable": promotable(current.call_id),
            }
        row["asked_by"] = self.context.asked_by_marker(live.asked_by_marker)
        row["cwd"] = bounded_operator_text(live.workdir, limit=1024) or None
        plan = _plan_progress(live.plan)
        if plan is not None:
            # RT-RUNNING-CHAT-TURN-CARRIES-PLAN-PROGRESS: ``{done, total, current, current_index}``; absent = no plan.
            # D12: and its steps, each with its state (no time per step is kept).
            row["plan"] = {**plan, "items": plan_items(live.plan)}
        for call in live.tools:
            if call.foreground is not None:
                self.foreground_row(row, turn_id, call)

    def foreground_row(self, turn: dict[str, Any], turn_id: str, call: Any) -> None:
        """RW2: the foreground command a live turn is blocked on, as its child."""

        self.consider()
        command = call.foreground
        owner = turn.get("owner") or {}
        timeout = int(command.timeout_seconds) if command.timeout_seconds is not None else call.timeout_seconds
        self.rows.append(
            work_row(
                kind=KIND_TOOL_CALL,
                stable_id=f"{turn_id}:{call.call_id}",
                label=bounded_operator_text(call.command or command.command or call.tool_name, limit=120),
                command=bounded_operator_text(command.command or call.command, limit=400),
                status=stall_verdict(command.seconds_since_output, in_tool=True),
                source_lane=LANE_LIVE,
                pid=command.pid,
                # In-process ownership is the identity proof, as for a live
                # terminal-registry row: this process spawned and waits on it.
                pid_verified=command.pid is not None,
                persona_id=owner.get("persona_id") or "",
                persona_instance_id=owner.get("persona_instance_id") or "",
                session_id=owner.get("session_id") or "",
                started_at=_iso(command.started_at),
                elapsed_seconds=int(command.elapsed_seconds),
                progress=_progress(
                    in_tool=call.tool_name,
                    seconds_since_progress=command.seconds_since_output,
                    available=True,
                ),
                tail_preview=_preview(command.tail, self.accountant),
                # That call's own thread gets the interrupt bit; the turn carries on — see ``cancel_work``.
                cancellable=True,
                extra={
                    "parent_work_id": turn["work_id"],
                    "tool_name": call.tool_name,
                    "tool_call_id": call.call_id,
                    "timeout_seconds": timeout,
                    "seconds_since_output": command.seconds_since_output,
                    "output_chars": command.output_chars,
                },
            )
        )

    def attach_titles(self) -> None:
        turns = [row for row in self.rows if row.get("kind") == KIND_CHAT_TURN]
        sessions = {(row.get("owner") or {}).get("session_id") or "" for row in turns}
        titles = _chat_titles(sessions - {""})
        for row in turns:
            row["title"] = titles.get((row.get("owner") or {}).get("session_id") or "", "")


def root_work(root: str, since: float) -> tuple[float, str | None]:
    """The latest attempt in this goal's lifetime, without the display's retention cutoff. A turn that ended with no
    reply and that no person put down died: ``failed``."""
    from agent_runtime.chat_turn import root_turn_activity

    turns = [turn for turn in root_turn_activity(root) if turn[0] >= since]
    if not turns:
        return since, None
    latest = max(stamp for stamp, _, _ in turns)
    ends = {(state, put_down) for stamp, state, put_down in turns if stamp == latest}
    if len(ends) != 1:
        return latest, "unknown"
    [(state, put_down)] = ends
    if state in _running_states():
        return latest, "running"
    outcome = OUTCOME_BY_TURN_STATE.get(state, "unknown")
    # MUTATION: drop this and a turn whose process died reads unknown, which asks nobody to look.
    return latest, OUTCOME_FAILED if outcome == OUTCOME_STOPPED and not put_down else outcome


def _collect_chat_turns(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The chat-turn lane's collector: one :class:`ChatTurnLane` pass."""

    return ChatTurnLane(now=now, accountant=accountant).collect()
