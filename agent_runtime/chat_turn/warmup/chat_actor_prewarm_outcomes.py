"""The words a chat-actor prewarm reports: one ``OUTCOME_*`` token per way an item ends."""

from __future__ import annotations

__layer__ = "lanes"


#: An actor was constructed and is now resident for this chat root.
OUTCOME_WARMED = "warmed"

#: The registry already held an entry for this root under this exact signature
#: and revision — a real turn (or an earlier prewarm) got there first.
#: ``acquire`` returned it and nothing was built. Success, not a miss.
OUTCOME_ALREADY_RESIDENT = "already_resident"

#: ``persona_chat.hot_sessions_enabled`` is off, so there is no registry to put
#: an actor in. Every hook is inert in this state; reported rather than silent
#: so "why did nothing warm" has an answer.
OUTCOME_REGISTRY_OFF = "registry_off"

#: A real agent run was in flight in this process. The prewarm stood down rather
#: than queue behind it on ``WORKDIR_LOCK``. See the module docstring.
OUTCOME_SKIPPED_TURN_ACTIVE = "skipped_turn_active"

#: h-prewarm-order: a BOOT item stood down because the operator opened a chat
#: meanwhile; the worker requeues it behind the open (``_warm_root``).
OUTCOME_PREEMPTED_BY_OPEN = "preempted_by_open"

#: No chat root was named, or no persona instance owns the one that was.
OUTCOME_SKIPPED_NO_CHAT_ROOT = "skipped_no_chat_root"

#: The instance names a persona the roster does not resolve.
OUTCOME_SKIPPED_PERSONA_UNRESOLVED = "skipped_persona_unresolved"

#: The persona binds no usable Hermes profile, or its provider is unhealthy.
#: A real turn refuses for the same reason; there is nothing to warm.
OUTCOME_SKIPPED_PROFILE_UNREADY = "skipped_profile_unready"

#: h-chatperf (2026-10-03): the chat's FIRST turn found this prewarmed actor
#: and threw it away (``resident_signature_diff``). Written after the fact by
#: the registry, the only place that can know; see
#: ``persona_chat_continuity.runtime_registry.PREWARM_DISCARDED_RECEIPT``. Cold
#: turn ``1e4c06ba`` was this: 61 deferred tools prewarmed, 71 at the turn.
OUTCOME_DISCARDED_SIGNATURE_MISMATCH = "discarded_signature_mismatch"

#: Construction itself raised. The next real turn pays the cold cost it would
#: have avoided and reports its own error — never this one.
OUTCOME_SKIPPED_CONSTRUCT_FAILED = "skipped_construct_failed"


__all__ = [
    "OUTCOME_ALREADY_RESIDENT",
    "OUTCOME_DISCARDED_SIGNATURE_MISMATCH",
    "OUTCOME_PREEMPTED_BY_OPEN",
    "OUTCOME_REGISTRY_OFF",
    "OUTCOME_SKIPPED_CONSTRUCT_FAILED",
    "OUTCOME_SKIPPED_NO_CHAT_ROOT",
    "OUTCOME_SKIPPED_PERSONA_UNRESOLVED",
    "OUTCOME_SKIPPED_PROFILE_UNREADY",
    "OUTCOME_SKIPPED_TURN_ACTIVE",
    "OUTCOME_WARMED",
]
