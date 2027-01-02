"""The schedules and the Personal board of a computer are its own account's: every way in, from a device proven on that
account, one of another account, one that names the account without a proof, and with nobody signed in."""

from __future__ import annotations

import dataclasses
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from agent_runtime import chat_history, chats
from agent_runtime.install_roots import get_hermes_head_home
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from tests.agent_runtime.job_chats import every_job_has_a_chat
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401 - fixtures
from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 - fixture
from tests.agent_runtime.test_paired_account_writes import ACCOUNT, DEVICE_IDENTITY, _in_namespace, _paired
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - the fixtures
    MEMBER, STRANGER, _install, dev_persona, qa_persona, world)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE

CONSOLE = RpcContext(connection_key="op")
ARM = {"trigger": {"kind": "every", "minutes": 60},
       "action": {"type": "persona_prompt", "persona_instance_id": "personainst_any", "prompt": "walnut"}}


def ask(context, method, **params):
    built = []
    context = dataclasses.replace(context, spawn_reply=lambda build: built.append(build) or True)
    frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)
    return built[0]() if built else frame


def reason(frame):
    return frame.get("error", {}).get("data", {}).get("reason")


def refused(frame):
    """Refused as the account's own, in words that say what to do."""
    return reason(frame) == "other_account" and "end this device's old pairing" in frame["error"]["data"]["detail"]


@pytest.fixture
def devices(world, monkeypatch):  # noqa: F811
    """``(own, others)``: the phone paired through the account; one of another account and one that only names it."""

    monkeypatch.setattr(caller_scope, "device_identity", DEVICE_IDENTITY)
    _in_namespace(monkeypatch, ACCOUNT)
    return _paired(MEMBER), [_paired(STRANGER, introduced=False), _paired(MEMBER, introduced=False)]


def test_the_schedules(devices, monkeypatch):
    own, others = devices
    every_job_has_a_chat(monkeypatch)
    assert ask(CONSOLE, "runtime.schedule.arm", key="daily", **ARM)["result"]["schedule"]["key"] == "daily"
    verbs = {"list": {}, "pause": {"key": "daily"}, "resume": {"key": "daily"}, "disarm": {"key": "daily"},
             "arm": {"key": "daily", **ARM, "replace": True}, "move": {"key": "daily", "chat_id": "chat-2"}}
    kept = ask(CONSOLE, "runtime.schedule.list")["result"]
    for device in others:
        for verb, params in verbs.items():
            told = ask(device, f"runtime.schedule.{verb}", **params)
            assert refused(told), verb
            assert "walnut" not in json.dumps(told) and "daily" not in json.dumps(told), verb
    assert ask(own, "runtime.schedule.list")["result"] == kept == ask(CONSOLE, "runtime.schedule.list")["result"]
    _in_namespace(monkeypatch, "base")  # nobody is signed in here: no device is proven, the computer keeps its own
    assert reason(ask(own, "runtime.schedule.list")) == "signed_out_here"
    assert ask(CONSOLE, "runtime.schedule.list")["result"] == kept
    _in_namespace(monkeypatch, ACCOUNT)
    for verb in ("pause", "resume", "arm", "disarm"):
        assert "result" in ask(own, f"runtime.schedule.{verb}", **verbs[verb]), verb


def test_a_job_is_its_persons(world, monkeypatch):  # noqa: F811
    """Two people use one launch profile on this computer: each is told of their own jobs and changes those alone."""
    from agent_runtime.work_schedules import schedule_store

    _in_namespace(monkeypatch, "shared-profile")
    every_job_has_a_chat(monkeypatch)
    owners = {"job-chat-1": MEMBER, "job-chat-2": None}

    @contextmanager
    def opened(chat, **_):
        if chat not in owners:
            raise chats.ChatNotFound("session_not_found")
        yield SimpleNamespace(root=chat), None
    monkeypatch.setattr(chats, "open_chat", opened)
    monkeypatch.setattr(chats, "recorded_client_scope", owners.get)
    monkeypatch.setattr(chat_history, "chat_owner_refusal", lambda *_a, **_k: None)

    def told(person):
        answer = ask(CONSOLE, "runtime.schedule.list", client_scope=person)["result"]
        return [job["key"] for job in answer["schedules"]], answer["others"]

    for person, key in ((MEMBER, "mine"), (STRANGER, "theirs")):
        made = ask(CONSOLE, "runtime.schedule.arm", key=key, client_scope=person, chat_id="any", **ARM)["result"]["schedule"]
        assert "account" not in made
    assert (told(MEMBER), told(STRANGER)) == ((["mine"], 1), (["theirs"], 1))
    verbs = {"pause": {}, "resume": {}, "disarm": {}, "move": {"chat_id": "any"}, "arm": ARM,
             "arm ": {**ARM, "replace": True}}
    for verb, params in verbs.items():
        no = ask(CONSOLE, f"runtime.schedule.{verb.strip()}", key="mine", client_scope=STRANGER, **params)
        assert reason(no) == "other_account" and "walnut" not in json.dumps(no), verb
    assert schedule_store.load_one("mine").enabled
    assert "result" in ask(CONSOLE, "runtime.schedule.pause", key="mine", client_scope=MEMBER)
    assert told(STRANGER) == (["theirs"], 0)  # one that does not run is not counted
    assert "result" in ask(CONSOLE, "runtime.schedule.move", key="theirs", client_scope=STRANGER, chat_id="any")
    # Jobs of before name no account: the chat's says whose, and one without a chat that can be read is nobody's here.
    mine = schedule_store.load_one("mine").evolve(account=None, enabled=True)
    schedule_store.remove("mine"), schedule_store.remove("theirs")
    for key, chat in (("by-chat", "job-chat-1"), ("open", "job-chat-2"), ("lost", "gone"), ("older", None)):
        schedule_store.save(mine.evolve(key=key, chat_id=chat))
    assert (told(MEMBER), told(STRANGER)) == ((["by-chat", "open"], 2), (["open"], 3))
    _in_namespace(monkeypatch, ACCOUNT)  # a home that is one account's alone
    assert told(MEMBER) == (["by-chat", "lost", "older", "open"], 0)
    assert len(ask(CONSOLE, "runtime.schedule.list")["result"]["schedules"]) == 4  # the command line names nobody


def test_who_may_write_from_a_platform(devices):
    """An outsider hears whose it is before the call looks at anything; the own account's device is let through to it."""
    own, others = devices
    named = {"platform": "telegram", "persona_instance_id": "personainst_ghost"}
    verbs = {"bot.list": {}, "bot.add": named, "person.allow": {**named, "user_id": "4711"},
             "person.revoke": {**named, "user_id": "4711"}, "switch": {"on": False}}
    for verb, params in verbs.items():
        for device in others:
            assert refused(ask(device, f"runtime.messaging.{verb}", **params)), verb
        for device in (own, CONSOLE):
            assert not refused(ask(device, f"runtime.messaging.{verb}", **params)), verb
    # Where the retired bridge kept its keys is a path on this computer: its own console alone is told.
    earlier = get_hermes_head_home() / "messaging" / "credentials.json"
    earlier.parent.mkdir(parents=True, exist_ok=True)
    earlier.write_text("{}", encoding="utf-8")
    told = [ask(device, "runtime.messaging.bot.list")["result"]["earlier_setup"] for device in (own, CONSOLE)]
    assert told == [None, str(earlier)]


def test_the_personal_board(devices):
    own, others = devices
    from agent_runtime.work.boards.model import WorkScope
    from agent_runtime.work.boards.service import personal_scope

    install = _install()
    board = {"install_id": install, "owner": personal_scope(install).owner}
    assert "result" in ask(CONSOLE, "runtime.work.create_brain", **board, request_id="made")
    of_an_agent = {"install_id": install, "kind": "agent", "assignee": "persona:dev"}
    linking = {"install_id": install, "owner": WorkScope(install, WORKSPACE).owner, "workspace_id": WORKSPACE}

    def boards(answer):
        return {row["workspace_id"] for row in answer["owners"]}

    def linkable(answer):
        return {row["owner_label"] for row in answer["available"]}

    for device in [CONSOLE, own]:
        whole = ask(device, "runtime.work.capabilities")["result"]
        assert "personal" in boards(whole) and whole["personal_board"]["state"] == "present"
        assert "result" in ask(device, "runtime.work.list", **board)
        agent = ask(device, "runtime.work.list", **of_an_agent)["result"]
        assert "personal" in boards(agent) and "personal_board" not in agent
    links = ask(own, "runtime.work.board_links", **linking)["result"]
    assert "Personal" in linkable(links) and "personal_board" not in links
    for device in others:
        for method in ("capabilities", "list"):
            told = ask(device, f"runtime.work.{method}", **(of_an_agent if method == "list" else {}))["result"]
            assert "personal" not in boards(told) and WORKSPACE in boards(told)
            assert told["personal_board"]["reason"] == "other_account" and told["personal_board"]["detail"]
        told = ask(device, "runtime.work.board_links", **linking)["result"]
        assert "Personal" not in linkable(told) and told["personal_board"]["reason"] == "other_account"
        for verb in ("list", "inspect", "start", "claim", "done", "create_brain", "pull"):
            told = ask(device, f"runtime.work.{verb}", **board, request_id="r", task_id="T-1", title="x")
            assert refused(told), verb


def test_an_agents_row_on_the_personal_board(devices, monkeypatch):
    """An agent marks the row it holds there in a turn of this computer or a phone of its own, and for nobody else."""

    from agent_runtime.chat_turn import turn_authority_scope
    from agent_runtime.work.boards import row_tool
    from agent_runtime.work.boards.service import personal_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.test_work_service import call
    from tests.agent_runtime.work_engine_support import LendingExecutor

    own, others = devices
    board = {"install_id": _install(), "owner": personal_scope(_install()).owner}
    assert "result" in ask(CONSOLE, "runtime.work.create_brain", **board, request_id="made")
    agent = mint_instance("alice")
    task = ask(CONSOLE, "runtime.work.start", **board, request_id="t", title="Walnut")["result"]["task"]["id"]
    call(SimpleNamespace(scope=board, executor=LendingExecutor()), "claim", request_id="c", slot="brain", task_id=task,
         who=f"persona:{agent.id}")
    monkeypatch.setattr(row_tool, "_calling_instance", lambda: agent)

    def marks(requester, turn, **args):
        monkeypatch.setattr(row_tool, "_turn_key", lambda: turn)
        with turn_authority_scope(requester, ""):
            return json.loads(row_tool.handle_work_row({"workspace_id": "personal", "slot": "brain", "task_id": task,
                                                       **args}))

    for number, device in enumerate(others):
        for task_id in (task, "T-none"):  # nor does it learn which rows are there
            told = marks(device.caller, f"o{number}", op="done", result="x", task_id=task_id)
            assert told["error"] == "other_account" and "Walnut" not in json.dumps(told)
    assert "task" in marks(own.caller, "m1", op="set_status", status="DECISION", reason="salt?")
    assert "ending" in marks(None, "m2", op="done", result="cracked")


def test_a_scheduled_run_in_a_chat_both_accounts_read(devices, monkeypatch):
    """The other account sees that something runs there, not which schedule, and does not stop it."""

    from agent_runtime import chats
    from agent_runtime.running_work.running import lanes_schedule
    own, others = devices
    row = ("sess_shared", "sched:daily@1", "daily", {"schedule": "daily", "fire": "daily@1", "work": None},
           "2026-12-23T10:00:00+00:00", False)
    monkeypatch.setattr(lanes_schedule, "scheduled_sends", lambda: [row])
    monkeypatch.setattr(chats, "account_reads_chat", lambda chat, scope: chat == "sess_shared", raising=False)

    def runs(device, method):
        told = ask(device, method)["result"]
        return [row for row in told.get("items") or told["rows"] if row["kind"] == "scheduled_turn"]

    for method in ("runtime.work.running.list", "runtime.work.running.scoped"):
        assert runs(own, method)[0]["label"] == "scheduled: daily"
        for device in others:
            (told,) = runs(device, method)
            assert told["label"] == "a scheduled run" and "daily" not in json.dumps(told)
    for work_id in (runs(own, "runtime.work.running.list")[0]["work_id"], told["work_id"]):
        assert {reason(ask(device, "runtime.work.cancel", work_id=work_id)) for device in others} == {"other_account"}


@pytest.mark.timeout(90)  # a real gateway start and its five turns: about 40 s, the start 25 of them
@pytest.mark.parametrize("persona_turns", ["toolsets:\n- harness_core\n- schedule\n"], indirect=True)
def test_an_agent_uses_the_schedules_for_its_own_account_alone(persona_turns, seat, monkeypatch):  # noqa: F811
    """Mutation: leave the device out of ``_sender`` and the phone's own agent is refused them."""

    from tests.agent_runtime import test_device_chat_link as link
    from tests.agent_runtime.test_authority_turn_requester import _PEER, _automatic_turn

    authority, model, _persona = persona_turns
    _in_namespace(monkeypatch, ACCOUNT)
    pair = link._pair
    monkeypatch.setattr(link, "_pair", lambda scope: pair(scope, for_device_id="acctdev_phone"))
    mine = link._Link(authority, MEMBER)
    chat = mine.chat(seat)
    assert "result" in ask(CONSOLE, "runtime.schedule.arm", key="daily", chat_id=chat, **ARM)

    def lists(turn, **args):
        model.script = [{"tool": "schedule_manage", "args": {"action": "list", **args}}, {"text": "done"}]
        turn()
        return json.loads(model.tool_results()[-1])

    authority.identity = _PEER
    # Every device here is this account's, so the chat may ask; nobody says whose it is, so it reads only itself.
    assert lists(authority.turn)["schedules"] == []
    monkeypatch.setattr(link, "_pair", pair)
    named = link._Link(authority, MEMBER)  # it names the account; nothing proves it
    named.ask("session.resume", session_id=chat)
    assert lists(lambda: mine.turn(chat, text="which"))["schedules"]
    for turn in (lambda: named.turn(chat, text="which"), authority.turn,
                 lambda: authority.run(_automatic_turn(authority, chat))):
        assert lists(turn)["error"] == "other_account"
    # A schedule that waits for a chat names one that its agent may read, as a person's own does.
    theirs = link._Link(authority, STRANGER).chat(seat)
    armed = {root: lists(lambda: mine.turn(chat, text="when it rests"), action="arm", key="rests", prompt="water the plants", where="here",
                         persona_instance_id=seat, trigger={"kind": "when_idle", "root": root}) for root in (theirs, "sess_none", chat)}
    assert armed[theirs]["error"] == armed["sess_none"]["error"] == "schedule_invalid"
    assert armed[theirs]["detail"] == armed["sess_none"]["detail"] and armed[chat]["schedule"]["trigger"]["root"] == chat
    # It is this agent copy's own; the person's it only reads.
    assert armed[chat]["schedule"]["armed_by"] == f"tool:schedule_manage:{seat}"
    told = {key: lists(lambda: mine.turn(chat, text="hold it"), action="pause", key=key) for key in ("daily", "rests")}
    assert told["daily"]["error"] == "scope_denied" and told["rests"]["schedule"]["enabled"] is False


def test_a_job_keeps_to_the_accounts_own_chats(devices, monkeypatch):
    """While a device of another account is paired, a chat that names no account is read there too."""

    from agent_runtime.devices import peer_store_root, remove_device
    from agent_runtime.work import WorkRefused
    from agent_runtime.work_schedules.job_chat import chat_to_run_in
    from tests.agent_runtime.chat_seed import agent_with_profile, chat_store, stored_chat

    own, others = devices
    _home, agent = agent_with_profile("neko")
    chats = {whose: stored_chat(chat_store(), f"persona_chat_{agent.id}_{number:012x}", "neko", client_scope=whose)
             for number, whose in enumerate((MEMBER, STRANGER, None))}

    def answers(whose):
        try:
            return chat_to_run_in(chats[whose]).account == whose
        except WorkRefused as no:
            return no.reason.value

    assert [answers(whose) for whose in chats] == [True, "other_account", "other_account"]
    with monkeypatch.context() as patch:
        _in_namespace(patch, "base")
        assert {answers(whose) for whose in chats} == {"signed_out_here"}
    for device in others:
        remove_device(peer_store_root(), device.caller.device_id)
    assert [answers(whose) for whose in chats] == [True, "other_account", True]
