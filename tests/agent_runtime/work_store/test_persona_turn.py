"""PersonaTurnExecutor: a claimed row runs as one chat turn of the claiming instance (W3), or is refused with nothing
sent. Plan ``docs/agent-runtime-harness/archive/work-on-markdown-2026-10-18.md`` §6.3 / §8.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn.engine.run_record import run_record_path
from agent_runtime.install_roots import roots
from hermes_constants import get_hermes_home
from agent_runtime.work.boards.work_store.executor import Assignment, GoalMode
from agent_runtime.work.boards.work_store.models import Brief
from agent_runtime.work import RowRef
from agent_runtime.work.boards.work_store.persona_turn import BRIEF_MAX_LINES, PersonaTurnExecutor, render_brief
from agent_runtime.work import Reason, WorkRefused

from tests.agent_runtime.chat_seed import agent_with_profile
from tests.agent_runtime.persona_instance_mint import mint_placed_instance
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)

ROOT = "persona_chat_root_work"
REF = RowRef("repo", "Repo_Brain/20 — Active Initiatives/q.md", "RT-A")
ROW = "- **`RT-A` — fix the thing** · `docs/plan.md` · READY 2026-10-18 · **TAKEN 2026-10-18 persona:inst-1**"


class _Instances:
    def __init__(self, *instances):
        self.by_id = {instance.id: instance for instance in instances}

    def get(self, instance_id):
        return self.by_id[instance_id]


def _instance(instance_id="inst-1", *, runtime_root=None):
    root = str(roots.store_root()) if runtime_root is None else runtime_root
    return SimpleNamespace(id=instance_id, persona_id="neko", runtime_root=root)


def _assignment(request_id="ws:repo:RT-A:2026-10-18:abc", **kw):
    brief = Brief(title="fix the thing", objective="Make it work.", inputs=(ROW, "`docs/plan.md`"))
    return Assignment((REF,), kw.pop("persona_instance_id", "inst-1"), brief, request_id, **kw)


def _executor(monkeypatch, *instances, root=ROOT, **kw):
    from tests.agent_runtime.work_engine_support import queue_on

    woken = queue_on(monkeypatch, lambda store, **_: root)
    return PersonaTurnExecutor(instances=_Instances(*(instances or (_instance(),))), **kw), woken


@pytest.fixture
def no_direct_turns(monkeypatch):
    """A Work run never runs a turn itself: the door's turn must not be called by ``start``."""
    from agent_runtime.chat_turn import mission_chat_door

    def refuse(args):
        raise AssertionError("start ran a chat turn directly instead of queueing it")

    monkeypatch.setattr(mission_chat_door, "run_mission_chat_turn", refuse)


def test_start_enqueues_on_the_instance_root_with_a_work_origin_and_wakes(no_direct_turns, monkeypatch):
    from agent_runtime.chat_turn import chat_root_send_queue as send_queue

    executor, woken = _executor(monkeypatch)
    run = executor.start_from(_assignment(), {})
    cmid = run.run_id.partition("/")[2]

    entry = send_queue.find(ROOT, cmid)
    assert entry is not None and entry.state == send_queue.STATE_QUEUED
    assert cmid == "work-ws:repo:RT-A:2026-10-18:abc" and run.run_id == f"{ROOT}/{cmid}"
    origin = entry.args[send_queue.ORIGIN_ARG]
    assert origin["work"] == "ws:repo:RT-A:2026-10-18:abc"
    assert origin["rows"] == [[REF.slot, REF.note, REF.id]]
    assert entry.args["persona_instance_id"] == "inst-1" and entry.args["session_id"] == ROOT
    assert entry.args["new_session"] is False and entry.args["requested_by"].startswith("work:")
    assert ROW in entry.args["message"]
    assert woken == [True]
    # Exactly one Run per request id: a second start converges on the same entry.
    again = executor.start_from(_assignment(), {})
    assert again.run_id == run.run_id and again.replay and len(send_queue._entries(ROOT)) == 1


def _open_chat_verb_contract(args):
    """``persona.instance.open_chat``'s argument rules (``open_chat.open_persona_chat``): a mint
    (``new_session``) takes no ``session_id``; a rebind needs one."""

    if args.new_session:
        if args.session_id:
            return 2, {"ok": False, "error": "session_id must be omitted when new_session is true"}, None
        return 0, {"ok": True, "session_id": "persona_chat_opened", "new_session": True}, None
    if not args.session_id:
        return 2, {"ok": False, "error": "session_id is required"}, None
    return 0, {"ok": True, "session_id": args.session_id}, None


def test_no_root_opens_a_chat_through_the_door(no_direct_turns, monkeypatch):
    """RT-WORK-LANE-NO-CHAT-ROOT-REFUSED: an instance that has never chatted mints its own root (and selects it);
    ``new_session=False`` with no ``session_id`` was refused by the verb on every tick and the lane sat CLAIMED.
    Killing mutation: ``_open`` back to ``new_session=False`` -> refused ``persona_unavailable``, red."""

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue

    opened: list[SimpleNamespace] = []

    def open_chat(args):
        opened.append(args)
        return _open_chat_verb_contract(args)

    executor, _ = _executor(monkeypatch, root=None, open_chat=open_chat)
    run = executor.start_from(_assignment(), {})
    assert run.run_id.startswith("persona_chat_opened/")
    assert opened[0].persona_instance_id == "inst-1"
    assert opened[0].new_session is True and opened[0].session_id is None and opened[0].select_session is True
    assert send_queue.find("persona_chat_opened", run.run_id.partition("/")[2]) is not None


def test_a_missing_agent_one_of_another_machine_and_a_drain_are_refused_with_nothing_sent(recorded_owner):  # noqa: F811
    """Killing mutation: ``_ready_on`` skips ``can_start`` -> another machine's agent is run here, red."""
    draining = [False]
    executor = PersonaTurnExecutor(draining=lambda: draining[0], instances=_Instances(
        _instance(), _instance("inst-far", runtime_root="Z:/another/machine/store"), _instance("inst-blank", runtime_root="")))
    assert executor.can_start("inst-1") is None

    def refused(agent):
        with pytest.raises(WorkRefused) as caught:
            executor.submit_from(recorded_owner, _assignment(persona_instance_id=agent), {})
        assert executor.can_start(agent) is caught.value.reason
        return caught.value.reason

    assert {refused(agent) for agent in ("inst-gone", "inst-far", "inst-blank")} == {Reason.PERSONA_UNAVAILABLE}
    draining[0] = True
    assert refused("inst-1") is Reason.DRAIN_BEGUN
    assert recorded_owner.sent == recorded_owner.made == []


def test_render_brief_is_under_forty_lines_and_names_the_row_and_pointers():
    long = Brief(title="fix the thing", objective="\n".join(f"step {i}" for i in range(100)),
                 inputs=(ROW, *(f"`docs/p{i}.md`" for i in range(20))), constraints=("one", "two", "three", "four"),
                 acceptance="the suite is green")
    text = render_brief(Assignment(tuple(RowRef("repo", "q.md", f"RT-{i}") for i in range(9)), "inst-1", long, "r"))
    lines = text.split("\n")
    assert len(lines) <= BRIEF_MAX_LINES
    assert ROW in text and "`docs/p0.md`" in text and "RT-0" in text
    assert "`work_row`" in text and "```work_report" not in lines
    short = render_brief(_assignment())
    assert "Make it work." in short and "`docs/plan.md`" in short and len(short.split("\n")) <= BRIEF_MAX_LINES


def test_a_rows_skills_are_lent_to_its_run_and_an_unloadable_one_refuses_it_with_nothing_sent(recorded_owner):  # noqa: F811
    """p10-work S1. Killing mutation: ``_submit_from`` sets the goal before it asks ``_lent_skills`` -> the chat keeps
    the goal of a run that never came, red."""
    home, _agent = agent_with_profile("neko")
    for base in (home, get_hermes_home()):  # the check reads this process's home, the loader the agent's
        (base / "skills" / "greeter").mkdir(parents=True)
        (base / "skills" / "greeter" / "SKILL.md").write_text(
            "---\nname: greeter\ndescription: greets\n---\nBow first.\n", encoding="utf-8")
    agent = mint_placed_instance("neko")
    executor = PersonaTurnExecutor()
    with pytest.raises(WorkRefused) as refused:
        executor.submit_from(recorded_owner, _assignment(persona_instance_id=agent.id, skills=("ghost",),
                                                         goal_mode=GoalMode.UNTIL_DONE), {})
    assert refused.value.reason is Reason.SKILLS_NOT_LOADABLE and refused.value.data == {"rejected_skills": {"ghost": "unresolved"}}
    assert recorded_owner.sent == [] and recorded_owner.goals == {}

    def lent(request_id, **skills):
        run = executor.submit_from(recorded_owner, _assignment(request_id, persona_instance_id=agent.id, **skills), {})
        assert (recorded_owner.sent[-1]["session_id"], ROW in recorded_owner.sent[-1]["text"]) == (run.root_session_id, True)
        return json.loads(run_record_path(run.submission_id).read_text(encoding="utf-8"))["skill_prompt"]

    assert "Bow first." in lent("r1", skills=("greeter",)) and lent("r2") is None
