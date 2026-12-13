"""The office push's wire vocabulary: method names, boundary normalizers, the hub key and the subscribe receipt.

One job: say what the three ``runtime.office.*`` envelopes are called, how a subscribe's
``fold_entities`` and ``reason`` params are read at the trust boundary, how a watermark states a
position, and what a subscribe answers with. No hub, no frame, no state: the registry
(``office_subscription_registry``) and the frame feed (``office_frame_feed``) both read it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

__layer__ = "models"


#: The push. Params mirror the patch frame's own body minus its envelope, so a
#: client's fold is byte-identical work on either lane — which is what makes
#: the legacy frames deletable rather than merely deprecated.
OFFICE_PATCH_METHOD = "runtime.office.patch"

#: "I cannot express what just happened as a patch — call subscribe again."
#: Carries the workspace and a reason and nothing else: a resync that shipped
#: partial state would be a third lane.
OFFICE_RESYNC_METHOD = "runtime.office.resync"

#: The join. Named here as well as on `serve_rpc`'s `@method` decorator for
#: exactly one reason: the attach line this module logs prints the op as the
#: CLIENT called it, and a hand-typed string in a log line is how a rename ships
#: a log that names a method nobody can call.
OFFICE_SUBSCRIBE_METHOD = "runtime.office.subscribe"


def normalize_office_fold_entities(declared: Any) -> frozenset[str] | None:
    """The trust-boundary normalizer for a subscribe's ``fold_entities`` param.

    ``None`` — the key was absent — stays ``None`` all the way to
    :meth:`~agent_runtime.serve.socket.office_subscription_registry.OfficeSubscriptions.subscribe`, which resolves it to
    :data:`~agent_runtime.serve.socket.office_frame_feed.OFFICE_FOLD_ENTITIES`. That distinction is the whole fail-open rule:
    "said nothing" (every client in the field) must not collapse into "said
    empty" (a client explicitly asking for full cores), which is the same
    discipline :func:`~agent_runtime.patch_coverage.normalize_fold_entities`
    keeps one layer down.

    Degenerate MEMBERS are normalized away — non-strings, blanks, surrounding
    whitespace — because a declaration is a set of names and a blank is not one.
    UNKNOWN members are passed through untouched: the declaration channel has
    never interpreted its strings, and a server that filtered to a known
    vocabulary here would silently drop the next capability token the way this
    one would have been dropped.

    Returns ``None`` for a non-list value too; the caller refuses that at the
    boundary rather than guessing, so a client sending the wrong shape learns it
    instead of being quietly treated as legacy.
    """

    if not isinstance(declared, (list, tuple)):
        return None
    return frozenset(
        value.strip() for value in declared if isinstance(value, str) and value.strip()
    )


#: What a subscribe receipt prints when the client sent no ``reason``. A
#: SENTINEL rather than an omitted key, for the same reason ``replaced`` is
#: always present on the reply: a field that appears only sometimes is one an
#: operator learns to stop reading, and "this client is too old to say" and
#: "this client said nothing" must both be visible as a fact rather than as a
#: gap in the line.
SUBSCRIBE_REASON_ABSENT = "-"

#: The cause is a LOG TOKEN, not free text. The launcher's own resubscribe
#: chokepoint already mints exactly this shape (``start``, ``fold:fenced``,
#: ``push:full_core``, ``reconnect``, ``deferred:*``, ``fold_threw``), so the
#: charset is the one those causes live in and nothing more.
SUBSCRIBE_REASON_MAX_CHARS = 64
_SUBSCRIBE_REASON_RE = re.compile(rf"^[a-z0-9_:.-]{{1,{SUBSCRIBE_REASON_MAX_CHARS}}}$")


def normalize_office_subscribe_reason(declared: Any) -> str | None:
    """The trust-boundary normalizer for a subscribe's ``reason`` param.

    Same two-value shape as :func:`normalize_office_fold_entities`, and read the
    same way by the caller: ``None`` means REFUSE. The caller has already
    established the key was present, so there is no "absent" case to encode here
    — absence never reaches this function.

    The value is taken VERBATIM or not at all. No stripping, no lowercasing, no
    truncation: the whole point of the param is that the token on the server
    receipt is the token the launcher printed in its own ladder, and a server
    that silently repaired a value would make the two logs agree about a string
    neither side actually used. A client sending the wrong shape learns it.

    Bounded and charset-restricted because this string is written to the service
    log on a path a confused client takes repeatedly (Plan D covert-channel
    discipline V1): an unbounded echo is a free write primitive into an
    operator's tail, and a newline in it would forge a log line. ``[a-z0-9_:.-]``
    excludes whitespace, quotes and control bytes by construction, so there is
    nothing left to escape.

    A blank or all-whitespace value is REFUSED rather than treated as absent.
    Absence is already expressible — omit the key — so a client that sends an
    empty cause has a bug in its cause plumbing, and quietly filing it as
    "said nothing" would hide exactly the thing this param exists to reveal.
    """

    if not isinstance(declared, str):
        return None
    return declared if _SUBSCRIBE_REASON_RE.match(declared) else None


#: The push. Params mirror the patch frame's own body minus its envelope, so a
#: client's fold is byte-identical work on either lane — which is what makes

def office_subscription_key(connection_key: str | None, workspace_id: str) -> str:
    """The hub key for one connection's subscription to one workspace.

    Namespaced, and that is not cosmetic. ``serve.py``'s stream lane already
    subscribes under the BARE connection key (``_owner_of``), and
    :meth:`StreamHub.subscribe` refuses a duplicate key — so an office
    subscription that reused it would either be refused or, worse, silently
    take the stream client's place. The prefix also lets the release path find
    every office subscription a departing connection owns without keeping a
    second index in sync with the hub's.
    """

    return f"rpc:office:{connection_key or 'stdio'}:{workspace_id}"


def event_offset_of(watermark: Any) -> int | None:
    """The offset a watermark block carries, or None when it carries none.

    None is a THIRD answer, not a zero. A frame we cannot place must not be
    silently dropped by the baseline gate — an unplaceable frame is exactly the
    case where a resync is the honest reply, and coercing it to 0 would make it
    look like ancient history and drop it.

    PUBLIC, and asked of ``parity.events_watermark()``'s block as well as of a
    frame's (``serve_rpc._runtime_office_subscribe``). "What position does this
    watermark state?" is ONE question, and it now has one answer: the subscribe
    handler used to ask it a second way (``int(… or 0)``) and got the opposite
    one, folding an unreadable log into the head of the log. The three absences
    — no block, an explicit ``None`` from a failed stat, an unparseable value —
    are all "no position", and none of them is 0.
    """

    if not isinstance(watermark, dict):
        return None
    raw = watermark.get("event_offset")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None



@dataclass(frozen=True)
class SubscribeOutcome:
    """What a subscribe DID — not merely whether it worked.

    A bare ``bool`` was enough while the only two answers were "registered" and
    "refused". Re-baselining adds a third fact that the caller has to be able to
    put on the wire: whether this registration DISPLACED a live one, and
    therefore whether every other subscriber on the shared producer just paid a
    fresh full core for it. That is the receipt, and a receipt that the handler
    cannot see is not a receipt.

    ``reason`` is the second thing a bool could not carry, and it is not
    cosmetic either. ``StreamHub.subscribe`` answers False for two unrelated
    situations, and until now the handler guessed between them by asking
    ``bound()`` — which cannot tell "no hub at all" from "a bound factory whose
    hub is draining", and so told a client racing ``_close_socket_lane`` that it
    was ALREADY SUBSCRIBED. That was a lie in the one direction that matters: it
    points the client at a cure (stop retrying, you are already registered) for
    a state where the only cure is to reconnect. Removing the
    ``already_subscribed`` arm would otherwise have silently rehomed that
    mislabel onto ``push_lane_unavailable``, which is nearly as wrong — a
    permanent runtime fact where the truth is a transient one.

    ``__bool__`` is defined deliberately rather than left to the dataclass
    default. Every dataclass instance is truthy, so a caller who wrote the
    natural ``if not registered:`` against this type would get a branch that can
    never be taken — a refusal reported as a success, which is the exact failure
    shape this lane exists to delete.
    """

    registered: bool
    replaced: bool = False
    #: ``None`` when registered. Otherwise the typed reason the handler puts on
    #: the wire verbatim, because the registry is the only layer that can tell
    #: these two apart.
    reason: str | None = None

    def __bool__(self) -> bool:
        return self.registered


#: No hub is bound at all: this runtime has no socket lane, or the serve loop
#: has not reached its bind yet. A fact about the runtime, not about the call.
NO_PUSH_LANE = "push_lane_unavailable"

#: A hub IS bound but refused the registration, which after re-baselining has
#: exactly one remaining cause: the hub is stopping (``StreamHub.subscribe``
#: returns False once its stop event is set). Transient by nature — the cure is
#: to reconnect and subscribe again, never to assume this runtime cannot push.
PUSH_LANE_DRAINING = "push_lane_draining"

#: The event log's tail could not be read, so there is no offset to baseline a
#: subscription at. The THIRD member of this vocabulary, and transient for the
#: same reason ``PUSH_LANE_DRAINING`` is: the cure is to ask again once the log
#: is readable, never to conclude this runtime cannot push.
#:
#: It exists because the handler used to answer this state with ``0`` — the one
#: value ``parity.events_watermark`` documents as maximally damaging, because
#: every reader takes it for a real position. A baseline of 0 disables the
#: sink's own ``<=`` gate, so the hub's mandatory post-subscribe hydrate is
#: forwarded as a resync, the client re-subscribes, the producer restarts, and
#: the next hydrate resyncs it again — the loop the baseline-before-type
#: ordering in :func:`~agent_runtime.serve.socket.office_frame_feed.office_patch_sink` exists to end, at a full core per lap
#: for every subscriber in the room. Refusing costs one reply; guessing costs
#: the room.
BASELINE_UNAVAILABLE = "baseline_unavailable"
