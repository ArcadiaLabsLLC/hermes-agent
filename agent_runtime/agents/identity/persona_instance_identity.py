"""Persona-instance identity aliases + store reconciliation.

The persona-instance store historically persisted the SAME logical operator
channel under several id-derivation schemes (live evidence 2026-07-10:
``personainst_<persona>``, ``persona_personainst_<persona>``,
``personainst_operator_<hash>``, ``personainst_profile_<name>``; the
neko_supervisor channel had three rows, profile:alice two). Consumers then
grew per-surface dedup heuristics.

This module retires the drift at the source:

- :func:`identity_aliases_for_rows` — the legacy-id -> canonical-id map
  emitted as ``identity_map`` on the snapshot and stream (registry file plus
  structurally derivable aliases for rows still live).
- :func:`reconcile_persona_instances` — the one-shot store repair: archives
  (never deletes) legacy rows onto their canonical channel, records aliases
  durably, emits ``persona_instance.reconciled`` events, and is idempotent. Its
  later phases archive orphan and unplaced rows (the rules live in
  ``persona_instance_prune_rules``) and owner-less flow graphs
  (``persona_instance_graph_prune``, ``flow_graph.pruned``).

Each phase is one named step over typed outcomes (:class:`_Fold`, :class:`_Reap`);
the reconciler only orders them and assembles the report.

Creation-path canonicalization lives in
:func:`agent_runtime.agents.identity.persona_assignments.canonical_persona_instance_id` —
new drifted rows can no longer be minted; this module cleans up the rows
minted before that chokepoint existed.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.agents.locations import persona_instance_path, persona_instances_archive_dir, persona_instance_aliases_path
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore, canonical_persona_instance_id, persona_instance_id_for, safe_assignment_token
from agent_runtime.agents.identity.persona_instance_graph_prune import prune_owner_less_flow_graphs
from agent_runtime.agents.identity.persona_instance_prune_rules import HELD_REASON_ACTIVE, backed_persona_identity, classify_orphan_persona_instances, classify_unplaced_persona_instances, office_placement_evidence, recency
from agent_runtime.vocabulary import from_jsonable, to_jsonable

__layer__ = "stores"

# The retired operator-channel id scheme: personainst_operator_<hex>. Rows in
# this scheme are the persona's operator channel persisted under a session
# hash; they fold onto persona_instance_id_for(persona_id).
_LEGACY_OPERATOR_PREFIX = "personainst_operator_"

# Modes that represent a conversational channel (vs a task-bound worker
# projection, which is legitimately distinct per task and never folded).
_CONVERSATIONAL_MODES = frozenset({"chat", "free_floating", "configured", ""})

_MOVED = frozenset({"merged", "renamed"})


# --- the alias registry ----------------------------------------------------


def load_persona_instance_aliases() -> dict[str, str]:
    path = persona_instance_aliases_path()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    aliases: dict[str, str] = {}
    for key, value in raw.items():
        alias = safe_assignment_token(key)
        canonical = safe_assignment_token(value)
        if alias and canonical and alias != canonical:
            aliases[alias] = canonical
    return aliases


def _save_persona_instance_aliases(aliases: dict[str, str]) -> None:
    atomic_json_write(
        persona_instance_aliases_path(),
        dict(sorted(aliases.items())),
        indent=2,
        sort_keys=True,
    )


def _is_conversational(mode: str | None) -> bool:
    return (mode or "").lower() in _CONVERSATIONAL_MODES


def _canonical_for_row(instance_id: str, persona_id: str | None, mode: str | None) -> str:
    """Canonical id for a persisted row, including the legacy operator scheme.

    Extends the structural :func:`canonical_persona_instance_id` with the
    store-level rule that a ``personainst_operator_<hash>`` row in a
    conversational mode IS the persona's operator channel.
    """
    canonical = canonical_persona_instance_id(instance_id, persona_id=persona_id) or instance_id
    if (
        canonical == instance_id
        and instance_id.startswith(_LEGACY_OPERATOR_PREFIX)
        and persona_id
        and _is_conversational(mode)
    ):
        return persona_instance_id_for(persona_id)
    return canonical


def _row_ids(rows: list[dict[str, Any]] | None):
    """(instance id, canonical id) for every dict row that names an instance."""
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        instance_id = str(row.get("persona_instance_id") or row.get("id") or "").strip()
        if not instance_id:
            continue
        persona_id = str(row.get("persona_id") or "").strip() or None
        mode = str(row.get("mode") or "").strip() or None
        yield instance_id, _canonical_for_row(instance_id, persona_id, mode)


def identity_aliases_for_rows(rows: list[dict[str, Any]] | None) -> dict[str, str]:
    """The ``identity_map`` for a snapshot: durable registry aliases plus the
    structurally derivable aliases of rows still live in this snapshot."""
    aliases = load_persona_instance_aliases()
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


# --- phase 1: the legacy-id fold -------------------------------------------


@dataclass(frozen=True)
class _FoldPlan:
    """One legacy row's verdict: merge onto, rename to, or skip its canonical row."""

    instance: PersonaInstance
    canonical: str
    target: PersonaInstance | None

    @property
    def conflict(self) -> bool:
        return self.target is not None and self.target.persona_id != self.instance.persona_id

    @property
    def action(self) -> str:
        if self.conflict:
            return "skipped_persona_conflict"
        return "merged" if self.target is not None else "renamed"

    def as_action(self) -> dict[str, Any]:
        entry = {"from_id": self.instance.id, "to_id": self.canonical, "action": self.action}
        if self.conflict:
            entry["detail"] = (
                f"canonical row belongs to {self.target.persona_id}, legacy row to {self.instance.persona_id}"
            )
        return entry


@dataclass
class _Fold:
    """Phase 1's outcome; ``by_id`` and ``aliases`` are the run's live views, kept current by later phases."""

    by_id: dict[str, PersonaInstance]
    aliases: dict[str, str]
    archive_dir: Path
    actions: list[dict[str, Any]] = field(default_factory=list)

    def moved(self) -> list[dict[str, Any]]:
        return [item for item in self.actions if item["action"] in _MOVED]


def _decide_fold(instance: PersonaInstance, by_id: dict[str, PersonaInstance]) -> _FoldPlan | None:
    canonical = _canonical_for_row(instance.id, instance.persona_id, instance.mode)
    if canonical == instance.id:
        return None
    return _FoldPlan(instance=instance, canonical=canonical, target=by_id.get(canonical))


def _legacy_surface_wins(legacy: PersonaInstance, target: PersonaInstance) -> bool:
    """The newer conversational surface is kept on the canonical row."""
    return (
        recency(legacy.updated_at) > recency(target.updated_at)
        and _is_conversational(legacy.mode)
        and _is_conversational(target.mode)
    )


def _repair_canonical(store: PersonaInstanceStore, plan: _FoldPlan, by_id: dict[str, PersonaInstance]) -> None:
    """Write the canonical row: the legacy row renamed, or the target given the newer surface."""
    instance, target = plan.instance, plan.target
    if target is None:
        store.update(from_jsonable(PersonaInstance, {**to_jsonable(instance), "id": plan.canonical}))
    elif _legacy_surface_wins(instance, target):
        target.default_chat_session_id = instance.default_chat_session_id or target.default_chat_session_id
        target.display_name = instance.display_name or target.display_name
        target.profile_id = instance.profile_id or target.profile_id
        if (instance.mode or "").lower() in {"chat", "free_floating"}:
            target.mode = instance.mode
        store.update(target)
    else:
        return
    by_id[plan.canonical] = store.get(plan.canonical)


def _apply_fold(store: PersonaInstanceStore, plan: _FoldPlan, fold: _Fold) -> None:
    """Repair the canonical row, archive the legacy one, record its alias, emit the event."""
    instance = plan.instance
    _repair_canonical(store, plan, fold.by_id)
    _archive_row(instance.id, fold.archive_dir)
    fold.by_id.pop(instance.id, None)
    fold.aliases[instance.id] = plan.canonical
    store._event("persona_instance.reconciled", instance, plan.as_action())  # the reconciler IS store maintenance


def _fold_legacy_ids(store: PersonaInstanceStore, apply: bool) -> _Fold:
    """Phase 1: each legacy-id row merged onto, or renamed to, its canonical id; the aliases saved.

    Decided row by row against the live ``by_id``, so an applied rename is the
    canonical row a later legacy row of the same channel merges onto."""
    instances = store.list_all()
    fold = _Fold(
        by_id={instance.id: instance for instance in instances},
        aliases=load_persona_instance_aliases(),
        archive_dir=_archive_dir("reconcile"),
    )
    for instance in instances:
        plan = _decide_fold(instance, fold.by_id)
        if plan is None:
            continue
        fold.actions.append(plan.as_action())
        if apply and not plan.conflict:
            _apply_fold(store, plan, fold)
    if apply and fold.moved():
        _save_persona_instance_aliases(fold.aliases)
    return fold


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
    Runs over the rows that survived the duplicate fold; live activity is always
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
    _reap_candidates(
        store, classified["prunable"], surviving_by_id, by_id, reap, apply,
        detail=lambda instance, candidate: {"profile_id": instance.profile_id},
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


# --- phase 5's input, phase 7's run ----------------------------------------


def _final_live_ids(surviving: list[PersonaInstance], fold: _Fold, departed: set[str]) -> set[str]:
    """The live-instance set phase 5 asks "does this graph's owner exist?" against.

    Derived (not re-read) so the dry-run preview matches what an applied run would do:
    rows phase 1 folds away and rows phases 0, 2 and 2b archive are already discounted,
    which on ``apply`` they are anyway. It must be FINAL, or an owner-less canvas whose
    agent this run just archived is held as "owner resolves"."""
    live = {instance.id for instance in surviving}
    for item in fold.moved():
        live.discard(item["from_id"])
        live.add(item["to_id"])
    return live - departed


def _settle_hidden_copies(store: PersonaInstanceStore, apply: bool, leaving: frozenset[str],
                          by_id: dict[str, PersonaInstance]) -> dict[str, Any]:
    """Phases 7 and 8 — every hidden copy ``personainst_<persona>`` is settled, then an adopted copy
    holding only old saved chats is retired (``persona_instance_adoption.settle_hidden_copies``).
    Phase 6 (the canonical scope-pointer clear) went with the canonical predicate: phase 7 clears them."""
    from agent_runtime.agents.identity.persona_instance_adoption import settle_hidden_copies

    settled = settle_hidden_copies(apply=apply, store=store, leaving=leaving)
    for instance_id in settled.pop("gone"):
        by_id.pop(instance_id, None)
    return settled


# --- the reconciler --------------------------------------------------------


@dataclass
class _Run:
    """Every phase's outcome, in phase order; :meth:`report` is the reconciler's return."""

    apply: bool
    task_bound: dict[str, list[dict[str, Any]]]
    fold: _Fold
    orphans: _Reap
    unplaced: _Reap
    unplaced_skipped: list
    steering: dict[str, Any]
    bindings: dict[str, Any]
    graphs: dict[str, Any]
    settled: dict[str, Any]

    def report(self) -> dict[str, Any]:
        actions, orphans, unplaced, graphs = self.fold.actions, self.orphans, self.unplaced, self.graphs
        return {
            "applied": bool(self.apply),
            "actions": actions,
            "merged_count": sum(1 for item in actions if item["action"] == "merged"),
            "renamed_count": sum(1 for item in actions if item["action"] == "renamed"),
            "skipped_count": sum(1 for item in actions if item["action"].startswith("skipped")),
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
            **self.settled,
            "alias_count": len(self.fold.aliases),
            "archive_dir": str(self.fold.archive_dir) if self.apply and actions else None,
            "prune_archive_dir": orphans.archive_dir_report(self.apply),
            "unplaced_archive_dir": unplaced.archive_dir_report(self.apply),
            "graph_prune_archive_dir": graphs["archive_dir"],
            "remaining_instance_ids": sorted(self.fold.by_id.keys()),
        }


def reconcile_persona_instances(*, apply: bool = True, event_log: EventLog | None = None) -> dict[str, Any]:
    """Collapse legacy-id persona-instance rows onto their canonical channel.

    For every live row whose id is not canonical: when the canonical row also
    exists, the newer conversational surface (session/display/profile) is
    kept on the canonical row and the legacy row is archived; when it does
    not, the row is rewritten under its canonical id. Legacy files are moved
    to ``persona_instances_archive/<ts>/`` — never deleted — and every
    action emits ``persona_instance.reconciled``. Aliases are recorded in the
    durable registry regardless, so the ``identity_map`` keeps resolving old
    ids in archived history. Running twice is a no-op the second time.

    The phases run in order: (0) stored ``task_bound`` retirement, (1) legacy-id fold, (2) orphan / legacy-role
    prune, (2b) unplaced-instance prune, (3) missing steering-parent repair,
    (4) missing chat-session-binding repair, (5) owner-less flow-graph prune, (6) retired (the canonical
    scope-pointer clear), (7) the hidden copies settled: adopted into the Default workspace, archived, or held.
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

    Phase 5 is the last row-reading phase by referential ordering before phase 7,
    which settles the hidden copies over the rows that survived. Phases 0-2 are
    the only phases that add or remove rows and phases 3-4 only repair pointers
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
    fold = _fold_legacy_ids(store, apply)
    surviving = store.list_all()
    surviving_by_id = {instance.id: instance for instance in surviving}
    orphans = _prune_orphans(store, surviving, surviving_by_id, fold.by_id, apply)
    unplaced, unplaced_skipped = _prune_unplaced(
        store, surviving, surviving_by_id, fold.by_id, _ids_of(orphans.pruned), apply
    )
    steering = store.repair_missing_steering_references(apply=apply)
    bindings = store.repair_missing_chat_session_bindings(apply=apply)
    departed = _ids_of(orphans.pruned) | _ids_of(unplaced.pruned) | _ids_of(task_bound["archived"])
    graphs = prune_owner_less_flow_graphs(
        store=store, live_instance_ids=_final_live_ids(surviving, fold, departed), apply=apply
    )
    leaving = frozenset(_ids_of(fold.moved(), "from_id") | departed)
    settled = _settle_hidden_copies(store, apply, leaving, fold.by_id)
    return _Run(
        apply=apply, task_bound=task_bound, fold=fold, orphans=orphans, unplaced=unplaced,
        unplaced_skipped=unplaced_skipped, steering=steering, bindings=bindings,
        graphs=graphs, settled=settled,
    ).report()


__all__ = [
    "duplicate_persona_instance_groups",
    "identity_aliases_for_rows",
    "load_persona_instance_aliases",
    "reconcile_persona_instances",
]
