"""What a sender lends one run beside its text: its folder, its skills, its wall, that nobody is there to answer, and
a Lens Episode's token budget and act gate.

One file per lent run, ``<store_root>/run_records/<sha256(submission_id)>.json``, written by the sender before its
submit and read once by the policy door (:mod:`.authority_policy`), which removes it when the turn ends and refuses
a lent run (``work:``, ``sched:``, ``run:``, ``lens:``, ``msg:``) that has none. Nothing sweeps the folder: :func:`submit_lent_run`
takes back the record of a run that will not come to read it.

Beside it, ``<sha256>.run`` keeps what a run is for (its ``origin``: a row, a schedule) until the run is over, past
the turn itself when a goal goes on with it. :func:`lent_runs` reads them against the chat's own store. The note of
a row's run that never arrived, or of one that left its goal set, is kept until the serve settled it
(:func:`settle_lent_runs`).
"""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from agent_runtime.chat_turn.engine.chat_verb_names import (
    MESSAGING_ORIGIN_KEY, ORIGIN_ARG, SCHEDULE_ORIGIN_KEY, STATE_RUNNING)
from agent_runtime.vocabulary import register_process_state

if TYPE_CHECKING:
    from agent_runtime.chat_turn.engine.authority_client import AuthorityClient

__layer__ = "lanes"
__all__ = ["LentRun", "drop_run", "lead_of", "lent_runs", "lent_skills_prompt", "messaging_sends", "note_run", "relay_chain_of",
           "run_arrived", "run_record_path", "scheduled_sends", "sent_runs", "settle_lent_runs", "stop_run", "submit_lent_run", "take_spent"]

logger = logging.getLogger(__name__)

#: How long a run its owner holds no admission for may still be on its way there.
_SENDING_S = 60.0
#: How long until what an ended run left is tried again, when its chat's owner or its board did not answer.
_AGAIN_S = 5.0
#: ``submission id -> when to try next``: this process's pacing only.
_NEXT: dict[str, float] = {}
register_process_state(__name__, _NEXT.clear, holds=("_NEXT",))


class LentRun(NamedTuple):
    """One run on its chat's owner: ``origin`` says what it is for, as a queued send's origin does."""

    root_session_id: str
    submission_id: str
    origin: dict[str, Any]
    #: "sending" (its owner does not know it yet), "queued", "running", or "goal": its own turn is over, the chat's goal
    #: carries it on. "over" only for a run asked for again after its end.
    phase: str = "running"

    @property
    def run_id(self) -> str:
        return f"{self.root_session_id}/{self.submission_id}"


def run_record_path(submission_id: str) -> Path:
    from agent_runtime.install_roots import roots

    return roots.store_root() / "run_records" / (hashlib.sha256(submission_id.encode()).hexdigest() + ".json")


def take_spent(submission_id: str) -> dict[str, Any] | None:
    """What an ended Lens run spent (``TurnTokenBudget.summary``), as the policy door left it, and the last of its
    files gone; None for one that never reached its agent."""

    record = run_record_path(submission_id)
    record.unlink(missing_ok=True)  # a run that never started did not read it
    spent = record.with_suffix(".spent")
    try:
        return json.loads(spent.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    finally:
        spent.unlink(missing_ok=True)


def submit_lent_run(client: AuthorityClient, profile_home: Path, session_id: str, text: str, *, subject: str,
                    submission_id: str, turn_author: dict[str, Any], workdir: str | None = None,
                    skill_prompt: str | None = None, lens: dict[str, Any] | None = None,
                    origin: dict[str, Any] | None = None, goal: str | None = None,
                    max_wall_seconds: float | None = None, relay_chain: tuple[str, ...] = (),
                    no_person: bool | None = None, lead: str | None = None) -> dict[str, Any]:
    """Lend the run its record and submit it (:meth:`.AuthorityClient.submit`); its receipt.

    Unattended, on the chat lane's default wall unless ``max_wall_seconds`` names one. ``relay_chain``: the agents already
    on an agent request's way here; ``no_person``: what its sending turn says of itself
    (:func:`.turn_attendance.no_person_sends`); ``lead``: the chat whose approval mode and deny list govern the turn
    (:func:`lead_of`), and one this install does not hold makes it ask. A submit whose outcome is unknown may be
    repeated: the same id writes the same record and answers the same admission. A run with an ``origin`` is one of
    :func:`lent_runs` until it ends, and until the chat's ``goal`` does when it was sent for one."""

    from hermes_cli.gateway_client import GatewayRPCError, GatewayUnavailableError
    from utils.files import atomic_write_text

    from agent_runtime.runtime_config import mission_chat_default_max_seconds

    path = run_record_path(submission_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps({
        "submission_id": submission_id, "workdir": workdir, "skill_prompt": skill_prompt, "unattended": True,
        "max_wall_seconds": float(max_wall_seconds or mission_chat_default_max_seconds()), **({"lens": lens} if lens else {}),
        **({"relay_chain": list(relay_chain)} if relay_chain else {}),
        **({} if no_person is None else {"no_person": no_person}), **({"lead": lead} if lead else {})},
        ensure_ascii=False))
    if origin is not None:
        note_run(submission_id, session_id, origin, home=str(profile_home), goal=goal)
    try:
        receipt = client.submit(profile_home, session_id, text, subject=subject, submission_id=submission_id,
                                turn_author=turn_author)
    except (GatewayUnavailableError, GatewayRPCError) as refusal:
        if str(refusal) != "admission_conflict":  # a conflict is an earlier run of this id: the record is its own
            path.unlink(missing_ok=True)
            if goal is None or origin is None:
                drop_run(submission_id)
            else:  # MUTATION: drop the note and test_a_run_no_owner_could_take's next message sets off the goal.
                note_run(submission_id, session_id, origin, home=str(profile_home), goal=goal, refused=True)
        raise
    if receipt["status"] in ("terminal", "unknown"):
        path.unlink(missing_ok=True)  # the run is over, or lost with its owner: it reads no record again
    return receipt


def note_run(submission_id: str, session_id: str, origin: dict[str, Any], **facts: Any) -> None:
    """Keep what the run is for, until :func:`drop_run` or :func:`lent_runs` finds it over."""

    from utils.files import atomic_write_text

    path = run_record_path(submission_id).with_suffix(".run")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps({"root_session_id": session_id, "submission_id": submission_id, "origin": origin,
                                        **facts}, ensure_ascii=False))


def run_arrived(profile_home: Path, submission_id: str) -> bool:
    """Whether the chat's owner has the run, going on or over."""

    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(profile_home) as db:
        return bool(db.admissions.match(request_id=submission_id))


def sent_runs(origin_key: str) -> list[dict[str, Any]]:
    """The notes of every run whose origin names ``origin_key``, ended or not: its sender drops each itself."""

    return [note for _path, note in _notes() if note["origin"].get(origin_key)]


def drop_run(submission_id: str) -> None:
    run_record_path(submission_id).with_suffix(".run").unlink(missing_ok=True)


def relay_chain_of(submission_id: str) -> list[str]:
    """The agents already on the way of the request a running turn answers; none for any other turn."""

    return list(_record_of(submission_id).get("relay_chain") or ())


def lead_of(submission_id: str) -> str | None:
    """The chat a running turn answers to for its approvals, when another chat's request started it."""

    return _record_of(submission_id).get("lead")


def _record_of(submission_id: str) -> dict[str, Any]:
    try:
        return json.loads(run_record_path(submission_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def lent_runs(origin_key: str) -> list[LentRun]:
    """The runs alive on their chats' owners whose origin names ``origin_key``: queued, running, or carried on by the
    goal they were sent for. One that cannot be read counts as alive: what asks is about to start another."""

    return [LentRun(note["root_session_id"], note["submission_id"], note["origin"], held)
            for path, note in _notes() if note["origin"].get(origin_key) and (held := _alive(path, note))]


class SentMessage(NamedTuple):
    """One schedule's fire, or one linked app's message, that is not over: ``key`` is what its origin says under its
    kind, ``queued`` that it waits for its chat, ``on_owner`` that the session owner has it and not the serve's queue."""

    root_session_id: str
    message_id: str
    key: Any
    origin: dict[str, Any]
    queued_at: str
    queued: bool
    on_owner: bool


def scheduled_sends() -> list[SentMessage]:
    """The fires on the serve's own queue and those on their chats' owners. ``OSError``: the queue does not read."""

    # MUTATION: list the queue alone and test_the_switch_alone's fire is nowhere while its owner runs it.
    return _sends(SCHEDULE_ORIGIN_KEY)


def messaging_sends() -> list[SentMessage]:
    """The linked apps' messages in the same two places. ``OSError``: the queue does not read."""

    return _sends(MESSAGING_ORIGIN_KEY)


def _sends(kind: str) -> list[SentMessage]:
    from agent_runtime.chat_turn.engine.chat_root_send_queue import entries_from

    return [SentMessage(entry.root_session_id, entry.client_message_id, entry.args[ORIGIN_ARG][kind],
                        entry.args[ORIGIN_ARG], entry.queued_at, entry.state != STATE_RUNNING, False)
            for entry in entries_from(kind)] + [
            SentMessage(run.root_session_id, run.submission_id, run.origin[kind], run.origin,
                        run.origin.get("queued_at") or "", run.phase in ("sending", "queued"), True)
            for run in lent_runs(kind)]


def stop_run(client: AuthorityClient, profile_home: Path, session_id: str, admission_id: str, *, root: str,
             submission_id: str, automated: bool) -> bool:
    """:meth:`.AuthorityClient.stop`, and with it the goal the turn works for a lent run of the chat ``root`` (its
    first id)."""

    if not client.stop(profile_home, session_id, admission_id):
        return False
    # MUTATION: leave the goal and test_a_run_that_keeps_going's chat is still busy with it.
    _end_the_runs_goal(client, root, submission_id, automated=automated)
    return True


def _end_the_runs_goal(client: AuthorityClient, session_id: str, submission_id: str, *, automated: bool) -> None:
    """A person stopped a turn of this chat: when it was a lent run's, its own or (``automated``) one its goal sent,
    the goal goes too, or the next message in the chat would set the run off again. A goal a person set stays."""

    for _path, note in _notes():
        if (note["root_session_id"] == session_id and note.get("goal") and (automated or note["submission_id"] == submission_id)
                and _goal_stands(note)):
            client.clear_goal(Path(note["home"]), session_id)


#: The phase of a run whose own turn is over.
_BY_GOAL = "goal"
#: The phases of a run that goes on, and what is left of one that does not: it never reached its owner, or its goal is
#: still set, or nothing.
_ALIVE = frozenset({"sending", "queued", "running", _BY_GOAL})
_UNSENT, _GOAL_LEFT, _OVER = "unsent", "goal left", "over"
#: How a message left the queue without a turn of its own.
_NO_TURN = frozenset({"cancelled", "rejected", "steered", "steering"})


def settle_lent_runs(client: AuthorityClient, release: Callable[[dict[str, Any]], None], *,
                     session_id: str | None = None) -> None:
    """One pass over what rows' runs left behind; with ``session_id``, of that chat alone and now.

    A run its owner never heard of holds its row while it may still arrive (:data:`_SENDING_S`). Then its record goes
    first, so the policy door refuses the message should it come after all, and ``release`` frees its rows (given the
    note; what it raises is tried again). A run that is over and left its goal set, as one that was refused, failed or
    died with its owner does, loses the goal: the next message in the chat would set it off again."""

    for path, note in _notes():
        held = note["submission_id"]
        if not note["origin"].get("rows") or session_id not in (None, note["root_session_id"]) or (
                session_id is None and _NEXT.get(held, 0.0) > time.monotonic()):
            continue
        try:
            phase = _run_phase(path, note)
            if phase == _UNSENT and session_id is None:
                path.with_suffix(".json").unlink(missing_ok=True)
                # Looked at again: a message that arrived a moment ago read its record, and keeps its row.
                if (phase := _run_phase(path, note)) == _UNSENT:
                    release(note)
            if phase in _ALIVE or (phase == _UNSENT and session_id is not None):
                continue
            if note.get("goal") and _goal_stands(note):
                if _another_works_it(note):
                    continue  # the same words: looked at again once that one is over
                client.clear_goal(Path(note["home"]), note["root_session_id"])
            path.unlink(missing_ok=True)
            _NEXT.pop(held, None)
        except Exception:
            _NEXT[held] = time.monotonic() + _AGAIN_S
            logger.warning("what run %s left is not settled yet", held, exc_info=True)


def _goal_stands(note: dict[str, Any]) -> bool:
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(note["home"]) as db:
        return _goal_is_active(db, note)


def _another_works_it(note: dict[str, Any]) -> bool:
    return any(other.get("goal") == note["goal"] and other["root_session_id"] == note["root_session_id"]
               and other["submission_id"] != note["submission_id"] and _run_phase(path, other) in _ALIVE
               for path, other in _notes())


def _goal_is_active(db: Any, note: dict[str, Any]) -> bool:
    held = json.loads(db.state_meta.get(f"goal:{note['root_session_id']}") or "{}")
    return held.get("status") == "active" and held.get("goal") == note["goal"]


def _goal_goes_on(db: Any, session_id: str) -> bool:
    """Whether an active goal sends the chat's next turn by itself: upstream judges it after a reply, and leaves it
    alone after a turn that was stopped, failed or lost, until somebody writes."""

    sent = [row for row in db.admissions.list(session_id=session_id, pending_only=False) if row.outcome not in _NO_TURN]
    return bool(sent) and (sent[-1].status in ("queued", "started") or sent[-1].outcome == "completed")


def _notes() -> list[tuple[Path, dict[str, Any]]]:
    found = []
    for path in sorted(run_record_path("").parent.glob("*.run")):
        try:
            found.append((path, json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError):  # ended since the listing
            continue
    return found


def _alive(path: Path, note: dict[str, Any]) -> str:
    """The run's phase (:class:`LentRun`), and "" for one that does not go on. The note of one that left nothing is
    dropped, as is a schedule's that never arrived: its next tick sends it again."""

    phase = _run_phase(path, note)
    # MUTATION: drop a row's too and test_a_row_whose_start_is_not_known's row, once looked at, is taken for good.
    if phase == _OVER or (phase == _UNSENT and not note["origin"].get("rows")):
        path.unlink(missing_ok=True)
    return phase if phase in _ALIVE else ""


def _run_phase(path: Path, note: dict[str, Any]) -> str:
    """Where the run is, by its admission in the chat's own store: one of :data:`_ALIVE`, or what it left."""

    from persistence_assembly import open_persistence_reader

    try:
        with open_persistence_reader(note["home"]) as db:
            left = _GOAL_LEFT if note.get("goal") and _goal_is_active(db, note) else _OVER
            if note.get("refused"):
                return left
            sent = db.admissions.match(request_id=note["submission_id"])
            if not sent:
                return "sending" if time.time() - path.stat().st_mtime < _SENDING_S else _UNSENT
            held = {row.status for row in sent}
            if "started" in held:
                return "running"
            if "queued" in held:
                return "queued"
            # "unknown": its owner died with it. It is never run again, and settled by the next run of the chat.
            # MUTATION: answer _BY_GOAL whatever ended last and a run whose owner died is running for good.
            if left == _GOAL_LEFT and "unknown" not in held and _goal_goes_on(db, note["root_session_id"]):
                return _BY_GOAL
            return left
    except Exception:
        logger.warning("whether the run %s goes on cannot be read; counted as running", note["submission_id"], exc_info=True)
        return "running"


def lent_skills_prompt(profile_home: Path, session_id: str, skills: list[str]) -> str:
    """The skills' text as one preload block for the run's turn, loaded as the agent's own profile loads them; a
    skill that does not load refuses the run (``ValueError``)."""

    from agent.skill_commands import build_preloaded_skills_prompt

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.vocabulary import render_skill_preload_envelope, skill_preload_revision

    with process_home_scope(profile_home):
        prompt, loaded, missing = build_preloaded_skills_prompt(skills, task_id=session_id)
    if missing:
        raise ValueError(f"Selected skills are not loadable ({', '.join(missing)})")
    return render_skill_preload_envelope(skill_names=loaded, skill_preload_content=prompt,
                                         revision=skill_preload_revision(prompt), delivery="snapshot")
