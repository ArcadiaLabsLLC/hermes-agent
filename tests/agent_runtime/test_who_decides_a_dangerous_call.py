"""Who decides a dangerous call, by what sent the turn it is in: the person who sent it (or the second model for them),
upstream's own settings when no person did (``approvals.cron_mode`` for a schedule, ``unattended_mode`` for the rest,
deny by default), and the person who wrote in a room. Upstream's real gate under a turn's own scopes; no model and no
gateway is started. That each sender's turn gets here under its name: ``test_unattended_approvals_on_the_owner``."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import no_person_sends, turn_starter
from agent_runtime.chat_turn.engine import run_context, turn_attendance
from agent_runtime.chat_settings import SessionControlStore, session_approval_scope
from agent_runtime.turn_run.authority_policy import _attendance
from agent_runtime.vocabulary import CALLER_UNKNOWN, LOCAL_CONSOLE, RpcCaller
from approval import gate

TOOLS = ["terminal", "code"]


@pytest.fixture
def judge(monkeypatch):
    """The second model, always yes, and which commands it was asked about."""
    asked = []
    monkeypatch.setattr("approval.gate._smart_verdict", lambda command, *_a: asked.append(command) or "approve")
    return asked


@pytest.fixture
def asks(tmp_path, monkeypatch, judge):
    """``asks(sent_as, by=, requester=, then=, **run)``: the gate's answer to a call that wipes a folder, in a turn of a
    chat on Smart sent as *sent_as*; ``then``: what else to look at in that turn. ``asks.answer``: what the person says
    to a question (None: nothing); ``asks.questions`` counts them; ``asks.set(line)`` changes ``approvals``."""
    from agent_runtime.chat_settings import session_controls

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "store"))
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: True)
    caller = [LOCAL_CONSOLE]
    monkeypatch.setattr(run_context, "turn_requester", lambda: caller[0])

    def told(chat, _data, **_how):
        asks.questions += 1
        if asks.answer:
            gate.resolve_gateway_approval(chat, asks.answer)

    monkeypatch.setattr(session_controls, "_notify_root", told)

    def settings(line=""):
        (tmp_path / "config.yaml").write_text(f"approvals: {{mode: smart, timeout: 0{line}}}\n", encoding="utf-8")

    def asks(sent_as, by="terminal", requester=LOCAL_CONSOLE, then=None, **run):
        caller[0] = requester
        with _attendance(None, sent_as, run), session_approval_scope(
                "c1", person_answers=turn_attendance.person_must_answer()):
            if then is not None:
                return then()
            return (gate.check_all_command_guards(f"rm -rf {tmp_path}/x", "local") if by == "terminal" else
                    gate.check_execute_code_guard("import shutil; shutil.rmtree('/x')", "local"))

    settings()
    asks.set, asks.questions, asks.answer = settings, 0, None
    yield asks
    gate.clear_session("c1")


@pytest.mark.parametrize("by", TOOLS)
@pytest.mark.parametrize("sent_as, setting", [
    ("sched:1", "cron_mode"), ("work:row:1", "unattended_mode"), ("lens:1", "unattended_mode"),
    ("dispatch:1", "unattended_mode"), ("delivery:1", "unattended_mode"), ("run:1", "unattended_mode"),
    ("lent:work:1", "unattended_mode"), ("newkind:1", "unattended_mode")])
def test_a_turn_no_person_sent_goes_by_its_setting_and_never_by_the_second_model(asks, judge, sent_as, setting, by):
    """Killing mutations: drop either seam in ``approval.context``, or answer None for an id of no known kind."""
    refused = asks(sent_as, by)
    assert refused["approved"] is False and f"approvals.{setting}: approve" in refused["message"]
    other = "unattended_mode" if setting == "cron_mode" else "cron_mode"
    asks.set(f", {other}: approve")
    assert asks(sent_as, by)["approved"] is False
    asks.set(f", {setting}: approve")
    assert asks(sent_as, by)["approved"] is True
    assert judge == [] and asks.questions == 0


@pytest.mark.parametrize("by", TOOLS)
@pytest.mark.parametrize("sent_as, run", [
    ("0b7c1a", {}), ("lent:0b7c1a", {}), ("msg:telegram:1", {}), ("dispatch:1", {"no_person": False})])
def test_a_turn_a_person_is_behind_is_judged_as_before(asks, judge, sent_as, run, by):
    assert asks(sent_as, by, **run)["approved"] is True
    assert len(judge) == 1 and asks.questions == 0


def test_the_developer_edition_is_as_it_was(asks, judge, monkeypatch):
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: False)
    assert asks("work:row:1")["approved"] is True and len(judge) == 1


@pytest.mark.parametrize("by", TOOLS)
def test_a_room_asks_the_person_who_wrote_there_and_nobody_else_decides(asks, judge, by):
    assert asks("discussion:1", by)["approved"] is False and asks.questions == 1  # nobody answered in time
    asks.answer = "once"
    assert asks("discussion:1", by)["approved"] is True and asks.questions == 2
    # No person wrote in it: refused at once.
    refused = asks("discussion:1", by, requester=RpcCaller(kind=CALLER_UNKNOWN))
    assert refused["approved"] is False and "approvals.unattended_mode: approve" in refused["message"]
    assert asks.questions == 2 and judge == []


@pytest.mark.parametrize("first, holds", [("sched:1", True), ("0b7c1a", False)])
def test_the_first_senders_word_holds_down_a_chain_of_agents(asks, judge, first, holds):
    """Each agent's message records what its own turn is (``no_person_sends``), which the next turn reads."""
    second = asks(first, then=no_person_sends)
    third = asks("dispatch:1", then=no_person_sends, no_person=second)
    assert (second, third) == (holds, holds)
    assert asks("dispatch:2", no_person=third)["approved"] is not holds and len(judge) == (not holds)
    assert asks("dispatch:3", no_person="false")["approved"] is False  # only a recorded False is a person's


def test_a_chats_own_mode_decides_when_a_person_sends_there(asks, judge):
    SessionControlStore().update("c1", "approval_mode", "manual")
    assert asks("0b7c1a")["approved"] is False and asks.questions == 1
    SessionControlStore().update("c1", "approval_mode", "off")
    assert asks("0b7c1a")["approved"] is True and asks.questions == 1 and judge == []


def test_a_work_tasks_next_round_is_the_work_tasks(asks, monkeypatch):
    """What the owner queues itself after a Work run carries no name of its own."""
    def row(seq, sender, request_id):
        return SimpleNamespace(seq=seq, admission_id=f"a{seq}", request_id=request_id, principal_id=sender, payload={})

    rows = [row(1, "person", "0b7c1a"), row(2, "person", "work:row:1"), row(3, "automation:x", "r"), row(4, "person", "late")]
    owner = SimpleNamespace(sessions={"chat": SimpleNamespace(event_stream=SimpleNamespace(execution={"admission_id": "a3"}))})
    monkeypatch.setattr("gateway.session_persistence.authority_persistence",
                        lambda _owner: SimpleNamespace(admissions=SimpleNamespace(list=lambda **_how: rows)))
    with _attendance((owner, "chat", 1), None, {}):
        assert turn_starter() == "a Work task"


@pytest.mark.parametrize("named, by_a_person, starter", [
    ("agent-chat-send-1", True, None), ("0b7c1a", True, None), ("msg:telegram:1", False, None),
    ("newkind:1", True, "something"), ("0b7c1a", False, "something"), (None, True, "something"),
    ("work:1", True, "a Work task"), ("discussion:1", True, None), ("discussion:1", False, "a group chat"),
    ("lent:0b7c1a", True, None), ("lent:0b7c1a", False, "something"), ("lent:work:1", True, "a Work task")])
def test_a_kind_nobody_named_counts_as_sent_by_no_person(named, by_a_person, starter):
    _starter, started_by_itself = turn_attendance._starter, turn_attendance.started_by_itself

    with started_by_itself(named, by_a_person=by_a_person):
        assert (_starter.get() or "").startswith(starter or "") and bool(_starter.get()) is bool(starter)


@pytest.mark.parametrize("dangerous, writes", [(False, False), (True, False), (True, True)])
def test_pushes_and_merges_are_an_answer_of_their_own(judge, tmp_path, monkeypatch, dangerous, writes):
    """The Developer Edition's two answers. An upstream wake keeps upstream's rule whatever they are."""

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    turn_attendance.leave_remote_writes_to_the_owners_answer()
    monkeypatch.setattr(turn_attendance, "DEVELOPER_HOLDS_DANGEROUS_CALLS", dangerous)
    monkeypatch.setattr(turn_attendance, "DEVELOPER_HOLDS_REMOTE_WRITES", writes)
    with turn_attendance.started_by_itself("work:1", by_a_person=True):
        ran = {command: gate.check_all_command_guards(command, "local")["approved"]
               for command in ("git push origin main", "gh pr merge 1", f"rm -rf {tmp_path}")}
    assert list(ran.values()) == [not writes, not writes, not dangerous]


@pytest.mark.parametrize("woken_by", ["process_notification", "delegation_result", None])
def test_a_wake_is_upstreams_own_rule_under_an_agents_smart_approvals(judge, woken_by, tmp_path, monkeypatch):
    """In every edition: what upstream starts itself is refused, whatever its chat's approvals are set to."""
    from agent_runtime.chat_tools import scoped_approval_policy
    from gateway import session_context

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    event = session_context._SESSION_TURN_EVENT.set(SimpleNamespace(turn_origin=lambda: woken_by, user_id="u"))
    try:
        with scoped_approval_policy("smart", gateway_session=True):
            verdict = gate.check_all_command_guards(f"rm -rf {tmp_path}", "local")
    finally:
        session_context._SESSION_TURN_EVENT.reset(event)
    assert verdict["approved"] is (woken_by is None) and len(judge) == (woken_by is None)
