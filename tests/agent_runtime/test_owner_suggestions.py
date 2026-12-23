"""The next-message suggestion after a reply on the session authority follows Eternia's setting
(``agent_runtime.chat_turn.engine.owner_suggestions``): REAL authority turns, the suggestion's own request reaching the
loopback model as any other."""

from __future__ import annotations

import hashlib
import json
import threading
import time

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_facts import served  # noqa: F401  (fixture)
from tests.agent_runtime.test_authority_turn_policy import _Transport

pytestmark = pytest.mark.timeout(180)  # each test cold-starts a real gateway
IDEA = "Now write the tests for it"


@pytest.fixture
def chat(served, monkeypatch):  # noqa: F811
    """The chat, its model, and Eternia's setting. Upstream finds every turn worth a suggestion, as on a cloud model."""
    from agent_runtime.chats import publish_chat_head_home
    from agent_runtime.console import SuggestionSettings
    from hermes_constants import get_process_hermes_home

    authority, turn, model = served
    with monkeypatch.context() as serve:  # the serve says once where its settings are; the owner has no such variable
        serve.setenv("HERMES_HEAD_HOME", str(get_process_hermes_home()))
        assert publish_chat_head_home()
    monkeypatch.setattr("agent.prompt_suggestion._worth_predicting", lambda agent, messages: True)
    settings = SuggestionSettings(get_process_hermes_home())

    frames, write = [], _Transport.write
    monkeypatch.setattr(_Transport, "write", lambda self, frame: (frames.append(frame.get("params") or {}),
                                                                 write(self, frame))[1])

    class Chat:
        def set(self, **changes):
            settings.write({**changes, "expected_revision": settings.read()["settings_revision"]})

        def say(self, text, session_id=None, **submit):
            model.script[:] = [{"text": "Done."}, {"text": IDEA}]
            settled = turn(text, session_id=session_id, **submit)
            time.sleep(0.5)  # the owner predicts once the chat is idle, on a thread of its own
            for thread in [t for t in threading.enumerate() if t.name.startswith("prompt-suggestion-")]:
                thread.join(10)
            return settled.session_id

        def asked(self):
            return sum("Predict the next message" in str(body["messages"][-1]) for body in model.requests)

        def shown(self, session_id):
            return [event["payload"]["text"] for event in frames
                    if event.get("type") == "prompt.suggestion" and event["session_id"] == session_id]

        def request(self, session_id):
            async def call():
                rpc, _ = await authority.client()
                return await rpc("plugin.eternia-harness.suggestion.request", session_id=session_id)

            return authority.run(call())

    chat = Chat()
    chat.model, chat.authority, chat.home = model, authority, get_process_hermes_home()
    return chat


def test_a_suggestion_costs_nothing_while_it_is_off(chat):
    session = chat.say("hello")  # nothing set: off
    assert chat.asked() == 0

    chat.set(mode="auto", cooldown_seconds=0)
    chat.say("and now", session)
    assert chat.asked() == 1  # the turns above would have asked
    config = chat.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("auto", "[auto]"), encoding="utf-8")  # no word it knows
    chat.say("once more", session)
    assert chat.asked() == 1


def test_auto_suggests_for_a_persons_turn(chat):
    chat.set(mode="auto", cooldown_seconds=0)
    session = chat.say("hello")  # a chat's first reply, on a model of this computer
    assert chat.asked() == 1 and chat.shown(session) == [IDEA]

    from agent_runtime.install_roots import roots

    records = roots.store_root() / "run_records"
    records.mkdir(parents=True)
    (records / (hashlib.sha256(b"work:row:1").hexdigest() + ".json")).write_text(
        json.dumps({"submission_id": "work:row:1", "max_wall_seconds": 600}), encoding="utf-8")
    chat.say("a row's work", session, submission_id="work:row:1")
    assert chat.asked() == 1  # nobody typed that

    mine, chat.authority.identity = chat.authority.identity, {"user_id": "someone"}
    chat.say("from outside", session)
    chat.authority.identity = mine
    assert chat.asked() == 1  # nor did this computer's person

    chat.set(cooldown_seconds=3600)
    chat.say("again", session)
    assert chat.asked() == 1  # the last one was asked for within the hour
    chat.set(cooldown_seconds=0)
    chat.say("and again", session)
    assert chat.asked() == 2


def test_manual_suggests_when_the_person_asks(chat):
    chat.set(mode="manual")
    session = chat.say("hello", submission_id="mine-1")
    assert chat.asked() == 0

    assert chat.request(session) == {"text": IDEA, "submission_id": "mine-1"}
    assert chat.request(session) == {"text": IDEA, "submission_id": "mine-1"} and chat.asked() == 1
    chat.set(mode="auto")
    assert chat.request(session) == {"reason": "manual_mode_required"}


@pytest.mark.parametrize("persona_turns", ["compression:\n  in_place: false\n"], indirect=True)
def test_a_compressed_chats_suggestion_is_for_its_last_reply(chat):
    from persistence_assembly import open_persistence_reader

    chat.set(mode="manual")
    root = chat.say("hello")
    for text in range(8):
        chat.say(f"message {text} " + "word " * 4000, root)
    config = {"path": str(chat.authority.home / "config.yaml")}
    chat.model.script[:] = [{"tool": "read_file", "args": config, "prompt_tokens": 120000}]
    chat.authority.turn("go on", session_id=root)
    with open_persistence_reader(chat.authority.home) as db:
        assert db.lineage.tip(root) != root, "no turn compressed the chat"
    chat.say("after", root, submission_id="mine-2")

    # MUTATION: hold the turn under the id it ran in and this answers an earlier reply's.
    assert chat.request(root) == {"text": IDEA, "submission_id": "mine-2"}
