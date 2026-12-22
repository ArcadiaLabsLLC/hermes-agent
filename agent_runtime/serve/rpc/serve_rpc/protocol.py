"""The JSON-RPC 2.0 frame vocabulary: error codes, ``ok``/``err``/``notification``,
the deferred-reply sentinel and :class:`RpcContext`.

Separate because every other module of the package reads it and it reads none
of them: the frames a handler builds are a leaf the registry, the dispatcher
and all twenty verb families share.

----

The METHOD lane: named JSON-RPC 2.0 methods on the serve transports.

Increment 1 of the "CALL half" ruled in the launcher's
``docs/archive/mission_control/2026-08-22-pre-consolidation/DECISION_push_and_rpc_2026-08-13.md`` §3, and framed by
launcher commit ``fa2226750``: **mirror ``tui_gateway``'s JSON-RPC 2.0 shape;
do not invent a third convention.** Everything structural here is copied from
``tui_gateway/server.py`` rather than re-decided — the frames (``:1656``/
``:1660``), the ``@method`` registry (``:1664``), the request normalizer
(``:1672``) and the error-code vocabulary:

===========  ===========================================================
``-32600``   invalid request (not an object / no method / bad jsonrpc)
``-32601``   unknown method
``-32602``   invalid params (missing, wrong type, malformed)
``-32000``   the handler raised — mirrors ``server.py:1733``
``4001``     the named entity does not exist (upstream: "session not found")
``4090``     the write lost a race with the store (fork-minted — see below)
===========  ===========================================================

``4001`` is reused verbatim rather than minted: upstream already spends it on
exactly this meaning, and a fork that renumbers "not found" makes a future
union of the two dispatchers a translation layer instead of a merge.

``4090`` had to be minted — upstream has no concurrency code, because its
domain (one TUI session, one writer) never contends. The NUMBER is chosen to
survive that future merge: upstream allocates its 4xxx band sequentially from
4001 and has reached 4020, and ``4002`` — the number a first guess reaches for —
is already spent there on "invalid value", so taking it would have collided on
day one. 4090 sits far above the live allocation and reads as HTTP 409, which
is the one number every client developer already associates with this meaning.

Codes are the coarse family — "a guard refused this write" — and
``data.reason`` is the branch point (see :func:`err`). 4090 carries THREE
reasons, and conflating any two of them would be the whole bug, because each
has a different cure:

``stale_revision``
    The client's own prediction is behind. Refetch and rebase.
``sync_conflict``
    A realm-sync sidecar is unresolved. NO amount of refetch-and-retry clears
    it — it needs an operator running ``harness office resolve-conflict``. A
    client that retried this one would spin forever.
``actor_archived``
    The key was DELETED on this server (D1). Terminal: the client drops its
    local row. Refetching confirms the absence and retrying re-opens the wedge
    this fence closed — re-placing the agent is a new create with a new id,
    never a re-add of this key.

Why this is a lane and not a replacement
----------------------------------------
``agent_runtime/serve_process/request_dispatch.py`` dispatches ``{"id","argv"}`` frames into
the harness argparse tree. That lane is byte-identity tested and stays the
fallback; this one sits BESIDE it. A frame is routed here when it carries
``jsonrpc`` or ``method`` — neither of which the argv lane has ever sent — so
the discrimination costs the argv lane nothing and cannot be ambiguous.

Both serve transports get it for free: ``serve.py``'s dispatcher is already
transport-agnostic, so one call site serves stdio and the socket alike.

How a client learns the method set
----------------------------------
``RPC_CONTRACT_VERSION`` + the method names ride the frames a client ALREADY
reads to learn what it is talking to — ``ready`` on stdio, ``hello_ok`` on the
socket, and the re-askable ``{"op":"version"}`` reply on both. That is the
``hello_contract`` precedent (``agent_runtime/serve/socket/serve_socket/hello.py``) followed
rather than a parallel discovery scheme: the server advertises, the client
asserts. See :func:`manifest`.

The version is a SET plus an integer, not an integer alone. The integer moves
when the SHAPE of an existing method changes (a client that folds v1 must
refuse v2); the set grows when a method is added, which needs no version bump
because a client only ever calls methods it found in the set. This is the same
reasoning as Stage 2d's ``fold_entities``: naming the capabilities lets them be
adopted one at a time, where a bare number couples them.

Projection rule (decision doc, Stage 2b)
----------------------------------------
The runtime owns who exists, where it sits, what state it is in, and a POINTER
to the character class. The launcher owns what that class looks like. So
``persona_id`` crosses the wire and nothing cosmetic does — and so does
``persona_instance_id``, which is identity (WHICH one of a class is placed
here), not cosmetics, and which no client can derive from the ids it already
has. The bound is the snapshot's own ``MAX_OFFICE_ACTORS_PROJECTED``, reused
rather than re-declared, and a truncation is ACCOUNTED (``actors_truncated``) —
a silent cut that reads as an empty office is the failure this whole document
is about. So is the OTHER way the list can be short: an actor file that exists
and will not decode is counted too (``actors_unreadable``), because the store's
skip-and-continue used to hand this projection a shortened list that then
computed its own truncation from the shortened length and arrived at zero.

Prediction and reconciliation (decision doc, Stage 2c)
-----------------------------------------------------
The write leg is game netcode, not request/response: the launcher renders a
drag immediately as a PREDICTION, sends it, and reconciles against the server's
answer. Two consequences shape ``runtime.office.upsert``.

The ack is LIGHT — ``{actor_key, revision}`` and nothing else. Returning the
re-projected actor would be returning the client its own input plus a number,
on the hot path of a drag, and would tempt a client to adopt the echo as truth
instead of keeping the prediction it already drew. The two fields are the two
facts the client provably cannot compute: ``actor_key`` because the store
canonicalizes the identity triple at its own boundary (drift aliases such as
``persona_personainst_dev_agent_*`` collapse), and ``revision`` because it is
the token the NEXT write must present.

Which is why ``revision`` also rides every item of the READ projection. It is
the actor's, repeated onto its items exactly as ``persona_instance_id`` is,
because ``expect_revision`` guards the ACTOR row while the surface-level
``revision`` beside it is the SURFACE's — and the surface's does not move when
an actor moves (``OfficeStore.upsert_actor`` rewrites the actor file and leaves
``office.json`` alone). Without it a client had no honest first value for
``expect_revision`` and could only write unguarded, which is precisely the
lost-update the guard exists to prevent. Additive, so the integer holds: the
launcher's item decoder gates on required-key PRESENCE
(``mission_office_rpc.dart:260``) and never on a key count.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Protocol

if TYPE_CHECKING:
    from agent_runtime.chats import ChatPrincipal

from agent_runtime.vocabulary import STDIO_OWNER, AuthorizedCaller, RpcCaller
from agent_runtime.vocabulary import (ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND,
                                     Refusal, reason_code)

__layer__ = "models"

__all__ = [
    "DEFERRED",
    "ERR_CONFLICT",
    "ERR_HANDLER_FAILED",
    "ERR_INVALID_PARAMS",
    "ERR_INVALID_REQUEST",
    "ERR_METHOD_NOT_FOUND",
    "ERR_NOT_FOUND",
    "JSONRPC_VERSION",
    "READ_LANE",
    "RPC_CONTRACT_VERSION",
    "RPC_REVISION",
    "RUNTIME_STOPPING",
    "RpcContext",
    "defer_or_inline",
    "defer_or_refuse",
    "defer_read",
    "deferred_reply",
    "failed_frame",
    "handler_failed",
    "err",
    "is_deferred",
    "logger",
    "notification",
    "ok",
    "reason_code",
    "refused_frame",
]


logger = logging.getLogger(__name__)


# The method-surface contract. Bump ONLY when an existing method's request or
# result shape changes incompatibly; adding a method does not move it.
RPC_CONTRACT_VERSION = 1


# How new this runtime's answers are. It rises by one whenever an answer gains
# something a client is built to rely on, or an answer changes shape in place
# (owner rule: no compatibility path), and never falls. A client keeps one
# floor — the lowest revision whose answers it reads — and tells its user to
# update the harness below it, instead of misreading an older shape as an
# empty or refused answer. ``RPC_CONTRACT_VERSION`` still says whether the
# client understands the lane at all; this says whether the runtime is new
# enough for it. Ledger:
#   1 — runtime.persona.instance.detail carries the agent's ``persona_instance``
#       row; the persona, instance, workspace and realm lists are lean and
#       scoped (4a20036f1a, 2026-12-03).
#   2 — the manifest publishes ``limits.images`` and ``permission_modes``
#       (2026-12-08).
#   3 — ``runtime.batch.status`` names each batch's ``offers`` (land, approve,
#       abort) and each lane's (stop), ``{offered, reason, detail}``, and a stop
#       of a lane whose stop is already asked refuses (2026-12-10,
#       RT-FU-A-WAVES-STATUS-READ-NAMES-THE-MOVES-EACH-BATCH-AND-LANE-OFFERS-NOW).
#   4 — the office read and subscription baseline carry unresolved realm-sync holds.
#   5 — runtime.local_llama.status offers server and per-model operations;
#       runtime.local_llama.config.get publishes the validating field constraints.
#   6 — the desktop gateway reports listener snapshots and applies saved settings live.
#   7 — runtime.realm.agent_rekeys.resolve answers private install-local agent transitions.
#   8 — every Lens verb and subscription accepts client_scope. Drafts are
#       owned at creation and account reads carry a private revision.
#   9 — Scoped project files, prompt revisions and skill reviews. Media
#       writes require the indexed resource_id and the SHA-256 handle.
#  10 — Provider lanes carry connection and spend options. Credential ids
#       target runtime.provider.reset and runtime.provider.credential.remove.
#  11 — Work Board authority contracts.
#  12 — Profile gateway liveness, realm and workspace actions, scoped inventory completeness.
#  13 — Exact agent targets, action offers, reviewed edits and single-create map drops.
#  14 — Scoped Realms, reviewed changes, last-taken pulls and bounded sync history.
#  15 — Root chat missions, live phase, exact membership and reader-scoped notices.
#  16 — G9 chat: first send reuses or places one instance once (start on runtime.chat.message, status by
#       turn_request_id before the chat is known), open_chat moves on its own, runtime.agent.idle_instances
#       retired; standing rule (runtime.persona.chat.rule.set), queued-sends read (runtime.persona.chat.queue),
#       turn counts and span, catalogue family and release date, approval expires_at, Home's ready chat taken
#       at accept.
#  17 — Office items carry actor identity and kind. Resolve requires the reviewed
#       hold version. Level, map and prefab CAS serializes with realm adoption.
#  18 — Guarded chart saves, scoped revisions and change notices, replay, typed edges and steering coverage.
#  19 — Private discussion catalogs, paged runs, scoped change notices, room offers,
#       replayable edits and guarded member model choices on the existing methods.
#  20 — Agent status, profile facts, exact Resume targets, guarded edits and effective characters.
#  21 — runtime.chat.turn.resolve takes ``turn_id`` as optional: the sender's own
#       ``client_message_id`` names the turn (2026-12-18,
#       RT-PKG-A-CHAT-TURN-IS-ABANDONED-OR-DISMISSED-BY-THE-ID-ITS-SENDER-MINTED).
#  22 — A turn that may have run says so after a restart: ``interrupted`` is the one terminal state,
#       its facts (``provider_submitted``, ``stopped``, ``last_tool``) ride the status read, the history
#       marker and the ``chat_turn_may_have_run`` refusal; that id never runs again on any lane.
#       ``action: "abandon"``, ``outcome_unknown``/``abandoned`` and ``chat_turn_outcome_unknown`` retired
#       (2026-12-18, RT-PKG-A-TURN-THAT-MAY-HAVE-RUN-STILL-SAYS-SO-AFTER-A-RESTART).
#  23 — A read about a workspace answers only what the asking account may read: a workspace, realm, board,
#       channel or agent it may not read answers as a missing one, an unchecked membership is
#       ``membership_unavailable`` (a list: ``complete: false``); an account's ``runtime.workspace.list`` scope is
#       ``account``; every such read publishes ``client_scope`` (2026-12-18,
#       RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE).
#  24 — An operator channel read by an account carries only its own and untagged chats (another account's chat
#       answers as no chat: no ``session_id``, conversation, trace or deliveries; the channel id is then the
#       agent's), and a delivery is pushed only about such a chat; only this install's operator changes a
#       workspace no account owns (local, or an agent or chart placed nowhere): an account's flow chart or
#       agent file write there is refused as for a missing one. The operator is this computer's own console or
#       pipe whether or not it names an account, never a paired device; naming one, its chats and an
#       account-owned workspace answer by that account. A discussion sits in its workspace with read intent:
#       any account starts one in a local workspace; saving a member's agent default stays a content write
#       (2026-12-18,
#       RT-PKG-A-CHANNEL-READ-FROM-A-PAIRED-DEVICE-CARRIES-ONLY-ITS-ACCOUNTS-CHAT,
#       RT-PKG-ONLY-THIS-COMPUTERS-OPERATOR-CHANGES-A-WORKSPACE-NO-ACCOUNT-OWNS).
#  25 — In a shared realm read only means read only: in a workspace whose realm has a server, placing a
#       discussion record (table, preset, member default) and starting or commanding a run need the member's
#       ``publish``; a member who may only pull reads, and is refused ``workspace_not_found`` as for a missing
#       one; a running room whose owner lost ``publish`` takes no next turn. A local instance (no realm, or a
#       realm with no server) is unchanged (2026-12-18,
#       RT-PKG-A-REALM-MEMBER-WHO-MAY-ONLY-PULL-STARTS-NO-DISCUSSION-RUN-ON-THE-REALMS-AGENTS).
#  26 — A device paired through the account's own sign-in (``runtime.gateway.introduce``), a computer on that
#       account's live grant and this computer's console naming that account (paired or not) read, change and run in every
#       workspace and realm the namespace holds, as its operator reads them, with no realm credential; what no
#       account owns stays the operator's to change. A list that left a server realm's thing out because no
#       credential could ask about it answers ``complete: false`` (a steering list: ``membership_unproven``)
#       (2026-12-21, RT-FU-YOUR-OWN-PAIRED-DEVICE-SEES-THE-SHARED-WORKSPACES-YOUR-COMPUTER-HOLDS).
#  27 — ``runtime.realm.rights.set`` (this computer's console alone): Eternia hands over what its signed-in account may
#       publish, per realm, in memory only. Where the backend cannot be asked it decides whether that account runs a
#       discussion or changes something in a server realm: may not publish is refused as a pull-only member is;
#       a run with nothing said is refused ``membership_unavailable`` (2026-12-21, the pull-only ruling of revision 25).
RPC_REVISION = 27


JSONRPC_VERSION = "2.0"


# Mirrored from tui_gateway/server.py — see the module docstring.
ERR_INVALID_REQUEST = -32600


ERR_METHOD_NOT_FOUND = -32601


def ok(rid: Any, result: dict) -> dict:
    return {"jsonrpc": JSONRPC_VERSION, "id": rid, "result": result}


def err(rid: Any, code: int, message: str, data: dict | None = None) -> dict:
    """A JSON-RPC error frame.

    ``code``/``message`` are upstream's ``_err`` exactly. ``data`` is the
    JSON-RPC 2.0 spec's own optional member, not a fork extension, and it is
    populated so a client can branch on a machine-readable ``reason`` instead
    of pattern-matching a human sentence — a message is for an operator's eyes
    and is free to change.
    """

    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": JSONRPC_VERSION, "id": rid, "error": error}


def notification(method_name: str, params: dict) -> dict:
    """A JSON-RPC 2.0 NOTIFICATION — a frame the runtime sends UNPROMPTED.

    The PUSH half of the union ruling, in its smallest form. Structurally it is
    a request object minus ``id`` (spec §4.1), and the ``id`` key is ABSENT
    rather than ``null``: ``null`` is a legal request id, so a strict client
    that correlates on key presence would file a null-id push into its
    pending-call table and leak the entry forever. Our own launcher happens to
    be tolerant here — it treats ``"id": null`` as a notification on purpose
    (``mission_control_serve_session_io.dart:691``) — so this is a contract
    choice for the next client, not a fix for the current one.

    There is NO reply, and therefore no error channel: a notification the
    transport cannot deliver is dropped. Whoever owns the fan-out has to
    ACCOUNT for that drop, because the client's only other way to learn it
    missed one is the sequence gap. That is why the patch lane carries ``seq``
    and why a dropped subscriber is closed rather than quietly skipped.
    """

    return {"jsonrpc": JSONRPC_VERSION, "method": method_name, "params": params}


#: What a handler returns instead of a frame when its reply is coming LATER,
#: from the transport's worker lane, on the same ``id``.
#:
#: A SENTINEL rather than ``None`` and rather than an exception, for one reason
#: each. ``None`` is what a dispatcher gets from a handler that forgot to
#: return, and the two must not look alike at the one place that decides whether
#: to write a frame. And an exception would be caught by
#: :func:`handle_request`'s own boundary and turned into ``-32000`` — the
#: boundary is right about every other escape and would be exactly wrong about
#: this one. Compared by IDENTITY (:func:`is_deferred`), never by shape, so no
#: result a handler could legitimately build can be mistaken for it.
DEFERRED: dict[str, Any] = {"deferred": True}


def is_deferred(frame: Any) -> bool:
    """True for the one object :data:`DEFERRED` is."""

    return frame is DEFERRED


def refused_frame(rid: Any, method_name: str, refusal: Refusal) -> dict:
    """A feature's typed refusal as its one error frame: its wire code, its reason and its safe data."""

    return err(rid, refusal.wire_code, f"{method_name} refused: {refusal.reason_word}", refusal.wire_data())


def failed_frame(rid: Any, method_name: str, exc: BaseException) -> dict:
    """A handler's failure by its class name only: a store path or a key can ride the message."""

    return err(rid, ERR_HANDLER_FAILED, f"{method_name} failed",
               {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__})


def handler_failed(rid: Any, method_name: str, exc: BaseException) -> dict:
    """The one frame for a handler that raised, on the inline lane and the deferred one alike: a typed refusal
    answers its own wire code, any other raise is a failure by its class name only."""

    if isinstance(exc, Refusal):
        return refused_frame(rid, method_name, exc)
    return failed_frame(rid, method_name, exc)


def deferred_reply(
    rid: Any, method_name: str, build: Callable[[], dict]
) -> Callable[[], dict]:
    """Wrap ``build`` so the worker lane ALWAYS has a frame to emit.

    :func:`handle_request`'s try/except is the boundary that keeps a handler
    fault off the reader loop; a deferred handler runs after that boundary has
    returned, so it needs its own copy of it or a raise on a pool worker becomes
    a client that waits forever for a reply nobody will ever write. Both
    boundaries answer through :func:`handler_failed`.
    """

    from agent_runtime.chats import chat_principal_scope, current_chat_principal

    principal = current_chat_principal()

    def _run() -> dict:
        try:
            with chat_principal_scope(principal):
                if principal is not None:
                    principal.require_live()
                answer = build()
                if principal is not None:
                    principal.require_live()
                return answer
        except Exception as exc:  # the boundary is the point
            return handler_failed(rid, method_name, exc)

    #: Read by the shared lane's ``shared_lane_slow`` receipt (lane w1123k-chatissues).
    _run.method_name = method_name
    #: The request's origin token, for the same receipts and the lane rollup
    #: (RT-FU-EVERY-REQUEST-SAYS-WHO-IN-ETERNIA-ASKED-AND-HOW-LONG-IT-WAITED).
    from agent_runtime.serve.rpc.serve_rpc.request_origin import current_origin

    # MUTATION: stamp NO_ORIGIN here and test_a_deferred_reply_names_its_origin_on_its_slow_line reddens.
    _run.origin = current_origin()
    return _run


#: The ``data.reason`` of a deferral the transport would not take (draining, pool shut down).
RUNTIME_STOPPING = "runtime_stopping"


def defer_or_refuse(
    rid: Any, method_name: str, context: RpcContext, build: Callable[[], dict], *,
    message: str = "The runtime is unavailable.",
) -> dict:
    """Hand ``build`` to the worker lane and answer :data:`DEFERRED`, else refuse ``runtime_stopping``.

    The one door for a method that must never run on the reader lane (a board read, a git write, a
    native conversation turn): where :func:`deferred_reply`'s other callers fall back to answering
    inline, these refuse, because their work is unbounded at its source. ``message`` is the caller's
    own sentence; the code (4090) and the reason are the door's. ``build`` runs inside
    :func:`deferred_reply`'s fault boundary, so a raise on the worker is a ``-32000`` frame on the same
    ``id``, never a client waiting for a reply nobody writes.
    """

    if context.spawn_reply is None or not context.spawn_reply(deferred_reply(rid, method_name, build)):
        return err(rid, ERR_CONFLICT, message, {"reason": RUNTIME_STOPPING})
    return DEFERRED


def defer_or_inline(rid: Any, method_name: str, context: RpcContext | None, build: Callable[[], dict]) -> dict:
    """Hand ``build`` to the worker lane and answer :data:`DEFERRED`, else answer it inline.

    The sibling of :func:`defer_or_refuse` for a method whose work is bounded enough to run on the reader
    lane when the transport has no worker lane (a direct call, a test) or will not take the deferral.
    Both paths run ``build`` inside :func:`deferred_reply`'s fault boundary, so a raise is the same
    ``-32000`` frame on the same ``id`` whichever thread it raised on.
    """

    reply = deferred_reply(rid, method_name, build)
    if context is not None and context.spawn_reply is not None and context.spawn_reply(reply):
        return DEFERRED
    return reply()


#: The ``lane`` a :func:`defer_read` reply carries: the serve runs it on its own small read lane, never
#: on the shared lane where argv work parked on a busy chat can hold every worker (lane w1123k-chatissues).
READ_LANE = "read"


def defer_read(rid: Any, method_name: str, context: RpcContext | None, build: Callable[[], dict]) -> dict:
    """:func:`defer_or_inline` for a bounded READ a person waits on (the chat list, a console inspection,
    history recovery): the deferral is marked :data:`READ_LANE`, so the transport runs it on the read lane.

    Live 2026-11-23 (owner box): with a chat's notice turns looping, ``runtime.operator.conversation.list``
    and ``...history.pending`` both timed out in Eternia (``rpc_timeout``) and the serve logged neither —
    they waited for one of the shared lane's four workers. A read that cannot queue there cannot starve.
    """

    reply = deferred_reply(rid, method_name, build)
    # MUTATION: drop this mark and test_a_hung_shared_lane_never_starves_the_chat_list reddens.
    reply.lane = READ_LANE
    if context is not None and context.spawn_reply is not None and context.spawn_reply(reply):
        return DEFERRED
    return reply()


class ComputerProof(Protocol):
    """Only Peer Calls can validate the grant against the issuing phone's store."""

    def scope_for(self, computer_id: str | None, level: str | None) -> str | None: ...

    def current(self) -> bool: ...


@dataclass(frozen=True)
class RpcContext:
    """WHO is calling — the half of a request that is not in its ``params``.

    Handlers took ``(rid, params)`` for the whole life of the CALL half, which
    was right while every method was request/response: an answer goes back the
    way the question came, and the transport already knew how. It stops being
    right the moment a method's job is to keep talking AFTERWARDS.
    ``runtime.office.subscribe`` cannot be written against ``(rid, params)`` at
    all — not because the emitter is missing (``SocketConnection.emit`` and
    ``ServeSocketServer.broadcast`` have always existed) but because a handler
    had no way to name the connection it would later push to. That was the
    first added argument, and for the whole life of the notification lane it
    was the only one.

    ``emit`` is the caller's own frame sink, already per-connection and stable
    across a connection's lifetime (``serve.py``'s ``_sink_for``). ``None``
    means the caller has no push channel, which is the honest state for a
    context built by a test or by a future non-duplex transport — a method that
    needs one must refuse rather than assume.

    ``connection_key`` is the SUBSCRIPTION identity: it is what the teardown
    path (``connection_sinks.pop`` on drop) can name, so a registry keyed on it
    can be swept when the socket dies. On stdio there is one implicit caller
    and no key, which is why a stdio subscribe is a different question from a
    socket one rather than the same code with a null.

    ``caller`` (Stage A2) is the second, and the only one that is not about
    talking back. It is what the transport PROVED about who is asking — the
    argument the front-door gate needs and the one no field here could supply,
    because ``connection_key`` is a subscription name and ``transport`` is a
    lane, and neither is an identity. It is built in one place
    (``serve.authorization.caller_for_connection``, called from ``serve.py``'s
    dispatcher) and is never assembled from ``params``: a request that could
    name its own caller would be a request that authorizes itself.

    ``spawn_chat_turn`` (gateway Stage 3) is the third, and the first that is
    about work rather than about who or where. Every method before it finished
    on this thread; a chat turn runs for seconds to minutes, and the method lane
    is answered INLINE on the reader loop (see ``serve.py``'s method-lane
    comment, which names chat turns as the reason the pool exists). So the chat
    methods do not run their turn — they hand it to the transport's worker lane
    through this seam and ack. ``None`` means the caller has no worker lane,
    which is the honest state for a test-built context, and the chat methods
    REFUSE on it rather than falling back to running the turn inline: an inline
    chat turn would stall every other client on this serve for its whole length.

    ``spawn_reply`` is the fourth, and it is ``spawn_chat_turn``'s argument made
    general. A chat turn hands the pool a whole REQUEST and acks; this hands the
    pool the rest of THIS request — a zero-argument callable returning the very
    frame the handler would have returned — and the transport emits it on the
    same ``id`` when it is done. It exists because a handler that BLOCKS is not
    only the chat turn: ``runtime.media.get``'s proxy arm dials another machine,
    and a machine that is switched off is a stall on a loop every other request
    from that client is queued behind. ``None`` means the caller has no worker
    lane, and a handler that finds it absent answers on this thread — which is
    honest for a test-built context and for a transport with no pool, and is why
    this seam does not have to refuse the way ``spawn_chat_turn`` does: the work
    it defers is bounded at its own source, so the fallback is a bad latency
    rather than an unbounded hold. It returns True when the work was accepted.
    """

    connection_key: str | None = None
    transport: str = "stdio"
    emit: Callable[[dict], None] | None = None
    caller: RpcCaller = STDIO_OWNER
    #: The serve's ``AuthorizedCaller`` for this request, set by ``handle_request`` after the policy allowed the
    #: method (``agent_runtime.serve.authorization``); a guarded feature requires it. ``None`` on a context no
    #: dispatch decided, which every guarded feature refuses.
    authority: AuthorizedCaller | None = None
    phone_account_scope: Callable[[], str | None] | None = None
    computer_binding: ComputerProof | None = None
    principal: ChatPrincipal | None = None
    spawn_chat_turn: Callable[[str, list[str], str], None] | None = None
    spawn_reply: Callable[[Callable[[], dict]], bool] | None = None
    interrupt_operator: Callable[[str], bool] | None = None
    launcher_request: Callable[[str, dict], dict] | None = None
    #: The serve session's Work executor (``queued_turns.start_serve_work_engine``): a claim starts its agent's turn
    #: on it. ``None`` with no serve behind the call; a claim then refuses ``door_unbound``.
    work_executor: Callable[[], Any] | None = None
    console_suggestions: Callable[[], Any] | None = None
    #: This serve's live provider sign-in sessions (``agent_runtime.providers.ProviderSignIns``), built
    #: on first call: ``runtime.provider.signin.*``'s door. ``None`` with no serve behind it.
    provider_signins: Callable[[], Any] | None = None
    #: This serve's speech service (``agent_runtime.speech.SpeechService``), built on first call:
    #: ``runtime.speech.*``'s door. ``None`` with no serve behind it.
    speech: Callable[[], Any] | None = None
    #: This serve's discussion service (``agent_runtime.discussions`` ``bind_discussions``), read when called:
    #: ``runtime.discussion.*``'s door. ``None`` (or a call answering ``None``) with no bound service behind it.
    discussions: Callable[[], Any] | None = None
    #: The serve's reverse lanes (``agent_runtime.serve_process.reverse_lanes``), read
    #: when called: ``runtime.gateway.reverse.*``'s door. ``None`` with no serve behind it.
    reverse_lanes: Callable[[], Any] | None = None
    disconnect: Callable[[str], None] | None = None
    #: ``TurnRequesters.lend``: a turn token that lives as long as this connection. ``None`` with no connection.
    lend_turn_token: Callable[[RpcCaller], str] | None = None
    #: Enter a context manager and leave it when this connection closes; its value. ``None`` with no connection.
    hold: Callable[[Any], Any] | None = None
    gateway_listener: Any = None  # The owning desktop session only.
    #: Close every open device, peer and channel connection on this serve's listeners, with a reason; the
    #: count closed (``gateway_access.drop_remote_callers``). ``runtime.gateway.access.set``'s door, called
    #: on a change of "Allow access". ``None`` with no serve behind it: nothing is open to close.
    close_remote_callers: Callable[[str], int] | None = None

    def push(self, method_name: str, params: dict) -> bool:
        """Send one notification to THIS caller. False when there is no channel.

        Not exception-swallowing on purpose. A push raised from inside a
        handler is still inside :func:`handle_request`'s boundary, so it
        becomes a typed ``-32000`` on the very call that tried it — which is
        the one moment a dead channel is reportable at all. Fan-out to OTHER
        subscribers is a different path with a different answer (drop, account,
        close), and it must not borrow this one.
        """

        if self.emit is None:
            return False
        self.emit(notification(method_name, params))
        return True
