"""A claimed row's turn: one queued chat turn of the claiming agent (work plan §6.3, W3).

``PersonaTurnExecutor.start_from`` never runs a turn itself: it renders the row's brief and queues it on the agent's
chat root through ``chat_turn.queue_turn``, the one start a row, a scheduled prompt and a messaging inbound share
(RT-END-ROW-TURNS-BECOME-ONE-QUEUE-TURN). The agent marks its own row with its row tool (owner ruling 2026-12-20);
nothing reads an ending back. A row's run is read where the chat holds it (:func:`live_runs`).

``goal_mode=UNTIL_DONE``: the row's goal is set on the root (``goal_turns.arm``) before the first turn is queued;
upstream's goal manager judges each turn and sends the next until its gates and judge end it.

``Assignment.skills`` (a row's ``skills:`` segment, p10-work S1): before anything is armed or queued the skills are
queued for the run's turn on the root (``chats.queue_skills_next_turn``); one unloadable skill refuses the run
``skills_not_loadable`` with nothing enqueued.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.chat_turn import queue_turn
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store import goal_turns
from agent_runtime.work.boards.work_store.executor import REPEATS_ORIGIN_KEY, WORKSPACE_ORIGIN_KEY, Assignment, GoalMode
from agent_runtime.work.boards.work_store.grammar import RowRef
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["BRIEF_MAX_LINES", "ROW_TOOL_CLOSING", "LiveRun", "PersonaTurnExecutor", "live_runs", "render_brief"]

BRIEF_MAX_LINES = 40
#: The closing of a claimed row's brief: the agent marks its own row (owner ruling 2026-12-20, ``boards.row_tool``);
#: nothing reads its reply for an ending.
ROW_TOOL_CLOSING = (
    "",
    "When you finish, mark the row yourself with the `work_row` tool: `done` with a one-line result;",
    "`set_status` with `DECISION: <the one question for the owner> · Recommend: <your answer>` and then",
    "`release` when you need the owner; `release` with a status such as `DEFERRED: <why>` when you stop.",
)


def _clip(lines: list[str], budget: int) -> list[str]:
    return lines if len(lines) <= budget else [*lines[:budget - 1], "…"]


def render_brief(a: Assignment) -> str:
    """The turn's message, at most :data:`BRIEF_MAX_LINES` lines: the row(s), the brief, the row tool ask.

    ``brief.inputs`` carries the row line(s) verbatim first, then each pointer (the engine builds it so).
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
    return "\n".join([*head, *body][:BRIEF_MAX_LINES - len(ROW_TOOL_CLOSING)] + list(ROW_TOOL_CLOSING))


class PersonaTurnExecutor:
    """Queues an agent's turns on its own chat root: a claimed row's, a scheduled prompt's, a messaging inbound's."""

    def __init__(self, *, draining: Callable[[], bool] = lambda: False, instances: Any = None,
                 open_chat: Callable[[Any], Any] | None = None, goals: Callable[[str], Any] | None = None,
                 queue_skills: Callable[..., dict] | None = None) -> None:
        self._draining = draining
        self._instances = instances
        self._open_chat = open_chat
        # The chat's goal (upstream's goal manager in the chat's store), set by an until-done row.
        self._goals = goals
        self._queue_skills = queue_skills

    def _instance(self, instance_id: str) -> Any | None:
        """The agent, when it lives in THIS runtime's store; None for a missing one or one of another machine."""

        from agent_runtime import agents

        if self._instances is None:
            self._instances = agents.PersonaInstanceStore()
        try:
            instance = self._instances.get(instance_id)
        except Exception:
            return None
        return instance if agents.instance_runs_here(getattr(instance, "runtime_root", "")) else None

    def _root(self, instance: Any, key: str) -> str:
        """The agent's current chat root, else one MINTED and selected as its default (an agent that never chatted:
        RT-WORK-LANE-NO-CHAT-ROOT-REFUSED)."""

        from agent_runtime.agents import resolve_default_chat_session_id_for_instance
        from agent_runtime.chats import OpenChatAsk, open_persona_chat

        root = resolve_default_chat_session_id_for_instance(self._instances, persona_id=instance.persona_id,
                                                            persona_instance_id=instance.id)
        if root:
            return root
        ask = OpenChatAsk(persona_id=instance.persona_id, persona_instance_id=instance.id, new_session=True,
                          idempotency_key=f"work-open-{key}", requested_by=f"work:{key}")
        _code, payload, _plain = (self._open_chat or open_persona_chat)(ask)
        session = str((payload or {}).get("session_id") or "").strip()
        if not session:
            raise WorkRefused(Reason.PERSONA_UNAVAILABLE, "opening the instance's chat returned no session")
        return session

    def can_start(self, persona_instance_id: str) -> Reason | None:
        """The refusal a start would meet, asked before a claim is written: the drain begun, or the agent missing
        or on another machine."""

        if self._draining():
            return Reason.DRAIN_BEGUN
        if self._instance(persona_instance_id) is None:
            return Reason.PERSONA_UNAVAILABLE
        return None

    def _ready(self, persona_instance_id: str, key: str) -> tuple[Any, str]:
        refusal = self.can_start(persona_instance_id)
        if refusal is not None:
            raise WorkRefused(refusal, persona_instance_id)
        instance = self._instance(persona_instance_id)
        return instance, self._root(instance, key)

    def start_from(self, a: Assignment, origin: Mapping[str, Any], *, workdir: str | None = None) -> Any:
        """Queue the assignment's brief as one turn of its agent's root; ``origin`` is added to the entry's origin
        and ``workdir`` (a batch lane's worktree) is the turn's own working directory."""

        instance, root = self._ready(a.persona_instance_id, a.request_id)
        if a.skills:
            self._lend(instance, root, a)
        if a.goal_mode is GoalMode.UNTIL_DONE:
            goal_turns.arm(root, a, **({"goals": self._goals} if self._goals else {}))
        origin = {**dict(origin), "owner": None, "gateway": False, "kind": "work", "work": a.request_id,
                  "rows": [ref.items() for ref in a.rows]}
        queued = queue_turn(instance.persona_id, instance.id, root, f"work-{a.request_id}", render_brief(a),
                            requested_by=f"work:{a.request_id}", origin=origin, workdir=workdir)
        receipts.emit("work.exec_start", run_id=queued.run_id, request_id=a.request_id,
                      persona_instance_id=a.persona_instance_id, rows=[ref.id for ref in a.rows])
        return queued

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

    def queue_message(self, persona_instance_id: str, message: str, *, request_id: str, origin: Mapping[str, Any],
                      cmid_prefix: str, requested_by: str) -> Any:
        """Queue ``message`` verbatim as one turn of the agent's root (a scheduled prompt, a messaging inbound),
        idempotent by ``cmid_prefix + request_id`` (``queue_turn``)."""

        instance, root = self._ready(persona_instance_id, request_id)
        return queue_turn(instance.persona_id, instance.id, root, f"{cmid_prefix}{request_id}", message,
                          requested_by=requested_by, origin=dict(origin))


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
    """Every claimed row's run alive on this machine, read where it lives: the send queue's Work entries."""

    found: dict[str, LiveRun] = {}
    for entry in send_queue.entries_from(WORKSPACE_ORIGIN_KEY):
        origin = entry.args.get(send_queue.ORIGIN_ARG) or {}
        request = str(origin.get("work") or "")
        if request:
            found.setdefault(request, LiveRun(str(origin[WORKSPACE_ORIGIN_KEY]), request, _rows(origin.get("rows")),
                                              entry.root_session_id, entry.client_message_id,
                                              bool(origin.get(REPEATS_ORIGIN_KEY))))
    return list(found.values())
