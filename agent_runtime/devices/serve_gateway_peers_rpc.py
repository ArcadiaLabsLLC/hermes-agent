"""The serve's peer-directory door for its OWN launcher (S2d, launcher S3-R13).

Three surfaces, all additive, all answerable only to this install's own console.
They exist because of one measured fact about the launcher's stream lane, and
the fact is worth stating before the code:

**The launcher's hermes stream carries no events.** Its hydrate core is
``agents, boards, offices, persona_instances, running_work, …`` and its fold
entities are ``persona_instance, incident, office_*, scope``; hermes reads
``event_log.tail(20)`` only for parity warnings. So the five ``gateway.peer.*``
contracts S2c registers are visible to a stream consumer, a snapshot and an
operator — and are invisible to a launcher, forever, no matter how many of them
are emitted. Canon 03 invariant 6 says where new server→client push goes
instead: **JSON-RPC notifications.** That is this module.

The shape is ``runtime.office.subscribe`` → ``runtime.office.patch``'s, which is
the proven one on this lane, minus the parts the office needs and this does not:
no watermark, no fold-entity negotiation, no re-baselining receipt. A peer
directory is small, bounded by the number of machines an operator has paired,
and every notification carries the WHOLE row it is about — so a client
re-renders from the payload and never fetches, and a dropped frame costs one
row's freshness until the next change rather than a resync.

Why the door is console-only, at a ``read`` tier
-------------------------------------------------

The tier answers *what strength of credential does this want* and the honest
answer is ``read``: it reads two files and mutates nothing. What it must ALSO
say is a KIND, and the tier vocabulary has no word for that — which is the exact
gap ``LOCAL_CONSOLE_METHODS`` was added for (WS4 / R-B). A paired console
DEVICE is a real caller with a real credential, and the peer directory names
other machines and the addresses they are reachable at; that is the operator's
own map of their network, and it belongs to the console sitting at the install,
not to every phone they ever paired. So both read surfaces declare ``read`` and
join ``LOCAL_CONSOLE_METHODS``, and the third — which DIALS on the caller's
behalf — declares ``console`` and joins it too.

What a launcher does with them
-------------------------------

``subscribe`` on greet, then re-render from each ``changed`` notification.
``roster`` is the fetch-through the launcher cannot perform itself: a
``peer.roster.list`` is a PEER method and a launcher holds a DEVICE credential,
so it asks its own hermes — which IS a peer of that install — to ask, and the
answer lands in ``peers_cache.json`` where the next ``changed`` frame carries
it. One directory, two readers.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from agent_runtime.serve_workspace_subscriptions import WorkspaceSubscriptions

from .gateway_peers.cache import unusable_reason
from .gateway_peers.events import add_peer_event_listener

__layer__ = "lanes"

__all__ = [
    "PEER_DIRECTORY_CHANGED_METHOD",
    "PEER_DIRECTORY_CONTRACT",
    "PEER_DIRECTORY_SUBSCRIPTIONS",
    "PEER_DIRECTORY_WATCH_KEY",
    "peer_directory_row",
    "peer_directory_rows",
    "read_peer_directory",
    "release_peer_directory",
    "subscribe_peer_directory",
]

#: This lane's own shape number, beside ``PEER_PING_CONTRACT``'s and for its
#: reason: it describes the subscribe result and the notification payload and
#: nothing else, so growing one of them does not tell every ``runtime.*`` client
#: that something moved.
PEER_DIRECTORY_CONTRACT = 1

#: The notification a subscriber receives. A constant because it is spelled in
#: three places — the fan-out, the tests, and the launcher's handler
#: registration — and a wire name spelled twice is a wire name that eventually
#: gets spelled differently once.
PEER_DIRECTORY_CHANGED_METHOD = "runtime.gateway.peers.changed"


def peer_directory_row(record: Any, cache: Any, *, usable_ref: str | None) -> dict:
    """ONE paired install, as the launcher may see it. Never a credential.

    Deliberately the SAME shape ``harness gateway peers list --json`` prints,
    because the launcher reads that shape already (it greets by running the CLI
    verb) and a push lane whose rows differed from the poll lane's would make
    every consumer branch on which door the row came through.

    The credential has no field here and none on ``PeerRecord`` either — the
    dataclass is what makes "the secret leaked into an operator surface"
    unrepresentable rather than merely unintended, and this function inherits
    that by building from it.
    """

    row = record.payload()
    row["cache"] = cache.payload() if cache is not None else None
    # The live stamp, from the file that owns it; the top-level key is the one Eternia reads.
    row["last_seen"] = cache.last_seen if cache is not None else None
    row["usable"] = usable_ref is not None
    row["ref"] = usable_ref
    row["unusable_reason"] = None if usable_ref is not None else unusable_reason(
        record, cache
    )
    return row


def peer_directory_rows(store_root: Any) -> list[dict]:
    """Every paired install, revoked and expired ones included, oldest first.

    Unusable rows are KEPT and shown, for ``list_peers``' reason: a directory
    that hid them would make "never paired" and "thrown out" the same answer,
    and the second is the one an operator auditing a decommissioned machine
    needs. ``usable`` and ``unusable_reason`` are what let a sheet group them.
    """

    from .gateway_peers.cache import read_peer_cache, usable_peers
    from .gateway_peers.records import list_peers

    cache = read_peer_cache(store_root)
    refs = {peer.record.peer_install_id: peer.ref for peer in usable_peers(store_root)}
    return [
        peer_directory_row(
            record,
            cache.get(record.peer_install_id),
            usable_ref=refs.get(record.peer_install_id),
        )
        for record in list_peers(store_root)
    ]



def read_peer_directory(store_root: Any) -> dict:
    """The directory as ``runtime.gateway.peers.list`` and ``.subscribe`` answer it.

    ``{contract, store_revision: [trust_ns, cache_ns], count, peers}``: the rows are
    :func:`peer_directory_rows`, the CLI verb's rows, and the revision is the store's.
    """

    from .gateway_peers.events import peer_store_revision

    rows = peer_directory_rows(store_root)
    return {
        "contract": PEER_DIRECTORY_CONTRACT,
        "store_revision": list(peer_store_revision(store_root)),
        "count": len(rows),
        "peers": rows,
    }

#: The one key every peer-directory subscription watches: an install has one directory, so the
#: shared per-workspace fan-out (``serve_workspace_subscriptions``) runs it under a fixed key, as the
#: Lens feed does. A notification carries the WHOLE row it is about, so a dropped frame costs one
#: row's freshness until that row next changes: no watermark, no sequence gate, no re-baseline.
PEER_DIRECTORY_WATCH_KEY = "peer_directory"

#: The process-global registry (a method handler has no server object to ask).
PEER_DIRECTORY_SUBSCRIPTIONS = WorkspaceSubscriptions(PEER_DIRECTORY_CHANGED_METHOD)


def subscribe_peer_directory(key: Any, emit: Callable[[dict], None] | None) -> bool:
    """Subscribe one connection. ``False`` when it has no push channel: refused, never registered and ignored."""

    # MUTATION: register under another key than publish_peer_event's and
    # test_a_sink_that_raises_is_dropped_and_never_fails_the_write (with five more) reddens.
    return PEER_DIRECTORY_SUBSCRIPTIONS.register(key, emit, PEER_DIRECTORY_WATCH_KEY)


def release_peer_directory(key: Any) -> None:
    """A connection left: drop its subscription, so the fan-out never writes to a dead socket."""

    PEER_DIRECTORY_SUBSCRIPTIONS.release(key)


def publish_peer_event(
    event_type: str, payload: dict[str, Any], *, store_root: Any = None
) -> None:
    """Turn one ``gateway.peer.*`` event into a ``changed`` notification.

    Wired into ``gateway_peers``' own emitter so the two lanes cannot disagree
    about WHEN something changed: the EventLog append and this push happen at
    the same call site, from the same process, for the same write. A second
    trigger — a file watcher, a poll, a hook on the store — would be a second
    opinion about the same fact, and the two would drift on exactly the writes
    that matter.

    The row is looked up FRESH rather than carried in the event payload, because
    the event payload is deliberately ids-and-counts only (no secret, no
    endpoint list, no roster body — it is a log). The notification is a
    different audience with a different rule: it goes to this install's own
    console, over a local socket, and its whole job is to spare that console a
    fetch.

    ``store_root`` is the root the write actually LANDED in, threaded from the
    writer rather than re-derived. Every function in ``gateway_peers`` takes its
    root as an input because several roots coexist on this machine, and a
    notification that resolved its own could describe a different store from the
    one that changed — the same class of bug the input rule exists to prevent.
    ``None`` falls back to the head home's root, which is the right answer for
    the one caller that has no root in hand (a serve reading its own directory).

    ``peer`` is ``null`` when the row is gone — which today only happens if
    something removed it out of band, since a revoke KEEPS the row. Modelled
    anyway so a client never has to distinguish "absent key" from "removed".
    """

    if not PEER_DIRECTORY_SUBSCRIPTIONS.has_subscribers():
        # Nothing to tell. Checked first so a runtime with no launcher attached
        # pays nothing at all for this lane — not a store read, not a lock.
        return
    peer_install_id = str(payload.get("peer_install_id") or "").strip()
    row = None
    revision: list[int] = []
    try:
        from .gateway_peers.cache import read_peer_cache, usable_peers
        from .gateway_peers.events import peer_store_revision
        from .gateway_peers.records import list_peers
        from .gateway_targets import peer_store_root

        root = Path(store_root) if store_root is not None else peer_store_root()
        revision = list(peer_store_revision(root))
        if peer_install_id:
            record = next(
                (
                    candidate
                    for candidate in list_peers(root)
                    if candidate.peer_install_id == peer_install_id
                ),
                None,
            )
            if record is not None:
                refs = {
                    peer.record.peer_install_id: peer.ref
                    for peer in usable_peers(root)
                }
                row = peer_directory_row(
                    record,
                    read_peer_cache(root).get(peer_install_id),
                    usable_ref=refs.get(peer_install_id),
                )
    except Exception:  # a notification is never the mutation
        row = None

    params: dict[str, Any] = {
        "contract": PEER_DIRECTORY_CONTRACT,
        "event": event_type,
        "peer_install_id": peer_install_id or None,
        "peer": row,
        "store_revision": revision,
    }
    grant_id = payload.get("grant_id")
    if grant_id:
        params["grant_id"] = str(grant_id)
    PEER_DIRECTORY_SUBSCRIPTIONS.publish(PEER_DIRECTORY_WATCH_KEY, params)


# The store calls DOWN into nothing: it keeps a listener list and this lane
# registers into it (lanes -> stores). Registered when this module loads, which
# is exactly the processes that can have a subscriber — the subscription
# registry above lives here — so a CLI write that never loads it notifies no
# one, as the store's old lazy import of this function did.
add_peer_event_listener(publish_peer_event)
