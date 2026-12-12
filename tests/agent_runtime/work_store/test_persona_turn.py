"""PersonaTurnExecutor: a claimed row runs as one queued chat turn of the claiming instance (W3).

Plan ``docs/agent-runtime-harness/archive/work-on-markdown-2026-10-18.md`` §6.3 / §8. The queue and the
settle records are the real ones on this test's isolated home; the instance store, the root lookup and
the open-chat door are fakes.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.chat_turn import chat_turn_settles
from agent_runtime.chat_turn import mission_chat_door
from agent_runtime.install_roots import paths
from agent_runtime.chat_turn import SettledTurnOutcome as TurnOutcome
from agent_runtime.work_store.executor import (
    Assignment, Brief, GoalMode, RunStatus, StopReason, Verdict,
)
from agent_runtime.work_store.grammar import RowRef
from agent_runtime.work_store.persona_turn import (
    BRIEF_MAX_LINES, PersonaTurnExecutor, parse_work_report, render_brief,
)
from agent_runtime.work_store.reasons import Reason, WorkRefused

ROOT = "persona_chat_root_work"
REF = RowRef("repo", "Repo_Brain/20 — Active Initiatives/q.md", "RT-A")
ROW = "- **`RT-A` — fix the thing** · `docs/plan.md` · READY 2026-10-18 · **TAKEN 2026-10-18 persona:inst-1**"


class _Instances:
    def __init__(self, *instances):
        self.by_id = {instance.id: instance for instance in instances}

    def get(self, instance_id):
        return self.by_id[instance_id]


def _instance(instance_id="inst-1", *, runtime_root=None):
    root = str(paths.store_root()) if runtime_root is None else runtime_root
    return SimpleNamespace(id=instance_id, persona_id="neko", runtime_root=root)


def _assignment(request_id="ws:repo:RT-A:2026-10-18:abc", **kw):
    brief = Brief(title="fix the thing", objective="Make it work.", inputs=(ROW, "`docs/plan.md`"))
    return Assignment((REF,), kw.pop("persona_instance_id", "inst-1"), brief, request_id, **kw)


def _executor(*instances, root=ROOT, **kw):
    woken: list[bool] = []
    executor = PersonaTurnExecutor(
        instances=_Instances(*(instances or (_instance(),))), root_of=lambda store, **_: root,
        wake=lambda: woken.append(True), **kw)
    return executor, woken


@pytest.fixture
def no_direct_turns(monkeypatch):
    """A Work run never runs a turn itself: the door's turn must not be called by ``start``."""

    def refuse(args):
        raise AssertionError("start ran a chat turn directly instead of queueing it")

    monkeypatch.setattr(mission_chat_door, "run_mission_chat_turn", refuse)


def test_start_enqueues_on_the_instance_root_with_a_work_origin_and_wakes(no_direct_turns):
    executor, woken = _executor()
    run = executor.start(_assignment())

    entry = send_queue.find(ROOT, run.client_message_id)
    assert entry is not None and entry.state == send_queue.STATE_QUEUED
    assert run.client_message_id == "work-ws:repo:RT-A:2026-10-18:abc"
    assert run.run_id == f"{ROOT}/{run.client_message_id}" and run.status is RunStatus.QUEUED
    origin = entry.args[send_queue.ORIGIN_ARG]
    assert origin["work"] == "ws:repo:RT-A:2026-10-18:abc"
    assert origin["rows"] == [[REF.slot, REF.note, REF.id]]
    assert entry.args["persona_instance_id"] == "inst-1" and entry.args["session_id"] == ROOT
    assert entry.args["new_session"] is False and entry.args["requested_by"].startswith("work:")
    assert ROW in entry.args["message"]
    assert woken == [True]
    # Exactly one Run per request id: a second start converges on the same entry.
    again = executor.start(_assignment())
    assert again.run_id == run.run_id and len(send_queue._entries(ROOT)) == 1


def _open_chat_verb_contract(args):
    """``persona.instance.open_chat``'s argument rules (``chat_open._cmd_persona_instance_open_chat``): a mint
    (``new_session``) takes no ``session_id``; a rebind needs one unless it adds an instance."""

    if args.new_session:
        if args.session_id or args.add_instance:
            return 2, {"ok": False, "error": "session_id must be omitted when new_session is true"}
        return 0, {"ok": True, "session_id": "persona_chat_opened", "new_session": True}
    if not args.session_id and not args.add_instance:
        return 2, {"ok": False, "error": "session_id is required unless add_instance is true"}
    return 0, {"ok": True, "session_id": args.session_id}


def test_no_root_opens_a_chat_through_the_door(no_direct_turns):
    """RT-WORK-LANE-NO-CHAT-ROOT-REFUSED: an instance that has never chatted mints its own root (and selects it);
    ``new_session=False`` with no ``session_id`` was refused by the verb on every tick and the lane sat CLAIMED.
    Killing mutation: ``_open`` back to ``new_session=False`` -> refused ``persona_unavailable``, red."""

    opened: list[SimpleNamespace] = []

    def open_chat(args):
        opened.append(args)
        return _open_chat_verb_contract(args)

    executor, _ = _executor(root=None, open_chat=open_chat)
    run = executor.start(_assignment())
    assert run.root_session_id == "persona_chat_opened"
    assert opened[0].persona_instance_id == "inst-1" and opened[0].add_instance is False
    assert opened[0].new_session is True and opened[0].session_id is None and opened[0].select_session is True
    assert send_queue.find("persona_chat_opened", run.client_message_id) is not None

    def unbound(args):
        raise mission_chat_door.MissionChatDoorUnbound("nothing bound")

    executor, _ = _executor(root=None, open_chat=unbound)
    with pytest.raises(WorkRefused) as refused:
        executor.start(_assignment(request_id="other"))
    assert refused.value.reason is Reason.DOOR_UNBOUND


def test_can_start_refuses_missing_instance_other_root_and_drain():
    draining = [False]
    executor, _ = _executor(_instance(), _instance("inst-far", runtime_root="Z:/another/machine/store"),
                            _instance("inst-blank", runtime_root=""), draining=lambda: draining[0])
    assert executor.can_start(_assignment()) is None
    assert executor.can_start(_assignment(persona_instance_id="inst-gone")) is Reason.PERSONA_UNAVAILABLE
    assert executor.can_start(_assignment(persona_instance_id="inst-far")) is Reason.PERSONA_UNAVAILABLE
    assert executor.can_start(_assignment(persona_instance_id="inst-blank")) is Reason.PERSONA_UNAVAILABLE
    assert executor.can_start(_assignment(goal_mode=GoalMode.UNTIL_DONE)) is None  # B3: UNTIL_DONE runs
    draining[0] = True
    assert executor.can_start(_assignment()) is Reason.DRAIN_BEGUN
    with pytest.raises(WorkRefused) as refused:
        executor.start(_assignment())
    assert refused.value.reason is Reason.DRAIN_BEGUN
    assert not send_queue.has_entries(ROOT)


def _settle_with(executor, reply, *, exit_code=0, origin=True):
    told = []
    executor.on_settle(lambda run, outcome: told.append((run, outcome)))
    args = {send_queue.ORIGIN_ARG: {"work": "rid-1", "rows": [[REF.slot, REF.note, REF.id]]}} if origin else {}
    entry, _, _ = send_queue.enqueue(ROOT, "work-rid-1", args)
    executor.settled(entry, exit_code, {"ok": exit_code == 0, "reply": reply})
    return told


def test_settled_parses_the_last_work_report_block():
    reply = ("I quoted the template first:\n```work_report\nverdict: done\nresult: not this one\n```\n"
             "Then did the work.\n\n```work_report\nverdict: blocked\nresult: half way\n"
             "question: ship on Friday?\nrecommend: yes, behind the flag\n```\n")
    executor, _ = _executor()
    [(run, outcome)] = _settle_with(executor, reply)
    assert run.request_id == "rid-1" and run.root_session_id == ROOT and run.status is RunStatus.SETTLED
    assert outcome.verdict is Verdict.BLOCKED
    ending = outcome.per_row[REF]
    assert (ending.question, ending.recommend, ending.result) == ("ship on Friday?", "yes, behind the flag", "half way")
    assert parse_work_report("```work_report\nverdict: done\nresult: shipped it\n```").result == "shipped it"


@pytest.mark.parametrize("reply", [
    "All done, trust me.",
    "```work_report\nverdict: finished\nresult: x\n```",
    "```work_report\nverdict: blocked\nresult: stuck\n```",
    "```work_report\nverdict: done\n```\nthen\n```work_report\nverdict: maybe\n```",
])
def test_unparsable_reply_is_failed(reply):
    executor, _ = _executor()
    [(_run, outcome)] = _settle_with(executor, reply)
    assert outcome.verdict is Verdict.FAILED
    assert "work_report" in outcome.per_row[REF].reason


def test_a_turn_that_ran_out_of_time_says_so_instead_of_no_work_report():
    """RT-WORK-TURN-OUT-OF-TIME-READS-FAILED: a hard-walled turn (no reply) and a checkpoint reply with
    no report both end ``FAILED`` with ``cause=out_of_time``; a checkpoint reply that reports is believed."""

    from agent_runtime.work_store.executor import CAUSE_OUT_OF_TIME
    from agent_runtime.work_store.persona_turn import outcome_of

    wall = {"total_seconds": 240.0, "trigger": "wall_budget_timer"}
    hard = outcome_of(2, {"ok": False, "error_kind": "chat_turn_budget_exhausted", "budget_exhausted": True,
                          "wall_budget": wall}, (REF,))
    checkpoint = outcome_of(0, {"ok": True, "reply": "Ran out of time; the suite is still running.",
                                "budget_exhausted": True, "wall_budget": wall}, (REF,))
    for outcome in (hard, checkpoint):
        ending = outcome.per_row[REF]
        assert (outcome.verdict, ending.cause) == (Verdict.FAILED, CAUSE_OUT_OF_TIME)
        assert ending.reason == "the turn used its 240 s time budget before it reported"
        assert "work_report" not in ending.reason
    reported = outcome_of(0, {"ok": True, "reply": "```work_report\nverdict: done\nresult: shipped\n```",
                              "budget_exhausted": True, "wall_budget": wall}, (REF,))
    assert reported.verdict is Verdict.DONE and reported.per_row[REF].cause == ""
    # A turn that did not end on its budget keeps the old reading.
    plain = outcome_of(0, {"ok": True, "reply": "All done, trust me."}, (REF,))
    assert plain.per_row[REF].cause == "" and "work_report" in plain.per_row[REF].reason


def test_an_until_done_run_queues_on_the_pass_budget_and_a_single_turn_run_on_the_lane_default(no_direct_turns):
    """RT-UNTIL-DONE-PASS-FOUR-MINUTE-CLOCK (owner 2026-11-12): 30 minutes per pass. The first turn's
    arguments are the template of every continuation, so the budget queued here is each pass's."""

    from agent_runtime.chat_turn import chat_goal
    from agent_runtime.work_store import goal_turns
    from tests.agent_runtime.work_store.contract_fakes import FakeGoals

    assert goal_turns.pass_max_seconds() == 1800.0
    executor, _ = _executor(goals=FakeGoals(), workdir_of=lambda instance: None)
    single = executor.start(_assignment(request_id="single-run"))
    assert send_queue.find(ROOT, single.client_message_id).args["max_seconds"] == 240.0
    send_queue.remove(ROOT, single.client_message_id)
    run = executor.start(_assignment(request_id="goal-run", goal_mode=GoalMode.UNTIL_DONE))
    assert send_queue.find(ROOT, run.client_message_id).args["max_seconds"] == 1800.0
    assert chat_goal.binding(ROOT).turn_args["max_seconds"] == 1800.0


def test_a_refused_turn_fails_with_its_refusal_and_a_foreign_send_is_not_reported():
    executor, _ = _executor()
    told = []
    executor.on_settle(lambda run, outcome: told.append(outcome))
    entry, _, _ = send_queue.enqueue(ROOT, "work-rid-2", {send_queue.ORIGIN_ARG: {"work": "rid-2", "rows": []}})
    executor.settled(entry, 2, {"ok": False, "error_kind": "chat_turn_outcome_unknown"})
    assert told[0].verdict is Verdict.FAILED and told[0].per_row == {}
    operator, _, _ = send_queue.enqueue(ROOT, "cm-operator", {send_queue.ORIGIN_ARG: {"owner": "stdio"}})
    executor.settled(operator, 0, {"ok": True, "reply": "```work_report\nverdict: done\n```"})
    assert len(told) == 1


def test_stop_removes_a_queued_send_and_waits_on_a_running_turn(no_direct_turns):
    executor, _ = _executor()
    queued = executor.start(_assignment(request_id="queued-run"))
    receipt = executor.stop(queued.run_id, StopReason.OPERATOR)
    assert receipt["stopped"] is True and receipt["kind"] == "work.exec_stop"
    assert send_queue.find(ROOT, queued.client_message_id) is None
    assert executor.status(queued.run_id) is RunStatus.STOPPED

    running = executor.start(_assignment(request_id="running-run"))
    send_queue.mark(ROOT, running.client_message_id, state=send_queue.STATE_RUNNING)
    assert executor.status(running.run_id) is RunStatus.RUNNING
    receipt = executor.stop(running.run_id, StopReason.OPERATOR)
    assert receipt["stopped"] is False and receipt["detail"] == "the turn ends on its own"
    assert send_queue.find(ROOT, running.client_message_id) is not None
    chat_turn_settles.record_settle(client_message_id=running.client_message_id, session_id=ROOT,
                                    request_id="queued:x", exit_code=0, outcome=TurnOutcome())
    assert executor.status(running.run_id) is RunStatus.SETTLED


def test_render_brief_is_under_forty_lines_and_names_the_row_and_pointers():
    long = Brief(title="fix the thing", objective="\n".join(f"step {i}" for i in range(100)),
                 inputs=(ROW, *(f"`docs/p{i}.md`" for i in range(20))), constraints=("one", "two", "three", "four"),
                 acceptance="the suite is green")
    text = render_brief(Assignment(tuple(RowRef("repo", "q.md", f"RT-{i}") for i in range(9)), "inst-1", long, "r"))
    lines = text.split("\n")
    assert len(lines) <= BRIEF_MAX_LINES
    assert ROW in text and "`docs/p0.md`" in text and "RT-0" in text
    assert lines[-1] == "```" and "```work_report" in lines
    short = render_brief(_assignment())
    assert "Make it work." in short and "`docs/plan.md`" in short and len(short.split("\n")) <= BRIEF_MAX_LINES


def test_start_queues_the_assignments_skills_on_the_root_and_refuses_an_unloadable_one(no_direct_turns):
    """p10-work S1: the row's skills are queued for the run's turn BEFORE the turn is queued; one unloadable
    skill refuses the run ``skills_not_loadable`` with nothing enqueued."""

    calls: list[dict] = []

    def queue_skills(**kwargs):
        calls.append(kwargs)
        return {"ok": True, "skills": kwargs["skills"]}

    executor, _ = _executor(queue_skills=queue_skills)
    run = executor.start(_assignment(skills=("git-workflow", "eternia/qa")))
    assert calls == [{"persona_id": "neko", "session_id": ROOT, "persona_instance_id": "inst-1",
                      "skills": ["git-workflow", "eternia/qa"]}]
    origin = send_queue.find(ROOT, run.client_message_id).args[send_queue.ORIGIN_ARG]
    assert origin["skills"] == ["git-workflow", "eternia/qa"]

    def unloadable(**kwargs):
        return {"ok": False, "error_kind": "skills_not_loadable", "rejected_skills": {"ghost": "not_found"}}

    executor, woken = _executor(root="persona_chat_root_refused", queue_skills=unloadable)
    with pytest.raises(WorkRefused) as refused:
        executor.start(_assignment(request_id="refused", skills=("ghost",)))
    assert refused.value.reason is Reason.SKILLS_NOT_LOADABLE
    assert refused.value.data == {"rejected_skills": {"ghost": "not_found"}}
    assert send_queue._entries("persona_chat_root_refused") == [] and woken == []

    # A row lending nothing never touches the skill queue.
    calls.clear()
    executor, _ = _executor(root="persona_chat_root_plain", queue_skills=queue_skills)
    executor.start(_assignment(request_id="plain"))
    assert calls == []


def test_an_until_done_continuation_requeues_the_runs_lent_skills():
    """p10-work S1: queued skills last one turn, so every continuation of a lending run queues them again."""

    from agent_runtime.chat_turn import chat_goal
    from agent_runtime.skills import pending_skills_for_next_turn
    from agent_runtime.work_store import goal_turns

    args = {"persona_id": "neko", "persona_instance_id": "inst-1",
            send_queue.ORIGIN_ARG: {"work": "r1", goal_turns.SKILLS_ORIGIN: ["git-workflow"]}}
    bound = chat_goal.GoalBinding(ROOT, "r1", (), args, goal_turns.first_cmid("r1"))
    goal_turns._requeue_skills(bound)
    assert pending_skills_for_next_turn(persona_id="neko", session_id=ROOT) == ["git-workflow"]
    plain = chat_goal.GoalBinding("persona_chat_plain", "r2", (), {"persona_id": "neko"}, goal_turns.first_cmid("r2"))
    goal_turns._requeue_skills(plain)
    assert pending_skills_for_next_turn(persona_id="neko", session_id="persona_chat_plain") == []
