"""What a persona's turn on upstream's session authority leaves for Eternia beside its history rows
(``agent_runtime.turn_run.record_turn_facts``, written by the policy door): its facts line arrives on the chat's
own stream before ``message.complete``, a reload's ``turn_facts`` RPC reads the same lines back, and the reply's
spoken sentences end on one marked ``final``.

REAL authority turns, as in ``test_authority_turn_policy.py`` (its in-process gateway and loopback model).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time

import pytest

from tests._downstream.load_wait import async_wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_requester import _PEER, _owner

pytestmark = pytest.mark.timeout(180)  # each test cold-starts a real gateway
_FACTS, _SPOKEN = "plugin.eternia-harness.turn.facts", "plugin.eternia-harness.spoken_sentence"


@pytest.fixture
def served(persona_turns, monkeypatch):  # noqa: F811
    """The fixture's authority as the process's serving gateway (its API listener is stubbed), so a plugin event
    reaches the chat's stream as it does under ``hermes gateway``; ``turn(...)`` answers the turn's events up to and
    including its ``message.complete`` (the receipt can settle before that frame is written)."""
    import gateway.run_api as run_api

    from tests.agent_runtime import session_owner as policy

    authority, model, _persona = persona_turns
    monkeypatch.setattr(run_api, "_ACTIVE_RUNNER", authority.held["runner"])
    authority.identity = _owner()
    frames, write = [], policy._Transport.write
    monkeypatch.setattr(policy._Transport, "write", lambda self, frame: (frames.append(frame.get("params") or {}),
                                                                         write(self, frame))[1])

    def turn(text, **kwargs):
        # This turn's own frames, in stream order: a resumed chat replays the earlier turns' frames first.
        before = max((frame.get("seq") or 0 for frame in frames), default=0)

        def own():
            return [frame for _seq, frame in sorted({f["seq"]: f for f in frames if (f.get("seq") or 0) > before}.items())]

        settled = authority.turn(text, **kwargs)
        for _ in range(200):
            if any(frame.get("type") == "message.complete" for frame in own()):
                time.sleep(0.2)  # a spoken sentence written late would land here, after the reply
                settled.events = own()
                return settled
            time.sleep(0.05)
        raise AssertionError(f"no message.complete in {[frame.get('type') for frame in own()]}")

    return authority, turn, model


def _reload(authority, session_id, submission_ids=None):
    """``plugin.eternia-harness.turn_facts`` on a fresh connection to the chat, as Eternia's reload sends it."""
    from gateway.session_controls import AuthorityConnection

    from tests.agent_runtime.session_owner import _Transport

    async def call():
        held = authority.held["authority"]
        connection = AuthorityConnection(held, _Transport(), {"user_id": "test", "instance_id": held.instance_id,
                                                              "profile_id": held.profile_id, "native_bootstrap": True},
                                         operator=True)
        params = {"session_id": session_id, **({"submission_ids": submission_ids} if submission_ids else {})}
        reply = await connection.dispatch({"jsonrpc": "2.0", "id": 1, "method": "plugin.eternia-harness.turn_facts",
                                           "params": params})
        assert "error" not in reply, reply
        return reply["result"]["facts"]

    return asyncio.run_coroutine_threadsafe(call(), authority.loop).result(30)


def _types(turn):
    return [event.get("type") for event in turn.events]


def test_each_turns_facts_arrive_before_its_reply_and_a_reload_reads_the_same_lines(served):
    from agent_runtime.install_roots import roots

    authority, turn, _model = served
    records = roots.store_root() / "run_records"
    records.mkdir(parents=True)
    (records / (hashlib.sha256(b"work:row:1").hexdigest() + ".json")).write_text(
        json.dumps({"submission_id": "work:row:1", "max_wall_seconds": 600}), encoding="utf-8")

    first = turn("hello", submission_id="mine-1")
    second = turn("go on", submission_id="work:row:1", session_id=first.session_id)
    refused = turn("again", submission_id="work:row:9", session_id=first.session_id)  # lent no record

    assert refused.outcome == "failed"
    live = []
    for settled in (first, second, refused):
        kinds = _types(settled)
        assert kinds.index(_FACTS) < kinds.index("message.complete"), kinds
        live += [event["payload"] for event in settled.events if event.get("type") == _FACTS]
    assert [line["submission_id"] for line in live] == ["mine-1", "work:row:1", "work:row:9"]
    assert live[0]["origin"]["kind"] == "user" and live[0]["run_budget"] is None
    assert (live[1]["origin"]["kind"], live[1]["origin"]["ref"]) == ("work", "row:1")
    assert live[1]["run_budget"]["budgets"][0]["limit"] == 600  # the lent wall the run ran under
    assert _reload(authority, first.session_id) == live
    assert live[2]["run_budget"] is None  # refused before the policy composed a run
    assert _reload(authority, first.session_id, ["work:row:1"]) == [live[1]]


def test_a_turns_facts_name_what_answered(served):
    authority, turn, model = served
    model.script = [{"tool": "terminal", "args": {"command": "true"}, "thought": 4}, {"text": "one", "thought": 3}]
    chat = turn("think").session_id
    turn("again", session_id=chat)
    config = authority.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace(model.base_url, "http://127.0.0.1:9/v1").replace(
        "reasoning_effort: high", "api_max_retries: 1") + "fallback_providers:\n  - {provider: custom, model: backup-model, "
        f"base_url: '{model.base_url}', api_key: k}}\n", encoding="utf-8")
    turn("the model is down", session_id=chat)
    # MUTATION: name what answered and the fallback's reply reads as one the person asked another model for.
    assert not [line for line in _reload(authority, chat) if "turn_model" in line]

    named = ("model", "provider", "reasoning_effort", "reasoning_tokens")
    lines = [tuple(line.get(key) for key in named) for line in _reload(authority, chat)]
    assert lines == [("test-model", "custom", "high", 7), ("test-model", "custom", "high", None),
                     ("backup-model", "custom", None, None)]


def test_a_turns_facts_keep_what_it_cost_and_left_behind(served, tmp_path):
    from agent_runtime.install_roots import roots

    authority, turn, model = served
    key = "sk-ant-api03-" + "tY9P" * 12
    model.script = [{"tool": "terminal", "args": {"command": f"python -m pytest --version {key}"}},
                    {"tool": "write_file", "args": {"path": str(tmp_path / "made.txt"), "content": "x"}},
                    {"text": "one", "prompt_tokens": 100}, {"text": "two"}]
    chat = turn("test it").session_id
    turn("again", session_id=chat)
    records = roots.store_root() / "run_records"
    records.mkdir(parents=True, exist_ok=True)
    (records / (hashlib.sha256(b"work:row:1").hexdigest() + ".json")).write_text(
        json.dumps({"submission_id": "work:row:1", "max_wall_seconds": 3}), encoding="utf-8")
    model.script = [{"tool": "terminal", "args": {"command": "true"}, "prompt_tokens": 50}, {"text": "late", "sleep": 8}]
    assert turn("too slow", submission_id="work:row:1", session_id=chat).outcome == "failed"

    first, second, cut_off = _reload(authority, chat)
    # MUTATION: read it off the turn's result and one its time limit cut off, which has none, costs nothing.
    assert (cut_off["usage"]["api_calls"], cut_off["usage"]["input_tokens"]) == (1, 50)
    # MUTATION: read the agent's own counters and the second turn costs the whole chat.
    assert [(line["usage"]["api_calls"], line["usage"]["input_tokens"], line["usage"]["total_tokens"], line["usage"]["model"])
            for line in (first, second)] == [(3, 120, 132, "test-model"), (1, 10, 14, "test-model")]
    left = first["turn_outcome"]
    assert [row["path"] for row in left["files"]] == [str(tmp_path / "made.txt")] and "turn_outcome" not in second
    # MUTATION: keep the command as it ran and the key it was given stays in this file.
    assert len(left["tests"]) == 1 and "pytest" in left["tests"][0]["command"] and key not in str(first)

    async def priced():
        rpc, _ = await authority.client()
        return (await rpc("plugin.eternia-harness.turn_facts", session_id=chat, priced=True))["facts"]

    assert all("status" in line["usage"]["cost"] for line in authority.run(priced()))
    assert "cost" not in first["usage"]


def test_what_is_put_under_a_reply_is_there_when_the_chat_is_reopened(served, tmp_path):
    """The warning about an edit that failed, and why a reply is empty: history holds neither."""
    authority, turn, model = served
    (tmp_path / "notes.txt").write_text("one\n", encoding="utf-8")
    model.script = [{"tool": "patch", "args": {"path": str(tmp_path / "notes.txt"), "old_string": "absent", "new_string": "x"}},
                    {"text": "I changed the file."}]
    live = turn("change it")
    turn("thanks", session_id=live.session_id)
    model.script = [{"text": ""}] * 12
    turn("say nothing", session_id=live.session_id)
    warned, plain, empty = _reload(authority, live.session_id)
    assert "FAILED" in warned["reply_added"] and "I changed the file." not in warned["reply_added"]
    assert "reply_added" not in plain and "reply_added" in empty, empty


# Over 2 s: it stops a turn of a real gateway, and only a running one can be stopped.
@pytest.mark.parametrize("steps", [0, 1], ids=["before_a_word", "after_an_edit_that_failed"])
def test_a_stopped_turn_puts_no_words_in_the_agents_mouth(served, tmp_path, steps):
    """Upstream answers a stopped turn with its own account of where the stop landed, and no warning about an edit."""
    from agent_runtime.chat_history.thread_reader import last_line
    from persistence_assembly import open_persistence_reader

    authority, turn, model = served
    (tmp_path / "notes.txt").write_text("one\n", encoding="utf-8")
    edit = {"tool": "patch", "args": {"path": str(tmp_path / "notes.txt"), "old_string": "absent", "new_string": "x"}}
    told = threading.Event()  # the model answers once the stop is taken
    model.script = [edit] * steps + [{"held": told, "text": "late"}]

    async def stops(session_id):
        async def stop():
            while len(model.requests) <= steps:
                await asyncio.sleep(0.05)
            rpc, _ = await authority.client()
            await rpc("session.interrupt", session_id=session_id, execution_generation=1)
            told.set()
        stops.task = asyncio.ensure_future(stop())

    stopped = turn("write an essay", before=stops)
    [line] = _reload(authority, stopped.session_id)
    assert stopped.outcome == "interrupted" and not {"reply_added", "cut_off"} & line.keys(), line
    with open_persistence_reader(authority.home) as db:  # and its row in the chat list says it was stopped
        assert last_line(db, stopped.session_id, tip=stopped.session_id) == ("write an essay", "safe", True)


def test_a_reply_cut_off_by_closing_says_so(served):  # over 2 s: it stops a turn of a real gateway
    """Upstream ends it ``interrupted``, as one a person stopped (the test above), which says nothing of the kind."""
    authority, turn, model = served
    asked, told = len(model.requests), threading.Event()
    model.script = [{"held": told, "text": "late"}]

    async def ends(_session_id):
        async def end():
            while len(model.requests) <= asked:
                await asyncio.sleep(0.05)
            runner = authority.held["runner"]  # what the gateway's own stop does to the replies it finds running
            runner._interrupt_running_agents(runner._shutdown_interrupt_reason())
            told.set()
        ends.task = asyncio.ensure_future(end())

    ended = turn("write an essay", before=ends)
    [line] = _reload(authority, ended.session_id)
    assert (ended.outcome, line.get("cut_off")) == ("interrupted", True), line


async def _deleted(authority, chat):
    rpc, _ = await authority.client()
    now = await rpc("session.resume", session_id=chat)
    await rpc("session.mutate", session_id=chat, request_id="gone", operation="delete", payload={},
              expected_revision=now["revision"], expected_generation=now["execution_generation"])


@pytest.mark.timeout(30)  # three turns of a running owner
def test_words_added_before_a_stop_come_back(served, monkeypatch):
    """Upstream drops what nobody read when the person stops the turn. Added before the turn has its agent or after, and
    no harness notice that waits beside them, and no secret in them. The file goes with the chat."""
    from agent_runtime.chat_turn import steer_runtime_notice
    from agent_runtime.turn_run import authority_policy
    from gateway.session_contract import SessionRef

    authority, turn, model = served
    owner, asked = authority.held["authority"], len(model.requests)
    added, secret = threading.Event(), "sk-proj-" + "a1B2c3D4" * 5

    def adds_and_stops(generation, ready, notice=False):
        def prepared(session_id):
            async def person():
                await async_wait_for(ready, 30, what="the running turn")
                rpc, _ = await authority.client()
                for text in ("use the blue one", f"log in with api_key={secret}"):
                    await rpc("session.steer", session_id=session_id, execution_generation=generation, text=text)
                if notice:
                    ref = SessionRef(owner.profile_id, session_id)
                    assert steer_runtime_notice(owner.agent(ref), "[harness] time", title="Time", code="wall")
                await rpc("session.interrupt", session_id=session_id, execution_generation=generation)
                added.set()
            prepared.task = asyncio.ensure_future(person())
        return prepared

    model.script = [{"until": added, "text": "late"}]
    chat = turn("draw", before=adds_and_stops(1, lambda: len(model.requests) > asked, notice=True)).session_id

    started, guard = threading.Event(), authority_policy._refuse_without_the_harness_guard
    with monkeypatch.context() as patch:
        added.clear()
        patch.setattr(authority_policy, "_refuse_without_the_harness_guard",
                      lambda refusal: (started.set(), added.wait(30), guard(refusal)))
        turn("again", session_id=chat, before=adds_and_stops(2, started.is_set))
    turn("and on", session_id=chat)
    drawn, again, after = _reload(authority, chat)
    # MUTATION: leave ``_keeping_unread_steers`` out and both lines have none.
    assert drawn["unread_steers"] == again["unread_steers"]
    assert drawn["unread_steers"][0] == "use the blue one" and drawn["unread_steers"][1].startswith("log in with")
    [facts] = (authority.home / "turn_facts").glob(f"{chat}*.jsonl")
    assert secret not in facts.read_text(encoding="utf-8")
    authority.run(_deleted(authority, chat))
    assert not facts.exists()
    # MUTATION: keep only what a Stop drops and the next message's model reads the words of the turn that never ran.
    assert "unread_steers" not in after and "blue one" not in str(model.requests[-1]["messages"])


def test_a_model_picked_for_one_answer_is_named(served):
    authority, turn, _model = served
    chat = turn("hello").session_id
    redone = turn("hello", session_id=chat, model_override={"model": "picked", "provider": "custom"})
    turn("and on", session_id=chat)

    first, picked, after = _reload(authority, chat)
    assert (picked["turn_model"], picked["model"]) == ("picked", "picked")
    assert [event["payload"]["turn_model"] for event in redone.events if event.get("type") == _FACTS] == ["picked"]
    assert "turn_model" not in first and "turn_model" not in after and after["model"] == "test-model"


def test_a_spoken_message_says_so_while_it_runs_and_once_reopened(served):
    authority, turn, model = served
    chat = turn("typed").session_id
    seen, release, asked = [], threading.Event(), len(model.requests)

    def while_it_waits(session_id):
        async def look():
            await async_wait_for(lambda: len(model.requests) > asked, 30, what="the turn's request")
            seen.extend(await asyncio.to_thread(authority.run, facts(session_id)))
            release.set()
        asyncio.ensure_future(look())

    async def facts(session_id):
        rpc, _ = await authority.client()
        return (await rpc("plugin.eternia-harness.turn_facts", session_id=session_id))["facts"]

    model.script = [{"text": "heard", "held": release}]
    spoken = turn("said aloud", session_id=chat, before=while_it_waits, voice_turn=True)

    [live] = [event["payload"] for event in spoken.events if event.get("type") == _FACTS]
    first, reopened = _reload(authority, chat)
    assert "voice_turn" not in first and live["voice_turn"] is reopened["voice_turn"] is True
    assert seen[-1]["voice_turn"] is True and "run_budget" not in seen[-1]  # it ran still


def test_a_reopened_chat_knows_how_far_its_plan_is(served):
    authority, turn, model = served
    steps = [{"id": str(n), "content": f"step {n}", "status": status}
             for n, status in ((1, "completed"), (2, "in_progress"), (3, "pending"))]
    model.script = [{"tool": "todo_list", "args": {"todos": steps}}, {"text": "paused"}, {"text": "hello"},
                    {"tool": "todo_list", "args": {"todos": []}}, {"text": "cleared"}]
    first = turn("make a plan")
    turn("a word between", session_id=first.session_id)

    planned, plain = _reload(authority, first.session_id)
    [live] = [event["payload"]["plan_progress"] for event in first.events
              if event.get("type") == "plugin.eternia-harness.tool.extra"]
    assert planned["plan_progress"] == live == {"done": 1, "total": 3, "current": "step 2", "current_index": 2}
    assert "plan_progress" not in plain
    turn("drop it", session_id=first.session_id)
    assert _reload(authority, first.session_id)[-1]["plan_progress"] is None


def test_an_outsiders_delivery_names_no_chat(monkeypatch):
    from agent_runtime.turn_run import authority_turn_facts as facts

    monkeypatch.setattr(facts, "_chat_that_answered", lambda ref: "chat-of-" + ref)
    assert "session_id" not in facts._origin("delivery:d1", "auth:v1:" + json.dumps(["x", "y", "z"]), None)
    assert facts._origin("delivery:d1", "auth:v1:" + json.dumps(["eternia-agent", "i", "a"]), None)["session_id"] == "chat-of-d1"


def test_the_spoken_sentences_end_on_one_final_before_the_reply(served):
    _authority, turn, model = served
    model.script = [{"text": "First thought. Second thought! A third one?"}]

    settled = turn("speak")

    kinds = _types(settled)
    spoken = [event["payload"] for event in settled.events if event.get("type") == _SPOKEN]
    assert " ".join(s["text"] for s in spoken if s["text"]) == "First thought. Second thought! A third one?"
    assert [s["index"] for s in spoken] == list(range(len(spoken)))
    assert [s["final"] for s in spoken] == [False] * (len(spoken) - 1) + [True]
    assert max(i for i, kind in enumerate(kinds) if kind == _SPOKEN) < kinds.index("message.complete")


def test_a_waiting_message_says_who_sent_it_by_its_proven_sender(served):
    """While it waits and while it runs. What a sender calls its message proves nothing about the sender."""
    from tests.agent_runtime.test_authority_turn_account import ACCOUNT, _phone

    authority, turn, model = served
    session_id = turn("hello", submission_id="mine-1").session_id
    release = threading.Event()
    model.script = [{"held": release, "text": "slow"}, {"text": "a"}, {"text": "b"}, {"text": "c"}]

    async def send(identity, submission_id, **author):
        authority.identity = identity
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=session_id)
        return await rpc("prompt.submit", session_id=session_id, text="x", submission_id=submission_id, **author)

    asker = {"id": "agent:personainst_a", "name": "Mimi", "is_bot": True}
    for identity, submission_id, author in (
            (_owner(), "mine-2", {}), (_phone(ACCOUNT), "work:phone", {}),
            (_PEER, "work:row:7", {"turn_author": {"id": "work:row", "name": "Row", "is_bot": True}}),
            (_PEER, "dispatch:d1", {"turn_author": asker})):
        authority.run(send(identity, submission_id, **author))
    told = {line["submission_id"]: line for line in _reload(authority, session_id)}
    assert {key: (line["origin"]["kind"], line["origin"]["ref"]) for key, line in told.items()} == {
        "mine-1": ("user", "mine-1"), "mine-2": ("user", "mine-2"), "work:phone": ("user", "work:phone"),
        "work:row:7": ("other", "work:row:7"), "dispatch:d1": ("agent", "d1")}
    assert told["work:row:7"]["origin"]["sender"] == {"id": "other-install", "name": "Row"}
    assert told["dispatch:d1"]["origin"]["sender"] == {"id": "agent:personainst_a", "name": "Mimi"}
    assert set(told["mine-2"]) == {"v", "session_id", "submission_id", "submission_ids", "origin"}
    assert [line["submission_id"] for line in _reload(authority, session_id, ["dispatch:d1"])] == ["dispatch:d1"]
    release.set()
    for _ in range(300):
        lines = _reload(authority, session_id)
        if len(lines) == 5 and all("run_budget" in line for line in lines):
            break
        time.sleep(0.1)
    # Ended, each is one full line, and says the same of its sender.
    assert {line["submission_id"]: line["origin"] for line in lines} == {key: line["origin"] for key, line in told.items()}
    assert all("run_budget" in line for line in lines)
