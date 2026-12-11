"""Where an agent request goes: one route from the target an agent names (plan D4).

Plan ``docs/agent-runtime-harness/planned/agent-request-runs-on-its-targets-own-serve-2026-12-04.md`` §2 D4,
row ``RT-FU-AN-AGENT-REQUEST-REACHES-ITS-TARGET-BY-ONE-ROUTE-FROM-THE-ADDRESS``. :func:`route` answers one of
three things for the text an agent wrote, and dials nothing:

- :class:`HereTarget` — the agent is on this machine: an instance address whose machine and namespace are
  :func:`agent_runtime.install_roots.here`, or a bare name or ``personainst_*`` handle (resolved on this machine
  only by the caller's own roster; owner 2026-12-04: a bare name never reaches another machine);
- :class:`PeerTarget` — an instance address whose machine is a usable paired machine's ``machine_id`` in
  this same namespace (the pairing is account-checked and every hello checks the namespace, so a peer is
  always this account; no request crosses accounts);
- :class:`RouteRefusal` — anything else, with a typed reason, before any dial.

The workspace is never part of an address. The old ``@install/target`` spelling is not an address and
refuses (no legacy path: look the agent up and send to the address its row carries).
"""

from __future__ import annotations

from dataclasses import dataclass

from agent_runtime.vocabulary import AddressError, Kind, parse
from agent_runtime.install_roots import here
from agent_runtime import devices
from agent_runtime.devices import REASON_MACHINE_NOT_PAIRED, REASON_UNKNOWN_INSTALL, TargetRefusal, resolve_install_ref

__layer__ = "stores"

__all__ = [
    "REASON_MALFORMED_ADDRESS",
    "REASON_NOT_AN_ADDRESS",
    "REASON_NOT_HERE",
    "REASON_OTHER_NAMESPACE",
    "HereTarget",
    "PeerTarget",
    "RouteRefusal",
    "route",
]

#: ``@x/y``: the retired install-qualified spelling, or any text with a ``/`` that is no address.
REASON_NOT_AN_ADDRESS = "not_an_address"
#: An address that does not name exactly one agent instance (``machine:…/namespace:…/persona-instance:…``).
REASON_MALFORMED_ADDRESS = "malformed_address"
#: An address in another namespace: another account's data, or another root on a machine.
REASON_OTHER_NAMESPACE = "other_namespace"
#: A bare name no agent on this machine answers to; it never falls through to a paired machine.
REASON_NOT_HERE = "not_here"

_LOOKUP_HINT = (
    "Look the agent up with agent_chat_threads (machine= for a paired machine) and send to its address."
)
_INSTANCE_CHAIN = (Kind.MACHINE, Kind.NAMESPACE, Kind.PERSONA_INSTANCE)


@dataclass(frozen=True, slots=True)
class HereTarget:
    """An agent on this machine. ``name`` is what the local roster resolves: an instance id or a bare name."""

    name: str
    #: The address the target was named by, or ``""`` for a bare name.
    address: str = ""


@dataclass(frozen=True, slots=True)
class PeerTarget:
    """An agent on a usable paired machine of this account, dialled by the edge's ``install_id``."""

    install_id: str
    display_name: str
    #: The far instance id, sent as ``peer.agent_chat.execute``'s ``target``.
    target: str
    address: str


@dataclass(frozen=True, slots=True)
class RouteRefusal:
    reason: str
    message: str
    candidates: tuple[str, ...] = ()


def _looks_like_address(text: str) -> bool:
    head = text.split("/", 1)[0].partition(":")[0]
    return "/" in text or head in {kind.value for kind in Kind}


def route(target: str) -> HereTarget | PeerTarget | RouteRefusal:
    """The one route for the text an agent named; see the module docstring."""

    text = str(target or "").strip()
    if not _looks_like_address(text):
        return HereTarget(name=text)
    try:
        address = parse(text)
    except AddressError:
        return RouteRefusal(REASON_NOT_AN_ADDRESS, f"{text[:120]!r} is not an address. {_LOOKUP_HINT}")
    if tuple(segment.kind for segment in address.segments) != _INSTANCE_CHAIN:
        return RouteRefusal(
            REASON_MALFORMED_ADDRESS,
            f"{text[:120]!r} does not name one agent (machine:…/namespace:…/persona-instance:…). {_LOOKUP_HINT}",
        )
    origin = here()
    if origin is None:
        return RouteRefusal(REASON_MALFORMED_ADDRESS, "this machine has no id, so no address can be routed.")
    machine, instance = address.get(Kind.MACHINE), address.get(Kind.PERSONA_INSTANCE)
    # MUTATION: drop this check and test_an_address_in_another_namespace_is_refused_before_any_dial reddens.
    if address.get(Kind.NAMESPACE) != origin.get(Kind.NAMESPACE):
        return RouteRefusal(
            REASON_OTHER_NAMESPACE,
            f"{text[:120]!r} is in another namespace; an agent request reaches only your own agents.",
        )
    if machine == origin.get(Kind.MACHINE):
        return HereTarget(name=instance, address=str(address))
    return _peer(machine, instance, str(address))


def _peer(machine: str, instance: str, address: str) -> PeerTarget | RouteRefusal:
    resolved = resolve_install_ref(devices.peer_store_root(), machine)
    if isinstance(resolved, TargetRefusal):
        # Ambiguous, revoked, expired or revoked-you keep the edge's own reason; unknown is no edge at all.
        if resolved.reason != REASON_UNKNOWN_INSTALL:
            return RouteRefusal(resolved.reason, resolved.message, resolved.candidates)
        return RouteRefusal(
            REASON_MACHINE_NOT_PAIRED,
            f"machine {machine!r} is not one of your paired machines (agent_chat_installs lists them).",
        )
    # The ref matcher also reads install ids and names; an address names a machine by its id only.
    # MUTATION: drop this check and test_an_address_naming_a_paired_machine_by_its_name_is_refused reddens.
    if resolved.machine_id != machine:
        return RouteRefusal(
            REASON_MACHINE_NOT_PAIRED,
            f"machine {machine!r} is not one of your paired machines (agent_chat_installs lists them).",
        )
    return PeerTarget(
        install_id=resolved.peer_install_id,
        display_name=resolved.display_name,
        target=instance,
        address=address,
    )
