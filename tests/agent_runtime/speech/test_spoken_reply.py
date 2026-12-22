"""Contract of speech on a console or paired phone's existing chat turn."""

import subprocess
import sys
from types import SimpleNamespace

from agent_runtime.speech import SpokenReply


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


def test_reasoning_a_hidden_final_and_a_late_delta_are_never_spoken():
    """MUTATION: drop ``kind != "text"`` in ``hear_spoken_delta`` → the reasoning is spoken → red."""
    from agent_runtime.speech import finish_spoken_turn, hear_spoken_delta, open_spoken_turn

    agent, said = SimpleNamespace(session_id="chat"), []

    def emit(_session_id, payload):
        said.append(payload)

    open_spoken_turn(agent)
    hear_spoken_delta(agent, "Never read. ", iteration=1, kind="reasoning", emit=emit)
    hear_spoken_delta(agent, "private tail", iteration=1, kind="text", emit=emit)
    finish_spoken_turn(agent, "", emit=emit)
    hear_spoken_delta(agent, "late. ", iteration=1, kind="text", emit=emit)
    finish_spoken_turn(agent, "late", emit=emit)
    assert said == [{"index": 0, "text": "", "final": True}]  # only the end, so the reader stops


def test_phone_speech_projection_loads_without_site_packages_or_inference():
    program = (
        "import sys; from agent_runtime.speech import SpokenReply; "
        "assert SpokenReply().feed('OK. ') == ['OK.']; "
        "assert not {'agent_runtime.speech.service','speech.synthesis.streaming','tools.tts_tool',"
        "'onnxruntime','torch','agent','jiter'}.intersection(sys.modules)"
    )
    subprocess.run([sys.executable, "-S", "-c", program], check=True)
