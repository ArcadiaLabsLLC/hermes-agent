"""WHO may call WHAT — the front-door authorization vocabulary for the method lane.

Ruling A (2026-08-27,
``docs/agent-runtime-harness/archive/authorization-chokepoint.md``) put the check
at the RPC dispatch layer, evaluated against what the TRANSPORT proved, and
reframed the policy: **the tier is client security auth.** A credential that
traces to account-authed pairing may run console verbs; one that does not, may
not. hermes never sees an Eternia account directly, so the binding happens where
credentials are minted — the install's own serve token is the machine owner and
is ``local_console``; a device credential's tier is fixed at a pairing ceremony
only an account-authed operator surface can run (gateway Stage 1 / Stage A5).

Two rules follow, and they are the whole module:

* **The gate reads the tier off the CALLER, never off the request.** Everything
  a caller can type — ``--requested-by``, a ``params`` key, a hello field — is an
  assertion. The predicate takes a caller that only the transport builder mints,
  and there is no argument by which a request can name its own tier. This is the
  property the pre-existing coordinator machinery lacked (that one takes both the
  identity and the grant off argv, which is why Stage A4 renames it to what it
  is: an advisory self-declared budget).
* **A caller nobody recognised is REFUSED, not defaulted through.** Absence of a
  decision is never an allow.

Why a module and not four constants in ``serve_rpc``
---------------------------------------------------

``serve_rpc`` is the DISPATCHER. It should ask "may this caller run this tier?"
and render the refusal it gets back; it should not also be the place the policy
lives, because Stage A5 grows that policy a device-record lookup and the CLI
mirror (Stage A4) has to evaluate the same predicate with no dispatcher in the
picture. One import direction — ``serve_rpc`` → here, ``persona_commands`` →
here, and nothing back — keeps the two doors provably on one predicate.

What is deliberately NOT decided here
-------------------------------------

**The tier vocabulary itself is R11's, not this file's.** Two tiers exist because
two are what the shipped surface needs a word for: the docstrings on
``agent_retire.perform_agent_retire`` and ``serve_rpc._runtime_agent_retire``
already said ``console``, and everything that is not a level mutation is
``read``. Whether an ``admin`` tier carves out the skills INSTALL sub-phase is
the gateway plan's R11 question and is answered there, not by adding a constant
here on the way past.

Stage A1 landed the vocabulary and the declaration, A2 the caller model, A3 the
predicate with an EMPTY policy — every caller that existed was allowed, so
nothing observable moved, and the value of the stage was that a NEW caller would
arrive at a place where a decision is made instead of at three doors that never
asked.

**Stage A5 is that new caller, and the promise held: it is an edit to this file
and not an architecture change.** A paired device (gateway plan Stage 1,
``serve_gateway_auth``) arrives as :data:`CALLER_DEVICE` carrying the tier its
record holds, and :func:`authorize_call` compares that stored word against the
verb's declared tier. Everything A3 grandfathered is grandfathered still —
``_CONSOLE_KINDS`` was not touched — because a device's authority was added
BESIDE the machine owner's rather than folded into it. Two callers whose
authority comes from different kinds of fact should not share a membership test.

**Gateway Stage 6 is the third caller, and it is not a third tier.** A paired
INSTALL (``gateway_peers.py``) arrives as :data:`CALLER_PEER`, and what it holds
is not a tier word at all but an explicit ALLOWLIST of method names
(:data:`PEER_METHOD_ALLOWLIST`). The device arm stayed an equality against a
stored tier because a device is a client of THIS install whose operator chose
how much of the surface to hand it; a peer is a different KIND of caller — an
autonomous runtime whose own agents drive it — and the question "how much of my
runtime may another runtime's agents reach" has a different answer shape. The
canon already committed to that answer: 06's remote-connector table says the
peer tier is "deliberately excluded: agents never mint or retire agents on
another install; a remote OPERATOR does". An allowlist is that sentence as code
— the exclusion holds BY CONSTRUCTION rather than by a tier comparison that
would silently include every future ``read`` verb the moment one was added.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__layer__ = "models"

__all__ = [
    "ACCESS_OFF_ANSWERS",
    "CALLER_COMPUTER",
    "CALLER_DEVICE",
    "CALLER_LOCAL_CONSOLE",
    "CALLER_PEER",
    "CALLER_STDIO_OWNER",
    "CALLER_UNKNOWN",
    "CHANNEL_METHOD_ALLOWLIST",
    "CLI_CONSOLE",
    "COMPUTER_GRANTS",
    "COMPUTER_GRANT_ACCOUNT",
    "DEVICE_KINDS",
    "DEVICE_KIND_CHANNEL",
    "DEVICE_KIND_DEVICE",
    "LOCAL_CONSOLE",
    "LOCAL_CONSOLE_METHODS",
    "PEER_METHOD_ALLOWLIST",
    "REASON_SCOPE_DENIED",
    "REASON_UNKNOWN_TIER",
    "SERVICE_DEFAULT_CALLER",
    "STDIO_OWNER",
    "TIERS",
    "TIER_CONSOLE",
    "TIER_READ",
    "TRANSPORT_GATEWAY",
    "UNKNOWN_CALLER",
    "CallAuthorization",
    "RpcCaller",
    "authorize_call",
    "caller_for_connection",
    "is_machine_owner",
    "paired_device_answers",
    "service_backstop",
]

#: Anything that neither writes store state, emits an event, nor mints an id.
TIER_READ = "read"
#: A level MUTATION — the tier both agent methods' docstrings already named
#: (placement plan §A.11, owner decision D10-iv).
TIER_CONSOLE = "console"

#: Ordered least-privileged first. A tier outside this set is a programming
#: error, not a policy question: the registry refuses one at registration time
#: rather than letting a typo widen a door.
TIERS: tuple[str, ...] = (TIER_READ, TIER_CONSOLE)


# ── who is calling (Stage A2) ────────────────────────────────────────────────

#: The serve owner's own pipe. There is no connection, no key and no third
#: party: whoever holds this process's stdin already holds the process, so
#: refusing them would be refusing the operator their own machine.
CALLER_STDIO_OWNER = "stdio_owner"
#: A socket peer that presented THIS install's serve token.
#: ``verify_hello_proof`` fails CLOSED on a missing token (``serve_socket/hello.py``),
#: so this is proven rather than asserted — but it proves exactly one thing, that
#: the peer holds the one install-wide credential. There is no device
#: granularity because there is one token; until Stage A5 mints per-device
#: credentials, holding the install token IS being the machine owner.
CALLER_LOCAL_CONSOLE = "local_console"
#: A peer on the GATEWAY listener that presented a per-device credential
#: (``gateway/devices.json``, minted by an operator-run pairing on this
#: install's own machine). Proven the same way ``local_console`` is — the
#: connection is only stamped after its HMAC proof verifies — but it proves
#: something narrower and something MORE: not "holds the one install-wide
#: secret" but "is this named device", which is why it is the first caller kind
#: that carries a tier of its own instead of inheriting the machine owner's.
CALLER_DEVICE = "device"
#: A peer on the GATEWAY listener that presented a per-INSTALL credential
#: (``gateway/peers.json``, minted by a ceremony an operator ran at BOTH
#: installs — R5). Proven the way ``device`` is, and narrower in exactly one
#: respect that matters: what is on the other end is not a person holding a
#: screen but ANOTHER RUNTIME, whose agents drive it. So this kind carries no
#: tier and is answered from :data:`PEER_METHOD_ALLOWLIST` instead — see
#: :func:`authorize_call`.
CALLER_PEER = "peer"
#: A paired COMPUTER driving this phone over a lane the phone dialled
#: (``agent_runtime.devices.reverse_lane``). Its authority is the phone's account-level grant, answered
#: by :func:`_computer_arm` as a ``console``-tier paired device; it carries no tier of its own.
CALLER_COMPUTER = "computer"
#: A caller the transport could not place. Minted by tests, by the defensive arm
#: of :func:`caller_for_connection`, and — the arm Stage A5 adds — by a gateway
#: connection that somehow reached the dispatcher without a device stamp. It is
#: refused every verb, read verbs included (:func:`authorize_call`).
CALLER_UNKNOWN = "unknown"

#: **Exactly what a paired install may call on this one.** Six names, and the
#: shortness is still the design: Stage 6 proved an edge exists (``peer.ping``,
#: which answers "are you there" and touches nothing), Stage 7 lets that edge
#: carry ONE thing (``peer.agent_chat.execute``, a chat turn), Stage P4 lets it
#: carry the PICTURES that turn's own reply declared, and S2/S2b/S2c let it
#: carry what an operator can already see on the far machine — who is there
#: (``peer.roster.list``), what one thread said (``peer.thread.read``), and what
#: changed (``peer.announce``). Nothing on this list mutates a level, and
#: nothing on it writes a credential.
#:
#: **The third entry is Stage P4's widening (ruling R-P3) and this is its
#: reason.** ``peer.media.get`` is read-only, it takes a ``sha256:<64 hex>``
#: handle and nothing else, and its scope is this install's ordinary media scope
#: — the artifacts declared by chats a caller of this install may already read.
#: So it hands a paired install exactly what that install's own agent's reply
#: already told it about: B ran the turn, B's reply named the picture, and this
#: is B answering for the bytes behind a name B minted. Nothing new becomes
#: reachable; what changes is that the pointer resolves.
#:
#: What it deliberately is NOT: a browse. There is no ``peer.media.index``, so a
#: peer cannot enumerate this install's artifacts — it can only spend a handle
#: it was given, and a guessed one is ``unknown_handle`` like any other. That
#: asymmetry is the same one Stage 8 built the whole family on (the reference
#: travels out, never in), applied one boundary further: a peer never learns a
#: path and never learns what else exists.
#:
#: **The second entry is a deliberate widening and this comment is its reason.**
#: Canon 06's remote-connector table draws the line in a sentence — *agents
#: never mint or retire agents on another install; a remote OPERATOR does* — and
#: a chat turn is on the permitted side of it: install B runs one of its own
#: agents, in its own chat store, under its own admission rules, and the
#: operator at B sees the turn like any other inbound agent message. What stays
#: excluded is the whole of the level: no create, no retire, no office write, no
#: subscribe. Widening this set is one line in a diff on purpose, and this is
#: what that line is supposed to cost — a stated reason and a citation.
#:
#: An ALLOWLIST and not a tier, and the difference is what it does when the
#: registry grows. A tier comparison admits every future verb that happens to
#: declare the same word — so the day somebody registers a new ``read`` method,
#: every paired install on the LAN can call it, and nobody decided that. A
#: membership test admits nothing it was not edited to admit, which makes
#: widening the peer surface a visible line in a diff with a reason attached.
#:
#: The canon's exclusion therefore holds BY CONSTRUCTION rather than by a rule
#: about two names: ``runtime.agent.create`` and ``runtime.agent.retire`` are
#: not absent from this set because someone remembered to leave them out, they
#: are absent because everything is absent unless it is here. 06's table says
#: agents never mint or retire agents on another install; a test iterates the
#: whole registry against this set rather than naming those two, because a rule
#: pinned by two literals stops being pinned the moment a third verb arrives.
#: **The fourth entry is S2c's widening (R-IP12) and this comment is its
#: reason.** ``peer.announce`` is the only name here that WRITES, and what it
#: writes is the caller's own row in ``peers_cache.json`` — a file that gates
#: nothing, authenticates nobody, and is by construction unreachable from
#: ``verify_peer_proof``. It exists because the alternative to being TOLD is
#: polling: before it, a rename, a moved address, a rotated certificate and a
#: revocation on the far side were all discovered as the next call's failure,
#: by an agent that had already written the message.
#:
#: Three properties keep it from being a write into this install's trust. The
#: row is addressed by ``context.caller.peer_install_id`` and there is no
#: parameter that could name another install. Nothing it sets is consulted by
#: any credential path — an announced fingerprint becomes a rotation NOTICE
#: beside the pin, never the pin. And ``revoked_you`` is ONE-WAY: an announce
#: may set it, and only a trust write (a re-pair) clears it, so no install can
#: announce itself back into an edge this operator cut.
#:
#: **The fifth and sixth are S2b's, and they are reads** (R-IP9).
#: ``peer.roster.list`` answers "who is addressable on you", projected by B's
#: own workspace rules — so A never guesses at a scope only B can resolve. And
#: ``peer.thread.read`` answers with the tail of ONE thread the caller was
#: already handed the session id for: it is the read half of a pointer this
#: install's own dispatch delivery has been printing since Stage 7, which until
#: now resolved to nothing on the machine that received it.
#:
#: Both are narrow in the same way ``peer.media.get`` is: no enumeration, no
#: browse, nothing reachable that the caller was not already told about. A
#: roster is scoped to one workspace; a thread read requires the ``target`` as
#: well as the ``session_id`` and applies the SAME lane guard the local
#: ``agent_chat_open`` applies, so a session id that is not part of that
#: teammate's chat lane is ``foreign_session`` here exactly as it is there.
#:
#: **The seventh is D1.07's** (``peer.agent_chat.cancel``): the execute's Stop.
#: It reaches only a turn the CALLER's own execute started — the receipt scope
#: carries the install the transport proved — so it widens nothing an execute
#: did not already grant.
PEER_METHOD_ALLOWLIST: frozenset[str] = frozenset(
    {
        "peer.ping",
        "peer.agent_chat.execute",
        "peer.agent_chat.cancel",
        "peer.media.get",
        "peer.announce",
        "peer.roster.list",
        "peer.thread.read",
    }
)

#: **Verbs whose authority is a KIND and not a strength** — the machine owner at
#: this install's own console, and nobody else, however strong their credential
#: (plan WS4 / ruling R-W1, ``archive/instant-workspace-switching.md``).
#:
#: Why a set and not a tier. The two scope-pointer verbs
#: (``runtime.workspace.use`` / ``runtime.realm.use``) park THIS install's
#: active realm/workspace — the two scalars every local surface reads to decide
#: what it is looking at. R-B's sentence is that a remote cockpit holds its own
#: scope and cannot park the harness, and the tier vocabulary cannot say that:
#: there are two words, the verb is plainly a level-adjacent write so it declares
#: ``console``, and :func:`authorize_call`'s device arm is an EQUALITY — so a
#: device paired at ``console`` (which R11 explicitly contemplates: "a paired
#: console device may chat") would compare equal and be allowed to move the
#: desktop operator's scope out from under them mid-session. The tier is right
#: about STRENGTH and silent about KIND, and this is the kind.
#:
#: **The plan's own sentence was imprecise here and this comment is the
#: correction** (recorded 2026-09-01, WS4 field notes): the survey wrote that
#: the device arm's equality alone refuses a device caller. It refuses a ``read``
#: device; it does not refuse a ``console`` one. Enforcing R-B needed this set.
#:
#: A membership test for the same reason :data:`PEER_METHOD_ALLOWLIST` is one:
#: it admits — here, RESTRICTS — nothing it was not edited to name, so a future
#: ``console`` verb does not silently join, and widening or narrowing this door
#: is a visible line in a diff with a reason attached.
#: **S2d adds three, and they are a different KIND of fact from the first two.**
#: The scope pointers are refused to a remote caller because parking THIS
#: install's scope is the desktop operator's move; the peer-directory verbs are
#: refused because the directory is the operator's own MAP OF THEIR NETWORK —
#: which machines they have paired, what those machines are called, and the
#: addresses they answer at. A console-tier phone is a real caller with a real
#: credential and has no business with that map, and the tier vocabulary cannot
#: say so: two words, both about strength, and this is about kind.
#:
#: ``runtime.gateway.peers.roster`` is here for a second reason as well: it
#: DIALS another machine on the caller's behalf, so admitting a remote caller
#: would let a paired device spend this install's peer credential.
LOCAL_CONSOLE_METHODS: frozenset[str] = frozenset(
    {
        "runtime.workspace.use",
        "runtime.realm.use",
        "runtime.gateway.peers.subscribe",
        "runtime.gateway.peers.list",
        "runtime.gateway.peers.roster",
        # Repo slots (build plan §3.4): verbs that write THIS machine's fill —
        # its checkout paths, its environment, its own accounting row. A paired console
        # device may read a workspace's slots; it never binds the operator's disk.
        "runtime.workspace.slot.bind",
        "runtime.workspace.slot.unbind",
        "runtime.workspace.slot.env.set",
        "runtime.workspace.slots.report",
        "runtime.workspace.chat.fold",
        # Phase B (row H11): Clone and a recipe command step SPAWN on this machine.
        "runtime.workspace.slot.clone",
        "runtime.workspace.recipe.run_step",
        # MC-PHONE-FILES-A-PHONE-KEEPS-PROJECT-FOLDERS-IN-ITS-NAMESPACE: Create makes a folder on THIS machine.
        "runtime.workspace.slot.create",
        # MC-PHONE-FILES-GIT-STATUS-AND-DIFF-ON-A-PHONE-PROJECT-FOLDER: git status and a diff on a folder named by its
        # path on THIS device — the device's own Eternia only; a paired caller never names this disk.
        "runtime.files.status",
        "runtime.files.diff",
        # p10-messaging §2.4: a platform bot token is a secret of THIS runtime; a paired device
        # holding ``console`` may bind chats and allow operators, never write or clear the token.
        "runtime.messaging.credential.set",
        "runtime.messaging.credential.clear",
        # RT-EVERY-ACTION-ETERNIA-SENDS-HAS-A-TYPED-CALL-ON-THE-RUNNING-HERMES: the typed twins of the argv
        # verbs Eternia ran as a local child are no wider than that child. Archive and delete remove a
        # workspace the desktop operator may be standing in (Eternia marks them localOnly).
        "runtime.workspace.archive",
        "runtime.workspace.delete",
        # This machine's own LAN listen address and port: the desktop operator's network, never a
        # paired device's (the peer-directory verbs above are refused for the same reason).
        "runtime.gateway.listen.set",
        # "Allow access" (RT-ACCOUNT-ONLY-A-COMPUTER-WITH-ALLOW-ACCESS-OFF-…): whether your devices may use
        # this machine is this machine's own Eternia's decision; a device that could set it could let itself in.
        "runtime.gateway.access.set",
        # RT-PETS-PAIRING-GATEWAY-ID-AND-UNPAIR-HAVE-THEIR-OWN-CALLS-ON-THE-RUNNING-HERMES (review w1118a.77): pairing
        # and unpairing write the operator's network map (its paired devices included), and ``gateway id``'s answer
        # carries the store root path.
        # A tier alone would let a paired console-tier device pair or unpair this install.
        "runtime.gateway.devices.list",
        "runtime.gateway.id",
        "runtime.gateway.introduce",
        "runtime.gateway.peers.join",
        "runtime.gateway.peers.revoke",
        # Writes this machine's pet library from the network: the desktop operator's move, never a paired device's.
        "runtime.pets.install",
        # A desktop repair that rewrites this machine's installed skill copies, and the operator's own
        # agent map (Eternia marks both localOnly).
        "runtime.harness.skills.sync",
        "runtime.flow.apply",
        # The reverse lane (MC-PHONE-DRIVEN-THE-PHONE-DIALS-OUT-…): only this install's owner
        # starts, stops or reads its dials, which carry its own credential on the computer.
        "runtime.gateway.reverse.dial",
        "runtime.gateway.reverse.hangup",
        "runtime.gateway.reverse.lanes",
        # The grant (MC-PHONE-DRIVEN-A-PHONE-LETS-…): the phone's owner grants and revokes, the
        # computer's Eternia accepts and declines. ``offer``, ``withdraw`` (the phone's switch off,
        # RT-FU-A-PHONES-REVOKE-TELLS-THE-COMPUTER-SO-IT-DROPS-ITS-ACCEPT) and ``held`` (what the computer
        # holds from that phone, RT-FU-YOUR-PHONE-OFFERS-AGAIN-TO-A-COMPUTER-THAT-NO-LONGER-HOLDS-ITS-GRANT)
        # are NOT here: a paired device sends them, read tier, answered only as that authenticated device.
        # ``reoffer`` (the phone re-sends its grant when the computer lost it) is the phone owner's, like ``grant``.
        "runtime.gateway.reverse.grant",
        "runtime.gateway.reverse.reoffer",
        "runtime.gateway.reverse.revoke",
        "runtime.gateway.reverse.accept",
        "runtime.gateway.reverse.decline",
        # The call between this engine and one of your other devices' (hermes row
        # RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST): only this
        # install's owner dials, hangs up or reads it; the dial carries its own credential on the far device.
        "runtime.gateway.call.dial",
        "runtime.gateway.call.hangup",
        "runtime.gateway.call.calls",
        # The phone's listener for the call (RT-ACCOUNT-ONLY-YOUR-COMPUTER-CAN-OPEN-THE-CALL-TO-YOUR-PHONE-WHILE-
        # ETERNIA-IS-IN-FRONT): only the phone's own Eternia opens or closes it, never a device it admits.
        "runtime.gateway.call.listen",
        "runtime.gateway.call.unlisten",
    }
)

#: **What a device or peer is still answered while "Allow access" is off** (hermes row
#: ``RT-ACCOUNT-ONLY-A-COMPUTER-WITH-ALLOW-ACCESS-OFF-STAYS-REACHABLE-BUT-LETS-NONE-OF-YOUR-DEVICES-USE-IT``,
#: owner 2026-11-23 "discovery and allowing pairing are different things though"). Off refuses USE, never
#: reach: a phone still offers and withdraws its own agents to this computer and asks what it holds of
#: them (``held``: only that phone's own grant ids; they are the phone's, and read nothing else here), and a peer still learns this install is there and what it is called. Every other
#: verb is refused ``access_off`` by :func:`_access_arm`. A membership test: a verb joins only by an edit.
ACCESS_OFF_ANSWERS: frozenset[str] = frozenset(
    {
        "runtime.gateway.reverse.offer",
        "runtime.gateway.reverse.withdraw",
        "runtime.gateway.reverse.held",
        "peer.ping",
        "peer.announce",
    }
)

#: **The one level: a computer on the phone's OWN account** (hermes row
#: ``RT-PHONE-DRIVEN-A-COMPUTER-ON-THE-PHONES-OWN-ACCOUNT-IS-ANSWERED-LIKE-A-PAIRED-COMPUTER``, owner
#: 2026-11-22: "it should share everything like computer to computer its your account"; owner 2026-11-23
#: "wait to be honest we should just have account pairing only" retired the Look and Run chats levels,
#: hermes row ``RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN``). It has no
#: allowlist: it is answered by the paired-device rule for a ``console``-tier device
#: (:func:`paired_device_answers`), the one place that rule lives, so the two can never drift.
#: ``LOCAL_CONSOLE_METHODS`` stay refused to it like every remote caller (the machine-owner arm runs
#: first). hermes never sees an account: only ``runtime.gateway.reverse.grant`` sets a level, a
#: local-console verb the phone's own signed-in Eternia alone calls, and that Eternia proves the
#: account match (Eternia row ``MC-PHONE-DRIVEN-A-COMPUTER-ON-YOUR-ACCOUNT-USES-YOUR-PHONES-AGENTS-LIKE-ANOTHER-COMPUTER``).
#: With it the computer reaches the phone's provider sign-ins and keys (plain console tier) exactly
#: as one paired computer reaches another's: the owner's ruling, said here so it is seen.
COMPUTER_GRANT_ACCOUNT = "account"
#: Every level a grant row may hold: the account level alone. A row still holding a retired ``look`` or
#: ``chat`` word reads as no grant (its computer's hello is refused). ``reverse_lane.grants`` reads it here.
COMPUTER_GRANTS: tuple[str, ...] = (COMPUTER_GRANT_ACCOUNT,)

#: **What a paired device row IS** (``RT-EXTERNAL-GATEWAY-CHANNEL-CREDENTIAL``, plan
#: ``planned/external-gateway-namespace-access-2026-11-05.md`` §2 D1, owner ruling C 2026-11-05).
#: ``device`` is a person's screen (every row written before the rule reads as one); ``channel``
#: is the owner's own external gateway — a bot process that relays a platform's messages to the
#: persona instances it was bound to at pairing. A channel holds ``console`` (a chat turn runs
#: tools; ``serve_rpc/chat.py`` says why nothing lower is honest), and its KIND narrows it twice:
#: to :data:`CHANNEL_METHOD_ALLOWLIST`, and (``agent_runtime.gateway_channel``) to its bound
#: instances. Scope narrows WHICH agent, never what the agent may do.
DEVICE_KIND_DEVICE = "device"
DEVICE_KIND_CHANNEL = "channel"
DEVICE_KINDS: tuple[str, ...] = (DEVICE_KIND_DEVICE, DEVICE_KIND_CHANNEL)

#: **Exactly what a ``channel`` credential may call** — the chat verbs, and nothing else: no
#: read verb either (a bot has no business with the office core, another instance's history or
#: the subscribe lanes), so the arm sits before the read-tier opening for the peer arm's reason.
#: A membership test: a future verb joins only by an edit here.
CHANNEL_METHOD_ALLOWLIST: frozenset[str] = frozenset(
    {
        "runtime.channel.message",
        "runtime.chat.message",
        "runtime.chat.steer",
        "runtime.persona.instance.open_chat",
    }
)

#: The transport name the gateway listener tags its connections with. Named here
#: rather than imported from ``serve_socket`` for the reason
#: :func:`caller_for_connection` is duck-typed: this module must not import the
#: transport to answer a question about an object it was handed.
TRANSPORT_GATEWAY = "gateway"


@dataclass(frozen=True, slots=True)
class RpcCaller:
    """What the TRANSPORT proved about who is asking. Never built from params.

    Deliberately separate from ``RpcContext.connection_key``, whose own
    docstring already commits that field to being the SUBSCRIPTION identity —
    the name a teardown sweep uses to find the registrations it must drop. An
    authorization fact riding it would silently redefine a key two other systems
    index on, so the key is REPEATED here (a refusal has to be able to name the
    connection it refused) rather than borrowed.

    The default is the stdio owner, and that is the honest value rather than a
    convenient one. An ``RpcCaller`` can only be constructed by code already
    inside this process; nothing on either wire reaches the constructor. So a
    context assembled with no arguments describes an in-process caller, which is
    what the sibling ``transport: str = "stdio"`` default has always said. The
    transport builder — :func:`caller_for_connection`, the ONE place a live
    connection becomes a caller — always passes the value explicitly, so the
    default is never what a remote peer gets.
    """

    kind: str = CALLER_STDIO_OWNER
    connection_key: str | None = None
    transport: str = "stdio"
    #: Set only for :data:`CALLER_DEVICE`. The device's own id, so a refusal and
    #: a log line can name WHICH paired device was turned away — the fact an
    #: operator auditing a revoked phone needs and the one a bare
    #: ``connection_key`` cannot supply, because that key is minted per
    #: connection and means nothing across two of them.
    device_id: str | None = None
    #: The tier this caller HOLDS, read off its device record by the transport.
    #: ``None`` for every non-device caller, whose authority is its kind. This
    #: is the field Ruling A's "the tier is client security auth" becomes:
    #: fixed at the pairing ceremony, read off the authenticated connection,
    #: never off anything the request carries.
    device_tier: str | None = None
    #: Set only for :data:`CALLER_DEVICE`: the row's :data:`DEVICE_KINDS` word, and — for a
    #: ``channel`` — the persona instance ids it was bound to at pairing (TRUST, off the row).
    device_kind: str | None = None
    bound_instances: tuple[str, ...] = ()
    #: Set only for :data:`CALLER_PEER`. The OTHER install's id, as its row in
    #: ``gateway/peers.json`` names it — so a refusal can say which paired
    #: install was turned away, which is the fact an operator auditing a
    #: cross-install call needs and the one a per-connection key cannot supply.
    #: There is no ``peer_tier`` beside it, deliberately: a peer's authority is
    #: a membership in :data:`PEER_METHOD_ALLOWLIST`, and a tier field that
    #: nothing read would be a field that looked like a door.
    peer_install_id: str | None = None
    computer_id: str | None = None
    computer_grant: str | None = None
    #: The machine id the transport PROVED, off the credential ROW the hello was checked against
    #: (``SocketConnection.machine_id``), never off a frame; this machine's own for the loopback
    #: token. ``None`` for a caller that proves none (a channel), which routes under the marker.
    machine_id: str | None = None
    #: The serve's own namespace the handshake stamped on the connection (``SocketConnection.namespace``).
    namespace: str | None = None

    def describe(self) -> dict[str, Any]:
        """The caller as it appears on a log line or a refusal's ``data``.

        No secrets by construction: a kind, a transport, a connection key the
        server already echoes back to that same peer on ``hello_ok``, and — for
        a device — the id it named itself in the hello. The verifier that proved
        it has no field here and no field on ``DeviceRecord`` either.
        """

        payload = {
            "kind": self.kind,
            "transport": self.transport,
            "connection_key": self.connection_key,
        }
        if self.device_id is not None:
            payload["device_id"] = self.device_id
        if self.device_tier is not None:
            payload["device_tier"] = self.device_tier
        if self.device_kind == DEVICE_KIND_CHANNEL:
            payload["device_kind"] = self.device_kind
            payload["bound_instances"] = list(self.bound_instances)
        if self.peer_install_id is not None:
            payload["peer_install_id"] = self.peer_install_id
        if self.computer_id is not None:
            payload["computer_id"] = self.computer_id
            payload["computer_grant"] = self.computer_grant
        return payload

    def route_owner(self) -> str:
        """The ONE routing key a serve files this caller's per-connection state under.

        ``machine:<caller machine>/namespace:<namespace>/<kind>[:<proven id>]/<conn key>``: the WHOLE
        address every time, this serve's own namespace included although every connection shares it
        (owner 2026-11-24: "2 keep it all , its a consistent standard like how ip addresses and ports
        work"). Every map the serve keeps per
        connection (reply sinks, the stream hub, office / peer-directory / suggestion subscriptions,
        the inflight table, the Launcher answerer) is keyed on this string, because a bare ``conn-N``
        is not a caller: a paired phone and the local app on two listeners both held ``conn-1`` and
        got each other's answers
        (``RT-FU-A-PHONE-AND-THE-LOCAL-APP-ON-THE-SAME-CONNECTION-NUMBER-GET-EACH-OTHERS-ANSWERS``).
        Nothing else writes this format; a reader is handed the string and never rebuilds it.

        The segments follow the address order of ``agent_runtime.address`` (``machine:…`` first)
        because the owner ruled that routing checks both the machine id and the namespace
        (2026-11-23: "right it should be both"), machine first (2026-11-23: "starting with machine
        id"). The machine segment is the one the credential row bound the caller to (hermes
        ``RT-ACCOUNT-ONLY-A-CONNECTION-FROM-ANOTHER-MACHINE-THAN-THE-ONE-YOUR-DEVICE-PAIRED-WITH-IS-DROPPED-FIRST``):
        the hello was refused unless it named that machine, so the row's value is the proven one. A
        caller that proves none keeps the explicit :data:`ROUTE_MACHINE_UNPROVEN` marker: never a
        guess, never a value the request carries. The marker carries the REASON as a third word
        (owner 2026-11-24: "1 maybe they should be unproven reason: outside of spec but still function
        as usual?"): a ``channel`` row, the owner's external messaging gateway that the machine check
        exempts, routes :data:`ROUTE_MACHINE_OUTSIDE_SPEC`; any other caller no handshake stamped a
        machine on routes :data:`ROUTE_MACHINE_NOT_PROVEN` (:meth:`_route_machine`). The channel's
        calls are untouched: only the key names why. The kind and the id the
        transport proved (``device_id``, ``peer_install_id``, ``computer_id``) follow it; no new
        address kind is added for them (owner 2026-11-23: "No, keep it out"). The stdio owner has no
        connection and keeps ``stdio``.
        """

        if self.kind == CALLER_STDIO_OWNER:
            return ROUTE_OWNER_STDIO
        if self.kind == CALLER_LOCAL_CONSOLE:
            who = self.kind
        elif self.kind in _ROUTE_PROVEN_ID:
            who = f"{self.kind}:{getattr(self, _ROUTE_PROVEN_ID[self.kind])}"
        else:
            who = f"{CALLER_UNKNOWN}:{self.transport}"
        # MUTATION: drop the namespace segment and test_route_owner_writes_the_whole_address reddens.
        namespace = f"{ROUTE_NAMESPACE_KIND}:{self.namespace}" if self.namespace else ROUTE_NAMESPACE_UNPROVEN
        return f"{self._route_machine()}/{namespace}/{who}/{self.connection_key}"

    def _route_machine(self) -> str:
        """The machine segment of :meth:`route_owner`: the proven machine, else why there is none.

        The channel is read off the row's kind (trust), never off the transport or a frame.
        """

        if self.machine_id:
            return f"{ROUTE_MACHINE_KIND}:{self.machine_id}"
        # MUTATION: drop this arm and test_a_channel_that_proves_no_machine_routes_outside_spec reddens.
        if self.device_kind == DEVICE_KIND_CHANNEL:
            return ROUTE_MACHINE_OUTSIDE_SPEC
        return ROUTE_MACHINE_NOT_PROVEN


#: The field holding the id each stamped caller kind's transport PROVED (:func:`caller_for_connection`).
_ROUTE_PROVEN_ID: dict[str, str] = {
    CALLER_DEVICE: "device_id",
    CALLER_PEER: "peer_install_id",
    CALLER_COMPUTER: "computer_id",
}
#: The route owner of the in-process stdio pipe, which has no connection to key.
ROUTE_OWNER_STDIO = "stdio"
#: The caller-machine segment of :meth:`RpcCaller.route_owner` for a caller whose hello proves no
#: machine id (a channel; an unauthenticated connection). ``machine`` is ``agent_runtime.address.Kind.MACHINE``, spelled here because this
#: models-layer module may not import a store (a test pins the two equal); ``unproven`` is never a
#: minted machine id, which always opens with ``machine_identity.MACHINE_ID_PREFIX``.
ROUTE_MACHINE_KIND = "machine"
ROUTE_MACHINE_UNPROVEN = f"{ROUTE_MACHINE_KIND}:unproven"
#: The two reasons :meth:`RpcCaller.route_owner` writes after the shared :data:`ROUTE_MACHINE_UNPROVEN`
#: prefix: a ``channel`` sits outside the machine spec by design and works as usual; anything else
#: that proves no machine simply did not prove one.
ROUTE_MACHINE_OUTSIDE_SPEC = f"{ROUTE_MACHINE_UNPROVEN}:outside_spec"
ROUTE_MACHINE_NOT_PROVEN = f"{ROUTE_MACHINE_UNPROVEN}:not_proven"
#: ``agent_runtime.address.Kind.NAMESPACE``, spelled here for the same reason. The marker is for a
#: caller no handshake stamped; ``unproven`` is neither an ``acct-`` stamp nor ``base``.
ROUTE_NAMESPACE_KIND = "namespace"
ROUTE_NAMESPACE_UNPROVEN = f"{ROUTE_NAMESPACE_KIND}:unproven"


#: The machine owner at its own console, over the socket. Spelled as a value so
#: the grandfather clause is greppable rather than implicit in an absent check.
LOCAL_CONSOLE = RpcCaller(kind=CALLER_LOCAL_CONSOLE, transport="socket")
STDIO_OWNER = RpcCaller(kind=CALLER_STDIO_OWNER, transport="stdio")
UNKNOWN_CALLER = RpcCaller(kind=CALLER_UNKNOWN, transport="unknown")

#: The operator at the install's own shell (Stage A4's mirror). ``transport``
#: says ``cli`` because there is no wire: the argv reached this process from a
#: terminal the machine owner already controls, or from ``serve.py``'s argv lane
#: on a socket that already passed the HMAC. Either way the caller IS the
#: console, and this value is the greppable spelling of that grandfather clause.
#:
#: It is a CONSTANT and takes no arguments on purpose. Deriving the CLI's
#: identity from anything the invocation carries — ``--requested-by``, an env
#: var, a config key — would rebuild the self-declaration hole one door over.
CLI_CONSOLE = RpcCaller(kind=CALLER_LOCAL_CONSOLE, transport="cli")


def caller_for_connection(connection: Any) -> RpcCaller:
    """Turn a live serve connection into the one authorization fact it proves.

    ``None`` is stdio: ``serve.py``'s dispatcher passes the connection it is
    answering for, and there is no connection object on the owner's own pipe.

    ``authenticated`` is READ rather than assumed, even though
    ``ServeSocketServer`` only enters a connection into ``_connections`` after
    ``verify_hello_proof`` succeeds. The check costs one attribute read and makes
    the claim local: a future transport that hands the dispatcher a
    pre-handshake connection gets ``unknown`` instead of silently inheriting a
    guarantee it never made. Duck-typed on ``getattr`` for the same reason the
    two fields beside it are — this must not import the socket module to answer a
    question about an object it was handed.

    **Stage A5's arm, and the structural guard under it.** A gateway connection
    carries a ``device_id`` / ``device_tier`` pair the handshake stamped after
    the device's proof verified, and it becomes a :data:`CALLER_DEVICE` with the
    tier its record holds. The guard is the second half: a connection whose
    transport says ``gateway`` and which carries NO usable device stamp is
    ``unknown``, never ``local_console``. Without that line the default arm
    below would hand a remote peer the machine owner's authority the moment any
    future change let a gateway connection through with an empty stamp — and
    "the wrong default is one refactor away" is exactly the shape this lane
    keeps retiring. The grandfathered ``local_console`` therefore requires
    ``transport != "gateway"``, which is a property of the LISTENER the peer
    reached rather than of anything the peer said.

    **Stage 6's arm sits FIRST among the stamped ones, and a connection that
    carries both stamps is ``unknown``.** The gateway handshake writes exactly
    one of them — a hello naming a device credential and a hello naming a peer
    credential are different frames and the authenticator refuses a frame that
    is both — so a connection wearing two identities is a state the transport
    does not produce. It is answered anyway, and answered with the least
    authority, because the alternative is an ordering that decides which
    identity wins: a rule like "peer beats device" is a rule somebody can flip,
    and the flip would be invisible.
    """

    if connection is None:
        return STDIO_OWNER
    transport = str(getattr(connection, "transport", "stdio") or "stdio")
    key = getattr(connection, "key", None)
    key = key if isinstance(key, str) and key else None
    if not bool(getattr(connection, "authenticated", False)):
        return RpcCaller(kind=CALLER_UNKNOWN, connection_key=key, transport=transport)
    device_id = getattr(connection, "device_id", None)
    device_id = device_id if isinstance(device_id, str) and device_id else None
    device_tier = getattr(connection, "device_tier", None)
    device_tier = device_tier if device_tier in TIERS else None
    peer_install_id = getattr(connection, "peer_install_id", None)
    peer_install_id = (
        peer_install_id if isinstance(peer_install_id, str) and peer_install_id else None
    )
    computer_id = getattr(connection, "computer_id", None)
    computer_id = computer_id if isinstance(computer_id, str) and computer_id else None
    computer_grant = getattr(connection, "computer_grant", None)
    computer_grant = computer_grant if computer_grant in COMPUTER_GRANTS else None
    # The ROW's machine id the handshake stamped after the address check, never a frame's.
    machine_id = getattr(connection, "machine_id", None)
    machine_id = machine_id if isinstance(machine_id, str) and machine_id else None
    namespace = getattr(connection, "namespace", None)
    namespace = namespace if isinstance(namespace, str) and namespace else None
    stamps = sum(value is not None for value in (peer_install_id, device_id, computer_id))
    if stamps > 1 or (computer_id is not None and computer_grant is None):
        # Two identities, or a computer without a grant it may hold: the transport does
        # not produce either, and the answer is the least authority.
        return RpcCaller(kind=CALLER_UNKNOWN, connection_key=key, transport=transport)
    if computer_id is not None:
        return RpcCaller(
            kind=CALLER_COMPUTER,
            connection_key=key,
            transport=transport,
            computer_id=computer_id,
            computer_grant=computer_grant,
            machine_id=machine_id,
            namespace=namespace,
        )
    if peer_install_id is not None:
        return RpcCaller(
            kind=CALLER_PEER,
            connection_key=key,
            transport=transport,
            peer_install_id=peer_install_id,
            machine_id=machine_id,
            namespace=namespace,
        )
    if device_id is not None and device_tier is not None:
        # An unrecognised kind word reads as ``channel`` — the NARROWER one — never as a plain
        # device: least privilege, ``store.decode_device``'s rule for an unknown kind.
        kind = getattr(connection, "device_kind", None) or DEVICE_KIND_DEVICE
        kind = kind if kind in DEVICE_KINDS else DEVICE_KIND_CHANNEL
        bound = getattr(connection, "bound_instances", None) or ()
        return RpcCaller(
            kind=CALLER_DEVICE,
            connection_key=key,
            transport=transport,
            device_id=device_id,
            device_tier=device_tier,
            device_kind=kind,
            bound_instances=tuple(str(item) for item in bound if isinstance(item, str) and item),
            machine_id=machine_id,
            namespace=namespace,
        )
    if transport == TRANSPORT_GATEWAY:
        return RpcCaller(kind=CALLER_UNKNOWN, connection_key=key, transport=transport)
    return RpcCaller(
        kind=CALLER_LOCAL_CONSOLE, connection_key=key, transport=transport, machine_id=machine_id,
        namespace=namespace,
    )


# ── the decision (Stage A3) ──────────────────────────────────────────────────

#: The caller does not hold the tier this verb wants. CONTRACT, not prose: the
#: launcher's decoders branch on ``data.reason`` first and the numeric code
#: second, so this string is as much a shape as the frame around it.
REASON_SCOPE_DENIED = "scope_denied"
#: The verb declared a tier this build does not know. A programming error
#: surfaced as a refusal rather than as an allow — see :func:`authorize_call`.
REASON_UNKNOWN_TIER = "unknown_tier"

#: Kinds whose authority IS their kind: the machine owner, at its own pipe or
#: over its own loopback socket. A3 landed the enforcement point with this set
#: covering every caller that existed, so nothing observable moved. Stage A5
#: does not touch it — the local launcher, the CLI and every test are as
#: grandfathered as they were — it adds a kind BESIDE it whose authority is a
#: stored tier rather than a membership.
_CONSOLE_KINDS = frozenset({CALLER_STDIO_OWNER, CALLER_LOCAL_CONSOLE})


def is_machine_owner(caller: RpcCaller | None) -> bool:
    """Is *caller* the machine owner itself, at its own pipe or loopback socket?

    The one answer to "may this connection stand for this device's own Eternia"
    (``launcher_app_functions.device_local_launcher_link``): a paired device, a peer, a
    computer on the reverse lane and an unplaced caller are not."""

    return caller is not None and caller.kind in _CONSOLE_KINDS


@dataclass(frozen=True, slots=True)
class CallAuthorization:
    """The answer, with the reason spelled for a machine."""

    ok: bool
    reason: str
    tier: str
    caller_kind: str
    #: The operator-facing sentence, when the dispatcher's default one would be
    #: WRONG rather than merely terse. It is set by exactly one arm — the
    #: machine-owner restriction (WS4) — because that is the one refusal where
    #: "requires the console tier" is false: the caller may well HOLD console
    #: and be refused anyway. Prose only, and deliberately not on
    #: :meth:`refusal_data`: a message is for an operator's eyes and is free to
    #: change, while ``reason`` is the contract a client branches on.
    #:
    #: ``None`` everywhere else, so the dispatcher's own sentence stays the
    #: default and no existing refusal's wording moves.
    detail: str | None = None

    def refusal_data(self) -> dict[str, Any]:
        """The ``data`` block of the typed refusal. ``reason`` leads because
        that is what a client branches on."""

        return {"reason": self.reason, "tier": self.tier, "caller": self.caller_kind}


def _access_arm(resolved: RpcCaller, name: str, tier: str) -> CallAuthorization | None:
    """The "Allow access" arm, ``None`` to go on to the next arm.

    While this install's access is off (``gateway_access.gateway_access_allowed``), a ``device`` caller of
    either kind and a ``peer`` caller are refused ``access_off`` for every verb outside
    :data:`ACCESS_OFF_ANSWERS`; an exempt verb goes on to the arms below like any call. Console kinds and a
    ``computer`` caller (on a phone, whose access is its grants) never reach the read. Asked after the
    machine-owner arm and before the channel, peer and read arms, so nothing they admit escapes it.
    """

    from agent_runtime.devices.gateway_access import REASON_ACCESS_OFF, gateway_access_allowed, is_remote_user

    # MUTATION: answer every kind here (drop ``is_remote_user``) and
    # test_access_off_leaves_the_console_and_a_computer_answered reddens.
    if not is_remote_user(resolved) or (name and name in ACCESS_OFF_ANSWERS):
        return None
    if gateway_access_allowed():
        return None
    return CallAuthorization(
        ok=False,
        reason=REASON_ACCESS_OFF,
        tier=tier,
        caller_kind=resolved.kind,
        detail=f"{name or 'this call'} is refused: this computer's Allow access is off",
    )


def _channel_arm(resolved: RpcCaller, name: str, tier: str) -> CallAuthorization | None:
    """The channel arm (RT-EXTERNAL-GATEWAY-CHANNEL-CREDENTIAL), ``None`` for any other caller.

    Asked BEFORE the read opening, for the peer arm's reason — a bot answered after it would
    inherit the whole read surface. Which INSTANCE a chat verb names is
    ``gateway_channel.channel_target_refusal``'s, at dispatch.
    """

    # ``kind`` first: a caller that is no device need not carry ``device_kind`` at all.
    if resolved.kind != CALLER_DEVICE or resolved.device_kind != DEVICE_KIND_CHANNEL:
        return None
    admitted = bool(name) and name in CHANNEL_METHOD_ALLOWLIST and resolved.device_tier == TIER_CONSOLE
    return CallAuthorization(
        ok=admitted,
        reason="channel_allowlisted" if admitted else REASON_SCOPE_DENIED,
        tier=tier,
        caller_kind=resolved.kind,
        detail=None if admitted else (
            f"{name or 'this call'} is not a chat verb; a channel credential may only relay "
            "chat turns to the persona instances it is bound to"
        ),
    )


def _computer_arm(resolved: RpcCaller, name: str, tier: str) -> CallAuthorization | None:
    """The computer arm (review w1118a.79), ``None`` for any other caller.

    Placed like the peer arm, BEFORE the read opening: a computer is answered only as one of the
    phone's own account's computers (the paired-device rule for a ``console``-tier device), and any
    other grant word is refused, fail closed (hermes row
    ``RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN``).
    """

    if resolved.kind != CALLER_COMPUTER:
        return None
    # MUTATION: admit any grant word here and test_reverse_grant's retired-level test sees a computer
    # stamped ``look`` answered a console verb.
    admitted = resolved.computer_grant == COMPUTER_GRANT_ACCOUNT and paired_device_answers(TIER_CONSOLE, name, tier)
    return CallAuthorization(
        ok=admitted,
        reason="computer_account" if admitted else REASON_SCOPE_DENIED,
        tier=tier,
        caller_kind=resolved.kind,
        detail=None if admitted else (
            f"{name or 'this call'} is not open to a computer this phone granted "
            f"{resolved.computer_grant or 'nothing'}"
        ),
    )


def paired_device_answers(held_tier: str | None, name: str, tier: str) -> bool:
    """THE paired-device rule: is a device holding *held_tier* answered verb *name* at *tier*?

    Read verbs are open; a console verb wants a held ``console``; a ``LOCAL_CONSOLE_METHODS`` verb
    is refused however strong the credential, and an unknown tier is refused. The device arm and
    the computer arm's account level both answer by this one function (never a copied list).
    """

    if name and name in LOCAL_CONSOLE_METHODS:
        return False
    if tier not in TIERS or held_tier not in TIERS:
        return False
    return tier == TIER_READ or held_tier == tier


def _unplaced_arm(resolved: RpcCaller, tier: str) -> CallAuthorization | None:
    """A caller the transport could not place is refused every verb, ``None`` for any other caller.

    Asked BEFORE the read opening, so ``unknown`` never inherits the read surface (hermes row
    ``RT-FU-HERMES-PAIRS-A-DEVICE-ONLY-AT-FULL-CONTROL-WITH-NO-VIEW-ONLY-LEVEL``); no transport produces
    one today (``test_no_transport_hands_the_dispatcher_an_unplaced_caller``).
    """

    # MUTATION: answer ``None`` here and test_an_unplaced_caller_is_refused_a_read_verb sees the read
    # opening answer a caller the transport could not place.
    if resolved.kind != CALLER_UNKNOWN:
        return None
    return CallAuthorization(ok=False, reason=REASON_SCOPE_DENIED, tier=tier, caller_kind=resolved.kind)


def _peer_arm(resolved: RpcCaller, name: str, normalized: str) -> CallAuthorization:
    """A peer is answered from :data:`PEER_METHOD_ALLOWLIST` and nothing else; the verb's tier does not enter."""

    if name and name in PEER_METHOD_ALLOWLIST:
        return CallAuthorization(ok=True, reason="peer_allowlisted", tier=normalized, caller_kind=resolved.kind)
    return CallAuthorization(ok=False, reason=REASON_SCOPE_DENIED, tier=normalized, caller_kind=resolved.kind)


def authorize_call(tier: str, caller: RpcCaller | None, *, method: str | None = None) -> CallAuthorization:
    """May *caller* run a verb declared at *tier*?

    ``caller is None`` is :data:`UNKNOWN_CALLER`, NOT the owner. Every production
    construction site fills the field; a ``None`` arriving here means somebody
    built a context by a path that never asked the transport, and the ruling's
    own words for "I do not know who this is" are refuse-console-verbs.

    An unrecognised TIER refuses too. The temptation is to wave it through as a
    typo — but a typo in a registration is exactly the case where a door is open
    and nobody meant it to be, and this arm is unreachable anyway because
    :func:`serve_rpc.method` rejects an unknown tier at import.

    Read verbs are open to every caller the transport PLACED, and to nobody
    else: an ``unknown`` caller is refused every verb, read verbs included
    (hermes row ``RT-FU-HERMES-PAIRS-A-DEVICE-ONLY-AT-FULL-CONTROL-WITH-NO-VIEW-ONLY-LEVEL``,
    owner 2026-11-23). No transport hands the dispatcher one today
    (``test_no_transport_hands_the_dispatcher_an_unplaced_caller``), so the arm
    costs nothing and closes the one door a future transport could open by
    forgetting a stamp. An ``admin`` tier, if the skills install sub-phase ever
    needs one, is still R11's question and still not answered by adding a
    constant here on the way past.

    **The device arm is A5.** A device's authority is not its KIND but the
    ``device_tier`` the transport read off ``gateway/devices.json``, which was
    fixed at a pairing ceremony only an operator at this install's own machine
    can run, and every pairing writes ``console``: a stored row holding any
    other word is no device at all (``serve_gateway_auth.store.decode_device``)
    and is refused at the handshake. A revoked or unpaired device never reaches
    this function as a device at all, and if one ever did it would arrive as
    ``unknown`` and be refused, which is the ruling's own words for "I do not
    know who this is".

    **The peer arm is Stage 6, and its POSITION is the load-bearing part.** It
    runs before the read-tier arm, because the read arm is open to every placed
    caller — that is its whole point, and A5 kept it deliberately — so a peer evaluated
    after it would inherit the entire read surface of this runtime: the office
    core, the subscribe lane, every read verb that has not been written yet.
    That is not what an operator approves when they approve an edge between two
    installs, and it is not what 06's exclusion describes. So a peer is answered
    from :data:`PEER_METHOD_ALLOWLIST` and from nothing else, and the tier the
    verb declares does not enter into it.

    **The machine-owner arm is WS4, and it is a RESTRICTION rather than a
    grant** — the only arm here that can turn an allow into a refusal for a
    caller whose credential is strong enough. A verb in
    :data:`LOCAL_CONSOLE_METHODS` is answerable only to the machine owner's own
    kinds, so a paired device holding ``console`` — which every other console
    verb admits, deliberately — is refused these two with the same typed
    ``scope_denied`` the launcher's decoders already branch on. See that set's
    comment for why a tier could not have said this.

    **The access arm is "Allow access" off** (:func:`_access_arm`), right after the machine-owner arm:
    a second RESTRICTION, refusing your devices and installs ``access_off`` outside
    :data:`ACCESS_OFF_ANSWERS` while this computer's own Eternia says they may not use it.

    ``method`` is therefore REQUIRED in practice for a peer and optional in the
    signature, and the asymmetry is intentional: every other caller kind is
    decided by tier alone, so forcing the argument on all of them would rewrite
    call sites that have no use for it (the A4 CLI mirror asks "may the console
    run a console verb", a question with no method in it). A peer arriving with
    no method name is REFUSED rather than defaulted — absence of a name is
    absence of a decision, and the module's second rule is that absence of a
    decision is never an allow.
    """

    resolved = caller if caller is not None else UNKNOWN_CALLER
    normalized = str(tier or "").strip() or TIER_CONSOLE
    if normalized not in TIERS:
        return CallAuthorization(
            ok=False,
            reason=REASON_UNKNOWN_TIER,
            tier=normalized,
            caller_kind=resolved.kind,
        )
    name = str(method or "").strip()
    # **The machine-owner arm (WS4), and its POSITION is load-bearing.** It runs
    # before every other arm — before the peer allowlist, before the read-tier
    # opening, before the device equality — because each of those answers a
    # question about STRENGTH or about one caller kind, and this one is a
    # restriction that must hold across all of them. Placed after the device arm
    # it would be unreachable for exactly the caller it exists to refuse (a
    # ``console`` device compares equal and returns), which is the bug the
    # comment on :data:`LOCAL_CONSOLE_METHODS` records.
    #
    # No method name is NOT a hole: the CLI mirror (Stage A4) asks with none and is
    # already the machine owner; every caller this set refuses arrives through
    # :func:`serve_rpc.handle_request`, which passes the name unconditionally.
    if name and name in LOCAL_CONSOLE_METHODS and resolved.kind not in _CONSOLE_KINDS:
        return CallAuthorization(
            ok=False,
            reason=REASON_SCOPE_DENIED,
            tier=normalized,
            caller_kind=resolved.kind,
            detail=(
                f"{name} is answerable only to this install's own console; "
                f"a {resolved.kind} caller is refused however it is paired"
            ),
        )
    if (access := _access_arm(resolved, name, normalized)) is not None:
        return access
    if (channel := _channel_arm(resolved, name, normalized)) is not None:
        return channel
    if (computer := _computer_arm(resolved, name, normalized)) is not None:
        return computer
    if resolved.kind == CALLER_PEER:
        return _peer_arm(resolved, name, normalized)
    if (unplaced := _unplaced_arm(resolved, normalized)) is not None:
        return unplaced
    if normalized == TIER_READ:
        return CallAuthorization(
            ok=True, reason="read_tier", tier=normalized, caller_kind=resolved.kind
        )
    if resolved.kind == CALLER_DEVICE:
        # ``in TIERS`` as well as the equality, because a tier this build does
        # not know must refuse rather than compare-unequal-and-fall-through to
        # some later arm. There is no later arm today; there is no reason to
        # depend on that staying true.
        if paired_device_answers(resolved.device_tier, name, normalized):
            return CallAuthorization(
                ok=True,
                reason="device_tier",
                tier=normalized,
                caller_kind=resolved.kind,
            )
        return CallAuthorization(
            ok=False,
            reason=REASON_SCOPE_DENIED,
            tier=normalized,
            caller_kind=resolved.kind,
        )
    if resolved.kind in _CONSOLE_KINDS:
        return CallAuthorization(
            ok=True,
            reason="console_grandfathered",
            tier=normalized,
            caller_kind=resolved.kind,
        )
    return CallAuthorization(
        ok=False,
        reason=REASON_SCOPE_DENIED,
        tier=normalized,
        caller_kind=resolved.kind,
    )


# ── the backstop (Stage A6) ──────────────────────────────────────────────────

#: The grandfather clause for a service call that named no caller. Spelled as a
#: value, and as the SAME value the CLI doors already mint, so "this call was
#: not authorized by anything" is greppable rather than implicit in a default
#: argument. Every existing caller of the two service functions is exactly this:
#: an operator at the install's own shell, or a test standing in for one.
SERVICE_DEFAULT_CALLER = CLI_CONSOLE


def service_backstop(
    caller: RpcCaller | None, *, method: str, tier: str = TIER_CONSOLE
) -> CallAuthorization | None:
    """The SERVICE-boundary check: ``None`` to proceed, the refusal otherwise.

    Stage A6 of the authorization-chokepoint plan, built 2026-08-30 under the
    wave's ruling. Ruling A picked (b) — the gate goes at the RPC front door,
    where the transport's proof is — and this is NOT that gate and must not be
    mistaken for it. It is option (c)'s second half: **a narrow, non-bypassable
    assertion that a decision was made**, evaluated by the same predicate, at
    the boundary the two write verbs actually live at.

    WHAT IT BUYS, precisely, because a second check that buys nothing is worse
    than no second check. The front-door gate is a property of the DISPATCHER:
    it runs because ``handle_request`` calls :func:`authorize_call` before
    dispatch, and because ``@method`` recorded the right tier. Both of those are
    one edit away from being wrong in a way no service test would see — a method
    re-registered at ``read`` by a typo, a future transport that reaches a
    handler by another path, a refactor that moves dispatch. This check is a
    property of the FUNCTION: it runs whoever called it and however they got
    there, so the level-mutating verbs cannot be reached by a caller the policy
    refuses, even from a lane that forgot to ask.

    WHY IT IS NOT SELF-DECLARATION, which is the one way a second check could
    make things worse. ``caller`` is an :class:`RpcCaller`, and the services take
    their request as a ``params`` DICT. No JSON a client sends can become one:
    the handlers pass ``context.caller``, which only the transport builder mints,
    and the CLI doors pass the :data:`CLI_CONSOLE` constant, which takes no
    arguments precisely so nothing on the invocation can steer it. The gate's
    first rule — read the tier off the caller, never off the request — holds
    here by the same mechanism it holds there.

    ``caller is None`` is the GRANDFATHER, and it is the one place in this module
    where absence is not a refusal. That is deliberate and it is bounded: the
    services have ~60 existing call sites, every one of them an operator at this
    install's own shell or a test standing in for one, and Ruling A's own
    sentencing on option (c) named the alternative — rewriting all of them — as
    the reason (c) was not taken. So the default is :data:`SERVICE_DEFAULT_CALLER`
    and it is a VALUE, not an absent check: the answer to "what authority did
    this call run under" is always a caller kind that appears in the refusal
    data, never a shrug. Note the asymmetry with :func:`authorize_call`, where
    ``None`` is ``unknown`` and refused — there, ``None`` means a transport
    failed to place a caller it was answering for, which is a fact about a live
    connection; here it means no wire was involved at all.
    """

    decision = authorize_call(tier, caller or SERVICE_DEFAULT_CALLER, method=method)
    return None if decision.ok else decision
