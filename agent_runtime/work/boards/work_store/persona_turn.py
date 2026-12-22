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

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agent_runtime.chat_turn import chat_goal, queue_turn
from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.install_roots import session_owner_chats
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store import goal_turns
from agent_runtime.work.boards.work_store.executor import REPEATS_ORIGIN_KEY, WORKSPACE_ORIGIN_KEY, Assignment, GoalMode
from agent_runtime.work.boards.work_store.grammar import RowRef
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

if TYPE_CHECKING:
    from agent_runtime.chat_turn import AuthorityClient, LentRun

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
        and ``workdir`` (a batch lane's worktree) is the turn's own working directory. An install that chats on the
        session owner sends it there (:meth:`submit_from`)."""

        origin = {**dict(origin), "owner": None, "gateway": False, "kind": "work", "work": a.request_id,
                  "persona_instance_id": a.persona_instance_id,
                  "rows": [ref.items() for ref in a.rows]}
        if session_owner_chats():
            from agent_runtime.chat_turn import AuthorityClient

            return self.submit_from(AuthorityClient(), a, origin, workdir=workdir)
        instance, root = self._ready(a.persona_instance_id, a.request_id)
        if a.skills:
            self._lend(instance, root, a)
        if a.goal_mode is GoalMode.UNTIL_DONE:
            goal_turns.arm(root, a, **({"goals": self._goals} if self._goals else {}))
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
            raise WorkRefused(Reason.SKILLS_NOT_LOADABLE, str(reply.get("error") or ", ".join(sorted(rejected))),
                              data={"rejected_skills": rejected})

    def submit_from(self, client: AuthorityClient, a: Assignment, origin: Mapping[str, Any], *,
                    workdir: str | None = None) -> LentRun:
        """:meth:`start_from` on the session authority: the brief as one lent turn of its agent's home chat,
        under the row's own author."""

        with _answered():
            return self._submit_from(client, a, origin, workdir)

    def _submit_from(self, client: AuthorityClient, a: Assignment, origin: Mapping[str, Any],
                     workdir: str | None) -> LentRun:
        from agent_runtime.chat_turn import LentRun, run_arrived

        author = f"work:{a.request_id}"
        goal = (a.brief.objective or a.brief.title).strip() if a.goal_mode is GoalMode.UNTIL_DONE else None
        # Before the send nothing went out: the outer rule would hold the row a minute for a run nobody was sent.
        with _answered(lost=Reason.UNAVAILABLE):
            home, root = self._ready_on(client, a.persona_instance_id, a.request_id)
            if run_arrived(home, author):  # asked again: the run is the one it already has, and that is over
                return LentRun(root, author, dict(origin), "over")
            skills = self._lent_skills(home, root, a)
            if goal is not None:
                self._set_goal(client, home, root, a, author, goal, origin)
        run = _submit(client, home, root, render_brief(a), author, author, a.brief.title, origin,
                      workdir=workdir, skill_prompt=skills, goal=goal)
        receipts.emit("work.exec_start", run_id=run.run_id, request_id=a.request_id,
                      persona_instance_id=a.persona_instance_id, rows=[ref.id for ref in a.rows])
        return run

    @staticmethod
    def _set_goal(client: AuthorityClient, home: Path, root: str, a: Assignment, submission_id: str, goal: str,
                  origin: Mapping[str, Any]) -> None:
        """Set the run's goal on its chat, noted first: a goal no run came for is dropped by the serve's pass
        (``settle_lent_runs``), and one an earlier run left there is not in this one's way."""

        from agent_runtime.chat_turn import drop_run, note_run, settle_lent_runs

        def asked() -> bool:
            return client.set_goal(home, root, goal, acceptance=a.brief.acceptance, max_turns=chat_goal.MAX_PASSES,
                                   gates=a.brief.tests if a.goal_gates else ())

        for again in (True, False):
            note_run(submission_id, root, dict(origin), home=str(home), goal=goal)
            try:
                if asked():
                    return
            except Exception:
                note_run(submission_id, root, dict(origin), home=str(home), goal=goal, refused=True)
                raise
            drop_run(submission_id)
            # MUTATION: skip this and test_a_run_no_owner_could_take's last claim is refused as busy.
            if again:
                settle_lent_runs(client, lambda _note: None, session_id=root)
        raise WorkRefused(Reason.EXECUTOR_BUSY, f"chat root {root} already works a goal")

    def _ready_on(self, client: AuthorityClient, persona_instance_id: str, key: str) -> tuple[Path, str]:
        """The agent's profile home and its home chat there, an older chat moved in first: nobody may have opened it
        since the switch. An agent whose chat is in no store, or that never chatted, gets one made by the chat's
        owner, stamped as its own and selected as its default."""

        from agent_runtime.agents import resolve_default_chat_session_id_for_instance
        from agent_runtime.chats import ChatNotAdopted, PersonaChatBusyError, adopt_chat, bind_chat

        if (refusal := self.can_start(persona_instance_id)) is not None:
            raise WorkRefused(refusal, persona_instance_id)
        instance = self._instance(persona_instance_id)
        home = self.profile_home(persona_instance_id)
        if home is None:
            raise WorkRefused(Reason.PERSONA_UNAVAILABLE, f"{instance.persona_id} has no profile")
        root = resolve_default_chat_session_id_for_instance(self._instances, persona_id=instance.persona_id,
                                                            persona_instance_id=instance.id)
        try:
            # MUTATION: skip the move and test_an_older_home_chat's scheduled run is refused: its owner has no such chat.
            held = bool(root) and adopt_chat(home, root)
        except (ChatNotAdopted, PersonaChatBusyError) as busy:
            raise WorkRefused(Reason.UNAVAILABLE, f"the agent's older chat is not moved yet: {busy}") from busy
        if not held:
            root = client.create_chat(home, instance.id, title=f"{instance.display_name} chat",
                                      request_id=f"work-open-{key}")
            bind_chat(self._instances, persona_id=instance.persona_id, session_id=root,
                      persona_instance_id=instance.id)
        return home, root

    def profile_home(self, persona_instance_id: str) -> Path | None:
        """The home of the agent's own profile; None when it has none, or is not here."""

        from agent_runtime.agents import agent_home

        instance = self._instance(persona_instance_id)
        return None if instance is None else agent_home(instance.persona_id)

    def submit_from_person(self, client: AuthorityClient, persona_instance_id: str, message: str, *, subject: str,
                           submission_id: str, turn_author: dict[str, Any], origin: Mapping[str, Any],
                           open_chat: Callable[[], str] | None = None) -> tuple[Path, str, dict[str, Any]]:
        """Someone's message from a chat platform on the session authority: ``message`` verbatim as one lent turn of the
        agent's home chat, or of the one ``open_chat`` answers, acting for ``subject`` and nobody else; the chat's home,
        its id and the turn's receipt. ``origin`` says where it came from, for Running Work."""

        from agent_runtime.chat_turn import submit_lent_run

        with _answered():
            if open_chat is None:
                home, root = self._ready_on(client, persona_instance_id, submission_id)
            elif (refusal := self.can_start(persona_instance_id)) is not None:
                raise WorkRefused(refusal, persona_instance_id)
            else:
                home, root = self.profile_home(persona_instance_id), open_chat()
            return home, root, submit_lent_run(client, home, root, message, subject=subject,
                                               submission_id=submission_id, turn_author=turn_author,
                                               origin=dict(origin))

    @staticmethod
    def _lent_skills(home: Path, root: str, a: Assignment) -> str | None:
        if not a.skills:
            return None
        from agent_runtime.chat_turn import lent_skills_prompt
        from agent_runtime.chats import rejected_chat_skills, skills_refusal

        if rejected := rejected_chat_skills(list(a.skills), home):
            raise WorkRefused(Reason.SKILLS_NOT_LOADABLE, skills_refusal(rejected), data={"rejected_skills": rejected})
        try:
            return lent_skills_prompt(home, root, list(a.skills))
        except ValueError as exc:
            raise WorkRefused(Reason.SKILLS_NOT_LOADABLE, str(exc)) from exc

    def submit_message(self, client: AuthorityClient, persona_instance_id: str, message: str, *, key: str,
                       fire_id: str, origin: Mapping[str, Any]) -> LentRun:
        """A schedule's prompt on the session authority: ``message`` verbatim as one lent turn of the agent's home
        chat, one admission per ``fire_id``."""

        with _answered():
            home, root = self._ready_on(client, persona_instance_id, fire_id)
            return _submit(client, home, root, message, f"sched:{fire_id}", f"schedule:{fire_id}", key, origin)

    def queue_message(self, persona_instance_id: str, message: str, *, request_id: str, origin: Mapping[str, Any],
                      cmid_prefix: str, requested_by: str) -> Any:
        """Queue ``message`` verbatim as one turn of the agent's root (a scheduled prompt, a messaging inbound),
        idempotent by ``cmid_prefix + request_id`` (``queue_turn``)."""

        instance, root = self._ready(persona_instance_id, request_id)
        return queue_turn(instance.persona_id, instance.id, root, f"{cmid_prefix}{request_id}", message,
                          requested_by=requested_by, origin=dict(origin))


#: An owner's refusals that pass by themselves: it is stopping, or its store is busy.
_FOR_NOW = frozenset({"runtime_draining", "runtime_retired", "storage_unavailable"})


@contextmanager
def _answered(*, lost: Reason = Reason.UNKNOWN) -> Iterator[None]:
    """The chat owner's failures as ``WorkRefused``. ``work_unavailable`` (nothing was sent) and
    ``work_outcome_unknown`` pass by themselves, and the same request again is the same run; any other is for good.
    ``lost`` is what an answer that never came means here: before the message is sent, that nothing was."""

    from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError, GatewayUnavailableError

    try:
        yield
    except GatewayRPCError as refusal:
        reason = Reason.UNAVAILABLE if str(refusal) in _FOR_NOW else Reason.PERSONA_UNAVAILABLE
        raise WorkRefused(reason, f"the chat's owner refused the turn: {refusal}") from refusal
    except GatewayUnavailableError as down:
        raise WorkRefused(Reason.UNAVAILABLE, f"no chat owner answers: {down}") from down
    except (GatewayClientError, TimeoutError) as silence:
        raise WorkRefused(lost, f"the chat's owner did not answer: {silence}") from silence


def _submit(client: AuthorityClient, home: Path, root: str, message: str, submission_id: str, author_id: str,
            author_name: str, origin: Mapping[str, Any], **lent: Any) -> LentRun:
    """One lent turn as this machine's owner, under an author of its own, so no two sends share a turn."""

    from gateway.owner_identity import host_owner_subject

    from agent_runtime.chat_turn import LentRun, submit_lent_run

    submit_lent_run(client, home, root, message, subject=host_owner_subject(), submission_id=submission_id,
                    turn_author={"id": author_id, "name": author_name, "is_bot": True}, origin=dict(origin), **lent)
    return LentRun(root, submission_id, dict(origin))


@dataclass(frozen=True)
class LiveRun:
    """One claimed row's run as the chat holds it: a queued or running Work turn."""

    workspace_id: str
    request_id: str
    rows: tuple[RowRef, ...]
    root_session_id: str
    client_message_id: str
    repeats: bool = False
    by_goal: bool = False  # its own turn is over: the chat's goal carries it on
    arrived: bool = True  # False: sent, and its chat's owner does not know it yet

    @property
    def run_id(self) -> str:
        return f"{self.root_session_id}/{self.client_message_id}"


def _rows(raw: Any) -> tuple[RowRef, ...]:
    return tuple(ref for ref in map(RowRef.of, raw or []) if ref is not None)


def live_runs() -> list[LiveRun]:
    """Every claimed row's run alive on this machine, read where it lives: the send queue's Work entries, and the
    runs on their chats' owners."""

    from agent_runtime.chat_turn import lent_runs

    found: dict[str, LiveRun] = {}
    held = [(entry.args.get(send_queue.ORIGIN_ARG) or {}, entry.root_session_id, entry.client_message_id, "queued")
            for entry in send_queue.entries_from(WORKSPACE_ORIGIN_KEY)]
    held += [(run.origin, run.root_session_id, run.submission_id, run.phase) for run in lent_runs(WORKSPACE_ORIGIN_KEY)]
    for origin, root, message_id, phase in held:
        request = str(origin.get("work") or "")
        if request:
            found.setdefault(request, LiveRun(str(origin[WORKSPACE_ORIGIN_KEY]), request, _rows(origin.get("rows")),
                                              root, message_id, bool(origin.get(REPEATS_ORIGIN_KEY)),
                                              phase == "goal", phase != "sending"))
    return list(found.values())
