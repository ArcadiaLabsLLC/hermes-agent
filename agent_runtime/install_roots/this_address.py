"""Where this process lives as a typed address: ``machine:<id>/namespace:<id>``, and the persona-instance and
turn addresses under it.

The address words (:class:`~agent_runtime.vocabulary.Address`, ``Kind``, ``parse``) are the vocabulary's; which
machine and namespace THIS process runs in is this feature's (the machine id and the namespace stamp), so the
prefix is minted here (moved up from ``agent_runtime/vocabulary/address.py``, lane w1127m-hmdoors-vocabulary-4).
"""

from __future__ import annotations

from agent_runtime.vocabulary import Address, AddressError, Kind, read_once

from . import machine_identity  # read through the module, so a test can stand in for the machine id
from .namespace_layout import BASE_ID, namespace_stamp

__layer__ = "stores"  # reads the machine id (stores)
__all__ = ["here", "persona_instance_address", "persona_instance_address_field", "turn_address"]


def here() -> Address | None:
    """``machine:<id>/namespace:<id>`` for this process, minting the machine id once; ``None`` when unavailable."""

    return read_once("this address", _here)


def _here() -> Address | None:
    try:
        machine = machine_identity.ensure_machine_id()
    except machine_identity.MachineIdentityUnavailable:
        return None
    try:
        return Address.of((Kind.MACHINE, machine), (Kind.NAMESPACE, namespace_stamp() or BASE_ID))
    except AddressError:
        return None


def persona_instance_address(instance_id: str | None) -> Address | None:
    """Where an agent instance lives: ``here()`` + ``persona-instance:<id>``; ``None`` when unknown or malformed.

    The one owner of an instance's address (manual ``docs/agent-runtime-harness/02-runtime-data-and-shapes.md`` §
    Names and addresses). Derived, never stored: the instance record sits in this namespace's data on this machine, so
    that
    location IS the prefix, and a stored copy would drift the first time a namespace is reseeded or a record
    copied. A realm-synced copy is its own instance here, so it is addressed where it runs (owner 2026-12-04).
    The workspace is not a segment: where an instance is placed is a separate lookup.
    """

    root = here()
    if root is None or not instance_id:
        return None
    try:
        return root.child(Kind.PERSONA_INSTANCE, instance_id)
    except AddressError:
        return None


def persona_instance_address_field(instance_id: str | None) -> dict[str, str]:
    """``{"address": <text>}`` for a row that names the instance, or ``{}``: an unknown address stays absent."""

    address = persona_instance_address(instance_id)
    return {} if address is None else {"address": str(address)}


def turn_address(*, persona_instance_id: str | None, chat_id: str | None, turn_id: str | None) -> Address | None:
    """The full turn address, or ``None`` when any segment is unknown or malformed (absent stays absent)."""

    root = here()
    if root is None or not (persona_instance_id and chat_id and turn_id):
        return None
    try:
        return root.child(Kind.PERSONA_INSTANCE, persona_instance_id).child(Kind.CHAT, chat_id).child(Kind.TURN, turn_id)
    except AddressError:
        return None
