"""What a story's agent may call: nothing that reaches another chat, another agent, a person outside or the account, or writes
what its every other chat reads (a saved note, a skill). Asked before each call by the eternia-harness
plugin, so it holds outside a turn too (the look back after one, ``/refine``); a request to another agent and a schedule ask at their own
doors, in the same words. What an agent does with a terminal, a browser or files you gave it is not held here.

What a chat began with is read once, as its turn is prepared (:func:`know_the_turns_chat`), and never changes once somebody
wrote there; a call outside a turn of this process reads the chat's store. The same module puts a person's line before an
opening where the model is asked, as most strict chat templates and Google want one first."""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["STORY_STAYS_HERE", "know_the_turns_chat", "opens_with_its_agent", "put_a_person_first", "story_call_refusal", "turn_in_a_story"]

STORY_STAYS_HERE = ("This chat is a story, and what happens in a story stays in it, so nothing was sent or saved outside it. "
                    "Tell the person they can ask for this in an ordinary chat.")
#: What a story's agent may call, by name; any other tool is refused there, one nobody has decided about too. Each works on
#: this computer, on the web or in the story alone: ``session_search`` finds the story itself and no other chat, and
#: ``schedule_manage`` holds its schedules to it.
_ALLOWED = frozenset({
    "annotate_preview", "browser_cdp", "browser_dialog", "browser_exec", "browser_vault", "clarify", "close_terminal", "computer_use",
    "delegate_task", "desktop_preview", "drive_preview", "execute_code", "focus_pane", "gui_tour", "image_generate", "patch",
    "process_manage", "react_to_message", "read_file", "read_terminal", "read_window_below", "schedule_manage", "search_files",
    "session_search", "set_theme", "show_tip", "skill_search", "skill_view", "skills_list", "terminal", "text_to_speech",
    "todo_list", "tool_call", "tool_describe", "tool_search", "video_analyze", "video_generate", "vision_analyze", "web_extract",
    "web_search", "write_file", "x_search", "xai_video_edit", "xai_video_extend"})
#: The tools of an MCP server the person added, and Eternia's pages made by an agent.
_ALLOWED_FAMILIES = ("mcp__", "launcher_generated_")
#: What upstream writes in the turn it puts first itself (``anthropic_message_convert``, ``bedrock_adapter``).
_NOBODY_YET = "(empty)"
#: ``(home, chat)`` -> whether it is a story, of the chats a turn of this process ran in; those that began with an opening.
_stories: dict[tuple[str, str], bool] = {}
_opened: set[tuple[str, str]] = set()


def _key(session_id: str) -> tuple[str, str]:
    from hermes_constants import get_hermes_home

    return str(get_hermes_home()), session_id


def know_the_turns_chat(session_id: str, chat: Any) -> None:
    """Keep what *chat* (None: saved nowhere yet), which the turn being prepared has read, began with."""

    try:
        story = chat is not None and chat.story
    except ValueError:
        story = True
    for key in {_key(session_id), _key(str(chat.root["id"]) if chat is not None else session_id)}:
        _stories[key] = story
        (_opened.add if opens_with_its_agent(chat) else _opened.discard)(key)


def opens_with_its_agent(chat: Any) -> bool:
    """Whether the first message of *chat* is an opening."""

    from agent_runtime.chats import row_metadata

    begins = row_metadata(chat.root).get("begins") if chat is not None else None
    return isinstance(begins, dict) and bool(begins.get("opening"))


def _names_of(session_id: str | None) -> list[tuple[str, str]]:
    """What the chat is known by: compressed since its turn began, it goes on under another id than its root's."""
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    root = getattr(agent, "_persona_chat_root_session_id", None) if getattr(agent, "session_id", None) == session_id else None
    return [_key(str(each)) for each in (session_id, root) if each]


def turn_in_a_story(session_id: str | None, *, likely_home: Any = None) -> bool:
    """``chat_settings.in_a_story``, as the chat's turn has read it."""

    from agent_runtime.chat_settings import in_a_story

    known = next((_stories[key] for key in _names_of(session_id) if key in _stories), None)
    return in_a_story(session_id, likely_home=likely_home) if known is None else known


def put_a_person_first(request: Any, *, session_id: str | None = None, **_context: Any) -> dict | None:
    """The provider kwargs with a user line before the opening they start with, or None. Only the request carries it. A route
    that puts one first itself has one here already; a chat that began with no opening is sent as it is."""

    key = "input" if isinstance(request.get("input"), list) else "messages"
    messages = request.get(key) or []
    at = next((at for at, message in enumerate(messages) if message.get("role") not in ("system", "developer")), None)
    # MUTATION: leave the opening out and test_an_opening_has_a_person_before_it_where_the_model_is_asked changes the other chat.
    if at is None or messages[at].get("role") != "assistant" or _opened.isdisjoint(_names_of(session_id)):
        return None
    return {**request, key: [*messages[:at], {"role": "user", "content": _NOBODY_YET}, *messages[at:]]}


def story_call_refusal(tool_name: Any, session_id: str | None) -> str | None:
    """Why the call may not run in this chat, or None."""

    name = str(tool_name or "")
    if name in _ALLOWED or name.startswith(_ALLOWED_FAMILIES):
        return None
    # MUTATION: answer None and test_a_story_hands_no_words_on reddens.
    if turn_in_a_story(session_id):
        return STORY_STAYS_HERE
    if session_id:  # somebody wrote there, so it never becomes one: the next call reads no store
        _stories[_key(str(session_id))] = False
    return None
