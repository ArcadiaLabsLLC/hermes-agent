"""The ``prompt_observability`` section for one agent, built on demand (owner ruling 2026-11-22).

The section left the agent-list frame: ``runtime.prompt_observability.agent`` builds it for ONE live
instance when an inspection panel opens, and ``runtime.skills.catalog`` / ``harness skills catalog``
fill the skills-catalog fallback by hash. Per-call reads, read-only, never the frame.
:func:`prompt_observability_section` builds it over a roster (every instance, or one).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.vocabulary import to_jsonable
from .context_budget import _persona_instance_id, _profile_persona_from_instance
from .context_store import (
    _context_row_key,
    _filter_live_chat_contexts,
    _merge_latest_contexts,
    load_live_prompt_observability_contexts,
)
from .hoist import (
    _evict_builder_timings,
    _evict_final_model_input,
    _evict_prompt_layer_content,
    _hoist_skills_catalogs,
)
from .mission_chat import mission_chat_prompt_observability
from .skills_resolver import _SkillObservabilityResolver

__layer__ = "lanes"

__all__ = [
    "SectionBuild",
    "materialize_prompt_skills_catalogs",
    "prompt_observability_for_instance",
    "prompt_observability_section",
]


def _section(*, roster, only_instance_id=None, catalog_sink=None) -> dict:
    """The section over *roster*: the runtime personas, the active realm and workspace names and the
    chat store, under one runtime resolution (owner ruling 2026-11-22)."""

    from agent_runtime.agents import AgentStore, is_runtime_persona
    from agent_runtime.chats import chat_session_db_read_scope
    from agent_runtime.install_roots import runtime_resolution_scope
    from agent_runtime.store import RealmStore, WorkspaceStore

    agents = [agent for agent in AgentStore().list_all() if is_runtime_persona(agent)]
    workspace_store, realm_store = WorkspaceStore(), RealmStore()
    active_workspace_id, active_realm_id = workspace_store.active_id(), realm_store.active_id()
    workspace = next((getattr(w, "name", None) for w in workspace_store.list_all(include_archived=True)
                      if getattr(w, "id", None) == active_workspace_id), None)
    realm = next((getattr(r, "name", None) for r in realm_store.list_all(include_archived=True)
                  if getattr(r, "id", None) == active_realm_id), None)
    with runtime_resolution_scope(), chat_session_db_read_scope() as session_db:
        return prompt_observability_section(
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


def prompt_observability_for_instance(instance_id: str, *, reader, event_log=None) -> dict | None:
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
    if not reader.unbounded:
        # The operator section merges global catalogs, profile settings and eviction
        # counts. A device gets only the selected chat's persisted projection.
        from .context_store import load_chat_latest_context_row

        instance = next(item for item in roster if item.id == token)
        session = instance.default_chat_session_id
        if not reader.admits(session):
            return None
        row = load_chat_latest_context_row(token, session)
        if not row or row.get("session_id") != session:
            return None
        return {"found": True, "instance_id": token, "chat_contexts": [row]}
    return {"found": True, "instance_id": token, **_section(roster=roster, only_instance_id=token)}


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
    only_instance_id: str | None = None,
) -> dict[str, Any]:
    """The section over *persona_instances*: every instance's rows, or ``only_instance_id``'s."""

    return SectionBuild(
        personas=personas,
        persona_instances=persona_instances,
        session_db=session_db,
        realm=realm,
        workspace=workspace,
        active_workspace_id=active_workspace_id,
        catalog_sink=catalog_sink,
        skill_resolver=skill_resolver,
        only_instance_id=only_instance_id,
    ).build()


@dataclass
class SectionBuild:
    """One build of the section: roster -> HUD -> live rows -> hoist."""

    personas: Iterable[Any]
    persona_instances: Iterable[Any]
    session_db: Any | None = None
    realm: str | None = None
    workspace: str | None = None
    active_workspace_id: str | None = None
    catalog_sink: dict[str, list[dict[str, Any]]] | None = None
    skill_resolver: _SkillObservabilityResolver | None = None
    #: Build the section for this ONE instance (``runtime.prompt_observability.agent``,
    #: owner ruling 2026-11-22: the section is built for one agent, on open). The
    #: whole roster is still read, because every lane's situational HUD scopes its
    #: On-level list and resolves identity against it; only the built, merged and
    #: hoisted rows are narrowed. ``None`` builds every instance.
    only_instance_id: str | None = None
    roster: list[Any] = field(init=False)
    #: The instances whose rows this build produces: the roster, or the one asked for.
    targets: list[Any] = field(init=False)
    installs: Any = field(init=False)
    #: Instance id -> its ``per_profile`` head (chat-head plan §2.4), open for the build.
    head_reads: dict[str, Any] = field(init=False, default_factory=dict)

    def build(self) -> dict[str, Any]:
        from agent_runtime.chats import chat_heads

        self.roster_and_installs()
        # A ``per_profile`` instance's lineage is in its own head, opened once per
        # head, read-only; every other instance reads ``session_db`` as before.
        with chat_heads.per_profile_read_heads(self.targets, process_db=self.session_db) as heads:
            self.head_reads = heads
            contexts = self.built_contexts()
            chat_contexts, chat_contexts_evicted, ctx_read = self.live_rows(contexts)
        frame_catalog_hashes = self.hoist(chat_contexts)
        return self.section(chat_contexts, chat_contexts_evicted, ctx_read, frame_catalog_hashes)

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
        wanted = safe_assignment_token(self.only_instance_id) if self.only_instance_id is not None else None
        # MUTATION: keep ``self.roster`` here and test_one_agent_builds_only_that_agents_row
        # reddens (the other instance's row is built too).
        self.targets = (
            self.roster
            if self.only_instance_id is None
            else [inst for inst in self.roster if wanted and safe_assignment_token(_persona_instance_id(inst)) == wanted]
        )
        self.installs = installs_block()

    def session_db_for(self, instance_id: Any) -> Any | None:
        """The store one instance's lineage is read from: its own head, else ``session_db``.

        A ``per_profile`` head that is gone or holds no store answers ``None`` —
        no history — never the process handle, which holds none of its chats.
        """

        read = self.head_reads.get(safe_assignment_token(instance_id) or "")
        return self.session_db if read is None else read.db

    def situational_for(self, instance: Any) -> dict[str, Any]:
        from agent_runtime.workspaces import workspace_scope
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
            persona = by_persona.get(persona_id) or _profile_persona_from_instance(instance)
            if persona is None:
                continue
            effective_persona = apply_instance_model_overrides(persona, instance)
            task_id = getattr(instance, "current_task_id", None)
            contexts.append(
                mission_chat_prompt_observability(
                    persona=effective_persona,
                    persona_instance_id=_persona_instance_id(instance),
                    session_id=getattr(instance, "default_chat_session_id", None),
                    task_id=task_id,
                    goal_id=getattr(instance, "goal_id", None),
                    surface_prompt="",
                    limiting_wrapper_active=False,
                    session_db=self.session_db_for(_persona_instance_id(instance)),
                    situational_hud=self.situational_for(instance),
                    instance_skill_overrides=(
                        list(getattr(instance, "skill_overrides", None) or [])
                        if getattr(instance, "skill_overrides", None) is not None
                        else None
                    ),
                    skill_resolver=skill_resolver,
                )
            )
        return contexts

    def live_rows(self, contexts: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
        # The live set is the build's targets: one agent's read must not load
        # every other lane's persisted row. MUTATION: ``roster = self.roster`` and
        # test_one_agents_read_loads_no_other_lanes_persisted_row reddens.
        roster = self.targets
        # S8: the frame keeps only LIVE persona instances' current-session context
        # rows; historical/stale rows (departed instances, closed sessions) leave the
        # frame (operator ruling 2026-07-17: "old residue and runs need to be
        # purged"). The persisted files stay on disk (archive-never-delete); the
        # Context peek only selects a live roster agent, so a dropped row is never
        # requested. ``built_keys`` are the freshly-built roster contexts = the live
        # rows; live instance/session ids catch a live agent whose row came only from
        # disk.
        built_keys = {_context_row_key(item) for item in contexts}
        live_instance_ids = {
            token
            for token in (safe_assignment_token(_persona_instance_id(inst)) for inst in roster)
            if token
        }
        live_session_ids = {
            session
            for session in (
                safe_assignment_text(getattr(inst, "default_chat_session_id", None), limit=200) for inst in roster
            )
            if session
        }
        # C2: roster-keyed read — the latest-pointer index resolves the live lanes
        # and the build reads exactly those rows (typed glob fallback on index
        # miss/corruption; the read never writes).
        disk_rows, ctx_read = load_live_prompt_observability_contexts(
            built_keys=built_keys,
            live_instance_ids=live_instance_ids,
            live_session_ids=live_session_ids,
        )
        chat_contexts = _merge_latest_contexts(
            contexts, session_db=self.session_db, disk_rows=disk_rows,
            session_db_for=lambda item: self.session_db_for(item.get("persona_instance_id")),
        )
        chat_contexts, chat_contexts_evicted = _filter_live_chat_contexts(
            chat_contexts,
            built_keys=built_keys,
            live_instance_ids=live_instance_ids,
            live_session_ids=live_session_ids,
        )
        # Index-mode reads never load the stale lanes at all — fold them into the
        # same eviction count the post-merge filter feeds (one accounting, both
        # read modes).
        chat_contexts_evicted += int(ctx_read.get("stale_lanes") or 0)
        return chat_contexts, chat_contexts_evicted, ctx_read

    def hoist(self, chat_contexts: list[dict[str, Any]]) -> set[str]:
        # S3: hoist the duplicated skills catalogs to one content-addressed table and
        # evict the heavy per-turn debug payload. This is the only shape (S7-B
        # RULING-0: no inline legacy fallback).
        skills_catalogs: dict[str, Any] = {}
        _hoist_skills_catalogs(chat_contexts, skills_catalogs)
        # The steady-state frame still carries hashes only.  The explicit
        # ``skills catalog --hash`` detail fetch may provide a sink to capture the
        # exact bodies from this same projection and materialize its immutable
        # cache on demand.  A normal snapshot passes no sink and remains write-free.
        if self.catalog_sink is not None:
            for ref, rows in skills_catalogs.items():
                if isinstance(rows, list):
                    self.catalog_sink.setdefault(ref, to_jsonable(rows))
        _evict_final_model_input(chat_contexts)
        # chat-turn-prep Stage 6: the builder's own sub-spans are the turn handler's
        # and nobody else's — least of all a byte-pinned wire projection.
        _evict_builder_timings(chat_contexts)
        # w13/h4: the same move, one field over, to what became the largest slice —
        # the prompt-layer BODIES. The descriptor table stays whole (the row's own
        # re-measurement ruled that cut not worth its churn).
        _evict_prompt_layer_content(chat_contexts)
        # C1: ref-shaped persisted rows reach the frame already carrying their
        # ``*_ref`` hashes (no inline lists for the hoist to fold) — the frame's
        # catalog accounting must include those refs too, or the pointer stub would
        # under-report the resolvable hashes.
        frame_catalog_hashes = set(skills_catalogs)
        for row in chat_contexts:
            if not isinstance(row, dict):
                continue
            for ref_key in ("available_skills_ref", "accessible_skills_ref"):
                token = safe_assignment_token(row.get(ref_key))
                if token:
                    frame_catalog_hashes.add(token)
        return frame_catalog_hashes

    @staticmethod
    def section(
        chat_contexts: list[dict[str, Any]],
        chat_contexts_evicted: int,
        ctx_read: dict[str, Any],
        frame_catalog_hashes: set[str],
    ) -> dict[str, Any]:
        # S8: the ``skills_catalogs`` table LEAVES the frame entirely (operator ruling
        # 2026-07-17: "skills catalog should just be pointers to the skills"). Rows
        # keep their ``*_ref`` content hashes; the catalog bodies are served on demand
        # by ``harness skills catalog --hash <h> --json`` and cached FOREVER launcher
        # side (a content hash is immutable). The frame carries only a typed pointer
        # stub (count + fetch verb) — never a silent absence.
        return {
            "schema_version": 1,
            "surface_prompt_default": "",
            "chat_contexts": chat_contexts,
            # S8: honest accounting for the historical/stale context rows evicted
            # from the frame — their persisted files remain on disk and are fetched
            # on demand (never a silent absence). C2 adds the retention accounting
            # (``archived_count``: rows MOVED to the archive dir, still fetchable)
            # and the typed read receipt (index hit vs glob fallback — a degraded
            # read is visible, never silent).
            "chat_contexts_ref": {
                "evicted": True,
                "count": chat_contexts_evicted,
                "live_count": len(chat_contexts),
                "archived_count": int(ctx_read.get("archived_count") or 0),
                "fetch": "harness prompt-context show --context-id <id> --json",
                "read": {
                    "source": ctx_read.get("source"),
                    "index_status": ctx_read.get("index_status"),
                    "files_read": int(ctx_read.get("files_read") or 0),
                    "index_misses": int(ctx_read.get("index_misses") or 0),
                },
            },
            # One fact, one owner, one COPY: the deduplicated skill lists are no
            # longer shipped in-frame. Rows carry ``available_skills_ref`` /
            # ``accessible_skills_ref``; the bodies are content-addressed and fetched
            # once by hash. This pointer accounts the eviction (hoist-folded catalogs
            # plus the refs already carried by C1 ref-shaped persisted rows).
            "skills_catalogs_ref": {
                "evicted": True,
                "count": len(frame_catalog_hashes),
                "hashes": sorted(frame_catalog_hashes),
                "fetch": "harness skills catalog --hash <hash> --json",
            },
        }
