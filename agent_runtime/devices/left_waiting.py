"""What a removed device left waiting stays waiting: its messages stay in the chat's list, and none starts until a
person resumes the list or deletes them.

A message that arrives during a reply waits on the session owner, whose own hold (``gateway.session_queue_hold``, what a
Stop puts on the list) keeps it there. The hold is put on again at each look at the next message, by whether the
sender's row still stands, so it needs no word from whoever removed the device, and an owner that starts again finds it.
A person's new message lifts a Stop's hold and not this one: it waits behind, and the list says it is held.

A device's chat link names the device to the owner once (:func:`device_label`), and so does the one of a computer a phone
lends its agents to (:func:`computer_label`); upstream writes that label beside each message. A bot's messages and a
paired install's name their sender themselves.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

__layer__ = "stores"

__all__ = ["computer_label", "device_label", "labelled_device", "keep_what_a_removed_device_left_waiting"]

_DEVICE, _COMPUTER = "eternia-device", "eternia-computer"
#: On a ``LiveSession``: the request ids a person let go.
_LET_GO = "_eternia_let_go"


def device_label(device_id: str) -> dict[str, str]:
    """The ``client`` a device's chat link announces to the owner, for ``client.capabilities``."""

    return {"name": _DEVICE, "version": device_id}


def computer_label(computer_id: str) -> dict[str, str]:
    """The same of a computer that uses this phone's agents, by the id its grant has here; never a device's id."""

    return {"name": _COMPUTER, "version": computer_id}


def _labelled(client: dict[str, str] | None, name: str = _DEVICE) -> str | None:
    # A room's member turn has a device's reach and another label: the room asked for it.
    return client.get("version", "") if (client or {}).get("name") == name else None


def labelled_device(payload: Any) -> str | None:
    """The device an admission's *payload* was sent from, by that label; None for a sender with none."""

    return _labelled((payload.get("surface_v1") or {}).get("client"))


def _is_gone(client: dict[str, str] | None, computer_stands: Callable[[str], bool]) -> bool:
    from .gateway_targets import peer_store_root
    from .standing import credential_stands

    if (computer_id := _labelled(client, _COMPUTER)) is not None:
        return not computer_stands(computer_id)
    device_id = _labelled(client)
    return device_id is not None and not credential_stands(peer_store_root(), device_id=device_id)


def _sender_is_gone(row: dict[str, Any], computer_stands: Callable[[str], bool]) -> bool:
    from gateway.session_identity import parse_authenticated_subject

    from agent_runtime.vocabulary import AGENT_SUBJECT_PROVIDER, CHANNEL_SUBJECT_PROVIDER, DEVICE_SUBJECT_PROVIDER

    from .gateway_targets import peer_store_root
    from .standing import credential_stands

    provider, issuer, sender = parse_authenticated_subject(row.get("principal_id")) or ("", "", "")
    if provider == DEVICE_SUBJECT_PROVIDER:
        return _is_gone((row["payload"].get("surface_v1") or {}).get("client"), computer_stands)
    if provider == CHANNEL_SUBJECT_PROVIDER:
        return not credential_stands(peer_store_root(), device_id=sender)
    # An agent of this install is named beside the install; a paired install names itself twice (``from_peer``).
    return provider == AGENT_SUBJECT_PROVIDER and issuer == sender and not credential_stands(
        peer_store_root(), peer_install_id=sender)


def keep_what_a_removed_device_left_waiting(computer_stands: Callable[[str], bool]) -> None:
    """Called by the eternia-harness plugin's registration in a session owner. Once a process. ``computer_stands``:
    whether this phone still lends its agents to the computer of that id (``peer_calls``, which stands above here)."""

    from gateway import session_queue_hold

    holds_head, queue_held, release = (
        session_queue_hold.holds_head, session_queue_hold.queue_held, session_queue_hold.release)
    if hasattr(holds_head, "__wrapped__"):
        return

    @functools.wraps(holds_head)
    def held(live, pending, first):
        left = {row["request_id"] for row in pending or ([first] if first else ())
                if row["status"] == "queued" and _sender_is_gone(row, computer_stands)}
        # MUTATION: hold nobody's and test_what_a_removed_device_left_waiting_starts_when_a_person_says_so runs it.
        # MUTATION: hold those let go too and the same test's list never ends.
        live.held_requests |= left - getattr(live, _LET_GO, set())
        return holds_head(live, pending, first)

    @functools.wraps(queue_held)
    def shown_held(live, pending):
        # A viewer's rows name the device or the computer alone; a bot's or an install's show once the look above has
        # held them.
        return queue_held(live, pending) or any(
            row["status"] == "queued" and row["input_id"] not in getattr(live, _LET_GO, set())
            and _is_gone(row.get("client"), computer_stands) for row in pending)

    @functools.wraps(release)
    def let_go(authority, ref):
        if (live := authority.sessions.get(ref.session_id)) is not None:
            waiting = {row["request_id"] for row in authority._pending_rows(ref) if row["status"] == "queued"}
            setattr(live, _LET_GO, getattr(live, _LET_GO, set()) | waiting)
        return release(authority, ref)

    session_queue_hold.holds_head, session_queue_hold.queue_held, session_queue_hold.release = held, shown_held, let_go
