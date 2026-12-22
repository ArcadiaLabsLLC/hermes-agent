"""What the session owner of this runtime root is running now, asked of the owner itself.

On upstream's session authority a chat's turn runs in the owner process, so nothing this process counts or reads
from disk says it runs. The owner's own ``active-work`` control verb does, in a few milliseconds; nothing is
stored here and nothing watches. No owner runs nothing. An owner that holds its lock but gives no answer (starting,
stopping, stuck) reads ``answered=False``, and a guard takes that as busy.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, NamedTuple

__layer__ = "models"
__all__ = ["OwnerChat", "OwnerWork", "owner_work"]

logger = logging.getLogger(__name__)

_ANSWER_WITHIN_S = 2.0
#: The units that are one chat's turn, and those that are other agent work that may be writing files.
_TURN_KINDS = frozenset({"chat", "session", "managed", "side_agent"})
_OTHER_KINDS = frozenset({"delegation", "cron", "api", "deferred"})


class OwnerChat(NamedTuple):
    """One running turn: its profile's name and home, its chat (empty when the owner names none), and whether it waits
    for a person's answer or approval."""

    profile: str
    home: Path
    session_id: str
    waiting: bool = False


class OwnerWork(NamedTuple):
    chats: tuple[OwnerChat, ...] = ()
    other: bool = False
    answered: bool = True

    @property
    def busy(self) -> bool:
        """Whether anything may be running: a turn, other agent work, or an owner that does not answer."""

        return bool(self.chats) or self.other or not self.answered


def owner_work() -> OwnerWork:
    """What the owner of this process's runtime root runs now. Never raises: a read that fails is no answer."""

    try:
        from gateway.control_socket import query_gateway_control_checked
        from hermes_cli.gateway_runtime import discover_gateway_endpoint
        from hermes_constants import get_default_hermes_root, get_hermes_home

        root = get_default_hermes_root(home=get_hermes_home())
        if not (root / "gateway.lock").exists():  # no owner ever started here
            return OwnerWork()
        answer, reached = query_gateway_control_checked(root, "active-work", timeout=_ANSWER_WITHIN_S)
        if answer is not None:
            return _read(root, answer["active_work"])
        if not reached and discover_gateway_endpoint(root, timeout=_ANSWER_WITHIN_S).state == "absent":
            return OwnerWork()
    except Exception:
        logger.warning("the session owner's work could not be read; counted as busy", exc_info=True)
    return OwnerWork(answered=False)


def _read(root: Path, units: list[dict[str, Any]]) -> OwnerWork:
    chats = tuple(_chat(root, unit) for unit in units if unit.get("kind") in _TURN_KINDS)
    return OwnerWork(chats, other=any(unit.get("kind") in _OTHER_KINDS for unit in units))


def _chat(root: Path, unit: dict[str, Any]) -> OwnerChat:
    """A unit's profile and chat. A ``chat`` unit names both in its session key
    (``agent:<profile>:local:dm:<session id>``, ``main`` for the root's own profile); the others name them apart."""

    session, profile = str(unit.get("session") or ""), str(unit.get("profile") or "")
    if session.startswith("agent:"):
        namespace, _, rest = session.removeprefix("agent:").partition(":")
        profile = {"main": "default", "main~": "main"}.get(namespace, namespace)
        session = rest.rpartition(":")[2]
    profile = profile or "default"
    return OwnerChat(profile, root if profile == "default" else root / "profiles" / profile, session,
                     unit.get("waiting_for_user") is True)
