"""What is added to a turn's message, piece by piece: the one place to add another (:data:`PIECES`).

A piece is a function of its own that takes the turn's facts (:class:`TurnFacts`) and answers text, or nothing. One that
fails is logged, named to the agent in the note's last line, and costs only itself. A piece with a ``tag`` is a block of
its own before the Runtime Situation, and says itself whether its text stands in the chat already; one without is a
line at the situation's end, true for THIS turn and sent with every one.

:func:`note_in` reads a stored message back: what stood in it, in the words the model got.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from agent_runtime.chat_turn import TurnWallBudget, render_turn_budget_line
from agent_runtime.turn_context.hud.capability import render_capability_block
from agent_runtime.turn_context.mission_chat_skill_preload import _resolve_skill_preload
from agent_runtime.turn_context.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.turn_context.scene import SCENE_TAG, scene_block

__layer__ = "lanes"
__all__ = ["BLOCK_TAGS", "PIECES", "Piece", "TurnFacts", "TurnTalk", "note_in", "turn_talk", "unread_line", "written"]

logger = logging.getLogger(__name__)

SITUATION_TAG, SKILLS_TAG = "runtime_context", "skill_preload"
_UNREAD = "- Could not be read for this turn, so it is missing here and not empty: "


@dataclass(frozen=True, slots=True)
class TurnTalk:
    """What is being said: the new message, and what you and the agent said before it in this chat, oldest first, as
    ``(role, words)``. No notes, tool results or summaries."""

    new: str = ""
    recent: tuple[tuple[str, str], ...] = ()


def turn_talk(message: Any, history: Iterable[Any]) -> TurnTalk:
    from session_rules.turns import flatten_message_text, is_compaction_summary_message

    return TurnTalk(new=flatten_message_text(message), recent=tuple(
        (row["role"], words) for row in history or ()
        if isinstance(row, dict) and row.get("role") in ("user", "assistant") and row.get("display_kind") != "hidden"
        and not is_compaction_summary_message(row) and (words := flatten_message_text(row.get("content")))))


@dataclass(slots=True)
class TurnFacts:
    """What a piece may read. ``history``: the messages that carry notes, as the agent got them. ``unread``: the names
    of what could not be read. ``record``: the chat's root row as the turn found it (``ChatRecord.root``), ``None`` for
    a turn of no saved chat."""

    persona: Any
    instance: Any
    session_id: str
    resolvers: MissionChatTurnResolvers
    talk: TurnTalk = TurnTalk()
    record: Mapping[str, Any] | None = None
    history: list[dict[str, Any]] = field(default_factory=list)
    wall_budget: TurnWallBudget | None = None
    capability: dict[str, Any] = field(default_factory=dict)
    unread: list[str] = field(default_factory=list)

    def read(self, name: str, ask: Callable[[], Any], instead: Any = None) -> Any:
        """``ask()``, or ``instead`` with *name* among the ``unread``."""

        try:
            return ask()
        # MUTATION: raise it and test_a_part_that_fails_costs_its_own_line_never_the_turn has no turn.
        except Exception:
            logger.warning("the %s could not be read for this turn", name, exc_info=True)
            if name not in self.unread:
                self.unread.append(name)
            return instead


@dataclass(frozen=True, slots=True)
class Piece:
    name: str
    write: Callable[[TurnFacts], str | None]
    tag: str = ""


def _skills(facts: TurnFacts) -> str:
    return _resolve_skill_preload(persona=facts.persona, session_id=facts.session_id, native_history=facts.history,
                                  resolvers=facts.resolvers, unread=facts.unread)


#: In the order the model reads them. The tool servers stay a voice of their own beside the tools: their refusals resolve
#: at a different point and are gated on the admission kill switch.
PIECES: tuple[Piece, ...] = (
    Piece("scene", lambda facts: scene_block(facts.record, facts.history), tag=SCENE_TAG),
    Piece("skills", _skills, tag=SKILLS_TAG),
    Piece("time limit", lambda facts: render_turn_budget_line(facts.wall_budget)),
    Piece("tool limits", lambda facts: render_capability_block(facts.capability)),
    Piece("tool servers", lambda facts: facts.resolvers.admission_line(facts.persona, session_id=facts.session_id)),
)
#: Every block a note can hold.
BLOCK_TAGS = (*(piece.tag for piece in PIECES if piece.tag), SITUATION_TAG)


def written(facts: TurnFacts, pieces: Iterable[Piece]) -> dict[str, str]:
    """The text of each of *pieces* that has one, by name, in order."""

    texts = ((piece.name, facts.read(piece.name, lambda piece=piece: piece.write(facts))) for piece in pieces)
    return {name: str(text) for name, text in texts if text}


def unread_line(names: Iterable[str]) -> str:
    """The agent is told what is missing; the chat's context shows it from there (:func:`note_in`)."""

    named = ", ".join(dict.fromkeys(names))
    return _UNREAD + named if named else ""


def note_in(row: Mapping[str, Any], *, skill_text: bool = True) -> dict[str, Any] | None:
    """What stood in the note of a stored message, or ``None`` for one stored without: ``text``, to the letter;
    ``whole``, whether the situation is in it and not only said to be unchanged; ``unread``, the names of what was
    missing. The person's own words are never read for it. ``skill_text`` false: the skills by name alone, and that
    their text is left out."""

    sent, words = row.get("api_content"), row.get("content")
    if row.get("role") != "user" or not isinstance(sent, str):
        return None
    # MUTATION: start at 0 and test_the_panel_shows_what_the_model_got takes a block the person typed for the note.
    after = len(words) if isinstance(words, str) and sent.startswith(words) else 0
    starts = [at for tag in BLOCK_TAGS if (at := sent.find(f"<{tag} ", after)) >= 0]
    ends = [at + len(tag) + 3 for tag in BLOCK_TAGS if (at := sent.rfind(f"</{tag}>", after)) >= 0]
    if not starts or not ends:
        return None
    text = sent[min(starts):max(ends)]
    situation = text[text.rfind(f"<{SITUATION_TAG} "):]
    skills = text.find(f"<{SKILLS_TAG} ")
    if not skill_text and skills >= 0 and 'delivery="unchanged"' not in (opening := text[skills:].split("\n", 1)[0]):
        end = text.rfind(f"</{SKILLS_TAG}>")
        # MUTATION: keep the text and test_a_paired_device_reads_its_skills_by_name reads the skill.
        text = f"{text[:skills]}{opening}\n(The text of these skills is left out here.)\n{text[end:]}"
    missing = next((line[len(_UNREAD):] for line in situation.splitlines() if line.startswith(_UNREAD)), "")
    return {"text": text, "whole": 'delivery="snapshot"' in situation.split("\n", 1)[0],
            "unread": missing.split(", ") if missing else []}
