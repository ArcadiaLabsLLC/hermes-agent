"""WHO may call WHAT: the front-door authorization arms for the method lane (the caller words live in ``agent_runtime.vocabulary``).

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
``CONSOLE_KINDS`` was not touched — because a device's authority was added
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

from agent_runtime.serve_methods.authorization.callers import CONSOLE_KINDS
from agent_runtime.serve_methods.authorization.method_tables import (
    ACCESS_OFF_ANSWERS,
    CHANNEL_METHOD_ALLOWLIST,
    LOCAL_CONSOLE_METHODS,
    PEER_METHOD_ALLOWLIST,
)
from agent_runtime.vocabulary import (
    CALLER_COMPUTER,
    CALLER_DEVICE,
    CALLER_PEER,
    CALLER_UNKNOWN,
    COMPUTER_GRANT_ACCOUNT,
    DEVICE_KIND_CHANNEL,
    REASON_SCOPE_DENIED,
    REASON_UNKNOWN_TIER,
    TIERS,
    TIER_CONSOLE,
    TIER_READ,
    UNKNOWN_CALLER,
    CallAuthorization,
    RpcCaller,
)

__layer__ = "models"

__all__ = ["authorize_call", "paired_device_answers"]


def _access_arm(resolved: RpcCaller, name: str, tier: str) -> CallAuthorization | None:
    """The "Allow access" arm, ``None`` to go on to the next arm.

    While this install's access is off (``gateway_access.gateway_access_allowed``), a ``device`` caller of
    either kind and a ``peer`` caller are refused ``access_off`` for every verb outside
    :data:`ACCESS_OFF_ANSWERS`; an exempt verb goes on to the arms below like any call. Console kinds and a
    ``computer`` caller (on a phone, whose access is its grants) never reach the read. Asked after the
    machine-owner arm and before the channel, peer and read arms, so nothing they admit escapes it.
    """

    from agent_runtime.devices import REASON_ACCESS_OFF, gateway_access_allowed, is_remote_user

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
    if name and name in LOCAL_CONSOLE_METHODS and resolved.kind not in CONSOLE_KINDS:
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
    if resolved.kind in CONSOLE_KINDS:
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
