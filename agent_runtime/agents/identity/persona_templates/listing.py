"""The agent templates as Eternia reads them: every runtime persona with its readiness
and the profile templates it can place.

The snapshot frame's ``agents`` / ``available_personas`` (``SnapshotFrameBuild.agents_readiness``
and ``persona_roster``) build their rows here, and so do the calls (``serve_rpc/reads.py``):
``runtime.persona.list`` answers each template's id, name and readiness
(:data:`PERSONA_LIST_FIELDS`, owner 2026-12-03: a list call is lean), and
``runtime.persona.get`` one template's full frame row, missing skills and MCP servers
included (:func:`read_persona_template`). Either list's rows are the frame's values for
that id (RT-PKG-LIST-CALLS-RETURN-IDS-AND-A-SHORT-SUMMARY-SCOPED-TO-WHAT-A-SCREEN-SHOWS).

Where each profile is placed rides the same call (RT-PKG-ETERNIA-READS-WHERE-EACH-AGENT-PROFILE-IS-
PLACED-WITH-ONE-CALL): each row's ``placements`` names every offered instance of that profile with
the workspace it is placed in, and ``unlisted_instances`` the offered instances whose profile neither
list names (:func:`profile_placements`). Ids only, derived at read from the instance records; an
instance is named by its canonical id (the identity lookup's), so a client needs no aliases. The
workspace is a placement record looked up here, never part of an agent's address (owner 2026-12-04).

Readiness follows the demand rule (``readiness_demand``, owner 2026-11-22): Home's
agent and the agents someone asked for are walked; every other row reads
``not_checked`` and resolves no tools.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from functools import partial
from pathlib import Path
from typing import Any

from agent_runtime.agents.create.bundled_agents import directory_fields
from agent_runtime.agents.identity.actions import action_inventory, project_agent_read
from agent_runtime.agents.identity.roster_reach import offered
from agent_runtime.vocabulary import AgentPersona, PersonaInstance
from agent_runtime.agents.identity.persona_assignments.identity_lookup import instances_by_identity
from agent_runtime.agents.identity.persona_assignments.roster import runtime_personas_by_id
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.identity.persona_templates import rows
from agent_runtime.agents.profiles.profile_persona_discovery import admit_new_profile_personas
from agent_runtime.chat_turn import home_agent_persona_id, not_checked_readiness, readied_persona_ids

__layer__ = "lanes"

__all__ = [
    "ORIGIN_FIELDS",
    "PERSONA_LIST_FIELDS",
    "persona_readiness",
    "persona_template_rows",
    "profile_placements",
    "read_persona_list",
    "read_persona_list_with_new_profiles",
    "read_persona_template",
]

#: The fields of a lean ``runtime.persona.list`` row: the template's id, its name and its
#: readiness (``ready`` / ``not_checked`` / ... — the frame's ``profile_readiness``), and
#: whether Home starts on it. A profile template (``available_personas``) has no ``home_agent``.
#: Then where the profile came from, :data:`ORIGIN_FIELDS` (owner 2026-12-18 "yes add those fields",
#: an exception to the 2026-12-03 lean list for these only; row
#: RT-PKG-THE-AGENT-PROFILE-LIST-SAYS-WHERE-EACH-PROFILE-CAME-FROM), absent meaning "no" as on ``persona.get``.
ORIGIN_FIELDS = ("origin", "locally_changed", "based_on")
PERSONA_LIST_FIELDS = ("persona_id", "display_name", "profile_readiness", "home_agent", *ORIGIN_FIELDS)


def _persona_id(agent: Any) -> str:
    return str(getattr(agent, "id", "") or "")


def persona_readiness(
    agents: Sequence[AgentPersona],
    *,
    skill_resolver: Any,
    walk_timer: Callable[[], AbstractContextManager] = nullcontext,
    yield_point: Callable[[], None] = lambda: None,
    only_persona_id: str | None = None,
) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """``(home_agent_persona_id, readiness by persona id)``: Home's agent and the readied ones walked.

    *walk_timer* wraps the walk alone (the frame times it as ``walk_ms``). The walk
    loads only the plugins the walked agents use (``plugin_uses``; a no-op outside
    the snapshot worker) and calls *yield_point* per persona (the snapshot passes its
    ``snapshot_yield_point``, a no-op outside a yielding build). *only_persona_id* walks that one agent at most (when it is
    wanted); Home is still decided over every agent.
    """

    from agent_runtime.agents.profiles.persona_profiles import effective_toolsets
    from agent_runtime.chat_turn import admit_for_toolsets
    from agent_runtime.agents.profiles.profile_readiness import profile_readiness_for_persona, readiness_walk_scope

    home = home_agent_persona_id(agents)
    wanted = {home, *readied_persona_ids()}
    if only_persona_id is not None:
        wanted &= {only_persona_id}
    admit_for_toolsets(
        name for agent in agents if _persona_id(agent) in wanted for name in effective_toolsets(agent)
    )

    def _readiness(agent: AgentPersona) -> dict[str, Any]:
        # h-chatperf: a yield point per persona of the readiness walk.
        yield_point()
        return profile_readiness_for_persona(agent, skill_resolver=skill_resolver)

    # MUTATION: walk every agent again and test_readiness_demand's
    # "a build walks only Home's agent and the readied ones" reddens.
    with walk_timer(), readiness_walk_scope():
        readiness = {
            _persona_id(agent): _readiness(agent) if _persona_id(agent) in wanted else not_checked_readiness()
            for agent in agents
        }
    return home, readiness


def persona_template_rows(
    agents: Iterable[AgentPersona],
    readiness_by_persona_id: Mapping[str, dict[str, Any]],
    *,
    home_agent_persona_id: str | None,
) -> list[dict[str, Any]]:
    """One ``_agent_summary`` row per runtime persona, tool scalars included."""

    return [
        rows._agent_summary(
            agent,
            include_tool_details=True,
            readiness=readiness_by_persona_id.get(_persona_id(agent)),
            home_agent=_persona_id(agent) == home_agent_persona_id,
        )
        for agent in agents
    ]



def _gateway_running(profile: str | None, observed: dict[Path, bool]) -> bool:
    """One observation per home per list, including profiles served by a multiplexer."""
    from gateway.status import get_running_pid, resolve_gateway_liveness
    from hermes_cli.profiles import get_profile_dir, profile_exists
    from hermes_constants import get_hermes_home

    # Only an unbound persona inherits the active home. A missing named profile never does.
    if profile and not profile_exists(profile):
        return False
    home = get_profile_dir(profile) if profile else get_hermes_home()
    if home not in observed:
        observed[home] = resolve_gateway_liveness(
            profile_dir=home, pid_probe=partial(get_running_pid, cleanup_stale=False),
        ).running
    return observed[home]


def _origin(fields: Mapping[str, Any]) -> dict[str, Any]:
    return {key: fields[key] for key in ORIGIN_FIELDS if key in fields}


def _lean(row: Mapping[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in PERSONA_LIST_FIELDS if key in row}


def profile_placements(listed: Iterable[str], instances: Iterable[PersonaInstance]) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """``(placements by profile id, unlisted)`` over every offered instance, in the roster's order.

    A placement is ``{persona_instance_id, workspace_id}``: the instance's canonical id (two records
    one identity names are one placement, ``identity_lookup.instances_by_identity``) and its workspace,
    ``None`` when it is placed nowhere. An instance whose profile is not in *listed* is ``{persona_instance_id, persona_id,
    workspace_id}`` in ``unlisted``."""

    listed = set(listed)
    by_profile: dict[str, list[dict[str, Any]]] = {}
    unlisted: list[dict[str, Any]] = []
    for instance_id, instance in instances_by_identity(offered(instances)):
        persona_id = str(instance.persona_id or "")
        workspace_id = instance.workspace_id or None
        if persona_id in listed:
            by_profile.setdefault(persona_id, []).append(
                {"persona_instance_id": instance_id, "workspace_id": workspace_id})
        else:
            unlisted.append({"persona_instance_id": instance_id, "persona_id": persona_id,
                             "workspace_id": workspace_id})
    return by_profile, unlisted


def read_persona_list(*, skill_resolver: Any, caller=None, client_scope=None) -> dict[str, Any]:
    """``{agents, available_personas}``, lean: each template's :data:`PERSONA_LIST_FIELDS` (a runtime
    persona's :data:`ORIGIN_FIELDS` from ``directory_fields``, as ``persona.get`` has them).

    ``agents`` are the runtime personas (no tool resolution, no placed instances — those
    are ``runtime.persona.instance.list``'s); ``available_personas`` the profile templates
    it can place. Readiness follows the demand rule, as a frame build's. A pure read:
    :func:`read_persona_list_with_new_profiles` admits new local profiles first, as a frame build does
    (``admit_new_profile_personas``). Each row of either list also carries its
    ``placements`` and ``gateway_running``, and the answer ``unlisted_instances`` (:func:`profile_placements`). *skill_resolver*
    is the caller's (the serve passes prompt observability's), as the frame build's is."""

    agents = list(runtime_personas_by_id().values())
    home, readiness = persona_readiness(agents, skill_resolver=skill_resolver)
    observed: dict[Path, bool] = {}
    templates = rows.available_persona_summary(agents)
    scan = PersonaInstanceStore().scan_all()
    placed, unlisted = profile_placements(
        [_persona_id(agent) for agent in agents] + [row["persona_id"] for row in templates], scan.instances)
    result = {
        "agents": [
            {
                "persona_id": agent.id,
                "display_name": agent.display_name,
                # MUTATION: answer ``not_checked`` for every row and
                # test_a_persona_list_row_is_the_frames_row_for_that_id reddens (Home's walked readiness is lost).
                "profile_readiness": readiness[_persona_id(agent)]["readiness"],
                "home_agent": _persona_id(agent) == home,
                "placements": placed.get(_persona_id(agent), []),
                "gateway_running": _gateway_running(agent.hermes_profile, observed),
                # The same keys ``persona.get`` carries, from their one owner (``directory_fields``).
                # MUTATION: drop this spread and test_a_persona_list_row_says_where_the_profile_came_from reddens.
                **_origin(directory_fields(agent, scan.instances)),
            }
            for agent in agents
        ],
        "available_personas": [
            {**_lean(row), "placements": placed.get(row["persona_id"], []),
             "gateway_running": _gateway_running(row["hermes_profile"], observed)}
            for row in templates
        ],
        "unlisted_instances": unlisted,
    }
    return project_agent_read(result, action_inventory(caller, client_scope, scan), client_scope)


def read_persona_list_with_new_profiles(*, skill_resolver: Any, caller=None, client_scope=None) -> dict[str, Any]:
    """``runtime.persona.list``'s answer: new local profiles admitted as personas first (at most once per
    discovery window, as a frame build does), so the list names a profile made since the last frame; then
    :func:`read_persona_list`."""

    # MUTATION: drop this call and test_the_persona_list_call_admits_a_new_profile_before_any_frame reddens.
    admit_new_profile_personas()
    return read_persona_list(skill_resolver=skill_resolver, caller=caller, client_scope=client_scope)


def read_persona_template(persona_id: str, *, skill_resolver: Any, caller=None, client_scope=None) -> dict[str, Any] | None:
    """One template's full row as the frame carries it: a runtime persona's ``agents`` row
    (readiness under the demand rule, missing skills and MCP servers, tool scalars), else a
    profile template's ``available_personas`` row; ``None`` when neither has that id. *skill_resolver*
    is the caller's, as :func:`read_persona_list`'s."""

    agents = list(runtime_personas_by_id().values())
    agent = next((item for item in agents if _persona_id(item) == persona_id), None)
    scan = PersonaInstanceStore().scan_all()
    if agent is None:
        row = next((row for row in rows.available_persona_summary(agents) if row["persona_id"] == persona_id), None)
        if row is None:
            return None
    else:
        # Home is decided over the full roster, even when walking just this profile.
        home, readiness = persona_readiness(agents, skill_resolver=skill_resolver, only_persona_id=persona_id)
        row = rows._agent_summary(agent, include_tool_details=True, readiness=readiness[persona_id],
                                  home_agent=persona_id == home, seats=scan.instances)
    index = action_inventory(caller, client_scope, scan)
    return project_agent_read({"persona": row}, index, client_scope)["persona"]
