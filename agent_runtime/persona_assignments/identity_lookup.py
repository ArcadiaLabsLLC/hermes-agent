"""The identity lookup: an agent instance id -> its canonical id, as the frame's ``identity_map`` says.

``runtime.persona.instance.resolve`` (``serve_rpc/reads.py``) answers from here
(RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL; owner 2026-12-03:
list calls are lean, so the map is a lookup, not a list).
"""

from __future__ import annotations

from agent_runtime.persona_instance_identity import identity_aliases_for_rows

__layer__ = "stores"

__all__ = [
    "MAX_RESOLVE_IDS",
    "resolve_persona_instance_ids",
]


#: The most ids one ``runtime.persona.instance.resolve`` call resolves.
MAX_RESOLVE_IDS = 200


def resolve_persona_instance_ids(ids, *, instances=None) -> dict[str, str]:
    """Each asked id -> its canonical id (itself when it has no alias): a lookup into the frame's ``identity_map``.

    The map is :func:`identity_aliases_for_rows` -- the function the frame's
    ``persona_rows`` phase calls -- over the three fields it reads, taken off the
    roster the frame offers (*instances* defaults to it) without building each
    agent's whole row (RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL).
    """

    if instances is None:
        from agent_runtime.persona_assignments.roster import offered_persona_instances

        instances = offered_persona_instances()
    # MUTATION: pass ``[]`` (the registry alone) and test_an_id_resolves_as_the_frames_identity_map
    # reddens: a live drifted row's alias is derived from the rows.
    aliases = identity_aliases_for_rows(
        [
            {"persona_instance_id": instance.id, "persona_id": instance.persona_id, "mode": instance.mode}
            for instance in instances
        ]
    )
    return {instance_id: aliases.get(instance_id, instance_id) for instance_id in ids}
