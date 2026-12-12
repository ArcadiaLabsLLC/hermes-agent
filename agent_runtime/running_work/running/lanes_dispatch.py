"""The detached-dispatch lane."""

from __future__ import annotations

from typing import Any
from agent_runtime.vocabulary import ProjectionAccountant, same_process
from agent_runtime.running_work.running.builds.vocabulary import OUTCOME_LOST
from agent_runtime.running_work.running.ended import (
    MAX_ENDED_ROWS_PER_LANE,
    OUTCOME_BY_DISPATCH_STATE,
    ended_since,
    mark_ended,
)
from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.running_work.running.row_context import RowContext
from agent_runtime.running_work.running.rows import (
    LanePass,
    _iso,
    _preview,
    _progress,
    _source,
    _store_unreadable,
    bounded_operator_text,
    elapsed_seconds,
    work_row,
)
from agent_runtime.running_work.running.vocabulary import (
    KIND_DISPATCH,
    LANE_DURABLE,
    SOURCE_OK,
    STATUS_ERROR,
    STATUS_RUNNING,
    STATUS_UNKNOWN,
    _MAX_ROWS_PER_SOURCE,
    _UNDELIVERABLE_WINDOW_SECONDS,
)

__layer__ = "lanes"
__all__ = ["DispatchLane"]


class DispatchLane(LanePass):
    """In-flight detached dispatches — durable-only, and honestly so.

    The dispatch store is the whole truth here: a dispatch's row is written
    BEFORE its turn starts and settled when it ends, from whichever process ran
    it, so any lane reads the same answer and no live enrichment exists to add.
    That is unusual among these lanes and it is a property of the store, not an
    omission.

    Owner identity is verified like every other lane — a row whose recorded PID
    is gone is work that cannot still be running, and a recycled number is a
    stranger. The difference from the terminal/delegation lanes is what happens
    next: an orphaned dispatch is NOT lost, because
    ``restore_undelivered_dispatches`` reclassifies it into a deliverable
    ``unknown`` outcome at the next serve boot. So dropping it from the HUD is
    honest — it stopped running — rather than a silent loss.

    Phases: :meth:`read` → :meth:`running_row` per record (a dead owner is
    REPORTED, not dropped) → :meth:`undeliverable_rows` → :meth:`LanePass.finish`.
    """

    kind = KIND_DISPATCH

    def __init__(self, *, now: float, accountant: ProjectionAccountant | None) -> None:
        super().__init__(now=now, accountant=accountant)
        self.collected: list[dict[str, Any]] = []
        # instance handle → operator-facing name, resolved AT MOST ONCE per pass.
        #
        # The label is the only part of a dispatch row an operator actually reads,
        # and it named the target by persona id ("dev: run the suite") while the
        # agent that owns the row is called something else entirely. The memo is what
        # keeps that a projection concern rather than a cost one: this lane is polled,
        # each miss is a small row read, and a burst of dispatches to one teammate
        # must not pay for the same name N times. A resolution that fails is memoized
        # as "" too — a name that cannot be read now will not read on the next row
        # either, and retrying it per row is how a slow store becomes a slow panel.
        self.names: dict[str, str] = {}
        self.context = RowContext()

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        try:
            from agent_runtime.running_work.dispatch import dispatch_store

            rows = dispatch_store.running_dispatches(limit=_MAX_ROWS_PER_SOURCE * 2)
        except Exception as exc:
            return [], _store_unreadable(exc)
        for record in rows:
            self.running_row(record)
        self.undeliverable_rows(dispatch_store)
        self.ended_rows(dispatch_store)
        return self.finish(self.collected), _source(SOURCE_OK, lane=LANE_DURABLE)

    def ended_rows(self, dispatch_store: Any) -> None:
        """Requests that ended inside the retention window, with how they ended (D2); fail-safe."""

        try:
            ended = dispatch_store.settled_dispatches(since=ended_since(self.now), limit=MAX_ENDED_ROWS_PER_LANE)
        except Exception:  # the running rows already collected are still true
            ended = []
        for record in ended:
            row = self.running_row(record)
            if row is None:
                continue
            started, finished = record.get("dispatched_at"), record.get("completed_at")
            mark_ended(row, outcome=OUTCOME_BY_DISPATCH_STATE.get(str(record.get("state") or ""), OUTCOME_LOST),
                       finished=float(finished) if isinstance(finished, (int, float)) else None,
                       started=float(started) if isinstance(started, (int, float)) else None)

    def named(self, record: dict[str, Any]) -> str:
        """The target's display name, else its persona id, else ``""``."""

        from agent_runtime.agents import persona_instance_display_name

        persona = bounded_operator_text(record.get("target_persona"), limit=120)
        handle = bounded_operator_text(record.get("target_instance_id"), limit=200)
        if not handle:
            return persona
        if handle not in self.names:
            # Fail-safe at the source: this returns "" for an absent or
            # unreadable row rather than raising into a projection whose
            # exceptions blank the whole lane.
            self.names[handle] = persona_instance_display_name(handle)
        return self.names[handle] or persona

    def running_row(self, record: Any) -> dict[str, Any] | None:
        if not isinstance(record, dict):
            return None
        dispatch_id = bounded_operator_text(record.get("dispatch_id"), limit=200)
        if not dispatch_id:
            return None
        self.consider()
        pid = record.get("owner_pid")
        verdict = same_process(pid, record.get("owner_started_at"))
        verified = verdict.verified
        # A dead or recycled owner is REPORTED here, not dropped — the one place
        # this lane deliberately differs from the terminal and delegation lanes,
        # and the difference is a property of the store rather than a relaxation
        # of the rule.
        #
        # There, a dead PID means the work is over and nobody is owed anything;
        # dropping the row is the honest end of it. Here, a dead PID means the
        # CHILD PROCESS running a dispatch died while a SENDER IS STILL WAITING
        # for its answer. Hiding it would make the one dispatch most worth
        # looking at — the one that just died — the only invisible one, and to an
        # operator its disappearance reads as "it finished". So it surfaces as
        # ``unknown`` with ``pid_verified: false``: something was dispatched, its
        # process is gone, and nothing has settled it yet. The periodic orphan
        # sweep converts it into a deliverable ``unknown`` completion within its
        # cadence, and the row then leaves this projection because it is no
        # longer running work.
        orphaned = verdict.gone
        started = record.get("dispatched_at")
        target = bounded_operator_text(record.get("target_persona"), limit=120)
        # The LABEL names the teammate the way the operator does; ``persona_id``
        # below keeps the machine identity. Two fields, two audiences — putting a
        # display name in ``persona_id`` would be a lie a consumer could route on.
        named = self.named(record) or target
        label = bounded_operator_text(record.get("title"), limit=160) or (
            f"{named}: {bounded_operator_text(record.get('ask'), limit=120)}" if named else dispatch_id
        )
        self.collected.append(
            work_row(
                kind=KIND_DISPATCH,
                stable_id=dispatch_id,
                label=label,
                status=STATUS_RUNNING if (verified and not orphaned) else STATUS_UNKNOWN,
                source_lane=LANE_DURABLE,
                pid=pid,
                pid_verified=verified and not orphaned,
                persona_id=target,
                persona_instance_id=bounded_operator_text(record.get("target_instance_id"), limit=200),
                # The SENDER's chat root: the thread the answer is owed to, and
                # the row an operator would click through to.
                session_id=bounded_operator_text(record.get("sender_session_id"), limit=240),
                started_at=_iso(started),
                elapsed_seconds=elapsed_seconds(
                    float(started) if isinstance(started, (int, float)) else None, now=self.now
                ),
                # The target's turn owns its own progress signal; none of it
                # survives to this store, so say so rather than emit zeros.
                progress=_progress(available=False),
                tail_preview=_preview(record.get("ask"), self.accountant),
                # Stop is ``surface._cancel_dispatch`` → ``request_cancel``: the
                # supervisor tree-kills the child and settles the row and the
                # sender's delivery; a row another process supervises gets the
                # durable mark its cancel watch acts on; and a row whose process
                # has already ended (this row's ``unknown``) is settled at once.
                # Every one of those answers, so the button keeps its promise —
                # it used to be False here long after that seam landed, which
                # left a dead or running request on the HUD with no way to stop
                # it (MC-RUNNING-NOW-LISTS-LANE-WORK-WHOSE-PROCESS-HAS-ENDED-AND-CANNOT-STOP-IT).
                cancellable=True,
                extra=self.asked_where(record),
            )
        )
        return self.collected[-1]

    def asked_where(self, record: dict[str, Any]) -> dict[str, Any]:
        """D12: the asking agent, the target's workspace (the folder is the child's, unknown here); D8: where it runs."""

        sender_persona, sender_instance = _owner_of(record.get("sender_session_id"), memo=self.owners)
        return {
            "asked_by": self.context.agent(record.get("sender_persona_id") or sender_persona, sender_instance),
            "cwd": None,
            **self.context.workspace(record.get("target_instance_id")),
            # Where the request runs (plan agent-request-runs-on-its-targets-own-serve D8): the target's
            # address as the send routed it, and the paired machine's name; None when unknown or here.
            # MUTATION: drop target_machine_name here and
            # test_running_work_names_where_each_agent_request_runs reddens.
            "target_address": bounded_operator_text(record.get("target_address"), limit=400) or None,
            "target_machine_name": bounded_operator_text(record.get("target_machine_name"), limit=120) or None,
        }

    def undeliverable_rows(self, dispatch_store: Any) -> None:
        # UNDELIVERABLE completions ride this lane too, and they are the reason it
        # is not purely "running" work.
        #
        # Three paths abandon a finished dispatch without ever forging a delivery
        # turn — no sender session, an unresolvable sender, and the attempt cap —
        # and all three used to leave nothing behind but an EventLog row that no
        # consumer reads. So an agent asked for work, the work RAN, an answer came
        # back, and then the answer was discarded in silence: no delivery, no
        # notification, and a HUD that says everything is fine. Surfacing them here
        # is the cheapest honest fix, because this is already the surface an
        # operator looks at to ask "what is my machine doing about that request".
        #
        # They are `error`, not `unknown`: nothing here is uncertain. We know the
        # dispatch settled, and we know its answer will never be delivered.
        try:
            dropped = dispatch_store.undeliverable_dispatches(
                limit=_MAX_ROWS_PER_SOURCE,
                since=self.now - _UNDELIVERABLE_WINDOW_SECONDS,
            )
        except Exception:
            # A read that fails here must not take the whole lane down with it — the
            # running rows above are already collected and are still true.
            dropped = []
        for record in dropped:
            self.undeliverable_row(record)

    def undeliverable_row(self, record: Any) -> None:
        if not isinstance(record, dict):
            return
        dispatch_id = bounded_operator_text(record.get("dispatch_id"), limit=200)
        if not dispatch_id:
            return
        self.consider()
        target = bounded_operator_text(record.get("target_persona"), limit=120)
        named = self.named(record) or target
        reason = bounded_operator_text(record.get("delivery_error"), limit=160) or "undelivered"
        settled = record.get("completed_at") or record.get("updated_at")
        self.collected.append(
            work_row(
                kind=KIND_DISPATCH,
                stable_id=dispatch_id,
                label=(
                    f"undelivered reply from {named}"
                    if named
                    else f"undelivered reply ({dispatch_id})"
                ),
                status=STATUS_ERROR,
                source_lane=LANE_DURABLE,
                persona_id=target,
                persona_instance_id=bounded_operator_text(
                    record.get("target_instance_id"), limit=200
                ),
                session_id=bounded_operator_text(record.get("sender_session_id"), limit=240),
                started_at=_iso(settled),
                elapsed_seconds=0,
                progress=_progress(available=False),
                # The drop REASON is the whole value of the row: "your answer
                # could not be delivered" is useless without "because".
                tail_preview=_preview(
                    f"delivery abandoned: {reason}", self.accountant
                ),
                cancellable=False,
            )
        )


def _collect_dispatches(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The dispatch lane's collector: one :class:`DispatchLane` pass."""

    return DispatchLane(now=now, accountant=accountant).collect()
