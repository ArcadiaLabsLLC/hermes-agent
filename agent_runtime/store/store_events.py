"""The one way a store appends its DOMAIN event (program rule 15).

Every store that writes a file also appends a typed ``EventLog`` event for the
mutation — the standing store rule: an event-less write is invisible to the
watermark-gated snapshot/serve pipeline. The append itself is best-effort BY
CONTRACT: the file write has already happened, so a failed append is logged and
swallowed rather than turned into a failed write the caller would retry.

Callers: ``office_store`` (through ``OfficeStore._emit``, which adds the
gesture token first), ``store`` (every workspace / realm / persona write),
``board_store`` (``BoardStore._emit``), ``dispatch_store`` (``db._emit``,
over a fresh ``EventLog()``) and ``gateway_peers`` (``_emit_peer_event``, with its
nullable keys in ``keep_none``). ``serve``'s ``_emit`` is a FRAME
writer, not this — it is named here so nobody folds it.

A store event is also told to the listeners registered with :func:`add_store_event_listener`
(``agent_runtime.serve.socket.list_changes``: the push that says a workspace or realm list moved, row
RT-PKG-ETERNIA-HEARS-WHEN-THE-WORKSPACES-OR-REALMS-CHANGE-WITHOUT-THE-FRAME; the work feature's brain-path
list). The listeners belong to the serve scope bound where they were added (:mod:`agent_runtime.store.owner`,
owner 2026-12-20 option B): a serve hears only its own writes, and outside a serve a listener is not kept and a
write tells nobody. The stores call DOWN into the list; a listener's failure is logged and never the write's. :func:`announce_store_change` tells the same
listeners of a write that keeps no event of its own (a folder slot bound or declared, a workspace's files removed),
so a feature above the writer (the work feature's brain-path list) hears it without the writer calling up.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from hermes_time import now

from agent_runtime.store.events import EventLog
from agent_runtime.store.owner import StoreListener, store_owner
from agent_runtime.vocabulary import Event

__layer__ = "stores"

__all__ = ["add_store_event_listener", "announce_store_change", "emit_store_event"]

def add_store_event_listener(listener: StoreListener) -> bool:
    """Tell ``listener`` of every store write in the serve bound now; whether it was kept (``False`` outside a
    serve, where nothing hears a write). Kept once per serve."""

    owner = store_owner()
    if owner is None:
        return False
    owner.add_listener(listener)
    return True


def _listeners() -> tuple[StoreListener, ...]:
    owner = store_owner()
    return () if owner is None else owner.listeners()


def emit_store_event(
    event_log: EventLog,
    event_type: str,
    payload: Mapping[str, Any],
    *,
    domain: str,
    keep_none: frozenset[str] = frozenset(),
) -> None:
    """Append ``event_type`` with ``payload`` minus its ``None`` fields; never raises.

    ``None`` is filtered, not written, so a field that is absent for this event
    keeps the payload byte-identical to an event that never had the key. The one
    exception is a key the event's schema declares NULLABLE, named in
    ``keep_none``: there ``None`` is a value ("not unreachable"), so it is written
    (owner 2026-09-29, the ``gateway.peer.reachability`` fold).
    ``domain`` names the store in the warning a failed append leaves behind.
    """

    try:
        body = {key: value for key, value in payload.items() if value is not None or key in keep_none}
        event_log.append(Event(now(), event_type, None, None, None, body))
    except Exception:
        logging.getLogger(__name__).warning(
            "%s event append failed: %s", domain, event_type, exc_info=True
        )
        return
    for listener in _listeners():
        try:
            # MUTATION: skip this and test_a_workspace_or_realm_write_pushes_a_notice_naming_its_list reddens.
            listener(event_type, body)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logging.getLogger(__name__).warning("store event listener failed for %s", event_type, exc_info=True)


def announce_store_change(event_type: str, payload: Mapping[str, Any] | None = None) -> None:
    """Tell the store listeners of a write that appends no event; never raises. A notification, not a mutation
    record: nothing reaches the event log, and a listener's failure is logged and never the write's."""

    body = dict(payload or {})
    for listener in _listeners():
        try:
            listener(event_type, body)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logging.getLogger(__name__).warning("store change listener failed for %s", event_type, exc_info=True)
