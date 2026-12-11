"""The realm ledger rules: workspace lifts, the settled-first bound
(``prune_settled_ledger``), the ONE ledger-stamp reader (``ledger_time``), the
cap, the agent selection normalizer and the one skill-slug shape check
(``validate_skill_slug``, which every skill write uses). Pure over ``models``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone, UTC
from typing import Any, TypeVar

from hermes_time import now

from agent_runtime.vocabulary import Realm, WorkspaceLift
from agent_runtime.vocabulary import safe_id
from agent_runtime.install_roots import is_windows_reserved_component

__layer__ = "policy"

T = TypeVar("T")


# Bound on Realm.deleted_workspace_ids — the workspace-delete resurrection
# guard. Oldest entries fall off first; by then every member has long since
# pulled the tombstone (the bounded-ledger idiom shared with the board/office
# archived ledgers).
DELETED_WORKSPACE_LEDGER_CAP = 500


# One slug component: 1..120 chars from the same safe alphabet the realm-sync
# path hygiene allows. A category slug is exactly two such components joined by
# a single ``/`` (multi-level nesting is out of scope — design §"Out of scope").
_SLUG_COMPONENT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")


def validate_skill_slug(skill: str) -> str | None:
    """Return an error reason string when ``skill`` is not a safe canonical slug.

    Accepts at most one ``/`` (category form). Every component must match
    :data:`_SLUG_COMPONENT_RE`, must not be ``.``/``..`` and must not start with
    a dot (dot-leading components are how the excluded ``.realm_inbox`` /
    ``.provenance`` / ``.archive`` dirs are named — they can never be a promotion
    target), and must not resolve to a Windows reserved device name (``con``,
    ``nul``, ``com1`` … — including with an extension like ``con.md``). Traversal,
    absolute and drive-letter shapes are rejected as a side effect of the
    alphabet (no ``/`` inside a component, no ``\\``, no ``:``).
    """

    raw = str(skill or "").strip()
    if not raw:
        return "empty skill slug"
    if raw.startswith(("/", "\\")):
        return "absolute skill slug is not allowed"
    if ":" in raw:
        return "drive-letter / scheme in skill slug is not allowed"
    if "\\" in raw:
        return "backslash in skill slug is not allowed"
    parts = raw.split("/")
    if len(parts) > 2:
        return "multi-level (>1 category) skill nesting is not supported"
    for part in parts:
        if not part:
            return "empty slug component"
        if part in (".", ".."):
            return "traversal component in skill slug is not allowed"
        if part.startswith("."):
            return "dot-leading slug component is not allowed"
        if not _SLUG_COMPONENT_RE.match(part):
            return f"invalid slug component {part!r}"
        if is_windows_reserved_component(part):
            return f"reserved device name in skill slug component {part!r}"
    return None


def prune_settled_ledger(items: list[T], *, cap: int, settled: Callable[[Any], bool]) -> list[T]:
    """Bound a per-key state register, dropping SETTLED history first.

    ``items`` is oldest-first (the append order every ledger chokepoint keeps).
    A plain ``items[-cap:]`` would let restored — i.e. inert — entries push
    LIVE blocks off the front, which is the one eviction this ledger must never
    make: an evicted block is a resurrected workspace. So settled entries are
    dropped oldest-first until the list fits, and only then does the ordinary
    oldest-first bound apply.

    Shape-agnostic (``settled`` is supplied by the caller) because the same rule
    runs twice: over :class:`WorkspaceLift` records at the store chokepoints,
    and over raw JSON rows in ``realm_sync``'s pull-time union merge, which must
    stay tolerant of a peer's unparseable stamps. One rule, two shapes.
    """

    if cap <= 0 or len(items) <= cap:
        return list(items)
    over = len(items) - cap
    dropped: set[int] = set()
    for index, item in enumerate(items):
        if len(dropped) >= over:
            break
        if settled(item):
            dropped.add(index)
    kept = [item for index, item in enumerate(items) if index not in dropped]
    return kept[-cap:]


def workspace_lift_is_active(lift: Any) -> bool:
    """Is this lift marker the LATEST word about its workspace id?

    Shape-tolerant on purpose (record here, raw JSON row in the pull-time merge
    over a peer's bytes — the same "one rule, two shapes" split
    :func:`prune_settled_ledger` carries). A marker whose ``deleted_at`` is at
    least as new as its ``restored_at`` has been superseded by a re-delete; the
    tie resolves to the DELETE, matching the skill ledger's rule.
    """

    restored_at = lift.get("restored_at") if isinstance(lift, dict) else getattr(lift, "restored_at", None)
    deleted_at = lift.get("deleted_at") if isinstance(lift, dict) else getattr(lift, "deleted_at", None)
    restored_at = ledger_time(restored_at)
    if restored_at is None:
        return False
    deleted_at = ledger_time(deleted_at)
    return deleted_at is None or restored_at > deleted_at


def ledger_time(value: Any) -> datetime | None:
    """A ledger stamp as an aware datetime, or ``None`` when it will not parse.

    The ONE authority for reading a ledger stamp. ``realm_sync`` carried a
    byte-identical copy of this body under the name ``_ledger_time`` until
    2026-09-06, when ``test_duplicate_helper_bodies`` finally ran on CI and
    named the pair; ``realm_sync`` already imports from this module, so the
    lower layer is where the body belongs and the name went public with it.

    Deliberately tolerant, and deliberately NOT ``serde.from_jsonable``: at pull
    time this runs over a PEER's bytes, where an unparseable stamp must cost
    that one entry its rank in the merge and nothing more. A naive stamp is read
    as UTC — that is the only timezone any writer in this lane mints.
    """

    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _prune_workspace_lifts(entries: list[WorkspaceLift]) -> list[WorkspaceLift]:
    """The record-shaped bound. SUPERSEDED markers are the settled history here:
    a re-deleted id is back on ``deleted_workspace_ids``, so dropping its marker
    loses nothing, while dropping a LIVE lift would re-delete a live workspace."""

    return prune_settled_ledger(
        entries,
        cap=DELETED_WORKSPACE_LEDGER_CAP,
        settled=lambda entry: not workspace_lift_is_active(entry),
    )


def record_deleted_workspace(realm: Realm, workspace_id: str) -> None:
    """Take ``workspace_id`` out of the realm and put it on the delete ledger.

    The single write for "this workspace left this realm for every member":
    ``workspace_manage.remove_workspace`` (it is gone) and ``move_workspace_realm`` out of a
    server-bound realm (it lives in another realm now) both call it. Mutates
    ``realm`` IN MEMORY; the caller saves.

    Any lift marker for the id is SUPERSEDED rather than dropped. Dropping it
    would be an absence again, and a peer's surviving lift would then out-rank
    this fresh delete on the next pull. Stamping ``deleted_at`` makes "a fresh
    re-delete beats a stale lift" the same comparison as "a fresh lift beats a
    stale delete".
    """

    realm.workspace_ids = [wid for wid in (realm.workspace_ids or []) if wid != workspace_id]
    ledger = [wid for wid in (realm.deleted_workspace_ids or []) if wid != workspace_id]
    ledger.append(workspace_id)
    realm.deleted_workspace_ids = ledger[-DELETED_WORKSPACE_LEDGER_CAP:]
    realm.workspace_lifts = _prune_workspace_lifts(
        [
            (
                WorkspaceLift(workspace_id=lift.workspace_id, restored_at=lift.restored_at, deleted_at=now())
                if lift.workspace_id == workspace_id
                else lift
            )
            for lift in (getattr(realm, "workspace_lifts", None) or [])
        ]
    )


def lift_deleted_workspace(realm: Realm, workspace_id: str) -> bool:
    """Take ``workspace_id`` off the delete ledger AND say so to the peers.

    The single write chokepoint for a lift, and it exists because the local half
    alone is not a restore: removing the id is an absence, and RD-11's set-union
    merge reads an absence as "that member never heard about the delete", so the
    next pull from any peer still carrying the id undid the lift. The marker is
    the propagating half — a positive fact with a clock that can win the merge.

    Mutates ``realm`` IN MEMORY and reports whether anything changed, because
    both call sites (``default_scope``) batch several realm edits behind one
    ``realm_changed`` flag and a single save. Idempotent: an id already off the
    ledger with an active lift writes nothing; any other id is lifted (a marker
    with no ledger entry here still wins a peer's merge that carries one).
    """

    clean = str(workspace_id or "").strip()
    if not clean:
        return False
    ledger = list(realm.deleted_workspace_ids or [])
    lifts = list(getattr(realm, "workspace_lifts", None) or [])
    already = any(lift.workspace_id == clean and workspace_lift_is_active(lift) for lift in lifts)
    if clean not in ledger and already:
        return False
    realm.deleted_workspace_ids = [item for item in ledger if item != clean]
    # One marker per id: a re-lift RE-STAMPS rather than appending, so the
    # register cannot hold two contradictory rows for one workspace.
    lifts = [lift for lift in lifts if lift.workspace_id != clean]
    lifts.append(WorkspaceLift(workspace_id=clean, restored_at=now()))
    realm.workspace_lifts = _prune_workspace_lifts(lifts)
    return True


def _normalize_agent_selection(selection: list[str] | None) -> list[str]:
    """Validate, dedupe, and sort Realm persona-definition ids.

    Persona ids use the store's canonical model-id grammar (including ``:``
    for profile-backed personas). Unknown ids are deliberately preserved: a
    different Realm member may own the definition locally, so filtering an
    unrelated save through this machine's catalog would corrupt Realm truth.
    Every malformed id is reported together and no partial write occurs.
    """
    cleaned: set[str] = set()
    rejected: list[str] = []
    for raw in selection or []:
        value = str(raw).strip()
        normalized = safe_id(value)
        if not value or normalized is None or value != normalized:
            rejected.append(value or repr(raw))
            continue
        cleaned.add(value)
    if rejected:
        raise ValueError(
            "malformed agent selection id(s): "
            + ", ".join(repr(value) for value in sorted(set(rejected)))
        )
    return sorted(cleaned)
