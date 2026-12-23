"""``harness gateway peers revoke`` / ``runtime.gateway.peers.revoke``: refuse a paired install from here on."""

from __future__ import annotations

from typing import Any

from .refusals import refused, store_refusal, store_write_refusal

__layer__ = "lanes"


def gateway_peers_revoke(*, peer_install_id: Any, dry_run: bool = False, no_announce: bool = False) -> dict[str, Any]:
    """Refuse ``peer_install_id`` from here on: the verb's ``gateway_peer`` envelope.

    Its open lines close with it (``removal.remove_peer``), and — the fact that
    distinguishes this from ``devices revoke`` — it is ONE-SIDED.
    A peer edge holds a credential at both ends, so revoking here stops that
    install from reaching this one and does nothing to the row it keeps about us.
    The ack says so rather than leaving an operator to assume symmetry: a
    revocation that reached across the wire would be one install writing into
    another's credential store, which is the authority R5 says an install never
    has over another.

    **S2c adds a courtesy and not an authority, and the distinction is the whole
    of it.** Before the local write, this verb tells the peer ``revoked_you``
    through ``peer.announce`` — a write into the far install's own CACHE, which
    that install applies to its own row under its own rules and which gates
    nothing there. It is still not a revocation reaching across the wire: the
    far side's credential for us is untouched and its operator's decision is
    untouched; all it learns is that ours changed. What it buys is that the news
    arrives in seconds rather than at that install's next call — which, for an
    agent mid-conversation, is the difference between a refusal and a message
    written to nobody.

    An install nobody paired is ``not_found`` (raised as :class:`GatewayVerbRefused`).
    """

    from agent_runtime.install_roots import attach_root_observability, roots
    from agent_runtime.vocabulary import object_envelope

    from ..gateway_peers import lookup_peer, peer_store_path
    from ..removal import remove_peer
    from ..serve_gateway_auth import StoreRefusal

    peer_install_id = str(peer_install_id or "").strip()
    if bool(dry_run):
        record = lookup_peer(roots.store_root(), peer_install_id)
        if record is None:
            raise refused("not_found", "unknown_peer", f"no install {peer_install_id!r} is paired with this root")
        row = record.payload()
        # What the WRITE would land, not what is there now.
        row["revoked"] = True
        # A preview sends nothing over the wire: a dry run that announced would
        # have told the far install about a revocation that never happened.
        row["announced"] = False
        envelope = attach_root_observability(object_envelope("gateway_peer", row))
        envelope["dry_run"] = True
        return envelope

    # **Announce BEFORE the local write** (R-S2-15), and the order is
    # load-bearing rather than tidy. The announce is a CALL to the peer, and a
    # peer we have already revoked would be refused at our own door on the way
    # back — so announcing first means the far install learns it was cut while
    # the edge still works, and announcing after would mean the news went out
    # over a connection this install had just closed to it.
    #
    # A failed announce never blocks the revoke. That is the whole posture: the
    # push makes the news arrive in seconds, and nothing depends on it arriving
    # — the far side still learns at its next dial's refusal, exactly as it did
    # before this edge existed. The ack says which of the two happened.
    announced = False
    if not bool(no_announce):
        from ..gateway_announce import announce_to_peers

        receipts = announce_to_peers(
            roots.store_root(),
            {"revoked_you": True},
            only=[peer_install_id],
        )
        announced = any(receipt.ok for receipt in receipts)

    peers = peer_store_path(roots.store_root())
    try:
        outcome = remove_peer(roots.store_root(), peer_install_id, announced=announced)
    except OSError as exc:
        # ``revoke_peer`` catches OSError around its own locked write and
        # returns a refusal; the event append it runs AFTER releasing the lock
        # is outside that span. Both doors, one answer (R-D14).
        raise store_write_refusal(exc, store_path=peers) from exc
    if isinstance(outcome, StoreRefusal):
        raise store_refusal(outcome, store_path=peers)
    row = outcome.record.payload()
    row["takes_effect"] = "at_once"
    row["closed"] = outcome.closed
    row["scope"] = "this_install_only"
    # Whether the other machine was TOLD, not whether we tried. An operator who
    # believes a revocation was heard when it was not is the gap this closes.
    row["announced"] = announced
    row["note"] = (
        f"{peer_install_id} can no longer reach this install. Its own store "
        "still holds a row for this one — run `harness gateway peers revoke` "
        "over there to cut the edge in both directions."
        + (
            ""
            if announced
            else " It was NOT reachable to be told, so it will discover this at "
            "its next call."
        )
    )
    return attach_root_observability(object_envelope("gateway_peer", row))
