"""Persona-instance identity aliases + store reconciliation.

- :func:`identity_aliases_for_rows` — the id -> canonical-id map
  emitted as ``identity_map`` (registry file plus structurally derivable
  aliases for rows still live).
- :func:`reconcile_persona_instances` — the store repair: archives orphan and
  unplaced rows (the rules live in ``persona_instance_prune_rules``) and
  owner-less flow graphs (``persona_instance_graph_prune``, ``flow_graph.pruned``),
  and repairs dangling steering and chat-session pointers. Idempotent.

Each phase is one named step over typed outcomes (:class:`_Reap`); the
reconciler only orders them and assembles the report.

Creation-path canonicalization lives in
:func:`agent_runtime.agents.identity.persona_assignments.canonical_persona_instance_id`.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hermes_time import now

from agent_runtime.agents.locations import persona_instance_path, persona_instances_archive_dir, persona_instance_aliases_path
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore, canonical_persona_instance_id, safe_assignment_token
from agent_runtime.agents.identity.roster import persona_profiles
from agent_runtime.agents.identity.persona_instance_graph_prune import prune_owner_less_flow_graphs
from agent_runtime.agents.identity.persona_instance_prune_rules import HELD_REASON_ACTIVE, backed_persona_identity, classify_orphan_persona_instances, classify_unplaced_persona_instances, office_placement_evidence
from agent_runtime.vocabulary import to_jsonable

__layer__ = "stores"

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


def _profile_template_names() -> list[str]:
    """The live named profiles, from upstream's one roster (``default`` dropped)."""
    try:
        from hermes_cli.profiles import list_profile_names

        return [name for name in list_profile_names() if name != "default"]
    except Exception:
        return []


# --- shared steps ----------------------------------------------------------


def _archive_dir(suffix: str) -> Path:
    return persona_instances_archive_dir() / now().strftime(f"%Y%m%dT%H%M%SZ_{suffix}")


def _archive_row(instance_id: str, archive_dir) -> None:
    source = persona_instance_path(instance_id)
    if not source.exists():
        return
    archive_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(archive_dir / source.name))


def _ids_of(entries: list[dict[str, Any]], key: str = "persona_instance_id") -> set[str]:
    return {item[key] for item in entries}


# --- phases 2 and 2b: the archive prunes -----------------------------------


@dataclass
class _Reap:
    """One archive phase's outcome: the rows it pruned (or would), the rows it held."""

    archive_dir: Path
    held: list[dict[str, Any]]
    pruned: list[dict[str, Any]] = field(default_factory=list)

    def archive_dir_report(self, apply: bool) -> str | None:
        return str(self.archive_dir) if apply and self.pruned else None


def _reap_candidates(store, candidates, surviving_by_id, by_id, reap: _Reap, apply, *,
                     detail: Callable[[PersonaInstance, dict[str, Any]], dict[str, Any]]) -> None:
    """Phases 2 and 2b's reap, once: archive each prunable row (never delete) with a typed
    ``persona_instance.pruned`` event, appending to the reap's pruned / held; ``apply=False`` writes nothing.

    A row with a live binding is HELD even when classified prunable: the cross-store belt, because
    the row's own fields can be stale about a binding another store holds. *detail* adds the
    phase's own event field (phase 2 the profile, phase 2b the workspace).
    """

    for candidate in candidates:
        instance = surviving_by_id.get(candidate["persona_instance_id"])
        if instance is None:
            continue
        if store._has_live_binding(instance):  # reconciler IS store maintenance
            reap.held.append({**candidate, "reason": HELD_REASON_ACTIVE})
            continue
        reap.pruned.append(dict(candidate))
        if not apply:
            continue
        _archive_row(instance.id, reap.archive_dir)
        by_id.pop(instance.id, None)
        payload = {"reason": candidate["reason"], "role": instance.role or None, **detail(instance, candidate)}
        payload["updated_at"] = candidate.get("updated_at")
        store._event("persona_instance.pruned", instance, payload)  # the reconciler IS store maintenance


def _prune_orphans(store, surviving, surviving_by_id, by_id, apply) -> _Reap:
    """Phase 2 — orphan / legacy-role prune. Rows whose backing persona/profile is absent
    (or a mothballed role) project as phantom "on level" agents. Archive them (never
    delete), emit a typed ``persona_instance.pruned`` event, and account the held ones.
    Runs over the rows that survived phase 0; live activity is always
    protected, re-verified against the cross-store binding check as a belt."""
    template_names = _profile_template_names()
    backed_persona_ids, backed_profile_names = backed_persona_identity(profile_names=template_names)
    classified = classify_orphan_persona_instances(
        [to_jsonable(instance) for instance in surviving],
        backed_persona_ids=backed_persona_ids,
        backed_profile_names=backed_profile_names,
        profile_catalog_authoritative=bool(template_names),
    )
    reap = _Reap(archive_dir=_archive_dir("prune"), held=list(classified["held"]))
    profiles = persona_profiles() if classified["prunable"] else {}
    _reap_candidates(
        store, classified["prunable"], surviving_by_id, by_id, reap, apply,
        detail=lambda instance, candidate: {"profile_id": profiles.get(instance.persona_id)},
    )
    return reap


def _prune_unplaced(store, surviving, surviving_by_id, by_id, already_pruned: set[str], apply) -> tuple[_Reap, list]:
    """Phase 2b — UNPLACED-instance prune; returns the reap and the classifier's ``skipped``.

    A placement IS its instance (operator ruling, July 2026), so an instance whose only
    office placement has been archived is a ghost: the character left the floor and the
    roster kept counting it. Measured 2026-09-11 — the Default workspace reported
    ``agents: 3`` against two drawn characters for a week because
    ``personainst_chara_a2_7b31d0e4``'s actor was archived on 09-04 and its row stayed
    ``state: idle``.

    It runs AFTER the orphan prune and over the rows that survived it, so a row both
    lanes would take is taken once, by the lane with the older claim. Same contract as
    phase 2 in every other respect: archive (never delete), typed event, held/pruned
    accounting, and ``apply=False`` writes nothing.
    """
    from agent_runtime.office import OfficeStore

    live_ids, archived_by_ws = office_placement_evidence(OfficeStore())
    classified = classify_unplaced_persona_instances(
        [to_jsonable(instance) for instance in surviving if instance.id not in already_pruned],
        live_placement_instance_ids=live_ids or (),
        archived_placement_instance_ids_by_workspace=archived_by_ws,
    )
    reap = _Reap(archive_dir=_archive_dir("unplaced"), held=list(classified["held"]))
    _reap_candidates(
        store, classified["prunable"], surviving_by_id, by_id, reap, apply,
        detail=lambda instance, candidate: {"workspace_id": candidate.get("workspace_id")},
    )
    return reap, classified["skipped"]


# --- phase 5's input ----------------------------------------


def _final_live_ids(surviving: list[PersonaInstance], departed: set[str]) -> set[str]:
    """The live-instance set phase 5 asks "does this graph's owner exist?" against.

    Derived (not re-read) so the dry-run preview matches what an applied run would do:
    rows phases 0, 2 and 2b archive are already discounted, which on ``apply`` they are
    anyway. It must be FINAL, or an owner-less canvas whose agent this run just archived
    is held as "owner resolves"."""
    return {instance.id for instance in surviving} - departed


# --- the reconciler --------------------------------------------------------


@dataclass
class _Run:
    """Every phase's outcome, in phase order; :meth:`report` is the reconciler's return."""

    apply: bool
    task_bound: dict[str, list[dict[str, Any]]]
    remaining: dict[str, PersonaInstance]
    orphans: _Reap
    unplaced: _Reap
    unplaced_skipped: list
    steering: dict[str, Any]
    bindings: dict[str, Any]
    graphs: dict[str, Any]

    def report(self) -> dict[str, Any]:
        orphans, unplaced, graphs = self.orphans, self.unplaced, self.graphs
        return {
            "applied": bool(self.apply),
            "pruned": orphans.pruned,
            "held": orphans.held,
            "pruned_count": len(orphans.pruned),
            "held_count": len(orphans.held),
            # Phase 2b, reported as its own lane rather than folded into the orphan
            # tallies above: the two prunes answer different questions (no backing
            # persona vs. no placement left) and an operator reading `--dry-run`
            # has to be able to tell which row is about to go for which reason.
            "unplaced_pruned": unplaced.pruned,
            "unplaced_held": unplaced.held,
            "unplaced_pruned_count": len(unplaced.pruned),
            "unplaced_held_count": len(unplaced.held),
            # Non-empty when the office store could not be enumerated completely, in
            # which case phase 2b classified NOTHING. Never silently zero: a skipped
            # phase and a clean phase both report no prunes, and only this key tells
            # them apart.
            "unplaced_skipped": self.unplaced_skipped,
            "steering_repairs": self.steering["repaired"],
            "steering_repaired_count": self.steering["repaired_count"],
            "session_binding_repairs": self.bindings["repaired"],
            "session_binding_repaired_count": self.bindings["repaired_count"],
            "session_binding_held": self.bindings.get("held") or [],
            "session_binding_skipped": self.bindings.get("skipped"),
            "graphs_pruned": graphs["pruned"],
            "graphs_held": graphs["held"],
            "graphs_pruned_count": len(graphs["pruned"]),
            "graphs_held_count": len(graphs["held"]),
            "graph_departed_steering": graphs["departed_steering"],
            "graph_departed_steering_count": sum(1 for item in graphs["departed_steering"] if item.get("changed")),
            "task_bound_normalised": self.task_bound["normalised"],
            "task_bound_archived": self.task_bound["archived"],
            "task_bound_normalised_count": len(self.task_bound["normalised"]),
            "task_bound_archived_count": len(self.task_bound["archived"]),
            "prune_archive_dir": orphans.archive_dir_report(self.apply),
            "unplaced_archive_dir": unplaced.archive_dir_report(self.apply),
            "graph_prune_archive_dir": graphs["archive_dir"],
            "remaining_instance_ids": sorted(self.remaining.keys()),
        }


def reconcile_persona_instances(*, apply: bool = True, event_log: EventLog | None = None) -> dict[str, Any]:
    """Repair the persona-instance store; running twice is a no-op the second time.

    The phases run in order: (0) stored ``task_bound`` retirement, (2) orphan / legacy-role
    prune, (2b) unplaced-instance prune, (3) missing steering-parent repair,
    (4) missing chat-session-binding repair, (5) owner-less flow-graph prune.
    ``apply=False`` (the CLI's ``--dry-run``) reports every phase and writes
    nothing — no store rows, no graph docs, no events.

    Phase 2b is numbered rather than renumbering its successors because the
    ordinals are cited by name across this repo's docs and tests; it is a second
    ARCHIVE phase and belongs beside the first.

    Phase 0 runs first so every later phase reads the surviving set; a dry run's
    later phases still see the rows it would archive. Phase 3 repairs foreign-key
    misses (an owner retired, reaped or removed) after the archive phases so the
    next snapshot cannot retain a missing owner; phase 4 retires chat-session
    bindings SessionDB no longer has, which the read-only snapshot could only hide
    behind a permanent ``session_not_in_db`` parity drop.

    Only phases 0-2b remove rows. Phases 3-4 only repair pointers
    inside surviving rows, so by phase 5 the live-instance set is final and the
    "does this graph's owner still exist?" question is asked exactly once
    against it. Running after phase 3 also makes phase 5's departure settlement
    idempotent instead of competing with it: phase 3's liveness repair has
    already dropped a departed owner from every child's ``steered_by``, so the
    graph-scoped pass reports ``changed: False`` rather than racing the same
    write from a second authority.
    """
    store = PersonaInstanceStore(event_log=event_log)
    task_bound = store.retire_task_bound_rows(apply=apply)
    surviving = store.list_all()
    surviving_by_id = {instance.id: instance for instance in surviving}
    remaining = dict(surviving_by_id)
    orphans = _prune_orphans(store, surviving, surviving_by_id, remaining, apply)
    unplaced, unplaced_skipped = _prune_unplaced(
        store, surviving, surviving_by_id, remaining, _ids_of(orphans.pruned), apply
    )
    steering = store.repair_missing_steering_references(apply=apply)
    bindings = store.repair_missing_chat_session_bindings(apply=apply)
    departed = _ids_of(orphans.pruned) | _ids_of(unplaced.pruned) | _ids_of(task_bound["archived"])
    graphs = prune_owner_less_flow_graphs(
        store=store, live_instance_ids=_final_live_ids(surviving, departed), apply=apply
    )
    return _Run(
        apply=apply, task_bound=task_bound, remaining=remaining, orphans=orphans, unplaced=unplaced,
        unplaced_skipped=unplaced_skipped, steering=steering, bindings=bindings,
        graphs=graphs,
    ).report()


__all__ = [
    "duplicate_persona_instance_groups",
    "identity_aliases_for_rows",
    "load_persona_instance_aliases",
    "reconcile_persona_instances",
]
