"""A two-agent table whose members' turns run on a real session authority (``DiscussionService(authority=...)``)."""
import json
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.discussions import DiscussionError, DiscussionService, NativeContext, console_actor_id
from agent_runtime.vocabulary import STDIO_OWNER
from tests._downstream.load_wait import wait_for
from tests.agent_runtime import session_owner as authority_fixture
from tests.agent_runtime.discussion_principal import call
from tests.agent_runtime.one_owner import own_owner, persona_turns, shared_owner  # noqa: F401

pytestmark = pytest.mark.timeout(90)
OWNER = "a" * 64


def wait_until(done, timeout=45):
    """A look at the room takes 30 ms of the process its members' turns run in: seldom, they are twice as fast."""
    return wait_for(done, timeout, interval=.2, what="the room")


class _Table:
    def __init__(self, serve, model, seats):
        self.serve, self.model, self.seats = serve, model, seats
        self.service = serve()
        self.actor = console_actor_id(STDIO_OWNER)

    def open(self, topic, **settings):
        self.run = call(self.service, "run.start_room", dict(
            workspace_id="ws", idempotency_key=uuid.uuid4().hex, topic=topic, client_scope=OWNER,
            spec=dict(name="Table", participants=self.seats, settings=dict(
                rounds=1, user_participates=True, allow_invitations=True, moderator=None) | settings)),
            actor_id=self.actor)["run"]["run_id"]
        wait_until(lambda: self.view["run"]["phase"] == "open")
        self.members = self.service.runs.members(self.run)

    @property
    def view(self):
        return self.service.view("ws", self.run)

    def tell(self, op, **values):
        return call(self.service, "run." + op, dict(
            workspace_id="ws", run_id=self.run, client_scope=OWNER, idempotency_key=uuid.uuid4().hex,
            expect_revision=self.service.runs.get(self.run)["revision"], **values), actor_id=self.actor)

    def reply(self, op, task, **values):
        return self.tell(op, native_id=task["native_id"], task_id=task["task_id"], generation=task["generation"], **values)

    def asked(self):
        wait_until(lambda: any(t["question"] for t in self.view["tasks"]), timeout=60)
        return next(t for t in self.view["tasks"] if t["question"])

    def finished(self):
        wait_until(lambda: self.events and self.events[-1]["kind"] == "room.activity", timeout=60)
        return [t["status"] for t in self.view["tasks"]]

    @property
    def events(self):
        return self.view["log"]["events"]

    def said(self):
        return [e["payload"]["text"] for e in self.events if e["kind"] == "message.member"]


@pytest.fixture
def mimi(monkeypatch):
    """A second persona with a profile and a model of its own, made before the owner takes the two in."""
    def make(home):
        from agent_runtime.agents import AgentStore
        from agent_runtime.vocabulary import AgentPersona
        from hermes_cli.profiles import create_profile, get_profile_dir

        profile = home.name.replace("neko", "mimi")
        create_profile(profile, no_alias=True, no_skills=True)
        config = (home / "config.yaml").read_text(encoding="utf-8") + "approvals:\n  mode: manual\n"
        (home / "config.yaml").write_text(config, encoding="utf-8")
        (get_profile_dir(profile) / "config.yaml").write_text(
            config.replace("test-model", "mimi-model"), encoding="utf-8")
        AgentStore().save(AgentPersona(id="mimi", display_name="Mimi", role="agent", hermes_profile=profile))

    monkeypatch.setattr(authority_fixture, "_before_start", [make])


@pytest.fixture
def table(mimi, persona_turns):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.chat_binding import bind_chat
    from agent_runtime.install_roots import ensure_install_identity, roots
    from hermes_constants import get_hermes_home
    from tests.agent_runtime.office_seed import seed_workspace_record

    authority, model, _persona = persona_turns
    install, store, seats = ensure_install_identity(roots.store_root()).install_id, PersonaInstanceStore(), []
    seed_workspace_record("ws")
    for name in ("neko", "mimi"):
        agent = bind_chat(store, persona_id=name, persona_instance_id=f"personainst_{name}_agent_1",
                          session_id=f"persona_chat_personainst_{name}_agent_1_0123456789ab")
        agent.workspace_id = "ws"
        store.update(agent)
        seats.append(dict(install_id=install, instance_id=agent.id))
    owner = AuthorityClient(authority.held["runner"], authority.loop)
    made = _Table(lambda: DiscussionService(NativeContext(roots.store_root(), get_hermes_home(), install),
                                            active_poll_interval=.1, authority=owner), model, seats)
    made.service.start()
    yield made
    made.service.close()


def test_a_table_asks_the_person_and_concludes(table):
    from agent_runtime.chat_binding import readable_profile_chats

    table.model.script = [{"tool": "clarify", "args": {"questions": [{"question": "Which?", "choices": ["A", "B"]}]}},
                          {"text": "Neko says A, the password: zebra-9911 too"}, {"text": "Mimi agrees"}, {"text": "We take A"}]
    table.open("pick one", moderator=table.seats[0], synthesize=True)
    task = table.asked()
    assert task["question"]["question"] == "Which?"
    table.reply("answer", task, answer="A please")

    assert table.finished() == ["settled"] * 3
    # MUTATION: hand the receipt's text on as it is and the room shows the password.
    assert table.said() == ["Neko says A, the password: [redacted] too", "Mimi agrees", "We take A"]
    assert "A please" in table.model.tool_results()[0]
    assert [body["model"] for body in table.model.requests] == ["test-model", "test-model", "mimi-model", "test-model"]
    chat, home = table.members[0]["session_id"], authority_fixture.home_of("neko")
    assert readable_profile_chats(home, [chat], client_scope=OWNER) == {chat}  # the room owner's, and nobody else's
    assert not readable_profile_chats(home, [chat], client_scope="b" * 64)


def test_a_stopped_or_overdue_member_leaves_no_late_reply_and_the_table_goes_on(table, tmp_path, monkeypatch):
    from tui_gateway import hosted_room_driver

    release = threading.Event()
    table.model.script = [{"held": release, "text": "too late"}]
    table.open("slow")
    wait_until(lambda: table.model.requests)
    table.tell("stop")
    wait_until(lambda: table.view["run"]["phase"] == "paused")
    release.set()
    time.sleep(1)  # the late reply would be here
    assert [t["status"] for t in table.view["tasks"]] == ["cancelled"] and not table.said()

    # An unanswered approval is a no: it ends with the turn's own limit, and the next member speaks.
    # MUTATION: approve what still waits in ``AuthorityMemberRPC.interrupt`` and the folder is gone.
    kept = tmp_path / "kept"
    kept.mkdir()
    table.model.script = [{"tool": "terminal", "args": {"command": f"rm -rf {kept}"}}, {"text": "Mimi goes on"}]
    table.tell("send", message="go on")
    table.asked()
    limit = table.service.runtime.turn_timeout_seconds
    monkeypatch.setattr(hosted_room_driver, "time", SimpleNamespace(  # the room's half hour goes by
        time=time.time, monotonic=lambda: time.monotonic() + limit))
    wait_until(lambda: "Mimi goes on" in table.said(), timeout=90)
    assert kept.exists()
    failed = next(e for e in table.events if e["kind"] == "turn.failed")
    assert "time limit" in failed["payload"]["error"]


def test_a_members_model_is_its_chats_own(table):
    table.open("")
    member = table.members[0]["member_id"]

    def facts():
        return call(table.service, "run.member_models", dict(
            workspace_id="ws", run_id=table.run, member_id=member, client_scope=OWNER), actor_id=table.actor)["facts"]

    before = facts()
    assert json.loads(before["current_model_id"])[1] == "test-model" and before["reasoning_effort"] == "high"
    assert before["usage"] == {}  # nothing measured yet
    # MUTATION: leave a refused pick unknown (``member_models._select``) and the next pick is refused busy.
    for refused in (dict(reasoning_effort="no-such-level"), dict(model_id='["custom","not-offered"]')):
        with pytest.raises(DiscussionError):
            table.tell("member_model", member_id=member, **refused)
    table.tell("member_model", member_id=member, reasoning_effort="low")
    assert facts()["reasoning_effort"] == "low"
    table.tell("send", message="go")
    table.finished()
    assert [(b["model"], b["reasoning_effort"]) for b in table.model.requests] == [("test-model", "low"), ("mimi-model", "high")]
    # MUTATION: leave the meter out (``authority_members.member_model``) and Eternia shows no context for the member.
    usage = facts()["usage"]
    assert set(usage) == {"context_used", "context_max"} and 0 < usage["context_used"] < usage["context_max"]


def test_a_room_says_which_step_of_a_member_was_stopped(table, tmp_path):
    from agent_runtime.chat_tools import ChatToolPermissionStore
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.serve_methods import RpcContext, serve_rpc
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    table.open("")
    member = table.members[0]
    ChatToolPermissionStore().set(persona_id="neko", session_id=member["session_id"], mode="read_only", reason="test")
    write = {"tool": "write_file", "args": {"path": str(tmp_path / "x"), "content": "x"}}
    # A step stopped twice for one reason is told once; what a tool says of itself is no reason.
    table.model.script = [write, write, {"tool": "read_file", "args": {"path": "[refused: level]"}}, {"text": "I cannot"}, {"text": "ok"}]
    table.tell("send", message="write it")
    table.finished()

    def told():
        return {task["member_id"]: task.get("stopped") for task in table.view["tasks"]}

    # MUTATION: leave ``tool.extra`` out of ``_follow`` and the room shows a finished turn and nothing else.
    [step] = told()[member["member_id"]]
    assert (step["tool"], step["code"], step["level"], step["group"]) == ("write_file", "level", "look", "file")
    assert set(step) == {"tool", "code", "text", "level", "group"} and "Look only" in step["text"]
    assert told()[table.members[1]["member_id"]] is None and not (tmp_path / "x").exists()

    # No message of a room is a person's own to the member, so a right for the next reply is never used there.
    def level(**change):
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "1", "method": "runtime.operator.conversation.level.set",
            "params": {**change, "install_id": ensure_install_identity(roots.store_root()).install_id, "workspace_id": "ws",
                       "persona_id": "neko", "persona_instance_id": member["instance_id"], "client_scope": OWNER,
                       "session_id": member["session_id"]}},
            RpcContext(caller=LOCAL_CONSOLE, discussions=lambda: table.service))

    # MUTATION: answer False in ``RunStore.has_member_chat`` and the right is given and stays for good.
    assert level(allow_next_reply=True)["error"]["data"]["reason"] == "discussion_has_no_next_reply"
    assert level(level="every")["result"]["level"] == "every"

    # The member's next turn is what the room shows from then on.
    table.model.script = [{"text": "fine"}, {"text": "ok"}]
    table.tell("send", message="go on")
    table.finished()
    assert set(told().values()) == {None}


def test_a_room_approves_one_command_and_only_an_account_that_may_run_takes_turns(table, tmp_path, monkeypatch):
    from agent_runtime.workspace_access import Intent

    kept = tmp_path / "kept"
    kept.mkdir()
    table.model.script = [{"tool": "terminal", "args": {"command": f"rm -rf {kept}"}}]
    table.open("wipe")
    task = table.asked()
    assert task["question"]["request"]["params"]["choices"] == ["once", "deny"]
    # MUTATION: leave it out of ``approval_question`` and the room reads the rule's own name.
    assert task["question"]["request"]["params"]["summary"] == f"Deletes {kept} for good, with everything in it."
    request = task["question"]["request"]["id"]
    with pytest.raises(DiscussionError):
        table.reply("respond", task, request_id=request, result={"choice": "always"})
    table.reply("respond", task, request_id=request, result={"choice": "deny"})
    table.finished()
    assert kept.exists()

    # Demoted after the message was taken: the member's turn asks again, on the room's own worker.
    asked, read = len(table.model.requests), table.service.context.authorized_workspaces
    monkeypatch.setattr(table.service.context, "authorized_workspaces", lambda reader, *, intent=None, **named: (
        {} if intent is Intent.RUN and threading.current_thread() is not threading.main_thread()
        else read(reader, intent=intent, **named)))
    table.tell("send", message="again")
    wait_until(lambda: table.view["run"]["phase"] == "paused")
    assert len(table.model.requests) == asked


def test_a_member_acts_for_whoever_sent_the_message_and_their_eternia_alone_answers(table, monkeypatch):
    from agent_runtime.app_functions import launcher_app_functions as laf
    from agent_runtime.turn_run import authority_policy
    from agent_runtime.discussions import requesting_launcher
    from agent_runtime.vocabulary import RpcCaller
    from tests.agent_runtime.test_launcher_app_functions import _Launcher

    seen, requester = [], authority_policy._turn_requester
    monkeypatch.setattr(authority_policy, "_turn_requester", lambda owner: seen.append(requester(owner)) or seen[-1])
    table.open("")
    neko = {"mode": "reply", "members": [table.members[0]["member_id"]]}
    sent, senders = [], [STDIO_OWNER, RpcCaller(kind="device", device_id="phone", device_kind="device"),
                         RpcCaller(kind="device", device_id="bot", device_kind="channel")]
    for caller in senders:
        table.actor, link = console_actor_id(caller), _Launcher()
        sent.append(link)
        table.model.script = [{"tool": "launcher_navigation_open", "args": {"page": "library"}}, {"text": "opened"}]
        with requesting_launcher(laf.LauncherLink(link, laf.ORIGIN_LOCAL).request):
            table.tell("send", message="open it", response=neko)
        wait_until(lambda: len(table.said()) == len(sent), timeout=60)
    assert [caller.kind for caller in seen] == ["local_console", "device", "unknown"]
    opened = [[f for f in link.sent if f.get("method") == "launcher.navigation.open"] for link in sent]
    assert [len(frames) for frames in opened] == [1, 1, 1]  # each asked once, and only for its own message

    table.model.script = [{"tool": "launcher_navigation_open", "args": {"page": "library"}}, {"text": "could not"}]
    table.tell("send", message="again", response=neko)  # sent from no Eternia: nobody is asked
    wait_until(lambda: len(table.said()) == 4, timeout=60)
    assert sum(len([f for f in link.sent if f.get("method") == "launcher.navigation.open"]) for link in sent) == 3


def _store_the_room_from_before_the_switch(table):
    """Put in the rows a room of two members left in ``state.db`` under the old engine (written by it, 2026-12-22): one
    round spoken, Neko's model and effort picked, and Neko's second turn waiting on a question."""
    rows = (Path(__file__).parent / "fixtures/room_from_before_the_switch.json").read_text(encoding="utf-8")
    stored = json.loads(rows.replace("INSTALL", table.seats[0]["install_id"]))
    with closing(table.service.runs.connect()) as conn, conn:
        for name, kept in stored.items():
            for row in kept:
                if isinstance(row, str):  # the table as that room's Hermes made it
                    conn.execute(row)
                    continue
                conn.execute(f"INSERT OR REPLACE INTO {name}({','.join(row)}) VALUES({','.join('?' * len(row))})",
                             list(row.values()))
    table.run = stored["mc_discussion_runs"][-1]["run_id"]
    table.members = table.service.runs.members(table.run)


@own_owner  # its stored rows name the profiles
def test_a_room_from_before_the_switch_opens_with_its_messages_and_takes_a_new_run(table):
    table.service.close()
    table.service = table.serve()
    _store_the_room_from_before_the_switch(table)
    assert table.said() == ["Neko before", "Mimi before"]
    config = authority_fixture.home_of("neko") / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("test-model", "newer-model"), encoding="utf-8")
    table.model.script = [{"text": "Mimi goes on"}]

    table.service.start()
    member = table.members[0]["member_id"]
    facts = call(table.service, "run.member_models", dict(
        workspace_id="ws", run_id=table.run, member_id=member, client_scope=OWNER), actor_id=table.actor)["facts"]
    assert facts["reasoning_effort"] == "low"  # asking changes nothing: the old turn is still to be settled
    # The question went with the old engine: its member failed, once and not run again, and the next one spoke.
    wait_until(lambda: len(table.said()) == 3, timeout=60)
    assert [e["kind"] for e in table.events].count("turn.failed") == 1
    assert [body["model"] for body in table.model.requests] == ["mimi-model"]
    table.tell("send", message="go on")
    wait_until(lambda: len(table.said()) == 5, timeout=60)
    turn = table.model.requests[1]
    assert (turn["model"], turn["reasoning_effort"]) == ("test-model", "low") and "lighthouse" in json.dumps(turn["messages"])
    assert table.said()[:3] == ["Neko before", "Mimi before", "Mimi goes on"]
    assert not table.view["progress"]["working_member_ids"]
