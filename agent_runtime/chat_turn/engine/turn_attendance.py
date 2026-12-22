"""Whether a person is reading the Mission Control chat turn that is running (RT-MC-TURN-READS-UNATTENDED).

Upstream decides attendance from the session source (``agent.session_source.is_attended``:
``tui`` / ``desktop`` / ``cli`` / ``acp``). A Mission Control chat turn builds its agent with
``platform="tool"`` (``turn_binding.PERSONA_CHAT_SCRATCH_SOURCE``) and sets no session source, so
every console turn read as UNATTENDED — and the free tier's ``free_tier_cooldown_ends_turn`` slept a
1069 s cooldown on a turn the operator was watching stream in the Agent Console.

The chat lane knows who asked for the turn (``requested_by``) and binds the answer for the turn's
width; ``is_attended`` reads it through one fork seam. Ruling (2026-11-02, lane w1101f-h): a turn a
PERSON asked for is attended — the console (``launcher``, ``operator``), the argv default
(``cli``), a paired device (``dev_<hex>``). A machine-origin turn is not: every machine provenance
is a ``<kind>:`` prefix (``agent:`` relays, ``harness-delivery:``, ``lens-episode:``, ``work:``,
``schedule:``, ``messaging:``, ``discussion:``, ``coordinator:``).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

__layer__ = "policy"
__all__ = ["attended_for_requester", "attended_override", "attended_turn", "is_work_requester", "no_person_sends",
           "person_must_answer", "started_by_itself", "turn_starter"]

_ATTENDED: ContextVar[bool | None] = ContextVar("mission_chat_turn_attended", default=None)
#: ``<kind>:`` — the shape of every machine provenance a chat turn's ``requested_by`` carries.
_MACHINE_ORIGIN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*:")


def attended_for_requester(requested_by: object) -> bool:
    """True when a person asked for the turn; False for a machine origin or no requester at all."""

    text = requested_by.strip() if isinstance(requested_by, str) else ""
    return bool(text) and _MACHINE_ORIGIN.match(text) is None


def is_work_requester(requested_by: object) -> bool:
    """A Work run's turn: ``requested_by`` ``work:<request>`` (``work_store/persona_turn.py``)."""

    return isinstance(requested_by, str) and requested_by.startswith("work:")


def attended_override() -> bool | None:
    """The bound answer for the running turn; None outside a chat turn (upstream's rule decides)."""

    return _ATTENDED.get()


@contextmanager
def attended_turn(attended: bool | None) -> Iterator[None]:
    """Bind the turn's attendance for the width of the block (None binds nothing)."""

    token = _ATTENDED.set(attended)
    try:
        yield
    finally:
        _ATTENDED.reset(token)


#: What a run on the session owner that no person sent is named (its submission id's prefix), in the words a refused
#: call gives its agent. A messaging app's message (``msg:``) is a person's.
_STARTED_BY = {"sched:": "a schedule", "work:": "a Work task", "run:": "a run Eternia started", "lens:": "a Lens monitor",
               "dispatch:": "another agent's message", "delivery:": "another agent's answer"}
_ROOM, _ROOM_STARTER = "discussion:", "a group chat no person wrote in"
_starter: ContextVar[str | None] = ContextVar("turn_started_by", default=None)
_in_a_room: ContextVar[bool] = ContextVar("turn_answers_a_person_in_a_room", default=False)


@contextmanager
def started_by_itself(submission_id: object, *, by_a_person: bool, no_person: object = True) -> Iterator[None]:
    """For the width of the block, whether a person sent the turn ``submission_id`` names, for upstream's own approval
    rule (``approval.context``). Nobody can answer a prompt of a turn no person sent, so a dangerous call is decided at
    once: by ``approvals.cron_mode`` for a schedule, by ``approvals.unattended_mode`` for the rest, both deny by
    default. ``by_a_person``: its proven sender is one, which a room's member turn goes by. ``no_person``: what the
    sending turn recorded of itself for another agent's message (:func:`no_person_sends`); not recorded is no person.
    A helper copies the turn's context, and with it this."""

    named = str(submission_id or "")
    starter = next((words for prefix, words in _STARTED_BY.items() if named.startswith(prefix)), None)
    if named.startswith("dispatch:") and no_person is False:
        starter = None  # a person's chat sent it: that chat's judge or person answers (owner 2026-11-22)
    room = named.startswith(_ROOM)
    if room and not by_a_person:
        starter = _ROOM_STARTER
    held, asked = _starter.set(starter), _in_a_room.set(room and by_a_person)
    try:
        yield
    finally:
        _in_a_room.reset(asked)
        _starter.reset(held)


def _rule_holds() -> bool:
    from agent_runtime.install_roots import installed_profile

    # The Developer Edition lets the second model decide alone until the owner rules on it (asked 2026-12-22).
    return installed_profile.edition_bundled()


def turn_starter(*, schedule: bool = False) -> str | None:
    """What started the running turn when no person sent it; with ``schedule``, only when a schedule did."""

    starter = _starter.get()
    if starter is None or (schedule and starter != _STARTED_BY["sched:"]):
        return None
    return starter if _rule_holds() else None


def person_must_answer() -> bool:
    """Whether the running turn's approvals go to a person and never to the second model alone: a member's turn in a
    room, for the person who wrote there. Unanswered within ``approvals.timeout`` is a no."""

    return _in_a_room.get() and _rule_holds()


def no_person_sends() -> bool:
    """For a message the running turn sends another agent: whether no person is behind it. True for a turn above, and
    for one upstream started itself (a finished process, a helper's result). The sender's process writes it into the
    message's record; a receiver never takes it from the message."""

    from gateway.platforms.event import TURN_ORIGINS
    from gateway.session_context import bound_turn_origin

    return _starter.get() is not None or bound_turn_origin() in TURN_ORIGINS
