"""The ``prompt_observability`` section for one agent, built on demand (owner ruling 2026-11-22).

The section left the agent-list frame: ``runtime.prompt_observability.agent`` builds it for ONE live
instance when an inspection panel opens, and ``runtime.skills.catalog`` / ``harness skills catalog``
fill the skills-catalog fallback by hash. Per-call reads, read-only, never the frame.
:func:`prompt_observability_section` builds it over a roster (every instance, or one).
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any, Iterable

from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.vocabulary import to_jsonable
from .agent_files import workspace_files
from .hoist import (
    _hoist_skills_catalogs,
)
from .mission_chat import mission_chat_prompt_observability
from .skills_resolver import _SkillObservabilityResolver

__layer__ = "lanes"

__all__ = [
    "SectionBuild",
    "materialize_prompt_skills_catalogs",
    "own_chats_skills_catalog",
    "prompt_observability_for_instance",
    "prompt_observability_section",
]


def _persona_instance_id(instance: Any) -> str | None:
    return safe_assignment_token(
        getattr(instance, "id", None) or getattr(instance, "persona_instance_id", None)
    )


@contextmanager
def _chat_reader(session_id):
    """The store that holds the chat, read-only; ``None`` for no chat."""
    from agent_runtime.chats import open_chat

    if not session_id:
        yield None
        return
    with open_chat(session_id) as (_chat, db):
        yield db


def _section(*, roster, session_id=None, catalog_sink=None, skill_text=False) -> dict:
    """The section over *roster*: the runtime personas and the chat *session_id*'s store, under one runtime resolution
    (owner ruling 2026-11-22)."""

    from agent_runtime.agents import AgentStore, is_runtime_persona
    from agent_runtime.install_roots import runtime_resolution_scope

    agents = [agent for agent in AgentStore().list_all() if is_runtime_persona(agent)]
    with runtime_resolution_scope(), _chat_reader(session_id) as session_db:
        return prompt_observability_section(
            personas=agents,
            persona_instances=roster,
            session_db=session_db,
            catalog_sink=catalog_sink,
            skill_text=skill_text,
        )


#: How many stored messages are read at a time while looking back for what a turn was told.
_PAGE = 100


def _sent_situation(session_db: Any, session_id: str | None, *, skill_text: bool) -> dict[str, Any]:
    """What stood beside the newest message of the chat that has a stored note, read from the message itself and never
    put together again; ``{}`` when none has. Lines, so that the panel's plain view is readable: joined, they are the
    request's own text.

    ``newest_message`` is false when something was sent after it that keeps no note, such as a message with a picture,
    whose note goes with its request alone. When the note only says that the situation is unchanged,
    ``unchanged_since`` is the earlier message that holds it in full. A shortened chat is read through all its parts,
    from the one in use. ``skill_text``: see ``note_in``. ``remembered_from``: the chats and days of the lines of past
    chats that went with the message and are stored nowhere."""

    from agent_runtime.turn_context import PAST_CHATS, REMEMBERED_FROM, note_in
    from agent_runtime.upstream_doors import session_store, transcript_rows
    from persistence.conversation.messages import TranscriptRead, TranscriptView
    from session_rules.turns import is_compaction_summary_message

    shown: dict[str, Any] = {}
    if session_db is None or not session_id:
        return shown
    # MUTATION: read the id given and test_a_shortened_chat_shows_its_newest_situation says day.
    tip = session_store(session_db).lineage.resolve_resume_target(session_id)
    newest, offset = True, 0
    while True:
        rows = transcript_rows(session_db, tip, TranscriptRead(
            view=TranscriptView.DISPLAY, include_lineage=True, limit=_PAGE, offset=offset, latest=True, tool_preview_chars=1))
        for row in reversed(rows):
            if (note := note_in(row, skill_text=skill_text)) is None:
                newest = newest and (row.get("role") != "user" or is_compaction_summary_message(row))
                continue
            stood = {"sent_at": row.get("timestamp"), "text": note["text"].split("\n")}
            if shown:
                if note["whole"]:
                    return {**shown, "unchanged_since": stood}
                continue
            shown = {**stood, "newest_message": newest, "could_not_be_read": note["unread"]}
            if REMEMBERED_FROM in (marks := row.get("display_metadata") or {}):
                if (sources := marks[REMEMBERED_FROM]) is None:
                    shown["could_not_be_read"] = [*note["unread"], PAST_CHATS]
                else:
                    shown[REMEMBERED_FROM] = sources
            if note["whole"]:
                return shown
        if len(rows) < _PAGE:
            return shown
        offset += _PAGE


def _offered_roster() -> list:
    from agent_runtime.agents import PersonaInstanceStore, offered, persona_profiles

    return offered(PersonaInstanceStore().list_all(), persona_profiles())


def prompt_observability_for_instance(instance_id: str, *, reader, session_id: str | None = None) -> dict | None:
    """The section, built for ONE live instance in one of its chats: *session_id*, else the newest one *reader* may
    read. ``None`` when no offered instance has that id, and for a chat that is not this agent's or not *reader*'s
    (an honest ``not_found``, never an empty section). Whoever is not the operator gets that chat's row alone: the
    operator's section also counts the catalogs of the install."""

    token = str(instance_id or "").strip()
    if not token:
        return None
    roster = _offered_roster()
    # MUTATION: drop this miss and test_the_read_verb_builds_a_placed_agent_and_misses_honestly
    # reddens (an unknown id answers ``found: true`` with an empty section).
    if not any(str(getattr(instance, "id", "") or "") == token for instance in roster):
        return None
    from agent_runtime.chats import ChatNotFound, chat_agent
    from agent_runtime.chat_history import newest_chat

    try:
        chat = session_id or newest_chat(reader, token)
        # MUTATION: skip either check and test_artifact_authority's device reads another account's or another agent's chat.
        if (chat or not reader.unbounded) and not (reader.admits(chat) and chat_agent(chat) == token):
            return None
        roster = [replace(item, default_chat_session_id=chat) for item in roster if item.id == token]
        # A device or another computer gets the skills as its lists show them, by name; here they are read whole.
        section = _section(roster=roster, session_id=chat, skill_text=reader.operator)
        for context in section["chat_contexts"]:
            if sources := context["situational_hud"].get("remembered_from"):
                context["situational_hud"]["remembered_from"] = _named_for(reader, sources)
    except ChatNotFound:
        return None
    if not reader.unbounded:
        section = {"chat_contexts": section["chat_contexts"]}
    return {"found": True, "instance_id": token, **section}


def _named_for(reader, sources: list[dict[str, str]]) -> list[dict[str, str]]:
    """*sources* as *reader* may see them: a chat they may not open, or that is gone, is its day alone."""
    from agent_runtime.chat_history import existing_chat

    def opens(session_id: str) -> bool:
        try:
            return existing_chat(session_id, client_scope=reader.scope)["ok"]
        except Exception:  # its record does not read
            return False

    # MUTATION: name them all and test_the_panel_names_only_chats_its_reader_may_open shows the other account's.
    return [source if opens(source["session_id"]) else {"day": source["day"]} for source in sources]


def own_chats_skills_catalog(content_hash: str, *, reader, readable) -> list[dict[str, Any]] | None:
    """The skill list of that hash, when an agent *reader* has a chat of its own with shows it now; ``readable``
    says which agents it may read. A digest alone opens no private catalog."""
    from agent_runtime.chat_history import chats_with

    roster = _offered_roster()
    own = chats_with(reader)
    # MUTATION: build every agent here and test_artifact_authority's device reads another account's skill list.
    mine = [item for item in roster if item.id in own and reader.admits(own[item.id]) and readable(item)]
    catalogs: dict[str, Any] = {}
    if mine:
        _section(roster=mine, catalog_sink=catalogs)
    return catalogs.get(content_hash)


def materialize_prompt_skills_catalogs(*, prompt_skills_catalogs: dict) -> None:
    """Fill *prompt_skills_catalogs* with every live agent's skills-catalog bodies, by hash.

    ``skills_catalog_by_hash``'s last-chance ``materialize``: a hash an agent's read advertised before
    its first persisted chat row. Explicit and on demand: ordinary reads stay write-free."""

    # MUTATION: drop ``catalog_sink`` and test_the_catalog_fallback_builds_the_hash_an_agents_read_advertised
    # reddens (the advertised hash resolves to nothing).
    _section(roster=_offered_roster(), catalog_sink=prompt_skills_catalogs)


def prompt_observability_section(
    *,
    personas: Iterable[Any],
    persona_instances: Iterable[Any],
    session_db: Any | None = None,
    catalog_sink: dict[str, list[dict[str, Any]]] | None = None,
    skill_resolver: _SkillObservabilityResolver | None = None,
    skill_text: bool = False,
) -> dict[str, Any]:
    """The section over *persona_instances*, a row each. *session_db*: the store that holds their chats."""

    return SectionBuild(
        personas=personas,
        persona_instances=persona_instances,
        session_db=session_db,
        catalog_sink=catalog_sink,
        skill_resolver=skill_resolver,
        skill_text=skill_text,
    ).build()


@dataclass
class SectionBuild:
    """One build of the section: rows -> hoist."""

    personas: Iterable[Any]
    persona_instances: Iterable[Any]
    session_db: Any | None = None
    catalog_sink: dict[str, list[dict[str, Any]]] | None = None
    skill_resolver: _SkillObservabilityResolver | None = None
    #: Whether a sent note is shown with the text of its skills.
    skill_text: bool = False

    def build(self) -> dict[str, Any]:
        contexts = self.built_contexts()
        return self.section(contexts, self.hoist(contexts))

    def built_contexts(self) -> list[dict[str, Any]]:
        from agent_runtime.vocabulary import apply_instance_model_overrides

        contexts: list[dict[str, Any]] = []
        # One build-scoped resolver owns filesystem skill discovery + package hashes
        # for every projected persona.  The active profile context is part of its
        # cache key, so profile-specific roots never bleed into another persona,
        # while the normal shared-install case pays one registry walk for the whole
        # snapshot instead of one recursive walk per skill, per persona.
        skill_resolver = self.skill_resolver or _SkillObservabilityResolver()
        by_persona = {
            safe_assignment_token(getattr(persona, "id", None)): persona
            for persona in self.personas
            if safe_assignment_token(getattr(persona, "id", None))
        }
        for instance in self.persona_instances:
            persona_id = safe_assignment_token(getattr(instance, "persona_id", None))
            persona = by_persona.get(persona_id)
            if persona is None:
                continue
            effective_persona = apply_instance_model_overrides(persona, instance)
            contexts.append(
                mission_chat_prompt_observability(
                    persona=effective_persona,
                    persona_instance_id=_persona_instance_id(instance),
                    session_id=getattr(instance, "default_chat_session_id", None),
                    goal_id=getattr(instance, "goal_id", None),
                    session_db=self.session_db,
                    situational_hud=_sent_situation(
                        self.session_db, getattr(instance, "default_chat_session_id", None),
                        skill_text=self.skill_text),
                    workspace=workspace_files(instance),
                    instance_skill_overrides=(
                        list(getattr(instance, "skill_overrides", None) or [])
                        if getattr(instance, "skill_overrides", None) is not None
                        else None
                    ),
                    skill_resolver=skill_resolver,
                )
            )
        return contexts

    def hoist(self, chat_contexts: list[dict[str, Any]]) -> set[str]:
        """Each row's skill lists by hash alone; ``catalog_sink`` takes their bodies. An ordinary read writes nothing."""
        skills_catalogs: dict[str, Any] = {}
        _hoist_skills_catalogs(chat_contexts, skills_catalogs)
        if self.catalog_sink is not None:
            for ref, rows in skills_catalogs.items():
                if isinstance(rows, list):
                    self.catalog_sink.setdefault(ref, to_jsonable(rows))
        return set(skills_catalogs)

    @staticmethod
    def section(
        chat_contexts: list[dict[str, Any]],
        frame_catalog_hashes: set[str],
    ) -> dict[str, Any]:
        # Rows keep their ``*_ref`` content hashes; the bodies are fetched once by hash and kept by the launcher.
        return {
            "schema_version": 1,
            "surface_prompt_default": "",
            "chat_contexts": chat_contexts,
            "skills_catalogs_ref": {
                "evicted": True,
                "count": len(frame_catalog_hashes),
                "hashes": sorted(frame_catalog_hashes),
                "fetch": "harness skills catalog --hash <hash> --json",
            },
        }
