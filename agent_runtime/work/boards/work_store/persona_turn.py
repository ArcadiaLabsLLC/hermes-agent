"""``PersonaTurnExecutor`` — a claimed row runs as one chat turn of the claiming persona instance.

Work plan ``work-on-markdown-2026-10-18.md`` §6.3 (W3), behind the dispatcher plan's §2.2 contract
(``executor.py``). ``start`` never runs a turn itself: it ENQUEUES the brief on the instance's chat
root through the busy-root send queue (``chat_root_send_queue.enqueue``) and wakes the serve's
queued-send runner, so the runner's idle-root gate is the hold-until-idle rule and the turn runs
through the mission-chat door exactly as a queued operator send does. The entry carries its origin
(``{"work": <request_id>, "rows": [...]}``), so when the runner settles it (``RunnerPolicy.on_settle``
→ :meth:`PersonaTurnExecutor.settled`) the run and its rows are known even after a restart.

A claimed row's turn (its origin names the workspace, ``WORKSPACE_ORIGIN_KEY``) reports to nobody: the agent
marks its own row with its row tool (owner ruling 2026-12-20). A batch lane's ending is the LAST fenced
``work_report`` block of the reply (:func:`parse_work_report`); no block, an unknown verdict, or a ``blocked``
with no question is ``FAILED``. ``stop`` removes a send that has not begun and waits on a running turn (RULED
on ``RT-DISPATCH-B2-BATCH``).

``goal_mode=UNTIL_DONE`` (dispatcher B3): ``start`` sets the row's goal on the root (``goal_turns.arm``) and
queues the first turn; upstream's goal manager judges each turn and sends the next until its gates and judge
end it.

A settle is routed by its origin's KIND through one table (:class:`OriginKind`, RT-SEND-ORIGIN-KIND-TABLE,
p10-messaging §3 M3): ``work`` reports the run, and a lane registers its own kind
(:meth:`PersonaTurnExecutor.register_origin_listener`; the messaging bridge's ``messaging``).
Pinned by ``tests/agent_runtime/work_store/test_origin_listener_table.py`` and
``tests/agent_runtime/messaging/test_bridge_inbound.py``.

``Assignment.skills`` (a row's ``skills:`` segment, p10-work S1): before anything is armed or queued the
skills are queued for the run's turn on the root (``chats.sessions.queue_skill.queue_skills_next_turn``, the
``runtime.chat.queue_skill`` row); one unloadable skill refuses the run ``skills_not_loadable`` with nothing
enqueued.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import SimpleNamespace
from typing import Any, NamedTuple

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.install_roots import roots
from agent_runtime.chat_turn import TERMINAL_TURN_STATES, mission_chat_turn_record, outcome_from_payload
from agent_runtime.chat_turn import RUN_WORKDIR_ARG
from agent_runtime.work.boards.work_store import goal_turns
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store.executor import (
    OPERATOR_STOP_REASON, REPEATS_ORIGIN_KEY, WORKSPACE_ORIGIN_KEY, Assignment, Brief, ExecutorKind, GoalMode, Outcome,
    RowEnding, Run, RunStatus, StopReason, Verdict,
)
from agent_runtime.work.boards.work_store.grammar import RowRef
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
logger = logging.getLogger(__name__)
__all__ = ["BRIEF_MAX_LINES", "ORIGIN_KIND_KEY", "REPORT_CLOSING", "REPORT_INFO", "ROW_TOOL_CLOSING", "LiveRun", "OriginKind", "OriginListener",
           "PersonaTurnExecutor", "live_runs", "Queued", "origin_kind", "parse_work_report", "render_brief", "instance_runs_here"]

REPORT_INFO = "work_report"
BRIEF_MAX_LINES = 40
_REPORT_FENCE = re.compile(r"^[ \t]*```[ \t]*work_report[ \t]*\r?\n(.*?)^[ \t]*```", re.MULTILINE | re.DOTALL)
_VERDICTS = {"done": Verdict.DONE, "blocked": Verdict.BLOCKED, "stopped": Verdict.STOPPED}
_REPORT_TAIL = 4000
#: The closing of a claimed row's brief: the agent marks its own row (owner ruling 2026-12-20, ``boards.row_tool``);
#: nothing reads its reply for an ending.
ROW_TOOL_CLOSING = (
    "",
    "When you finish, mark the row yourself with the `work_row` tool: `done` with a one-line result;",
    "`set_status` with `DECISION: <the one question for the owner> · Recommend: <your answer>` and then",
    "`release` when you need the owner; `release` with a status such as `DEFERRED: <why>` when you stop.",
)
#: The closing of a batch lane's brief: the batch dispatcher writes its rows' endings from this block.
REPORT_CLOSING = (
    "",
    f"When you finish, END your reply with a fenced code block whose info string is `{REPORT_INFO}`:",
    f"```{REPORT_INFO}",
    "verdict: done | blocked | stopped",
    "result: <one line: what you did, or why you stopped>",
    "question: <blocked only: the one question for the owner>",
    "recommend: <blocked only: the answer you recommend>",
    "```",
)


def parse_work_report(reply: str) -> RowEnding | None:
    """The ending the LAST fenced ``work_report`` block carries, or None when it is unreadable."""

    blocks = _REPORT_FENCE.findall(str(reply or ""))
    if not blocks:
        return None
    fields: dict[str, str] = {}
    for line in blocks[-1].splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip():
            fields[key.strip().lower()] = " ".join(value.split())
    verdict = _VERDICTS.get(fields.get("verdict", "").lower())
    if verdict is None or (verdict is Verdict.BLOCKED and not fields.get("question")):
        return None
    return RowEnding(verdict, result=fields.get("result", ""), question=fields.get("question", ""),
                     recommend=fields.get("recommend", ""), reason=fields.get("reason") or fields.get("result", ""))


def _clip(lines: list[str], budget: int) -> list[str]:
    return lines if len(lines) <= budget else [*lines[:budget - 1], "…"]


def render_brief(a: Assignment, *, closing: tuple[str, ...] = ROW_TOOL_CLOSING) -> str:
    """The turn's message, at most :data:`BRIEF_MAX_LINES` lines: the row(s), the brief, the closing ask.

    ``brief.inputs`` carries the row line(s) verbatim first, then each pointer (the engine builds it so).
    ``closing`` is :data:`ROW_TOOL_CLOSING` for a claimed row's turn, :data:`REPORT_CLOSING` for a batch lane's.
    """

    brief = a.brief
    head = [f"Work assignment: {brief.title}", "", "Rows (slot, note, ID):"]
    head += _clip([f"- {ref.slot} · {ref.note} · {ref.id}" for ref in a.rows], 4)
    body = ["", "Objective:", *_clip([line for line in brief.objective.splitlines() if line.strip()] or
                                     [brief.title], 12)]
    if brief.inputs:
        body += ["", "Inputs:", *_clip([f"- {item}" for item in brief.inputs], 8)]
    if brief.constraints:
        body += ["", "Constraints:", *_clip([f"- {item}" for item in brief.constraints], 3)]
    if brief.acceptance:
        body += ["", f"Done when: {' '.join(brief.acceptance.split())[:500]}"]
    return "\n".join([*head, *body][:BRIEF_MAX_LINES - len(closing)] + list(closing))


class OriginKind(StrEnum):
    """Who a queued send's settle is reported to — the key of :class:`PersonaTurnExecutor`'s listener table."""

    WORK = "work"
    GOAL = "goal"
    MESSAGING = "messaging"


#: The origin field naming its kind. An entry queued before the field existed is read by its legacy shape.
ORIGIN_KIND_KEY = "kind"
#: The executor's own arm; a lane may not register it.
_ROOT_ARMS = frozenset({OriginKind.WORK})

OriginListener = Callable[[send_queue.QueuedSend, int, "dict | None"], None]


def origin_kind(origin: Any) -> OriginKind:
    """The settle's kind: the origin's own ``kind``, else (an entry queued before it) ``work`` when a Work
    request names it and ``goal`` for any other origin — an operator send, a scheduled prompt."""

    if not isinstance(origin, Mapping):
        return OriginKind.GOAL
    try:
        return OriginKind(origin.get(ORIGIN_KIND_KEY))
    except ValueError:
        return OriginKind.WORK if origin.get("work") else OriginKind.GOAL


class Queued(NamedTuple):
    """What :meth:`PersonaTurnExecutor.queue_inbound` did: the run, its 1-based place on the root (0 once
    settled), and whether it converged on an entry or a settle that already existed."""

    run: Run
    position: int
    replay: bool


def _norm(value: Any) -> str:
    return os.path.normcase(os.path.abspath(str(value)))


def instance_runs_here(runtime_root: str) -> bool:
    """The instance lives in THIS runtime's store (an instance of another machine is not runnable here)."""

    return bool(str(runtime_root or "").strip()) and _norm(runtime_root) == _norm(roots.store_root())


def _ended(root: str, cmid: str) -> bool:
    """The turn ``cmid`` ran on ``root`` and ended, as its journal record says."""

    record = mission_chat_turn_record(session_id=root, client_message_id=cmid)
    return isinstance(record, dict) and record.get("state") in TERMINAL_TURN_STATES


def _run_id(root: str, cmid: str) -> str:
    return f"{root}/{cmid}"


class PersonaTurnExecutor:
    """One chat turn per assignment, queued on the instance's own chat root."""

    kind = ExecutorKind.PERSONA_TURN

    def __init__(
        self,
        *,
        enqueue: Callable[..., Any] = send_queue.enqueue,
        wake: Callable[[], None] | None = None,
        open_chat: Callable[[Any], Any] | None = None,
        instances: Any = None,
        root_of: Callable[..., str | None] | None = None,
        draining: Callable[[], bool] = lambda: False,
        goals: Callable[[str], Any] | None = None,
        queue_skills: Callable[..., dict] | None = None,
    ) -> None:
        self._enqueue = enqueue
        self._wake = wake
        self._open_chat = open_chat
        self._instances = instances
        self._root_of = root_of
        self._draining = draining
        # The chat's goal (upstream's goal manager in the chat's store), set by an until-done row.
        self._goals = goals
        self._queue_skills = queue_skills
        self._callbacks: list[Callable[[Run, Outcome], None]] = []
        self._origin_listeners: dict[OriginKind, OriginListener] = {OriginKind.WORK: self._work_settled}

    # ── the seams, resolved on first use (the serve builds this before the door is bound) ──

    def _store(self) -> Any:
        if self._instances is None:
            from agent_runtime.agents import PersonaInstanceStore

            self._instances = PersonaInstanceStore()
        return self._instances

    def _instance(self, instance_id: str) -> Any | None:
        try:
            return self._store().get(instance_id)
        except Exception:
            return None

    def _root(self, instance: Any) -> str | None:
        if self._root_of is None:
            from agent_runtime.agents import resolve_default_chat_session_id_for_instance

            self._root_of = resolve_default_chat_session_id_for_instance
        return self._root_of(self._store(), persona_id=instance.persona_id, persona_instance_id=instance.id)

    def current_root(self, instance_id: str) -> str | None:
        """The instance's current chat root, or None (no such instance, or no chat yet); never mints."""

        instance = self._instance(instance_id)
        return None if instance is None else self._root(instance)

    def _open(self, instance: Any, request_id: str) -> str:
        from agent_runtime.chats import OpenChatAsk, open_persona_chat

        # No chat root yet (an agent that has never chatted): MINT the instance's own root and select it as its
        # default. An open with no ``session_id`` and no ``new_session`` is refused ("session_id is required
        # unless new_session is true"), so such a lane sat CLAIMED forever (RT-WORK-LANE-NO-CHAT-ROOT-REFUSED).
        ask = OpenChatAsk(
            persona_id=instance.persona_id, persona_instance_id=instance.id, new_session=True,
            idempotency_key=f"work-open-{request_id}", requested_by=f"work:{request_id}",
        )
        _code, payload, _plain = (self._open_chat or open_persona_chat)(ask)
        session = str((payload or {}).get("session_id") or "").strip()
        if not session:
            raise WorkRefused(Reason.PERSONA_UNAVAILABLE, "opening the instance's chat returned no session")
        return session

    # ── the contract ─────────────────────────────────────────────────────

    def can_start(self, a: Assignment) -> Reason | None:
        if self._draining():
            return Reason.DRAIN_BEGUN
        instance = self._instance(a.persona_instance_id)
        if instance is None or not instance_runs_here(getattr(instance, "runtime_root", "")):
            return Reason.PERSONA_UNAVAILABLE
        return None

    def start(self, a: Assignment) -> Run:
        return self.start_from(a, {})

    def start_from(self, a: Assignment, origin: Mapping[str, Any], *, message: str | None = None,
                   workdir: str | None = None) -> Run:
        """:meth:`start`, with ``origin`` added to the queued entry's origin (a scheduled fire names itself there).

        ``message`` replaces the rendered brief and ``workdir`` is the run's own working directory (the
        turn's ``run_workdir``, on top of the persona's ladder): a batch lane's brief and worktree (B5).
        """

        refusal = self.can_start(a)
        if refusal is not None:
            raise WorkRefused(refusal, a.persona_instance_id)
        instance = self._instance(a.persona_instance_id)
        root = self._root(instance) or self._open(instance, a.request_id)
        cmid = f"work-{a.request_id}"
        origin = {**dict(origin), "owner": None, "gateway": False, ORIGIN_KIND_KEY: OriginKind.WORK.value,
                  "work": a.request_id, "rows": [ref.items() for ref in a.rows]}
        if a.skills:
            self._lend(instance, root, a)
        turn = _turn_args(instance, root, cmid, message or render_brief(a), f"work:{a.request_id}")
        if workdir:
            setattr(turn, RUN_WORKDIR_ARG, workdir)
        args = send_queue.persistable_args(turn, origin=origin)
        if a.goal_mode is GoalMode.UNTIL_DONE:
            goal_turns.arm(root, a, **({"goals": self._goals} if self._goals else {}))
        entry, _position, _replay = self._enqueue(root, cmid, args)
        (self._wake or _wake_runner)()
        receipts.emit("work.exec_start", run_id=_run_id(root, cmid), request_id=a.request_id,
                      persona_instance_id=a.persona_instance_id, rows=[ref.id for ref in a.rows],
                      executor=self.kind.value)
        return Run(_run_id(root, cmid), a.request_id, a, root, cmid, entry.queued_at, RunStatus.QUEUED)

    def _lend(self, instance: Any, root: str, a: Assignment) -> None:
        """Queue the assignment's skills for the run's turn; an unloadable one refuses the whole run."""

        if self._queue_skills is None:
            from agent_runtime.chats import queue_skills_next_turn

            self._queue_skills = queue_skills_next_turn
        reply = self._queue_skills(persona_id=instance.persona_id, session_id=root,
                                   persona_instance_id=instance.id, skills=list(a.skills))
        if not reply.get("ok"):
            rejected = dict(reply.get("rejected_skills") or {})
            raise WorkRefused(Reason.SKILLS_NOT_LOADABLE, ", ".join(sorted(rejected)) or str(reply.get("error") or ""),
                              data={"rejected_skills": rejected})

    def queue_prompt(self, persona_instance_id: str, message: str, *, request_id: str,
                     origin: Mapping[str, Any]) -> Run:
        """Queue ``message`` as one turn of the instance's chat root — a scheduled ``PersonaPrompt`` (B4).

        :meth:`queue_inbound` with the scheduler's cmid (``schedule-<request_id>``) and requester; its settle
        reports to no Work run.
        """

        return self.queue_inbound(persona_instance_id, message, request_id=request_id, origin=origin,
                                  cmid_prefix="schedule-", requested_by=f"schedule:{request_id}").run

    def queue_inbound(self, persona_instance_id: str, message: str, *, request_id: str, origin: Mapping[str, Any],
                      cmid_prefix: str, requested_by: str) -> Queued:
        """Queue ``message`` verbatim as one turn of the instance's chat root (p10-messaging §3 M3).

        The same hold-until-idle path as :meth:`start` (the root's send queue, never the door): a busy root
        holds the entry until idle. Idempotent by ``cmid_prefix + request_id``: a re-presented request
        converges on the one queued entry, or on the turn's settle once it ran (``replay`` True, nothing
        queued). The root is the instance's current one, or minted (``open_chat``), at queue time.
        """

        probe = Assignment((), persona_instance_id, Brief(title="", objective=""), request_id)
        refusal = self.can_start(probe)
        if refusal is not None:
            raise WorkRefused(refusal, persona_instance_id)
        instance = self._instance(persona_instance_id)
        root = self._root(instance) or self._open(instance, request_id)
        cmid = f"{cmid_prefix}{request_id}"
        if send_queue.find(root, cmid) is None and _ended(root, cmid):
            return Queued(Run(_run_id(root, cmid), request_id, None, root, cmid, "", RunStatus.SETTLED), 0, True)
        turn = _turn_args(instance, root, cmid, message, requested_by)
        entry, position, replay = self._enqueue(root, cmid, send_queue.persistable_args(turn, origin=origin))
        (self._wake or _wake_runner)()
        return Queued(Run(_run_id(root, cmid), request_id, None, root, cmid, entry.queued_at, RunStatus.QUEUED),
                      int(position), bool(replay))

    def status(self, run_id: str) -> RunStatus:
        root, _sep, cmid = run_id.partition("/")
        if _ended(root, cmid):
            return RunStatus.SETTLED
        entry = send_queue.find(root, cmid)
        if entry is None:
            return RunStatus.STOPPED
        return RunStatus.RUNNING if entry.state == send_queue.STATE_RUNNING else RunStatus.QUEUED

    def stop(self, run_id: str, reason: StopReason) -> dict[str, Any]:
        root, _sep, cmid = run_id.partition("/")
        entry = send_queue.find(root, cmid)
        stopped = entry is not None and entry.state == send_queue.STATE_QUEUED and send_queue.remove(root, cmid)
        detail = "" if stopped else "the turn ends on its own"
        return receipts.emit("work.exec_stop", run_id=run_id, reason=StopReason(reason).value, stopped=bool(stopped),
                             detail=detail)

    def on_settle(self, cb: Callable[[Run, Outcome], None]) -> None:
        """Add a listener: the batch dispatcher (B2) hears every reported settle and ignores a run it did not
        start (by ``BATCH-`` id)."""

        if cb not in self._callbacks:
            self._callbacks.append(cb)

    def register_origin_listener(self, kind: OriginKind, cb: OriginListener) -> None:
        """Route the settles whose origin is ``kind`` to ``cb(entry, exit_code, payload)`` (one per kind)."""

        kind = OriginKind(kind)
        if kind in _ROOT_ARMS:
            raise ValueError(f"the {kind.value} arm is the executor's own")
        self._origin_listeners[kind] = cb

    def unregister_origin_listener(self, kind: OriginKind) -> None:
        if OriginKind(kind) not in _ROOT_ARMS:
            self._origin_listeners.pop(OriginKind(kind), None)

    # ── the runner's hook ────────────────────────────────────────────────

    def settled(self, entry: send_queue.QueuedSend, exit_code: int, payload: dict | None) -> None:
        """``RunnerPolicy.on_settle``: a queued send ended; the listener of its origin's kind hears it (a kind
        nobody registered, an operator's own send, is upstream's chat goal's alone)."""

        kind = origin_kind(entry.args.get(send_queue.ORIGIN_ARG))
        listener = self._origin_listeners.get(kind)
        if listener is None:
            return
        if kind in _ROOT_ARMS:
            listener(entry, exit_code, payload)
            return
        try:
            listener(entry, exit_code, payload)
        except Exception:
            logger.warning("the %s settle listener failed on %s", kind.value, entry.client_message_id, exc_info=True)

    def _work_settled(self, entry: send_queue.QueuedSend, exit_code: int, payload: dict | None) -> None:
        origin = entry.args.get(send_queue.ORIGIN_ARG) or {}
        if origin.get(WORKSPACE_ORIGIN_KEY):
            # A claimed row's turn: the agent marked its row itself; no listener reads an ending from the reply.
            return
        rows = tuple(ref for ref in map(RowRef.of, origin.get("rows") or []) if ref is not None)
        self._report(str(origin.get("work")), entry.root_session_id, entry.client_message_id, entry.queued_at, rows,
                     outcome_of(exit_code, payload, rows))

    def _report(self, request_id: str, root: str, cmid: str, queued_at: str, rows: tuple[RowRef, ...],
                outcome: Outcome) -> None:
        if not self._callbacks:
            return
        run = Run(_run_id(root, cmid), request_id, None, root, cmid, queued_at, RunStatus.SETTLED)
        receipts.emit("work.exec_settle", run_id=run.run_id, request_id=run.request_id, rows=[r.id for r in rows],
                      executor=self.kind.value, verdict=outcome.verdict.value, tool_calls=outcome.tool_calls)
        for callback in list(self._callbacks):
            try:
                callback(run, outcome)
            except Exception:
                logger.warning("a settle listener failed on %s", run.request_id, exc_info=True)


def outcome_of(exit_code: int, payload: dict | None, rows: tuple[RowRef, ...]) -> Outcome:
    """The run's outcome: the reply's ``work_report`` ending, else ``STOPPED`` for a turn the operator
    stopped (the settle's ``stopped: true``), else ``FAILED`` with what the turn said.

    A turn that ended on its time budget without a report is ``FAILED`` with ``cause=out_of_time``
    (RT-WORK-TURN-OUT-OF-TIME-READS-FAILED); a checkpoint reply that DID report is believed.
    """

    reply = str((payload or {}).get("reply") or "")
    ending = parse_work_report(reply)
    if ending is None and (payload or {}).get("stopped") is True:
        # The operator stopped the turn itself (Activity, the chat's Stop): the same ending the board's
        # Stop writes once its turn ends — released ``DEFERRED: stopped — operator stop``, never a
        # failure that asks for a plan (RT-TWO-STOPS-ONE-RUNNING-TASK). A report it got out still wins.
        ending = RowEnding(Verdict.STOPPED, reason=OPERATOR_STOP_REASON)
    # MUTATION: drop this line and test_persona_turn's "a turn that ran out of time says so" reddens.
    ending = ending or goal_turns.out_of_time_ending(payload)
    if ending is None:
        refusal = outcome_from_payload(payload).refusal_class
        detail = f"the turn ended {refusal}" if refusal else f"no readable {REPORT_INFO} block (exit {exit_code})"
        ending = RowEnding(Verdict.FAILED, reason=detail)
    return Outcome(ending.verdict, {ref: ending for ref in rows}, report=reply[-_REPORT_TAIL:])


@dataclass(frozen=True)
class LiveRun:
    """One claimed row's run as the chat holds it: a queued or running Work turn."""

    workspace_id: str
    request_id: str
    rows: tuple[RowRef, ...]
    root_session_id: str
    client_message_id: str
    repeats: bool = False

    @property
    def run_id(self) -> str:
        return f"{self.root_session_id}/{self.client_message_id}"


def _rows(raw: Any) -> tuple[RowRef, ...]:
    return tuple(ref for ref in map(RowRef.of, raw or []) if ref is not None)


def live_runs() -> list[LiveRun]:
    """Every claimed row's run alive on this machine, read where it lives: the send queue's Work entries. A batch
    lane's turns name no workspace here and are not row runs."""

    found: dict[str, LiveRun] = {}
    for entry in send_queue.entries_from(WORKSPACE_ORIGIN_KEY):
        origin = entry.args.get(send_queue.ORIGIN_ARG) or {}
        request = str(origin.get("work") or "")
        if request:
            found.setdefault(request, LiveRun(str(origin[WORKSPACE_ORIGIN_KEY]), request, _rows(origin.get("rows")),
                                              entry.root_session_id, entry.client_message_id,
                                              bool(origin.get(REPEATS_ORIGIN_KEY))))
    return list(found.values())


def _wake_runner() -> None:
    from agent_runtime.chat_turn import wake_queued_send_runner

    wake_queued_send_runner()


def _turn_args(instance: Any, root: str, cmid: str, message: str, requested_by: str) -> SimpleNamespace:
    """The namespace ``delivery_turn.forge_delivery_turn`` builds, carrying ``message``, on the lane
    default wall budget for an unattended turn."""

    from agent_runtime.store import mission_chat_default_max_seconds

    return SimpleNamespace(
        persona_id=instance.persona_id, persona_instance_id=instance.id, session_id=root, clarify_token=None,
        new_session=False, task_id=None, goal_id=None, title=None, message=message, provider=None,
        model=None, use_agent_default=False, surface_prompt="", intent_hint="chat",
        requested_by=requested_by, client_message_id=cmid, stream=False,
        max_seconds=float(mission_chat_default_max_seconds()), json=True, requested_by_session=root,
        relay_chain=[], relay_deadline_epoch=None,
    )
