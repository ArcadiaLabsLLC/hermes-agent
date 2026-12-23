"""Who is calling: the caller words every RPC feature speaks.

The tiers a verb declares, the caller kinds a transport can prove, the device kinds and computer
grant a credential row holds, and :class:`RpcCaller`, the one value a transport builds from what it
proved and every per-connection map keys on (:meth:`RpcCaller.route_owner`). Split out of
``agent_runtime/serve_methods/authorization/`` (owner 2026-12-11, call authorization moves to the serve):
the words sit here at the bottom so every feature that names a caller imports them downward, and
the authorization arms that judge a caller (``serve_methods.authorization.authorize_call``,
``caller_for_connection``, the method allowlists) keep their own module.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__layer__ = "models"

__all__ = [
    "AGENT_CALLER",
    "AGENT_SUBJECT_PROVIDER",
    "CALLER_COMPUTER",
    "CALLER_DEVICE",
    "CALLER_LOCAL_CONSOLE",
    "CALLER_PEER",
    "CALLER_STDIO_OWNER",
    "CALLER_UNKNOWN",
    "CLI_CONSOLE",
    "COMPUTER_GRANTS",
    "COMPUTER_GRANT_ACCOUNT",
    "DEVICE_KINDS",
    "DEVICE_KIND_CHANNEL",
    "DEVICE_KIND_DEVICE",
    "CHANNEL_SUBJECT_PROVIDER",
    "DEVICE_SUBJECT_PROVIDER",
    "LENS_CALLER",
    "LENS_SUBJECT_PROVIDER",
    "MESSAGING_SUBJECT_PROVIDER",
    "LOCAL_CONSOLE",
    "PEER_REQUESTED_BY_PREFIX",
    "ROUTE_MACHINE_KIND",
    "ROUTE_MACHINE_NOT_PROVEN",
    "ROUTE_MACHINE_OUTSIDE_SPEC",
    "ROUTE_MACHINE_UNPROVEN",
    "ROUTE_NAMESPACE_KIND",
    "ROUTE_NAMESPACE_UNPROVEN",
    "ROUTE_OWNER_STDIO",
    "STDIO_OWNER",
    "TIERS",
    "TIER_CONSOLE",
    "TIER_READ",
    "TRANSPORT_GATEWAY",
    "UNKNOWN_CALLER",
    "RpcCaller",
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
#: The ``--requested-by`` prefix a peer-executed turn carries. Beside
#: ``gateway_device`` (a device's, hardcoded in :func:`agent_runtime.chat_turn.engine.chat_turn.lower_chat_message`)
#: and ``agent:<session>`` (a local relay's, ``tools/agent_chat_tool``). The
#: install id after the colon is the ONE variable part, and it is the reason
#: this is a prefix rather than a constant: an operator on B reading their own
#: chat has to be able to see WHICH paired install asked, and "a peer" would not
#: tell them.
PEER_REQUESTED_BY_PREFIX = "peer:"
#: A paired COMPUTER driving this phone over a lane the phone dialled
#: (``agent_runtime.peer_calls.reverse_lane``). Its authority is the phone's account-level grant, answered
#: by :func:`_computer_arm` as a ``console``-tier paired device; it carries no tier of its own.
CALLER_COMPUTER = "computer"
#: A caller the transport could not place. Minted by tests, by the defensive arm
#: of :func:`caller_for_connection`, and — the arm Stage A5 adds — by a gateway
#: connection that somehow reached the dispatcher without a device stamp. It is
#: refused every verb, read verbs included (:func:`authorize_call`).
CALLER_UNKNOWN = "unknown"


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
#: ``chat`` word reads as no grant (its computer's hello is refused). ``peer_calls.grants`` reads it here.
COMPUTER_GRANTS: tuple[str, ...] = (COMPUTER_GRANT_ACCOUNT,)

#: **What a paired device row IS** (``RT-EXTERNAL-GATEWAY-CHANNEL-CREDENTIAL``, plan
#: ``planned/external-gateway-namespace-access-2026-11-05.md`` §2 D1, owner ruling C 2026-11-05).
#: ``device`` is a person's screen (every row written before the rule reads as one); ``channel``
#: is the owner's own external gateway — a bot process that relays a platform's messages to the
#: persona instances it was bound to at pairing. A channel holds ``console`` (a chat turn runs
#: tools; ``rpc_methods/chat.py`` says why nothing lower is honest), and its KIND narrows it twice:
#: to :data:`CHANNEL_METHOD_ALLOWLIST`, and (``agent_runtime.messaging.upstream_gateway.gateway_channel``) to its bound
#: instances. Scope narrows WHICH agent, never what the agent may do.
DEVICE_KIND_DEVICE = "device"
DEVICE_KIND_CHANNEL = "channel"
DEVICE_KINDS: tuple[str, ...] = (DEVICE_KIND_DEVICE, DEVICE_KIND_CHANNEL)
#: The provider word of the subject a paired device's turns are submitted under on the session authority
#: (``auth:v1:[provider, namespace, account]``). Only this machine's own processes can mint one.
DEVICE_SUBJECT_PROVIDER = "eternia-device"
#: The same, for a Lens monitor's turns.
LENS_SUBJECT_PROVIDER = "eternia-lens"
#: The same, for what an agent sends another agent: ``[provider, install, agent instance]``.
AGENT_SUBJECT_PROVIDER = "eternia-agent"
#: The same, for a chat platform's sender (``[provider, platform, user id]``): held as an outsider's turn is.
MESSAGING_SUBJECT_PROVIDER = "eternia-messaging"
#: An external gateway of the owner's (a ``channel`` credential), as the user of its own turns: its device id.
CHANNEL_SUBJECT_PROVIDER = "eternia-channel"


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
    #: The account its pairing bound the device to, when a turn's admission proves it (the relay's subject names it).
    client_scope: str | None = None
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

        The segments follow the address order of ``agent_runtime.vocabulary.address`` (``machine:…`` first)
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
#: machine id (a channel; an unauthenticated connection). ``machine`` is ``agent_runtime.vocabulary.address.Kind.MACHINE``, spelled here because this
#: models-layer module may not import a store (a test pins the two equal); ``unproven`` is never a
#: minted machine id, which always opens with ``machine_identity.MACHINE_ID_PREFIX``.
ROUTE_MACHINE_KIND = "machine"
ROUTE_MACHINE_UNPROVEN = f"{ROUTE_MACHINE_KIND}:unproven"
#: The two reasons :meth:`RpcCaller.route_owner` writes after the shared :data:`ROUTE_MACHINE_UNPROVEN`
#: prefix: a ``channel`` sits outside the machine spec by design and works as usual; anything else
#: that proves no machine simply did not prove one.
ROUTE_MACHINE_OUTSIDE_SPEC = f"{ROUTE_MACHINE_UNPROVEN}:outside_spec"
ROUTE_MACHINE_NOT_PROVEN = f"{ROUTE_MACHINE_UNPROVEN}:not_proven"
#: ``agent_runtime.vocabulary.address.Kind.NAMESPACE``, spelled here for the same reason. The marker is for a
#: caller no handshake stamped; ``unproven`` is neither an ``acct-`` stamp nor ``base``.
ROUTE_NAMESPACE_KIND = "namespace"
ROUTE_NAMESPACE_UNPROVEN = f"{ROUTE_NAMESPACE_KIND}:unproven"


#: The machine owner at its own console, over the socket. Spelled as a value so
#: the grandfather clause is greppable rather than implicit in an absent check.
LOCAL_CONSOLE = RpcCaller(kind=CALLER_LOCAL_CONSOLE, transport="socket")
STDIO_OWNER = RpcCaller(kind=CALLER_STDIO_OWNER, transport="stdio")
UNKNOWN_CALLER = RpcCaller(kind=CALLER_UNKNOWN, transport="unknown")
#: A Lens monitor's turn: nobody's standing (every call is refused it, like any unplaced caller), named so the
#: ``public_access`` hold can leave agent changes to Lens's own act gate while that gate judges the turn.
LENS_CALLER = RpcCaller(kind=CALLER_UNKNOWN, transport="lens")
#: A turn another agent's request or reply started, from here or a paired install: nobody's standing either.
AGENT_CALLER = RpcCaller(kind=CALLER_UNKNOWN, transport="agent")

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
