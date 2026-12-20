"""Sort the records an install already holds under a shipped agent's id.

Row ``RT-BUNDLED-AGENTS-EXISTING-RECORDS-SORTED`` (owner 2026-11-19): an install
made before shipped agents lived in the build holds Base / Neko as ordinary
records. Each one is sorted ONCE, by an explicit run (dry run first), never on
boot:

* ``adopt`` — the record's definition and SOUL match the build: it becomes a
  reference. Its id, instances and chats are untouched.
* ``copy`` — it differs: it is duplicated, memory and SOUL included, under a new
  name (default ``"<shipped name> Beta"``, owner 2026-11-19 for his Neko; never a
  suffix — a taken name refuses that record), the duplicate records ``based_on``,
  every placed instance moves to it with its chats, and the original id becomes
  the shipped reference beside it. An adopted hidden copy (whose id names the
  original, now placed) is an ordinary instance and moves too; a copy the
  adoption held machine-local (no workspace) is no placement and stays with the
  shipped agent, its chats openable there (owner 2026-11-19: an instance opens
  its persona's old chats; RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT).
* ``place`` — the install holds no record under the id: the shipped reference is
  added (owner: "also place the shipped Neko in the owner's namespace").
* ``fold`` — profile discovery made an agent of the shipped agent's profile
  (``profile_base`` over ``base``) and nobody edited it: it is folded into the
  shipped agent (``fold_discovered``), so the install lists one Base. A ``place``
  folds it too, and says so under ``fold``; ``place_shipped`` is the one door, so a
  realm pull that places a shipped agent folds it as well (review w1118a.44 D4).

Settings (model, provider, reasoning mode, budgets) are never a difference and
stay on the reference. Nothing is deleted.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from hermes_cli.profiles_initialization import finish_profile_layout

from agent_runtime.vocabulary import AgentPersona, yaml_io
from agent_runtime.agents.create.bundled_agents.catalog import SHIPPED_AGENTS, ShippedAgent
from agent_runtime.agents.create.bundled_agents.fold_discovered import discovered_over, fold_discovered
from agent_runtime.agents.create.bundled_agents.resolve import _definition, _soul_edited, reference_record, shipped_reference

__layer__ = "stores"

__all__ = ["SEED_MARKER", "apply_sort", "place_shipped", "plan_sort", "stage_shipped_profile"]


def _differences(record: AgentPersona, shipped: ShippedAgent) -> list[str]:
    mine = _definition(record)
    fields = [name for name, value in shipped.definition.items() if mine.get(name) != value]
    return [*fields, "soul"] if _soul_edited(shipped) else fields


def _instances_of(persona_id: str) -> tuple[list[str], list[str]]:
    """(placed instance ids, held instance ids) of ``persona_id``: a row standing in no workspace is held."""

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    placed, held = [], []
    for instance in PersonaInstanceStore().scan_all().instances:
        if instance.persona_id == persona_id:
            # MUTATION: file every row under ``placed`` and
            # test_the_shipped_nekos_history_lists_only_her_own_chats_and_beta_lists_the_seats reddens.
            (placed if instance.workspace_id else held).append(instance.id)
    return sorted(placed), sorted(held)


def _sort_entry(shipped: ShippedAgent, stored: dict[str, AgentPersona], names: dict[str, str], roster) -> dict[str, Any]:
    from agent_runtime.agents.create.agent_duplicate import name_is_taken

    record = stored.get(shipped.id)
    entry: dict[str, Any] = {"persona_id": shipped.id, "shipped_name": shipped.name}
    discovered = discovered_over(shipped, stored)
    if discovered is not None:
        entry["fold"] = discovered.id
    if record is None:
        return {**entry, "action": "place"}
    if shipped_reference(record) is not None:
        if discovered is not None:
            return {**entry, "action": "fold"}
        return {**entry, "action": "none", "why": "already a reference"}
    differences = _differences(record, shipped)
    placed, held = _instances_of(shipped.id)
    if not differences:
        return {**entry, "action": "adopt", "instances_kept": placed + held}
    copy_name = names.get(shipped.id) or f"{shipped.name} Beta"
    entry.update(
        action="copy", differences=differences, current_name=record.display_name, copy_name=copy_name,
        instances_moved=placed, instances_kept=held,
    )
    if name_is_taken(copy_name, roster):
        entry["refused"] = "agent_name_taken"
    return entry


def plan_sort(names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """What :func:`apply_sort` would do, read only."""

    from agent_runtime.agents.identity.roster import ensure_persisted_personas
    from agent_runtime.agents.identity.agent_store import AgentStore

    roster = ensure_persisted_personas()
    stored = {persona.id: persona for persona in AgentStore().list_all()}
    return [_sort_entry(shipped, stored, names or {}, roster) for shipped in SHIPPED_AGENTS]


#: Written into the profile a shipped agent's staging publishes, so a run interrupted between the
#: profile publish and the record save finishes on the next init instead of
#: refusing a profile it cannot tell from a user's own.
SEED_MARKER = ".eternia-seeded-persona"


def stage_shipped_profile(home: Path, soul: str, persona_id: str) -> None:
    """Publish a shipped agent's profile atomically: built in a sibling temp dir, then renamed."""

    home.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home.parent, prefix=f".{home.name}-") as temp:
        stage = Path(temp) / "profile"
        stage.mkdir()
        (stage / "config.yaml").write_text(yaml_io.dump({}), encoding="utf-8")
        finish_profile_layout(
            stage, no_skills=False, clone_all=False, description=None,
            soul=soul,
        )
        (stage / SEED_MARKER).write_text(persona_id, encoding="utf-8")
        os.rename(stage, home)


def place_shipped(shipped: ShippedAgent, store) -> dict[str, Any] | None:
    """Add the shipped reference (staging its profile when none exists).

    An unedited discovered persona over its profile is folded into it; returns that
    fold's receipt, or ``None`` when there was none.
    """

    from hermes_cli.profiles import get_profile_dir

    soul = shipped.soul_text()
    home = get_profile_dir(shipped.definition["hermes_profile"])
    if soul is not None and not (home.exists() or home.is_symlink()):
        stage_shipped_profile(home, soul, shipped.id)
    discovered = discovered_over(shipped, {persona.id: persona for persona in store.list_all()})
    if discovered is not None:
        return fold_discovered(shipped, discovered, store)
    store.save(reference_record(shipped))
    return None


def _copy_aside(entry: dict[str, Any], shipped: ShippedAgent, record: AgentPersona, store) -> dict[str, Any]:
    from agent_runtime.agents.create.agent_duplicate import _repoint, duplicate_agent

    copy = duplicate_agent(shipped.id, entry["copy_name"]).persona
    for instance_id in entry["instances_moved"]:
        _repoint(instance_id, copy)
    store.save(reference_record(shipped, settings=record))
    return {**entry, "copy_id": copy.id, "copy_profile": copy.hermes_profile}


def _fold_found(entry: dict[str, Any], shipped: ShippedAgent, stored: dict[str, AgentPersona], store) -> dict[str, Any]:
    """Fold the unedited agent profile discovery made over the shipped agent's profile, if any."""

    if not entry.get("fold"):
        return entry
    return {**entry, "folded": fold_discovered(shipped, stored[entry["fold"]], store)}


def _adopt(entry: dict[str, Any], shipped: ShippedAgent, stored: dict[str, AgentPersona], store) -> dict[str, Any]:
    store.save(replace(stored[shipped.id], origin="eternia"))
    return _fold_found(entry, shipped, stored, store)


def _place(entry: dict[str, Any], shipped: ShippedAgent, stored: dict[str, AgentPersona], store) -> dict[str, Any]:
    folded = place_shipped(shipped, store)
    return entry if folded is None else {**entry, "folded": folded}


def _copy_then_fold(entry: dict[str, Any], shipped: ShippedAgent, stored: dict[str, AgentPersona], store) -> dict[str, Any]:
    return _fold_found(_copy_aside(entry, shipped, stored[shipped.id], store), shipped, stored, store)


# What each planned action writes; an action not here ("none") or a refused entry writes nothing.
_SORT_ACTIONS = {"adopt": _adopt, "place": _place, "copy": _copy_then_fold, "fold": _fold_found}


def apply_sort(names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Carry out :func:`plan_sort`; returns the receipt (the plan, with what was made)."""

    from agent_runtime.agents.identity.agent_store import AgentStore

    store = AgentStore()
    stored = {persona.id: persona for persona in store.list_all()}
    receipt: list[dict[str, Any]] = []
    for entry in plan_sort(names):
        shipped = next(agent for agent in SHIPPED_AGENTS if agent.id == entry["persona_id"])
        apply = None if "refused" in entry else _SORT_ACTIONS.get(entry["action"])
        if apply is not None:
            entry = apply(entry, shipped, stored, store)
        receipt.append({**entry, "applied": apply is not None})
    return receipt
