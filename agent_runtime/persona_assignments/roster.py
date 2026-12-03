"""The agent roster as Eternia reads it: every instance the roster offers, as its wire row.

One builder for both readers: the snapshot frame's ``persona_instances`` section
(``SnapshotFrameBuild.persona_rows``) and ``runtime.persona.instance.list``
(``serve_rpc/reads.py``), so the call and the frame never answer two rosters
(RT-PKG-ETERNIA-LISTS-THE-AGENTS-WITH-ONE-CALL).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from agent_runtime.config.roster import ensure_persisted_personas
from agent_runtime.models import AgentPersona, PersonaInstance
from agent_runtime.persona_assignments.summary import PersonaRoster, persona_instance_summary
from agent_runtime.persona_lifecycle import is_runtime_persona
from agent_runtime.roster_reach import offered
from agent_runtime.store import AgentStore

__layer__ = "stores"

__all__ = [
    "offered_persona_instances",
    "persona_instance_rows",
    "read_persona_instance_list",
    "read_persona_instance_rows",
    "runtime_personas_by_id",
]


def offered_persona_instances(store: Any | None = None) -> list[PersonaInstance]:
    """Every stored instance the roster offers (``roster_reach.offered``: its profile still exists)."""

    from agent_runtime.persona_assignments.store import PersonaInstanceStore

    return offered((store or PersonaInstanceStore()).list_all())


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


def read_persona_instance_rows() -> list[dict[str, Any]]:
    """The roster read on its own: the rows the frame's ``persona_instances`` carries, in its order."""

    return persona_instance_rows(offered_persona_instances(), runtime_personas_by_id())


def read_persona_instance_list() -> dict[str, Any]:
    """The roster and its identity map: the frame's ``persona_instances`` rows and ``identity_map``.

    The identity map rides the roster's call because it is derived from those rows
    (``persona_instance_identity.identity_aliases_for_rows``, the one function the
    frame's ``persona_rows`` phase calls on the same rows)
    (RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL).
    """

    from agent_runtime.persona_instance_identity import identity_aliases_for_rows

    rows = read_persona_instance_rows()
    # MUTATION: answer ``identity_aliases_for_rows([])`` and
    # test_the_instance_list_carries_the_frames_identity_map reddens (the row-derived alias is lost).
    return {"persona_instances": rows, "identity_map": identity_aliases_for_rows(rows)}
