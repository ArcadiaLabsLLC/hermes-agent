"""The skill pointer word at its door: both forms round-trip, and a bare name is refused, never guessed."""

import pytest

from agent_runtime.vocabulary import SkillPointerError, parse_skill_pointer, skill_pointer_row


@pytest.mark.parametrize("text, source", [("local/review", "local"), ("realm/team-1/review", "team-1")])
def test_a_pointer_prints_back_and_names_its_source(text, source):
    pointer = parse_skill_pointer(text)
    assert str(pointer) == text
    assert skill_pointer_row(pointer) == {"pointer": text, "skill": "review", "source": source}


@pytest.mark.parametrize("text", ["review", "local/", "local/a/b", "realm/r/", "realm//a", "local/.hidden", "shared/a"])
def test_anything_else_is_not_a_pointer(text):
    # Mutation: parse_skill_pointer reading a bare name as local/<name> -> "review" passes and this goes red.
    with pytest.raises(SkillPointerError):
        parse_skill_pointer(text)
