"""A claimed row's turn: one lent chat turn of the claiming agent, on its chat's session owner (work plan §6.3, W3).

``PersonaTurnExecutor.start_from`` renders the row's brief and submits it to the agent's home chat; a scheduled prompt
(``submit_message``) and a messaging inbound (``submit_from_person``) go the same way. The agent marks its own row with
its row tool (owner ruling 2026-12-20); nothing reads an ending back. A row's run is read where the chat holds it
(:func:`live_runs`).

``goal_mode=UNTIL_DONE``: the row's goal is set on the chat before the first turn is sent; upstream's goal manager
judges each turn and sends the next until its gates and judge end it.

``Assignment.skills`` (a row's ``skills:`` segment, p10-work S1): one unloadable skill refuses the run
``skills_not_loadable`` with nothing sent.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agent_runtime.chat_settings import chat_goal
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store.executor import REPEATS_ORIGIN_KEY, WORKSPACE_ORIGIN_KEY, Assignment, GoalMode
from agent_runtime.work.boards.work_store.grammar import RowRef
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

if TYPE_CHECKING:
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.turn_requests import LentRun

__layer__ = "lanes"
__all__ = ["BRIEF_MAX_LINES", "ROW_TOOL_CLOSING", "LiveRun", "PersonaTurnExecutor", "live_runs", "render_brief"]

BRIEF_MAX_LINES = 40
#: How many of an agent's chats for scheduled runs a person may delete before such a run is refused.
_CHATS_DELETED = 100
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
    """Sends an agent's turns to its own chat: a claimed row's, a scheduled prompt's, a messaging inbound's."""

    def __init__(self, *, draining: Callable[[], bool] = lambda: False, instances: Any = None) -> None:
        self._draining = draining
        self._instances = instances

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

    def can_start(self, persona_instance_id: str) -> Reason | None:
        """The refusal a start would meet, asked before a claim is written: the drain begun, or the agent missing
        or on another machine."""

        if self._draining():
            return Reason.DRAIN_BEGUN
        if self._instance(persona_instance_id) is None:
            return Reason.PERSONA_UNAVAILABLE
        return None

    def start_from(self, a: Assignment, origin: Mapping[str, Any], *, workdir: str | None = None) -> Any:
        """The assignment's brief as one lent turn of its agent's home chat, under the row's own author; ``origin`` is
        added to the run's origin and ``workdir`` (a batch lane's worktree) is the turn's own working directory."""

        from agent_runtime.turn_requests import AuthorityClient

        origin = {**dict(origin), "owner": None, "gateway": False, "kind": "work", "work": a.request_id,
                  "persona_instance_id": a.persona_instance_id,
                  "rows": [ref.items() for ref in a.rows]}
        return self.submit_from(AuthorityClient(), a, origin, workdir=workdir)

    def submit_from(self, client: AuthorityClient, a: Assignment, origin: Mapping[str, Any], *,
                    workdir: str | None = None) -> LentRun:
        """:meth:`start_from` over ``client``; ``origin`` is the whole one."""

        with _answered():
            return self._submit_from(client, a, origin, workdir)

    def _submit_from(self, client: AuthorityClient, a: Assignment, origin: Mapping[str, Any],
                     workdir: str | None) -> LentRun:
        from agent_runtime.turn_requests import SCHEDULE_ORIGIN_KEY, LentRun, run_arrived

        author = f"work:{a.request_id}"
        goal = (a.brief.objective or a.brief.title).strip() if a.goal_mode is GoalMode.UNTIL_DONE else None
        # Before the send nothing went out: the outer rule would hold the row a minute for a run nobody was sent.
        with _answered(lost=Reason.UNAVAILABLE):
            home, root = self._ready_on(client, a.persona_instance_id, a.request_id,
                                        scheduled=SCHEDULE_ORIGIN_KEY in origin)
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

        from agent_runtime.turn_requests import drop_run, note_run, settle_lent_runs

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

    def _ready_on(self, client: AuthorityClient, persona_instance_id: str, key: str, *,
                  scheduled: bool = False, whose: str | None = None) -> tuple[Path, str]:
        """The agent's profile home and its home chat there, an older chat moved in first: nobody may have opened it
        since the switch. An agent whose chat is in no store, or that never chatted, gets one made by the chat's
        owner, stamped as its own and selected as its default. A schedule's run (*scheduled*) that must keep to this
        computer's account (``accounts_own.scheduled_runs_account``), or that holds what is one account's to read
        (*whose*; refused when this computer is another's), takes that chat only when it names the account; else the
        one chat the agent has for such runs, which is no default."""

        from agent_runtime.agents import resolve_default_chat_session_id_for_instance
        from agent_runtime.chats import PersonaChatBusyError
        from agent_runtime.chat_binding import bind_chat
        from agent_runtime.devices import own_account_scope
        from agent_runtime.old_chats import ChatNotAdopted, adopt_chat
        from agent_runtime.work.boards.work_store.accounts_own import scheduled_runs_account

        if (refusal := self.can_start(persona_instance_id)) is not None:
            raise WorkRefused(refusal, persona_instance_id)
        account = scheduled_runs_account() if scheduled else None
        if whose is not None:
            # MUTATION: skip this and test_monitor_look's look for another account than this computer's is sent.
            if own_account_scope() not in (None, whose):
                raise WorkRefused(Reason.MONITOR_UNREADABLE, "the monitor is not of this computer's account")
            account = whose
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
        if account is not None:
            # MUTATION: take the default chat and test_a_scheduled_run_keeps_to_the_accounts_own_chat's other phone reads it.
            if held and _names_account(root, account):
                return home, root
            return home, _scheduled_chat(client, home, instance, account)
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

        from agent_runtime.turn_requests import submit_lent_run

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
        from agent_runtime.turn_requests import lent_skills_prompt
        from agent_runtime.chat_settings import rejected_chat_skills, skills_refusal

        if rejected := rejected_chat_skills(list(a.skills), home):
            raise WorkRefused(Reason.SKILLS_NOT_LOADABLE, skills_refusal(rejected), data={"rejected_skills": rejected})
        try:
            return lent_skills_prompt(home, root, list(a.skills))
        except ValueError as exc:
            raise WorkRefused(Reason.SKILLS_NOT_LOADABLE, str(exc)) from exc

    def submit_message(self, client: AuthorityClient, persona_instance_id: str, message: str, *, key: str,
                       fire_id: str, origin: Mapping[str, Any], client_scope: str | None = None) -> LentRun:
        """A schedule's prompt on the session authority: ``message`` verbatim as one lent turn of the agent's home
        chat (:meth:`_ready_on` says when of another), one admission per ``fire_id``. A ``client_scope`` is the
        account whose words ``message`` holds: only a chat of that account is sent them."""

        with _answered():
            home, root = self._ready_on(client, persona_instance_id, fire_id, scheduled=True, whose=client_scope)
            return _submit(client, home, root, message, f"sched:{fire_id}", f"schedule:{fire_id}", key, origin)


def _scheduled_chat(client: AuthorityClient, home: Path, instance: Any, account: str) -> str:
    """The agent's one chat for the runs that keep to *account*: the same each time, until a person deletes it, and
    each account's own."""

    from hermes_cli.gateway_client import GatewayRPCError

    number = 1
    while True:
        try:
            return client.create_chat(home, instance.id, title=f"{instance.display_name}, scheduled",
                                      # MUTATION: leave *account* out and the same test's other account is refused.
                                      request_id=f"scheduled-{instance.id}-{account[:16]}-{number}",
                                      client_scope=account)
        except GatewayRPCError as refused:
            # A deleted chat's name is never another's.
            # MUTATION: raise at once and the same test's run after a delete is refused for good.
            if str(refused) != "not_found" or number == _CHATS_DELETED:
                raise
            number += 1


def _names_account(session_id: str, account: str) -> bool:
    """Whether the chat is stamped with *account*: one that names none is every paired account's to read."""

    from agent_runtime.chats import ChatNotFound, ConversationOwnerError, open_chat, recorded_client_scope

    try:
        with open_chat(session_id) as (chat, _):
            return recorded_client_scope(chat.root) == account
    except (ChatNotFound, ConversationOwnerError):
        return False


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

    from agent_runtime.turn_requests import LentRun, submit_lent_run

    submit_lent_run(client, home, root, message, subject=host_owner_subject(), submission_id=submission_id,
                    turn_author={"id": author_id, "name": author_name, "is_bot": True}, origin=dict(origin), **lent)
    return LentRun(root, submission_id, dict(origin))


@dataclass(frozen=True)
class LiveRun:
    """One claimed row's run as the chat's owner holds it: a queued or running Work turn."""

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
    """Every claimed row's run alive on this machine, read from their chats' owners."""

    from agent_runtime.turn_requests import lent_runs

    found: dict[str, LiveRun] = {}
    for run in lent_runs(WORKSPACE_ORIGIN_KEY):
        origin = run.origin
        request = str(origin.get("work") or "")
        if request:
            found.setdefault(request, LiveRun(str(origin[WORKSPACE_ORIGIN_KEY]), request, _rows(origin.get("rows")),
                                              run.root_session_id, run.submission_id,
                                              bool(origin.get(REPEATS_ORIGIN_KEY)), run.phase == "goal",
                                              run.phase != "sending"))
    return list(found.values())
