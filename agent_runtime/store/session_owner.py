"""What the session owner of this runtime root is running now, asked of the owner itself.

On upstream's session authority a chat's turn runs in the owner process, so nothing this process counts or reads
from disk says it runs. The owner's own ``active-work`` control verb does, in a few milliseconds; nothing is
stored here and nothing watches. No owner runs nothing. An owner that holds its lock but gives no answer (starting,
stopping, stuck) reads ``answered=False``, and a guard takes that as busy.

The serve Eternia talks to, and a phone's app, is the owner itself: it names it here (:func:`owner_runs_here`), and
what would ask or dial an owner asks that object (:func:`owner_in_this_process`). The control socket is for the others: a
command in a terminal, and another data root.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Callable, Iterable, NamedTuple, Protocol

from agent_runtime.store.rings import RING_LOG, ring
from agent_runtime.vocabulary import read_once, register_process_state, safe_assignment_token

__layer__ = "models"
__all__ = ["OwnerChat", "OwnerHere", "OwnerWork", "chat_of_session_key", "chats_run_here", "owner_homes", "owner_in_this_process",
           "owner_is_not_known", "running_chat_store", "owner_profile_home", "owner_runs_chat", "owner_runs_here", "owner_speaks_again", "owner_work", "shown_work",
           "turn_name"]

logger = logging.getLogger(__name__)

_ANSWER_WITHIN_S = 2.0
#: A list a person looks at waits no longer than this for an owner that is starting or stuck; it answers in a few ms.
_SHOWN_WITHIN_S = 0.3
#: The units that are one chat's turn, and those that are other agent work that may be writing files.
_TURN_KINDS = frozenset({"chat", "session", "managed", "side_agent"})
_OTHER_KINDS = frozenset({"delegation", "cron", "api", "deferred"})
#: The units a turn left running behind it, and the key each is named by.
_BACKGROUND_IDS = {"delegation": "delegation_id", "process": "process_id"}


class OwnerHere(Protocol):
    """The session owner this process runs itself: ``(gateway, its event loop)``."""

    #: Answers the signed-in account's scope, None while it changes; None where the app names no account.
    phone_account_scope: Callable[[], str | None] | None

    def running(self) -> tuple[Any, Any] | None: ...

    def start(self) -> tuple[Any, Any]:
        """Started when none runs, once however many ask; raises ``GatewayUnavailableError``."""

    def dial(self, subject: str) -> Any:
        """A connection to it acting for ``subject``: lines in by ``send``, out by iterating, ended by ``close``."""


_here: OwnerHere | None = None


def owner_runs_here(owner: OwnerHere | None) -> None:
    """This process runs its chats itself, in ``owner``; None: no longer. Start-up wiring of a serve."""

    global _here
    _here = owner


def owner_in_this_process() -> OwnerHere | None:
    return _here


def chats_run_here(home: Path) -> bool:
    """Whether the gateway in this process serves ``home``: told from memory, at no look on the disk."""

    running = None if _here is None else _here.running()
    return running is not None and running[0].session_authorities.for_home(home) is not None


def running_chat_store(home: Path) -> Any | None:
    """The store the gateway in this process holds open for ``home``'s chats; None where it does not run them."""

    running = None if _here is None else _here.running()
    authority = None if running is None else running[0].session_authorities.for_home(home)
    return None if authority is None else authority.persistence


_silent = False  # somebody was shown "not known" because the owner did not answer, and was not told better yet


def _forget() -> None:
    global _silent
    owner_runs_here(None)
    _silent = False


register_process_state(__name__, _forget, holds=("_here", "_silent"))


class OwnerChat(NamedTuple):
    """One running turn: its profile's name and home, its chat (empty when the owner names none), and whether it waits
    for a person's answer or approval; how long it has run, the tool it is in, how long it has been quiet and its
    model, where the owner says so."""

    profile: str
    home: Path
    session_id: str
    waiting: bool = False
    elapsed: float | None = None
    tool: str = ""
    idle: float | None = None
    model: str = ""


class OwnerWork(NamedTuple):
    chats: tuple[OwnerChat, ...] = ()
    other: bool = False
    answered: bool = True
    background: tuple[tuple[str, OwnerChat], ...] = ()  # each helper or command that runs on: its id, its chat

    @property
    def busy(self) -> bool:
        """Whether anything may be running: a turn, other agent work, or an owner that does not answer."""

        return bool(self.chats) or self.other or not self.answered


def shown_work() -> OwnerWork:
    """:func:`owner_work` for a list or a light a person looks at: it does not wait for a silent owner, and what it
    showed as not known is told again once the owner answers (:func:`owner_speaks_again`)."""

    global _silent
    work = owner_work(within=_SHOWN_WITHIN_S)
    if not work.answered:
        _silent = True
        ring(RING_LOG)  # the follower asks until the owner answers
    return work


def owner_is_not_known() -> bool:
    """Whether somebody still sees "not known" (:func:`shown_work`)."""

    return _silent


def owner_speaks_again() -> bool:
    """Whether the owner answers now, asked only after :func:`shown_work` found it silent; true once."""

    global _silent
    if not _silent or not owner_work(within=_SHOWN_WITHIN_S).answered:
        return False
    _silent = False
    return True


def owner_work(root: Path | None = None, *, within: float = _ANSWER_WITHIN_S) -> OwnerWork:
    """What the owner of ``root`` (this process's own runtime root unless named) runs now. Never raises: a read that
    fails, or takes longer than ``within`` seconds, is no answer. Inside one question the owner is asked once: a list
    says of every agent whether it could be deleted now."""

    from hermes_constants import get_hermes_home

    # MUTATION: ask each time and test_a_list_asks_the_owner_once_whatever_it_shows counts one per agent.
    return read_once(("the owner's work", root, str(get_hermes_home())), lambda: _owner_work(root, within))


def _owner_work(root: Path | None, within: float) -> OwnerWork:
    try:
        from gateway.control_socket import query_gateway_control_checked
        from hermes_cli.gateway_runtime import discover_gateway_endpoint
        from hermes_constants import get_default_hermes_root, get_hermes_home

        ours = root is None
        root = root or get_default_hermes_root(home=get_hermes_home())
        if ours and _here is not None:
            # MUTATION: ask the control socket and a phone's list, approvals and idle read an owner that never answers.
            from gateway.run_active_work_verb import active_work_verb  # the engine: only where its chats run here

            if (running := _here.running()) is not None:
                return _read(root, active_work_verb(*running)({})["active_work"])
            # MUTATION: answer "nothing" and test_agents_are_asked_where_another_hermes_runs_the_chats reads a busy agent idle.
            if not _another_runs_them(root):
                return OwnerWork()
        if not (root / "gateway.lock").exists():  # no owner ever started here
            return OwnerWork()
        answer, reached = query_gateway_control_checked(root, "active-work", timeout=within)
        if answer is not None:
            return _read(root, answer["active_work"])
        if not reached and discover_gateway_endpoint(root, timeout=within).state == "absent":
            return OwnerWork()
    except Exception:
        logger.warning("the session owner's work could not be read; counted as busy", exc_info=True)
    return OwnerWork(answered=False)


def _another_runs_them(root: Path) -> bool:
    """Whether another Hermes keeps the chats of ``root`` (``serve``'s ``other_hermes``), while this process runs none."""
    from gateway.runtime_ownership import live_runtime_owner

    return (root / "gateway.lock").exists() and live_runtime_owner(root) not in (None, os.getpid())


def turn_name(messages: Iterable[tuple[str, str]]) -> tuple[str, str]:
    """``(the turn's id, the submission id it goes by)`` for the turn that answers ``messages``, each ``(admission id,
    submission id)``, oldest first: the first one whose submission id is a plain word (a notice merged ahead of a
    person's message has none), else the first one's admission id. Two empty words for no message."""

    messages = list(messages)
    for _, sent in messages:
        if sent and safe_assignment_token(sent) == sent:
            return sent, sent
    return messages[0] if messages else ("", "")


def owner_runs_chat(session_id: str) -> bool:
    """Whether a turn of the chat ``session_id`` may be running on the session owner."""

    work = owner_work()
    return not work.answered or any(chat.session_id == session_id for chat in work.chats)


def _read(root: Path, units: list[dict[str, Any]]) -> OwnerWork:
    chats = tuple(_chat(root, unit) for unit in units if unit.get("kind") in _TURN_KINDS)
    return OwnerWork(chats, other=any(unit.get("kind") in _OTHER_KINDS for unit in units),
                     background=tuple((str(unit[key]), _chat(root, {**unit, "session": unit.get("route") or unit.get("session")}))
                                      for unit in units if (key := _BACKGROUND_IDS.get(unit.get("kind", ""))) in unit))


def _chat(root: Path, unit: dict[str, Any]) -> OwnerChat:
    """A unit's profile and chat. A ``chat`` unit names both in its session key; the others name them apart."""

    profile, session = chat_of_session_key(str(unit.get("session") or ""))
    profile = profile or str(unit.get("profile") or "") or "default"
    return OwnerChat(profile, _home(root, profile), session,
                     unit.get("waiting_for_user") is True, _seconds(unit.get("elapsed_s")),
                     str(unit.get("current_tool") or ""), _seconds(unit.get("idle_s")),
                     str(unit.get("model") or ""))


def chat_of_session_key(key: str) -> tuple[str, str]:
    """``(profile, session id)`` of the owner's own key of a chat (``agent:<profile>:local:dm:<session id>``, ``main``
    for the root's own profile). A plain session id names no profile and comes back as it is."""

    if not key.startswith("agent:"):
        return "", key
    namespace, _, rest = key.removeprefix("agent:").partition(":")
    return {"main": "default", "main~": "main"}.get(namespace, namespace), rest.rpartition(":")[2]


def owner_profile_home(profile: str) -> Path:
    """The home of a profile the owner serves, by the name its session keys carry."""
    from hermes_constants import get_default_hermes_root, get_hermes_home

    return _home(get_default_hermes_root(home=get_hermes_home()), profile)


def owner_homes() -> list[Path]:
    """The home of every profile that has a chat store."""
    from hermes_cli.profiles import get_profile_dir, list_profile_names

    return [home for name in list_profile_names() if ((home := Path(get_profile_dir(name))) / "state.db").is_file()]


def _home(root: Path, profile: str) -> Path:
    return root if profile == "default" else root / "profiles" / profile


def _seconds(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None
