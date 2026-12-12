"""The far-machine reads: a paired machine's thread, a paired machine's cached agents, and ``agent_chat_installs``."""

from __future__ import annotations

import json

from agent_runtime.running_work.dispatch.agent_chat.lane import _bounded_limit, refusal_json, scope_off

__layer__ = "lanes"


def _remote_thread_read(peer, *, session_id, limit):
    """:func:`agent_chat_open` for an agent on a paired machine (*peer*, a routed ``PeerTarget``)."""

    if not str(session_id or "").strip():
        # There is no shared default thread across machines: the far default is that serve's most recent
        # thread with ANYBODY, so the thread must be named (the dispatch delivery printed it).
        return refusal_json(
            f"{peer.address} is on another machine, and there is no shared default "
            "thread across machines. Name the thread: pass session_id — the "
            "session_id your dispatch delivery reported as 'Their thread'.",
            error_kind="remote_session_required",
            target_persona=peer.address,
        )

    from agent_runtime.devices import peer_store_root
    from agent_runtime.running_work.dispatch.agent_chat_remote import call_peer_method

    outcome = call_peer_method(
        peer_store_root(),
        peer.install_id,
        "peer.thread.read",
        {
            "target": peer.target,
            "session_id": str(session_id).strip(),
            # Coerced here: the far handler fences ``limit`` as an int (and clamps it to 1..40).
            "limit": _bounded_limit(limit),
        },
    )
    refusal = outcome.get("refusal")
    if refusal:
        return refusal_json(
            str(refusal.get("message") or refusal.get("reason")),
            error_kind=str(refusal.get("reason")),
            target_persona=peer.address,
        )
    result = dict(outcome.get("result") or {})
    result["install"] = {"install_id": peer.install_id, "display_name": peer.display_name}
    # The address the caller named, never a bare id that would resolve on this machine.
    result["target_persona"] = peer.address
    return json.dumps(result, default=str)


def _peer_owns(row, *, machine_id, namespace):
    """Is *row* one of the peer's OWN agents: its address names that peer's machine, our namespace, its handle?

    The trust check of plan ``agent-request-runs-on-its-targets-own-serve-2026-12-04.md`` D3. The far serve
    stamps each roster row's address itself, so a row is the peer's claim; the pairing bound the peer's machine
    (``PeerRecord.machine_id``) and every hello checks it shares our namespace, so a row naming any other machine
    or namespace is a peer offering agents it does not host, and is dropped. Fails closed: no bound machine, no
    namespace here, or an address that will not parse drops the row.
    """

    from agent_runtime.vocabulary import AddressError, Kind, parse

    handle = str(row.get("handle") or "")
    if not (machine_id and namespace and handle):
        return False
    try:
        address = parse(str(row.get("address") or ""))
    except AddressError:
        return False
    return [(segment.kind, segment.id) for segment in address.segments] == [
        (Kind.MACHINE, machine_id),
        (Kind.NAMESPACE, namespace),
        (Kind.PERSONA_INSTANCE, handle),
    ]


def machine_block(peer):
    """Which paired machine a far row lives on, as every far read names it."""

    record, cache = peer.record, peer.cache
    return {
        "machine_id": record.machine_id,
        "install_id": record.peer_install_id,
        "display_name": (cache.announced_display_name if cache is not None else None)
        or record.display_name,
        "reachability": cache.reachability if cache is not None else "unknown",
    }


def far_agent_rows(peer, rows, *, wanted=""):
    """A paired machine's roster rows as threads rows, its forged rows dropped. ``(rows, dropped)``.

    The local threads-row shape plus where the agent lives: ``address`` (the far serve's own stamp, checked by
    :func:`_peer_owns`), ``here: false`` and the ``machine`` block. ``address`` is the field a send names: a
    far row carries no ``handle``, because a bare handle resolves on this machine only and the same id may name
    an agent here too. ``has_thread`` is ``null`` because this install does not know.
    """

    from agent_runtime.vocabulary import Kind
    from agent_runtime.install_roots import here

    root = here()
    namespace = root.get(Kind.NAMESPACE) if root is not None else None
    machine = machine_block(peer)
    kept, dropped = [], 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        # MUTATION: keep every row here and test_a_far_row_naming_another_machine_or_namespace_is_dropped reddens.
        if not _peer_owns(row, machine_id=peer.record.machine_id, namespace=namespace):
            dropped += 1
            continue
        handle = str(row.get("handle") or "")
        persona = str(row.get("persona_id") or "")
        if wanted and wanted not in {handle, persona}:
            continue
        kept.append(
            {
                "persona_id": persona,
                "persona_instance_id": handle,
                "display_name": row.get("label") or handle,
                "has_thread": None,
                "last_activity": row.get("last_turn_at"),
                "address": row["address"],
                "here": False,
                "machine": machine,
            }
        )
    return kept, dropped


def machine_threads(machine, *, persona_id=None):
    """``agent_chat_threads(machine=…)``: the CACHED agents of one paired machine. Dials nothing.

    Only a usable peer of this install is listed (``resolve_install_ref``, the predicate every send reads), so
    a machine with no live edge of this account refuses ``machine_not_paired`` (or the edge's own revoked /
    expired / revoked-you reason). A fresh roster comes from ``agent_chat_installs(install=…)``.
    """

    from agent_runtime.devices import usable_peers
    from agent_runtime.devices import (
        REASON_MACHINE_NOT_PAIRED,
        REASON_UNKNOWN_INSTALL,
        TargetRefusal,
        peer_store_root,
        resolve_install_ref,
    )

    root = peer_store_root()
    wanted_machine = str(machine or "").strip()
    resolved = resolve_install_ref(root, wanted_machine)
    if isinstance(resolved, TargetRefusal):
        reason = (
            REASON_MACHINE_NOT_PAIRED
            if resolved.reason == REASON_UNKNOWN_INSTALL
            else resolved.reason
        )
        extra = {"candidates": list(resolved.candidates)} if resolved.candidates else {}
        return refusal_json(resolved.message, error_kind=reason, machine=wanted_machine, **extra)

    peer = next(
        (row for row in usable_peers(root) if row.peer_install_id == resolved.peer_install_id),
        None,
    )
    if peer is None:  # the edge went unusable between the two reads
        return refusal_json(
            f"{wanted_machine!r} is no longer a usable paired machine.",
            error_kind=REASON_MACHINE_NOT_PAIRED,
            machine=wanted_machine,
        )
    roster = peer.cache.roster if peer.cache is not None else None
    roster = roster if isinstance(roster, dict) else {}
    wanted = str(persona_id or "").strip().lstrip("@")
    threads, dropped = far_agent_rows(peer, roster.get("rows") or [], wanted=wanted)
    answer = {
        "ok": True,
        "count": len(threads),
        "machine": machine_block(peer),
        "roster_cached_at": roster.get("fetched_at"),
        "workspace_id": roster.get("workspace_id"),
        "dropped": dropped,
        "threads": threads,
    }
    if not roster:
        answer["next_expected"] = (
            f"no roster of {peer.ref} is cached yet: agent_chat_installs(install={peer.peer_install_id!r}) "
            "fetches it once."
        )
    return json.dumps(answer, default=str)


def agent_chat_installs(*, install=None, requested_by_session=None):
    """Which other machines this install can reach, and optionally who is on one.

    ``requested_by_session`` is accepted and NOT used, deliberately: every
    handler in this module takes it (the registry threads it in from
    ``kw["session_id"]``), and a directory of MACHINES has no sender scope to
    narrow — the peers of an install are the same set whoever asks. Dropping the
    parameter would make this the one tool whose registration reads differently
    for a reason nobody could see from the call site.

    Two shapes from one verb, and the split is the network cost: with no
    ``install`` it reads THIS install's own two files and DIALS NOTHING; with
    one, it makes exactly one call to that machine and caches what comes back.
    An operator (or an agent) orienting itself should not have to spend a round
    trip per paired machine to find out which ones are worth addressing.

    The rows are ``usable_peers`` verbatim — the SAME predicate the resolver
    reads — so every install listed here is one a send would resolve, and every
    paired install NOT listed is one a send would refuse. A directory that
    offered an edge the resolver had written off would be a list an agent
    learns to distrust.
    """

    if scope_off():
        return refusal_json(
            "agent_chat is disabled on this runtime (HERMES_AGENT_CHAT_SCOPE=off). "
            "Tell the operator instead of retrying."
        )

    from agent_runtime.devices import usable_peers
    from agent_runtime.devices import peer_store_root

    root = peer_store_root()

    wanted = str(install or "").strip()
    if wanted:
        return _install_roster(root, wanted)

    try:
        peers = usable_peers(root)
    except Exception as exc:  # pragma: no cover - defensive; an unreadable store
        return refusal_json(
            f"this install's peer store could not be read ({type(exc).__name__}), "
            "so no other install can be named.",
            error_kind="peer_store_unreadable",
        )

    installs = []
    for peer in peers:
        cache = peer.cache
        installs.append(
            {
                # A display name when it is unique, otherwise the id: a value
                # ``agent_chat_threads(machine=…)`` resolves, never one refused as ambiguous.
                "ref": peer.ref,
                "install_id": peer.record.peer_install_id,
                # The address's ``machine:`` segment: ``agent_chat_threads(machine=…)`` takes it.
                "machine_id": peer.record.machine_id,
                "display_name": (
                    (cache.announced_display_name if cache is not None else None)
                    or peer.record.display_name
                ),
                "endpoints_count": len(peer.record.endpoints),
                "approved_at": peer.record.approved_at,
                "expires_at": peer.record.expires_at,
                "reachability": cache.reachability if cache is not None else "unknown",
                "last_seen": cache.last_seen if cache is not None else None,
                "roster_cached_at": (
                    (cache.roster or {}).get("fetched_at")
                    if cache is not None and isinstance(cache.roster, dict)
                    else None
                ),
            }
        )
    return json.dumps(
        {"ok": True, "count": len(installs), "installs": installs}, default=str
    )


def _install_roster(root, install_ref: str):
    """One machine's roster of addressable agents, fetched once and cached; its forged rows dropped."""

    from agent_runtime.devices import cache_peer_roster, usable_peers
    from agent_runtime.devices import TargetRefusal, resolve_install_ref
    from agent_runtime.running_work.dispatch.agent_chat_remote import call_peer_method

    resolved = resolve_install_ref(root, install_ref)
    if isinstance(resolved, TargetRefusal):
        extra = {"candidates": list(resolved.candidates)} if resolved.candidates else {}
        return refusal_json(resolved.message, error_kind=resolved.reason, **extra)

    outcome = call_peer_method(
        root, resolved.peer_install_id, "peer.roster.list", {}
    )
    refusal = outcome.get("refusal")
    if refusal:
        return refusal_json(
            str(refusal.get("message") or refusal.get("reason")),
            error_kind=str(refusal.get("reason")),
        )
    result = outcome.get("result") or {}
    rows = [row for row in (result.get("rows") or []) if isinstance(row, dict)]
    try:
        cache_peer_roster(
            root,
            resolved.peer_install_id,
            workspace_id=result.get("workspace_id"),
            rows=rows,
        )
    except Exception:  # pragma: no cover - bookkeeping is never the work
        pass
    peer = next(
        (row for row in usable_peers(root) if row.peer_install_id == resolved.peer_install_id),
        None,
    )
    roster, dropped = far_agent_rows(peer, rows) if peer is not None else ([], len(rows))
    return json.dumps(
        {
            "ok": True,
            "install": {
                "install_id": resolved.peer_install_id,
                "display_name": resolved.display_name,
            },
            "workspace_id": result.get("workspace_id"),
            "count": len(roster),
            "dropped": dropped,
            "truncated": bool(result.get("truncated")),
            # The same rows ``agent_chat_threads(machine=…)`` lists from the cache.
            "roster": roster,
        },
        default=str,
    )
