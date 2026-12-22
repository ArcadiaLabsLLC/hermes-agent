"""One agent asks another while chats run on the session owner: the request and its reply are each one message there, by
the agent that wrote it, through a killed owner too (``agent_runtime.agent_requests``).

The owner is a real gateway in a process of its own; this process is the serve, whose pass is called by hand."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from agent_runtime.chat_turn import AuthorityClient
from gateway.owner_identity import host_owner_subject
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401 (the fixture)
from tests.agent_runtime.test_authority_turn_policy import _signed_in, persona_turns  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(240)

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


@pytest.fixture
def two(start_owner, persona_turns, monkeypatch):  # noqa: F811
    """``(script, chat, tell, homes)``: agents of ``neko`` and ``mika``, whose chats an owner process runs."""
    from hermes_cli.profiles import create_profile, get_profile_dir

    from agent_runtime import agent_requests
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.running_work import install_owner_route
    from agent_runtime.vocabulary import AgentPersona, PersonaInstance

    install_owner_route(agent_requests)
    held, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])
    create_profile("mika", no_alias=True, no_skills=True)
    homes = {"neko": held.home, "mika": get_profile_dir("mika")}
    (homes["mika"] / "config.yaml").write_text(_signed_in(model), encoding="utf-8")
    AgentStore().save(AgentPersona(id="mika", display_name="Mika", role="agent", hermes_profile="mika"))
    for name in homes:
        PersonaInstanceStore().write(PersonaInstance(id=f"personainst_{name}_1", persona_id=name, role="agent",
                                                     display_name=name.title(), runtime_root="", workspace_id="ws1"))
    client = AuthorityClient()

    def chat(name, account=None):
        return client.create_chat(homes[name], f"personainst_{name}_1", title=name, request_id=f"{name}-{account}",
                                  client_scope=account)

    def tell(name, session_id, text, submission_id="typed"):
        return client.submit(homes[name], session_id, text, subject=host_owner_subject(), submission_id=submission_id,
                             turn_author={"id": "you", "name": "You"})["admission_id"]

    return _Script(model), chat, tell, homes


def _serve(until, script, seconds=60):
    """The serve's pass, about as often as the serve makes it, until ``until()``."""
    from agent_runtime.agent_requests import settle_requests

    def a_pass():
        if found := until():
            return found
        settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs))
        return None

    try:
        return wait_for(a_pass, seconds, interval=0.3)
    except AssertionError as late:
        said = [m.get("content") for body in script.model.requests for m in body["messages"][1:]][-6:]
        raise AssertionError(f"{late}; the model last read {said}") from None


def _admitted(home, submission_id):
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        return db.admissions.match(request_id=submission_id)


def test_a_request_and_its_reply_are_each_one_message_by_the_agent_that_wrote_it(start_owner, two):  # noqa: F811
    from agent_runtime.agents import install_id
    from agent_runtime.running_work import build_running_work, in_flight_requests, request_of

    start_owner()
    script, chat, tell, homes = two
    script.on("ask Mika", **_send())
    script.on(ASK, sleep=4, text=REPLY)
    asker = chat("neko", MINE)
    tell("neko", asker, "ask Mika")

    _serve(lambda: script.heard(ASK), script)
    [entry] = in_flight_requests()
    request = request_of(entry)
    rows = {(row["kind"], row["owner"]["persona_instance_id"]): row for row in build_running_work()["rows"]}
    asked, works = rows["dispatch", "personainst_mika_1"], rows["chat_turn", "personainst_mika_1"]
    assert asked["asked_by"]["persona_instance_id"] == works["asked_by"]["persona_instance_id"] == "personainst_neko_1"
    assert works["parent_work_id"] == asked["work_id"]

    _serve(lambda: script.heard(REPLY), script)
    _serve(lambda: not in_flight_requests(), script)
    dispatch = request["dispatch_id"]
    _serve(lambda: _admitted(homes["neko"], f"delivery:{dispatch}")[0].status == "terminal", script)
    [sent], [answered] = _admitted(homes["mika"], f"dispatch:{dispatch}"), _admitted(homes["neko"], f"delivery:{dispatch}")
    names = [json.loads(row.principal_id.removeprefix("auth:v1:")) for row in (sent, answered)]
    assert names == [["eternia-agent", install_id(), "personainst_neko_1"],
                     ["eternia-agent", install_id(), "personainst_mika_1"]]
    assert answered.target_session_id == asker
    assert len(script.heard(ASK)) == 2 and len(script.heard(REPLY)) == 1  # the reply block names the ask once more
    for name, submission, kind, by in (("mika", sent, "agent", "neko"), ("neko", answered, "delivery", "mika")):
        lines = (homes[name] / "turn_facts" / f"{submission.target_session_id}.jsonl").read_text().splitlines()
        origin = json.loads(lines[-1])["origin"]
        assert (origin["kind"], origin["sender"]["id"]) == (kind, f"agent:personainst_{by}_1")
    assert origin["session_id"] == sent.target_session_id  # where the reply's card opens


def test_a_request_never_loops_reaches_only_its_accounts_chats_and_waits_its_turn(start_owner, two):  # noqa: F811
    start_owner()
    script, chat, tell, homes = two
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

    script.on("you are busy", sleep=6, text="done with that")
    tell("mika", mine, "you are busy")  # the target works on something else: the request waits behind it
    tell("neko", asker, "ask in mine", "2")
    script.on("and now this", sleep=6, text="done with this")
    tell("neko", asker, "and now this", "3")  # so does the reply
    _serve(lambda: script.heard(REPLY), script, 90)
    asked = [json.dumps(body["messages"][-1]["content"]) for body in script.model.requests
             if body["messages"][-1]["role"] == "user"]
    order = [next(at for at, said in enumerate(asked) if words in said) for words in ("you are busy", ASK, REPLY)]
    assert order == sorted(order)
    assert any("relay cycle detected" in said for said in script.model.tool_results())
    assert _admitted(homes["mika"], "1") == []


def test_a_killed_owner_runs_no_request_twice_and_the_asker_is_told_it_may_have_run(start_owner, two):  # noqa: F811
    from agent_runtime.running_work import in_flight_requests, request_of
    from agent_runtime.agent_requests import settle_requests

    owner = start_owner()
    script, chat, tell, homes = two
    script.on("ask Mika", **_send())
    script.on(ASK, sleep=60, text=REPLY)
    asker = chat("neko")
    tell("neko", asker, "ask Mika")
    _serve(lambda: script.heard(ASK), script)
    dispatch = request_of(in_flight_requests()[0])["dispatch_id"]
    owner.kill()
    owner.wait()
    settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs))  # no owner: nothing is lost, nothing is said
    assert len(in_flight_requests()) == 1

    start_owner()
    _serve(lambda: script.heard("may have run"), script)
    _serve(lambda: not in_flight_requests(), script)
    assert len([body for body in script.heard(ASK) if "You dispatched" not in json.dumps(body["messages"][-1])]) == 1
    assert len(_admitted(homes["neko"], f"delivery:{dispatch}")) == 1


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


def test_what_the_askers_profile_denies_is_denied_to_the_agent_it_asks(start_owner, two, tmp_path):  # noqa: F811
    script, chat, tell, homes = two
    for name, deny in (("neko", "  deny: ['rm -rf *']\n"), ("mika", "")):
        config = homes[name] / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8") + "approvals:\n  mode: 'off'\n" + deny, encoding="utf-8")
    start_owner()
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


def test_a_question_asked_back_is_answered_in_its_thread_by_the_one_it_was_put_to(start_owner, two):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.running_work import in_flight_requests, request_of
    from agent_runtime.vocabulary import PersonaInstance

    PersonaInstanceStore().write(PersonaInstance(id="personainst_neko_2", persona_id="neko", role="agent",
                                                 display_name="Other", runtime_root="", workspace_id="ws1"))
    start_owner()
    script, chat, tell, homes = two
    script.on("ask Mika", **_send(new_session=True))
    script.on(ASK, tool="clarify", sleep=3, args={"questions": [{"question": "Which lamp?", "choices": ["red", "blue"]}]})
    asker = chat("neko")
    tell("neko", asker, "ask Mika")
    _serve(in_flight_requests, script)
    token = f"dispatch:{request_of(in_flight_requests()[0])['dispatch_id']}"
    script.on("Which lamp?", **_send(message="the red one", clarify_token=token))
    script.on("the red one", text="lit")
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


def test_a_stop_of_either_turn_ends_the_request_and_says_so(start_owner, two):  # noqa: F811
    from agent_runtime.running_work import agent_chat_dispatch, in_flight_requests, request_of

    older = _older_chat("mika")
    start_owner()
    script, chat, tell, homes = two
    script.on("ask Mika", **_send(session_id=older))
    script.on(ASK, sleep=20, text=REPLY)
    first = chat("neko")
    tell("neko", first, "ask Mika")
    _serve(lambda: script.heard(ASK), script)
    assert "remember the lighthouse" in json.dumps(script.heard(ASK)[0]["messages"])  # moved in whole, then asked
    dispatch = request_of(in_flight_requests()[0])["dispatch_id"]
    assert _admitted(homes["mika"], f"dispatch:{dispatch}")[0].target_session_id == older
    assert agent_chat_dispatch.request_cancel(dispatch)["outcome"] == "stopping"
    _serve(lambda: script.heard("stopped before it replied"), script)

    # The person stops the asker while it goes on after its request.
    script.model.requests.clear()
    script.on("ask Mika", **_send())
    script.on("dispatch_id", sleep=20, text="still here")
    second = chat("neko", MINE)
    turn = tell("neko", second, "ask Mika")
    _serve(lambda: script.heard(ASK), script)
    AuthorityClient().stop(homes["neko"], second, turn)
    [dispatch] = [request_of(entry)["dispatch_id"] for entry in in_flight_requests()]
    _serve(lambda: not in_flight_requests(), script, 15)  # before the target's own answer
    assert _admitted(homes["mika"], f"dispatch:{dispatch}")[0].outcome in ("interrupted", "cancelled")


def test_a_request_and_two_answers_of_one_agent_that_wait_together_are_three_messages(start_owner, two):  # noqa: F811
    from agent_runtime.agent_requests.on_owner import _here
    from agent_runtime.chat_turn import submit_lent_run

    start_owner()
    script, chat, tell, homes = two
    script.on("take your time", sleep=5, text="done")
    root = chat("neko", MINE)
    tell("neko", root, "take your time")
    subject, author = _here("personainst_mika_1")
    submit_lent_run(AuthorityClient(), homes["neko"], root, "please count", subject=subject, submission_id="dispatch:1",
                    turn_author=author)
    for number, text in enumerate(("I counted", "and again")):
        AuthorityClient().submit(homes["neko"], root, text, subject=subject, submission_id=f"delivery:{number}",
                                 turn_author=author)

    _serve(lambda: script.heard("and again"), script)
    said = [json.dumps(body["messages"][-1]) for words in ("please count", "I counted", "and again")
            for body in script.heard(words)]
    assert len(set(said)) == len(said) == 3


class _Endings(_Script):
    """What Mika's model does in the turn of each request, by the words that asked; its last step again and again."""

    def __init__(self, model, turns):
        super().__init__(model)
        self.turns, self.step = {words: list(steps) for words, steps in turns.items()}, {}
        script = self

        class _Answers(model.server.RequestHandlerClass):
            def _send(self, mime, payload):
                step = script.step
                if "refused" in step:
                    payload = json.dumps({"error": {"message": step["refused"]}}).encode()
                    self.send_response(401)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                else:
                    super()._send(mime, payload.replace(b'"stop"', json.dumps(step.get("finish", "stop")).encode()))

        model.server.RequestHandlerClass = _Answers

    def pop(self, at):
        told = [json.dumps(m["content"]) for m in self.model.requests[-1]["messages"] if m["role"] == "user"]
        steps = next((steps for each in reversed(told) if "ask Mika" not in each and "You dispatched" not in each
                      for words, steps in self.turns.items() if words in each), None)
        self.step = super().pop(at) if steps is None else steps.pop(0) if len(steps) > 1 else steps[0]
        return self.step


LOOK = {"tool": "terminal", "args": {"command": "echo hi"}}
CUT = {"text": "", "finish": "length"}
KEY = "sk-ant-api03-" + "tY9P" * 12
REFUSED = {"refused": f"bad key {KEY} in /home/ada/.config/keys/auth.json"}
NO_FINAL = "[no final reply; their last message this turn:] "
#: What Mika's turn does -> how it is told: its state, her own words, and what the asking agent reads of the ending.
ENDINGS = {
    "say nothing": ([{"text": ""}], "completed", "", "No reply text"),
    "only look": ([LOOK, {"text": ""}], "completed", "", "No reply text"),
    "be stopped": ([{**LOOK, "text": "Looking now."}, {"sleep": 30, "text": "late"}], "cancelled",
                   f"{NO_FINAL}Looking now.", "the request was stopped before it replied"),
    "be refused": ([REFUSED], "error", "", "…/auth.json. Asking the same again fails the same way."),
    "be filtered": ([{"text": "", "finish": "content_filter"}], "error", "", "content_filter"),
    "write on": ([{**CUT, "text": "part of it "}], "error", "part of it part of it", "cut off at a limit of their model"),
    "think on": ([CUT], "error", "", "cut off at a limit of their model"),
    "find some": ([{**LOOK, "text": "Three so far."}, CUT], "error", f"{NO_FINAL}Three so far.",
                  "cut off at a limit of their model"),
    "go on and on": ([LOOK], "completed", "I reached the iteration limit", "limit of steps before the work was finished"),
}


@pytest.mark.parametrize("asks", [list(ENDINGS)[:3], list(ENDINGS)[3:8], list(ENDINGS)[8:]],
                         ids=["silent-or-stopped", "refused-or-cut", "out-of-steps"])
def test_a_request_that_got_no_reply_says_so_and_why(start_owner, two, asks):  # noqa: F811
    from agent_runtime.running_work import agent_chat_dispatch, delivery_reader_parts, in_flight_requests, request_of

    start_owner()
    script, chat, tell, _homes = two
    script = _Endings(script.model, {words: ENDINGS[words][0] for words in asks})
    asker = chat("neko", MINE)
    for words in asks:
        _steps, state, own, why = ENDINGS[words]
        script.on(f"ask Mika to {words}", **_send(message=words, new_session=True))
        tell("neko", asker, f"ask Mika to {words}", words)
        if state == "cancelled":
            _serve(lambda: script.step.get("sleep"), script)
            agent_chat_dispatch.request_cancel(request_of(in_flight_requests()[0])["dispatch_id"])
        [told] = _serve(lambda: [body["messages"][-1]["content"] for body in script.heard("BACKGROUND DISPATCH COMPLETE")
                                 if f"What you asked them:\n{words}\n" in body["messages"][-1]["content"]], script, 120)
        assert f"Status: {state}\n" in told and why in told, (words, told)
        # Upstream's advice to the person at the chat is not the asking agent's, nor is a key or a folder of Mika's.
        kept_back = ("continue`", "/model", "/reasoning", "/new", "hermes ", KEY, "/home/ada", "Operation interrupted")
        assert not [each for each in kept_back if each in told], (words, told)
        # The person who reads the asker's chat is told the same ending.
        person = delivery_reader_parts(told)
        assert person["reply"].startswith(own) and bool(person["reply"]) == bool(own), (words, person)
        assert why in person["error"] or why == "No reply text", (words, person)


def test_the_words_told_are_this_turns_own():
    """Rows as an unfinished turn's result holds them; the whole chat's when it was compressed meanwhile."""
    from agent_runtime.agent_requests.ending import result_of_turn

    def told(*rows, **turn):
        return result_of_turn("failed", {"failed": True, "failure_reason": "truncated", "messages": list(rows), **turn})["reply"]

    said, asked = {"role": "assistant", "content": "Three so far."}, {"role": "user", "content": "go on"}
    empty, tool = {"role": "assistant", "content": ""}, {"role": "tool", "content": "{}"}
    notice = {"role": "assistant", "content": "This turn did not complete.", "display_kind": "failed_turn"}
    suffix = {"_messages_are_turn_suffix": True}
    assert told(said, tool, asked, empty, notice, **suffix) == f"{NO_FINAL}Three so far."  # a nudge to go on starts no turn
    # MUTATION: read the rows before the turn's own message and a compressed chat's old answer is this turn's.
    assert told(said, asked, tool, notice) == ""
    assert told(said, asked, {**said, "content": "Four."}) == "Four."
