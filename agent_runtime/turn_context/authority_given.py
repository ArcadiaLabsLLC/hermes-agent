"""What an agent is given beside the message on upstream's session authority: its instructions, its folder and the
turn's own facts, composed by the one builder every chat turn has (``mission_chat_turn_context``).

What stands for the whole chat (the assigned repo slots' and the categories' files) goes in the system part. A
continuing chat reuses the prompt stored on its first turn, so a file changed since asks upstream for one refresh.
What belongs to the turn (required and queued skills, the Runtime Situation, the limits) is upstream's per-turn note:
it stays beside the message as model-only text (``api_content``), later turns replay it unchanged, and the person's
words stay as typed. The builder writes a block whole once and says "unchanged" after, until a compression drops it.
"""

from __future__ import annotations

import contextlib
import hashlib
from dataclasses import dataclass, replace
from typing import Any, Iterable

__layer__ = "lanes"
__all__ = ["TurnGiven", "carry_turn_note", "drop_turn_note", "given_to_turn", "notices_of_this_turn", "own_character",
           "refresh_changed_instructions"]


@dataclass
class TurnGiven:
    """``note``: the turn's model-only text. ``slot_bindings``: the assigned slots, whose env its commands get.
    ``workspace_id``: the agent copy's workspace, whose slots a worktree cut in the turn is recorded against."""

    note: str = ""
    workspace_id: str | None = None
    slot_bindings: tuple = ()


def given_to_turn(given: TurnGiven, persona: Any, instance: Any, *, root: str, turn_id: str, history: Iterable[Any],
                  max_seconds: Any, folder_is_chosen: bool, run_workdir: str | None, kept_agent: Any,
                  message: Any = None) -> dict[str, Any]:
    """Fills ``given`` and returns the request's own part of it (``MissionChatTurn`` fields). ``folder_is_chosen``: the
    chat's folder is the person's or a project's, so the agent's own is not looked for. ``kept_agent``: the chat's
    agent of the turn before, whose settled tools the note names. ``message``: the new message, which the pieces of the
    note may read beside the recent ones (``turn_pieces.TurnTalk``)."""

    from agent_runtime.turn_context.mission_chat_slots import bound_turn_resolvers
    from agent_runtime.turn_context.mission_chat_turn_context import build_mission_chat_turn_context
    from agent_runtime.turn_context.turn_pieces import turn_talk
    from agent_runtime.chat_turn import MissionChatWorkdir, RunWorkdirRefused
    from agent_runtime.chat_turn import ProfileRunnerError
    from agent_runtime.vocabulary import bind_persona_turn_agent

    history, resolvers = list(history or ()), bound_turn_resolvers()
    if folder_is_chosen:
        resolvers = replace(resolvers, mission_chat_workdir=lambda *_a, **_k: MissionChatWorkdir())
    try:
        with contextlib.nullcontext() if kept_agent is None else bind_persona_turn_agent(kept_agent):
            context = build_mission_chat_turn_context(
                persona=persona, instance=instance, session_id=root, native_history=_as_sent(history),
                max_seconds=max_seconds, run_workdir=run_workdir, resolvers=resolvers,
                talk=turn_talk(message, history))
    except RunWorkdirRefused as exc:
        raise ProfileRunnerError(str(exc)) from exc
    context_id = "ctx_" + hashlib.sha256(f"{root}|{turn_id}".encode()).hexdigest()[:16]
    given.note = context.note(context_id=context_id)
    given.slot_bindings, given.workspace_id = context.slot_bindings, getattr(instance, "workspace_id", None)
    return {"workdir": context.workdir, "workspace_agents_content": context.workspace_agents_content}


#: What Eternia's chat shows, on a computer and a phone. Upstream's own text for its app also names what is not here
#: (its preview pane and inline widgets, math, callouts, Markdown images), in the same sentences as the rest.
APP_HINT = (
    "Eternia app chat (computer or phone). Markdown renders: headings, lists, quotes, tables, code blocks, bold, italic, "
    "inline code and links; not math, callouts or Markdown images. To show a local file, write MEDIA:/absolute/path/to/file "
    "alone on its own line: an image appears in the chat, a document as a card that opens."
)


@contextlib.contextmanager
def own_character() -> Any:
    """The scope of an agent's turn in which upstream adds no coding brief ("You are a coding agent pairing with the
    user") and no nudge that goes with it because the agent's folder is a repository, and tells it of our app and not
    of its own. ``agent.coding_context`` and ``platform_hints.desktop`` in its profile or the install, when set, stand
    (an ``append`` is added to our text)."""

    from agent_runtime.install_roots import readonly_section_scope
    from hermes_cli.config_store import ConfigLayer, ConfigStore, OnReadError
    from hermes_constants import get_default_hermes_root, get_hermes_home

    home = get_hermes_home()
    written = [ConfigStore.for_home(place).read(ConfigLayer.RAW, on_error=OnReadError.EMPTY)
               for place in (home, get_default_hermes_root(home=home))]

    def named(section, key, default):
        return next((value for config in written if (value := (config.get(section) or {}).get(key)) is not None), default)

    # MUTATION: answer "auto" and test_an_agent_in_a_repository_keeps_its_own_character is told it is a coding agent.
    mode, hint = named("agent", "coding_context", "off"), named("platform_hints", "desktop", {})
    hint = {"replace": APP_HINT, **(hint if isinstance(hint, dict) else {"append": hint})}
    # MUTATION: drop the second scope and test_an_agent_is_told_what_our_app_shows reads of a preview pane.
    with (readonly_section_scope("agent", lambda section: {**section, "coding_context": mode}),
          readonly_section_scope("platform_hints", lambda section: {**section, "desktop": hint})):
        yield


def _as_sent(history: Iterable[Any]) -> list[dict[str, Any]]:
    """The notes the agent got beside the chat's messages, none of the person's own words: a block they typed says
    nothing of what it was told. Where the chat was shortened and no message after the summary has a note, none counts:
    what the summary took may have been newer than what is left."""

    from agent_runtime.turn_context.turn_pieces import note_in
    from session_rules.turns import is_compaction_summary_message

    rows, before_the_summary = [], 0
    for row in history:
        if is_compaction_summary_message(row):
            before_the_summary = len(rows)
        if isinstance(row, dict) and (note := note_in(row)) is not None:
            rows.append({"role": "user", "content": note["text"]})
    # MUTATION: answer every row and test_going_back_to_an_earlier_state_is_told's shortened chat says "unchanged".
    return rows if len(rows) > before_the_summary else []


def carry_turn_note(agent: Any, message: Any, note: str, kwargs: dict[str, Any]) -> tuple[Any, str]:
    """``(message, text for the request alone)``: hands the note to the turn. A message with pictures would store it
    as one of its parts, so there it goes in the request alone; Codex's own app server takes no note at all, so there
    it is in the message it is sent and the stored one stays as typed."""

    from agent_runtime.turn_context.surface_prompt_note import stage_turn_note

    if not note:
        return message, ""
    if not isinstance(message, str):
        return message, note
    if getattr(agent, "api_mode", None) == "codex_app_server":
        if kwargs.get("persist_user_message") is None:
            kwargs["persist_user_message"] = message
        return f"{message}\n\n{note}", ""
    stage_turn_note(agent, note)
    return message, ""


def drop_turn_note(agent: Any, note: str) -> None:
    """A turn that ended before its request left the note waiting: the next turn has its own."""

    if waiting := getattr(agent, "_gateway_turn_context_notes", ""):
        agent._gateway_turn_context_notes = waiting.replace(note, "").strip()


def refresh_changed_instructions(agent: Any, system_message: str) -> None:
    """A chat whose stored prompt lacks this turn's instructions gets a new one, once: the next is stored with them."""

    from agent_runtime.turn_context.surface_prompt_note import prompt_in_force
    from agent_runtime.upstream_doors import agent_session_store

    stored = prompt_in_force(agent)
    # MUTATION: return here and test_a_changed_instruction_file_is_read_at_the_next_turn reads the old one.
    if stored and system_message.strip() not in stored and (store := agent_session_store(agent)) is not None:
        store.sessions.request_prompt_refresh(agent.session_id)


@contextlib.contextmanager
def notices_of_this_turn(agent: Any):
    """The harness notices steered into ``agent`` meanwhile end with this turn: one no tool result took to the model is
    taken back by its ticket. Without one upstream hands it on as the chat's next message, a paid turn that raises the
    notice again and whose answer the person gets for their own. What a person steered carries no such ticket."""

    tickets: list[str] = []
    agent._turn_notice_tickets = tickets
    try:
        yield
    finally:
        agent._turn_notice_tickets = None
        for ticket in tickets:
            agent.withdraw_steer(ticket)
