"""An agent with faces begins its reply with one: the person gets the face beside the words and never the tag, and an
agent without faces sends and gets what it always did."""

from __future__ import annotations

import base64
import types

import pytest

from agent.memory_context import StreamingContextScrubber
from agent.stream_delivery import StreamDeliveryMixin, settle_handoff_hold
from agent.think_scrubber import StreamingThinkScrubber
from agent_runtime.chats import project_native_message, reply_without_face, wear_faces
from agent_runtime.serve_methods import RpcContext, handle_request
from agent_runtime.vocabulary import STDIO_OWNER, bind_persona_turn_agent
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)


def _faces(home, *names):
    folder = home / "assets" / "faces"
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / f"{name}.png").write_bytes(b"\x89PNG " + name.encode())
    return folder


def _heard(turn, kind="message.delta"):
    return [event["payload"] for event in turn.events if event.get("type") == kind]


def _resumed(authority, session_id):
    async def resumed():
        rpc, _ = await authority.client()
        return (await rpc("session.resume", session_id=session_id))["messages"]

    return [row for row in authority.run(resumed()) if row["role"] == "assistant"]


@pytest.mark.timeout(90)  # a real gateway starts
def test_an_agent_without_faces_is_told_of_none_and_keeps_its_words(persona_turns):
    authority, model, _persona = persona_turns
    model.script = [{"text": "[face:joy] As ever."}]
    turn = authority.turn("hello")
    assert "[face:" not in model.requests[0]["messages"][0]["content"]
    assert "".join(each["text"] or "" for each in _heard(turn)) == "[face:joy] As ever."
    row, = _resumed(authority, turn.session_id)
    assert row["content"] == "[face:joy] As ever." and "'face'" not in f"{turn.events}{row}"


@pytest.mark.timeout(90)
def test_the_person_gets_the_face_and_never_its_tag(persona_turns):
    from agent.side_question import answer_side_question

    authority, model, _persona = persona_turns
    _faces(authority.home, "amusement", "neutral")
    model.script = [{"text": "[face:amusement]\n\nLet me look.", "tool": "todo", "args": {}},
                    {"text": "[face:smugness] Found it."}, {"text": "[face:amusement] On Tuesday."}]
    turn = authority.turn("where is it?")
    told, *history = model.requests[1]["messages"]
    assert "amusement, neutral" in told["content"] and "Let me look." in str(history) and "[face" not in str(history)
    said = [(each.get("face"), each["text"]) for each in _heard(turn) if each["text"] is not None]
    assert said == [("amusement", "Let me look."), ("neutral", "\n\nFound it.")]  # with the first words, not after them
    # The interim, the spoken and the finished text among them; a chat's facts name its instructions too.
    assert "[face" not in str([event for event in turn.events if event.get("type") != "session.info"])
    shown = [(row["display_metadata"]["face"], row["content"]) for row in _resumed(authority, turn.session_id)]
    assert shown == [("amusement", "Let me look."), ("neutral", "Found it.")]

    runner = authority.held["runner"]
    agent = next(kept[0] for kept in runner._agent_cache.values() if kept[0].session_id == turn.session_id)
    # What is asked beside a chat runs on a copy that was told of the faces too.
    assert answer_side_question("when?", [], parent_agent=agent) == "On Tuesday."


class _Agent(StreamDeliveryMixin):
    """Upstream's way of a reply to its readers, without a model."""

    session_id, _current_turn_id, model, provider, platform = "s", "", "", "", ""
    reasoning_callback = _stream_callback = None

    def __init__(self, names):
        self._stream_think_scrubber, self._stream_context_scrubber = StreamingThinkScrubber(), StreamingContextScrubber()
        self.pieces, self.chat = [], types.SimpleNamespace(
            _ctx=types.SimpleNamespace(mute_notification_reply=False), _publish_execution=self._told)
        self.stream_delta_callback = lambda text: self.chat._publish_execution("message.delta", {"text": text})
        wear_faces(self, names, self.chat)

    def _told(self, event, payload):
        self.pieces.append((payload.get("face"), payload["text"]))

    def _strip_think_blocks(self, content):
        return content or ""

    def _build_assistant_message(self, message, finish_reason):
        return {"role": "assistant", "content": self._strip_think_blocks(message.content).strip()}

    def streams(self, *pieces):
        """What the chat gets of an answer that came in *pieces*, and the message that is saved of it."""
        self.pieces.clear()
        self._claim_stream_writer()
        self._current_streamed_assistant_text = ""
        for piece in pieces:
            self._fire_stream_delta(piece)
        settle_handoff_hold(self, deliver=True)
        return self.pieces, self._build_assistant_message(types.SimpleNamespace(content="".join(pieces)), "stop")


@pytest.mark.parametrize(("pieces", "face", "words"), [
    (("[fa", "ce:jo", "y]", " ", "Hi", " you"), "joy", ["Hi", " you"]),
    (("[face:joy][Face: joy ]Hi",), "joy", ["Hi"]),
    (("[face:joy Hi", " you"), "neutral", ["[face:joy Hi", " you"]),  # it never closes: text
    (("Hi ", "[face:joy] you"), "neutral", ["Hi ", "[face:joy] you"]),  # further on: text
    (("[a link](x)",), "neutral", ["[a link](x)"]),
])
def test_a_tag_is_taken_off_however_it_comes(pieces, face, words):
    told, saved = _Agent(("joy",)).streams(*pieces)
    assert told == [(face, words[0]), *((None, word) for word in words[1:])]
    assert saved == {"role": "assistant", "content": "".join(words), "display_metadata": {"face": face}}


@pytest.mark.parametrize("reply", ["[face:joy]", "[face:joy]\n", "[face:jo"])
def test_a_reply_that_is_only_a_tag_is_an_empty_reply(reply):
    assert _Agent(("joy",)).streams(reply) == ([], {"role": "assistant", "content": ""})


def test_a_reply_waits_only_for_what_may_be_a_tag():
    agent = _Agent(("joy",))

    def held(text):
        """How many characters have come when the first is let through."""
        agent.pieces.clear()
        agent._claim_stream_writer()
        for at, character in enumerate(text, 1):
            agent._fire_stream_delta(character)
            if agent.pieces:
                return at - 1
        return None

    assert [held(text) for text in ("Hi", "[x", "[facts", "[face: joy!", "[face:joy Hi")] == [0, 1, 4, 10, 10]
    assert held("[face: " + "a" * 60) == 39 and held("[face: " + "a" * 32 + " b") == 40  # the longest there is
    assert agent.chat._publish_execution == agent._told  # the next word meets nothing of ours


def test_an_answer_no_stream_brought_still_has_its_face():
    agent = _Agent(("joy",))
    saved = agent._build_assistant_message(types.SimpleNamespace(content="[face:joy] Hi"), "stop")
    assert (agent.pieces, saved["content"], saved["display_metadata"]) == ([("joy", "")], "Hi", {"face": "joy"})
    # Upstream's summary at the step limit and a program's own reply are cleaned on no other way.
    with bind_persona_turn_agent(agent):
        assert reply_without_face(response_text="[face:joy] Summed up [face:joy].", session_id="s") == "Summed up [face:joy]."
        assert reply_without_face(response_text="Summed up [face:joy].", session_id="s") is None
        assert reply_without_face(response_text="[face:joy] A helper's.", session_id="another") is None
    agent._persona_chat_client_message_id = "m"
    row = {"role": "assistant", "content": "[face:joy] Summed up."}
    assert project_native_message(agent, row, row["content"], 3) == ("assistant", "Summed up.")
    assert row["display_metadata"] == {"face": "joy"}
    agent._claim_stream_writer()
    agent._fire_stream_delta("[face:joy] Hal")
    stopped = {"role": "assistant", "content": "Hal", "display_metadata": {"interrupted": True}}
    project_native_message(agent, stopped, "Hal", 4)
    assert stopped["display_metadata"] == {"interrupted": True, "face": "joy"}

    wear_faces(agent, (), None)  # its pictures are gone: the next turn is an ordinary one
    assert agent.streams("[face:joy] Hi") == ([(None, "[face:joy] Hi")], {"role": "assistant", "content": "[face:joy] Hi"})
    with bind_persona_turn_agent(agent):
        assert reply_without_face(response_text="[face:joy] Hi", session_id="s") is None


def test_a_face_is_a_picture_of_that_folder_and_nothing_else(tmp_path, monkeypatch):
    home = tmp_path / "root" / "profiles" / "alice"
    folder = _faces(home, "amusement", "Neutral", "two words")
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_PROFILE", "alice")
    (home / "key.png").write_bytes(b"secret")
    (folder / "leak.png").symlink_to(home / "key.png")
    (folder / "note.txt").write_text("no picture")
    (folder / "empty.png").write_bytes(b"")
    with (folder / "huge.png").open("wb") as huge:
        huge.truncate(8 * 1024 * 1024 + 1)

    def asked(**params):
        return handle_request({"jsonrpc": "2.0", "id": "r", "method": "runtime.profiles.faces", "params": params},
                              RpcContext(caller=STDIO_OWNER))["result"]

    assert [face["name"] for face in asked(profile="alice")["faces"]] == ["amusement", "neutral"]
    face = asked(profile="alice", name="amusement")
    assert (face["media_type"], base64.b64decode(face["data_base64"])) == ("image/png", b"\x89PNG amusement")
    for name in ("leak", "huge", "empty", "../../key", "../faces/amusement", str(home / "key")):
        assert asked(profile="alice", name=name) == {"ok": False, "profile": "alice", "name": name, "reason": "not_found"}
    assert asked(profile="../alice")["reason"] == "invalid_profile"
    before = asked(profile="alice")["faces"][0]["version"]
    (folder / "amusement.png").write_bytes(b"another picture")
    assert asked(profile="alice")["faces"][0]["version"] != before
