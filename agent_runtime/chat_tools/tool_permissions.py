"""Chat-scoped tool permissions: the ONE place the runtime's default is decided.

Since the 2026-08-09 operator ruling (``docs/agent-runtime-harness/
archive/2026-08-22-pre-consolidation/UNBOUNDED_DEFAULT_PLAN_2026-08-09.md``) this module answers TWO questions that
used to be one:

* **What is the standing posture?** ``default_permission_mode()`` — the
  ``agent_runtime.tool_permissions.default_mode`` ROOT-config knob, shipping as
  ``unbounded``. Every consumer (chat toolsets, blocked names, MCP admission
  mode, terminal-envelope scope, HUD, previews) reaches it through
  :func:`permission_options_for_chat`, which is why flipping the default needed
  no persona or profile migration at all.
* **Did the operator narrow THIS session?** the :class:`ChatToolPermissionStore`
  record. The store survives the ruling INVERTED: it used to be the escalation
  lane ("grant this one chat unbounded for N turns") and is now the RESTRICTION
  lane ("hold this one chat at ``read_only``/``bounded`` for N turns"). A stored
  ``profile_default`` is NOT a restriction — it is the no-opinion sentinel the
  expiry writeback has been writing for months, and reading it as a pin would
  freeze every session that ever held a lapsed grant into the old bounded tier.
  See :mod:`agent_runtime.vocabulary.permission_modes`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, UTC
from typing import Any

from utils import atomic_json_write

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import AgentPersona, HarnessLockUnavailable, hold_file_lock
from agent_runtime.vocabulary import (
    FALLBACK_DEFAULT_PERMISSION_MODE,
    PERMISSION_MODE_BOUNDED,
    PERMISSION_MODE_NO_TOOLS,
    PERMISSION_MODE_PROFILE_DEFAULT,
    PERMISSION_MODE_READ_ONLY,
    PERMISSION_MODE_TALK_ONLY,
    PERMISSION_MODE_UNBOUNDED,
    RESTRICTION_PERMISSION_MODES,
    SHIPPED_DEFAULT_PERMISSION_MODE,
    SUPPORTED_PERMISSION_MODES,
    both_allow,
    read_once,
    effective_permission_mode,
    normalize_permission_mode,
    permission_mode_is_restriction,
    permission_mode_is_unbounded,
    profile_subject_name,
    is_profile_subject,
    PROFILE_SUBJECT_PREFIX,
)
from agent_runtime.chat_tools.permission_default import default_permission_mode
from agent_runtime.chat_tools.tool_names import tools_kept_off
from agent_runtime.tool_guards import turn_grant
from agent_runtime.chat_tools.tool_visibility import ToolVisibilityOptions, permission_state_for_persona

__layer__ = "stores"

logger = logging.getLogger(__name__)

_WRITE_WAITS_S = 10.0
#: How long a read that failed waits for the writer it may have met.
_READ_WAITS_S = 1.0

#: ``permission_source`` for an answer that came from the runtime default rather
#: than from any stored record. Replaces the old ``persona_role_policy``
#: spelling, which named an authority S61/S64 retired.
PERMISSION_SOURCE_RUNTIME_DEFAULT = "runtime_default"
#: ``permission_source`` of a chat whose record, or the file it stands in, does not read: no tools until it does.
PERMISSION_SOURCE_UNREADABLE = "unreadable"
#: ``permission_source`` of a story nobody chose a level for: it starts on Talk only.
PERMISSION_SOURCE_STORY = "story"


class PermissionsUnreadable(OSError):
    """The file of chat permissions is there and does not read. It is not written over: it holds every chat's limit."""


@dataclass(slots=True)
class ChatToolPermission:
    persona_id: str
    session_id: str
    mode: str = PERMISSION_MODE_PROFILE_DEFAULT
    reason: str = ""
    source: str = "operator"
    updated_at: str = ""
    expires_at: str = ""
    turns_remaining: int | None = None
    expired: bool = False
    #: What the chat goes back to once this mode, counted in turns or ending at a time, is over.
    standing_mode: str = PERMISSION_MODE_PROFILE_DEFAULT


def _readable_mode(value: Any, chat: str) -> str:
    """A stored mode. A token the runtime cannot read is corruption, not consent: it reads as no tools, never as the
    no-opinion sentinel, which would let a damaged record silently widen a chat."""
    mode = normalize_permission_mode(value)
    if mode not in SUPPORTED_PERMISSION_MODES and mode not in RESTRICTION_PERMISSION_MODES:  # the second has the unpicked
        logger.warning("Unrecognized stored permission mode %r for %s; restricting to '%s'", value, chat,
                       PERMISSION_MODE_NO_TOOLS)
        return PERMISSION_MODE_NO_TOOLS
    return mode


def _standing_mode(item: dict[str, Any], chat: str) -> str:
    """The mode a stored record leaves the chat on for good: its own, or behind one that ends the one before it."""
    ends = item.get("turns_remaining") is not None or item.get("expires_at")
    return _readable_mode(item.get("standing_mode", PERMISSION_MODE_PROFILE_DEFAULT) if ends else item.get("mode"), chat)


def _unreadable(persona_id: str, session_id: str) -> ChatToolPermission:
    return ChatToolPermission(persona_id=persona_id, session_id=session_id, mode=PERMISSION_MODE_NO_TOOLS,
                              standing_mode=PERMISSION_MODE_NO_TOOLS, source=PERMISSION_SOURCE_UNREADABLE,
                              reason="the chat's permission does not read")


class ChatToolPermissionStore:
    def __init__(self, path=None):
        self.path = path or roots.store_root() / "tool_permissions.json"

    def _writing(self, waits: float = _WRITE_WAITS_S):
        """One writer at a time: a choice made while a turn spends its own never brings the spent one back."""
        locks = self.path.parent / "locks"
        locks.mkdir(parents=True, exist_ok=True)
        return hold_file_lock(locks / f"{self.path.name}.lock", timeout_seconds=waits)

    def get(self, *, persona_id: str, session_id: str | None) -> ChatToolPermission | None:
        """The chat's record; None when nobody chose anything for it. What does not read has no tools."""
        if not session_id:
            return None
        try:
            raw = self._read_whole()
        except (OSError, HarnessLockUnavailable):
            # MUTATION: answer None and test_a_damaged_file_keeps_every_chat_limited has all tools back.
            logger.warning("the chat permissions do not read, so %s has no tools", session_id, exc_info=True)
            return _unreadable(persona_id, session_id)
        return self._record(raw, persona_id, session_id)

    @staticmethod
    def _record(raw: dict[str, Any], persona_id: str, session_id: str) -> ChatToolPermission | None:
        chat = _key(persona_id, session_id)
        item = raw.get(chat)
        if item is None and chat not in raw:
            return None
        if not isinstance(item, dict) or not _countable(item.get("turns_remaining")):
            return _unreadable(persona_id, session_id)
        mode = _readable_mode(item.get("mode"), chat)
        record = ChatToolPermission(
            persona_id=str(item.get("persona_id") or persona_id),
            session_id=str(item.get("session_id") or session_id),
            mode=mode,
            reason=str(item.get("reason") or ""),
            source=str(item.get("source") or "operator"),
            updated_at=str(item.get("updated_at") or ""),
            expires_at=str(item.get("expires_at") or ""),
            turns_remaining=_optional_int(item.get("turns_remaining")),
            standing_mode=_standing_mode(item, chat),
        )
        if _ends(record) and permission_mode_is_restriction(mode) and record.standing_mode != PERMISSION_MODE_PROFILE_DEFAULT:
            # MUTATION: leave it out and test_a_chat_has_what_both_its_limits_allow has the wider of the two for some turns.
            record.mode = both_allow(mode, record.standing_mode)
        if _permission_expired(record):
            return ChatToolPermission(
                persona_id=record.persona_id,
                session_id=record.session_id,
                mode=record.standing_mode,
                standing_mode=record.standing_mode,
                reason=record.reason,
                source=f"{record.source}:expired",
                updated_at=record.updated_at,
                expires_at=record.expires_at,
                turns_remaining=record.turns_remaining,
                expired=True,
            )
        return record

    def standing(self, *, persona_id: str, session_id: str | None) -> ChatToolPermission | None:
        """The chat's record without a mode that ends: what it has before and after one; None for no record."""
        record = self.get(persona_id=persona_id, session_id=session_id)
        if record is None or record.mode == record.standing_mode:
            return record
        return replace(record, mode=record.standing_mode, expires_at="", turns_remaining=None)

    def set(
        self,
        *,
        persona_id: str,
        session_id: str,
        mode: str,
        reason: str,
        source: str = "operator",
        expires_at: str | None = None,
        turns_remaining: int | None = None,
    ) -> ChatToolPermission:
        resolved_mode = normalize_permission_mode(mode)
        if resolved_mode not in SUPPORTED_PERMISSION_MODES:
            raise ValueError(f"unknown permission mode: {mode!r}")
        record = ChatToolPermission(
            persona_id=persona_id,
            session_id=session_id,
            mode=resolved_mode,
            reason=reason,
            source=source,
            updated_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            expires_at=str(expires_at or ""),
            turns_remaining=turns_remaining if turns_remaining is None else max(0, int(turns_remaining)),
        )
        return self._save(record)

    def hold(self, *, persona_id: str, session_id: str, within: str, reason: str) -> ChatToolPermission:
        """Hold a chat nobody chose a level for to what ``within`` allows of its default, for good."""
        mode = both_allow(within, chat_default_mode(session_id)[0])
        return self._save(ChatToolPermission(persona_id=persona_id, session_id=session_id, mode=mode, reason=reason,
                                             updated_at=datetime.now(UTC).isoformat().replace("+00:00", "Z")))

    def _save(self, record: ChatToolPermission) -> ChatToolPermission:
        persona_id, session_id = record.persona_id, record.session_id
        payload = {
            "persona_id": record.persona_id,
            "session_id": record.session_id,
            "mode": record.mode,
            "reason": record.reason,
            "source": record.source,
            "updated_at": record.updated_at,
        }
        if record.expires_at:
            payload["expires_at"] = record.expires_at
        if record.turns_remaining is not None:
            payload["turns_remaining"] = record.turns_remaining
        with self._writing():
            raw = self._read()
            key = _key(persona_id, session_id)
            before, record.standing_mode = self._record(raw, persona_id, session_id), record.mode
            if record.expires_at or record.turns_remaining is not None:
                # MUTATION: drop this and test_a_chat_on_look_only_goes_back_to_it_after_one_reply keeps every tool.
                payload["standing_mode"] = record.standing_mode = (
                    before.standing_mode if before else PERMISSION_MODE_PROFILE_DEFAULT)
            raw[key] = payload
            atomic_json_write(self.path, raw, indent=2, sort_keys=True)
        _tell(persona_id, session_id)
        return record

    def chosen(self, *, persona_id: str, session_id: str) -> bool:
        """Whether anything was chosen for the chat; raises where the file does not read."""
        return _key(persona_id, session_id) in self._read_whole()

    def copy(self, *, persona_id: str, session_id: str, to: str, within: str | None = None) -> bool:
        """Give chat ``to`` what this one is held to: the mode it has for good, and a limit put on it for a while, with
        its end. A wider right for some replies stays with the chat it was given in. ``within``: a mode ``to`` may have no
        more than, whatever this one has. False: this one has no record."""
        with self._writing():
            raw = self._read()
            record = self._record(raw, persona_id, session_id)
            if record is None:
                return False
            item = raw[_key(persona_id, session_id)]
            item = dict(item) if isinstance(item, dict) else {"source": record.source, "reason": record.reason}
            # MUTATION: keep the item as it is and test_a_branch_is_limited_as_its_chat_is's lifted chat has a wide branch.
            if record.expired or not permission_mode_is_restriction(record.mode):
                item["mode"] = record.standing_mode
                for ended in ("turns_remaining", "expires_at", "standing_mode"):
                    item.pop(ended, None)
            if within is not None:
                # MUTATION: write ``within`` alone and test_a_branch_whose_chats_approvals_do_not_read_keeps_its_level reads files.
                # MUTATION: write the standing mode only where there is one and test_a_branch_held_within_a_limit_keeps_it_for_good
                # is on the full default once its chat's own limit is over.
                modes = {"mode": item.get("mode"), "standing_mode": _standing_mode(item, _key(persona_id, session_id))}
                for part, held in modes.items():
                    held = normalize_permission_mode(held)
                    item[part] = both_allow(within, chat_default_mode(session_id)[0]
                                            if held == PERMISSION_MODE_PROFILE_DEFAULT else held)
            raw[_key(persona_id, to)] = {**item, "persona_id": persona_id, "session_id": to}
            atomic_json_write(self.path, raw, indent=2, sort_keys=True)
        return True

    def consume_turn(self, *, persona_id: str, session_id: str | None) -> ChatToolPermission | None:
        if not session_id or self.get(persona_id=persona_id, session_id=session_id) is None:
            return None
        with self._writing():
            spent = self._spend(persona_id, session_id)
        _tell(persona_id, session_id)
        return spent

    def _spend(self, persona_id: str, session_id: str) -> ChatToolPermission | None:
        raw = self._read()
        key = _key(persona_id, session_id)
        item = raw.get(key)
        if not isinstance(item, dict):
            return None
        record = self._record(raw, persona_id, session_id)
        if record is None:
            return None
        # Decrement for ANY mode that expresses an opinion, not just
        # ``unbounded``. The old condition was written when the store existed
        # only to ESCALATE, and it meant a turns-bounded ``read_only`` grant
        # never decremented and therefore never expired — a latent bug that
        # becomes the main path now that restriction is the store's purpose
        # (plan §3.5). ``profile_default`` is the no-opinion sentinel: it has
        # nothing to count down.
        if record.mode == PERMISSION_MODE_PROFILE_DEFAULT or record.turns_remaining is None:
            return record
        next_turns = max(0, record.turns_remaining - 1)
        if next_turns == 0:
            # Expiry writes the mode the chat had before, or the no-opinion sentinel, which resolves to the configured
            # runtime default. The SOURCE distinguishes which direction lapsed, for an operator reading the store.
            item["mode"] = record.standing_mode
            item["source"] = (
                "operator:restriction_expired"
                if permission_mode_is_restriction(record.mode)
                else "operator:elevation_expired"
            )
            item["turns_remaining"] = 0
            if record.standing_mode != PERMISSION_MODE_PROFILE_DEFAULT:  # the choice before it stands again, for good
                for ended in ("turns_remaining", "expires_at", "standing_mode"):
                    item.pop(ended, None)
        else:
            item["turns_remaining"] = next_turns
        item["updated_at"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        raw[key] = item
        atomic_json_write(self.path, raw, indent=2, sort_keys=True)
        return self._record(raw, persona_id, session_id)

    def _read(self) -> dict[str, Any]:
        """Every chat's record; empty when there is no file, and refused when there is one that does not read."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, RecursionError) as exc:
            raise PermissionsUnreadable(f"the chat permissions do not read: {self.path}") from exc
        if not isinstance(data, dict):
            raise PermissionsUnreadable(f"the chat permissions are no table: {self.path}")
        return data

    def _read_whole(self) -> dict[str, Any]:
        """As :meth:`_read`. Where a save cannot replace the file (one another program holds open on Windows, a bind
        mount) it is written in place, so one that does not read is read again when its writer is done."""
        try:
            return self._read()
        except PermissionsUnreadable:
            # MUTATION: raise and test_a_save_is_read_whole finds a limited chat's own choice gone.
            with self._writing(_READ_WAITS_S):
                return self._read()


def _tell(persona_id: str, session_id: str) -> None:
    """On the event log: the process that runs a chat's replies writes here too, and the serve tells the readers."""
    from agent_runtime.chat_binding import announce_listed_chat

    # MUTATION: drop this and test_a_chats_permission_change_tells_its_owner_and_moves_its_row hears nothing.
    announce_listed_chat(session_id, persona_id, "permission_changed")


def _ends(record: ChatToolPermission) -> bool:
    return record.turns_remaining is not None or bool(record.expires_at)


def chat_default_mode(session_id: str | None, *, story: bool | None = None) -> tuple[str, str]:
    """``(mode, source)`` of a chat nobody chose a level for: the runtime's default, and for a story what Talk only allows
    of it. ``story``: whether it is one, for a list that has read the chat's row; asked of the chat itself when None."""

    mode = default_permission_mode()
    if _is_story(session_id) if story is None else story:
        return both_allow(PERMISSION_MODE_TALK_ONLY, mode), PERMISSION_SOURCE_STORY
    return mode, PERMISSION_SOURCE_RUNTIME_DEFAULT


#: Whether the chat in hand is a story, by each of its ids: a turn holds its record.
_IN_HAND: ContextVar[dict[str, bool] | None] = ContextVar("eternia_story_in_hand", default=None)


@contextmanager
def story_in_hand(chat: Any, session_ids: Iterable[str]) -> Iterator[None]:
    """While this lasts nothing opens the chat to ask whether it is a story: ``chat``, its ``ChatRecord``, says so. None is
    a chat nobody saved yet."""

    try:
        story = chat is not None and chat.story
    except ValueError:
        logger.warning("whether chat %s is a story does not read, so it only talks", chat.session_id, exc_info=True)
        story = True
    token = _IN_HAND.set(dict.fromkeys(session_ids, story))
    try:
        yield
    finally:
        _IN_HAND.reset(token)


def _is_story(session_id: str | None) -> bool:
    """One that cannot be told is one; a chat nobody saved yet, and a profile's own, has not begun."""
    from agent_runtime.chats import ChatNotFound, is_story, open_chat
    from hermes_constants import get_hermes_home

    if not session_id:
        return False
    if (known := (_IN_HAND.get() or {}).get(session_id)) is not None:
        return known
    home = get_hermes_home()

    def read() -> bool:
        with open_chat(session_id, likely_home=home) as (_chat, store):
            return is_story(store, session_id)

    try:
        return read_once(("whether a chat is a story", home, session_id), read)
    except ChatNotFound as gone:
        return gone.reason != "session_not_found"
    except Exception:  # health: allow BLE001 -- whatever kept it from being read, the chat is held narrow
        # MUTATION: answer False and test_a_story_nobody_chose_a_level_for_only_talks has every tool.
        logger.warning("whether chat %s is a story does not read, so it only talks", session_id, exc_info=True)
        return True


def _record_expresses_opinion(record: ChatToolPermission | None) -> bool:
    """Whether a stored record actually restricts (or elevates) this session.

    ``profile_default`` is the NO-OPINION sentinel — both as the dataclass
    default and as what ``consume_turn`` writes back when a grant lapses. The
    live ``tool_permissions.json`` is full of those writebacks; reading them as
    "operator pinned this session bounded" would have frozen every session that
    ever held a temporary grant out of the new runtime default, permanently.
    An explicit restriction is spelled ``bounded`` or ``read_only``.
    """

    if record is None:
        return False
    return normalize_permission_mode(record.mode) != PERMISSION_MODE_PROFILE_DEFAULT


#: The subject spelling of a PROFILE conversation's permission record (design D2.07
#: decision 2): the store key's first half is ``profile:<name>`` where a persona chat's
#: is the persona id. One spelling, read through the helpers below.
def permission_options_for_chat(
    persona: AgentPersona,
    *,
    session_id: str | None,
    task_id: str | None = None,
    goal_id: str | None = None,
    runtime_root: str | None = None,
    store: ChatToolPermissionStore | None = None,
) -> ToolVisibilityOptions:
    """A persona chat's permission: :func:`permission_options_for_subject` keyed by its id."""

    return permission_options_for_subject(persona.id, session_id=session_id, task_id=task_id,
                                          goal_id=goal_id, runtime_root=runtime_root, store=store)


def permission_state_for_subject(subject: str, *, session_id: str | None) -> dict[str, Any]:
    """``{subject, session_id, mode, source, expired, blocked_tools, expires_at, turns_remaining}``.

    The read a PROFILE conversation's permission control binds to (D2.07 decisions 7/8):
    the same resolver as a persona chat, without a persona toolset to diff, and it never
    consumes a turns-bounded grant.
    """

    options = permission_options_for_subject(subject, session_id=session_id)
    return {
        "subject": subject,
        "session_id": session_id,
        "mode": options.permission_mode,
        "source": options.permission_source,
        "expired": bool(options.permission_expired),
        "blocked_tools": list(options.blocked_tool_names or ()),
        "expires_at": options.expires_at,
        "turns_remaining": options.turns_remaining,
    }


def permission_options_for_subject(
    subject: str,
    *,
    session_id: str | None,
    task_id: str | None = None,
    goal_id: str | None = None,
    runtime_root: str | None = None,
    store: ChatToolPermissionStore | None = None,
    story: bool | None = None,
    in_the_turn: bool = True,
) -> ToolVisibilityOptions:
    """The ONE resolution of "what may this chat turn do", for a persona id or a profile subject.

    Record wins when it expresses an opinion; otherwise the configured runtime
    default answers with ``permission_source="runtime_default"``. Everything
    downstream — chat toolsets, blocked tool names, the MCP admission mode, the
    terminal-envelope scope, the HUD, ``persona tool-diff`` previews — reads this
    one answer. ``story``: as :func:`chat_default_mode` takes it, which is asked only for a chat with no level of its own.
    ``in_the_turn``: whether what the running turn holds counts before the store; no for what the chat has by now.
    """

    held = turn_grant(subject, session_id) if in_the_turn else None  # a running turn's own answer, which its count no longer shows
    record = held.permission if held else (store or ChatToolPermissionStore()).get(persona_id=subject, session_id=session_id)
    if _record_expresses_opinion(record):
        mode = effective_permission_mode(record.mode)
        if (not record.expired and _ends(record) and permission_mode_is_restriction(record.mode)
                and record.standing_mode == PERMISSION_MODE_PROFILE_DEFAULT):
            mode = effective_permission_mode(both_allow(mode, chat_default_mode(session_id, story=story)[0]))
        source = record.source
        expired = bool(record.expired)
        expires_at = record.expires_at or None
        turns_remaining = record.turns_remaining
    else:
        # No record, or a no-opinion / lapsed one: the runtime default answers,
        # and nothing session-scoped applies (a lapsed restriction's expiry
        # provenance stays on the store record, where the operator reads it).
        mode, source = chat_default_mode(session_id, story=story)
        expired = False
        expires_at = None
        turns_remaining = None
    return ToolVisibilityOptions(
        permission_mode=mode,
        permission_source=source,
        permission_expired=expired,
        session_id=session_id,
        task_id=task_id,
        goal_id=goal_id,
        runtime_root=runtime_root,
        blocked_tool_names=extra_blocked_tools_for_permission_mode(mode),
        expires_at=expires_at,
        turns_remaining=turns_remaining,
    )


def permission_state_for_chat(persona: AgentPersona, *, session_id: str | None) -> dict[str, Any]:
    return permission_state_for_persona(persona, permission_options_for_chat(persona, session_id=session_id))


def extra_blocked_tools_for_permission_mode(mode: str) -> list[str]:
    """The names ``mode`` blocks beyond the bounded tier's (``tool_names.tools_kept_off``), to list them. A run's own
    block refuses the ones not known yet too (``tool_names.mode_block``)."""

    return sorted(tools_kept_off(mode))


def _key(persona_id: str, session_id: str) -> str:
    return f"{persona_id.strip()}::{session_id.strip()}"


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _countable(value: Any) -> bool:
    """Whether a stored count of turns reads; one that does not says nothing about when a right ends."""
    return value is None or _optional_int(value) is not None


def _permission_expired(record: ChatToolPermission) -> bool:
    # The no-opinion sentinel has nothing to expire.
    if normalize_permission_mode(record.mode) == PERMISSION_MODE_PROFILE_DEFAULT:
        return False
    if record.turns_remaining is not None and record.turns_remaining <= 0:
        return True
    if not record.expires_at:
        return False
    raw = record.expires_at.strip()
    try:
        expires_at = datetime.fromisoformat(raw)
    except ValueError:  # a wider right whose end cannot be read has ended; a narrower one holds
        return not permission_mode_is_restriction(record.mode)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= datetime.now(UTC)


#: Re-exported from :mod:`agent_runtime.vocabulary.permission_modes` so this module's public
#: API is unchanged for the CLI, the runtime lanes and the tests that already
#: import the mode vocabulary from here. The SPELLING lives in that leaf because
#: ``config`` / ``runtime_config`` / ``terminal_envelope`` also need it and none
#: of them may import this module (it pulls the whole registry stack in through
#: ``tool_visibility``).
__all__ = [
    "FALLBACK_DEFAULT_PERMISSION_MODE",
    "PERMISSION_MODE_BOUNDED",
    "PERMISSION_MODE_PROFILE_DEFAULT",
    "PERMISSION_MODE_READ_ONLY",
    "PERMISSION_MODE_UNBOUNDED",
    "PERMISSION_SOURCE_RUNTIME_DEFAULT",
    "PERMISSION_SOURCE_STORY",
    "PERMISSION_SOURCE_UNREADABLE",
    "PermissionsUnreadable",
    "RESTRICTION_PERMISSION_MODES",
    "SHIPPED_DEFAULT_PERMISSION_MODE",
    "SUPPORTED_PERMISSION_MODES",
    "ChatToolPermission",
    "ChatToolPermissionStore",
    "chat_default_mode",
    "effective_permission_mode",
    "extra_blocked_tools_for_permission_mode",
    "normalize_permission_mode",
    "permission_mode_is_restriction",
    "permission_mode_is_unbounded",
    "permission_options_for_chat",
    "permission_state_for_chat",
    "story_in_hand",
]
