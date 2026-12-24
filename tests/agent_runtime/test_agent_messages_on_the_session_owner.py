"""One agent asks another while chats run on the session owner: the request and its reply are each one message there, by
the agent that wrote it, through a killed owner too (``agent_runtime.agent_requests``).

The owner is a real gateway in a process of its own; this process is the serve, whose pass is called by hand."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import pytest

from agent_runtime.turn_requests import AuthorityClient
from gateway.owner_identity import host_owner_subject
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner, world  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, _call
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401 (the fixture)
from tests.agent_runtime.session_owner import _signed_in

pytestmark = pytest.mark.timeout(120)  # an owner process starts in 12 to 30 s

ASK, REPLY = "How many rows?", "Forty-two rows."


class _Script:
    """What each agent answers, by the last thing it was told."""

    def __init__(self, model):
        self.model, self.says = model, []
        model.script = self

    def __bool__(self):
        return True

    def on(self, words, **step):
        self.says.insert(0, (words, step))

    def pop(self, _at):
        told = json.dumps(self.model.requests[-1]["messages"][-1])
        return next((step for words, step in self.says if words in told), {"text": "done"})

    def heard(self, words):
        return [body for body in self.model.requests if body["messages"][-1]["role"] == "user"
                and words in json.dumps(body["messages"][-1])]


def _send(**args):
    return {"tool": "agent_chat_send", "args": {"target": "personainst_mika_1", "message": ASK, **args}}


def _with_mika(model, home):
    """Agent ``mika`` beside the ``neko`` whose profile is at ``home``, and a copy of each; their homes."""
    from hermes_cli.profiles import create_profile, get_profile_dir

    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.vocabulary import AgentPersona, PersonaInstance

    create_profile("mika", no_alias=True, no_skills=True)
    homes = {"neko": home, "mika": get_profile_dir("mika")}
    (homes["mika"] / "config.yaml").write_text(_signed_in(model), encoding="utf-8")
    AgentStore().save(AgentPersona(id="mika", display_name="Mika", role="agent", hermes_profile="mika"))
    for name in homes:
        PersonaInstanceStore().write(PersonaInstance(id=f"personainst_{name}_1", persona_id=name, role="agent",
                                                     display_name=name.title(), runtime_root="", workspace_id="ws1"))
    return homes


def _talk(model, homes, test=""):
    """``(script, chat, tell, homes)``; the chats of another ``test`` are others."""
    client = AuthorityClient()

    def chat(name, account=None):
        return client.create_chat(homes[name], f"personainst_{name}_1", title=name, request_id=f"{name}-{account}{test}",
                                  client_scope=account)

    def tell(name, session_id, text, submission_id=f"typed{test}"):
        return client.submit(homes[name], session_id, text, subject=host_owner_subject(), submission_id=submission_id,
                             turn_author={"id": "you", "name": "You"})["admission_id"]

    return _Script(model), chat, tell, homes


def _switched_on(monkeypatch):
    from agent_runtime import agent_requests

    agent_requests.install_owner_route(agent_requests)
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])


@pytest.fixture
def two(start_owner, persona_turns, monkeypatch):  # noqa: F811
    """``(script, chat, tell, homes)``: agents of ``neko`` and ``mika``, whose chats an owner process runs."""
    held, model, _persona = persona_turns
    _switched_on(monkeypatch)
    return _talk(model, _with_mika(model, held.home))


def _older_chat(name):
    """A chat the old engine left in the chat head."""
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_session

    chat = f"persona_chat_personainst_{name}_1_0123456789ab"
    with open_persistence(profile_scope(home=Path(os.environ["HERMES_HOME"]))) as db:
        seed_session(db, chat, "agent_runtime_persona_chat", model_config={
            "client_scope": MINE, "persona_id": name, "persona_instance_id": f"personainst_{name}_1",
            "mission_chat_root_id": chat})
        db.messages.append(chat, NewMessage(role="user", content="remember the lighthouse"))
        db.messages.append(chat, NewMessage(role="assistant", content="I will"))
    return chat


@pytest.fixture
def both(world, monkeypatch):
    """``two`` on one owner process for the file's tests, started by the first: its start is most of a test's time. Each
    test has chats of its own; it ends when no request is on its way."""
    from agent_runtime.agent_requests import in_flight_requests

    first = world.enter(monkeypatch)
    _switched_on(monkeypatch)
    if first:
        world.homes = _with_mika(world.model, world.home)
        world.older = _older_chat("mika")  # as before the switch: an owner looks for them once
        world.start()
    talk = _talk(world.model, world.homes, f"-{world.tests}")
    configs = {home / "config.yaml": (home / "config.yaml").read_text(encoding="utf-8") for home in world.homes.values()}
    yield talk
    for config, before in configs.items():
        config.write_text(before, encoding="utf-8")
    for _words, step in talk[0].says:
        if "held" in step:
            step["held"].set()
    _serve(lambda: not in_flight_requests(), talk[0])


def _serve(until, script, seconds=60):
    """The serve's pass, about as often as the serve makes it, until ``until()``."""
    from agent_runtime.agent_requests import settle_requests
    from agent_runtime.running_work import build_running_work

    def a_pass():
        if found := until():
            return found
        settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs), build_running_work)
        return None

    try:
        return wait_for(a_pass, seconds, interval=0.1)
    except AssertionError as late:
        said = [m.get("content") for body in script.model.requests for m in body["messages"][1:]][-6:]
        raise AssertionError(f"{late}; the model last read {said}") from None


def _admitted(home, submission_id):
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        return db.admissions.match(request_id=submission_id)


def test_a_request_and_its_reply_are_each_one_message_by_the_agent_that_wrote_it(both):  # noqa: F811
    from agent_runtime.agents import install_id
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.running_work import build_running_work
    from agent_runtime.agent_requests import in_flight_requests, request_of

    script, chat, tell, homes = both
    script.on("ask Mika", **_send())
    looked = threading.Event()
    script.on(ASK, held=looked, text=REPLY)
    asker = chat("neko", MINE)
    tell("neko", asker, "ask Mika")

    _serve(lambda: script.heard(ASK), script)
    [entry] = in_flight_requests()
    request = request_of(entry)
    rows = {(row["kind"], row["owner"]["persona_instance_id"]): row for row in build_running_work()["rows"]}
    asked, works = rows["dispatch", "personainst_mika_1"], rows["chat_turn", "personainst_mika_1"]
    assert asked["asked_by"]["persona_instance_id"] == works["asked_by"]["persona_instance_id"] == "personainst_neko_1"
    assert works["parent_work_id"] == asked["work_id"]
    looked.set()

    _serve(lambda: script.heard(REPLY), script)
    _serve(lambda: not in_flight_requests(), script)
    dispatch = request["dispatch_id"]
    _serve(lambda: _admitted(homes["neko"], f"delivery:{dispatch}")[0].status == "terminal", script)
    [sent], [answered] = _admitted(homes["mika"], f"dispatch:{dispatch}"), _admitted(homes["neko"], f"delivery:{dispatch}")
    names = [json.loads(row.principal_id.removeprefix("auth:v1:")) for row in (sent, answered)]
    assert names == [["eternia-agent", install_id(), "personainst_neko_1"],
                     ["eternia-agent", install_id(), "personainst_mika_1"]]
    assert answered.target_session_id == asker
    # The thread says who asked, though the asker's chat is in another profile's store; the asker's own says nobody.
    answer = _call("runtime.operator.conversation.list", client_scope=MINE,
                   install_id=ensure_install_identity(roots.store_root()).install_id)
    assert "result" in answer, answer
    listed = {row["session_id"]: row.get("dispatched_from") for row in answer["result"]["conversations"]}
    assert listed[sent.target_session_id] == {
        "session_id": asker, "persona_instance_id": "personainst_neko_1", "display_name": "Neko"}
    assert listed[asker] is None
    assert len(script.heard(ASK)) == 2 and len(script.heard(REPLY)) == 1  # the reply block names the ask once more
    for name, submission, kind, by in (("mika", sent, "agent", "neko"), ("neko", answered, "delivery", "mika")):
        lines = (homes[name] / "turn_facts" / f"{submission.target_session_id}.jsonl").read_text().splitlines()
        origin = json.loads(lines[-1])["origin"]
        assert (origin["kind"], origin["sender"]["id"]) == (kind, f"agent:personainst_{by}_1")
    assert origin["session_id"] == sent.target_session_id  # where the reply's card opens


def test_a_request_never_loops_reaches_only_its_accounts_chats_and_waits_its_turn(both):  # noqa: F811
    from agent_runtime.agent_requests import in_flight_requests, request_of

    script, chat, tell, homes = both
    mine, theirs = chat("mika", MINE), chat("mika", OTHER)
    script.on("ask in theirs", **_send(session_id=theirs))
    script.on("ask in mine", **_send(session_id=mine))
    script.on("foreign_session", text="refused")
    script.on(ASK, tool="agent_chat_send", args={"target": "personainst_neko_1", "message": "back at you"})
    script.on("relay_cycle", text=REPLY)
    asker = chat("neko", MINE)
    tell("neko", asker, "ask in theirs", "1")
    # MUTATION: skip the reader in send_request and the request lands in the other account's chat.
    _serve(lambda: any("no thread of yours" in said for said in script.model.tool_results()), script)
    assert not script.heard(ASK)

    busy, now = threading.Event(), threading.Event()
    script.on("you are busy", held=busy, text="done with that")
    tell("mika", mine, "you are busy")  # the target works on something else: the request waits behind it
    tell("neko", asker, "ask in mine", "2")
    [request] = _serve(in_flight_requests, script)
    script.on("and now this", held=now, text="done with this")
    tell("neko", asker, "and now this", "3")  # so does the reply
    _serve(lambda: script.heard("and now this"), script)
    busy.set()
    sent = f"dispatch:{request_of(request)['dispatch_id']}"
    _serve(lambda: any(row.status == "terminal" for row in _admitted(homes["mika"], sent)), script)
    now.set()
    _serve(lambda: script.heard(REPLY), script)
    asked = [json.dumps(body["messages"][-1]["content"]) for body in script.model.requests
             if body["messages"][-1]["role"] == "user"]
    order = [next(at for at, said in enumerate(asked) if words in said) for words in ("you are busy", ASK, REPLY)]
    assert order == sorted(order)
    assert any("relay cycle detected" in said for said in script.model.tool_results())
    assert _admitted(homes["mika"], "1") == []


def test_a_killed_owner_runs_no_request_twice_and_the_asker_is_told_it_may_have_run(both, world):  # noqa: F811
    from agent_runtime.agent_requests import in_flight_requests, request_of
    from agent_runtime.agent_requests import settle_requests
    from agent_runtime.running_work import build_running_work

    script, chat, tell, homes = both
    script.on("ask Mika", **_send())
    script.on(ASK, sleep=60, text=REPLY)
    asker = chat("neko")
    tell("neko", asker, "ask Mika")
    # The asker's own turn is over too: killed in it, its chat waits for a person before anything else.
    _serve(lambda: script.heard(ASK) and _admitted(homes["neko"], f"typed-{world.tests}")[0].status == "terminal", script)
    dispatch = request_of(in_flight_requests()[0])["dispatch_id"]
    world.kill()
    settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs), build_running_work)  # no owner: nothing is lost, nothing is said
    assert len(in_flight_requests()) == 1

    world.start()
    _serve(lambda: script.heard("may have run"), script)
    _serve(lambda: not in_flight_requests(), script)
    assert len([body for body in script.heard(ASK) if "You dispatched" not in json.dumps(body["messages"][-1])]) == 1
    assert len(_admitted(homes["neko"], f"delivery:{dispatch}")) == 1


def test_what_the_askers_profile_denies_is_denied_to_the_agent_it_asks(both, tmp_path):  # noqa: F811
    script, chat, tell, homes = both
    for name, deny in (("neko", "  deny: ['rm -rf *']\n"), ("mika", "")):
        config = homes[name] / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8") + "approvals:\n  mode: 'off'\n" + deny, encoding="utf-8")
    kept, own = tmp_path / "kept", tmp_path / "own"
    for folder, words in ((kept, ASK), (own, "yours alone")):
        folder.mkdir()
        script.on(words, tool="terminal", args={"command": f"rm -rf {folder}"})
    script.on("ask Mika", **_send())
    tell("neko", chat("neko"), "ask Mika")
    _serve(lambda: script.heard("BACKGROUND DISPATCH COMPLETE"), script)
    assert kept.exists()
    tell("mika", chat("mika"), "yours alone")  # her own turn is as her chat is set
    _serve(lambda: not own.exists(), script)


def test_a_question_asked_back_is_answered_in_its_thread_by_the_one_it_was_put_to(both):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agent_requests import in_flight_requests, request_of
    from agent_runtime.vocabulary import PersonaInstance

    PersonaInstanceStore().write(PersonaInstance(id="personainst_neko_2", persona_id="neko", role="agent",
                                                 display_name="Other", runtime_root="", workspace_id="ws1"))
    script, chat, tell, homes = both
    script.on("ask Mika", **_send(new_session=True))
    asking = threading.Event()
    script.on(ASK, tool="clarify", held=asking, args={"questions": [{"question": "Which lamp?", "choices": ["red", "blue"]}]})
    asker = chat("neko")
    tell("neko", asker, "ask Mika")
    _serve(in_flight_requests, script)
    token = f"dispatch:{request_of(in_flight_requests()[0])['dispatch_id']}"
    script.on("Which lamp?", **_send(message="the red one", clarify_token=token))
    script.on("the red one", text="lit")
    asking.set()
    [asked] = _serve(lambda: script.heard("THEY ASKED YOU A QUESTION"), script)
    assert "  - red" in json.dumps(asked["messages"][-1]) and token in json.dumps(asked["messages"][-1])
    [answered] = _serve(lambda: script.heard("the red one"), script)[:1]
    assert ASK in json.dumps(answered["messages"][:-1])  # it goes on where it was asked
    _serve(lambda: not in_flight_requests(), script)

    other = AuthorityClient().create_chat(homes["neko"], "personainst_neko_2", title="o", request_id="o")
    script.on("butt in", **_send(message="the blue one", clarify_token=token))
    tell("neko", other, "butt in", "butting")
    _serve(lambda: any("clarify_token_foreign" in json.dumps(body["messages"][-1]) for body in script.model.requests), script)
    assert not script.heard("the blue one") and not in_flight_requests()


def test_a_stop_of_either_turn_ends_the_request_and_says_so(both, world):  # noqa: F811
    from agent_runtime.agent_requests import agent_chat_dispatch, in_flight_requests, request_of

    script, chat, tell, homes = both
    script.on("ask Mika", **_send(session_id=world.older))
    never = threading.Event()  # not before the test is over
    script.on(ASK, held=never, text=REPLY)
    first = chat("neko")
    tell("neko", first, "ask Mika")
    _serve(lambda: script.heard(ASK), script)
    assert "remember the lighthouse" in json.dumps(script.heard(ASK)[0]["messages"])  # moved in whole, then asked
    dispatch = request_of(in_flight_requests()[0])["dispatch_id"]
    assert _admitted(homes["mika"], f"dispatch:{dispatch}")[0].target_session_id == world.older
    assert agent_chat_dispatch.request_cancel(dispatch)["outcome"] == "stopping"
    _serve(lambda: script.heard("stopped before it replied"), script)

    # The person stops the asker while it goes on after its request.
    script.model.requests.clear()
    script.on("ask Mika", **_send())
    script.on("dispatch_id", held=never, text="still here")
    second = chat("neko", MINE)
    turn = tell("neko", second, "ask Mika")
    _serve(lambda: script.heard(ASK), script)
    AuthorityClient().stop(homes["neko"], second, turn)
    [dispatch] = [request_of(entry)["dispatch_id"] for entry in in_flight_requests()]
    _serve(lambda: not in_flight_requests(), script, 15)  # before the target's own answer
    assert _admitted(homes["mika"], f"dispatch:{dispatch}")[0].outcome in ("interrupted", "cancelled")


def test_a_request_and_two_answers_of_one_agent_that_wait_together_are_three_messages(both):  # noqa: F811
    from agent_runtime.agent_requests.on_owner import _here
    from agent_runtime.turn_requests import submit_lent_run

    script, chat, tell, homes = both
    sent = threading.Event()
    script.on("take your time", held=sent, text="done")
    root = chat("neko", MINE)
    tell("neko", root, "take your time")
    subject, author = _here("personainst_mika_1")
    submit_lent_run(AuthorityClient(), homes["neko"], root, "please count", subject=subject, submission_id="dispatch:1",
                    turn_author=author)
    for number, text in enumerate(("I counted", "and again")):
        AuthorityClient().submit(homes["neko"], root, text, subject=subject, submission_id=f"delivery:{number}",
                                 turn_author=author)
    sent.set()

    _serve(lambda: script.heard("and again"), script)
    said = [json.dumps(body["messages"][-1]) for words in ("please count", "I counted", "and again")
            for body in script.heard(words)]
    assert len(set(said)) == len(said) == 3
