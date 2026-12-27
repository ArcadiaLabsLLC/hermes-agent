"""The chat turns the session owner runs, with their foreground ``tool_call`` children."""

from __future__ import annotations

from collections.abc import Callable

from agent_runtime.providers import MODEL_ROUTE
from typing import Any
from agent_runtime.vocabulary import ProjectionAccountant
from agent_runtime.running_work.running.vocabulary import OUTCOME_FAILED
from agent_runtime.running_work.running.chat_turn_facts import _plan_progress, _turn_quiet
from agent_runtime.running_work.running.ended import (
    MAX_ENDED_ROWS_PER_LANE,
    OUTCOME_BY_DELEGATION_STATE,
    ended_since,
    mark_ended,
)
from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.running_work.running.lanes_schedule import SENT_AS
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
    KIND_SCHEDULED_TURN,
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


class ChatTurnLane(LanePass):
    """The turns the session owner runs now, and those it ended a while ago; a turn nobody's owner knows is not here.

    RW1/RW2: ``label`` is the agent's display name (the instance id stays ``owner.persona_instance_id``), ``title`` is the
    conversation's, and a running turn carries ``current_tool``, real ``progress`` (api calls, the tool in flight, seconds
    since progress) and a ``running`` / ``stalling`` / ``stalled`` verdict; each foreground command it is blocked on
    becomes a ``tool_call`` child row.

    ``asked`` (``("session_id" | "persona_instance_id", value)``): of the ended turns only this chat's or agent's. An
    ended turn is no other row's child, so the reader of that scope misses none."""

    kind = KIND_CHAT_TURN

    def __init__(self, *, now: float, accountant: ProjectionAccountant | None,
                 asked: tuple[str, str] | None = None) -> None:
        super().__init__(now=now, accountant=accountant)
        self.asked_of = asked
        self.rows: list[dict[str, Any]] = []
        # instance handle -> display name, resolved at most once per pass.
        self.names: dict[str, str] = {}
        self.lane = LANE_DURABLE
        self.context = RowContext()

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        answered = self.owner_rows()
        # MUTATION: say ok here and an owner that is running but silent reads as nothing running.
        return self.finish(self.rows), (_source(SOURCE_OK, lane=self.lane) if answered else _source(
            SOURCE_UNAVAILABLE, lane=self.lane, reason="session_owner_silent"))

    def owner_rows(self) -> bool:
        """The turns the session owner runs; whether it answered."""

        from agent_runtime.running_work.running.owner_calls import live_on_the_owner
        from agent_runtime.running_work.running.owner_running import ended_owner_turns, owner_turns, told_apart

        turns, answered = owner_turns()
        over = ended_owner_turns(since=ended_since(self.now), limit=MAX_ENDED_ROWS_PER_LANE)
        turns, ended = told_apart(turns, [turn for turn, *_ in over])
        live = live_on_the_owner(turns)
        for turn in turns:
            self.owner_row(turn, *live.get(turn.admission_id, ()))
        # MUTATION: skip these and test_a_running_work_row's stopped run is gone from the list instead of stopped.
        for turn, (_, outcome, finished) in zip(ended, over):
            if self.asked_of and {"session_id": turn.session_id, "persona_instance_id": turn.instance_id}[
                    self.asked_of[0]] != self.asked_of[1]:
                continue  # its agent's name and workspace are files to read, for a row nobody asked for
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
        self.rows[-1][SENT_AS] = work_id_of(KIND_SCHEDULED_TURN, f"{turn.session_id}/{turn.submission_id}")

    def asked(self, submission_id: str) -> dict[str, Any]:
        """Who asked for a turn the session owner runs, and the request it answers, when another agent did."""

        from agent_runtime.agent_requests import in_flight_requests, request_of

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


def _collect_chat_turns(
    *, now: float, accountant: ProjectionAccountant | None, asked: tuple[str, str] | None = None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The chat-turn lane's collector: one :class:`ChatTurnLane` pass."""

    return ChatTurnLane(now=now, accountant=accountant, asked=asked).collect()
