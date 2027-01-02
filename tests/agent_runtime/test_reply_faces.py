"""An agent with faces begins its reply with one: the person gets the face beside the words and never the tag, and an
agent without faces sends and gets what it always did."""

from __future__ import annotations

import base64
import types

import pytest

from agent.memory_context import StreamingContextScrubber
from agent.agent_runtime_helpers import strip_think_blocks
from agent.codex_runtime import make_codex_app_server_event_bridge
from agent.stream_delivery import StreamDeliveryMixin, settle_handoff_hold
from agent.think_scrubber import StreamingThinkScrubber
from agent.transports import get_transport
from agent.transports.types import NormalizedResponse
from agent.chat_completion_helpers import _alias_tool_search_bridge_for_xai
from agent.turn_final_response import _absorb_continuation_fragments
from agent.turn_truncation import normalize_response_for_agent
from agent.vision_message_prep import VisionMessagePrepMixin
from agent_runtime.chats import face_of_last_answer, project_native_message, reply_without_face, wear_faces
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
    facts, = _heard(turn, "plugin.eternia-harness.turn.facts")
    assert "face" not in facts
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
    # For a chat that is opened again meanwhile: its line, before the reply is finished, has the saved row's face.
    facts, = _heard(turn, "plugin.eternia-harness.turn.facts")
    kinds = [event.get("type") for event in turn.events]
    assert facts["face"] == "neutral" and kinds.index("plugin.eternia-harness.turn.facts") < kinds.index("message.complete")

    runner = authority.held["runner"]
    agent = next(kept[0] for kept in runner._agent_cache.values() if kept[0].session_id == turn.session_id)
    # What is asked beside a chat runs on a copy that was told of the faces too.
    assert answer_side_question("when?", [], parent_agent=agent) == "On Tuesday."


class _Chat:
    def __init__(self):
        self.pieces, self._ctx = [], types.SimpleNamespace(mute_notification_reply=False)

    def _publish_execution(self, event, payload):
        self.pieces.append((payload.get("face"), payload["text"]))


class _Agent(StreamDeliveryMixin):
    """Upstream's way of a reply to its readers, without a model."""

    session_id, _current_turn_id, model, provider, platform = "s", "", "", "", ""
    reasoning_callback = _stream_callback = interim_assistant_callback = None
    _persona_chat_client_message_id = "m"

    def __init__(self, names, api_mode="chat_completions"):
        self._stream_think_scrubber, self._stream_context_scrubber = StreamingThinkScrubber(), StreamingContextScrubber()
        self.api_mode, self.chat = api_mode, _Chat()
        self.stream_delta_callback = lambda text: self.chat._publish_execution("message.delta", {"text": text})
        wear_faces(self, names, self.chat)

    pieces = property(lambda self: self.chat.pieces)

    _get_transport = VisionMessagePrepMixin._get_transport

    def _strip_think_blocks(self, content):
        return strip_think_blocks(self, content)

    def _build_assistant_message(self, message, finish_reason):
        return {"role": "assistant", "content": self._strip_think_blocks(message.content).strip()}

    def streams(self, *pieces):
        """What the chat gets of an answer that comes in *pieces*."""
        self.pieces.clear()
        self._claim_stream_writer()
        self._current_streamed_assistant_text = ""
        for piece in pieces:
            self._fire_stream_delta(piece)
        settle_handoff_hold(self, deliver=True)
        return list(self.pieces)

    def whole(self, text, finish="stop"):
        """The answer as upstream's loop reads it from its provider."""
        return normalize_response_for_agent(self, types.SimpleNamespace(usage=None, choices=[types.SimpleNamespace(
            finish_reason=finish, message=types.SimpleNamespace(content=text, tool_calls=None))]))

    def message(self, text, finish="stop"):
        """The message that is made of it, and what its chat is told meanwhile."""
        self.pieces.clear()
        made = self._build_assistant_message(self.whole(text, finish), finish)
        return made["content"], made.get("display_metadata"), list(self.pieces)

    def saves(self, row):
        _role, content = project_native_message(self, row, row["content"], 3)
        return content, row.get("display_metadata")


@pytest.mark.parametrize(("pieces", "face", "words"), [
    (("[fa", "ce:jo", "y]", " ", "Hi", " you"), "joy", ["Hi", " you"]),
    (("[face:joy][Face: joy ]Hi",), "joy", ["Hi"]),
    (("[face:mildly amused] Hi",), "neutral", ["Hi"]),  # no picture is called so
    (("[face:joy Hi, ", "you"), "neutral", ["[face:joy Hi, ", "you"]),  # it never closes: text
    (("Hi ", "[face:joy] you"), "neutral", ["Hi ", "[face:joy] you"]),  # further on: text
    (("[a link](x)",), "neutral", ["[a link](x)"]),
])
def test_a_tag_is_taken_off_however_it_comes(pieces, face, words):
    agent = _Agent(("joy",))
    assert agent.streams(*pieces) == [(face, words[0]), *((None, word) for word in words[1:])]
    assert agent.message("<think>which?</think>" + "".join(pieces)) == ("".join(words), {"face": face}, [])


@pytest.mark.parametrize("reply", ["[face:joy]", "[face:joy]\n", "[face:jo"])
def test_a_reply_that_is_only_a_tag_is_an_empty_reply(reply):
    agent = _Agent(("joy",))
    assert agent.streams(reply) == [] and agent.message(reply) == ("", None, [])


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

    assert [held(text) for text in ("Hi", "[x", "[facts", "[face: joy!", "[face:joy Hi,")] == [0, 1, 4, 10, 12]
    assert held("[face:" + "a" * 60) == 40  # the longest there is
    assert "_publish_execution" not in vars(agent.chat)  # the next word meets nothing of ours


def test_an_answer_no_stream_brought_still_has_its_face():
    agent = _Agent(("joy",))
    assert agent.message("[face:joy] Hi") == ("Hi", {"face": "joy"}, [("joy", "")])
    assert agent.message("And you?") == ("And you?", {"face": "neutral"}, [("neutral", "")])
    assert agent.message("[SILENT]") == ("[SILENT]", None, [])  # it says nothing on purpose

    agent.pieces.clear()
    with bind_persona_turn_agent(agent):
        # The summary at the step limit: no message is built of it, and its row is saved after the plugin's look at it.
        summary = agent.whole("[face:joy] Summed up [face:joy].").content
        assert summary == "Summed up [face:joy]." and reply_without_face(response_text=summary, session_id="s") is None
        assert agent.pieces == [("joy", "")]
        assert agent.saves({"role": "assistant", "content": summary}) == (summary, {"face": "joy"})
        assert reply_without_face(response_text="[face:joy] A helper's.", session_id="another") is None

    wear_faces(agent, (), None)  # its pictures are gone: the next turn is an ordinary one
    assert agent.streams("[face:joy] Hi") == [(None, "[face:joy] Hi")]
    assert agent.message("[face:joy] Hi") == ("[face:joy] Hi", None, [])
    with bind_persona_turn_agent(agent):
        assert reply_without_face(response_text="[face:joy] Hi", session_id="s") is None


def test_a_turn_says_the_face_of_its_last_answer():
    agent = _Agent(("joy", "sad"))

    def saved(text):
        row = agent._build_assistant_message(agent.whole(text), "stop")
        agent.saves(row)
        return face_of_last_answer(agent) == (row.get("display_metadata") or {}).get("face"), face_of_last_answer(agent)

    assert face_of_last_answer(agent) is None
    assert [saved(text) for text in ("[face:joy] Let me look.", "[face:sad] Not there.", "[SILENT]")] == [
        (True, "joy"), (True, "sad"), (True, None)]
    agent._build_assistant_message(agent.whole("[face:joy] Hm."), "stop")
    agent._build_assistant_message(agent.whole("[SILENT]"), "stop")
    agent.saves({"role": "assistant", "content": "Hm.", "display_metadata": {"face": "joy"}})  # its silent row is not kept
    assert face_of_last_answer(agent) is None
    wear_faces(agent, (), None)
    assert face_of_last_answer(agent) is face_of_last_answer(None) is None


def test_an_answer_keeps_its_face_when_it_is_cut():
    agent = _Agent(("joy", "sad"))
    first, second = "[face:joy] The first half", "[face:joy] goes on to its end."
    parts = []
    for text in (first, "of the story"):  # cut at the output limit, twice; the second names no face
        assert agent.streams(text)[0][0] == "joy"
        answer = agent.whole(text, "length")
        parts.append((answer.content, False))
        assert agent._build_assistant_message(answer, "length")["display_metadata"] == {"face": "joy"}
    agent.streams(second)
    joined, _ = _absorb_continuation_fragments(agent.whole(second).content, parts, [])
    assert joined == "The first half\nof the story\ngoes on to its end."

    # The connection is lost and what came is all there is; a person stops the answer.
    agent.streams("[face:sad] Hal")
    agent._claim_stream_writer()
    assert agent.message("Hal") == ("Hal", {"face": "sad"}, [])
    agent.streams("[face:sad] Hal")
    stopped = {"role": "assistant", "content": "Hal", "display_metadata": {"interrupted": True}}
    assert agent.saves(stopped) == ("Hal", {"interrupted": True, "face": "sad"})


@pytest.mark.parametrize("show_commentary", [True, False])
def test_each_message_of_a_program_that_runs_the_turn_has_its_face(show_commentary):
    agent = _Agent(("joy", "sad"), "codex_app_server")
    agent.show_commentary = show_commentary
    hears = make_codex_app_server_event_bridge(agent)
    said = ["[face:joy] Let me look.", "[face:sad] Not there.", "No tag."]
    for text in said:
        for piece in (text[:8], text[8:14], text[14:]):
            hears({"method": "item/agentMessage/delta", "params": {"delta": piece}})
        hears({"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": text}}})
    told = [(face, text) for face, text in agent.pieces if face]
    assert [face for face, _ in told] == ["joy", "sad", "neutral"] and "[face" not in str(agent.pieces)
    agent.pieces.clear()
    said.append("[face:sad] Bye.")
    with bind_persona_turn_agent(agent):  # upstream's order: the final answer, then the rows
        said[-1] = reply_without_face(response_text=said[-1], session_id="s")
    assert agent.pieces == [("sad", "")]
    assert [agent.saves({"role": "assistant", "content": text}) for text in said] == [
        ("Let me look.", {"face": "joy"}), ("Not there.", {"face": "sad"}), ("No tag.", {"face": "neutral"}),
        ("Bye.", {"face": "sad"})]
    assert agent.pieces == [("sad", "")]  # what is saved is not told again


def test_what_a_provider_wants_back_has_no_tag(monkeypatch):
    agent = _Agent(("joy",))
    words = {"type": "message", "phase": "commentary", "content": [{"type": "output_text", "text": "[face:joy] Hi"}]}
    monkeypatch.setattr(type(get_transport("chat_completions")), "normalize_response", lambda *_: NormalizedResponse(
        "[face:joy] Hi", None, "stop", provider_data={"codex_message_items": [words]}))
    answer = normalize_response_for_agent(agent, None)
    assert (answer.content, answer.codex_message_items[0]["content"][0]["text"]) == ("Hi", "Hi")


def test_a_call_comes_back_under_its_real_name():
    agent = _Agent(("joy",))
    agent.provider, agent._base_url_hostname = "xai", "api.x.ai"
    bridge = {"type": "function", "function": {"name": "tool_search"}}
    for names in (("joy",), ("joy",), ()):  # the next turn of a kept agent too, and one after its pictures are gone
        wear_faces(agent, names, agent.chat)
        sent, = _alias_tool_search_bridge_for_xai(agent, agent._get_transport(), [bridge])
        asks = types.SimpleNamespace(id="1", function=types.SimpleNamespace(name=sent["function"]["name"], arguments="{}"))
        assert asks.function.name == "hermes_tool_search"
        answer = normalize_response_for_agent(agent, types.SimpleNamespace(usage=None, choices=[types.SimpleNamespace(
            finish_reason="tool_calls", message=types.SimpleNamespace(content="[face:joy] Hm", tool_calls=[asks]))]))
        assert (answer.tool_calls[0].name, answer.content) == ("tool_search", "Hm" if names else "[face:joy] Hm")
        assert agent._get_transport() is agent._get_transport() is agent._transport_cache["chat_completions"]
        assert agent._get_transport("a mode nobody has") is None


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
