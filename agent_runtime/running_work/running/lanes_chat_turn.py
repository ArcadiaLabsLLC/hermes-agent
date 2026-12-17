"""The in-flight mission-chat turn lane (live: with its foreground
``tool_call`` children)."""

from __future__ import annotations

from agent_runtime.providers import ACTIVE_MODEL_ROUTE, MODEL_ROUTE
from collections.abc import Mapping
from typing import Any
from agent_runtime.vocabulary import parse_iso_utc
from agent_runtime.vocabulary import ProjectionAccountant
from agent_runtime.running_work.running.builds.vocabulary import OUTCOME_LOST
from agent_runtime.running_work.running.chat_turn_facts import (
    _chat_titles,
    _checking_runs,
    _dispatch_parent,
    _plan_progress,
    _promotable,
    _run_pass,
    _takes_steer,
    _turn_quiet,
)
from agent_runtime.running_work.running.ended import (
    ENDED_TURN_STATES,
    MAX_ENDED_ROWS_PER_LANE,
    OUTCOME_BY_TURN_STATE,
    ended_since,
    mark_ended,
)
from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.running_work.running.row_context import RowContext, plan_items
from agent_runtime.running_work.running.rows import (
    LanePass,
    _iso,
    _preview,
    _progress,
    _source,
    _stale_thresholds,
    bounded_operator_text,
    elapsed_seconds,
    work_row,
)
from agent_runtime.running_work.running.vocabulary import (
    CHECKING_TITLE,
    PHASE_CHECKING,
    KIND_CHAT_TURN,
    KIND_TOOL_CALL,
    LANE_DURABLE,
    LANE_LIVE,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    STATUS_RUNNING,
    STATUS_STALLED,
    STATUS_STALLING,
    STATUS_UNKNOWN,
    STALLING_FRACTION,
)

__layer__ = "lanes"
__all__ = ["ChatTurnLane"]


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
        self.idle_stale, self.in_tool_stale = _stale_thresholds()
        self.running_states: frozenset[str] = frozenset()
        self.context = RowContext()

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        try:
            from agent_runtime.chat_turn import running_work_turn_rows
            from agent_runtime.chat_turn import INFLIGHT_TURN_STATES, TURN_STATE_OUTCOME_UNKNOWN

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
        self.running_states = frozenset(INFLIGHT_TURN_STATES - {TURN_STATE_OUTCOME_UNKNOWN})
        for record in records:
            if isinstance(record, dict):
                self.turn_row(record)
        for record in settled:
            if isinstance(record, dict):
                self.turn_row(record, ended=True)
        for bound in _checking_runs():
            self.checking_row(bound)
        self.attach_titles()
        return self.finish(self.rows), _source(SOURCE_OK, lane=self.lane)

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
        # A pass of an UNTIL_DONE Work run says which pass it is, and its Stop (``runtime.work.cancel``)
        # ends the whole run (RT-WORK-CLAIM-RUNS-UNTIL-DONE); any other chat turn is unchanged.
        run_pass = {} if ended else _run_pass(session_id, record.get("client_message_id"))
        route = record.get(MODEL_ROUTE if ended else ACTIVE_MODEL_ROUTE)
        row = work_row(
            kind=KIND_CHAT_TURN,
            stable_id=turn_id,
            label=self.named(instance) or instance or turn_id,
            # The journal state IS the status: the journal's own in-flight set
            # means a turn is running, EXCEPT ``outcome_unknown`` — the provider
            # outcome was never observed, which is exactly the shared
            # ``unknown`` and must not be dressed up as running.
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
            # THROUGH-ONE-SEAM): offered for a Work pass (it ends the run) and for any reply this
            # process can reach now — never advertised for one it cannot.
            cancellable=bool(run_pass) or (not ended and _stoppable_here(turn_id)),
            # Whether a steer sent now lands in THIS turn — the steer door's own read, so the client
            # never infers it from the turn's kind or its id (a Work turn takes one, a forged one not).
            extra={"title": "", "current_tool": None, **run_pass,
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

    def checking_row(self, bound: Any) -> None:
        """An until-done run checking a pass that ended: it holds its chat, so it is listed as running.

        No turn is in the journal then — the pass ended and the next is not queued — yet the pass's queue
        entry holds the root while the goal judge's model call runs (``goal_turns._checked``), and a message
        sent meanwhile waits behind it. Listed as the run's pass (``work_request`` / ``goal``, the same Stop
        that ends the whole run), titled for what it does, taking no steer: there is no turn to steer
        (RT-CHAT-HELD-BETWEEN-UNTIL-DONE-PASSES-LISTS-NOTHING-RUNNING).
        """

        self.consider()
        args = bound.turn_args if isinstance(bound.turn_args, Mapping) else {}
        session_id = bounded_operator_text(bound.root_session_id, limit=240)
        owner_persona, owner_instance = _owner_of(session_id, memo=self.owners)
        instance = bounded_operator_text(args.get("persona_instance_id"), limit=200) or owner_instance
        from agent_runtime.chat_turn import MAX_PASSES

        self.rows.append(work_row(
            kind=KIND_CHAT_TURN,
            stable_id=bounded_operator_text(bound.cmid, limit=200),
            label=self.named(instance) or instance or session_id,
            status=STATUS_RUNNING,
            source_lane=LANE_DURABLE,
            persona_id=owner_persona,
            persona_instance_id=instance,
            session_id=session_id,
            started_at=_iso(bound.checking_since),
            elapsed_seconds=elapsed_seconds(bound.checking_since, now=self.now),
            progress=_progress(available=False),
            cancellable=True,
            extra={"title": CHECKING_TITLE, "current_tool": None, "phase": PHASE_CHECKING,
                   "work_request": bound.request_id,
                   "goal": {"pass": bound.turns + 1, "max_passes": MAX_PASSES}, "steerable": False},
        ))

    def enrich_live(self, row: dict[str, Any], turn_id: str) -> None:
        """The executing process's view of the turn; nothing when it runs elsewhere."""

        try:
            from agent_runtime.chat_turn import live_turn_view

            live = live_turn_view(turn_id)
        except Exception:
            live = None
        if live is None:
            return
        self.lane = LANE_LIVE
        row["source_lane"] = LANE_LIVE
        current = live.tools[-1] if live.tools else None
        quiet, in_tool = _turn_quiet(live, current)
        row["status"] = self.verdict(quiet, in_tool=bool(in_tool))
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
                "promotable": _promotable(turn_id, current.call_id),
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

    def verdict(self, quiet: float | None, *, in_tool: bool) -> str:
        """``running`` / ``stalling`` / ``stalled`` from quiet seconds, on the
        delegation monitor's own thresholds (one authority)."""

        if quiet is None:
            return STATUS_RUNNING
        threshold = self.in_tool_stale if in_tool else self.idle_stale
        if quiet >= threshold:
            return STATUS_STALLED
        if quiet >= threshold * STALLING_FRACTION:
            return STATUS_STALLING
        return STATUS_RUNNING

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
                status=self.verdict(command.seconds_since_output, in_tool=True),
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
    """The latest attempt in this goal's lifetime, without the display's retention cutoff."""
    from agent_runtime.chat_turn import (
        INFLIGHT_TURN_STATES, TURN_STATE_NATIVE_COMMITTED, TURN_STATE_OUTCOME_UNKNOWN, chat_goal, root_turn_activity,
    )

    bound = chat_goal.binding(root, strict=True)
    turns = [(stamp, state) for stamp, state in root_turn_activity(root) if stamp >= since]
    if bound and bound.checking_since and bound.checking_since >= since:
        return bound.checking_since, "running"
    if not turns:
        return since, None
    latest = max(stamp for stamp, _ in turns)
    states = {state for stamp, state in turns if stamp == latest}
    if len(states) != 1:
        return latest, "unknown"
    state = states.pop()
    if state == TURN_STATE_NATIVE_COMMITTED:
        return latest, "finalizing"
    if state == TURN_STATE_OUTCOME_UNKNOWN:
        return latest, "unknown"
    if state in INFLIGHT_TURN_STATES:
        return latest, "running"
    return latest, OUTCOME_BY_TURN_STATE.get(state, "unknown")


def _collect_chat_turns(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The chat-turn lane's collector: one :class:`ChatTurnLane` pass."""

    return ChatTurnLane(now=now, accountant=accountant).collect()
