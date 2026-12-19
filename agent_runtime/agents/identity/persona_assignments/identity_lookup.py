"""The identity lookup: an agent instance id -> its canonical id, as the frame's ``identity_map`` says.

``runtime.persona.instance.resolve`` (``serve_rpc/agent_reads.py``) answers from here
(RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL; owner 2026-12-03:
list calls are lean, so the map is a lookup, not a list). It is also the one place an agent's
records are named by identity: every lean call that names an agent (the profile list's placements,
the instance list, the detail) and the store's read of an asked id name it by the canonical id and
take an alias for it (RT-FU-EVERY-AGENT-CALL-NAMES-AN-AGENT-BY-THE-SAME-ID).
"""

from __future__ import annotations

from collections.abc import Iterable

from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents.identity.persona_instance_identity import identity_aliases_for_rows

__layer__ = "stores"

__all__ = [
    "MAX_RESOLVE_IDS",
    "instance_for_id",
    "instances_by_identity",
    "resolve_persona_instance_ids",
]


#: The most ids one ``runtime.persona.instance.resolve`` call resolves.
MAX_RESOLVE_IDS = 200


def _aliases(instances: Iterable[PersonaInstance], *, strict: bool = False) -> dict[str, str]:
    # MUTATION: pass ``[]`` (the registry alone) and test_an_id_resolves_as_the_frames_identity_map
    # reddens: a live drifted row's alias is derived from the rows.
    return identity_aliases_for_rows(
        [
            {"persona_instance_id": instance.id, "persona_id": instance.persona_id, "mode": instance.mode}
            for instance in instances
        ], strict=strict,
    )


def resolve_persona_instance_ids(ids, *, instances=None) -> dict[str, str]:
    """Each asked id -> its canonical id (itself when it has no alias): a lookup into the frame's ``identity_map``.

    The map is :func:`identity_aliases_for_rows` -- the function the frame's
    ``persona_rows`` phase calls -- over the three fields it reads, taken off the
    roster the frame offers (*instances* defaults to it) without building each
    agent's whole row (RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL).
    """

    if instances is None:
        from agent_runtime.agents.identity.persona_assignments.roster import offered_persona_instances

        instances = offered_persona_instances()
    aliases = _aliases(instances)
    return {instance_id: aliases.get(instance_id, instance_id) for instance_id in ids}


def _by_identity(instances: list[PersonaInstance], aliases: dict[str, str]) -> dict[str, PersonaInstance]:
    chosen: dict[str, PersonaInstance] = {}
    for instance in instances:
        canonical = aliases.get(instance.id, instance.id)
        # MUTATION: keep the first record seen and test_a_rekeyed_agent_is_named_by_its_canonical_id_in_every_call
        # reddens: the record stored under the alias, sorted first, answers for the identity.
        if canonical not in chosen or instance.id == canonical:
            chosen[canonical] = instance
    return chosen


def instances_by_identity(instances: Iterable[PersonaInstance]) -> list[tuple[str, PersonaInstance]]:
    """One ``(canonical id, record)`` per identity, in the order *instances* first names each.

    Two records one identity names (a re-keyed agent whose old record is still stored) are one
    agent: the record stored under the canonical id answers for it, else the first seen."""

    instances = list(instances)
    return list(_by_identity(instances, _aliases(instances)).items())


def instance_for_id(asked_id: str, instances: Iterable[PersonaInstance]) -> tuple[str, PersonaInstance] | None:
    """The agent an asked id names -- its canonical id or an alias of it -- as ``(canonical id, record)``;
    ``None`` when no record among *instances* is that identity."""

    instances = list(instances)
    aliases = _aliases(instances)
    canonical = aliases.get(asked_id, asked_id)
    record = _by_identity(instances, aliases).get(canonical)
    return None if record is None else (canonical, record)
