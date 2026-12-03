"""The agent templates as Eternia reads them: every runtime persona with its readiness,
the active instances' agent rows, and the profile templates it can place.

One builder for both readers: the snapshot frame's ``agents`` / ``available_personas``
(``SnapshotFrameBuild.agents_readiness`` and ``persona_roster``) and
``runtime.persona.list`` (``serve_rpc/reads.py``), so the call and the frame never
answer two lists (RT-PKG-ETERNIA-READS-AGENT-TEMPLATES-WITH-READINESS-IN-ONE-CALL).

Readiness follows the demand rule (``readiness_demand``, owner 2026-11-22): Home's
agent and the agents someone asked for are walked; every other row reads
``not_checked`` and resolves no tools.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from typing import Any

from agent_runtime.config.roster import ensure_persisted_personas
from agent_runtime.models import AgentPersona, PersonaInstance
from agent_runtime.persona_assignments import active_persona_instance_agent_summaries
from agent_runtime.persona_assignments.roster import offered_persona_instances, runtime_personas_by_id
from agent_runtime.persona_templates import rows
from agent_runtime.readiness_demand import home_agent_persona_id, not_checked_readiness, readied_persona_ids

__layer__ = "lanes"

__all__ = [
    "persona_readiness",
    "persona_template_rows",
    "read_persona_list",
]


def _persona_id(agent: Any) -> str:
    return str(getattr(agent, "id", "") or "")


def persona_readiness(
    agents: Sequence[AgentPersona],
    *,
    skill_resolver: Any,
    walk_timer: Callable[[], AbstractContextManager] = nullcontext,
) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """``(home_agent_persona_id, readiness by persona id)``: Home's agent and the readied ones walked.

    *walk_timer* wraps the walk alone (the frame times it as ``walk_ms``). The walk
    loads only the plugins the walked agents use (``plugin_uses``; a no-op outside
    the snapshot worker) and yields per persona (``snapshot_turn_yield``; a no-op
    outside a yielding build).
    """

    from agent_runtime.persona_profiles import effective_toolsets
    from agent_runtime.plugin_uses import admit_for_toolsets
    from agent_runtime.profile_readiness import profile_readiness_for_persona
    from agent_runtime.snapshot_turn_yield import snapshot_yield_point
    from hermes_cli.runtime_environment import runtime_environment_status_scope

    home = home_agent_persona_id(agents)
    wanted = {home, *readied_persona_ids()}
    admit_for_toolsets(
        name for agent in agents if _persona_id(agent) in wanted for name in effective_toolsets(agent)
    )

    def _readiness(agent: AgentPersona) -> dict[str, Any]:
        # h-chatperf: a yield point per persona of the readiness walk.
        snapshot_yield_point()
        return profile_readiness_for_persona(agent, skill_resolver=skill_resolver)

    # MUTATION: walk every agent again and test_readiness_demand's
    # "a build walks only Home's agent and the readied ones" reddens.
    with walk_timer(), runtime_environment_status_scope():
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


def instance_agent_rows(
    instances: Iterable[PersonaInstance],
    personas_by_id: Mapping[str, AgentPersona],
) -> list[dict[str, Any]]:
    """The active instances' agent rows the frame's ``agents`` carries after the personas."""

    return active_persona_instance_agent_summaries(
        list(instances), dict(personas_by_id), roster=ensure_persisted_personas
    )


def read_persona_list() -> dict[str, Any]:
    """``{agents, available_personas}`` read on their own, from the stores the frame reads.

    Admits new local profiles first, at most once per discovery window, as a
    frame build does (``rows._maybe_reconcile_profile_personas``)."""

    from agent_runtime.prompt_observability.skills_resolver import _SkillObservabilityResolver

    rows._maybe_reconcile_profile_personas()
    personas_by_id = runtime_personas_by_id()
    agents = list(personas_by_id.values())
    home, readiness = persona_readiness(agents, skill_resolver=_SkillObservabilityResolver(root_registries=None))
    return {
        "agents": [
            *persona_template_rows(agents, readiness, home_agent_persona_id=home),
            *instance_agent_rows(offered_persona_instances(), personas_by_id),
        ],
        "available_personas": rows._available_persona_summary(agents),
    }
