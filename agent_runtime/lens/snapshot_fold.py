"""The Lens FOLD: what Mission Control paints — open Episodes, latest value per
enabled feed, the watcher's state, and the exit door's newest receipt
(``last_receipt``, stage L2; ``None`` until the first Episode is admitted).

Manual ``docs/agent-runtime-harness/lens.md#store-sign-ins-and-calls`` (``snapshot_fold.py``). Read-only and
bounded; it never creates the store (a home with no Lens answers the empty fold).
A ``latest`` row carries its sealed feed's ``value_type`` when its number is not a plain one.
It carries numbers, typed reasons and identities only — never a source body,
header or credential. A ``missed`` Episode (W8) also carries ``offline``
``{from_ms, until_ms}``: the outage its deadline passed in, read back from the
recorded rows (``missed_deadlines.offline_interval``, the opening block's own
reader), or None when those rows are gone; every other Episode row is unchanged.

Carriage: served on the method lane as ``runtime.lens.fold`` AND as the push
lane snapshot's top-level ``lens`` section (``snapshot.sections``; owner ruling
2026-10-18).
"""

from __future__ import annotations

from typing import Any

from .missed_deadlines import offline_interval
from .rules import manifest_rule
from .store import LensStore
from .store_values import LensStoreError, MonitorState
from .store_decisions import open_episodes
from .store_scope import with_scope

__layer__ = "lanes"

MAXIMUM_OPEN_EPISODES = 32


def lens_fold(store: LensStore | None = None, *, workspace_id: str | None = None) -> dict[str, Any]:
    """The fold; only ``workspace_id``'s monitors, Episodes and receipts when it is given
    (``store_scope``). Every open Episode row carries ``workspace_id`` and ``orphan``."""

    from .poller import WATCHER

    store = store or LensStore()
    enabled = [row for row in store.monitors(states=(MonitorState.ENABLED,))
               if workspace_id is None or row["workspace_id"] == workspace_id]
    latest = []
    for row in enabled:
        for feed in row["sealed"]["manifest"]["feeds"] if row["sealed"] else []:
            value = store.latest(row["monitor_id"], feed["id"]) or {
                "monitor_id": row["monitor_id"], "feed_id": feed["id"], "sequence": None, "observed_ms": None,
                "value": None, "gap": True, "reason": "never_read", "http_status": None}
            # What the number means (a time, money in a currency); a plain number has no such key.
            latest.append({**value, "value_type": feed["value_type"]} if "value_type" in feed else value)
    return {
        "version": 1,
        "monitors_enabled": len(enabled),
        # Settled by the operator (``store_decisions``): off the fold, not crowded out by 32 newer ones.
        "open_episodes": with_scope(store, [_with_outage(store, row) for row in open_episodes(
            store, limit=MAXIMUM_OPEN_EPISODES, workspace_id=workspace_id)]),
        "latest": latest,
        "last_receipt": next(iter(store.receipts(limit=1, workspace_id=workspace_id)), None),
        "watcher": WATCHER.to_json(),
    }


def _with_outage(store: LensStore, row: dict[str, Any]) -> dict[str, Any]:
    """A ``missed`` row with its ``offline`` interval (see the module); any other row as stored."""

    deadline = row.get("missed_deadline_ms")
    if deadline is None:
        return row
    try:
        sealed = store.sealed(row["monitor_id"])
    except LensStoreError:  # an Episode outliving its monitor row still folds, with no outage
        sealed = None
    rule = None if sealed is None else manifest_rule(sealed.manifest(), row["rule_id"])
    interval = None if rule is None else offline_interval(store, row["monitor_id"], rule["feed_id"], deadline)
    return {**row, "offline": None if interval is None else {"from_ms": interval[0], "until_ms": interval[1]}}
