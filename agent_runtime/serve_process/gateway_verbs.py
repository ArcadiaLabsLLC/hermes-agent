"""What a paired device may send to the session owner through this serve, and with which parameters.

THE wall of the relay (``gateway_gate``): the owner grants any native interactive connection its full operator reach,
so it would itself refuse a relayed device almost nothing. A verb, and each of its parameters, joins only by an edit
here; everything else (upstream's next verb included) is refused. Never here, whatever they gain: ``app_functions.*``
(its handler never hears who calls), ``slash.exec`` / ``command.dispatch`` / ``config.set`` (they run commands a chat
message cannot), ``shell.*``, ``groups.*``, ``setup.*``, ``session.prune``, ``worker.*``, ``cron.*``, ``kanban.*``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ

__layer__ = "models"
__all__ = ["ATTACHES", "DEVICE_VERBS", "DROPPED", "HELPERS", "LISTS", "MOVES", "MUTATIONS", "PLUGIN", "STAMPS", "WRITES",
           "DeviceVerb"]

PLUGIN = "plugin.eternia-harness."
#: They answer a profile's chats, so they first ask again for the ones a running turn kept in the old engine.
LISTS = frozenset({"session.list", PLUGIN + "chat_owner.archived"})
#: The operations of ``session.mutate`` a device has today; folder, import, branch and the rest it has not.
MUTATIONS = frozenset({"rename", "archive", "delete", "model", "reasoning", "rewind"})


@dataclass(frozen=True, slots=True)
class DeviceVerb:
    tier: str
    params: frozenset[str]
    #: Whether it must name one chat (``session_id``); every verb names an agent's ``profile``.
    chat: bool = True


def _verb(tier: str, *params: str, chat: bool = True) -> DeviceVerb:
    return DeviceVerb(tier, frozenset({"profile", *params, *(("session_id",) if chat else ())}), chat)


ATTACHES = frozenset({"file.attach", "image.attach_bytes", "media.attach_bytes"})
WRITES = frozenset({"prompt.submit", "prompt.replace_queued", "session.steer"})
STAMPS = PLUGIN + "chat_owner.stamp"
MOVES = PLUGIN + "chat_owner.move"
#: They name one delegated helper of the chat (``chats.account_reaches_helper``).
HELPERS = frozenset({"session.transcript", "subagent.interrupt", "subagent.steer", "subagent.tail"})
#: Taken off a device's frame, not refused: the socket's own identity says who sent it, and from a device it is words.
DROPPED = frozenset({"surface", "turn_author"})

DEVICE_VERBS: Mapping[str, DeviceVerb] = MappingProxyType({
    "session.list": _verb(TIER_READ, "cursor", "limit", "picker", "query", "scope", chat=False),
    PLUGIN + "chat_owner.readable": _verb(TIER_READ, "client_scope", "session_ids", chat=False),
    PLUGIN + "chat_owner.archived": _verb(TIER_READ, "client_scope", "cursor", "limit", chat=False),
    "session.info": _verb(TIER_READ),
    # The chat is optional: a new one's model is picked before it exists.
    "model.options": _verb(TIER_READ, "explicit_only", "refresh", "session_id", chat=False),
    "session.resume": _verb(TIER_READ, "omit_messages"),
    "session.events.since": _verb(TIER_READ, "last_seen", "last_sequence", "replay_epoch"),
    "session.detach": _verb(TIER_READ, "subscription_id"),
    "prompt.receipt": _verb(TIER_READ, "admission_id"),  # no include_result: the raw turn result
    PLUGIN + "chat_owner.waited": _verb(TIER_READ, "client_scope"),
    PLUGIN + "chat_owner.waited_shown": _verb(TIER_CONSOLE, "client_scope", "ids"),
    PLUGIN + "turn_facts": _verb(TIER_READ, "submission_ids"),
    PLUGIN + "chat_page": _verb(TIER_READ, "cursor", "limit"),
    PLUGIN + "suggestion.request": _verb(TIER_CONSOLE),
    "session.transcript": _verb(TIER_READ, "cursor", "limit", "order", "subagent_id"),
    "subagent.list": _verb(TIER_READ),
    "subagent.tail": _verb(TIER_READ, "subagent_id"),
    # No delegation.pause: it stops new helpers for every chat of this computer.
    "subagent.interrupt": _verb(TIER_CONSOLE, "subagent_id"),
    "subagent.steer": _verb(TIER_CONSOLE, "subagent_id", "text"),
    # A title is a lookup to the owner: it would answer whatever chat holds it. The folder, approvals, keys and
    # endpoint are never a device's.
    "session.create": _verb(TIER_CONSOLE, "follow_profile_config", "model", "request_id", "source", chat=False),
    STAMPS: _verb(TIER_CONSOLE, "client_scope", "persona_instance_id"),
    MOVES: _verb(TIER_CONSOLE, "client_scope", "persona_instance_id"),
    "session.mutate": _verb(TIER_CONSOLE, "expected_generation", "expected_revision", "operation", "payload",
                            "request_id"),
    "prompt.submit": _verb(TIER_CONSOLE, "attachments", "interrupted", "model_override", "submission_id", "text",
                            "voice_turn"),
    "prompt.replace_queued": _verb(TIER_CONSOLE, "admission_id", "attachments", "submission_id", "text"),
    "prompt.cancel": _verb(TIER_CONSOLE, "admission_id"),
    "prompt.resume_queue": _verb(TIER_CONSOLE),
    "prompt.resolve_unknown": _verb(TIER_CONSOLE, "admission_id", "execution_generation"),
    "session.interrupt": _verb(TIER_CONSOLE, "execution_generation", "hold_queue"),
    "session.steer": _verb(TIER_CONSOLE, "attachments", "execution_generation", "text"),
    "approval.respond": _verb(TIER_CONSOLE, "choice", "execution_generation", "prompt_id"),
    "clarify.respond": _verb(TIER_CONSOLE, "answer", "execution_generation", "prompt_id"),
    PLUGIN + "question.skip": _verb(TIER_CONSOLE, "submission_id"),
    # Its bytes: no path of this computer, and no receipt of an upload to it.
    "file.attach": _verb(TIER_CONSOLE, "data_url", "name"),
    "image.attach_bytes": _verb(TIER_CONSOLE, "content_base64", "data", "ext", "filename"),
    "media.attach_bytes": _verb(TIER_CONSOLE, "content_base64", "data", "ext", "filename"),
    # course_credential is a secret: no value of any frame reaches a log or a record here.
    PLUGIN + "submission.lend": _verb(TIER_CONSOLE, "course_credential", "model_text", "skills", "submission_id"),
})
