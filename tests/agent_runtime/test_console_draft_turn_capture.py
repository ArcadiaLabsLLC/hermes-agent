"""A watched persona chat's finished turn is what upstream's next-prompt prediction drafts from."""

import pytest

from agent_runtime.console import SuggestionRefused, keep_turn_capture
from agent_runtime.console.drafts.turn_captures import predict_draft, watch_chats
from agent_runtime.vocabulary import bind_persona_turn_agent

HISTORY = [{"role": "user", "content": "plan the trip"}, {"role": "assistant", "content": "Here is a plan."}]


class _Agent:  # a turn's agent: the capture holds it by weak reference
    def __init__(self, **fields):
        self.__dict__.update(fields)


def _agent(chat="chat-a", turn="persona-turn-1"):
    return _Agent(_persona_chat_root_session_id=chat, _persona_chat_turn_id=turn, session_id="native-1",
                  _cached_system_prompt="system", tools=[], model="m-1", provider="p-1")


def _end_turn(agent):
    with bind_persona_turn_agent(agent):
        keep_turn_capture(conversation_history=list(HISTORY), turn_id="agent-turn-1", model=agent.model)


@pytest.fixture
def predicted(monkeypatch):
    seen = []
    monkeypatch.setattr("agent.prompt_suggestion.predict", lambda capture: seen.append(capture) or "book the hotel")
    yield seen
    watch_chats(None)


def test_the_draft_is_predicted_from_the_watched_chats_own_turn(predicted):
    watch_chats(lambda chat: chat == "chat-a")
    _end_turn(_agent())

    # MUTATION: key the capture by agent.session_id instead of the chat root and this refuses.
    assert predict_draft("chat-a", "persona-turn-1") == {"text": "book the hotel", "provider": "p-1", "model": "m-1"}
    assert predicted[0].messages == HISTORY and predicted[0].system_prompt == "system"


@pytest.mark.parametrize("case", ["unwatched", "newer_turn", "no_persona_turn"])
def test_no_kept_turn_gives_no_draft(predicted, case):
    watch_chats(lambda chat: chat == "chat-a")
    if case == "unwatched":
        _end_turn(_agent(chat="chat-b"))  # MUTATION: drop the watched() check and chat-b is kept
        chat, turn = "chat-b", "persona-turn-1"
    elif case == "newer_turn":
        _end_turn(_agent())
        chat, turn = "chat-a", "persona-turn-2"  # MUTATION: drop the turn-id fence and an old turn is drafted
    else:
        keep_turn_capture(conversation_history=list(HISTORY), turn_id="agent-turn-1")
        chat, turn = "chat-a", ""

    with pytest.raises(SuggestionRefused, match="context_unavailable"):
        predict_draft(chat, turn)
    assert predicted == []
