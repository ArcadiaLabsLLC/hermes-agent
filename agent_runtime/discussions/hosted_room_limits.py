"""Group Chat host-declared Discussion limits — fork-owned, beside ``gateway/hosted_room_discussion.py``.

``DiscussionLimits``, ``DEFAULT_LIMITS``, the scheduled-conclusion turn ``conclude_discussion`` and
``task_round_index`` moved here unchanged from the upstream ``gateway/hosted_room_discussion.py``
(footprint audit 2026-10-15, lane G). That module imports them back by name with one line, so
``hosted_room_discussion.DiscussionLimits`` and every ``limits=`` default keep their identity; the
``limits=`` threading, the ``response_from_payload`` uses and the ``ready_tasks`` batch stay
upstream-side (doors J2/J3 of ``docs/agent-runtime-harness/planned/upstream-doors-2026-10-06.md``,
issue #125258).

This module imports on its own, in either order. It defines every name the seam line imports
before it touches ``gateway.hosted_room_discussion`` (imported last, below); ``DEFAULT_LIMITS``
is built on first read (module ``__getattr__``) and ``DiscussionLimits`` reads the
``MAX_DISCUSSION_*`` defaults and the error classes through ``_policy()`` when an instance is
built, never at class definition. The policy's private planner pieces (``_identifier``,
``_thread_messages``, ``_build_prompt``, ...) are read at CALL time through the ``agent_runtime.upstream_doors``
hosted-room doors (``upstream_doors/hosted_rooms.py``), waiting on the same door J2.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from functools import partial
from types import ModuleType

from gateway import hosted_room_driver as driver
from gateway import hosted_rooms
from gateway import hosted_rooms_common as common
from .hosted_room_message_intent import response_from_payload
from agent_runtime.upstream_doors import (
    discussion_bounded_task_delta,
    discussion_build_prompt,
    discussion_make_task_plan,
    discussion_terminal_event_kinds,
    discussion_thread_messages,
    discussion_turn_id_match,
)


__layer__ = "models"


@dataclass(frozen=True)
class DiscussionLimits:
    """Host-declared immutable policy, never inferred from a mutable global.

    The default preserves Bot Mode's six-profile policy. An instance-aware host
    may retain a larger historical member catalog, limit its active set separately,
    and bound prompts to the native transport's smaller input envelope.
    """
    max_members: int = field(default_factory=lambda: _policy().MAX_DISCUSSION_MEMBERS)
    max_rounds: int = field(default_factory=lambda: _policy().MAX_DISCUSSION_ROUNDS)
    max_messages: int = field(default_factory=lambda: _policy().MAX_DISCUSSION_MESSAGES)
    prompt_bytes: int = driver.MAX_PROMPT_BYTES
    shared_profiles: bool = False
    guidance: str = ""
    conclusion_member_id: str | None = None

    @property
    def last_round_index(self) -> int:
        return self.max_rounds if self.conclusion_member_id is not None else self.max_rounds - 1

    def __post_init__(self) -> None:
        _discussion = _policy()
        # Upstream's scheduling ceilings (v0.23.1): any positive integer, owner-configurable.
        # (``common.bounded_int`` directly: this runs mid-import, before the policy module's helpers.)
        for name in ("max_rounds", "max_messages"):
            common.bounded_int(getattr(self, name), error=_discussion.DiscussionValidationError, low=1,
                               message=f"hosted_rooms.discussion.{name} must be a positive integer")
        for name, low, high in (("max_members", 2, hosted_rooms.MAX_MEMBERS),
                                ("prompt_bytes", 2048, driver.MAX_PROMPT_BYTES)):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise _discussion.DiscussionValidationError(f"invalid Discussion limit: {name}")
        if type(self.shared_profiles) is not bool:
            raise _discussion.DiscussionValidationError("shared_profiles must be a boolean")
        if not isinstance(self.guidance, str) or len(self.guidance.encode("utf-8")) > 1000:
            raise _discussion.DiscussionValidationError("invalid Discussion guidance")
        if self.conclusion_member_id is not None:
            common.identifier(self.conclusion_member_id, label="conclusion_member_id",
                              error=_discussion.DiscussionValidationError, max_chars=driver.MAX_IDENTIFIER_CHARS)


def _policy() -> ModuleType:
    """The upstream policy module, even while it is still executing (it imports this one)."""
    return importlib.import_module("gateway.hosted_room_discussion")


def __getattr__(name: str):
    if name == "DEFAULT_LIMITS":
        limits = globals().setdefault("DEFAULT_LIMITS", DiscussionLimits())
        return limits
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def conclude_discussion(room, events, discussion, active, decision) -> _discussion.DiscussionDecision:
    """One optional ordinary driver turn; the same journal owns Stop and replay."""
    response = response_from_payload(discussion.payload)
    if response is not None and response.single_round:
        return decision
    member_id = room.limits.conclusion_member_id
    if member_id is None:
        return decision
    decide = partial(_discussion.DiscussionDecision, discussion_event_id=discussion.event_id,
        source_event_seq=discussion.seq, thread_id=discussion.payload["thread_id"])
    terminal = next((e for e in reversed(events) if e.kind in discussion_terminal_event_kinds()
        and e.payload.get("discussion_event_id") == discussion.event_id
        and e.payload["round_index"] == room.limits.max_rounds), None)
    if terminal is not None:
        reason = {"turn.settled": "conclusion_completed", "turn.failed": "conclusion_failed",
                  "turn.cancelled": "conclusion_cancelled", "turn.deferred": "conclusion_deferred"}[terminal.kind]
        if terminal.kind == "turn.settled" and terminal.payload["passed"]:
            reason = "conclusion_empty"
        return decide("settled", reason)
    member = next((m for m in active if m.member_id == member_id), None)
    if member is None:
        return decide("settled", "conclusion_member_unavailable")
    from gateway.hosted_room_task_input import MAX_TASK_INPUT_EVENTS, validate_task_input

    _, messages, _ = discussion_thread_messages(events, discussion)
    # J2 A2: the conclusion's input is ALWAYS frozen (a late member message must not break its
    # deterministic reconstruction) and bounded to the last MAX_TASK_INPUT_EVENTS messages.
    w0 = messages[-MAX_TASK_INPUT_EVENTS - 1].seq if len(messages) > MAX_TASK_INPUT_EVENTS else 0
    delta, attachments = discussion_bounded_task_delta(messages, watermark=w0, member=member)
    if not delta:
        return decide("settled", "conclusion_empty")
    seen = delta[-1].seq
    prompt = discussion_build_prompt(room=room, member=member, messages=messages, watermark=w0,
        seen_through_seq=seen, active_members=active, conclusion=True)
    return decide("task", "conclusion_turn", task=discussion_make_task_plan(room=room,
        discussion_event=discussion, member=member, member_index=0,
        round_index=room.limits.max_rounds, seen_through_seq=seen, prompt=prompt, attachments=attachments,
        input_context=validate_task_input({"watermark": w0, "event_seqs": [e.seq for e in delta]})))


def task_round_index(identity: driver.TaskIdentity, *, limits: DiscussionLimits | None = None) -> int:
    """Read a durable task coordinate, including after the room has ended.

    ``limits`` bounds nothing (upstream v0.23.1 made the round budget owner-configurable, and a lowered
    budget must not invalidate history); it stays only because upstream's ``gateway/hosted_room_discussion.py``
    still passes ``limits=room.limits`` and upstream files are not edited. Fork callers pass none.
    """
    del limits
    match = discussion_turn_id_match(identity.turn_id)
    if match is None:
        raise _discussion.DiscussionReconstructionError("turn_id is not a Discussion coordinate")
    # Lowering the scheduling budget must not invalidate already-published higher rounds (v0.23.1).
    return common.bounded_int(int(match.group("round")), error=_discussion.DiscussionValidationError,
                              message="round_index must be a non-negative integer")


# Last, so a first import of this module has defined every name the upstream seam line imports.
from gateway import hosted_room_discussion as _discussion
