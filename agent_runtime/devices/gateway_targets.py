"""Which paired install a ref names: the peer-edge matcher every far read and the agent-request route share.

A ref is a paired install's id, the machine id its pairing bound (``PeerRecord.machine_id``) or its display
name; :func:`resolve_install_ref` matches it against this install's USABLE peers and names the reason from
the full list when nothing usable matches. It does not dial and does not authorize: a refusal here is always
deterministic (an unknown name, a revoked row, an ambiguous name), so no attempt is burned for an answer that
cannot change.

The ``@install/target`` grammar this module used to parse is gone (manual
``docs/agent-runtime-harness/05-chat-turn-lane.md`` § 1. A request from an agent): an agent request names its target
by the
address its lookup row carries, routed by :mod:`agent_runtime.agent_requests.agent_request_route`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .gateway_peers.models import (
    REASON_PEER_EXPIRED,
    REASON_PEER_REVOKED,
    REASON_PEER_REVOKED_YOU,
)

__layer__ = "stores"

__all__ = [
    "REASON_AMBIGUOUS_INSTALL",
    "REASON_MACHINE_NOT_PAIRED",
    "REASON_UNKNOWN_INSTALL",
    "TargetRefusal",
    "peer_store_root",
    "resolve_install_ref",
]

#: Deterministic refusal reasons. Values, not prose, because three surfaces
#: branch on them: the tool's typed refusal to the calling model, the dispatch
#: row's error text, and the acceptance test.
REASON_UNKNOWN_INSTALL = "unknown_peer_install"
REASON_AMBIGUOUS_INSTALL = "ambiguous_peer_install"
#: A lookup named a machine this install has no usable peer edge to (manual
#: ``docs/agent-runtime-harness/05-chat-turn-lane.md`` § 1. A request from an agent).
REASON_MACHINE_NOT_PAIRED = "machine_not_paired"


@dataclass(frozen=True, slots=True)
class TargetRefusal:
    """A deterministic no. ``reason`` is what a caller branches on."""

    reason: str
    message: str
    #: Present only for :data:`REASON_AMBIGUOUS_INSTALL` — the install ids that
    #: matched, so the calling agent can immediately retry against an exact one
    #: instead of guessing which of two identically-named machines was meant.
    candidates: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return False


def peer_store_root() -> Path:
    """The runtime root whose ``gateway/peers.json`` this install's edges live in.

    NOT ``paths.store_root()``, and the difference is the same one
    ``agent_runtime.install_roots.profile_home.get_hermes_background_work_home`` exists to name.
    ``resolve_runtime`` consults ``HERMES_HOME``'s ``config.yaml`` whenever
    ``HERMES_AGENT_RUNTIME_ROOT`` is unset, and ``persona_profile_context``
    flips ``HERMES_HOME`` PROCESS-GLOBALLY for the length of every persona turn
    — which is exactly when a cross-install send is made and exactly where the
    supervisor thread that later dials the peer is running. The ambient answer
    would therefore depend on which unrelated persona happened to be mid-turn,
    and on the launcher's own layout (``HERMES_HOME=profiles/<profile>`` with
    ``HERMES_HEAD_HOME=profiles/base``) those are different directories.

    A peer edge belongs to the INSTALL, not to a persona's profile, so the home
    that answers is the head one — the same precedence the background-work
    stores already use, reached through the same resolver rather than a second
    one. Both the send (which resolves the name) and the supervisor (which
    dials) call this, so they cannot read two different stores.
    """

    from agent_runtime.install_roots import get_hermes_background_work_home

    from agent_runtime.install_roots import resolve_runtime

    env = dict(os.environ)
    env["HERMES_HOME"] = str(get_hermes_background_work_home())
    return resolve_runtime(env).store_root


def resolve_install_ref(store_root: Path | str, install_ref: str):
    """Match one install REF — a display name or an install id — to a usable row.

    One matcher for ``agent_chat_installs``, ``agent_chat_threads(machine=…)`` and the agent-request
    route, so all three give one answer to "which machine is this".

    Returns a ``PeerRecord`` or a :class:`TargetRefusal`.

    **It matches against ``usable_peers`` and names the reason from the full
    list** (R-S2-16). The two halves are separate on purpose: what an address
    may RESOLVE to is the usable set, so no send can land on an edge the runtime
    has written off; but a refusal is allowed to know more than the resolver, so
    an operator whose message bounced learns *revoked*, *expired* or *they
    revoked you* instead of the flat "no such install" all three used to be.
    """

    from .gateway_peers.cache import usable_peers
    from .gateway_peers.records import list_peers

    root = Path(store_root)
    ref = str(install_ref or "").strip()
    try:
        usable = usable_peers(root)
    except Exception as exc:  # pragma: no cover - defensive; an unreadable store
        return TargetRefusal(
            REASON_UNKNOWN_INSTALL,
            f"this install's peer store could not be read ({type(exc).__name__}), "
            "so no cross-install target can be resolved.",
        )

    folded = ref.casefold()
    # A machine is named by its install id or the machine id its pairing bound
    # (``PeerRecord.machine_id``, the address's ``machine:`` segment), both unique.
    by_id = [
        row.record
        for row in usable
        if ref in {row.record.peer_install_id, row.record.machine_id}
    ]
    matches = by_id or [
        row.record
        for row in usable
        if (row.record.display_name or "").casefold() == folded
    ]
    if len(matches) > 1:
        return TargetRefusal(
            REASON_AMBIGUOUS_INSTALL,
            f"{len(matches)} paired installs are called {ref!r}. Address one by "
            "its install id instead of its name.",
            candidates=tuple(sorted(row.peer_install_id for row in matches)),
        )
    if matches:
        return matches[0]

    # Nothing usable matched. The FULL list is consulted only now, and only to
    # name the reason — an unusable row can explain a refusal and can never
    # satisfy an address.
    return _refuse_unmatched(root, ref, usable, list_peers(root))


def _refuse_unmatched(root, ref: str, usable, every_row):
    """Why nothing usable matched *ref*, in the operator's own vocabulary."""

    from .gateway_peers.cache import read_peer_cache

    folded = ref.casefold()
    unusable = [
        row
        for row in every_row
        if ref in {row.peer_install_id, row.machine_id}
        or (row.display_name or "").casefold() == folded
    ]
    if unusable:
        record = unusable[0]
        if record.revoked:
            return TargetRefusal(
                REASON_PEER_REVOKED,
                f"the edge to {record.display_name!r} ({record.peer_install_id}) is "
                "revoked at this install; an operator has to re-run the pairing "
                "ceremony at both machines before it can carry anything.",
            )
        if record.expired:
            return TargetRefusal(
                REASON_PEER_EXPIRED,
                f"the credential for {record.display_name!r} "
                f"({record.peer_install_id}) expired at {record.expires_at}; an "
                "operator introduces the two installs again to renew it.",
            )
        cached = read_peer_cache(root).get(record.peer_install_id)
        if cached is not None and cached.revoked_you:
            return TargetRefusal(
                REASON_PEER_REVOKED_YOU,
                f"{record.display_name!r} ({record.peer_install_id}) revoked this "
                f"install at {cached.revoked_you_at}; the row here is intact but "
                "that machine will refuse us until an operator over there pairs "
                "again.",
            )

    # The hint lists USABLE refs only — the exact spellings an address would
    # resolve, so a suggestion the runtime prints is never one it would then
    # refuse as ambiguous or revoked.
    known = sorted({row.ref for row in usable if row.ref})
    hint = (
        f" Paired installs: {', '.join(known[:8])}."
        if known
        else " No install is paired with this one yet; an operator runs "
        "`harness gateway peers pair` here and `join` there."
    )
    return TargetRefusal(
        REASON_UNKNOWN_INSTALL,
        f"no paired install matches {ref!r}.{hint}",
    )
