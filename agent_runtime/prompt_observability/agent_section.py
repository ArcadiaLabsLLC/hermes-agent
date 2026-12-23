"""The ``prompt_observability`` section for one agent, built on demand (owner ruling 2026-11-22).

The section left the agent-list frame: ``runtime.prompt_observability.agent`` builds it for ONE live
instance when an inspection panel opens, and ``runtime.skills.catalog`` / ``harness skills catalog``
fill the skills-catalog fallback by hash. Per-call reads, read-only, never the frame.
:func:`prompt_observability_section` builds it over a roster (every instance, or one).
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Iterable

from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.vocabulary import to_jsonable
from .agent_files import workspace_files
from .context_budget import _persona_instance_id
from .hoist import (
    _evict_builder_timings,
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


@contextmanager
def _chat_reader(session_id):
    """The store that holds the chat, read-only; ``None`` for no chat."""
    from agent_runtime.chats import open_chat

    if not session_id:
        yield None
        return
    with open_chat(session_id) as (_chat, db):
        yield db


def _section(*, roster, only_instance_ids=None, session_id=None, catalog_sink=None) -> dict:
    """The section over *roster*: the runtime personas, the active realm and workspace names and the chat
    *session_id*'s store, under one runtime resolution (owner ruling 2026-11-22)."""

    from agent_runtime.agents import AgentStore, is_runtime_persona
    from agent_runtime.install_roots import runtime_resolution_scope
    from agent_runtime.store import RealmStore, WorkspaceStore

    agents = [agent for agent in AgentStore().list_all() if is_runtime_persona(agent)]
    workspace_store, realm_store = WorkspaceStore(), RealmStore()
    active_workspace_id, active_realm_id = workspace_store.active_id(), realm_store.active_id()
    workspace = next((getattr(w, "name", None) for w in workspace_store.list_all(include_archived=True)
                      if getattr(w, "id", None) == active_workspace_id), None)
    realm = next((getattr(r, "name", None) for r in realm_store.list_all(include_archived=True)
                  if getattr(r, "id", None) == active_realm_id), None)
    with runtime_resolution_scope(), _chat_reader(session_id) as session_db:
        return prompt_observability_section(
            personas=agents,
            persona_instances=roster,
            session_db=session_db,
            realm=realm,
            workspace=workspace,
            active_workspace_id=active_workspace_id,
            catalog_sink=catalog_sink,
            only_instance_ids=only_instance_ids,
        )


def _offered_roster(event_log=None) -> list:
    from agent_runtime.agents import PersonaInstanceStore, offered, persona_profiles
    from agent_runtime.store import CachedEventLog

    return offered(PersonaInstanceStore(event_log=event_log or CachedEventLog()).list_all(), persona_profiles())


def prompt_observability_for_instance(instance_id: str, *, reader, session_id: str | None = None,
                                      event_log=None) -> dict | None:
    """The section, built for ONE live instance in one of its chats: *session_id*, else the newest one *reader* may
    read. ``None`` when no offered instance has that id, and for a chat that is not this agent's or not *reader*'s
    (an honest ``not_found``, never an empty section). Whoever is not the operator gets that chat's row alone: the
    operator's section also counts the catalogs of the install."""

    token = str(instance_id or "").strip()
    if not token:
        return None
    roster = _offered_roster(event_log)
    # MUTATION: drop this miss and test_the_read_verb_builds_a_placed_agent_and_misses_honestly
    # reddens (an unknown id answers ``found: true`` with an empty section).
    if not any(str(getattr(instance, "id", "") or "") == token for instance in roster):
        return None
    from agent_runtime.chats import ChatNotFound, chat_agent, newest_chat

    try:
        chat = session_id or newest_chat(reader, token)
        # MUTATION: skip either check and test_artifact_authority's device reads another account's or another agent's chat.
        if (chat or not reader.unbounded) and not (reader.admits(chat) and chat_agent(chat) == token):
            return None
        roster = [replace(item, default_chat_session_id=chat) if item.id == token else item for item in roster]
        section = _section(roster=roster, only_instance_ids={token}, session_id=chat)
    except ChatNotFound:
        return None
    if not reader.unbounded:
        section = {"chat_contexts": section["chat_contexts"]}
    return {"found": True, "instance_id": token, **section}


def own_chats_skills_catalog(content_hash: str, *, reader, readable) -> list[dict[str, Any]] | None:
    """The skill list of that hash, when an agent *reader* has a chat of its own with shows it now; ``readable``
    says which agents it may read. A digest alone opens no private catalog."""
    from agent_runtime.chats import chats_with

    roster = _offered_roster()
    own = chats_with(reader)
    # MUTATION: build every agent here and test_artifact_authority's device reads another account's skill list.
    mine = {item.id for item in roster if item.id in own and reader.admits(own[item.id]) and readable(item)}
    catalogs: dict[str, Any] = {}
    if mine:
        _section(roster=roster, only_instance_ids=mine, catalog_sink=catalogs)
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
    realm: str | None = None,
    workspace: str | None = None,
    active_workspace_id: str | None = None,
    catalog_sink: dict[str, list[dict[str, Any]]] | None = None,
    skill_resolver: _SkillObservabilityResolver | None = None,
    only_instance_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """The section over *persona_instances*: every instance's rows, or ``only_instance_ids``'s."""

    return SectionBuild(
        personas=personas,
        persona_instances=persona_instances,
        session_db=session_db,
        realm=realm,
        workspace=workspace,
        active_workspace_id=active_workspace_id,
        catalog_sink=catalog_sink,
        skill_resolver=skill_resolver,
        only_instance_ids=only_instance_ids,
    ).build()


@dataclass
class SectionBuild:
    """One build of the section: roster -> HUD -> rows -> hoist."""

    personas: Iterable[Any]
    persona_instances: Iterable[Any]
    session_db: Any | None = None
    realm: str | None = None
    workspace: str | None = None
    active_workspace_id: str | None = None
    catalog_sink: dict[str, list[dict[str, Any]]] | None = None
    skill_resolver: _SkillObservabilityResolver | None = None
    #: Build only these instances' rows. The whole roster is still read, because every lane's situational HUD
    #: scopes its On-level list and resolves identity against it. ``None`` builds every instance.
    only_instance_ids: Iterable[str] | None = None
    roster: list[Any] = field(init=False)
    #: The instances whose rows this build produces: the roster, or the one asked for.
    targets: list[Any] = field(init=False)
    installs: Any = field(init=False)

    def build(self) -> dict[str, Any]:
        self.roster_and_installs()
        contexts = self.built_contexts()
        return self.section(contexts, self.hoist(contexts))

    def roster_and_installs(self) -> None:
        # Deferred import: runtime_hud pulls a sizeable dependency graph, and this
        # module is imported very early. A function-local import keeps module load
        # order robust while still resolving through the single HUD authority.
        from agent_runtime.console import installs_block

        # S47: the ``tasks`` parameter and the ``tasks_by_id`` index built from it
        # are gone. Its only production caller seeded ``tasks = []``, so every lane
        # resolved ``task=None, goal_task=None`` — a constant dressed as a lookup.
        # S47 recorded that ``resolve_situational_hud`` KEPT ``task``/``goal_task``
        # because the live mission-chat wrapper resolved them from the store per
        # turn. That stopped being true at ``3c3615beb``, which removed both
        # parameters with the retired task HUD — there is no longer anything to
        # pass. Corrected at S66 rather than left asserting a signature this tree
        # does not have.
        # Materialize once: the roster is reused for every lane's situational HUD
        # (thread count + on-level list) and the input may be a one-shot iterable.
        self.roster = list(self.persona_instances)
        # MUTATION: keep ``self.roster`` here and test_one_agent_builds_only_that_agents_row
        # reddens (the other instance's row is built too).
        self.targets = self.roster if self.only_instance_ids is None else [
            item for item in self.roster if str(_persona_instance_id(item) or "") in self.only_instance_ids]
        self.installs = installs_block()

    def situational_for(self, instance: Any) -> dict[str, Any]:
        from agent_runtime.agents import workspace_scope
        from agent_runtime.console import resolve_situational_hud

        try:
            # Scope the ADDRESSABLE roster to this lane's own workspace so the
            # recorded snapshot advertises the exact same "On level" set the
            # live mission-chat turn feeds — a placement in another workspace
            # must not appear here, runtime-global canonical plumbing rows are
            # excluded (instance = in-level placement), and a surviving
            # canonical row shadowed by an in-scope placement is dropped too
            # (parity envelope). Identity (steering) resolves against the full,
            # unscoped roster, matching the HUD wrapper.
            scope_workspace_id = workspace_scope.effective_workspace_id(
                instance, active_workspace_id=self.active_workspace_id
            )
            scoped_roster = workspace_scope.addressable_roster(
                self.roster,
                scope_workspace_id=scope_workspace_id,
                self_id=getattr(instance, "id", None),
            )
            return resolve_situational_hud(
                instance,
                realm=self.realm,
                workspace=self.workspace,
                roster=scoped_roster,
                identity_roster=self.roster,
                # Resolved ONCE per snapshot, outside the per-lane method, for
                # the reason ``roster`` is materialised once above: the block is
                # identical for every lane on this install and re-reading two
                # files per persona would be a cost proportional to a fact that
                # does not vary.
                installs=self.installs,
            )
        except Exception:
            # Same guarantee as the preview: a situational-HUD failure degrades
            # to {} rather than breaking the snapshot.
            return {}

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
        for instance in self.targets:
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
                    task_id=None,
                    goal_id=getattr(instance, "goal_id", None),
                    surface_prompt="",
                    limiting_wrapper_active=False,
                    session_db=self.session_db,
                    situational_hud=self.situational_for(instance),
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
        _evict_builder_timings(chat_contexts)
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
