"""What a story's agent may not carry out of it: words for another chat, a board or a person outside, whichever tool takes
them, and what its every other chat would read: a saved note, a skill. Asked before each call by the eternia-harness
plugin, so it holds outside a turn too (the look back after one, ``/refine``); a request to another agent and a schedule ask at their own
doors, in the same words. What an agent does with a terminal, a browser or files you gave it is not held here."""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["STORY_STAYS_HERE", "story_call_refusal"]

STORY_STAYS_HERE = ("This chat is a story, and what happens in a story stays in it, so nothing was sent or saved outside it. "
                    "Tell the person they can ask for this in an ordinary chat.")
_HANDS_WORDS_ON = frozenset({
    "memory", "skill_manage", "work_row", "cronjob_manage", "send_message", "discord", "discord_admin", "launcher_agent_chat_send",
    "launcher_messaging_composer_send", "launcher_work_task_add", "launcher_work_task_answer",
    "launcher_work_task_assign", "launcher_work_task_close", "launcher_work_task_edit",
    "launcher_calendar_event_create"})


def story_call_refusal(tool_name: Any, session_id: str | None) -> str | None:
    """Why the call may not run in this chat, or None."""

    from agent_runtime.agents import profile_personas
    from agent_runtime.chat_settings import in_a_story
    from hermes_constants import get_hermes_home

    name = str(tool_name or "")
    if name not in _HANDS_WORDS_ON and not name.startswith("kanban_"):
        return None
    # A profile no agent owns has no story.
    # MUTATION: answer None and test_a_story_hands_no_words_on reddens.
    return STORY_STAYS_HERE if in_a_story(session_id) and profile_personas(get_hermes_home()) else None
