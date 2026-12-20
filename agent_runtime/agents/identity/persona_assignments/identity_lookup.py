"""The identity lookup: an agent instance id -> its canonical id, as the frame's ``identity_map`` says.

``runtime.persona.instance.resolve`` (``rpc_methods/agent_reads.py``) answers from here
(RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL; owner 2026-12-03:
list calls are lean, so the map is a lookup, not a list). It is also the one place an agent's
records are named by identity: every lean call that names an agent (the profile list's placements,
the instance list, the detail) and the store's read of an asked id name it by the canonical id and
take an alias for it (RT-FU-EVERY-AGENT-CALL-NAMES-AN-AGENT-BY-THE-SAME-ID).

It also holds the durable alias registry the map starts from (``load_persona_instance_aliases``),
below the store, whose read of an asked id falls back on it; the store reconciler
(``persona_instance_identity``) writes the rows this module reads.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from agent_runtime.agents.locations import persona_instance_aliases_path
from agent_runtime.vocabulary import PersonaInstance, safe_assignment_token
from agent_runtime.agents.identity.persona_assignments.identity import canonical_persona_instance_id

__layer__ = "stores"

__all__ = [
    "MAX_RESOLVE_IDS",
    "duplicate_persona_instance_groups",
    "identity_aliases_for_rows",
    "load_persona_instance_aliases",
    "instance_for_id",
    "instances_by_identity",
    "resolve_persona_instance_ids",
]


#: The most ids one ``runtime.persona.instance.resolve`` call resolves.
MAX_RESOLVE_IDS = 200


# --- the alias registry ----------------------------------------------------


def load_persona_instance_aliases(*, strict: bool = False) -> dict[str, str]:
    path = persona_instance_aliases_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception:
        if strict:
            raise
        return {}
    if not isinstance(raw, dict):
        if strict:
            raise ValueError("invalid instance alias registry")
        return {}
    aliases: dict[str, str] = {}
    for key, value in raw.items():
        alias = safe_assignment_token(key)
        canonical = safe_assignment_token(value)
        if strict and (not alias or not canonical or key != alias or value != canonical or alias == canonical):
            raise ValueError("invalid instance alias")
        if alias and canonical and alias != canonical:
            aliases[alias] = canonical
    return aliases


def _canonical_for_row(instance_id: str, persona_id: str | None) -> str:
    return canonical_persona_instance_id(instance_id, persona_id=persona_id) or instance_id


def _row_ids(rows: list[dict[str, Any]] | None):
    """(instance id, canonical id) for every dict row that names an instance."""
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        instance_id = str(row.get("persona_instance_id") or row.get("id") or "").strip()
        if not instance_id:
            continue
        persona_id = str(row.get("persona_id") or "").strip() or None
        yield instance_id, _canonical_for_row(instance_id, persona_id)


def identity_aliases_for_rows(rows: list[dict[str, Any]] | None, *, strict: bool = False) -> dict[str, str]:
    """The ``identity_map`` for a snapshot: durable registry aliases plus the
    structurally derivable aliases of rows still live in this snapshot."""
    aliases = load_persona_instance_aliases(strict=True) if strict else load_persona_instance_aliases()
    for instance_id, canonical in _row_ids(rows):
        if canonical != instance_id:
            aliases.setdefault(instance_id, canonical)
    return aliases


def duplicate_persona_instance_groups(rows: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Groups of live rows that alias to one canonical id — each group is a
    duplicate-agent-cards bug in waiting and a pending reconciler run."""
    by_canonical: dict[str, list[str]] = {}
    for instance_id, canonical in _row_ids(rows):
        by_canonical.setdefault(canonical, []).append(instance_id)
    return [
        {"canonical_id": canonical, "instance_ids": sorted(ids)}
        for canonical, ids in sorted(by_canonical.items())
        if len(ids) > 1
    ]


def _aliases(instances: Iterable[PersonaInstance], *, strict: bool = False) -> dict[str, str]:
    # MUTATION: pass ``[]`` (the registry alone) and test_an_id_resolves_as_the_frames_identity_map
    # reddens: a live drifted row's alias is derived from the rows.
    return identity_aliases_for_rows(
        [
            {"persona_instance_id": instance.id, "persona_id": instance.persona_id, "mode": instance.mode}
            for instance in instances
        ], strict=strict,
    )


def resolve_persona_instance_ids(ids, *, instances: Iterable[PersonaInstance]) -> dict[str, str]:
    """Each asked id -> its canonical id (itself when it has no alias): a lookup into the frame's ``identity_map``.

    The map is :func:`identity_aliases_for_rows` -- the function the frame's
    ``persona_rows`` phase calls -- over the three fields it reads, taken off
    *instances* (the RPC hands in the roster the frame offers,
    ``roster.offered_persona_instances``, which reads this module) without building each
    agent's whole row (RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL).
    """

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
