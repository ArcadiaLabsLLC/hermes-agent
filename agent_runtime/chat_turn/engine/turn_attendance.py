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
from typing import NamedTuple

__layer__ = "policy"
__all__ = ["SUBMISSION_KINDS", "SubmissionKind", "attended_for_requester", "attended_override", "attended_turn", "another_agents_request",
           "in_a_persons_own_chat", "is_work_requester",
           "leave_remote_writes_to_the_owners_answer", "no_person_sends", "person_must_answer", "started_by_itself", "turn_starter"]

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


class SubmissionKind(NamedTuple):
    """What a message on the session owner is, by its submission id's prefix. ``started_by``: what sent it when no
    person did, in the words a refused call gives its agent; None is a person's. ``settles_itself``: lost with its
    owner, it ends without asking a person whether to send it again (``lost_automation``). ``lent``: its sender wrote
    a run record first, and the turn is refused without it (``authority_policy._run_record``)."""

    started_by: str | None
    settles_itself: bool = True
    lent: bool = False


#: Every kind Eternia sends, the ONE list. A new sender adds its row; until then its turns count as sent by no person.
#: A person's own message from Eternia, a phone or a terminal has an id without a prefix.
SUBMISSION_KINDS: dict[str, SubmissionKind] = {
    "sched:": SubmissionKind("a schedule", lent=True),
    "work:": SubmissionKind("a Work task", lent=True),
    "lens:": SubmissionKind("a Lens monitor", lent=True),
    "dispatch:": SubmissionKind("another agent's message", lent=True),
    "delivery:": SubmissionKind("another agent's answer"),
    "msg:": SubmissionKind(None, lent=True),  # a person on a messaging platform, who answers approvals there
    "run:": SubmissionKind("a run Eternia started", settles_itself=False, lent=True),
    "discussion:": SubmissionKind("a group chat no person wrote in", settles_itself=False),  # its room settles it
}
_UNNAMED = "something that is not known to be a person"
_PREFIXED = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*:")
_starter: ContextVar[str | None] = ContextVar("turn_started_by", default=None)
#: The request another agent sent that the running turn answers, else None.
_asked: ContextVar[str | None] = ContextVar("turn_answers_another_agent", default=None)
_in_a_room: ContextVar[bool] = ContextVar("turn_answers_a_person_in_a_room", default=False)


@contextmanager
def started_by_itself(submission_id: object, *, by_a_person: bool, no_person: object = True,
                      lead: object = None) -> Iterator[None]:
    """For the width of the block, whether a person sent the turn ``submission_id`` names, for upstream's own approval
    rule (``approval.context``). Nobody can answer a prompt of a turn no person sent, so a dangerous call is decided at
    once: by ``approvals.cron_mode`` for a schedule, by ``approvals.unattended_mode`` for the rest, both deny by
    default. ``by_a_person``: its sender is proven to be one and does not call itself a bot, which an id of no known
    kind and a room's member turn go by. ``no_person``: what the sending turn recorded of itself for another agent's
    message (:func:`no_person_sends`); not recorded is no person. ``lead``: the chat another agent's work is done for, which
    an answer that comes back to an agent on the way names too. A helper copies the turn's context, and with it this."""

    named = str(submission_id or "")
    prefix = next((known for known in SUBMISSION_KINDS if named.startswith(known)), None)
    room = prefix == "discussion:" and by_a_person
    if prefix is None:
        # MUTATION: answer None and test_a_kind_nobody_named_counts_as_sent_by_no_person reddens.
        starter = None if by_a_person and named and not _PREFIXED.match(named) else _UNNAMED
    elif room or (prefix == "dispatch:" and no_person is False):
        starter = None  # the person in the room, or the person's chat that sent it (owner 2026-11-22), answers
    else:
        starter = SUBMISSION_KINDS[prefix].started_by
    held, asked = _starter.set(starter), _in_a_room.set(room)
    request = _asked.set(named if prefix == "dispatch:" or lead else None)
    try:
        yield
    finally:
        _asked.reset(request)
        _in_a_room.reset(asked)
        _starter.reset(held)


#: The Developer Edition, until the owner rules (asked 2026-12-22): each is one answer of his. The bundled edition
#: holds both.
DEVELOPER_HOLDS_DANGEROUS_CALLS = False
DEVELOPER_HOLDS_REMOTE_WRITES = False


def _holds(developer: bool) -> bool:
    from agent_runtime.install_roots import installed_profile

    return developer or installed_profile.edition_bundled()


def turn_starter(*, schedule: bool = False) -> str | None:
    """What started the running turn when no person sent it; with ``schedule``, only when a schedule did."""

    starter = _starter.get()
    if starter is None or (schedule and starter != SUBMISSION_KINDS["sched:"].started_by):
        return None
    return starter if _holds(DEVELOPER_HOLDS_DANGEROUS_CALLS) else None


def leave_remote_writes_to_the_owners_answer() -> None:
    """Called by the eternia-harness plugin's registration. Upstream refuses a turn no person sent a push to a main
    branch, a pull request merge and a GitHub write along with the dangerous calls; here the two are one answer each.
    Upstream's own wakes keep its rule. Once a process."""

    from approval import gate

    writes = gate.detect_remote_writes
    if getattr(writes, "asks_the_answer", False):
        return

    def held_writes(command: str) -> list[str]:
        # MUTATION: drop the test and test_pushes_and_merges_are_an_answer_of_their_own's open push is refused.
        return [] if _starter.get() is not None and not _holds(DEVELOPER_HOLDS_REMOTE_WRITES) else writes(command)

    held_writes.asks_the_answer = True
    gate.detect_remote_writes = held_writes


def another_agents_request() -> str | None:
    """The request of another agent that the running turn answers, else None."""

    return _asked.get()


def in_a_persons_own_chat() -> bool:
    """Whether the running turn is a person's word in their own chat with one agent: no room, no other agent's request,
    nothing that started itself."""

    return _starter.get() is None and _asked.get() is None and not _in_a_room.get()


def person_must_answer() -> bool:
    """Whether the running turn's approvals go to a person and never to the second model alone: a member's turn in a
    room, for the person who wrote there. Unanswered within ``approvals.timeout`` is a no."""

    return _in_a_room.get() and _holds(DEVELOPER_HOLDS_DANGEROUS_CALLS)


def no_person_sends() -> bool:
    """For a message the running turn sends another agent: whether no person is behind it. True for a turn above, and
    for one upstream started itself (a finished process, a helper's result). The sender's process writes it into the
    message's record; a receiver never takes it from the message."""

    from gateway.platforms.event import TURN_ORIGINS
    from gateway.session_context import bound_turn_origin

    return _starter.get() is not None or bound_turn_origin() in TURN_ORIGINS
