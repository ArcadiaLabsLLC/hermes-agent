"""Which persona-instance rows are orphans or ghosts of a placement, and which are held.

Pure rules, read by the reconciler's archive phases and the snapshot's parity
warnings alike, so both lanes classify a row the same way:

- :func:`backed_persona_identity` — the persona ids and profile names a row can back onto.
- :func:`classify_orphan_persona_instances` — rows whose backing is gone or whose role is retired.
- :func:`classify_unplaced_persona_instances` — rows whose only office placement was archived.
- :func:`office_placement_evidence` / :func:`actor_bound_instance_id` — the office evidence
  the unplaced classifier runs on.

A candidate is HELD (surfaced for accounting, never reaped) by one rule set,
:func:`held_reason_for`.
"""

from __future__ import annotations

from datetime import datetime, UTC
from pathlib import Path
from typing import Any

from agent_runtime.office import read_actor_dir
from agent_runtime.vocabulary import PROFILE_PERSONA_PREFIX, is_profile_persona
from agent_runtime.agents.identity.persona_lifecycle import is_runtime_persona
from agent_runtime.agents.identity.persona_assignments import canonical_persona_instance_id

__layer__ = "stores"

# Orphan-prune reasons (typed, single-sourced — no boolean soup). A row is prunable
# only when it is orphan-shaped AND carries none of the protections below.
PRUNE_REASON_NO_PROFILE = "orphan-no-profile"
PRUNE_REASON_LEGACY_ROLE = "legacy-role"
# A workspace-scoped instance whose office placement for that workspace is
# ARCHIVED and which holds no live placement anywhere. The operator ruling is
# that a placement IS its instance, so such a row is a GHOST: the character left
# the floor and the roster kept counting it. Measured 2026-09-11 —
# ``personainst_chara_a2_7b31d0e4`` sat ``state: idle`` in ``ws_default`` for a
# week after its actor was archived, and ``harness workspace list`` reported
# ``agents: 3`` against two drawn characters.
PRUNE_REASON_UNPLACED = "unplaced-instance"
# Held = orphan-shaped but protected from prune; surfaced for accounting, never reaped.
HELD_REASON_ACTIVE = "active-binding"
HELD_REASON_HEARTBEAT = "fresh-heartbeat"
HELD_REASON_RECENT = "recently-updated"

# Liveness grace windows. A genuine orphan tombstone is weeks stale; these only protect
# rows that are actively being written (races) from being reaped mid-flight.
_HEARTBEAT_FRESH_SECONDS = 24 * 3600
_UPDATED_MIN_AGE_SECONDS = 48 * 3600

_ACTIVITY_KEYS = ("active_run_id", "current_assignment_id", "current_task_id")


# --- backing ---------------------------------------------------------------


def _extract_field(item: Any, *keys: str) -> str | None:
    for key in keys:
        value = item.get(key) if isinstance(item, dict) else getattr(item, key, None)
        text = str(value or "").strip()
        if text:
            return text
    return None


def _stored_agents() -> list[Any]:
    try:
        from agent_runtime.agents.identity.agent_store import AgentStore

        return AgentStore().list_all()
    except Exception:
        return []


def backed_persona_identity(
    agents: Any = None,
    profile_names: Any = None,
) -> tuple[set[str], set[str]]:
    """The persona-id / profile-name universe that a persona instance can legitimately
    back onto: the persisted agent store (minus personas whose profile upstream has
    tombstoned) and live profile templates. Single-sourced
    so the reconcile and snapshot
    lanes classify orphans identically. ``agents`` accepts ``AgentPersona`` objects or
    snapshot agent-summary dicts; ``profile_names`` is the profile-template name list."""
    from agent_runtime.install_roots import profile_is_tombstoned

    persona_ids: set[str] = set()
    profile_set: set[str] = set()
    for agent in _stored_agents() if agents is None else agents or []:
        hp = _extract_field(agent, "hermes_profile")
        if hp and profile_is_tombstoned(hp):
            # Its profile was deleted (upstream's tombstone): the persona backs nothing,
            # so its placements classify ``orphan-no-profile`` and the reconcile /
            # snapshot lanes clear them (owner ruling 2026-09-24 (3), lane DOORS-A).
            continue
        pid = _extract_field(agent, "id", "persona_id")
        if pid:
            persona_ids.add(pid)
        if hp:
            profile_set.add(hp)
    profile_set.update(text for text in (str(name or "").strip() for name in profile_names or []) if text)
    return persona_ids, profile_set


def _row_is_backed(
    persona_id: str,
    profile_id: str | None,
    backed_persona_ids: set[str],
    backed_profile_names: set[str],
) -> bool:
    pid = (persona_id or "").strip()
    if pid and pid in backed_persona_ids:
        return True
    if is_profile_persona(pid):
        name = pid.removeprefix(PROFILE_PERSONA_PREFIX).strip()
        if name and name in backed_profile_names:
            return True
    prof = (profile_id or "").strip()
    return bool(prof and prof in backed_profile_names)


# --- row reading -----------------------------------------------------------


def recency(value: datetime | None) -> datetime:
    """[value] as an aware UTC datetime for ordering; ``None`` sorts first."""
    if value is None:
        return datetime.min.replace(tzinfo=UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _within(current: datetime, ts: datetime | None, seconds: float) -> bool:
    if ts is None:
        return False
    delta = (recency(current) - recency(ts)).total_seconds()
    return 0 <= delta < seconds


def _as_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _isoformat(value: Any) -> str | None:
    dt = _as_datetime(value)
    return dt.isoformat() if dt is not None else None


def _row_get(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return value
    return None


def _row_text(row: dict[str, Any], *keys: str) -> str:
    return str(_row_get(row, *keys) or "").strip()


def _candidate_rows(rows: list[dict[str, Any]] | None):
    """(row, instance id) for every dict row that names an instance."""
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        instance_id = _row_text(row, "persona_instance_id", "id")
        if instance_id:
            yield row, instance_id


# --- the held rules --------------------------------------------------------


def held_reason_for(
    row: dict[str, Any],
    *,
    current: datetime,
    heartbeat_fresh_seconds: float,
    updated_min_age_seconds: float,
    allow_recent_hold: bool,
) -> str | None:
    """THE held rules, once, for every prune classifier in this module.

    A candidate row is HELD — surfaced for accounting, never reaped — when it
    shows live activity (a mission-shaped row's ``current_task_id`` included) or has a
    fresh heartbeat; ``task_bound`` mode alone is no hold (RT-TASK-BOUND-VOCABULARY). ``allow_recent_hold`` adds the min-age grace, which is what
    protects a row that is actively being written from being reaped mid-flight.

    It lives here rather than inline because the unplaced-instance classifier
    needs the identical protections and a second copy could quietly lose one.
    The one that would matter most is the last: an operator who removes a
    placement and keeps chatting to the agent in the same minute must get the
    row held, not pruned.

    S70 (contract 54) dropped the ``current_work_assignment_id`` /
    ``attached_task_id`` wire aliases, so those two slots could no longer be
    reached from either caller: ``reconcile_persona_instances`` passes
    ``to_jsonable`` STORE rows (canonical names only) and ``snapshot.py`` passes
    wire rows that no longer carry the aliases. Both aliases always held the same
    value as the canonical key beside them, so the held/prunable verdict is
    unchanged — that dropped unreachable keys, not a safety belt.
    """

    if any(_row_text(row, key) for key in _ACTIVITY_KEYS):
        return HELD_REASON_ACTIVE
    if _within(current, _as_datetime(_row_get(row, "last_heartbeat_at")), heartbeat_fresh_seconds):
        return HELD_REASON_HEARTBEAT
    if allow_recent_hold and _within(current, _as_datetime(_row_get(row, "updated_at")), updated_min_age_seconds):
        return HELD_REASON_RECENT
    return None


def _sort_candidate(entry: dict[str, Any], held_reason: str | None, prune_reason: str,
                    prunable: list[dict[str, Any]], held: list[dict[str, Any]]) -> None:
    if held_reason is not None:
        held.append({**entry, "reason": held_reason})
    else:
        prunable.append({**entry, "reason": prune_reason})


# --- unplaced instances ----------------------------------------------------


def _id_set(values: Any) -> set[str]:
    return {str(value).strip() for value in (values or ()) if str(value).strip()}


def classify_unplaced_persona_instances(
    rows: list[dict[str, Any]] | None,
    *,
    live_placement_instance_ids: Any,
    archived_placement_instance_ids_by_workspace: dict[str, Any] | None,
    now: datetime | None = None,
    heartbeat_fresh_seconds: float = _HEARTBEAT_FRESH_SECONDS,
    updated_min_age_seconds: float = _UPDATED_MIN_AGE_SECONDS,
) -> dict[str, list[dict[str, Any]]]:
    """Pure classifier: which workspace-scoped rows are GHOSTS of a placement
    that has left the floor.

    A row is an *unplaced candidate* when ALL of the following hold:

    1. it names a ``workspace_id`` — a runtime-global row (a held hidden copy,
       a profile's own channel, a pre-pointer record) was never a placement in
       anybody's level;
    2. (retired with the canonical predicate, RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT: an
       adopted hidden copy is an ordinary placed instance with a desk, and is
       judged like one);
    3. an ARCHIVED office actor in that row's OWN workspace is bound to it —
       positive evidence that this instance WAS placed there. There is no
       id-shape question anywhere in this classifier, and that is deliberate:
       the launcher's archive lane spent 2026-08-30 to 09-11 asking an id's
       spelling whether an actor was placement-backed, and the answer was wrong
       for every instance minted by ``persona instance create``;
    4. NO live office actor anywhere is bound to it. "Anywhere" and not "in its
       own workspace": an instance re-placed into a second workspace is on a
       floor, and reaping it because its original placement was archived would
       delete a character the operator can see.

    A candidate is HELD by the same rules every other prune lane in this module
    honours -- see :func:`held_reason_for`. The min-age grace is IN FORCE here
    (``allow_recent_hold=True``), which is what keeps "removed the desk, still
    talking to the agent" from becoming a reap.

    ``archived_placement_instance_ids_by_workspace`` is ``None`` when the office
    store could not be enumerated completely. That is NOT an empty map: every
    verdict here depends on having seen the whole store, and a short read would
    answer "no live placement" for an instance that has one. ``None`` therefore
    classifies NOTHING and says so in ``skipped``.
    """

    from hermes_time import now as _clock

    if archived_placement_instance_ids_by_workspace is None:
        return {"prunable": [], "held": [], "skipped": [{"reason": "office_store_unreadable"}]}

    current = now or _clock()
    live_ids = _id_set(live_placement_instance_ids)
    archived_by_ws = {
        str(wsid).strip(): _id_set(values)
        for wsid, values in archived_placement_instance_ids_by_workspace.items()
    }
    prunable: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []

    for row, instance_id in _candidate_rows(rows):
        workspace_id = _row_text(row, "workspace_id")
        if not workspace_id:
            continue
        persona_id = _row_text(row, "persona_id")
        canonical = canonical_persona_instance_id(instance_id, persona_id=persona_id) or instance_id
        if canonical in live_ids or canonical not in archived_by_ws.get(workspace_id, frozenset()):
            continue
        entry = {
            "persona_instance_id": instance_id,
            "persona_id": persona_id or None,
            "role": _row_text(row, "role") or None,
            "workspace_id": workspace_id,
            "updated_at": _isoformat(_row_get(row, "updated_at")),
        }
        held_reason = held_reason_for(
            row,
            current=current,
            heartbeat_fresh_seconds=heartbeat_fresh_seconds,
            updated_min_age_seconds=updated_min_age_seconds,
            allow_recent_hold=True,
        )
        _sort_candidate(entry, held_reason, PRUNE_REASON_UNPLACED, prunable, held)

    return {"prunable": prunable, "held": held, "skipped": []}


# --- orphans ---------------------------------------------------------------


def classify_orphan_persona_instances(
    rows: list[dict[str, Any]] | None,
    *,
    backed_persona_ids: Any,
    backed_profile_names: Any,
    now: datetime | None = None,
    profile_catalog_authoritative: bool = True,
    heartbeat_fresh_seconds: float = _HEARTBEAT_FRESH_SECONDS,
    updated_min_age_seconds: float = _UPDATED_MIN_AGE_SECONDS,
) -> dict[str, list[dict[str, Any]]]:
    """Pure classifier: split orphan-shaped persona-instance rows into ``prunable`` and
    ``held``, each entry carrying a typed ``reason``.

    A row is an *orphan candidate* when its backing persona/profile is absent from the
    backed universe (``orphan-no-profile``) OR its role/persona is mothballed
    (``legacy-role``). A real product agent (backed and not mothballed) is skipped
    entirely. A candidate is HELD (never pruned) when it shows any live activity or
    has a fresh heartbeat. The
    min-age grace protects ordinary orphans, but not a retired definition: the
    shared lifecycle predicate prevents that row from being rematerialized.

    ``profile_catalog_authoritative`` guards the ``profile_<name>`` lane: when the profile
    template catalog could not be positively enumerated (empty/failed read), a missing
    template is indistinguishable from an unreadable catalog, so ``profile_*`` rows are
    NEVER classified as ``orphan-no-profile`` — a blind catalog must not reap real
    profile channels. ``legacy-role`` and plain-id resolution are unaffected.
    """
    from hermes_time import now as _clock

    current = now or _clock()
    backed_ids = set(backed_persona_ids or ())
    backed_profiles = set(backed_profile_names or ())
    prunable: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []

    for row, instance_id in _candidate_rows(rows):
        persona_id = _row_text(row, "persona_id")
        role = _row_text(row, "role")
        profile_id = _row_text(row, "profile_id", "source_profile_id", "backing_profile") or None

        is_backed = _row_is_backed(persona_id, profile_id, backed_ids, backed_profiles)
        if not is_backed and is_profile_persona(persona_id) and not profile_catalog_authoritative:
            # Blind catalog: can't confirm the template is truly gone — never reap it.
            is_backed = True
        is_retired = not is_runtime_persona({"persona_id": persona_id, "role": role})
        if is_backed and not is_retired:
            continue  # real product agent — not an orphan, not even held

        entry = {
            "persona_instance_id": instance_id,
            "persona_id": persona_id or None,
            "role": role or None,
            "profile_id": profile_id,
            "updated_at": _isoformat(_row_get(row, "updated_at")),
        }
        held_reason = held_reason_for(
            row,
            current=current,
            heartbeat_fresh_seconds=heartbeat_fresh_seconds,
            updated_min_age_seconds=updated_min_age_seconds,
            allow_recent_hold=not is_retired,
        )
        prune_reason = PRUNE_REASON_LEGACY_ROLE if is_retired else PRUNE_REASON_NO_PROFILE
        _sort_candidate(entry, held_reason, prune_reason, prunable, held)

    return {"prunable": prunable, "held": held}


# --- office evidence -------------------------------------------------------


def actor_bound_instance_id(actor) -> str | None:
    """The canonical persona-instance id an office actor is bound to, or ``None``.

    The one derivation both evidence readers spend: the reconcile lane's
    :func:`office_placement_evidence` and the snapshot's office rows
    (``archived_placement_instance_ids``), so the parity warning and the prune it
    names cannot disagree about which instance a desk belonged to.
    """

    raw = str(getattr(actor, "persona_instance_id", "") or "").strip()
    if not raw:
        return None
    return canonical_persona_instance_id(raw, persona_id=actor.persona_id) or raw


def placed_persona_instance_ids(store_root: Path) -> list[str]:
    """Instance ids the office under ``store_root`` places live, read as ``OfficeStore`` reads it (a workspace
    is a directory holding ``office.json``; archived placements are not shown, so not counted)."""
    office = store_root / "office"
    placed: set[str] = set()
    for workspace in sorted(office.iterdir()) if office.is_dir() and not office.is_symlink() else []:
        for actor in read_actor_dir(workspace / "actors").actors if (workspace / "office.json").is_file() else []:
            bound = actor_bound_instance_id(actor)
            if bound:
                placed.add(bound)
    return sorted(placed)


def _bound_ids(actors) -> set[str]:
    return {bound for bound in (actor_bound_instance_id(actor) for actor in actors) if bound}


def office_placement_evidence(office_store) -> tuple[set[str] | None, dict[str, set[str]] | None]:
    """Which instances hold a LIVE office placement anywhere, and which hold an
    ARCHIVED one in each workspace.

    The evidence :func:`classify_unplaced_persona_instances` runs on, gathered
    once. Both halves come out of the same ``scan_actors`` chokepoint the
    snapshot and ``runtime.office.get`` read through, and the instance an actor
    is bound to is read through ``canonical_persona_instance_id`` — the single
    derivation — so a row stored under actor-token drift still matches the
    instance row it belongs to.

    Returns ``(None, None)`` the moment ANY workspace scan reports unreadable
    files, and that is the whole safety posture of this lane rather than an
    edge case. The classifier's central question is a NEGATIVE one — "no live
    placement anywhere" — and a negative computed over a short read is a false
    positive that archives a live agent's row. Refusing the whole phase costs
    the operator a repeat run once the file is fixed; a partial answer costs
    them an agent. Same rule ``archived_actor_keys_for_instance`` raises under,
    with the fail direction chosen the same way.
    """

    live: set[str] = set()
    archived_by_ws: dict[str, set[str]] = {}

    for wsid in office_store.list_workspaces():
        try:
            live_scan = office_store.scan_actors(wsid)
            full_scan = office_store.scan_actors(wsid, include_archived=True)
        except Exception:
            return None, None
        if live_scan.unreadable or full_scan.unreadable:
            return None, None
        live |= _bound_ids(live_scan.actors)
        # The archive-inclusive scan is the UNION of both directories, so an
        # actor whose key is live is a live one seen twice, never an archived
        # copy. Same discrimination ``archived_actor_keys_for_instance``
        # makes, and made the same way: by which DIRECTORY holds it.
        live_keys = {actor.actor_key for actor in live_scan.actors}
        archived_by_ws[wsid] = _bound_ids(actor for actor in full_scan.actors if actor.actor_key not in live_keys)

    return live, archived_by_ws


__all__ = [
    "HELD_REASON_ACTIVE",
    "HELD_REASON_HEARTBEAT",
    "HELD_REASON_RECENT",
    "PRUNE_REASON_LEGACY_ROLE",
    "PRUNE_REASON_NO_PROFILE",
    "PRUNE_REASON_UNPLACED",
    "actor_bound_instance_id",
    "backed_persona_identity",
    "classify_orphan_persona_instances",
    "classify_unplaced_persona_instances",
    "held_reason_for",
    "office_placement_evidence",
    "placed_persona_instance_ids",
    "recency",
]
