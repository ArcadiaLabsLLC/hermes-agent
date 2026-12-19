"""Contract of speech on a console or paired phone's existing chat turn."""

import argparse
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.speech import SpokenReply
from agent_runtime.vocabulary import CALLER_DEVICE, TIER_CONSOLE, RpcCaller
from hermes_cli.harness_parts.chat_turn_argv import add_mission_chat_message_args
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_anchor, chat_turn_message, chat_turn_root
from agent_runtime.chat_turn import ChatProtocolV2Emitter
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run, settle
from tests.agent_runtime.persona_assignments_helpers import _assignment_config, _TranscriptDB
from tests.chat_turn_request import unserved_turn


#: Paired devices here are bound to an account, as account pairing binds them.
pytestmark = pytest.mark.usefixtures("bound_device_scope")


def _frames(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


@pytest.mark.parametrize("paired", [False, True])
@pytest.mark.usefixtures("persisted_persona_samples", "isolate_agent_runtime_root")
def test_the_sentences_arrive_on_the_accepted_turn_before_it_finishes(paired, monkeypatch, capsys):
    jobs = []
    caller = RpcCaller(kind=CALLER_DEVICE, transport="gateway", device_id="phone", device_tier=TIER_CONSOLE)
    context = serve_rpc.RpcContext(spawn_chat_turn=lambda *args: jobs.append(args),
                                   **({"caller": caller} if paired else {}))
    # The chat exists before its first send, in the head home's store: admission verifies the named
    # root's history (``message_admission.require_new_message``) and refuses a root it cannot open.
    import os
    from contextlib import closing
    from agent_runtime.chats import default_persona_session_db, ensure_persona_chat_session
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])
    mint_placed_instance("dev", placement="agent_1")
    with closing(default_persona_session_db()) as db:
        ensure_persona_chat_session(session_db=db, session_id="persona_chat_personainst_dev_agent_1",
                                    persona_id="dev", required=True)
    params = {"persona_id": "dev", "persona_instance_id": "personainst_dev_agent_1",
              "session_id": "persona_chat_personainst_dev_agent_1", "turn_request_id": "call1",
              "message": "Hi", "prepare_spoken_reply": True, "stream": True}
    if paired:
        # A paired device sends as its bound account, so its chat's owner is checked; this test is about
        # the spoken reply, so the check reads the chat as its own.
        from agent_runtime.chats import conversation_access

        monkeypatch.setattr(conversation_access, "existing_persona_chat_messages", lambda **kw: {"ok": True})

    def send(args):
        return serve_rpc.handle_request({"jsonrpc": "2.0", "method": "runtime.chat.message",
                                         "id": 1, "params": args}, context)

    assert "prepare_spoken_reply" in serve_rpc.manifest()["params"]["runtime.chat.message"]
    assert send({**params, "stream": False})["error"]["data"]["reason"] == "prepare_spoken_reply_invalid"
    assert send(params)["result"]["accepted"]
    assert send({**params, "prepare_spoken_reply": False})["result"]["idempotent_replay"]
    [(request_id, argv, turn_id)] = jobs
    assert request_id and turn_id == "call1"
    parser = argparse.ArgumentParser()
    add_mission_chat_message_args(parser)
    args = parser.parse_args(argv[3:])
    cfg, db = _assignment_config(), _TranscriptDB()
    monkeypatch.setattr(chat_turn_anchor, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(chat_turn_root, "_default_persona_session_db", lambda: db)
    monkeypatch.setattr(settle, "_maybe_auto_title_persona_chat", lambda **kw: None)
    first = []

    class Model:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, persona, message, **callbacks):
            callbacks["stream_callback"]("OK. Unconfirmed draft")
            first.extend(_frames(capsys))
            return SimpleNamespace(final_response="OK. All done", input_tokens=2, output_tokens=3,
                                   total_tokens=5, api_calls=1, model="gpt-test", raw={})

    monkeypatch.setattr(run, "GPTPersonaRuntime", Model)
    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(args)) == 0
    frames = first + _frames(capsys)
    spoken = [f for f in frames if f.get("type") == "reply.spoken_sentence"]
    assert spoken[0] in first
    assert [(f["turn_id"], f["sentence_index"], f["text"]) for f in spoken] == [
        ("call1", 0, "OK."), ("call1", 1, "All done")]
    assert frames.index(spoken[-1]) < next(i for i, f in enumerate(frames) if f["type"] == "turn.end")
    assert [f["frame_seq"] for f in frames if "frame_seq" in f] == list(range(1, len(frames)))


def test_hidden_content_never_reaches_either_speaker_even_across_split_delimiters():
    text = ("Hi! <think>Very. Hidden.</think>\n```python\nprint('never.')\n```\n"
            "| a. | b |\n| c | d |\nAt 4°C see [news](https://example.org) for $5.\n"
            "Read MEDIA:/tmp/private.wav or https://example.org. Report: build-deadbeef1234.zip.\n"
            "⚠️ File-mutation verifier: private. Details.\n  • secret. More.\n"
            "Next tail <reasoning>never heard. ")
    reply = SpokenReply()
    spoken = [piece for char in text for piece in reply.feed(char)] + reply.finish(text)
    assert spoken == ["Hi!", "Code omitted.", "Table omitted.", "At 4 degrees Celsius see news for 5 dollars.",
                      "Read or", "Report.", "Next tail"]
    assert SpokenReply().finish("Read.\n```print('never say this')") == ["Read.", "Code omitted."]


def test_numbered_steps_and_abbreviations_keep_the_first_sentence_intact():
    reply = SpokenReply()
    first = "1. Ask Dr. Chen, Mr. Smith, Mrs. Jones and Ms. Ali, e.g. in chat."
    assert reply.feed(first[:7]) == []
    assert reply.feed(first[7:] + "\n2. ") == [first.removeprefix("1. ")]
    assert reply.feed("Wait, i.e. pause until the count is 2. ") == [
        "Wait, i.e. pause until the count is 2."
    ]


def test_attributed_reasoning_tags_hide_tags_and_content_in_both_paths():
    text = 'Start. <think mode="deep </think>">Private. Do not read.</think >Done. '
    reply = SpokenReply()
    assert [piece for char in text for piece in reply.feed(char)] == ["Start.", "Done."]
    assert SpokenReply().finish(text) == ["Start.", "Done."]


def test_a_rewritten_final_can_be_the_last_of_several_segments_and_never_truncates_a_long_sentence():
    reply = SpokenReply()
    assert reply.feed("I will check.") + reply.next_segment() == ["I will check."]
    assert reply.feed("Ready. The draft") == ["Ready."]
    long = "these words " * 700
    pieces = reply.finish("Ready. Our answer is " + long)
    assert " ".join(pieces) == ("Our answer is " + long).strip()
    assert all(0 < len(part) <= 4000 for part in pieces)


def test_a_shifted_final_resumes_after_the_last_sentence_already_spoken():
    reply = SpokenReply()
    assert reply.feed("One. Two. A draft") == ["One.", "Two."]
    assert reply.finish("Intro. One. Two. Two. Done.") == ["Two.", "Done."]


@pytest.mark.parametrize("enabled,state,visible", [
    (False, "completed", "private tail"), (True, "interrupted", "private tail"),
    (True, "failed", "private tail"), (True, "completed", "")])
def test_off_cancel_failure_and_hidden_final_never_flush_a_sentence(enabled, state, visible, capsys):
    emitter = ChatProtocolV2Emitter(turn_id="a", client_message_id="a", prepare_spoken_reply=enabled)
    emitter.progress({"type": "run.progress", "step": "reasoning_summary", "reasoning_summary": "Never read. "})
    emitter.delta("private tail")
    emitter.finish(state=state, visible_reply=visible)
    emitter.delta("late. ")
    emitter.finish(state="completed", visible_reply="late")
    assert all(frame["type"] != "reply.spoken_sentence" for frame in _frames(capsys))


def test_phone_speech_projection_loads_without_site_packages_or_inference():
    program = (
        "import sys; from agent_runtime.speech import SpokenReply; "
        "assert SpokenReply().feed('OK. ') == ['OK.']; "
        "assert not {'agent_runtime.speech.service','speech.synthesis.streaming','tools.tts_tool',"
        "'onnxruntime','torch','agent','jiter'}.intersection(sys.modules)"
    )
    subprocess.run([sys.executable, "-S", "-c", program], check=True)
