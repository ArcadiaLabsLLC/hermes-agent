"""The ``prompt_observability`` section for one agent, built on demand (owner ruling 2026-11-22).

The section left the agent-list frame: ``runtime.prompt_observability.agent`` builds it for ONE live
instance when an inspection panel opens, and ``runtime.skills.catalog`` / ``harness skills catalog``
fill the skills-catalog fallback by hash. Per-call reads, read-only, never the frame.
"""

from __future__ import annotations

from contextlib import contextmanager

from .snapshot_frame import snapshot_prompt_observability

__layer__ = "lanes"

__all__ = ["materialize_prompt_skills_catalogs", "prompt_observability_for_instance"]


@contextmanager
def _read_session_db():
    """The persona chat store, attached read-only for one read and released after it.

    Not ``snapshot.persona_session_db_scope``: ``snapshot`` imports this package, so importing it back
    would close a cycle. ``open_chat_session_db`` answers ``None`` by contract when the store is
    unavailable, so the release has an explicit ``None`` arm."""

    from agent_runtime.chats import SessionDbAccess, open_chat_session_db

    session_db = open_chat_session_db(access=SessionDbAccess.READ)
    try:
        yield session_db
    finally:
        if session_db is not None:
            try:
                session_db.close()
            except Exception:  # a read must not fail on release
                pass


def _section(*, roster, only_instance_id=None, catalog_sink=None) -> dict:
    """The section over *roster*: the runtime personas, the active realm and workspace names and the
    chat store, under one runtime resolution (owner ruling 2026-11-22)."""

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
    with runtime_resolution_scope(), _read_session_db() as session_db:
        return snapshot_prompt_observability(
            personas=agents,
            persona_instances=roster,
            session_db=session_db,
            realm=realm,
            workspace=workspace,
            active_workspace_id=active_workspace_id,
            catalog_sink=catalog_sink,
            only_instance_id=only_instance_id,
        )


def _offered_roster(event_log=None) -> list:
    from agent_runtime.agents import PersonaInstanceStore, offered
    from agent_runtime.store import CachedEventLog

    return offered(PersonaInstanceStore(event_log=event_log or CachedEventLog()).list_all())


def prompt_observability_for_instance(instance_id: str, *, event_log=None) -> dict | None:
    """The section, built for ONE live instance. ``None`` when no offered instance has that id (an
    honest ``not_found``, never an empty section)."""

    token = str(instance_id or "").strip()
    if not token:
        return None
    roster = _offered_roster(event_log)
    # MUTATION: drop this miss and test_the_read_verb_builds_a_placed_agent_and_misses_honestly
    # reddens (an unknown id answers ``found: true`` with an empty section).
    if not any(str(getattr(instance, "id", "") or "") == token for instance in roster):
        return None
    return {"found": True, "instance_id": token, **_section(roster=roster, only_instance_id=token)}


def materialize_prompt_skills_catalogs(*, prompt_skills_catalogs: dict) -> None:
    """Fill *prompt_skills_catalogs* with every live agent's skills-catalog bodies, by hash.

    ``skills_catalog_by_hash``'s last-chance ``materialize``: a hash an agent's read advertised before
    its first persisted chat row. Explicit and on demand: ordinary reads stay write-free."""

    # MUTATION: drop ``catalog_sink`` and test_the_catalog_fallback_builds_the_hash_an_agents_read_advertised
    # reddens (the advertised hash resolves to nothing).
    _section(roster=_offered_roster(), catalog_sink=prompt_skills_catalogs)
