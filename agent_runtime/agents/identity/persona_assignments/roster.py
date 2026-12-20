"""The agent roster as Eternia reads it: every instance the roster offers, as its wire row.

The calls build their rows here (``rpc_methods/agent_reads.py``):
``runtime.persona.instance.list`` answers lean rows (``persona_instance_list_row``) for one
workspace, or the :data:`UNSCOPED_RECENT_INSTANCES` most recently updated when unscoped
(owner 2026-12-03); ``runtime.persona.instance.detail`` carries one agent's full row
(:func:`read_persona_instance`). One roster, one row builder per shape
(RT-PKG-LIST-CALLS-RETURN-IDS-AND-A-SHORT-SUMMARY-SCOPED-TO-WHAT-A-SCREEN-SHOWS).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from agent_runtime.agents.identity.roster import ensure_persisted_personas, persona_profiles
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, looks_like_persona_instance_id
from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id, instances_by_identity, resolve_persona_instance_ids
from agent_runtime.agents.identity.persona_assignments.summary import PersonaRoster, instances_in_turn, persona_instance_list_row, persona_instance_summary
from agent_runtime.agents.identity.persona_lifecycle import is_runtime_persona
from agent_runtime.agents.identity.roster_reach import offered
from agent_runtime.vocabulary import to_jsonable
from agent_runtime.store import WorkspaceStore
from agent_runtime.agents.identity.agent_store import AgentStore

__layer__ = "stores"

__all__ = [
    "UNSCOPED_RECENT_INSTANCES",
    "offered_persona_instances",
    "persona_instance_rows",
    "read_persona_instance",
    "read_persona_instance_list",
    "read_persona_instance_steering",
    "runtime_personas_by_id",
]

#: How many instances an unscoped ``runtime.persona.instance.list`` answers (owner 2026-12-03:
#: "i'd add the recent 5 ids because it's like a random pull i don't know what im doing request").
UNSCOPED_RECENT_INSTANCES = 5


def offered_persona_instances(store: Any | None = None) -> list[PersonaInstance]:
    """Every stored instance the roster offers (``roster_reach.offered``: its persona and profile still exist)."""

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    return offered((store or PersonaInstanceStore()).list_all(), persona_profiles())


def runtime_personas_by_id(agents: Iterable[AgentPersona] | None = None) -> dict[str, AgentPersona]:
    """The runtime personas (``persona_lifecycle.is_runtime_persona``) keyed by id; *agents* defaults to the store."""

    if agents is None:
        agents = [agent for agent in AgentStore().list_all() if is_runtime_persona(agent)]
    return {str(getattr(agent, "id", "") or ""): agent for agent in agents}


def persona_instance_rows(
    instances: Iterable[PersonaInstance],
    personas_by_id: Mapping[str, AgentPersona],
    *,
    roster: PersonaRoster = ensure_persisted_personas,
) -> list[dict[str, Any]]:
    """One ``persona_instance_summary`` row per instance, in the instances' order."""

    return [
        persona_instance_summary(
            instance,
            personas_by_id.get(str(getattr(instance, "persona_id", "") or "")),
            roster=roster,
        )
        for instance in instances
    ]


def _persona_for(instance: PersonaInstance, personas_by_id: Mapping[str, AgentPersona]) -> AgentPersona | None:
    return personas_by_id.get(str(getattr(instance, "persona_id", "") or ""))


def read_persona_instance_list(*, workspace_id: str | None = None, realm_id: str | None = None,
                               client_scope: str | None = None, admits: Any = None) -> list[dict[str, Any]]:
    """The agent list one screen shows: lean rows (``persona_instance_list_row``), never the full row.

    One row per agent, named by its canonical id (``identity_lookup.instances_by_identity``), as the
    profile list's placements name it. With *workspace_id*: the offered agents placed in that
    workspace, in roster order. With *realm_id*: the offered agents placed in any workspace whose
    realm it is (archived ones too), in roster order (row RT-PKG-ETERNIA-LISTS-A-REALMS-AGENTS-WITH-ONE-CALL).
    Neither: the :data:`UNSCOPED_RECENT_INSTANCES` most recently updated, newest first, never every
    instance. Only the answered instances' rows are built. With *client_scope* (the account a paired
    device acts as), a row's ``loaded_chat_session_id`` is null unless that account may read the chat
    (``chats.readable_chat_ids``). With *admits* (``workspaces.Readable.admits``), only the agents placed in a
    workspace it admits are listed, before the unscoped cut."""

    # MUTATION: list ``(instance.id, instance)`` per stored record here and
    # test_a_rekeyed_agent_is_named_by_its_canonical_id_in_every_call reddens (it lists twice, once by its alias).
    agents = instances_by_identity(offered_persona_instances())
    if admits is not None:
        # MUTATION: drop this filter and test_read_accounts' stranger lists another account's agents.
        agents = [(agent_id, instance) for agent_id, instance in agents if admits(instance.workspace_id)]
    if realm_id is not None:
        realm_workspaces = {item.id for item in WorkspaceStore().list_all(include_archived=True)
                            if item.realm_id == realm_id}
        # MUTATION: keep every placed agent here and test_a_realms_instance_list_is_its_workspaces_agents reddens.
        agents = [(agent_id, instance) for agent_id, instance in agents if instance.workspace_id in realm_workspaces]
    elif workspace_id is not None:
        # MUTATION: drop this filter and test_one_workspaces_instance_list_is_its_own_agents reddens.
        agents = [(agent_id, instance) for agent_id, instance in agents if instance.workspace_id == workspace_id]
    else:
        # MUTATION: keep every instance here and test_an_unscoped_instance_list_is_the_five_newest reddens.
        agents = sorted(
            agents, key=lambda agent: (to_jsonable(agent[1].updated_at) or "", agent[0]), reverse=True,
        )[:UNSCOPED_RECENT_INSTANCES]
    from agent_runtime.chats import readable_chat_ids

    personas_by_id = runtime_personas_by_id()
    in_turn = instances_in_turn() if agents else frozenset()
    readable = readable_chat_ids((instance.default_chat_session_id for _, instance in agents),
                                 client_scope=client_scope)
    rows = []
    for agent_id, instance in agents:
        row = persona_instance_list_row(instance, _persona_for(instance, personas_by_id),
                                        roster=ensure_persisted_personas, instance_id=agent_id, in_turn=in_turn)
        # MUTATION: keep every pointer here and test_the_agent_list_says_role_profile_and_loaded_chat reddens.
        if row["loaded_chat_session_id"] not in readable:
            row["loaded_chat_session_id"] = None
        # MUTATION: drop ``working`` and test_the_list_says_which_agent_is_mid_turn reddens.
        rows.append(row)
    return rows


def read_persona_instance(instance_id: str) -> dict[str, Any] | None:
    """One offered agent's full row (``persona_instance_summary``), named by its
    canonical id; *instance_id* may be that id or an alias of it. ``None`` when none."""

    found = instance_for_id(instance_id, offered_persona_instances())
    if found is None:
        return None
    agent_id, instance = found
    return persona_instance_summary(instance, _persona_for(instance, runtime_personas_by_id()),
                                    roster=ensure_persisted_personas, instance_id=agent_id)


def read_persona_instance_steering(workspace_id: str, *, check: Any = None) -> dict[str, Any]:
    """Who steers whom among one workspace's agents, as Hermes holds it: one row per agent (canonical id, the
    workspace's agents in roster order) ``{persona_instance_id, parents: [{persona_instance_id,
    flow_graph_id}], steers: [persona_instance_id]}``.

    ``parents`` is the agent's ``steered_by`` in fan-in order (first drawn first), each by its canonical id,
    non-instance tokens dropped. ``flow_graph_id`` is the saved chart that
    draws the edge (the parent's own: a chart asserts only its owner's edges), null when no chart does.
    ``steers`` is the inverse over this workspace's agents.

    With *check* (``workspaces.AccessCheck``, the asking reader's), a parent the reader may not read is left
    out and a chart it may not read is null, as ``runtime.flow.get`` answers them; a parent whose membership
    could not be checked makes the answer incomplete (``membership_unavailable``)."""

    from agent_runtime.board import flow_chart_edge_origins

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    try:
        scan = PersonaInstanceStore().scan_all()
        offered_instances = offered(scan.instances, persona_profiles())
    except Exception:  # Never certify an unavailable inventory as an empty workspace.
        return {"steering": [], "complete": False, "reason": "instance_scan_unavailable"}
    # MUTATION: drop the workspace filter and test_steering_answers_only_the_asked_workspace reddens.
    agents = [(agent_id, instance) for agent_id, instance in instances_by_identity(offered_instances)
              if instance.workspace_id == workspace_id]
    refs = sorted({ref for _, instance in agents for ref in instance.steered_by if looks_like_persona_instance_id(ref)})
    canonical = resolve_persona_instance_ids(refs, instances=offered_instances) if refs else {}
    origins = flow_chart_edge_origins()
    fence = _SteeringFence(check, offered_instances)
    rows: list[dict[str, Any]] = []
    steers: dict[str, list[str]] = {}
    for agent_id, instance in agents:
        parents = []
        for ref in instance.steered_by:
            if not looks_like_persona_instance_id(ref):
                continue
            parent = canonical.get(ref, ref)
            # MUTATION: keep every parent here and test_read_accounts' steering names another account's agent.
            if not fence.parent(parent):
                continue
            graph_id = fence.chart(origins.get((parent, agent_id)) or origins.get((ref, instance.id)))
            parents.append({"persona_instance_id": parent, "flow_graph_id": graph_id})
            steers.setdefault(parent, []).append(agent_id)
        rows.append({"persona_instance_id": agent_id, "parents": parents})
    for row in rows:
        row["steers"] = steers.get(row["persona_instance_id"], [])
    if scan.unreadable:
        return {"steering": rows, "complete": False, "reason": "instance_scan_partial"}
    if fence.unknown:
        return {"steering": rows, "complete": False, "reason": "membership_unavailable"}
    return {"steering": rows, "complete": True}


class _SteeringFence:
    """Which parents and charts one reader's steering answer may name (no check: every one)."""

    def __init__(self, check: Any, instances: Any):
        self.check, self.unknown = check, False
        self._open = check is None or check.reader.unbounded
        self._seats = {} if self._open else dict(instances_by_identity(instances))

    def parent(self, agent_id: str) -> bool:
        if self._open:
            return True
        from agent_runtime.workspaces import Access

        answer = self.check.instance(self._seats.get(agent_id))
        self.unknown |= answer is Access.UNKNOWN
        return answer is Access.ALLOWED

    def chart(self, graph_id: str | None) -> str | None:
        if self._open or graph_id is None:
            return graph_id
        from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
        from agent_runtime.board import flow_chart_access
        from agent_runtime.workspaces import Access

        answer = flow_chart_access(graph_id, self.check.reader, store=PersonaInstanceStore())
        self.unknown |= answer is Access.UNKNOWN
        return graph_id if answer is Access.ALLOWED else None
