"""What an agent finds later, for the platform chat that asked: the answers of work a message's turn left in the
background, on the same rig as ``test_messaging_on_the_session_owner``."""

from __future__ import annotations

import threading
import time

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401
from tests.agent_runtime.test_messaging_on_the_session_owner import _say, _texts, _until, chat  # noqa: F401

pytestmark = pytest.mark.timeout(90)  # the first test starts a real gateway


def _build(until):
    """Work left in the background that ends once the file is there."""
    return {"tool": "terminal", "args": {"command": f"until [ -e {until} ]; do sleep 0.1; done; echo BUILT",
                                         "background": True, "notify_on_complete": True}}


def _end(go):
    """The work left behind ends, and its owner takes that in, while the model still answers another message."""
    go.touch()
    time.sleep(6)  # it looks each 5 s


def test_a_background_answer_goes_where_its_message_came_from_once(chat, tmp_path):
    """Work left behind by two messages ends while a third is answered: the owner says both results in one turn.
    Mutations: drop the follow; keep what ended waiting; name the answer's note for the message."""
    build = _build(tmp_path / "go")
    chat.model.script = [build, {"text": "started one"}, build, {"text": "started two"},
                         {"until": (ended := threading.Event()), "text": "third"}, {"text": "BOTH ARE BUILT, password: hunter2hunter2"}]
    for text, answer in (("build one", "started one"), ("build two", "started two")):
        _say(chat, text)
        _until(lambda: answer in _texts(chat))
    _say(chat, "chat on")
    _until(lambda: len(chat.model.requests) == 5)
    _end(tmp_path / "go")
    ended.set()
    [later] = _until(lambda: [text for text in _texts(chat) if "BOTH ARE BUILT" in text])
    assert "hunter2" not in later
    assert len(chat.model.requests) == 6 and str(chat.model.requests[-1]["messages"][-1]).count("BUILT") >= 2
    _until(lambda: {note["state"] for _path, note in chat.bridge.turns.notes()} == {"done"})
    chat.bridge.stop()
    chat.bridge = chat.start()
    time.sleep(2)
    assert sum("BOTH ARE BUILT" in text for text in _texts(chat)) == 1


@pytest.mark.parametrize("here", [True, False])
def test_a_result_answered_with_a_message_is_not_told_twice_nor_the_others_words(chat, here, tmp_path):
    """A result still waiting when a message comes is answered in that message's turn. Mutation: send the words
    whoever wrote."""
    from gateway.owner_identity import host_owner_subject

    chat.model.script = [_build(tmp_path / "go"), {"text": "started"}, {"until": (ended := threading.Event()), "text": "third"},
                         {"text": "private and BUILT"}]
    _say(chat, "build")
    _until(lambda: "started" in _texts(chat))
    [(_path, note)] = chat.bridge.turns.notes()
    _say(chat, "chat on")
    _until(lambda: len(chat.model.requests) == 3)
    _end(tmp_path / "go")
    if here:
        _say(chat, "and?")
        _until(lambda: "Queued behind the current reply." in _texts(chat))
    else:
        chat.client.submit(chat.home, note["root"], "a question of my own", subject=host_owner_subject(),
                           submission_id="typed", turn_author={"id": "me", "name": "Me"})
    ended.set()
    _until(lambda: not chat.bridge.turns.notes() or any("later" in p.name for p, _n in chat.bridge.turns.notes()))
    time.sleep(2)
    assert len(chat.model.requests) == 4
    assert _texts(chat).count("private and BUILT") == int(here)
    assert sum("agent's own chat" in text for text in _texts(chat)) == int(not here)


@pytest.mark.parametrize("said, told", [
    ("Operation interrupted: waiting for model response (2.2s elapsed).", "(no reply: the turn ended interrupted)"),
    ("Operation interrupted during retry (no reply, attempt 1/3).", "(no reply: the turn ended interrupted)"),
    ("Operation interrupted.", "(no reply: the turn ended interrupted)"),
    ("Twelve stars so far", "Twelve stars so far")])
def test_a_stopped_turn_sends_only_what_the_agent_wrote(said, told):
    from agent_runtime.turn_requests import reply_text

    ended = {"status": "terminal", "outcome": "interrupted"}
    assert reply_text({**ended, "result": {"interrupted": True, "final_response": said}}) == told
